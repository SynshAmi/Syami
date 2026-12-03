"""Folder scanning and lifecycle reconciliation in SQLite (IMPLEMENTATION_PLAN S2).

Rules this module implements (D-017, D-018, D-020, IMPLEMENTATION_PLAN §4):

- Every file in a scanned folder gets a metadata row. Only content-indexed
  types are hashed and queued for extraction.
- A file that was not seen is deleted only when its absence is confirmed: its
  path no longer exists and no scan error covers it, or it is now excluded.
  Anything uncertain is kept and reported.
- Moves are resolved after the walk, so walk order never matters: file
  identity first; content hash only for confirmed-absent rows with a unique
  match on both sides. A copy never takes the original's identity.
- SQLite is committed first. LanceDB is updated afterwards on a best-effort
  basis; failures leave a tombstone or a `vector_sync_pending` flag for the
  reconciler.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import logging
import os
import time
from typing import Any

from syami.application.exclusion.policy import ExclusionPolicy
from syami.domain.document import (
    CONTENT_INDEXED_EXTENSIONS,
    ContentState,
    ExtractionStatus,
)
from syami.domain.search import generate_identity_keys
from syami.infrastructure.database.db import (
    get_connection,
    init_db,
)
from syami.infrastructure.filesystem.hasher import calculate_file_hash
from syami.infrastructure.filesystem.scanner import FileMetadata, scan_directory
from syami.infrastructure.vector.errors import VectorStoreError
from syami.infrastructure.vector.schema import PROJECTION_COLUMNS, projection


logger = logging.getLogger(__name__)


# --- result and resolution types -------------------------------------------

@dataclass
class ScanReport:
    scan_id: int
    status: str = "running"  # completed | failed (failed = finished with errors, or aborted)
    new: int = 0
    unchanged: int = 0
    metadata_updated: int = 0
    content_changed: int = 0
    moved: int = 0
    deleted: int = 0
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
    content_hash: str | None
    metadata: FileMetadata | None


@dataclass
class VanishedRow:
    id: int
    path: str
    file_id: str | None
    content_hash: str | None
    indexed_content_hash: str | None = None


@dataclass
class Move:
    document_id: int
    new_file: NewFile


def resolve_moves(
    new_files: list[NewFile],
    vanished: list[VanishedRow],
) -> tuple[list[Move], list[NewFile], list[VanishedRow]]:
    """Match new paths to confirmed-absent rows (D-020).

    1. Same file identity -> move (identity must be unique among the rows).
    2. Otherwise, same content hash -> move, only if exactly one absent row
       and exactly one new file share that hash.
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


def _is_excluded(policy: ExclusionPolicy, normalized_path: str, root_key: str) -> bool:
    if policy.should_exclude(normalized_path, False):
        return True
    parent = os.path.dirname(normalized_path)
    root_prefix = root_key.rstrip(os.sep) + os.sep
    while parent.startswith(root_prefix):
        if policy.should_exclude(parent, True):
            return True
        parent = os.path.dirname(parent)
    return False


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


def _finish_scan_session(connection, scan_id: int, status: str, error_count: int) -> None:
    connection.execute(
        """
        UPDATE scan_sessions
        SET status = ?, completed_at = ?, error_count = ?
        WHERE id = ?
        """,
        (status, time.time(), error_count, scan_id),
    )


# --- per-file handling during the walk ---------------------------------------

