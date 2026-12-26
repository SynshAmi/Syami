"""Regression test for IMPLEMENTATION_PLAN §2.3 defect 2 (D-020, invariant 2):
a directory that cannot be listed must never cause deletion of the records
for files beneath it."""
import os

from syami.application.indexing import index_directory
from syami.infrastructure.database.db import get_connection


class RecordingStore:
    def __init__(self):
        self.deleted = []
        self.updated = []

    def delete_documents(self, document_ids):
        self.deleted.extend(document_ids)

    def update_document_metadata(self, document_id, updates):
        self.updated.append(document_id)


def _filenames(db_path):
    connection = get_connection(db_path)
    try:
        return sorted(row["filename"] for row in connection.execute("SELECT filename FROM documents"))
    finally:
        connection.close()


def _live_filenames(db_path):
    connection = get_connection(db_path)
    try:
        return sorted(row["filename"] for row in connection.execute(
            "SELECT filename FROM documents WHERE deleted_at IS NULL"))
    finally:
        connection.close()


def test_unlistable_directory_does_not_delete_its_records(tmp_path, monkeypatch):
    root = tmp_path / "files"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "inside.txt").write_text("inside", encoding="utf-8")
    (root / "top.txt").write_text("top", encoding="utf-8")
    db_path = tmp_path / "syami.db"

    index_directory(str(root), db_path=db_path)
    assert _filenames(db_path) == ["inside.txt", "top.txt"]

    real_scandir = os.scandir

    def scandir_denying_sub(path="."):
        if os.path.basename(os.fspath(path)) == "sub":
            raise PermissionError(13, "Access is denied", os.fspath(path))
        return real_scandir(path)

    # os.walk lists directories through os.scandir.
    monkeypatch.setattr(os, "scandir", scandir_denying_sub)
    store = RecordingStore()
    index_directory(str(root), db_path=db_path, vector_store=store)
    monkeypatch.undo()

    # The file still exists on disk, so its record and vectors must remain.
    assert (root / "sub" / "inside.txt").exists()
    assert _filenames(db_path) == ["inside.txt", "top.txt"]
    assert store.deleted == []

    connection = get_connection(db_path)
    try:
        outcomes = [row["outcome"] for row in connection.execute("SELECT outcome FROM scan_sessions ORDER BY id")]
    finally:
        connection.close()
    # The incomplete scan is reported, not treated as clean (D-094: completed, outcome "unreadable").
    assert outcomes[-1] == "unreadable"


def test_confirmed_deletion_still_removes_records(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "keep.txt").write_text("keep", encoding="utf-8")
    (root / "gone.txt").write_text("gone", encoding="utf-8")
    db_path = tmp_path / "syami.db"
    index_directory(str(root), db_path=db_path)

    (root / "gone.txt").unlink()
    store = RecordingStore()
    index_directory(str(root), db_path=db_path, vector_store=store)

    # S4: hidden at once (a tombstone), its search data kept for a while in case it was moved.
    assert _live_filenames(db_path) == ["keep.txt"] and store.deleted == []
    import time

    from syami.application import absence
    from syami.application.reconciliation import ReconcileReport, _finish_tombstones

    index_directory(str(root), db_path=db_path, vector_store=store)  # the post-absence round
    connection = get_connection(db_path)
    try:
        _finish_tombstones(connection, store, ReconcileReport())
        assert store.deleted == []  # not yet: under the minimum time
        assert absence.finalize_due(connection, now=time.time() + absence.HOLD_MIN_SECONDS + 1) == 1
        connection.commit()
        _finish_tombstones(connection, store, ReconcileReport())
    finally:
        connection.close()
    assert _filenames(db_path) == ["keep.txt"]
    assert len(store.deleted) == 1
