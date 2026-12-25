"""Named workspaces (D-094).

A workspace is a named, persistent set of folder roots (each recursive), with its own exclusions.
Workspace membership is kept apart from file records:

- `workspaces` and `workspace_roots` say what each workspace covers. A folder may belong to several.
- `scan_scopes` (internal) are the folders the background lane scans: the smallest non-overlapping set
  covering every workspace root (`sync_scan_scopes`). Each file has one row and one set of vectors,
  shared by every workspace that covers it; nothing is indexed twice.
- Adding a root inside a scanned folder scans nothing new. Adding one that contains scanned folders
  re-points their files to it, without re-processing. A file's rows are deleted only when no remaining
  root covers it, so removing a root or a workspace never removes data another workspace needs, and
  never touches the files themselves.

The active workspace is stored in `meta` and scopes searches by default (`workspace_predicate`).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
import fnmatch
import logging
import os
import sqlite3
import time
from typing import Any

from syami.application.folders import FolderError, check_indexable_root, folder_key, true_case
from syami.infrastructure.database.db import Predicate, document_ids_where, get_connection, init_db
from syami.infrastructure.vector.errors import VectorStoreError

logger = logging.getLogger(__name__)

ACTIVE_KEY = "active_workspace"
MIGRATED_NAME = "My folders"
MAX_NAME_LENGTH = 40
RESERVED_NAMES = {"all"}  # `/search all` means every workspace


class WorkspaceError(ValueError):
    """A workspace request that cannot be done; the message is shown to the user."""


@dataclass(frozen=True)
class WorkspaceRoot:
    key: str  # normalised path (the form `documents.path` uses)
    path: str  # as spelled on disk, for display


@dataclass(frozen=True)
class Workspace:
    id: int
    name: str
    roots: tuple[WorkspaceRoot, ...]
    created_at: float

    @property
    def key(self) -> tuple[int, float]:
        """This workspace and no other: SQLite may give a removed one's id to the next one made."""
        return self.id, self.created_at


@dataclass(frozen=True)
class ScopeChanges:
    """What `sync_scan_scopes` changed in the scanned folders."""
    added: int = 0  # folders newly scanned
    merged: int = 0  # scanned folders folded into a containing one (their files kept, not re-indexed)
    removed: int = 0  # scanned folders no workspace needs any more
    documents_removed: int = 0  # files no workspace covers any more (records and vectors deleted)
    pending_vector_cleanup: int = 0  # of those, rows left as tombstones for the reconciler

    @property
    def changed(self) -> bool:
        return bool(self.added or self.merged or self.removed or self.documents_removed)


def inside(child: str, parent: str) -> bool:
    """Whether normalised `child` is `parent` or lies under it."""
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:  # different drives
        return False


def _prefix(key: str) -> str:
    return key if key.endswith(os.sep) else key + os.sep


# --- reading -----------------------------------------------------------------------------------------

def list_workspaces(db_path=None) -> list[Workspace]:
    init_db(db_path)
    connection = get_connection(db_path)
    try:
        roots: dict[int, list[WorkspaceRoot]] = {}
        for row in connection.execute("SELECT workspace_id, path, display_path FROM workspace_roots ORDER BY added_at, path"):
            roots.setdefault(row["workspace_id"], []).append(WorkspaceRoot(row["path"], row["display_path"]))
        return [Workspace(row["id"], row["name"], tuple(roots.get(row["id"], ())), row["created_at"])
                for row in connection.execute("SELECT id, name, created_at FROM workspaces ORDER BY id")]
    finally:
        connection.close()


def find_workspace(db_path, reference: str) -> Workspace:
    """A workspace by its list number (1-based) or its name (case-insensitive)."""
    workspaces = list_workspaces(db_path)
    text = reference.strip().strip('"')
    if text.isdigit() and 0 < int(text) <= len(workspaces):
        return workspaces[int(text) - 1]
    for workspace in workspaces:
        if workspace.name.casefold() == text.casefold():
            return workspace
    raise WorkspaceError(f"There is no workspace called '{text}'. /workspaces lists them.")


