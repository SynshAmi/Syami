from pathlib import Path
import sqlite3
from typing import Any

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


def get_documents_by_filename_key(
    connection: sqlite3.Connection,
    filename_key: str,
    limit: int = 25,
) -> list[sqlite3.Row]:
    if not filename_key:
        return []
    return connection.execute(
        """
        SELECT *
        FROM documents
        WHERE filename_key = ? AND deleted_at IS NULL
        LIMIT ?
        """,
        (filename_key, limit),
    ).fetchall()


def get_documents_by_stem_key(
    connection: sqlite3.Connection,
    stem_key: str,
    limit: int = 25,
) -> list[sqlite3.Row]:
    if not stem_key:
        return []
    return connection.execute(
        """
        SELECT *
        FROM documents
        WHERE stem_key = ? AND deleted_at IS NULL
        LIMIT ?
        """,
        (stem_key, limit),
    ).fetchall()


def get_documents_by_path_key(
    connection: sqlite3.Connection,
    path_key: str,
    limit: int = 25,
) -> list[sqlite3.Row]:
    if not path_key:
        return []
    return connection.execute(
        """
        SELECT *
        FROM documents
        WHERE path_key = ? AND deleted_at IS NULL
        LIMIT ?
        """,
        (path_key, limit),
    ).fetchall()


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