def _record_seen_file(connection, file: FileMetadata, scope_id: int, scan_id: int) -> str | NewFile:
    """Update the row for a file seen on disk, or describe it as new.

    Returns an outcome name, or a NewFile to be resolved after the walk.
    Raises OSError if the file cannot be hashed.
    """
    normalized_path = _normalize_path(file.path)
    content_indexed = _is_content_indexed(file.extension)

    existing = connection.execute(
        """
        SELECT id, size, modified_at, content_hash, indexed_content_hash, deleted_at
        FROM documents
        WHERE path = ?
        """,
        (normalized_path,),
    ).fetchone()

    if existing is None:
        content_hash = calculate_file_hash(file.path) if content_indexed else None
        return NewFile(
            path=normalized_path,
            file_id=file.file_id,
            content_hash=content_hash,
            metadata=file,
        )

    fields = _file_fields(file, normalized_path, scope_id, scan_id)

    if existing["deleted_at"] is not None:
        # Reappeared at a tombstoned path: its vectors may be gone, so reprocess.
        content_hash = calculate_file_hash(file.path) if content_indexed else None
        _update(connection, existing["id"], {
            **fields,
            "deleted_at": None,
            "content_hash": content_hash,
            **_needs_processing_fields(content_indexed, existing["indexed_content_hash"] is not None),
        })
        return "content_changed"

    metadata_changed = (
        float(existing["size"]) != float(file.size)
        or float(existing["modified_at"]) != float(file.modified_at)
    )

    if not metadata_changed and content_indexed and existing["content_hash"] is None:
        # A type that gained an extractor (D-051) was recorded as unsupported, without a hash.
        _update(connection, existing["id"], {
            **fields,
            "content_hash": calculate_file_hash(file.path),
            **_needs_processing_fields(True, existing["indexed_content_hash"] is not None),
        })
        return "content_changed"

    if not metadata_changed:
        _update(connection, existing["id"], {
            "last_seen_scan_id": scan_id,
            "scope_id": scope_id,
            "file_id": file.file_id,
            "display_path": file.path,
        })
        return "unchanged"

    # The copied metadata in LanceDB (D-049) is now stale; the reconciler repairs flagged rows.
    sync = {"vector_sync_pending": 1} if existing["indexed_content_hash"] is not None else {}

    if not content_indexed:
        _update(connection, existing["id"], {**fields, **sync})
        return "metadata_updated"

    content_hash = calculate_file_hash(file.path)
    if content_hash == existing["content_hash"]:
        _update(connection, existing["id"], {**fields, **sync})
        return "metadata_updated"

    _update(connection, existing["id"], {
        **fields,
        "content_hash": content_hash,
        **_needs_processing_fields(True, existing["indexed_content_hash"] is not None),
    })
    return "content_changed"


