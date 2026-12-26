"""S2 scan lifecycle (IMPLEMENTATION_PLAN S2.2–S2.7, invariants 1, 2, 4; D-017, D-018, D-020)."""
import os
import pathlib
import shutil
import time

import pytest

from syami.application import indexing
from syami.application.indexing import index_directory
from syami.domain.document import ContentState, ExtractionStatus
from syami.infrastructure.database.db import (
    get_connection,
    get_documents_by_filename_key,
)
from syami.infrastructure.vector.errors import VectorStoreUnavailable


class RecordingStore:
    """Stand-in vector store that records calls; can be told to fail."""

    def __init__(self, fail_deletes=False, fail_updates=False):
        self.deleted = []
        self.updated = []
        self.fail_deletes = fail_deletes
        self.fail_updates = fail_updates

    def delete_documents(self, document_ids):
        if self.fail_deletes:
            raise VectorStoreUnavailable("simulated")
        self.deleted.extend(document_ids)

    def update_document_metadata(self, document_id, updates):
        if self.fail_updates:
            raise VectorStoreUnavailable("simulated")
        self.updated.append((document_id, updates))


def rows(db_path):
    connection = get_connection(db_path)
    try:
        return {
            row["filename"]: dict(row)
            for row in connection.execute("SELECT * FROM documents ORDER BY id")
        }
    finally:
        connection.close()


def last_scan(db_path):
    connection = get_connection(db_path)
    try:
        return dict(connection.execute("SELECT * FROM scan_sessions ORDER BY id DESC LIMIT 1").fetchone())
    finally:
        connection.close()


def mark_completed(db_path):
    """Simulate processing: it hashes the file (the scan does not, S5) and records it as indexed."""
    connection = get_connection(db_path)
    try:
        for row in connection.execute("SELECT id, path FROM documents WHERE processing_status = 'pending'").fetchall():
            digest = indexing.calculate_file_hash(row["path"])
            connection.execute(
                """
                UPDATE documents
                SET processing_status = 'completed',
                    content_state = 'content_indexed',
                    content_hash = ?,
                    indexed_content_hash = ?
                WHERE id = ?
                """,
                (digest, digest, row["id"]),
            )
        connection.commit()
    finally:
        connection.close()


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    return root, tmp_path / "syami.db"


# --- copies and moves (D-020, invariant 1) ---------------------------------

@pytest.mark.parametrize("copy_name", ["a_copy.txt", "zz_copy.txt"])
def test_copy_never_takes_the_originals_identity(tree, copy_name):
    root, db = tree
    (root / "report.txt").write_text("quarterly figures", encoding="utf-8")
    index_directory(str(root), db_path=db)
    mark_completed(db)
    original_id = rows(db)["report.txt"]["id"]

    shutil.copy2(root / "report.txt", root / copy_name)
    store = RecordingStore()
    index_directory(str(root), db_path=db, vector_store=store)

    result = rows(db)
    assert result["report.txt"]["id"] == original_id
    assert result["report.txt"]["processing_status"] == "completed"
    assert result[copy_name]["id"] != original_id
    assert result[copy_name]["processing_status"] == "pending"
    assert store.updated == [] and store.deleted == []


def test_move_to_another_folder_keeps_identity(tree):
    root, db = tree
    (root / "notes.txt").write_text("kalman filter", encoding="utf-8")
    index_directory(str(root), db_path=db)
    mark_completed(db)
    original_id = rows(db)["notes.txt"]["id"]

    (root / "archive").mkdir()
    os.rename(root / "notes.txt", root / "archive" / "notes.txt")
    store = RecordingStore()
    index_directory(str(root), db_path=db, vector_store=store)

    moved = rows(db)["notes.txt"]
    assert moved["id"] == original_id
    assert moved["processing_status"] == "completed"
    assert "archive" in moved["path"]
    assert [document_id for document_id, _ in store.updated] == [original_id]


def test_moving_one_of_two_identical_files_keeps_both_identities(tree):
    root, db = tree
    (root / "a.txt").write_text("same content", encoding="utf-8")
    (root / "b.txt").write_text("same content", encoding="utf-8")
    index_directory(str(root), db_path=db)
    ids = {name: row["id"] for name, row in rows(db).items()}

    os.rename(root / "a.txt", root / "c.txt")
    index_directory(str(root), db_path=db)

    result = rows(db)
    assert set(result) == {"b.txt", "c.txt"}
    assert result["b.txt"]["id"] == ids["b.txt"]
    assert result["c.txt"]["id"] == ids["a.txt"]


# --- scoped uncertainty (D-020, invariant 2) -------------------------------

