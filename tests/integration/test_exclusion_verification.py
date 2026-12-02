"""D-043 exclusion verification with dummy marker files in temporary directories.

An explicitly excluded folder and an excluded folder nested inside an included
folder must never be stored, processed, indexed or logged; an included control
must be found; and excluding a folder later removes what was indexed.
"""
import logging

import pytest

from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.indexing import index_directory
from syami.infrastructure.runtime.logging_setup import configure_logging
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
from syami_eval.exclusion_check import (
    ProcessingLog,
    RecordingChunker,
    RecordingEmbedder,
    add_directory_exclusions,
    check_index,
    check_logs,
    check_metadata,
    check_processing,
    check_search_results,
    instrument_processors,
)
from syami.application.search.execution import SearchCoordinator

MARKER_EXPLICIT = "syamiexclmarkeralpha"
MARKER_NESTED = "syamiexclmarkerbeta"
MARKER_LATE = "syamilatemarkergamma"
MARKER_CONTROL = "syamicontrolmarkerdelta"


class FakeEmbedder:
    def count_tokens(self, text):
        return len(text.split())

    def embed_chunks(self, texts, *args, **kwargs):
        return [[0.1] * 384 for _ in texts]

    def embed_text(self, text):
        return [0.1] * 384

    def embed_query(self, text):
        return [0.1] * 384


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "root"
    explicit = root / "excluded_explicit"
    nested = root / "projects" / "nested_excluded"
    late = root / "projects" / "late_excluded"
    _write(root / "control" / f"control_{MARKER_CONTROL}.txt", f"Included control file {MARKER_CONTROL}.")
    _write(root / "projects" / "readme.md", "# Projects\nAn ordinary included file.")
    _write(explicit / f"secret_{MARKER_EXPLICIT}.txt", f"Dummy excluded content {MARKER_EXPLICIT}.")
    _write(explicit / "notes.md", f"# Dummy\n{MARKER_EXPLICIT} in markdown.")
    _write(nested / f"nested_{MARKER_NESTED}.md", f"# Nested\nDummy nested content {MARKER_NESTED}.")
    _write(late / f"late_{MARKER_LATE}.txt", f"Dummy late content {MARKER_LATE}.")

    db_path = tmp_path / "syami.db"
    store = LanceDBVectorStore(db_path=tmp_path / "lancedb", auto_optimize_threshold=0)
    log = ProcessingLog()
    service = DocumentProcessingService(
        chunker=RecordingChunker(DocumentChunker(count_tokens=FakeEmbedder().count_tokens), log),
        embedder=RecordingEmbedder(FakeEmbedder(), log),
        vector_store=store,
        db_path=db_path,
    )
    instrument_processors(service, log)
    worker = DocumentProcessingWorker(processing_service=service, db_path=db_path)
    log_file = configure_logging(level=logging.INFO, logs_dir=tmp_path / "logs")
    yield {
        "root": root, "explicit": explicit, "nested": nested, "late": late,
        "db": db_path, "store": store, "log": log, "worker": worker, "log_file": log_file,
    }
    for handler in list(logging.getLogger("syami").handlers):
        if getattr(handler, "_syami_handler", False):
            logging.getLogger("syami").removeHandler(handler)
            handler.close()


def _index_and_process(s):
    index_directory(str(s["root"]), db_path=s["db"], vector_store=s["store"])
    s["worker"].run(batch_size=50)


def _search(s):
    return SearchCoordinator(s["db"], store=s["store"], embedder=FakeEmbedder())


MARKER_FILES = [f"secret_{MARKER_EXPLICIT}.txt", f"nested_{MARKER_NESTED}.md"]


def test_excluded_folders_are_never_stored_processed_indexed_or_logged(setup):
    s = setup
    excluded = [str(s["explicit"]), str(s["nested"])]
    add_directory_exclusions(s["db"], excluded)

    _index_and_process(s)

    # The included control is found, so the checks are not vacuous.
    assert s["store"].search_chunks_lexical(MARKER_CONTROL, limit=5)
    assert any(MARKER_CONTROL in text for text in s["log"].texts)

    # Search finds the control by its token and its filename (check 4 is not vacuous).
    assert _search(s).search(MARKER_CONTROL).results
    assert _search(s).search(f"control_{MARKER_CONTROL}.txt").results

    markers = [MARKER_EXPLICIT, MARKER_NESTED]
    results = [
        check_metadata(s["db"], excluded),
        check_processing(s["log"], excluded, markers),
        check_index(s["db"], s["store"], excluded, markers),
        check_search_results(_search(s), excluded, markers, MARKER_FILES),
        check_logs(s["log_file"], excluded),
    ]
    assert all(r.passed for r in results), [(r.check, r.detail) for r in results]


def test_checks_detect_leakage_when_folders_are_not_excluded(setup):
    # Negative control: without exclusions, every check must fail, proving the
    # checks above are capable of detecting a leak.
    s = setup
    folders = [str(s["explicit"]), str(s["nested"])]
    _index_and_process(s)

    markers = [MARKER_EXPLICIT, MARKER_NESTED]
    results = [
        check_metadata(s["db"], folders),
        check_processing(s["log"], folders, markers),
        check_index(s["db"], s["store"], folders, markers),
        check_search_results(_search(s), folders, markers, MARKER_FILES),
    ]
    assert not any(r.passed for r in results), [(r.check, r.detail) for r in results]


def test_excluding_a_folder_later_removes_its_metadata_and_vectors(setup):
    s = setup
    _index_and_process(s)
    assert s["store"].search_chunks_lexical(MARKER_LATE, limit=5)  # indexed while included

    add_directory_exclusions(s["db"], [str(s["late"])])
    index_directory(str(s["root"]), db_path=s["db"], vector_store=s["store"])

    results = [
        check_metadata(s["db"], [str(s["late"])]),
        check_index(s["db"], s["store"], [str(s["late"])], [MARKER_LATE]),
        check_search_results(_search(s), [str(s["late"])], [MARKER_LATE], [f"late_{MARKER_LATE}.txt"]),
    ]
    assert all(r.passed for r in results), [(r.check, r.detail) for r in results]
