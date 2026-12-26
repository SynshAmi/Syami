"""S2.5 reconciliation between SQLite (authoritative) and LanceDB (derived)."""
import time

import numpy as np

from tests.vector_records import chunk_record, filename_record
from syami.application.reconciliation import reconcile
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.vector.errors import VectorStoreUnavailable
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

RNG = np.random.default_rng(3)


def _vector():
    v = RNG.standard_normal(384).astype("float32")
    return (v / np.linalg.norm(v)).tolist()


def _write(store, document_id):
    """Write one version of the document's rows; returns SQLite columns recording it as live."""
    version = store.replace_document(
        document_id,
        filename_record(document_id, f"d{document_id}.txt", _vector()),
        [chunk_record(document_id, 0, f"doc {document_id}", _vector())],
    )
    return {"indexed_chunk_version": version, "indexed_filename_version": version}


def _insert(db, document_id, path, **extra):
    columns = {"id": document_id, "path": path, "filename": path.rsplit("\\", 1)[-1], "extension": ".txt",
               "size": 1, "created_at": 1.0, "modified_at": 1.0, "processing_status": "completed",
               "content_hash": "h", "indexed_content_hash": "h", "content_state": "content_indexed"}
    columns.update(extra)
    connection = get_connection(db)
    connection.execute(
        f"INSERT INTO documents ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
        tuple(columns.values()),
    )
    connection.commit()
    connection.close()


def _row(db, document_id):
    connection = get_connection(db)
    try:
        found = connection.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
        return dict(found) if found else None
    finally:
        connection.close()


