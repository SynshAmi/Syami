"""Folder scanning and lifecycle reconciliation in SQLite (IMPLEMENTATION_PLAN S2).

Rules this module implements (D-017, D-018, D-020, IMPLEMENTATION_PLAN §4):

- Every file in a scanned folder gets a metadata row. Only content-indexed
  types are queued for extraction.
- Metadata-first discovery (S5): the walk reads no file contents. A new file,
  or one whose size, date or file identity changed, is recorded with no content
  hash and queued; processing hashes it, and keeps the search data it already
  has when the bytes turn out to be the ones indexed. A file whose size, date
  and identity are unchanged is not read again (as before).
- A file that was not seen is deleted only when its absence is confirmed: its
  path no longer exists and no scan error covers it, or it is now excluded.
  Anything uncertain is kept and reported.
- Moves are resolved after the walk, so walk order never matters: file
  identity first; content hash only for confirmed-absent rows with a unique
  match on both sides (a new file is hashed for this only when a vanished row
  of the same size could match it). A copy never takes the original's identity.
- A confirmed-absent row that no move explains is hidden but held (S4,
  absence.py): a later scan of any folder that finds the same file identity
  moves it there and reuses its search data; it is cleaned up only after
  every folder on that volume was scanned again.
- SQLite is committed first. LanceDB is updated afterwards on a best-effort
  basis; failures leave a tombstone or a `vector_sync_pending` flag for the
  reconciler.
"""
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
import logging
import os
import time
from typing import Any

from syami.application import absence
from syami.application.exclusion.policy import ExclusionPolicy, exclusion_generation, hide_excluded
from syami.domain.document import (
    CONTENT_INDEXED_EXTENSIONS,
    ContentState,
    ExtractionStatus,
)
from syami.domain.search import generate_identity_keys
from syami.infrastructure.database.db import (
    get_connection,
    index_write,
    init_db,
)
from syami.infrastructure.filesystem.hasher import calculate_file_hash
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.filesystem.scanner import FileMetadata, check_root, directory_identity, list_directory
from syami.infrastructure.vector.errors import VectorStoreError
from syami.infrastructure.vector.schema import PROJECTION_COLUMNS, projection


logger = logging.getLogger(__name__)

# A scan commits and reaches a checkpoint at least this often (D-094): a user turn, a pause or a stop
# waits for at most one batch (plus the file in hand), never for a whole folder.
BATCH_SECONDS = 0.5
BATCH_ENTRIES = 500
# A sweep stopped longer ago than this starts again instead of resuming (its early listings are too old to finish
# on: a fresh sweep is the revalidation round).
RESUME_MAX_SECONDS = 7 * 24 * 3600.0


# --- result and resolution types -------------------------------------------

@dataclass
class ScanReport:
    scan_id: int
    status: str = "running"  # completed | failed (stopped part-way, or aborted by an error) | running (suspended)
    # completed | unreadable (completed, but some paths could not be read; rows under them kept) |
    # stopped (the lane stopped it at a checkpoint; it resumes) | suspended (its time slice ended; it resumes) |
    # failed (an error aborted it)
    outcome: str = "running"
    resumed: bool = False  # this run continued a sweep an earlier run started (S6)
    links_skipped: int = 0  # junctions, symbolic links and mount points not followed (D-094)
    cloud_only: int = 0  # cloud-only placeholders recorded from metadata only, never read (D-094)
    new: int = 0
    unchanged: int = 0
    metadata_updated: int = 0
    content_changed: int = 0
    moved: int = 0
    deleted: int = 0
    held: int = 0  # confirmed absent, hidden, search data kept in case it moved (S4)
    kept_uncertain: int = 0  # not seen, but absence not confirmed
    errors: int = 0
    vector_sync_failures: int = 0
    # Paths left out by each exclusion rule this scan (rule id -> folders or files skipped). A
    # skipped folder counts once; its contents are not visited (D-051).
    excluded: dict[str, int] = field(default_factory=dict)


@dataclass
class NewFile:
    path: str  # normalised path
    file_id: str | None
    content_hash: str | None  # None unless hashed for move matching (S5: the walk reads no contents)
    metadata: FileMetadata | None


@dataclass
class VanishedRow:
    id: int
    path: str
    file_id: str | None
    content_hash: str | None
    indexed_content_hash: str | None = None
    size: float | None = None  # as recorded: a move keeps the content only if size and date are unchanged
    modified_at: float | None = None


@dataclass
class Move:
    document_id: int
    new_file: NewFile


def resolve_moves(
    new_files: list[NewFile],
    vanished: list[VanishedRow],
    hash_of: Callable[[NewFile], str | None] | None = None,
) -> tuple[list[Move], list[NewFile], list[VanishedRow]]:
    """Match new paths to confirmed-absent rows (D-020).

    1. Same file identity -> move (identity must be unique among the rows).
    2. Otherwise, same content hash -> move, only if exactly one absent row
       and exactly one new file share that hash. A new file without a hash is
       hashed by `hash_of` only when an unmatched absent row of its size has one
       (S5: nothing else is read).
    Everything else stays a new file or a deletion.
    Returns (moves, unmatched new files, unmatched vanished rows).
    """
    moves: list[Move] = []
    matched_rows: set[int] = set()

    identity_counts = Counter(row.file_id for row in vanished if row.file_id)
    rows_by_identity = {
        row.file_id: row
        for row in vanished
        if row.file_id and identity_counts[row.file_id] == 1
    }

    unmatched_new: list[NewFile] = []
    for new_file in new_files:
        row = rows_by_identity.get(new_file.file_id) if new_file.file_id else None
        if row is not None and row.id not in matched_rows:
            moves.append(Move(row.id, new_file))
            matched_rows.add(row.id)
        else:
            unmatched_new.append(new_file)

    rows_by_hash: dict[str, list[VanishedRow]] = defaultdict(list)
    for row in vanished:
        if row.id not in matched_rows and row.content_hash:
            rows_by_hash[row.content_hash].append(row)

    if hash_of is not None:
        sizes = {float(row.size) for rows in rows_by_hash.values() for row in rows if row.size is not None}
        for new_file in unmatched_new:
            if (not new_file.content_hash and new_file.metadata is not None
                    and float(new_file.metadata.size) in sizes):
                new_file.content_hash = hash_of(new_file)

    new_by_hash: dict[str, list[NewFile]] = defaultdict(list)
    for new_file in unmatched_new:
        if new_file.content_hash:
            new_by_hash[new_file.content_hash].append(new_file)

    moved_by_hash: set[int] = set()
    for content_hash, rows in rows_by_hash.items():
        candidates = new_by_hash.get(content_hash, [])
        if len(rows) == 1 and len(candidates) == 1:
            moves.append(Move(rows[0].id, candidates[0]))
            matched_rows.add(rows[0].id)
            moved_by_hash.add(id(candidates[0]))

    unmatched_new = [f for f in unmatched_new if id(f) not in moved_by_hash]
    unmatched_rows = [row for row in vanished if row.id not in matched_rows]
    return moves, unmatched_new, unmatched_rows