def test_unreadable_file_protects_only_itself(tree, monkeypatch):
    root, db = tree
    (root / "locked.txt").write_text("locked", encoding="utf-8")
    (root / "gone.txt").write_text("gone", encoding="utf-8")
    index_directory(str(root), db_path=db)

    (root / "gone.txt").unlink()
    real_stat = os.stat

    def stat_failing_for_locked(path, *args, **kwargs):
        if os.path.basename(os.fspath(path)) == "locked.txt":
            raise PermissionError(13, "locked", os.fspath(path))
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", stat_failing_for_locked)  # the scanner reads each local file's record
    index_directory(str(root), db_path=db)
    monkeypatch.undo()

    assert set(rows(db)) == {"locked.txt"}  # the confirmed deletion still happened
    scan = last_scan(db)
    # Reported, not treated as clean: completed, with the unreadable path counted (D-094).
    assert scan["status"] == "completed" and scan["outcome"] == "unreadable" and scan["error_count"] == 1


def test_unlistable_subtree_protects_only_that_subtree(tree, monkeypatch):
    root, db = tree
    (root / "sub").mkdir()
    (root / "sub" / "inside.txt").write_text("inside", encoding="utf-8")
    (root / "gone.txt").write_text("gone", encoding="utf-8")
    index_directory(str(root), db_path=db)

    (root / "gone.txt").unlink()
    real_scandir = os.scandir

    def scandir_denying_sub(path="."):
        if os.path.basename(os.fspath(path)) == "sub":
            raise PermissionError(13, "Access is denied", os.fspath(path))
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir_denying_sub)
    index_directory(str(root), db_path=db)
    monkeypatch.undo()

    assert set(rows(db)) == {"inside.txt"}


def test_missing_root_fails_the_scan_without_deleting(tree):
    root, db = tree
    (root / "a.txt").write_text("a", encoding="utf-8")
    index_directory(str(root), db_path=db)

    shutil.rmtree(root)
    with pytest.raises(FileNotFoundError):
        index_directory(str(root), db_path=db)

    assert set(rows(db)) == {"a.txt"}
    assert last_scan(db)["status"] == "failed"


def test_newly_excluded_folder_is_removed_from_the_index(tree):
    root, db = tree
    (root / "private").mkdir()
    (root / "private" / "secret.txt").write_text("secret", encoding="utf-8")
    (root / "public.txt").write_text("public", encoding="utf-8")
    index_directory(str(root), db_path=db)

    connection = get_connection(db)
    connection.execute(
        "INSERT INTO user_exclusions (pattern, match_type, created_at) VALUES (?, 'directory', ?)",
        (str(root / "private"), time.time()),
    )
    connection.commit()
    connection.close()
    index_directory(str(root), db_path=db)

    assert set(rows(db)) == {"public.txt"}


# --- tombstones (D-016, invariant 4) ---------------------------------------

def test_failed_vector_delete_leaves_a_hidden_tombstone(tree):
    root, db = tree
    (root / "gone.txt").write_text("gone", encoding="utf-8")
    index_directory(str(root), db_path=db)
    (root / "gone.txt").unlink()

    index_directory(str(root), db_path=db, vector_store=RecordingStore(fail_deletes=True))

    tombstone = rows(db)["gone.txt"]
    assert tombstone["deleted_at"] is not None
    connection = get_connection(db)
    try:
        assert get_documents_by_filename_key(connection, "gone.txt") == []
    finally:
        connection.close()


def test_file_reappearing_at_a_tombstoned_path_is_revived(tree):
    root, db = tree
    (root / "back.txt").write_text("first", encoding="utf-8")
    index_directory(str(root), db_path=db)
    mark_completed(db)
    (root / "back.txt").unlink()
    index_directory(str(root), db_path=db, vector_store=RecordingStore(fail_deletes=True))
    assert rows(db)["back.txt"]["deleted_at"] is not None  # hidden, held (S4)

    (root / "back.txt").write_text("first", encoding="utf-8")
    index_directory(str(root), db_path=db, vector_store=RecordingStore())

    revived = rows(db)["back.txt"]
    assert revived["deleted_at"] is None
    # Back, with its search data kept (S4). Processing checks the bytes (S5) and reuses that data when they are
    # the same (tests/integration/test_absence.py).
    assert revived["processing_status"] == "pending" and revived["content_hash"] is None
    assert revived["indexed_content_hash"] is not None


def test_file_reappearing_with_other_bytes_is_read_again(tree):
    root, db = tree
    (root / "back.txt").write_text("first", encoding="utf-8")
    index_directory(str(root), db_path=db)
    mark_completed(db)
    (root / "back.txt").unlink()
    index_directory(str(root), db_path=db, vector_store=RecordingStore())

    (root / "back.txt").write_text("second, different", encoding="utf-8")
    index_directory(str(root), db_path=db, vector_store=RecordingStore())

    revived = rows(db)["back.txt"]
    assert revived["deleted_at"] is None and revived["processing_status"] == "pending"


