import sqlite3

from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.database.migrations import LATEST_SCHEMA_VERSION


def _create_pre_identity_key_database(path):
    """The documents schema as it existed before identity keys (Phase 1)."""
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY,
            path TEXT NOT NULL UNIQUE,
            filename TEXT NOT NULL,
            extension TEXT,
            size INTEGER NOT NULL,
            created_at REAL NOT NULL,
            modified_at REAL NOT NULL,
            content_hash TEXT,
            processing_status TEXT NOT NULL DEFAULT 'pending',
            processing_error TEXT,
            processing_started_at REAL,
            processed_at REAL,
            last_seen_scan_id INTEGER
        );
        INSERT INTO documents (path, filename, extension, size, created_at, modified_at)
        VALUES ('c:\\docs\\a.pdf', 'a.pdf', '.pdf', 10, 1.0, 2.0);
        """
    )
    connection.commit()
    connection.close()


def test_migrates_a_pre_identity_key_database(tmp_path):
    db_path = tmp_path / "old.db"
    _create_pre_identity_key_database(db_path)

    init_db(db_path=db_path)

    connection = get_connection(db_path)
    try:
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(documents)")}
        assert {"filename_key", "stem_key", "path_key"} <= columns
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        # Existing rows survive the migration.
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1
        for table in ("scan_scopes", "scan_sessions", "user_exclusions"):
            assert connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
            ).fetchone() is not None
    finally:
        connection.close()


def test_migration_is_idempotent(tmp_path):
    db_path = tmp_path / "s.db"
    init_db(db_path=db_path)
    init_db(db_path=db_path)

    connection = get_connection(db_path)
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
    finally:
        connection.close()


def test_connections_use_wal_and_a_busy_timeout(tmp_path):
    db_path = tmp_path / "s.db"
    init_db(db_path=db_path)

    connection = get_connection(db_path)
    try:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] > 0
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()
