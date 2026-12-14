"""The folders Syami indexes (M2): add, list and remove.

A folder is a scan scope (`scan_scopes`). Adding one records it; the session's background lane scans
it. Removing one takes its files out of Syami's index: the files themselves are never touched.

Rules:
- Folders do not overlap. A folder inside, or containing, one already added is refused with the
  reason, so every indexed file belongs to exactly one folder and removing a folder is unambiguous.
- Removal follows the scan's deletion path (D-039): rows are tombstoned, their vectors deleted, then
  the rows. A vector deletion that fails leaves the tombstone for the reconciler (D-016), and the
  folder stays disabled until its last row is gone (`purge_removed_folders`).
- The caller holds the background lane's exclusive section while removing, so no scan or processing
  batch runs on the folder at the same time.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
import os
import time
from typing import Any

from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.vector.errors import VectorStoreError

logger = logging.getLogger(__name__)


class FolderError(ValueError):
    """A folder that cannot be added or removed; the message is shown to the user."""


@dataclass(frozen=True)
class Folder:
    id: int
    path: str  # as the user gave it (or the stored key for folders added before M2)
    key: str  # normalised path; the key every scan uses
    enabled: bool
    documents: int
    last_scan_at: float | None
    last_scan_status: str | None
    last_scan_outcome: str | None = None  # completed | unreadable | stopped | failed | suspended | running (D-094)
    # Coverage and freshness (S7), beside the file counts, never folded into them:
    last_full_check_at: float | None = None  # when the latest sweep that reached its end started
    folders_to_list: int = 0  # subfolders the unfinished latest sweep has still to list (0 when it ended)
    recheck_due: bool = False  # the latest sweep was resumed after a break: what it listed before then is due again


# The columns `Folder` takes from a scan scope `s` (S7): shared by list_folders and workspaces.root_folders.
SCOPE_PROGRESS_COLUMNS = """
    (SELECT MAX(started_at) FROM scan_sessions x WHERE x.scope_id = s.id) AS last_scan_at,
    (SELECT status FROM scan_sessions x WHERE x.scope_id = s.id ORDER BY started_at DESC, id DESC LIMIT 1)
        AS last_scan_status,
    (SELECT outcome FROM scan_sessions x WHERE x.scope_id = s.id ORDER BY started_at DESC, id DESC LIMIT 1)
        AS last_scan_outcome,
    (SELECT MAX(started_at) FROM scan_sessions x WHERE x.scope_id = s.id AND x.status = 'completed')
        AS last_full_check_at,
    (SELECT COUNT(*) FROM scan_frontier f WHERE f.state = 'pending' AND f.scan_id =
        (SELECT id FROM scan_sessions x WHERE x.scope_id = s.id ORDER BY started_at DESC, id DESC LIMIT 1))
        AS folders_to_list,
    (SELECT x.status = 'completed' AND x.runs > 1 FROM scan_sessions x WHERE x.scope_id = s.id
        ORDER BY started_at DESC, id DESC LIMIT 1) AS recheck_due"""


def progress_fields(row) -> dict:
    """Folder's coverage and freshness fields from a row selected with SCOPE_PROGRESS_COLUMNS."""
    return {"last_full_check_at": row["last_full_check_at"], "folders_to_list": row["folders_to_list"] or 0,
            "recheck_due": bool(row["recheck_due"])}


@dataclass(frozen=True)
class FolderRemoval:
    folder: Folder
    documents_removed: int
    pending_vector_cleanup: int  # rows left as tombstones for the reconciler


def folder_key(path: str) -> str:
    """The normalised path a scan stores (application.indexing._normalize_path)."""
    return os.path.normcase(os.path.abspath(path))


def true_case(path: str) -> str:
    """The folder as it is spelled on disk (Windows reports the stored casing for an existing path).
    Only a casing difference is accepted: if resolving changes anything else (a junction or symbolic
    link pointing elsewhere), the path is kept as given."""
    try:
        resolved = os.path.realpath(path)
    except (OSError, ValueError):
        return path
    return resolved if os.path.normcase(resolved) == os.path.normcase(path) else path


def _display_path(key: str, stored: str | None, file_path: str | None) -> str:
    """How a folder is shown. Its current spelling on disk when it exists; otherwise the spelling
    stored when it was added; otherwise the spelling recorded for one of its files at the last scan;
    otherwise the normalised key."""
    if os.path.isdir(key):
        resolved = true_case(key)
        if resolved != key:
            return resolved
    return stored or _from_file(key, file_path) or key


def _from_file(key: str, file_path: str | None) -> str | None:
    """The folder's spelling taken from a file's recorded path inside it (`documents.display_path`)."""
    if file_path and os.path.normcase(file_path[:len(key)]) == key:
        return file_path[:len(key)]
    return None


def _inside(child: str, parent: str) -> bool:
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:  # different drives
        return False


def check_indexable_root(db_path, absolute: str) -> None:
    """Refuse a folder Syami must never index (D-094): the whole system drive, or a folder inside a
    mandatory safety exclusion (Windows, programs, application data, credentials, Syami's own data)."""
    from syami.application.exclusion.policy import ExclusionPolicy

    system_drive = os.environ.get("SystemDrive", "C:")
    if folder_key(absolute) == folder_key(system_drive + os.sep):
        raise FolderError("That is the whole system drive. Choose your user folder or specific folders instead.")
    if ExclusionPolicy(db_path).mandatory_rule(absolute) is not None:
        raise FolderError("That folder is always excluded for safety (Windows, installed programs, application "
                          "data or credentials), so it cannot be indexed.")


