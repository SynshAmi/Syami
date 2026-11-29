"""S2.5 reconciliation between SQLite (authoritative) and LanceDB (derived)."""
import time

import numpy as np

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
        {"document_id": document_id, "title": f"d{document_id}", "title_vector": _vector(),
         "source_path": f"c:/d{document_id}.txt", "document_type": "text"},
        [{"document_id": document_id, "chunk_index": 0, "text": f"doc {document_id}", "vector": _vector(),
          "title": f"d{document_id}", "source_path": f"c:/d{document_id}.txt", "document_type": "text",
          "unit_type": "section"}],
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