def test_failed_vector_metadata_update_is_flagged_for_reconciliation(tree):
    root, db = tree
    (root / "old.txt").write_text("content", encoding="utf-8")
    index_directory(str(root), db_path=db)
    os.rename(root / "old.txt", root / "new.txt")

    index_directory(str(root), db_path=db, vector_store=RecordingStore(fail_updates=True))

    assert rows(db)["new.txt"]["vector_sync_pending"] == 1


# --- content states (D-017, D-018) -----------------------------------------

def test_content_change_marks_old_content_stale(tree):
    root, db = tree
    path = root / "doc.txt"
    path.write_text("version one", encoding="utf-8")
    index_directory(str(root), db_path=db)
    mark_completed(db)
    indexed_hash = rows(db)["doc.txt"]["content_hash"]

    time.sleep(0.05)
    path.write_text("version two, longer", encoding="utf-8")
    index_directory(str(root), db_path=db)

    row = rows(db)["doc.txt"]
    assert row["processing_status"] == "pending"
    assert row["content_state"] == ContentState.STALE_CONTENT.value
    assert row["indexed_content_hash"] == indexed_hash
    assert row["content_hash"] is None  # a change to check: processing hashes it (S5)


def test_unsupported_files_get_metadata_rows_without_hashing(tree, monkeypatch):
    root, db = tree
    (root / "clip.mp4").write_bytes(b"\xff\xd8 not really a jpeg")
    (root / "notes.md").write_text("# notes", encoding="utf-8")
    hashed = []
    real_hash = indexing.calculate_file_hash

    def recording_hash(path):
        hashed.append(os.path.basename(path))
        return real_hash(path)

    monkeypatch.setattr(indexing, "calculate_file_hash", recording_hash)
    index_directory(str(root), db_path=db)

    result = rows(db)
    assert hashed == []  # metadata-first (S5): processing hashes notes.md
    assert result["clip.mp4"]["processing_status"] == ExtractionStatus.UNSUPPORTED.value
    assert result["clip.mp4"]["content_state"] == ContentState.UNSUPPORTED.value
    assert result["clip.mp4"]["content_hash"] is None
    assert result["notes.md"]["processing_status"] == ExtractionStatus.PENDING.value


def test_display_path_keeps_original_case(tree):
    root, db = tree
    (root / "Quarterly Report.TXT").write_text("x", encoding="utf-8")
    index_directory(str(root), db_path=db)

    row = rows(db)["Quarterly Report.TXT"]
    assert row["display_path"].endswith("Quarterly Report.TXT")
    assert row["file_id"]


def test_scan_reports_counts(tree):
    root, db = tree
    (root / "a.txt").write_text("a", encoding="utf-8")
    report = index_directory(str(root), db_path=db)
    assert report.status == "completed"
    assert report.new == 1 and report.errors == 0


def test_metadata_change_is_recorded_as_a_change_to_check(tree):
    """A touched file is checked by processing (S5), which keeps its content when the bytes are the same and
    flags the copied modified time in LanceDB (D-049; tests/integration/test_metadata_first.py)."""
    root, db = tree
    path = root / "doc.txt"
    path.write_text("same content", encoding="utf-8")
    index_directory(str(root), db_path=db)
    mark_completed(db)
    stamp = time.time() + 60
    os.utime(path, (stamp, stamp))

    index_directory(str(root), db_path=db)

    row = rows(db)["doc.txt"]
    assert row["processing_status"] == "pending" and row["content_hash"] is None
    assert row["indexed_content_hash"] is not None


def test_move_sync_sends_copied_metadata_and_no_paths(tree):
    root, db = tree
    (root / "old_name.txt").write_text("content", encoding="utf-8")
    index_directory(str(root), db_path=db)
    os.rename(root / "old_name.txt", root / "new_name.txt")
    store = RecordingStore()

    index_directory(str(root), db_path=db, vector_store=store)

    [(_, updates)] = store.updated
    assert updates["extension"] == ".txt"
    assert set(updates) == {"extension", "size", "created_at", "modified_at"}  # no paths (D-016), no name


def test_moves_of_indexed_files_are_flagged_for_the_filename_check(tree):
    root, db = tree
    (root / "old_name.txt").write_text("content", encoding="utf-8")
    index_directory(str(root), db_path=db)
    mark_completed(db)
    os.rename(root / "old_name.txt", root / "new_name.txt")

    index_directory(str(root), db_path=db, vector_store=RecordingStore())

    assert rows(db)["new_name.txt"]["vector_sync_pending"] == 1
