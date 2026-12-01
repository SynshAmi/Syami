"""Isolated extraction (D-051): a per-file time limit and crash containment in a child process, and
how its outcomes reach SQLite through the processing service."""
import time

import pytest

from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.domain.document import NoIndexableText
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.documents.isolation import ExtractionTimeout, ExtractorCrashed, IsolatedExtractor
from tests.integration.test_index_versions import FakeEmbedder

TARGET = "tests.extraction_targets:behave"


@pytest.fixture(scope="module")
def extractor():
    isolated = IsolatedExtractor(timeout_seconds=3, target=TARGET)
    yield isolated
    isolated.close()


def test_extraction_runs_in_the_child_and_returns_the_document(tmp_path, extractor):
    path = tmp_path / "fine.txt"
    path.write_text("hello from the child", encoding="utf-8")
    processed = extractor(7, str(path))
    assert processed.document_id == 7 and processed.units[0].text == "hello from the child"


def test_a_hanging_file_times_out_and_the_next_file_still_works(tmp_path, extractor):
    hang = tmp_path / "hang.txt"
    hang.write_text("x", encoding="utf-8")
    started = time.monotonic()
    with pytest.raises(ExtractionTimeout):
        extractor(1, str(hang))
    assert time.monotonic() - started < 15
    fine = tmp_path / "fine.txt"
    fine.write_text("after the timeout", encoding="utf-8")
    assert extractor(2, str(fine)).units[0].text == "after the timeout"


def test_a_crashing_extractor_is_contained_and_replaced(tmp_path, extractor):
    crash = tmp_path / "crash.txt"
    crash.write_text("x", encoding="utf-8")
    with pytest.raises(ExtractorCrashed):
        extractor(1, str(crash))
    fine = tmp_path / "fine.txt"
    fine.write_text("after the crash", encoding="utf-8")
    assert extractor(2, str(fine)).units[0].text == "after the crash"


def test_exception_types_cross_the_process_boundary(tmp_path, extractor):
    with pytest.raises(FileNotFoundError):  # still recognised as an unavailable source
        extractor(1, str(tmp_path / "missing.txt"))
    with pytest.raises(NoIndexableText) as outcome:
        extractor(1, str(tmp_path / "locked.txt"))
    assert outcome.value.reason == "encrypted"
    with pytest.raises(RuntimeError, match="_Unpicklable: cannot cross"):
        extractor(1, str(tmp_path / "unpicklable.txt"))


def test_the_child_is_reused_and_recycled_after_a_number_of_files(tmp_path):
    isolated = IsolatedExtractor(timeout_seconds=30, target="tests.extraction_targets:pid", recycle_after=2)
    try:
        pids = [isolated(i, str(tmp_path / "x.txt")).title for i in range(3)]
    finally:
        isolated.close()
    assert pids[0] == pids[1] != pids[2]


def test_default_target_extracts_real_files_with_limits(tmp_path):
    path = tmp_path / "notes.md"
    path.write_text("# Heading\nbody text", encoding="utf-8")
    binary = tmp_path / "blob.txt"
    binary.write_bytes(bytes(range(256)) * 8)
    isolated = IsolatedExtractor(timeout_seconds=60)
    try:
        assert [u.text for u in isolated(1, str(path)).units] == ["# Heading", "body text"]
        with pytest.raises(NoIndexableText):
            isolated(2, str(binary))
    finally:
        isolated.close()


def test_processing_records_a_timeout_as_a_retryable_failure_with_its_reason(tmp_path, extractor):
    root = tmp_path / "files"
    root.mkdir()
    (root / "hang.txt").write_text("never read", encoding="utf-8")
    (root / "fine.txt").write_text("alphaword", encoding="utf-8")
    db = tmp_path / "s.db"
    ensure_registry(db)
    store = active_store(db)
    index_directory(str(root), db_path=db, vector_store=store)
    embedder = FakeEmbedder("all-MiniLM-L6-v2")
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db,  # type: ignore[arg-type]
                                        isolated_extractor=extractor)
    stats = DocumentProcessingWorker(processing_service=service, db_path=db).run()
    assert stats["completed"] == 1 and stats["failed"] == 1
    with get_connection(db) as connection:
        rows = {r["filename"]: r for r in connection.execute("SELECT * FROM documents")}
    hang = rows["hang.txt"]
    assert (hang["processing_status"], hang["attempt_count"], hang["content_state_reason"]) == (
        "failed", 1, "timeout")
    assert "ExtractionTimeout" in hang["processing_error"]
    assert rows["fine.txt"]["content_state"] == "content_indexed"


def test_the_scheduler_extracts_in_isolation_by_default(tmp_path):
    from syami.application.documents.scheduler import DocumentProcessingScheduler

    scheduler = DocumentProcessingScheduler(db_path=tmp_path / "s.db", embedder=FakeEmbedder("all-MiniLM-L6-v2"))
    assert isinstance(scheduler._worker._processing_service._isolated_extractor, IsolatedExtractor)