# --- end-of-scan reconciliation ----------------------------------------------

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
        SELECT id, path, file_id, content_hash, indexed_content_hash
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
            ))
        elif presence == "present" and _is_excluded(policy, row["path"], root_key):
            to_delete.append(row["id"])  # a deliberate exclusion is a confirmed removal
        else:
            report.kept_uncertain += 1

    moves, unmatched_new, unmatched_rows = resolve_moves(new_files, absent)
    rows_by_id = {row.id: row for row in absent}

    moved: list[tuple[int, dict[str, Any]]] = []
    for move in moves:
        file = _metadata(move.new_file)
        old = rows_by_id[move.document_id]
        values = _file_fields(file, move.new_file.path, scope_id, scan_id)
        if old.indexed_content_hash is not None:
            values["vector_sync_pending"] = 1  # the reconciler checks the filename row (S4 M2)
        content_indexed = _is_content_indexed(file.extension)
        if not content_indexed:
            values.update(content_hash=None, **_needs_processing_fields(False, False))
        elif move.new_file.content_hash != old.content_hash:
            values.update(
                content_hash=move.new_file.content_hash,
                **_needs_processing_fields(True, old.indexed_content_hash is not None),
            )
        _update(connection, move.document_id, values)
        moved.append((move.document_id, _vector_projection(file)))
        report.moved += 1

    for new_file in unmatched_new:
        file = _metadata(new_file)
        content_indexed = _is_content_indexed(file.extension)
        values = _file_fields(file, new_file.path, scope_id, scan_id)
        values["content_hash"] = new_file.content_hash
        values.update(_needs_processing_fields(content_indexed, False))
        _insert(connection, values)
        report.new += 1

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
                vector_store.update_document_metadata(document_id, updates)
            except VectorStoreError as error:
                report.vector_sync_failures += 1
                connection.execute(
                    "UPDATE documents SET vector_sync_pending = 1 WHERE id = ?",
                    (document_id,),
                )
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
) -> ScanReport:
    """Scan a folder and reconcile SQLite with what is on disk.

    `db_path` defaults to the configured data root (D-022). With a
    `vector_store`, deletions leave a tombstone until their vectors are
    removed; without one, rows are deleted directly and any LanceDB leftovers
    are removed later by the reconciler. At INFO level the log contains no
    file paths (D-023).
    """
    init_db(db_path=db_path)

    scan_root = os.path.abspath(root_path)
    root_key = _normalize_path(root_path)

    connection = get_connection(db_path=db_path)
    scan_id = None
    moved: list[tuple[int, dict[str, Any]]] = []
    tombstoned: list[int] = []

    try:
        scope_id = _get_or_create_scope(connection, root_key, scan_root)
        scan_id = _create_scan_session(connection, scope_id)
        report = ScanReport(scan_id=scan_id)

        policy = ExclusionPolicy(db_path=db_path)
        errors = _ScanErrors()

        def handle_error(path: str, error: OSError, is_directory: bool) -> None:
            errors.record(path, is_directory)
            report.errors += 1
            logger.warning(
                "Could not read a %s (%s); records beneath it are kept unchanged.",
                "directory" if is_directory else "file",
                type(error).__name__,
            )
            logger.debug("Could not read '%s': %s", path, error)

        def excluded(path: str, is_directory: bool) -> bool:
            rule = policy.matching_rule(path, is_directory)
            if rule is not None:
                report.excluded[rule] = report.excluded.get(rule, 0) + 1
            return rule is not None

        new_files: list[NewFile] = []
        for file in scan_directory(
            scan_root,
            should_exclude=excluded,
            on_error=handle_error,
        ):
            try:
                outcome = _record_seen_file(connection, file, scope_id, scan_id)
            except OSError as error:
                handle_error(file.path, error, False)
                continue

            if isinstance(outcome, NewFile):
                new_files.append(outcome)
            else:
                setattr(report, outcome, getattr(report, outcome) + 1)

        moved, tombstoned = _reconcile_scope(
            connection,
            report,
            scope_id,
            scan_id,
            new_files,
            errors,
            policy,
            root_key,
            keep_tombstones=vector_store is not None,
        )

        report.status = "failed" if report.errors else "completed"
        _finish_scan_session(connection, scan_id, report.status, report.errors)
        connection.commit()

    except Exception:
        connection.rollback()
        if scan_id is not None:
            # Record the aborted scan instead of leaving it 'running'.
            _finish_scan_session(connection, scan_id, "failed", 0)
            connection.commit()
        logger.exception("Indexing failed; changes for this scan were rolled back.")
        logger.debug("Indexing failed for scope: %s", root_path)
        raise

    finally:
        connection.close()

    _sync_vector_store(db_path, vector_store, moved, tombstoned, report)

    logger.info(
        "Scan %s %s: %d new, %d moved, %d content changes, %d metadata updates, "
        "%d unchanged, %d deleted, %d kept (uncertain), %d errors, %d vector sync failures.",
        report.scan_id,
        report.status,
        report.new,
        report.moved,
        report.content_changed,
        report.metadata_updated,
        report.unchanged,
        report.deleted,
        report.kept_uncertain,
        report.errors,
        report.vector_sync_failures,
    )
    if report.excluded:
        # Rule ids and counts only: no paths at INFO level (D-023).
        logger.info("Scan %s left out by exclusion rules: %s.", report.scan_id,
                    ", ".join(f"{rule} {count}" for rule, count in sorted(report.excluded.items())))
    return report