def active_workspace(db_path=None) -> Workspace | None:
    """The remembered active workspace; the first one if none is remembered (or it was removed)."""
    workspaces = list_workspaces(db_path)
    if not workspaces:
        return None
    connection = get_connection(db_path)
    try:
        row = connection.execute("SELECT value FROM meta WHERE key = ?", (ACTIVE_KEY,)).fetchone()
    finally:
        connection.close()
    if row is not None:
        for workspace in workspaces:
            if str(workspace.id) == row["value"]:
                return workspace
    return workspaces[0]


def set_active(db_path, workspace: Workspace) -> None:
    connection = get_connection(db_path)
    try:
        connection.execute("INSERT INTO meta (key, value) VALUES (?, ?) "
                           "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (ACTIVE_KEY, str(workspace.id)))
        connection.commit()
    finally:
        connection.close()


def _name_left_out(path: str, pattern: str, roots: str) -> bool:
    """Whether a name pattern matches the file, or a folder above it inside its workspace folder: the same reading
    as a scan's (ExclusionPolicy). `roots` are the workspace's folder prefixes, separated by "|"."""
    for prefix in roots.split("|"):
        if path.startswith(prefix):
            return any(fnmatch.fnmatch(part, pattern) for part in path[len(prefix):].split(os.sep))
    return False


def workspace_predicate(connection, workspace: Workspace) -> Predicate:
    """Live files inside one of the workspace's roots and not left out by its own exclusions or the owner's for
    every workspace (SQLite form; `documents.path` is normalised; to be used on this `connection`). A workspace
    with no roots matches nothing."""
    if not workspace.roots:
        return Predicate("0")
    covered, params = [], []
    for root in workspace.roots:
        prefix = _prefix(root.key)
        covered.append("substr(path, 1, ?) = ?")
        params += [len(prefix), prefix]
    clauses = ["(" + " OR ".join(covered) + ")"]
    for row in connection.execute("SELECT pattern, match_type FROM user_exclusions WHERE enabled = 1 "
                                  "AND (workspace_id = ? OR workspace_id IS NULL)", (workspace.id,)).fetchall():
        pattern = row["pattern"]
        if row["match_type"] == "directory":
            prefix = _prefix(folder_key(pattern))
            clauses.append("substr(path, 1, ?) <> ?")
            params += [len(prefix), prefix]
        elif row["match_type"] == "file":
            clauses.append("path <> ?")
            params.append(folder_key(pattern))
        else:
            connection.create_function("syami_name_left_out", 3, _name_left_out, deterministic=True)
            clauses.append("NOT syami_name_left_out(path, ?, ?)")
            params += [pattern, "|".join(_prefix(root.key) for root in workspace.roots)]
    return Predicate(" AND ".join(clauses), tuple(params))


def workspace_document_count(db_path, workspace: Workspace) -> int:
    connection = get_connection(db_path)
    try:
        predicate = workspace_predicate(connection, workspace)
        return connection.execute(f"SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND ({predicate.sql})",
                                  predicate.params).fetchone()[0]
    finally:
        connection.close()


def workspace_document_ids(db_path, workspace: Workspace) -> set[int]:
    """The live files the workspace includes (its folders minus what is left out of it)."""
    connection = get_connection(db_path)
    try:
        return document_ids_where(connection, workspace_predicate(connection, workspace))
    finally:
        connection.close()


# --- changing workspaces --------------------------------------------------------------------------------

def _valid_name(db_path, name: str, ignore_id: int | None = None) -> str:
    text = " ".join(name.split())
    if not text:
        raise WorkspaceError("Give the workspace a name.")
    if len(text) > MAX_NAME_LENGTH:
        raise WorkspaceError(f"Keep the name to {MAX_NAME_LENGTH} characters.")
    if text.casefold() in RESERVED_NAMES:
        raise WorkspaceError(f"'{text}' is reserved (/search all searches every workspace). Choose another name.")
    for workspace in list_workspaces(db_path):
        if workspace.name.casefold() == text.casefold() and workspace.id != ignore_id:
            raise WorkspaceError(f"There is already a workspace called '{workspace.name}'.")
    return text


def validate_root(db_path, path: str) -> WorkspaceRoot:
    """The folder as a workspace root, or WorkspaceError with the reason it cannot be one."""
    return _valid_root(db_path, path)


def _valid_root(db_path, path: str) -> WorkspaceRoot:
    text = path.strip().strip('"')
    if not text:
        raise WorkspaceError("Give the folder's path.")
    absolute = true_case(os.path.abspath(os.path.expanduser(text)))
    if not os.path.exists(absolute):
        raise WorkspaceError("That folder does not exist.")
    if not os.path.isdir(absolute):
        raise WorkspaceError("That is a file, not a folder.")
    try:
        check_indexable_root(db_path, absolute)
    except FolderError as error:
        raise WorkspaceError(str(error)) from None
    return WorkspaceRoot(folder_key(absolute), absolute)


def validate_left_out(path: str, roots: Sequence[str]) -> tuple[str, str]:
    """(match type, the path as spelled on disk) of a file or folder to leave out of a workspace that covers `roots`,
    or WorkspaceError with the reason it can't be."""
    text = path.strip().strip('"')
    absolute = true_case(os.path.abspath(os.path.expanduser(text))) if text else ""
    if not text or not os.path.exists(absolute):
        raise WorkspaceError("That file or folder does not exist.")
    key, keys = folder_key(absolute), [folder_key(root) for root in roots]
    if key in keys:
        raise WorkspaceError("That is one of the folders you chose. To leave all of it out, don't choose it.")
    if not any(inside(key, root) for root in keys):
        raise WorkspaceError("That isn't inside the folders you chose, so it isn't included anyway.")
    return ("directory" if os.path.isdir(absolute) else "file"), absolute


def with_left_out(chosen: Sequence[str], path: str) -> list[str]:
    """What is left out once `path` is too: a folder stands for everything in it, so nothing inside it is kept beside it.
    The same list when `path` was covered already."""
    key = folder_key(path)
    if any(inside(key, folder_key(kept)) for kept in chosen):
        return list(chosen)
    return [kept for kept in chosen if not inside(folder_key(kept), key)] + [path]


def create_workspace(db_path, name: str, paths: Sequence[str] = (), left_out: Sequence[str] = ()) -> Workspace:
    """Record a new workspace with its roots. Scanning them is the caller's next step
    (`sync_scan_scopes`, then the background lane).

    `left_out`: files and folders inside the roots to leave out of this workspace only. They are saved in the same
    transaction as the workspace, so no scan can ever see it without them."""
    init_db(db_path)
    text = _valid_name(db_path, name)
    roots: list[WorkspaceRoot] = []
    for path in paths:
        root = _valid_root(db_path, path)
        if any(inside(root.key, kept.key) for kept in roots):
            continue  # already covered by another root of this workspace
        roots = [kept for kept in roots if not inside(kept.key, root.key)] + [root]
    exclusions = [validate_left_out(path, [root.path for root in roots]) for path in left_out]
    connection = get_connection(db_path)
    try:
        now = time.time()
        workspace_id = connection.execute("INSERT INTO workspaces (name, created_at) VALUES (?, ?)",
                                          (text, now)).lastrowid
        for root in roots:
            connection.execute("INSERT INTO workspace_roots (workspace_id, path, display_path, added_at) "
                               "VALUES (?, ?, ?, ?)", (workspace_id, root.key, root.path, now))
        if exclusions:
            from syami.application.exclusion.policy import rules_changed

            connection.executemany("INSERT INTO user_exclusions (pattern, match_type, enabled, created_at, workspace_id) "
                                   "VALUES (?, ?, 1, ?, ?)",
                                   [(path, match_type, now, workspace_id) for match_type, path in dict.fromkeys(exclusions)])
            rules_changed(connection)
        connection.commit()
    except sqlite3.IntegrityError:  # the name was free a moment ago: another Syami window just took it
        raise WorkspaceError(f"There is already a workspace called '{text}'.") from None
    finally:
        connection.close()
    return next(w for w in list_workspaces(db_path) if w.id == workspace_id)


def rename_workspace(db_path, workspace: Workspace, name: str) -> Workspace:
    text = _valid_name(db_path, name, ignore_id=workspace.id)
    connection = get_connection(db_path)
    try:
        renamed = connection.execute("UPDATE workspaces SET name = ? WHERE id = ? AND created_at = ?",
                                     (text, *workspace.key)).rowcount
        connection.commit()
    except sqlite3.IntegrityError:
        raise WorkspaceError(f"There is already a workspace called '{text}'.") from None
    finally:
        connection.close()
    if not renamed:
        raise WorkspaceError(f"{workspace.name} was removed in another Syami window.")
    return next(w for w in list_workspaces(db_path) if w.id == workspace.id)


def add_root(db_path, workspace: Workspace, path: str) -> tuple[WorkspaceRoot, tuple[WorkspaceRoot, ...]]:
    """Add a folder to a workspace. Returns the new root and the workspace's roots it replaced (those
    inside it). A folder already covered by one of the workspace's roots is refused with the reason."""
    root = _valid_root(db_path, path)
    for existing in workspace.roots:
        if existing.key == root.key:
            raise WorkspaceError(f"That folder is already in {workspace.name}.")
        if inside(root.key, existing.key):
            raise WorkspaceError(f"It is already covered: it is inside {existing.path}, which is in {workspace.name}.")
    replaced = tuple(existing for existing in workspace.roots if inside(existing.key, root.key))
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _still_there(connection, workspace)
        for old in replaced:
            connection.execute("DELETE FROM workspace_roots WHERE workspace_id = ? AND path = ?", (workspace.id, old.key))
        connection.execute("INSERT INTO workspace_roots (workspace_id, path, display_path, added_at) VALUES (?, ?, ?, ?)",
                           (workspace.id, root.key, root.path, time.time()))
        connection.commit()
    except sqlite3.IntegrityError:  # another Syami window just added the same folder
        raise WorkspaceError(f"That folder is already in {workspace.name}.") from None
    finally:
        connection.close()
    return root, replaced


def find_root(workspace: Workspace, reference: str) -> WorkspaceRoot:
    text = reference.strip().strip('"')
    if text.isdigit() and 0 < int(text) <= len(workspace.roots):
        return workspace.roots[int(text) - 1]
    key = folder_key(os.path.expanduser(text))
    for root in workspace.roots:
        if root.key == key:
            return root
    raise WorkspaceError(f"That folder is not in {workspace.name}. /folders lists its folders.")


def remove_root(db_path, workspace: Workspace, reference: str) -> WorkspaceRoot:
    """Take a folder out of a workspace (its files stay on disk; `sync_scan_scopes` then removes index
    data that no workspace needs any more)."""
    root = find_root(workspace, reference)
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _still_there(connection, workspace)
        connection.execute("DELETE FROM workspace_roots WHERE workspace_id = ? AND path = ?", (workspace.id, root.key))
        _hide_unneeded(connection, db_path, [root.key])
        connection.commit()
    finally:
        connection.close()
    return root


def remove_workspace(db_path, workspace: Workspace) -> None:
    """Delete a workspace, its roots and its own exclusions. Files are never touched; index data still
    covered by another workspace is kept (`sync_scan_scopes`)."""
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        _still_there(connection, workspace)
        connection.execute("DELETE FROM user_exclusions WHERE workspace_id = ?", (workspace.id,))
        connection.execute("DELETE FROM workspace_roots WHERE workspace_id = ?", (workspace.id,))
        connection.execute("DELETE FROM workspaces WHERE id = ?", (workspace.id,))
        connection.execute("DELETE FROM meta WHERE key = ? AND value = ?", (ACTIVE_KEY, str(workspace.id)))
        _hide_unneeded(connection, db_path, [root.key for root in workspace.roots])
        connection.commit()
    finally:
        connection.close()


def _hide_unneeded(connection, db_path, keys: Sequence[str]) -> None:
    """After a workspace gave up these folders: hide the files in them that every workspace still covering them
    leaves out (only the one that left needed them). The caller commits."""
    from syami.application.exclusion.policy import ExclusionPolicy, hide_excluded, rules_changed

    policy = ExclusionPolicy(db_path, connection=connection)
    for key in keys:
        hide_excluded(connection, policy, "substr(d.path, 1, ?) = ?", (len(_prefix(key)), _prefix(key)),
                      defaults=False)
    rules_changed(connection)


# --- the scanned folders ------------------------------------------------------------------------------

def minimal_cover(keys: Sequence[str]) -> list[str]:
    """The roots not inside another root (duplicates removed), in a stable order."""
    unique = sorted(set(keys), key=lambda k: (len(k), k))
    cover: list[str] = []
    for key in unique:
        if not any(inside(key, kept) for kept in cover):
            cover.append(key)
    return sorted(cover)


def _still_there(connection, workspace: Workspace) -> None:
    """Refuse a change to a workspace another Syami window removed since it was read. Its id alone is not enough."""
    if connection.execute("SELECT 1 FROM workspaces WHERE id = ? AND created_at = ?", workspace.key).fetchone() is None:
        raise WorkspaceError(f"{workspace.name} was removed in another Syami window.")


def adopt_unowned_folders(db_path=None) -> Workspace | None:
    """With no workspace at all, scanned folders made outside a session (tools, older versions) become
    the roots of "My folders", as migration 8 does. Returns the workspace created, if any."""
    if list_workspaces(db_path):
        return None
    connection = get_connection(db_path)
    try:
        folders = [row["display_path"] or row["path"] for row in connection.execute(
            "SELECT path, display_path FROM scan_scopes WHERE enabled = 1 ORDER BY id")]
    finally:
        connection.close()
    if not folders:
        return None
    connection = get_connection(db_path)
    try:
        now = time.time()
        workspace_id = connection.execute("INSERT INTO workspaces (name, created_at) VALUES (?, ?)",
                                          (MIGRATED_NAME, now)).lastrowid
        for shown in folders:
            connection.execute("INSERT INTO workspace_roots (workspace_id, path, display_path, added_at) "
                               "VALUES (?, ?, ?, ?)", (workspace_id, folder_key(shown), shown, now))
        connection.commit()
    finally:
        connection.close()
    workspace = next(w for w in list_workspaces(db_path) if w.id == workspace_id)
    set_active(db_path, workspace)
    return workspace


def sync_scan_scopes(db_path, vector_store: Any | None, *, remove: bool = True,
                     defer_vectors: bool = False) -> ScopeChanges:
    """Make the scanned folders the minimal cover of every workspace root.

    With `remove=False` (the background lane's self-healing pass) it only adds and merges folders:
    index data is deleted only by an explicit change (a folder or a workspace removed).

    The caller holds the background lane's exclusive section, so no scan or batch runs meanwhile.
    Files under a folder that stays covered are never re-indexed: their rows move to the covering
    folder. Rows that no root covers any more are removed like a removed folder's (D-039): tombstone,
    delete vectors, delete the row; a failed vector deletion leaves the tombstone for the reconciler.

    With `defer_vectors` (a session that does not own the index, G1.1) nothing is written to LanceDB: removed
    rows stay as tombstones, which search already hides, and the owner's reconciler deletes their vectors and
    then the rows.
    """
    init_db(db_path)
    connection = get_connection(db_path)
    added = merged = removed_scopes = 0
    try:
        # The write lock first: a folder another window adds between reading the workspaces and reading the scanned
        # folders would otherwise look like one no workspace needs, and lose its files' index data.
        connection.execute("BEGIN IMMEDIATE")
        displays = {row["path"]: row["display_path"]
                    for row in connection.execute("SELECT path, display_path FROM workspace_roots")}
        desired = minimal_cover(list(displays))
        scopes = {row["path"]: (row["id"], bool(row["enabled"]))
                  for row in connection.execute("SELECT id, path, enabled FROM scan_scopes")}
        now = time.time()

        for key in desired:
            if key in scopes and scopes[key][1]:
                continue
            if key in scopes:  # removed earlier, rows maybe still waiting for vector cleanup: reuse it
                scope_id = scopes[key][0]
                connection.execute("UPDATE scan_scopes SET enabled = 1 WHERE id = ?", (scope_id,))
            else:
                scope_id = int(connection.execute(
                    "INSERT INTO scan_scopes (path, display_path, enabled, created_at) VALUES (?, ?, 1, ?)",
                    (key, displays.get(key), now)).lastrowid or 0)
            scopes[key] = (scope_id, True)
            added += 1
            for other, (other_id, enabled) in list(scopes.items()):
                if other == key or not enabled:
                    continue
                if inside(other, key):  # a scanned folder inside the new one: fold it in
                    connection.execute("UPDATE documents SET scope_id = ?, last_seen_scan_id = NULL WHERE scope_id = ?",
                                       (scope_id, other_id))
                    connection.execute("DELETE FROM scan_scopes WHERE id = ?", (other_id,))
                    del scopes[other]
                    merged += 1
                elif inside(key, other):  # the new folder inside a scanned one: take its files over
                    _move_rows_under(connection, other_id, key, scope_id)

        doomed = [(key, scope_id) for key, (scope_id, enabled) in scopes.items()
                  if enabled and key not in desired] if remove else []
        for key, scope_id in doomed:
            # Its files under a desired root were moved above; the rest are covered by no workspace.
            connection.execute("UPDATE scan_scopes SET enabled = 0 WHERE id = ?", (scope_id,))
            connection.execute("UPDATE documents SET deleted_at = ? WHERE scope_id = ? AND deleted_at IS NULL",
                               (now, scope_id))
            removed_scopes += 1
        connection.commit()
        documents_removed, pending = _delete_tombstoned(connection, [scope_id for _, scope_id in doomed], vector_store,
                                                        defer_vectors)
    finally:
        connection.close()
    from syami.application.folders import purge_removed_folders

    purge_removed_folders(db_path)
    changes = ScopeChanges(added, merged, removed_scopes, documents_removed, pending)
    if changes.changed:
        logger.info("Scanned folders updated: %d added, %d merged, %d removed; %d files removed from the index "
                    "(%d awaiting vector cleanup).", added, merged, removed_scopes, documents_removed, pending)
    return changes


def _move_rows_under(connection, from_scope: int, key: str, to_scope: int) -> None:
    prefix = _prefix(key)
    connection.execute("UPDATE documents SET scope_id = ?, last_seen_scan_id = NULL "
                       "WHERE scope_id = ? AND substr(path, 1, ?) = ?", (to_scope, from_scope, len(prefix), prefix))


def _delete_tombstoned(connection, scope_ids: Sequence[int], vector_store: Any | None,
                       defer_vectors: bool = False) -> tuple[int, int]:
    removed = pending = 0
    for scope_id in scope_ids:
        ids = [row["id"] for row in connection.execute(
            "SELECT id FROM documents WHERE scope_id = ? AND deleted_at IS NOT NULL ORDER BY id", (scope_id,))]
        if defer_vectors:
            pending += len(ids)
            continue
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
    return removed, pending


def root_folders(db_path, workspace: Workspace | None) -> list:
    """The workspace's folders as `/folders` shows them (application.folders.Folder): files indexed under
    each, and the last scan of the scanned folder that covers it."""
    if workspace is None:
        return []
    connection = get_connection(db_path)
    try:
        return root_folders_in(connection, workspace)
    finally:
        connection.close()


def root_folders_in(connection, workspace: Workspace) -> list:
    """`root_folders` on an open connection, so a caller can read the folders in the same snapshot as its other
    counts (status.workspace_progress)."""
    from syami.application.folders import SCOPE_PROGRESS_COLUMNS, Folder, progress_fields

    scopes = connection.execute(
        """
        SELECT s.id, s.path, """ + SCOPE_PROGRESS_COLUMNS + """
        FROM scan_scopes s WHERE s.enabled = 1
        """).fetchall()
    folders = []
    for number, root in enumerate(workspace.roots, 1):
        predicate = workspace_predicate(connection, replace(workspace, roots=(root,)))
        documents = connection.execute(f"SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND ({predicate.sql})",
                                       predicate.params).fetchone()[0]
        scope = next((s for s in scopes if inside(root.key, s["path"])), None)
        folders.append(Folder(scope["id"] if scope else number, root.path, root.key, True, documents,
                              scope["last_scan_at"] if scope else None,
                              scope["last_scan_status"] if scope else None,
                              scope["last_scan_outcome"] if scope else None,
                              **(progress_fields(scope) if scope else {})))
    return folders
