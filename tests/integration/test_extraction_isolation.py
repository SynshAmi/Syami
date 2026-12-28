"""Isolated extraction (D-051): a per-file time limit and crash containment in a child process, and
how its outcomes reach SQLite through the processing service."""
import os
import time

import pytest

from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.domain.document import NoIndexableText
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.documents.isolation import (
    ExtractionTimeout,
    ExtractorCrashed,
    ExtractorPool,
    IsolatedExtractor,
)
from syami.infrastructure.runtime import pace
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
    pool = scheduler._worker._processing_service._isolated_extractor
    # A pool of isolated extractors (one per four logical processors, at most four).
    assert isinstance(pool, ExtractorPool) and 1 <= pool.workers <= 4
    assert all(isinstance(extractor, IsolatedExtractor) for extractor in pool._extractors)


# --- the extraction pool (indexing performance pass, 2026-12-22) -------------------------------------------------

def _pool_service(tmp_path, pool, names: dict[str, str]):
    root = tmp_path / "files"
    root.mkdir()
    for name, text in names.items():
        (root / name).write_text(text, encoding="utf-8")
    db = tmp_path / "s.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    embedder = FakeEmbedder("all-MiniLM-L6-v2")
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db,  # type: ignore[arg-type]
                                        isolated_extractor=pool)
    return root, db, service


def _rows(db):
    with get_connection(db) as connection:
        return {r["filename"]: r for r in connection.execute("SELECT * FROM documents")}


def test_the_pool_extracts_submitted_files_in_parallel_processes(tmp_path, monkeypatch):
    monkeypatch.setattr(pace, "now", lambda: pace.Pace("full", "fast", 4, 1.0))
    pool = ExtractorPool(2, factory=lambda: IsolatedExtractor(timeout_seconds=30, target=TARGET))
    try:
        for index in range(4):
            pool.submit(index, str(tmp_path / f"slow{index}.txt"))
        titles = [pool(index, str(tmp_path / f"slow{index}.txt")).title for index in range(4)]
        assert pool.pending == 0
    finally:
        pool.close()
    assert len(set(titles)) == 2  # two children, each extracting while the other did; the spare one never started


def test_while_the_computer_is_in_use_fewer_processes_read(tmp_path, monkeypatch):
    monkeypatch.setattr(pace, "now", lambda: pace.Pace("gentle", "in_use", 2, 0.5))
    pool = ExtractorPool(2, factory=lambda: IsolatedExtractor(timeout_seconds=30, target=TARGET))
    try:
        for index in range(2):
            pool.submit(index, str(tmp_path / f"slow{index}.txt"))
        titles = [pool(index, str(tmp_path / f"slow{index}.txt")).title for index in range(2)]
    finally:
        pool.close()
    assert len(set(titles)) == 1


def test_the_worker_extracts_its_batch_ahead_and_records_every_outcome(tmp_path):
    pool = ExtractorPool(2, factory=lambda: IsolatedExtractor(timeout_seconds=3, target=TARGET))
    try:
        _, db, service = _pool_service(tmp_path, pool, {
            "hang.txt": "never read", "crash.txt": "never read", "fine.txt": "alphaword",
            "slow1.txt": "x", "slow2.txt": "x", "locked.txt": "x"})
        started = time.monotonic()
        stats = DocumentProcessingWorker(processing_service=service, db_path=db).run()
        elapsed = time.monotonic() - started
        assert pool.pending == 0 and service._ahead == {}
    finally:
        pool.close()
    assert stats["completed"] == 4 and stats["failed"] == 2
    rows = _rows(db)
    assert (rows["hang.txt"]["processing_status"], rows["hang.txt"]["content_state_reason"]) == ("failed", "timeout")
    assert rows["crash.txt"]["processing_status"] == "failed"
    assert "ExtractorCrashed" in rows["crash.txt"]["processing_error"]
    assert rows["fine.txt"]["content_state"] == rows["slow1.txt"]["content_state"] == "content_indexed"
    assert (rows["locked.txt"]["content_state"], rows["locked.txt"]["content_state_reason"]) == (
        "metadata_only", "encrypted")
    # The 3 s timeout ran alongside the other files instead of after them (sequentially: 3 s + child restarts).
    assert elapsed < 30


def test_a_file_changed_after_it_was_submitted_ahead_is_not_published(tmp_path):
    pool = ExtractorPool(1, factory=lambda: IsolatedExtractor(timeout_seconds=30, target=TARGET))
    try:
        root, db, service = _pool_service(tmp_path, pool, {"slow_notes.txt": "first version"})
        worker = DocumentProcessingWorker(processing_service=service, db_path=db, publisher="single")
        claims = worker.claim_documents(10)
        assert len(claims) == 1
        assert service.prefetch([claims[0].document_id]) == 1
        time.sleep(0.1)  # the child is reading it
        # Rewritten with the same bytes: the content hash still matches, so only the fingerprint taken before the
        # read (at submission) can tell that the file was written while it was read.
        target = root / "slow_notes.txt"
        target.write_text("first version", encoding="utf-8")
        stamp = target.stat().st_mtime + 5
        os.utime(target, (stamp, stamp))
        with pytest.raises(Exception, match="changed|modified"):
            service.process_document(claims[0].document_id, claim=claims[0])
    finally:
        pool.close()
    row = _rows(db)["slow_notes.txt"]
    assert row["content_state"] != "content_indexed" and row["attempt_count"] == 0  # uses no attempt (G1.3)


def test_claims_given_back_on_a_yield_drop_their_extractions(tmp_path):
    pool = ExtractorPool(2, factory=lambda: IsolatedExtractor(timeout_seconds=30, target=TARGET))
    try:
        _, db, service = _pool_service(tmp_path, pool, {f"slow{i}.txt": "x" for i in range(5)})
        worker = DocumentProcessingWorker(processing_service=service, db_path=db)
        stats = worker.run_once(batch_size=5, will_yield=lambda: True)
        worker.flush("test")
        assert pool.pending == 0 and service._ahead == {}
    finally:
        pool.close()
    assert stats["released"] == 4
    statuses = sorted(row["processing_status"] for row in _rows(db).values())
    assert statuses == ["completed", "pending", "pending", "pending", "pending"]


def test_extraction_workers_follow_processors_memory_and_the_override():
    from syami.infrastructure.documents.isolation import extraction_workers

    gib = 1024 ** 3
    assert extraction_workers(16, 24 * gib, environ={}) == 4
    assert extraction_workers(8, 16 * gib, environ={}) == 2
    assert extraction_workers(4, 16 * gib, environ={}) == 1
    assert extraction_workers(32, 64 * gib, environ={}) == 4  # at most four
    assert extraction_workers(16, 7 * gib, environ={}) == 2
    assert extraction_workers(16, 4 * gib, environ={}) == 1
    assert extraction_workers(16, 24 * gib, environ={"SYAMI_EXTRACTION_WORKERS": "6"}) == 6
    assert extraction_workers(16, 24 * gib, environ={"SYAMI_EXTRACTION_WORKERS": "0"}) == 4  # ignored
