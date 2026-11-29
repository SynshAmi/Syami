"""Ordered, idempotent SQLite schema migrations keyed on PRAGMA user_version.

Each migration brings the schema from version N-1 to N and must be safe to
run on a database created by any earlier version of Syami (including
databases from before user_version was used, which report version 0).
"""
from collections.abc import Callable
import sqlite3


def _migration_1_base_schema_and_identity_keys(connection: sqlite3.Connection) -> None:
    """Base schema plus the identity-key columns added in version 1 Phase 1.

    Databases created before user_version existed may already contain these
    tables, with or without the identity-key columns.
    """
    connection.execute("""
        CREATE TABLE IF NOT EXISTS scan_scopes (
            id INTEGER PRIMARY KEY,
            path TEXT NOT NULL UNIQUE,
            enabled INTEGER NOT NULL DEFAULT 1
                CHECK (enabled IN (0, 1)),
            created_at REAL NOT NULL
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS user_exclusions (
            id INTEGER PRIMARY KEY,
            pattern TEXT NOT NULL,
            match_type TEXT NOT NULL
                CHECK (
                    match_type IN (
                        'directory',
                        'file',
                        'glob'
                    )
                ),
            enabled INTEGER NOT NULL DEFAULT 1
                CHECK (enabled IN (0, 1)),
            created_at REAL NOT NULL,

            UNIQUE(pattern, match_type)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS scan_sessions (
            id INTEGER PRIMARY KEY,
            scope_id INTEGER NOT NULL,
            started_at REAL NOT NULL,
            completed_at REAL,
            status TEXT NOT NULL DEFAULT 'running'
                CHECK (
                    status IN (
                        'running',
                        'completed',
                        'failed'
                    )
                ),

            FOREIGN KEY (scope_id)
                REFERENCES scan_scopes(id)
                ON DELETE CASCADE
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS documents (
            id INTEGER PRIMARY KEY,
            path TEXT NOT NULL UNIQUE,
            filename TEXT NOT NULL,
            extension TEXT,
            size INTEGER NOT NULL,
            created_at REAL NOT NULL,
            modified_at REAL NOT NULL,
            content_hash TEXT,

            processing_status TEXT NOT NULL DEFAULT 'pending'
                CHECK (
                    processing_status IN (
                        'pending',
                        'processing',
                        'completed',
                        'failed',
                        'unsupported'
                    )
                ),

            processing_error TEXT,
            processing_started_at REAL,
            processed_at REAL,
            last_seen_scan_id INTEGER,

            filename_key TEXT,
            stem_key TEXT,
            path_key TEXT,

            FOREIGN KEY (last_seen_scan_id)
                REFERENCES scan_sessions(id)
        )
    """)

    existing_columns = {
        row[1] for row in connection.execute("PRAGMA table_info(documents)")
    }
    for column in ("filename_key", "stem_key", "path_key"):
        if column not in existing_columns:
            connection.execute(f"ALTER TABLE documents ADD COLUMN {column} TEXT")

    for statement in (
        "CREATE INDEX IF NOT EXISTS idx_scan_sessions_scope_id ON scan_sessions(scope_id)",
        "CREATE INDEX IF NOT EXISTS idx_documents_last_seen_scan ON documents(last_seen_scan_id)",
        "CREATE INDEX IF NOT EXISTS idx_documents_filename_key ON documents(filename_key)",
        "CREATE INDEX IF NOT EXISTS idx_documents_stem_key ON documents(stem_key)",
        "CREATE INDEX IF NOT EXISTS idx_documents_path_key ON documents(path_key)",
    ):
        connection.execute(statement)


MIGRATIONS: list[tuple[int, Callable[[sqlite3.Connection], None]]] = [
    (1, _migration_1_base_schema_and_identity_keys),
]

LATEST_SCHEMA_VERSION = MIGRATIONS[-1][0]


def migrate(connection: sqlite3.Connection) -> int:
    """Apply every migration newer than the database's user_version.

    Each migration and its version bump commit together, so an interrupted
    upgrade resumes from the last completed version. Returns the final version.
    """
    current = connection.execute("PRAGMA user_version").fetchone()[0]

    if current > LATEST_SCHEMA_VERSION:
        raise RuntimeError(
            f"Database schema version {current} is newer than this Syami "
            f"(supports up to {LATEST_SCHEMA_VERSION}); refusing to modify it."
        )

    for version, apply in MIGRATIONS:
        if version <= current:
            continue
        try:
            connection.execute("BEGIN")
            apply(connection)
            # PRAGMA does not accept parameters; version is an int from MIGRATIONS.
            connection.execute(f"PRAGMA user_version = {int(version)}")
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise
        current = version

    return current
