from collections.abc import Sequence
from dataclasses import dataclass
import os
from pathlib import Path
import sqlite3
from typing import Any
import unicodedata

from syami.domain.search import normalize_filename_key

from syami.infrastructure.database.migrations import migrate
from syami.infrastructure.runtime.paths import default_sqlite_path


# Milliseconds a connection waits for another writer before raising
# "database is locked". Lets the scanner and the worker share the database.
BUSY_TIMEOUT_MS = 5000


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a connection to the given database, or to the configured data root."""
    db_path = Path(db_path) if db_path is not None else default_sqlite_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")

    return connection


def init_db(db_path: Path | str | None = None) -> None:
    """Create or upgrade the schema (migrations.py) and enable WAL journaling."""
    connection = get_connection(db_path)
    try:
        # WAL lets readers proceed while one writer commits; it persists in the file.
        connection.execute("PRAGMA journal_mode = WAL")
        migrate(connection)
    finally:
        connection.close()


def _by_key(connection: sqlite3.Connection, column: str, value: str, limit: int | None) -> list[sqlite3.Row]:
    """Live rows whose identity key equals `value`, in document-id order (deterministic, invariant 9).
    `limit=None` returns every match, so callers can apply hard constraints before a budget."""
    if not value:
        return []
    if column not in ("filename_key", "stem_key", "path_key"):
        raise ValueError(f"not an identity key column: {column}")
    sql = f"SELECT * FROM documents WHERE {column} = ? AND deleted_at IS NULL ORDER BY id"
    if limit is None:
        return connection.execute(sql, (value,)).fetchall()
    return connection.execute(sql + " LIMIT ?", (value, limit)).fetchall()


def get_documents_by_filename_key(
    connection: sqlite3.Connection,
    filename_key: str,
    limit: int | None = 25,
) -> list[sqlite3.Row]:
    return _by_key(connection, "filename_key", filename_key, limit)


def get_documents_by_stem_key(
    connection: sqlite3.Connection,
    stem_key: str,
    limit: int | None = 25,
) -> list[sqlite3.Row]:
    return _by_key(connection, "stem_key", stem_key, limit)


def get_documents_by_path_key(
    connection: sqlite3.Connection,
    path_key: str,
    limit: int | None = 25,
) -> list[sqlite3.Row]:
    return _by_key(connection, "path_key", path_key, limit)


def get_documents_by_ids(
    connection: sqlite3.Connection,
    document_ids: list[int],
) -> dict[int, sqlite3.Row]:
    if not document_ids:
        return {}
    placeholders = ",".join("?" for _ in document_ids)
    rows = connection.execute(
        f"""
        SELECT *
        FROM documents
        WHERE id IN ({placeholders}) AND deleted_at IS NULL
        """,
        tuple(document_ids),
    ).fetchall()
    return {row["id"]: row for row in rows}


def get_metadata_candidates(
    connection: sqlite3.Connection,
    extension: str | None = None,
    min_modified_at: float | None = None,
    max_modified_at: float | None = None,
    min_size: int | None = None,
    max_size: int | None = None,
    path_prefix: str | None = None,
    limit: int = 100,
) -> list[sqlite3.Row]:
    # Tombstoned rows are confirmed deleted and never returned (D-016).
    clauses = ["deleted_at IS NULL"]
    params: list[Any] = []

    if extension is not None:
        clauses.append("extension = ?")
        params.append(extension.lower())
    if min_modified_at is not None:
        clauses.append("modified_at >= ?")
        params.append(min_modified_at)
    if max_modified_at is not None:
        clauses.append("modified_at <= ?")
        params.append(max_modified_at)
    if min_size is not None:
        clauses.append("size >= ?")
        params.append(min_size)
    if max_size is not None:
        clauses.append("size <= ?")
        params.append(max_size)
    if path_prefix is not None:
        clauses.append("path_key LIKE ?")
        params.append(f"{path_prefix.lower()}%")

    params.append(limit)
    query = f"""
        SELECT *
        FROM documents
        WHERE {' AND '.join(clauses)}
        ORDER BY modified_at DESC
        LIMIT ?
    """
    return connection.execute(query, tuple(params)).fetchall()

# --- planner-aligned metadata queries (S6 task 1; QUERY_ARCHITECTURE §10, §11, §14.1) ---------------

@dataclass(frozen=True)
class Predicate:
    """One SQL condition on the documents table, with its parameters. Built only by the functions
    below, so no caller writes SQL text."""
    sql: str
    params: tuple[Any, ...] = ()


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def predicate_extensions(extensions: Sequence[str]) -> Predicate:
    values = tuple(dict.fromkeys(e.lower() for e in extensions))
    if not values:
        return Predicate("0")
    return Predicate(f"extension IN ({','.join('?' for _ in values)})", values)


def predicate_compare(column: str, op: str, value: float) -> Predicate:
    if column not in ("size", "created_at", "modified_at") or op not in (">", "<", ">=", "<="):
        raise ValueError(f"unsupported comparison {column} {op}")
    return Predicate(f"{column} {op} ?", (value,))


def folder_segment_key(name: str) -> str:
    """A folder name in the form of a `path_key` segment (domain.search.normalize_path_key)."""
    return unicodedata.normalize("NFKC", os.path.normcase(name)).strip().replace("\\", "/").strip("/")


def predicate_folder(name: str) -> Predicate:
    """Files inside a folder whose name is exactly `name`: a whole path segment, compared under
    Windows normalisation. "notes" matches .../notes/... but never .../my notes/... or .../notes-old/...
    Every folder with that name matches (D-013, D-029)."""
    key = folder_segment_key(name)
    if not key or "/" in key:
        return Predicate("0")
    return Predicate("path_key LIKE ? ESCAPE '\\'", (f"%/{_like_escape(key)}/%",))


def predicate_name(term: str) -> Predicate:
    """`name:` (D-036): a case-insensitive substring of the filename (its normalised key)."""
    key = normalize_filename_key(term)
    if not key:
        return Predicate("0")
    return Predicate("filename_key LIKE ? ESCAPE '\\'", (f"%{_like_escape(key)}%",))


def document_ids_where(connection: sqlite3.Connection, predicate: Predicate) -> set[int]:
    """Ids of live documents satisfying the predicate (folder and name filters resolve to id sets, D-049)."""
    rows = connection.execute(f"SELECT id FROM documents WHERE deleted_at IS NULL AND ({predicate.sql})",
                              predicate.params)
    return {int(row["id"]) for row in rows}


def any_document_where(connection: sqlite3.Connection, predicate: Predicate) -> bool:
    return connection.execute(f"SELECT 1 FROM documents WHERE deleted_at IS NULL AND ({predicate.sql}) LIMIT 1",
                              predicate.params).fetchone() is not None


_ORDER_COLUMNS = {"created_at", "modified_at", "size", "filename_key", "path_key", "id"}


def metadata_documents(
    connection: sqlite3.Connection,
    required: Sequence[Predicate] = (),
    any_of: Sequence[Predicate] = (),
    preferred: Sequence[Predicate] = (),
    order: Sequence[tuple[str, bool]] = (("created_at", True),),
    limit: int = 100,
) -> list[sqlite3.Row]:
    """Live documents satisfying every `required` predicate and, when given, at least one of `any_of`.
    Rows satisfying every `preferred` predicate come first; then `order` ((column, descending) pairs),
    then path and id, so the order is total and deterministic."""
    where = ["deleted_at IS NULL"] + [f"({p.sql})" for p in required]
    params: list[Any] = [x for p in required for x in p.params]
    if any_of:
        where.append("(" + " OR ".join(f"({p.sql})" for p in any_of) + ")")
        params += [x for p in any_of for x in p.params]
    order_sql, order_params = [], []
    if preferred:
        order_sql.append("(" + " AND ".join(f"({p.sql})" for p in preferred) + ") DESC")
        order_params = [x for p in preferred for x in p.params]
    for column, descending in order:
        if column not in _ORDER_COLUMNS:
            raise ValueError(f"cannot order by {column}")
        order_sql.append(f"{column} {'DESC' if descending else 'ASC'}")
    order_sql += ["path_key ASC", "id ASC"]
    sql = f"SELECT * FROM documents WHERE {' AND '.join(where)} ORDER BY {', '.join(order_sql)} LIMIT ?"
    return connection.execute(sql, (*params, *order_params, limit)).fetchall()
