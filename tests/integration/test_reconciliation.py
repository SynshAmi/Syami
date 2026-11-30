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
    store.replace_document(
        document_id,
        filename_record(document_id, f"d{document_id}.txt", _vector()),
        [chunk_record(document_id, 0, f"doc {document_id}", _vector())],
    )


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
    store = LanceDBVectorStore(db_path=tmp_path / "lancedb", auto_optimize_threshold=0)

    _insert(db, 1, "c:\\ok.txt")
    _write(store, 1)
    _insert(db, 2, "c:\\tombstone.txt", deleted_at=time.time())
    _write(store, 2)
    _write(store, 3)  # orphan: in LanceDB, unknown to SQLite
    _insert(db, 4, "c:\\missing.txt")  # indexed according to SQLite, but no vectors
    _insert(db, 5, "c:\\moved.txt", vector_sync_pending=1)
    _write(store, 5)

    report = reconcile(db_path=db, vector_store=store)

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

    def delete_document(self, document_id):
        raise VectorStoreUnavailable("simulated")

    def update_document_metadata(self, document_id, updates):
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


def test_projection_repair_rewrites_copied_columns_from_sqlite(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    store = LanceDBVectorStore(db_path=tmp_path / "lancedb", auto_optimize_threshold=0)
    _insert(db, 7, "c:\notes\renamed.md", filename="renamed.md", extension=".md", modified_at=42.0,
            vector_sync_pending=1)
    _write(store, 7)  # written as d7.txt with extension .txt and modified_at 1.0

    reconcile(db_path=db, vector_store=store)

    chunks_table, documents_table = store._get_table("chunks"), store._get_table("documents")
    assert chunks_table is not None and documents_table is not None
    chunks = chunks_table.to_arrow().to_pylist()
    assert {(c["extension"], c["modified_at"]) for c in chunks} == {(".md", 42.0)}
    [name] = documents_table.to_arrow().column("filename_text").to_pylist()
    assert name == "renamed md"