# --- helpers -----------------------------------------------------------------

def _normalize_path(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


class _ScanErrors:
    """Paths whose state is uncertain because they could not be read."""

    def __init__(self) -> None:
        self.directories: set[str] = set()
        self.files: set[str] = set()

    def record(self, path: str, is_directory: bool) -> None:
        normalized = _normalize_path(path)
        (self.directories if is_directory else self.files).add(normalized)

    def covers(self, normalized_path: str) -> bool:
        if normalized_path in self.files:
            return True
        for directory in self.directories:
            prefix = directory.rstrip(os.sep) + os.sep
            if normalized_path == directory or normalized_path.startswith(prefix):
                return True
        return False


def _presence(normalized_path: str) -> str:
    """'present', 'absent' (confirmed), or 'unknown'."""
    try:
        os.stat(normalized_path)
        return "present"
    except (FileNotFoundError, NotADirectoryError):
        return "absent"
    except OSError:
        return "unknown"


def _metadata(new_file: NewFile) -> FileMetadata:
    # Files found during a scan always carry metadata; only tests build NewFile without it.
    if new_file.metadata is None:
        raise ValueError(f"NewFile for {new_file.path!r} has no metadata")
    return new_file.metadata


def _is_content_indexed(extension: str) -> bool:
    return extension.lower() in CONTENT_INDEXED_EXTENSIONS


def _needs_processing_fields(content_indexed: bool, has_indexed_content: bool) -> dict[str, Any]:
    if not content_indexed:
        return {
            "processing_status": ExtractionStatus.UNSUPPORTED.value,
            "content_state": ContentState.UNSUPPORTED.value,
            "content_state_reason": None,
        }
    return {
        "processing_status": ExtractionStatus.PENDING.value,
        "processing_error": None,
        "processing_started_at": None,
        "processed_at": None,
        "attempt_count": 0,
        "next_attempt_at": None,
        # Old chunks are retained, but no longer current (D-017).
        "content_state": ContentState.STALE_CONTENT.value if has_indexed_content else None,
        "content_state_reason": None,
    }


def _reads_content(file: FileMetadata) -> bool:
    """Whether this file's content is read (by processing; the scan only for move matching): a content-indexed
    type stored on this device. A cloud-only placeholder is never read, since reading it downloads it (D-094)."""
    return _is_content_indexed(file.extension) and not file.cloud_only


def _processing_fields(file: FileMetadata, has_indexed_content: bool) -> dict[str, Any]:
    """Processing fields for a seen file. A cloud-only document is not queued: it is findable by name
    and metadata (`cloud_only`), and any earlier extraction becomes stale. Once the file is local, its
    missing hash makes the next scan queue it."""
    if file.cloud_only and _is_content_indexed(file.extension):
        return {
            "processing_status": ExtractionStatus.UNSUPPORTED.value,
            "processing_error": None,
            "content_state": (ContentState.STALE_CONTENT.value if has_indexed_content
                              else ContentState.METADATA_ONLY.value),
            "content_state_reason": "cloud_only",
        }
    return _needs_processing_fields(_is_content_indexed(file.extension), has_indexed_content)


def _file_fields(file: FileMetadata, normalized_path: str, scope_id: int, scan_id: int) -> dict[str, Any]:
    filename_key, stem_key, path_key = generate_identity_keys(normalized_path)
    return {
        "path": normalized_path,
        "display_path": file.path,
        "filename": file.filename,
        "extension": file.extension,
        "size": file.size,
        "created_at": file.created_at,
        "modified_at": file.modified_at,
        "file_id": file.file_id,
        "filename_key": filename_key,
        "stem_key": stem_key,
        "path_key": path_key,
        "scope_id": scope_id,
        "last_seen_scan_id": scan_id,
    }


# Column names are fixed by this module, never taken from input.
_UPDATABLE_COLUMNS = frozenset({
    "path", "display_path", "filename", "extension", "size", "created_at",
    "modified_at", "file_id", "filename_key", "stem_key", "path_key", "scope_id",
    "last_seen_scan_id", "content_hash", "processing_status", "processing_error",
    "processing_started_at", "processed_at", "attempt_count", "next_attempt_at",
    "content_state", "content_state_reason", "deleted_at", "vector_sync_pending",
})


def _update(connection, document_id: int, values: dict[str, Any]) -> None:
    unknown = set(values) - _UPDATABLE_COLUMNS
    if unknown:
        raise ValueError(f"Unexpected columns: {sorted(unknown)}")
    assignments = ", ".join(f"{column} = ?" for column in values)
    connection.execute(
        f"UPDATE documents SET {assignments} WHERE id = ?",
        (*values.values(), document_id),
    )


def _insert(connection, values: dict[str, Any]) -> int:
    unknown = set(values) - _UPDATABLE_COLUMNS
    if unknown:
        raise ValueError(f"Unexpected columns: {sorted(unknown)}")
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    cursor = connection.execute(
        f"INSERT INTO documents ({columns}) VALUES ({placeholders})",
        tuple(values.values()),
    )
    return cursor.lastrowid


def _vector_projection(file: FileMetadata) -> dict[str, Any]:
    # The copied metadata only (D-049); no paths (D-016). The filename text and its vector are
    # rewritten together by the reconciler, which re-embeds only if the name actually changed.
    copy = projection(file.filename, file.extension, file.size, file.created_at, file.modified_at)
    return {key: copy[key] for key in PROJECTION_COLUMNS}


def _get_or_create_scope(connection, root_path: str, display_path: str | None = None) -> int:
    existing = connection.execute(
        "SELECT id FROM scan_scopes WHERE path = ?",
        (root_path,),
    ).fetchone()

    if existing is not None:
        return existing["id"]

    cursor = connection.execute(
        "INSERT INTO scan_scopes (path, display_path, enabled, created_at) VALUES (?, ?, 1, ?)",
        (root_path, display_path, time.time()),
    )
    return cursor.lastrowid


def _create_scan_session(connection, scope_id: int) -> int:
    cursor = connection.execute(
        "INSERT INTO scan_sessions (scope_id, started_at, status) VALUES (?, ?, 'running')",
        (scope_id, time.time()),
    )
    connection.commit()
    return cursor.lastrowid


def _finish_scan_session(connection, scan_id: int, status: str, error_count: int, outcome: str) -> None:
    connection.execute(
        """
        UPDATE scan_sessions
        SET status = ?, completed_at = ?, error_count = ?, outcome = ?
        WHERE id = ?
        """,
        (status, time.time(), error_count, outcome, scan_id),
    )


def _resume_or_start_sweep(connection, scope_id: int) -> tuple[int, bool]:
    """The folder's sweep to continue (S6): its latest scan session, if it stopped or was suspended part-way less
    than RESUME_MAX_SECONDS ago and still has folders to visit. Otherwise a new session. Returns (id, resumed).
    Frontier rows of the folder's other sessions are dropped (an abandoned sweep keeps nothing)."""
    latest = connection.execute(
        "SELECT id, status, outcome, started_at FROM scan_sessions WHERE scope_id = ? ORDER BY id DESC LIMIT 1",
        (scope_id,)).fetchone()
    resumable = (
        latest is not None and latest["status"] != "completed"
        and latest["outcome"] in ("stopped", "suspended", "running")
        and latest["started_at"] > time.time() - RESUME_MAX_SECONDS
        and connection.execute("SELECT 1 FROM scan_frontier WHERE scan_id = ? AND state = 'pending' LIMIT 1",
                               (latest["id"],)).fetchone() is not None)
    if resumable:
        connection.execute(
            "UPDATE scan_sessions SET status = 'running', outcome = 'running', completed_at = NULL, runs = runs + 1 "
            "WHERE id = ?", (latest["id"],))
        scan_id = latest["id"]
    else:
        scan_id = _create_scan_session(connection, scope_id)
    connection.execute(
        "DELETE FROM scan_frontier WHERE scan_id IN (SELECT id FROM scan_sessions WHERE scope_id = ? AND id != ?)",
        (scope_id, scan_id))
    connection.commit()
    return scan_id, resumable


class _Frontier:
    """A sweep's folders to visit and read errors, in SQLite (S6, migration 13). Writes join the scan's
    transaction: a folder's `listed` mark commits with the files of its listing."""

    def __init__(self, connection, scan_id: int) -> None:
        self._connection, self._scan_id = connection, scan_id
        self._preferred: tuple[str, list[Any]] | None = None

    def prefer(self, roots: list[str], ancestors: list[str]) -> None:
        """List these folders (normalised keys) first: the active workspace's roots inside this sweep's folder,
        everything beneath them, and the folders leading to them (S7). Only the order changes: every pending folder
        is still listed before the sweep ends."""
        if not roots:
            self._preferred = None
            return
        column = "lower(path)" if os.path.normcase("A") == "a" else "path"  # keys are case-folded on Windows
        clauses, params = [], []
        for root in roots:
            clauses.append(f"{column} = ? OR substr({column}, 1, ?) = ?")
            params += [root, len(root) + 1, root + os.sep]
        if ancestors:
            clauses.append(f"{column} IN ({', '.join('?' * len(ancestors))})")
            params += ancestors
        self._preferred = (" OR ".join(clauses), params)

    def add_root(self, path: str) -> None:
        self._connection.execute("INSERT OR IGNORE INTO scan_frontier (scan_id, path, state) VALUES (?, ?, 'pending')",
                                 (self._scan_id, path))

    def next_pending(self) -> str | None:
        """The most recently added pending folder (depth first, in listing order, as the in-memory walk was);
        a preferred one first, while any is pending."""
        if self._preferred is not None:
            clause, params = self._preferred
            row = self._connection.execute(
                f"SELECT path FROM scan_frontier WHERE scan_id = ? AND state = 'pending' AND ({clause}) "
                "ORDER BY id DESC LIMIT 1", (self._scan_id, *params)).fetchone()
            if row is not None:
                return row["path"]
            # None is left, and none can be added: only a preferred folder's listing leads to another one.
            self._preferred = None
        row = self._connection.execute(
            "SELECT path FROM scan_frontier WHERE scan_id = ? AND state = 'pending' ORDER BY id DESC LIMIT 1",
            (self._scan_id,)).fetchone()
        return row["path"] if row else None

    def identity_listed(self, identity: str, path: str) -> bool:
        """Another path of the same folder (by volume and file index) was listed already: a loop."""
        return self._connection.execute(
            "SELECT 1 FROM scan_frontier WHERE scan_id = ? AND identity = ? AND path != ? AND state = 'listed' LIMIT 1",
            (self._scan_id, identity, path)).fetchone() is not None

    def finish(self, path: str, identity: str | None, folders: list[str], failed: bool) -> None:
        self._connection.execute("UPDATE scan_frontier SET state = ?, identity = ? WHERE scan_id = ? AND path = ?",
                                 ("error" if failed else "listed", identity, self._scan_id, path))
        self._connection.executemany(
            "INSERT OR IGNORE INTO scan_frontier (scan_id, path, state) VALUES (?, ?, 'pending')",
            [(self._scan_id, folder) for folder in reversed(folders)])

    def record_error(self, path: str, is_directory: bool) -> None:
        if is_directory:
            self._connection.execute(
                "INSERT INTO scan_frontier (scan_id, path, state) VALUES (?, ?, 'error') "
                "ON CONFLICT (scan_id, path) DO UPDATE SET state = 'error'", (self._scan_id, path))
        else:
            self._connection.execute(
                "INSERT OR IGNORE INTO scan_frontier (scan_id, path, state) VALUES (?, ?, 'file_error')",
                (self._scan_id, path))

    def errors(self) -> list[tuple[str, bool]]:
        return [(row["path"], row["state"] == "error") for row in self._connection.execute(
            "SELECT path, state FROM scan_frontier WHERE scan_id = ? AND state IN ('error', 'file_error')",
            (self._scan_id,))]

    def error_count(self) -> int:
        return self._connection.execute(
            "SELECT COUNT(*) FROM scan_frontier WHERE scan_id = ? AND state IN ('error', 'file_error')",
            (self._scan_id,)).fetchone()[0]

    def clear(self) -> None:
        self._connection.execute("DELETE FROM scan_frontier WHERE scan_id = ?", (self._scan_id,))


def _workspace_focus(connection, root_key: str) -> tuple[list[str], list[str]]:
    """The active workspace's roots strictly inside this folder (normalised keys), and the folders from this
    folder down to each one's parent: the part of the sweep to list first (S7). Empty when the workspace covers
    the whole folder, lies elsewhere, or there is none."""
    rows = connection.execute(
        "SELECT path FROM workspace_roots WHERE workspace_id = COALESCE("
        "(SELECT w.id FROM workspaces w JOIN meta m ON m.key = 'active_workspace' "
        "AND w.id = CAST(m.value AS INTEGER)), (SELECT MIN(id) FROM workspaces))").fetchall()
    roots, ancestors = [], set()
    for row in rows:
        key = row["path"].rstrip(os.sep) if len(row["path"]) > 3 else row["path"]
        try:
            if key == root_key or os.path.commonpath([key, root_key]) != root_key:
                continue
        except ValueError:  # another drive
            continue
        roots.append(key)
        parent = os.path.dirname(key)
        while parent and parent != key:
            ancestors.add(parent)
            if parent == root_key:
                break
            key, parent = parent, os.path.dirname(parent)
    return roots, sorted(ancestors)


def close_interrupted_scans(connection, started_before: float) -> int:
    """Owner start-up recovery (G1.4): scan sessions left `running` by a process that ended without finishing
    them (a kill) are recorded as `failed` with outcome `stopped`, as a scan stopped part-way is. Their committed
    batches stay. Only sessions started before `started_before` (the moment this process became the owner) are
    touched. The caller commits. Returns the count."""
    return connection.execute(
        "UPDATE scan_sessions SET status = 'failed', outcome = 'stopped', completed_at = ? "
        "WHERE status = 'running' AND started_at < ?",
        (time.time(), started_before),
    ).rowcount


# --- per-file handling during the walk ---------------------------------------

def _record_seen_file(connection, file: FileMetadata, scope_id: int, scan_id: int) -> str | NewFile:
    """Update the row for a file seen on disk, or describe it as new. Reads no file contents (S5).

    Returns an outcome name, or a NewFile to be resolved after the walk.
    """
    normalized_path = _normalize_path(file.path)
    content_indexed = _reads_content(file)  # read by processing (never a cloud-only placeholder)

    existing = connection.execute(
        """
        SELECT id, size, modified_at, file_id, content_hash, indexed_content_hash, deleted_at, extension,
               processing_status, indexed_filename_version
        FROM documents
        WHERE path = ?
        """,
        (normalized_path,),
    ).fetchone()

    if existing is None:
        return NewFile(path=normalized_path, file_id=file.file_id, content_hash=None, metadata=file)

    fields = _file_fields(file, normalized_path, scope_id, scan_id)

    if existing["deleted_at"] is not None:
        if absence.is_held(connection, existing["id"]):
            # Back where it was (S4): its search data was kept. Processing hashes the file (never judged by size
            # and date) and keeps that data when the bytes are the ones it was built from (S5).
            absence.release(connection, existing["id"])
        # A tombstoned path in use again: checked like a changed file (its rows are reused only if still there).
        _update(connection, existing["id"], {
            **fields,
            "deleted_at": None,
            "content_hash": None,
            **_processing_fields(file, existing["indexed_content_hash"] is not None),
        })
        return "content_changed"

    metadata_changed = (
        float(existing["size"]) != float(file.size)
        or float(existing["modified_at"]) != float(file.modified_at)
        # Another file now at this path with the same size and date (replaced, or restored from a copy): checked.
        or (file.file_id is not None and existing["file_id"] is not None and file.file_id != existing["file_id"])
    )

    if (not metadata_changed and content_indexed and existing["content_hash"] is None
            and existing["processing_status"] == ExtractionStatus.UNSUPPORTED.value):
        # A type that gained an extractor (D-051), or a cloud-only file now on this device (D-094): queue it.
        # A file already waiting for processing (no hash yet, S5) is left as it is.
        _update(connection, existing["id"], {
            **fields,
            **_needs_processing_fields(True, existing["indexed_content_hash"] is not None),
        })
        return "content_changed"

    if not metadata_changed:
        _update(connection, existing["id"], {
            "last_seen_scan_id": scan_id,
            "scope_id": scope_id,
            "display_path": file.path,
            # A cloud-only file is not opened, so its identity is unknown: keep the recorded one.
            **({"file_id": file.file_id} if file.file_id is not None else {}),
        })
        return "unchanged"

    # The copied metadata in LanceDB (D-049) is now stale; the reconciler repairs flagged rows.
    # A file found by name only (no content read, D-122) has a filename row too.
    sync = ({"vector_sync_pending": 1} if existing["indexed_content_hash"] is not None
            or existing["indexed_filename_version"] is not None else {})

    if file.cloud_only and _is_content_indexed(file.extension):
        # Changed in the cloud: its content cannot be checked without downloading it. Earlier rows go
        # stale, and the missing hash makes the scan after it becomes local index it again (D-094).
        _update(connection, existing["id"], {
            **fields, **sync, "content_hash": None,
            **_processing_fields(file, existing["indexed_content_hash"] is not None),
        })
        return "content_changed"

    if not content_indexed:
        _update(connection, existing["id"], {**fields, **sync})
        return "metadata_updated"

    # The size, date or identity changed. Not read here (S5): recorded as a change to check. The live rows stop
    # being admitted (the hash no longer matches theirs); processing hashes the file and keeps them, without
    # reading it again, when the bytes are the same (and then flags their copied size and date for repair).
    _update(connection, existing["id"], {
        **fields,
        "content_hash": None,
        **_needs_processing_fields(True, existing["indexed_content_hash"] is not None),
    })
    return "content_changed"


# --- end-of-scan reconciliation ----------------------------------------------

def _insert_new(connection, new_file: NewFile, scope_id: int, scan_id: int) -> None:
    file = _metadata(new_file)
    values = _file_fields(file, new_file.path, scope_id, scan_id)
    values["content_hash"] = new_file.content_hash
    values.update(_processing_fields(file, False))
    _insert(connection, values)


def _reconcile_scope(
    connection,
    report: ScanReport,
    scope_id: int,
    scan_id: int,
    new_files: list[NewFile],
    errors: _ScanErrors,
    policy: ExclusionPolicy,
    root_key: str,
    keep_tombstones: bool,
) -> tuple[list[tuple[int, dict[str, Any]]], list[int]]:
    """Resolve moves, insert new files and remove confirmed-gone rows.

    Returns (moved documents with their LanceDB updates, tombstoned ids).
    """
    not_seen = connection.execute(
        """
        SELECT id, path, file_id, content_hash, indexed_content_hash, size, modified_at
        FROM documents
        WHERE scope_id = ?
          AND deleted_at IS NULL
          AND (last_seen_scan_id IS NULL OR last_seen_scan_id != ?)
        """,
        (scope_id, scan_id),
    ).fetchall()

    absent: list[VanishedRow] = []
    to_delete: list[int] = []
    for row in not_seen:
        if errors.covers(row["path"]):
            report.kept_uncertain += 1
            continue
        presence = _presence(row["path"])
        if presence == "absent":
            absent.append(VanishedRow(
                id=row["id"],
                path=row["path"],
                file_id=row["file_id"],
                content_hash=row["content_hash"],
                indexed_content_hash=row["indexed_content_hash"],
                size=row["size"],
                modified_at=row["modified_at"],
            ))
        elif presence == "present" and policy.covering_rule(row["path"], root_key) is not None:
            to_delete.append(row["id"])  # a deliberate exclusion is a confirmed removal
        else:
            report.kept_uncertain += 1

    moves, unmatched_new, unmatched_rows = resolve_moves(new_files, absent, hash_of=_hash_for_matching)
    rows_by_id = {row.id: row for row in absent}

    moved: list[tuple[int, dict[str, Any]]] = []
    for move in moves:
        moved.append(_apply_move(connection, rows_by_id[move.document_id], move.new_file, scope_id, scan_id))
        report.moved += 1

    for new_file in unmatched_new:
        restored = _move_from_hold(connection, new_file, scope_id, scan_id) if keep_tombstones else None
        if restored is not None:
            moved.append(restored)
            report.moved += 1
        else:
            _insert_new(connection, new_file, scope_id, scan_id)
            report.new += 1

    if keep_tombstones and unmatched_rows:
        # Confirmed absent and not explained by a move in this scan: hidden now, search data kept (S4).
        held, plain = absence.hold(connection, unmatched_rows, scan_id)
        report.held += len(held)
        to_delete.extend(plain)
    else:
        to_delete.extend(row.id for row in unmatched_rows)
    report.deleted += len(to_delete)
    if to_delete:
        placeholders = ",".join("?" for _ in to_delete)
        if keep_tombstones:
            # Vectors are removed after the commit; the tombstone hides the row
            # from every lookup until then (D-016).
            connection.execute(
                f"UPDATE documents SET deleted_at = ? WHERE id IN ({placeholders})",
                (time.time(), *to_delete),
            )
        else:
            connection.execute(
                f"DELETE FROM documents WHERE id IN ({placeholders})",
                tuple(to_delete),
            )

    return moved, (to_delete if keep_tombstones else [])


def _has_filename_row(connection, document_id: int) -> bool:
    """A live filename row in the index: every read file, and since D-122 an unsupported or unreadable one too."""
    row = connection.execute("SELECT indexed_filename_version FROM documents WHERE id = ?", (document_id,)).fetchone()
    return row is not None and row["indexed_filename_version"] is not None


def _apply_move(connection, old: VanishedRow, new_file: NewFile, scope_id: int, scan_id: int
                ) -> tuple[int, dict[str, Any]]:
    """Move a document's row to the path a file now has (an identity or hash match, or a held document)."""
    file = _metadata(new_file)
    values = _file_fields(file, new_file.path, scope_id, scan_id)
    values["deleted_at"] = None  # a held document becomes visible again (a live one already is)
    if old.indexed_content_hash is not None or _has_filename_row(connection, old.id):
        values["vector_sync_pending"] = 1  # the reconciler checks the filename row (S4 M2)
    content_indexed = _reads_content(file)
    same_metadata = (old.size is not None and old.modified_at is not None
                     and float(old.size) == float(file.size) and float(old.modified_at) == float(file.modified_at))
    if not content_indexed:
        values.update(content_hash=None, **_processing_fields(file, False))
    elif new_file.content_hash is not None:
        if new_file.content_hash != old.content_hash:  # hashed for matching: the bytes are known
            values.update(content_hash=new_file.content_hash,
                          **_needs_processing_fields(True, old.indexed_content_hash is not None))
    elif old.content_hash is None or not same_metadata:
        # Not read during the walk (S5): a new size or date is checked by processing, which keeps the search
        # data if the bytes are the same. Same size and date: the content stands, as on any rewalk.
        values.update(content_hash=None, **_needs_processing_fields(True, old.indexed_content_hash is not None))
    _update(connection, old.id, values)
    return old.id, _vector_projection(file)


def _move_from_hold(connection, new_file: NewFile, scope_id: int, scan_id: int) -> tuple[int, dict[str, Any]] | None:
    """A new file that is a held document moved here (S4): move it, keeping its search data. None otherwise."""
    match = absence.held_match(connection, new_file.file_id, _presence)
    if match is None:
        return None
    absence.release(connection, match["document_id"])
    old = VanishedRow(id=match["document_id"], path=match["path"], file_id=match["file_id"],
                      content_hash=match["content_hash"], indexed_content_hash=match["indexed_content_hash"],
                      size=match["size"], modified_at=match["modified_at"])
    return _apply_move(connection, old, new_file, scope_id, scan_id)


def _move_by_identity(connection, new_file: NewFile, scope_id: int, scan_id: int
                      ) -> tuple[int, dict[str, Any]] | None:
    """A new file that is a live document moved here (S6): exactly one live document has its volume-qualified file
    identity, and that document's path is confirmed absent (not a hard link, not an unreadable path). It is moved
    at once, in any walk order and from any folder. None otherwise."""
    if not new_file.file_id:
        return None
    rows = connection.execute(
        "SELECT id, path, file_id, content_hash, indexed_content_hash, size, modified_at FROM documents "
        "WHERE file_id = ? AND deleted_at IS NULL LIMIT 2", (new_file.file_id,)).fetchall()
    if len(rows) != 1 or rows[0]["path"] == new_file.path or _presence(rows[0]["path"]) != "absent":
        return None
    row = rows[0]
    old = VanishedRow(id=row["id"], path=row["path"], file_id=row["file_id"], content_hash=row["content_hash"],
                      indexed_content_hash=row["indexed_content_hash"], size=row["size"],
                      modified_at=row["modified_at"])
    return _apply_move(connection, old, new_file, scope_id, scan_id)


def _hash_for_matching(new_file: NewFile) -> str | None:
    """A new file's hash, only for content-hash move matching (rule 2 of `resolve_moves`). None if it is not a
    content-indexed local file, or cannot be read (it is then simply new)."""
    if new_file.metadata is None or not _reads_content(new_file.metadata):
        return None
    try:
        return calculate_file_hash(new_file.metadata.path)
    except OSError:
        return None


def _sync_vector_store(
    db_path,
    vector_store: Any,
    moved: list[tuple[int, dict[str, Any]]],
    tombstoned: list[int],
    report: ScanReport,
) -> None:
    """Best-effort LanceDB updates after SQLite has committed."""
    if vector_store is None or (not moved and not tombstoned):
        return

    connection = get_connection(db_path=db_path)
    try:
        for document_id, updates in moved:
            try:
                with index_write(db_path, [document_id]) as included:
                    if included:  # not left out or removed meanwhile
                        vector_store.update_document_metadata(document_id, updates)
            except VectorStoreError as error:
                report.vector_sync_failures += 1
                connection.execute(
                    "UPDATE documents SET vector_sync_pending = 1 WHERE id = ?",
                    (document_id,),
                )
                connection.commit()  # the next file's write needs the lock
                logger.warning(
                    "Could not update vector metadata for document %s (%s); flagged for reconciliation.",
                    document_id,
                    type(error).__name__,
                )

        for document_id in tombstoned:
            try:
                vector_store.delete_document(document_id)
            except VectorStoreError as error:
                report.vector_sync_failures += 1
                logger.warning(
                    "Could not delete vectors for document %s (%s); tombstone kept for reconciliation.",
                    document_id,
                    type(error).__name__,
                )
                continue
            connection.execute(
                "DELETE FROM documents WHERE id = ? AND deleted_at IS NOT NULL",
                (document_id,),
            )

        connection.commit()
    finally:
        connection.close()


# --- entry point ---------------------------------------------------------------

def index_directory(
    root_path: str,
    db_path=None,
    vector_store: Any | None = None,
    checkpoint: Callable[[str], bool] | None = None,
    batch_seconds: float = BATCH_SECONDS,
    batch_entries: int = BATCH_ENTRIES,
    deadline: float | None = None,
) -> ScanReport:
    """Scan a folder and reconcile SQLite with what is on disk.

    `db_path` defaults to the configured data root (D-022). With a
    `vector_store`, deletions leave a tombstone until their vectors are
    removed; without one, rows are deleted directly and any LanceDB leftovers
    are removed later by the reconciler. At INFO level the log contains no
    file paths (D-023).

    Durable traversal (S6): a scan is a sweep over the folder tree, recorded as one scan session that may take
    several runs. Its folders to visit are kept in SQLite (`scan_frontier`): a folder is `listed` only together
    with every file of its listing, so a sweep that stops (a checkpoint returns False, space runs low, Syami
    closes or the process dies) resumes from its pending folders the next time this folder is scanned, without
    listing finished folders again; a folder stopped half-way is listed again from its start (re-recording an
    unchanged file costs a metadata comparison). Read errors are kept with the sweep, so they protect the rows
    beneath them across restarts. Absence is judged only when the whole sweep has ended. A sweep stopped more than
    RESUME_MAX_SECONDS ago is not resumed: a new one starts.

    The walk commits in batches (about every `batch_seconds`, or `batch_entries` files) and, with
    `checkpoint` (the session's background lane), calls `checkpoint("scan")` after each commit. It may
    block there (a user turn, a pause, an exclusive section) and returns False to stop: the scan then
    ends `stopped` with every committed batch kept, and nothing is deleted (D-094). After a checkpoint
    the scan re-reads the exclusion rules, and stops if its folder was removed meanwhile. Rules another Syami
    window changes meanwhile are applied before each commit, so no commit brings back a file just left out. With `deadline` (a
    `time.monotonic()` value, the scheduler's time slice) the run ends at the first commit after it once it has
    listed at least one folder to the end (so every run advances), outcome `suspended`: the sweep continues at the
    next call.

    New files are recorded as they are found. One that is a document seen before at another path (the same
    volume-qualified file identity, exactly one live or held document, whose old path is confirmed absent) is
    that document moved, wherever either path is and in any walk order. Files without a file identity (some
    network or FAT drives) are added at the end of the sweep, after content-hash move matching, unless the
    folder had no documents yet.

    Free space (Group 0): every caller passes the data folder's StorageGuard here. A scan does not start
    (StoragePressure is raised, nothing is recorded) when its catalogue writes could take free space below the
    reserve, and it stops at the next commit, `stopped` with every committed batch kept, when space runs low
    while it walks.
    """
    from syami.infrastructure.runtime.disk_space import SCAN_PEAK_BYTES, guard_for_database
    from syami.infrastructure.vector.errors import StoragePressure

    space = guard_for_database(db_path)
    verdict = space.check("scan", SCAN_PEAK_BYTES)
    if not verdict.ok:
        raise StoragePressure(verdict)
    init_db(db_path=db_path)

    scan_root = os.path.abspath(root_path)
    root_key = _normalize_path(root_path)

    connection = get_connection(db_path=db_path)
    scan_id = None
    moved: list[tuple[int, dict[str, Any]]] = []
    tombstoned: list[int] = []

    try:
        scope_id = _get_or_create_scope(connection, root_key, scan_root)
        scan_id, resumed = _resume_or_start_sweep(connection, scope_id)
        report = ScanReport(scan_id=scan_id, resumed=resumed)
        frontier = _Frontier(connection, scan_id)
        disk_root = check_root(scan_root)  # raises if the folder is gone: the sweep fails, and is not resumed
        # Nothing in this folder can have moved within it when it holds no document this sweep has not seen.
        first_scan = connection.execute(
            "SELECT 1 FROM documents WHERE scope_id = ? AND deleted_at IS NULL "
            "AND (last_seen_scan_id IS NULL OR last_seen_scan_id != ?) LIMIT 1", (scope_id, scan_id)
        ).fetchone() is None

        rules = [ExclusionPolicy(db_path=db_path)]  # replaced after a checkpoint (the rules may change)
        # Folders found under older rules (an earlier run, or before a change) are judged again before they are read.
        rejudge = [resumed]
        errors = _ScanErrors()
        if resumed:
            for path, is_directory in frontier.errors():
                errors.record(path, is_directory)
            report.errors = frontier.error_count()
        else:
            frontier.add_root(disk_root)
        frontier.prefer(*_workspace_focus(connection, root_key))
        listing_failed: list[str] = []

        def handle_error(path: str, error: OSError, is_directory: bool) -> None:
            errors.record(path, is_directory)
            frontier.record_error(path, is_directory)
            report.errors += 1
            if is_directory:
                listing_failed.append(path)
            logger.warning(
                "Could not read a %s (%s); records beneath it are kept unchanged.",
                "directory" if is_directory else "file",
                type(error).__name__,
            )
            logger.debug("Could not read '%s': %s", path, error)

        def excluded(path: str, is_directory: bool) -> bool:
            rule = rules[0].matching_rule(path, is_directory)
            if rule is not None:
                report.excluded[rule] = report.excluded.get(rule, 0) + 1
            return rule is not None

        def skipped(kind: str, path: str) -> None:
            report.links_skipped += 1
            logger.debug("Not followed (%s): '%s'", kind, path)

        def commit() -> None:
            """Commit the batch. If the rules changed since they were read (another window's change), the files this
            sweep recorded are judged again first: the batch holds the write lock, so nothing slips between."""
            if exclusion_generation(connection) != rules[0].generation:
                rules[0], rejudge[0] = ExclusionPolicy(db_path, connection=connection), True
                if connection.in_transaction:
                    hide_excluded(connection, rules[0], "d.last_seen_scan_id = ?", (scan_id,))
            connection.commit()

        def left_out(folder: str) -> bool:
            return rejudge[0] and rules[0].covering_rule(folder, root_key, True) is not None

        def keep_going() -> str:
            """Commit the batch, then let the lane pause, yield or stop the scan: 'go', 'stop' or 'suspend'."""
            commit()
            test_barrier.barrier(test_barrier.SCAN_COMMITTED)
            if not space.check("scan", SCAN_PEAK_BYTES).ok:
                return "stop"  # free space ran low during the walk: stop, keeping what is committed
            if checkpoint is not None:
                if not checkpoint("scan"):
                    return "stop"
                enabled = connection.execute("SELECT enabled FROM scan_scopes WHERE id = ?", (scope_id,)).fetchone()
                if enabled is None or not enabled["enabled"]:
                    return "stop"  # removed while the scan waited: write nothing more for it
                fresh = ExclusionPolicy(db_path=db_path)
                rejudge[0] = rejudge[0] or fresh.generation != rules[0].generation
                rules[0] = fresh
            if deadline is not None and time.monotonic() >= deadline and finished[0]:
                # The scheduler's time slice is over: the sweep continues next time. Only once this run finished a
                # folder: a folder cut short is listed again from its start, so a run that finished none would
                # make no progress, however often it ran.
                return "suspend"
            return "go"

        finished = [0]  # folders this run listed to the end
        new_files: list[NewFile] = []  # without a file identity: added after the walk (hash move matching)
        moved_inline: list[tuple[int, dict[str, Any]]] = []
        ended: str | None = None  # 'stop' or 'suspend' when the run ends before the sweep does
        batch_started, batch_count = time.monotonic(), 0

        def boundary(entries: int = 1) -> str:
            nonlocal batch_started, batch_count
            batch_count += entries
            if batch_count >= batch_entries or time.monotonic() - batch_started >= batch_seconds:
                verdict = keep_going()
                batch_started, batch_count = time.monotonic(), 0
                return verdict
            return "go"

        while ended is None:
            current = frontier.next_pending()
            if current is None:
                break
            if left_out(current):
                frontier.finish(current, None, [], failed=False)
                continue
            identity = directory_identity(current)
            key = f"{identity[0]:x}:{identity[1]:x}" if identity is not None else None
            if key is not None and frontier.identity_listed(key, current):
                skipped("loop", current)
                frontier.finish(current, key, [], failed=False)
                continue
            folders: list[str] = []
            for file in list_directory(current, folders, excluded, handle_error, skipped):
                if file.cloud_only:
                    report.cloud_only += 1
                try:
                    outcome = _record_seen_file(connection, file, scope_id, scan_id)
                except OSError as error:
                    handle_error(file.path, error, False)
                    outcome = None

                if isinstance(outcome, NewFile):
                    placed = _move_by_identity(connection, outcome, scope_id, scan_id)
                    if placed is None and vector_store is not None:
                        placed = _move_from_hold(connection, outcome, scope_id, scan_id)
                    if placed is not None:  # a document seen before at another path (S4, S6)
                        moved_inline.append(placed)
                        report.moved += 1
                    elif outcome.file_id is None and not first_scan:
                        new_files.append(outcome)
                    else:
                        _insert_new(connection, outcome, scope_id, scan_id)
                        report.new += 1
                elif outcome is not None:
                    setattr(report, outcome, getattr(report, outcome) + 1)

                verdict = boundary()
                if verdict != "go":
                    ended = verdict
                    break
                if left_out(current):  # excluded while it was being read: nothing more from it
                    folders = []
                    break
            if ended is not None:
                break  # this folder stays pending: listed again from its start
            # The folder's listing is complete: it is marked with its child folders, committed with its files.
            frontier.finish(current, key, folders, failed=current in listing_failed)
            finished[0] += 1
            verdict = boundary(0)  # a folder ends a batch only by time
            if verdict != "go":
                ended = verdict

        if rejudge[0]:  # found under older rules and not recorded yet: a later rule may leave them out
            new_files = [f for f in new_files if rules[0].covering_rule(f.path, root_key) is None]

        if ended is not None:
            # Rows not seen yet are simply unvisited: nothing is deleted or moved for them. New files without an
            # identity are added now, so nothing found is lost if the sweep resumes elsewhere in the tree.
            for new_file in new_files:
                _insert_new(connection, new_file, scope_id, scan_id)
                report.new += 1
            if ended == "suspend":
                report.status, report.outcome = "running", "suspended"
            else:
                report.status, report.outcome = "failed", "stopped"
        else:
            moved, tombstoned = _reconcile_scope(
                connection,
                report,
                scope_id,
                scan_id,
                new_files,
                errors,
                rules[0],
                root_key,
                keep_tombstones=vector_store is not None,
            )
            # Unreadable paths do not fail the scan: their rows are kept, and the outcome says so.
            report.status = "completed"
            report.outcome = "unreadable" if report.errors else "completed"
            frontier.clear()
        moved = moved_inline + moved
        _finish_scan_session(connection, scan_id, report.status, report.errors, report.outcome)
        commit()

    except Exception:
        connection.rollback()
        if scan_id is not None:
            # Record the aborted scan instead of leaving it 'running'. Committed batches stay; the sweep is not
            # resumed (its folder may be gone, or the error may repeat): the next scan starts a new one.
            _finish_scan_session(connection, scan_id, "failed", 0, "failed")
            _Frontier(connection, scan_id).clear()
            connection.commit()
        logger.exception("Indexing failed; the uncommitted part of this scan was rolled back.")
        logger.debug("Indexing failed for scope: %s", root_path)
        raise

    finally:
        connection.close()

    _sync_vector_store(db_path, vector_store, moved, tombstoned, report)

    logger.info(
        "Scan %s %s: %d new, %d moved, %d content changes, %d metadata updates, "
        "%d unchanged, %d deleted, %d held (gone, kept in case they moved), %d kept (uncertain), %d errors, "
        "%d vector sync failures.",
        report.scan_id,
        # a scan stopped at a checkpoint (Syami closing) is not an error: it continues in the next cycle
        "stopped part-way (continues next time)" if report.outcome == "stopped" else report.status,
        report.new,
        report.moved,
        report.content_changed,
        report.metadata_updated,
        report.unchanged,
        report.deleted,
        report.held,
        report.kept_uncertain,
        report.errors,
        report.vector_sync_failures,
    )
    if report.excluded:
        # Rule ids and counts only: no paths at INFO level (D-023).
        logger.info("Scan %s left out by exclusion rules: %s.", report.scan_id,
                    ", ".join(f"{rule} {count}" for rule, count in sorted(report.excluded.items())))
    return report