def test_reconcile_repairs_all_differences(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    store = LanceDBVectorStore(db_path=tmp_path / "lancedb")

    _insert(db, 1, "c:\\d1.txt", **_write(store, 1))
    _insert(db, 2, "c:\\tombstone.txt", deleted_at=time.time(), **_write(store, 2))
    _write(store, 3)  # orphan: in LanceDB, unknown to SQLite
    _insert(db, 4, "c:\\missing.txt", indexed_chunk_version=1, indexed_filename_version=1)  # no vectors
    _insert(db, 5, "c:\\d5.txt", vector_sync_pending=1, **_write(store, 5))

    report = reconcile(db_path=db, vector_store=store, embedder=CountingEmbedder())

    assert report.tombstones_finished == 1 and _row(db, 2) is None
    assert report.orphans_removed == 1
    assert report.requeued == 1
    assert _row(db, 4)["processing_status"] == "pending"
    assert report.projections_repaired == 1 and _row(db, 5)["vector_sync_pending"] == 0
    assert store.list_document_ids() == {1, 5}
    assert _row(db, 1)["processing_status"] == "completed"


class _UnavailableStore:
    def list_document_ids(self):
        raise VectorStoreUnavailable("simulated")

    def delete_documents(self, document_ids):
        raise VectorStoreUnavailable("simulated")

    def update_document_metadata(self, document_id, updates):
        raise VectorStoreUnavailable("simulated")

    def version_summary(self):
        raise VectorStoreUnavailable("simulated")


def test_unavailable_store_changes_nothing(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    _insert(db, 1, "c:\\ok.txt")
    _insert(db, 2, "c:\\tombstone.txt", deleted_at=time.time())

    report = reconcile(db_path=db, vector_store=_UnavailableStore())

    assert report.errors >= 1
    assert _row(db, 1)["processing_status"] == "completed"
    assert _row(db, 2) is not None  # tombstone kept for a later attempt


def _flag(db):
    row = _row(db, 7)
    assert row is not None
    return row["vector_sync_pending"]


class CountingEmbedder:
    def __init__(self, fail=False):
        self.texts = []
        self.fail = fail

    def embed_text(self, text):
        if self.fail:
            raise RuntimeError("simulated model failure")
        self.texts.append(text)
        return _vector()


def _repair_setup(tmp_path, filename, **sqlite_values):
    db = tmp_path / "s.db"
    init_db(db)
    store = LanceDBVectorStore(db_path=tmp_path / "lancedb")
    live = _write(store, 7)  # stored as "d7.txt": extension .txt, modified_at 1.0
    _insert(db, 7, f"c:\\notes\\{filename}", filename=filename, vector_sync_pending=1, **live, **sqlite_values)
    return db, store


def _copied(store):
    table = store._get_table("chunks")
    assert table is not None
    return {(c["extension"], c["modified_at"]) for c in table.to_arrow().to_pylist()}


def test_rename_reembeds_the_filename_and_rewrites_copied_columns(tmp_path):
    db, store = _repair_setup(tmp_path, "renamed.md", extension=".md", modified_at=42.0)
    embedder = CountingEmbedder()

    report = reconcile(db_path=db, vector_store=store, embedder=embedder)

    assert embedder.texts == ["renamed md"] and report.filenames_reembedded == 1
    assert store.filename_texts(7) == ["renamed md"] and _copied(store) == {(".md", 42.0)}
    assert _flag(db) == 0


def test_unchanged_filename_needs_no_embedding(tmp_path):
    """A move to another folder, or a touched file: only the copied metadata is rewritten."""
    db, store = _repair_setup(tmp_path, "d7.txt", modified_at=42.0)
    embedder = CountingEmbedder()

    report = reconcile(db_path=db, vector_store=store, embedder=embedder)

    assert embedder.texts == [] and report.filenames_reembedded == 0 and report.projections_repaired == 1
    assert _copied(store) == {(".txt", 42.0)} and _flag(db) == 0


def test_rename_without_an_embedder_keeps_the_flag_but_fixes_the_metadata(tmp_path):
    db, store = _repair_setup(tmp_path, "renamed.md", extension=".md", modified_at=42.0)

    report = reconcile(db_path=db, vector_store=store)

    assert report.projections_waiting == 1 and _flag(db) == 1
    assert store.filename_texts(7) == ["d7 txt"] and _copied(store) == {(".md", 42.0)}


def test_failed_reembedding_keeps_the_flag_and_the_old_row(tmp_path):
    db, store = _repair_setup(tmp_path, "renamed.md", extension=".md")

    report = reconcile(db_path=db, vector_store=store, embedder=CountingEmbedder(fail=True))

    assert report.errors == 1 and _flag(db) == 1
    assert store.filename_texts(7) == ["d7 txt"]


def test_consistency_checker_finds_each_kind_and_reconcile_clears_them(tmp_path):
    from syami.application.consistency import find_inconsistencies

    db = tmp_path / "s.db"
    init_db(db)
    store = LanceDBVectorStore(db_path=tmp_path / "lancedb")
    live = _write(store, 1)
    _insert(db, 1, "c:\d1.txt", **live)
    store.write_document(1, None, [chunk_record(1, 0, "leftover from a crash", _vector())])  # not live
    _write(store, 2)  # orphan
    _insert(db, 3, "c:\d3.txt", indexed_chunk_version=5, indexed_filename_version=5)  # live rows missing
    _insert(db, 4, "c:\renamed.txt", **_write(store, 4))  # filename copy says d4

    kinds = {(i.kind, i.document_id) for i in find_inconsistencies(db, store)}
    assert {("leftover_versions", 1), ("orphan", 2), ("missing_live_chunks", 3), ("missing_live_filename", 3),
            ("stale_filename", 4)} <= kinds

    connection = get_connection(db)
    connection.execute("UPDATE documents SET vector_sync_pending = 1 WHERE id = 4")  # as a rename scan would
    connection.commit()
    connection.close()
    reconcile(db_path=db, vector_store=store, embedder=CountingEmbedder())
    assert find_inconsistencies(db, store) == []
    requeued = _row(db, 3)
    assert requeued is not None and requeued["processing_status"] == "pending"  # its rows get rebuilt


def test_many_removed_files_leave_the_index_together(tmp_path):
    """Left out or removed by the hundred, they are deleted in a few commits: lists and scans wait for this."""
    from syami.application.absence import finish_tombstones

    class Counting:
        calls = 0

        def delete_documents(self, document_ids):
            Counting.calls += 1
            if 700 in document_ids:
                raise VectorStoreUnavailable("simulated")

    db_path = tmp_path / "syami.db"
    init_db(db_path=db_path)
    connection = get_connection(db_path)
    try:
        connection.executemany("INSERT INTO documents (id, path, filename, extension, size, created_at, modified_at, processing_status, "
                               "deleted_at) VALUES (?, ?, 'x.txt', '.txt', 1, 1, 1, 'completed', ?)",
                               [(i, f"c:/{i}.txt", None if i == 5 else 1.0) for i in range(1, 1201)])
        connection.commit()
        assert finish_tombstones(connection, Counting(), range(1, 1201)) == (700, 500)
        left = [row["id"] for row in connection.execute("SELECT id FROM documents ORDER BY id")]
    finally:
        connection.close()
    assert Counting.calls == 3
    assert left == [5, *range(501, 1001)]  # a live file is never touched; a batch that failed waits for the next run
