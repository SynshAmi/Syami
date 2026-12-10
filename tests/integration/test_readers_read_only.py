"""G1.2: readers never write (GROUP_1_REVISED_IMPLEMENTATION_PLAN.md §6).

Searches and status open the active index read-only: no folder, table or full-text index is created and no
registry row is inserted. A missing full-text index degrades only the word-match channels (vector and filename
channels still serve), and the indexing owner creates it at its next cycle.
"""
from datetime import timedelta
from pathlib import Path

import lancedb
import pytest

from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.index_registry import (
    FTS_REPAIR_KEY,
    _layout_is_current,
    active_store,
    reader_store,
)
from syami.application.reconciliation import SNAPSHOT_RETENTION
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.vector.errors import FullTextMissing, VectorStoreError
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
from tests.process_harness import SyamiChild, setup_home, write_text_files
from tests.search_env import BagOfWordsEmbedder, SearchEnv


@pytest.fixture
def indexed(tmp_path):
    env = SearchEnv(tmp_path / "files", tmp_path / "data" / "syami.db")
    env.write("notes/kalman.txt", "kalman filters estimate hidden state from noisy measurements")
    env.write("notes/raft.txt", "raft consensus elects a leader among servers")
    env.index()
    return env


def _versions(folder: Path) -> dict[str, int]:
    connection = lancedb.connect(str(folder))
    return {name: connection.open_table(name).version for name in connection.list_tables().tables}


def _index_folder(env) -> Path:
    store = active_store(env.db)
    assert store is not None
    return store._db_path


def _drop_fts(folder: Path, table: str) -> None:
    opened = lancedb.connect(str(folder)).open_table(table)
    for index in opened.list_indices():
        if str(getattr(index, "index_type", "")).upper() == "FTS":
            opened.drop_index(index.name)


def _meta(db, key):
    connection = get_connection(db)
    try:
        row = connection.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None
    finally:
        connection.close()


def _has_fts(folder: Path, table: str) -> bool:
    opened = lancedb.connect(str(folder)).open_table(table)
    return any(str(getattr(i, "index_type", "")).upper() == "FTS" for i in opened.list_indices())


# --- T1.2-a --------------------------------------------------------------------------------------------------------
def test_a_missing_fulltext_index_degrades_word_matches_only_and_writes_nothing(indexed):
    folder = _index_folder(indexed)
    _drop_fts(folder, "chunks")
    before = _versions(folder)

    store = reader_store(indexed.db)
    assert store is not None and store.read_only
    with pytest.raises(FullTextMissing):
        store.search_chunks_lexical("kalman")
    assert store.search_chunks_vector(BagOfWordsEmbedder().embed_query("kalman filters"), limit=5)
    assert store.search_filenames_lexical("kalman")  # the filename table's index is intact

    response = indexed.search("kalman filters")
    # Only the content word channel is reported, through the usual degradation path; the others still serve.
    assert [d.component for d in response.degraded] == ["content_bm25"]
    assert indexed.names(response)[0] == "notes/kalman.txt"

    assert _versions(folder) == before  # no commit by any reader
    assert not _has_fts(folder, "chunks")
    assert _meta(indexed.db, FTS_REPAIR_KEY) == "chunks"  # the owner was asked to repair it


def test_a_reader_refuses_every_write(indexed):
    store = reader_store(indexed.db)
    assert store is not None
    for write in (lambda: store.write_document(1, None, []), lambda: store.delete_document(1),
                  lambda: store.retire(1, None, None), lambda: store.maintain(timedelta(hours=1)),
                  lambda: store.optimize(), lambda: store.update_document_metadata(1, {"size": 1}),
                  lambda: store.retire_versions(1, [1], [1])):
        with pytest.raises(VectorStoreError):
            write()


def test_a_reader_on_a_fresh_data_folder_creates_nothing(tmp_path):
    db = tmp_path / "data" / "syami.db"
    init_db(db)
    store = reader_store(db)
    assert store is not None
    assert store.search_chunks_lexical("anything") == []
    assert not (tmp_path / "data" / "lancedb").exists()
    connection = get_connection(db)
    try:
        assert connection.execute("SELECT COUNT(*) FROM vector_indexes").fetchone()[0] == 0  # nothing registered
    finally:
        connection.close()


# --- T1.2-b --------------------------------------------------------------------------------------------------------
class _IdleWorker:
    def run(self, batch_size=10):
        return {"claimed": 0, "completed": 0, "unsupported": 0, "failed": 0}

    run_once = run


def test_the_owners_next_cycle_creates_the_missing_index(indexed):
    folder = _index_folder(indexed)
    _drop_fts(folder, "chunks")
    reader_store(indexed.db).search_chunks_vector([0.0] * 384)  # opening the table records the request
    try:
        reader_store(indexed.db).search_chunks_lexical("kalman")
    except FullTextMissing:
        pass
    assert _meta(indexed.db, FTS_REPAIR_KEY) == "chunks"

    scheduler = DocumentProcessingScheduler(worker=_IdleWorker(), db_path=indexed.db, embedder=indexed.embedder,
                                            scan_function=lambda *a, **k: None,
                                            reconcile_function=lambda **k: None,
                                            index_maintenance=lambda db_path: {"state": "current"})
    scheduler.run_cycle()
    assert _has_fts(folder, "chunks")
    assert _meta(indexed.db, FTS_REPAIR_KEY) is None
    assert indexed.search("kalman filters").degraded == ()


# --- T1.2-d --------------------------------------------------------------------------------------------------------
def test_layout_check_on_a_missing_fulltext_store_makes_no_commit(indexed):
    folder = _index_folder(indexed)
    _drop_fts(folder, "documents")
    before = _versions(folder)
    assert _layout_is_current(folder)
    assert _versions(folder) == before and not _has_fts(folder, "documents")


def test_status_measures_the_index_without_writing(indexed, tmp_path):
    missing = tmp_path / "nowhere" / "lancedb"
    assert LanceDBVectorStore(db_path=missing, read_only=True).live_bytes() == {"chunks": 0, "documents": 0}
    assert not missing.exists()


# --- T1.2-c --------------------------------------------------------------------------------------------------------
def test_a_reader_process_searching_beside_the_owners_maintenance_sees_no_errors(tmp_path):
    folder = tmp_path / "files"
    write_text_files(folder, 30)
    home, run = tmp_path / "home", tmp_path / "run"
    setup_home(run, home, folder)
    indexer = SyamiChild(run, home, "indexer").start("cycle").wait()
    assert indexer.returncode == 0, indexer.output[-3000:]

    reader = SyamiChild(run, home, "reader").start("search_loop", "25")
    reader.wait_event("ready", timeout=120)
    db = home / "syami.db"
    owner = active_store(db)
    assert owner is not None
    maintained = 0
    import time
    from tests.vector_records import chunk_record

    deadline = time.monotonic() + 20
    number = 0
    while time.monotonic() < deadline:  # the owner writes and maintains while the reader searches
        number += 1
        owner.replace_document(900_000 + number % 5, None, [chunk_record(900_000 + number % 5, 0,
                                                                         f"maintenance churn {number}")])
        owner.maintain(SNAPSHOT_RETENTION)
        maintained += 1
    result = reader.wait(120)
    assert result.returncode == 0, result.output[-3000:]
    counts = result.result["result"]
    assert maintained >= 3 and counts["searches"] > 10
    assert counts["errors"] == [], counts["errors"][:3]
    assert counts["degraded"] == 0