def list_folders(db_path=None, include_disabled: bool = False) -> list[Folder]:
    init_db(db_path)
    connection = get_connection(db_path)
    try:
        return list_folders_in(connection, include_disabled)
    finally:
        connection.close()


def list_folders_in(connection, include_disabled: bool = False) -> list[Folder]:
    """`list_folders` on an open connection, so a caller can read the folders in the same snapshot as its other
    counts (status.index_status)."""
    rows = connection.execute(
        """
        SELECT s.id, s.path, s.display_path, s.enabled,
               (SELECT COUNT(*) FROM documents d WHERE d.scope_id = s.id AND d.deleted_at IS NULL) AS documents,
               """ + SCOPE_PROGRESS_COLUMNS + """,
               (SELECT display_path FROM documents d WHERE d.scope_id = s.id AND d.display_path IS NOT NULL
                LIMIT 1) AS file_path
        FROM scan_scopes s ORDER BY s.id
        """).fetchall()
    folders = [Folder(r["id"], _display_path(r["path"], r["display_path"], r["file_path"]), r["path"],
                      bool(r["enabled"]), r["documents"], r["last_scan_at"], r["last_scan_status"],
                      r["last_scan_outcome"], **progress_fields(r)) for r in rows]
    return folders if include_disabled else [f for f in folders if f.enabled]


def add_folder(db_path, path: str) -> Folder:
    """Record a folder for indexing. Scanning it is the caller's next step (the background lane)."""
    text = path.strip().strip('"')
    if not text:
        raise FolderError("Give the folder's path.")
    absolute = true_case(os.path.abspath(os.path.expanduser(text)))
    if not os.path.exists(absolute):
        raise FolderError("That folder does not exist.")
    if not os.path.isdir(absolute):
        raise FolderError("That is a file, not a folder.")
    init_db(db_path)
    check_indexable_root(db_path, absolute)
    key = folder_key(absolute)
    for existing in list_folders(db_path, include_disabled=True):
        if existing.key == key:
            if existing.enabled:
                raise FolderError("That folder is already indexed.")
            # Removed, but some of its rows still wait for vector cleanup (the reconciler finishes
            # them); re-adding now could meet those tombstones.
            raise FolderError("That folder is still being removed from the index. Try again after the next "
                              "background cycle (/status shows it).")
        if not existing.enabled:
            continue
        if _inside(key, existing.key):
            raise FolderError(f"It is already covered: it is inside {existing.path}.")
        if _inside(existing.key, key):
            raise FolderError(f"It contains a folder already indexed ({existing.path}). Remove that one first, "
                              "then add this one.")
    connection = get_connection(db_path)
    try:
        connection.execute(
            "INSERT INTO scan_scopes (path, display_path, enabled, created_at) VALUES (?, ?, 1, ?)",
            (key, absolute, time.time()))
        connection.commit()
    finally:
        connection.close()
    return next(f for f in list_folders(db_path) if f.key == key)


def find_folder(db_path, reference: str) -> Folder:
    """A folder by its list number (1-based, as `list_folders` orders them) or by its path."""
    folders = list_folders(db_path)
    text = reference.strip().strip('"')
    if text.isdigit():
        index = int(text) - 1
        if 0 <= index < len(folders):
            return folders[index]
        raise FolderError(f"There is no folder {text}. /folders lists them.")
    key = folder_key(text)
    for folder in folders:
        if folder.key == key:
            return folder
    raise FolderError("That folder is not indexed. /folders lists the indexed ones.")


def remove_folder(db_path, reference: str, vector_store: Any | None) -> FolderRemoval:
    """Take a folder and its files out of the index. The files on disk are not touched."""
    folder = find_folder(db_path, reference)
    connection = get_connection(db_path)
    try:
        connection.execute("UPDATE scan_scopes SET enabled = 0 WHERE id = ?", (folder.id,))
        connection.execute("UPDATE documents SET deleted_at = ? WHERE scope_id = ? AND deleted_at IS NULL",
                           (time.time(), folder.id))
        connection.commit()
        ids = [r["id"] for r in connection.execute(
            "SELECT id FROM documents WHERE scope_id = ? AND deleted_at IS NOT NULL ORDER BY id", (folder.id,))]
        removed = pending = 0
        for document_id in ids:
            if vector_store is not None:
                try:
                    vector_store.delete_document(document_id)
                except VectorStoreError as error:
                    pending += 1
                    logger.warning("Vectors of document %s not deleted (%s); tombstone kept.",
                                   document_id, type(error).__name__)
                    continue
            connection.execute("DELETE FROM documents WHERE id = ? AND deleted_at IS NOT NULL", (document_id,))
            removed += 1
        connection.commit()
    finally:
        connection.close()
    purge_removed_folders(db_path)
    logger.info("Folder %s removed from the index: %d files, %d awaiting vector cleanup.",
                folder.id, removed, pending)
    return FolderRemoval(folder, removed, pending)


def purge_removed_folders(db_path=None) -> int:
    """Delete removed (disabled) folders that no longer have any rows. Returns how many."""
    connection = get_connection(db_path)
    try:
        ids = [r["id"] for r in connection.execute(
            "SELECT id FROM scan_scopes s WHERE enabled = 0 "
            "AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.scope_id = s.id)")]
        for scope_id in ids:
            connection.execute("DELETE FROM scan_scopes WHERE id = ?", (scope_id,))
        connection.commit()
    finally:
        connection.close()
    return len(ids)
