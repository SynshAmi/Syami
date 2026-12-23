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


def _migration_2_lifecycle(connection: sqlite3.Connection) -> None:
    """Lifecycle columns for S2 (IMPLEMENTATION_PLAN S2.1)."""
    existing = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    new_columns = [
        ("scope_id", "INTEGER REFERENCES scan_scopes(id)"),
        ("display_path", "TEXT"),  # original-case path for display (path is normcased)
        ("file_id", "TEXT"),  # volume serial + file index; stable across renames and moves
        ("attempt_count", "INTEGER NOT NULL DEFAULT 0"),
        ("next_attempt_at", "REAL"),
        ("indexed_content_hash", "TEXT"),  # hash of the content the vectors were built from
        (
            "content_state",
            "TEXT CHECK (content_state IS NULL OR content_state IN "
            "('content_indexed', 'metadata_only', 'unsupported', 'stale_content'))",
        ),
        ("content_state_reason", "TEXT"),
        ("deleted_at", "REAL"),  # tombstone: confirmed deleted, vectors not yet removed
        ("vector_sync_pending", "INTEGER NOT NULL DEFAULT 0"),  # LanceDB copy needs repair
    ]
    for name, definition in new_columns:
        if name not in existing:
            connection.execute(f"ALTER TABLE documents ADD COLUMN {name} {definition}")

    session_columns = {row[1] for row in connection.execute("PRAGMA table_info(scan_sessions)")}
    if "error_count" not in session_columns:
        connection.execute("ALTER TABLE scan_sessions ADD COLUMN error_count INTEGER NOT NULL DEFAULT 0")

    connection.execute("""
        CREATE TABLE IF NOT EXISTS meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    # Backfill from what earlier versions recorded.
    connection.execute("""
        UPDATE documents
        SET scope_id = (
            SELECT scope_id FROM scan_sessions WHERE scan_sessions.id = documents.last_seen_scan_id
        )
        WHERE scope_id IS NULL
    """)
    connection.execute("UPDATE documents SET display_path = path WHERE display_path IS NULL")
    connection.execute("""
        UPDATE documents
        SET indexed_content_hash = content_hash,
            content_state = 'content_indexed'
        WHERE processing_status = 'completed' AND content_state IS NULL
    """)
    connection.execute("""
        UPDATE documents
        SET content_state = 'unsupported'
        WHERE processing_status = 'unsupported' AND content_state IS NULL
    """)

    for statement in (
        "CREATE INDEX IF NOT EXISTS idx_documents_scope_id ON documents(scope_id)",
        "CREATE INDEX IF NOT EXISTS idx_documents_file_id ON documents(file_id)",
        "CREATE INDEX IF NOT EXISTS idx_documents_content_hash ON documents(content_hash)",
        "CREATE INDEX IF NOT EXISTS idx_documents_processing ON documents(processing_status, next_attempt_at)",
    ):
        connection.execute(statement)


def _migration_3_live_vector_versions(connection: sqlite3.Connection) -> None:
    """Which LanceDB row version is live for each document (S4 M3a).

    A replacement writes new rows, records their version here, then retires the old rows. Search
    admits only rows whose version matches, so a crash between those steps never leaves two
    versions valid at once. NULL means no live rows (e.g. never processed).
    """
    existing = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    for name in ("indexed_chunk_version", "indexed_filename_version"):
        if name not in existing:
            connection.execute(f"ALTER TABLE documents ADD COLUMN {name} INTEGER")


def _migration_4_index_versions(connection: sqlite3.Connection) -> None:
    """Index versioning (S4 M3b, D-050).

    - documents.indexed_pipeline: the chunker and extractor versions that produced the live rows;
      an outdated value queues the file for in-place reprocessing.
    - vector_indexes: every LanceDB index Syami has created, with its layout version, embedding
      model and state; exactly one is active at a time.
    - rebuild_items: per-file progress while a separate index is built.
    """
    existing = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    if "indexed_pipeline" not in existing:
        connection.execute("ALTER TABLE documents ADD COLUMN indexed_pipeline TEXT")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS vector_indexes (
            id INTEGER PRIMARY KEY,
            directory TEXT NOT NULL UNIQUE,
            schema_version INTEGER,
            model_id TEXT,
            state TEXT NOT NULL CHECK (state IN ('building', 'active', 'previous', 'abandoned', 'discarded')),
            created_at REAL NOT NULL,
            activated_at REAL,
            retired_at REAL
        )
    """)
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_index ON vector_indexes(state) WHERE state = 'active'")
    connection.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_one_building_index ON vector_indexes(state) WHERE state = 'building'")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS rebuild_items (
            index_id INTEGER NOT NULL REFERENCES vector_indexes(id),
            document_id INTEGER NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'done', 'failed', 'unavailable')),
            attempt_count INTEGER NOT NULL DEFAULT 0,
            next_attempt_at REAL,
            signature TEXT,
            built_content_hash TEXT,
            chunk_version INTEGER,
            filename_version INTEGER,
            content_state TEXT,
            content_state_reason TEXT,
            pipeline TEXT,
            error TEXT,
            PRIMARY KEY (index_id, document_id)
        )
    """)


def _migration_5_formats_and_exclusions(connection: sqlite3.Connection) -> None:
    """File-type expansion and default exclusions (D-051).

    - documents.attempted_pipeline: the pipeline of the latest processing attempt; an extractor fix
      (a newer pipeline) gives failed files a fresh set of attempts, and a limit outcome that kept
      earlier content is not retried under the same pipeline (D-054).
    - default_exclusion_settings: the owner's choice for a built-in exclusion rule
      (application/exclusion/policy.py DEFAULT_RULES). A rule with no row is enabled.
    """
    existing = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    if "attempted_pipeline" not in existing:
        connection.execute("ALTER TABLE documents ADD COLUMN attempted_pipeline TEXT")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS default_exclusion_settings (
            rule_id TEXT PRIMARY KEY,
            enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
            changed_at REAL NOT NULL
        )
    """)


def _migration_6_folder_display_paths(connection: sqlite3.Connection) -> None:
    """The folder as the user typed it, for display (M2 folder service). `scan_scopes.path` stays the
    normalised key every scan uses; NULL here means the folder predates M2 and is shown by its key."""
    existing = {row[1] for row in connection.execute("PRAGMA table_info(scan_scopes)")}
    if "display_path" not in existing:
        connection.execute("ALTER TABLE scan_scopes ADD COLUMN display_path TEXT")


def _migration_7_scan_outcome(connection: sqlite3.Connection) -> None:
    """How a scan ended (D-094): completed | unreadable (completed; some paths could not be read and
    their rows were kept) | stopped (the lane stopped it at a checkpoint) | failed. `status` keeps its
    meaning for older readers; earlier scans are backfilled from it."""
    existing = {row[1] for row in connection.execute("PRAGMA table_info(scan_sessions)")}
    if "outcome" not in existing:
        connection.execute("ALTER TABLE scan_sessions ADD COLUMN outcome TEXT")
    connection.execute("""
        UPDATE scan_sessions SET outcome = CASE
            WHEN status = 'completed' THEN 'completed'
            WHEN status = 'failed' AND error_count > 0 THEN 'unreadable'
            WHEN status = 'failed' THEN 'failed'
            ELSE NULL END
        WHERE outcome IS NULL
    """)


def _migration_8_workspaces(connection: sqlite3.Connection) -> None:
    """Named workspaces (D-094).

    - `workspaces` and `workspace_roots`: what each workspace covers, kept apart from file records.
      `scan_scopes` stay the internal scanned folders (the minimal cover of every root).
    - `user_exclusions.workspace_id`: NULL for a global exclusion, else the workspace it applies to.
      The table is rebuilt for the new uniqueness (pattern, type, workspace); no table references it.
    - Existing folders become the roots of one workspace, "My folders", which becomes active. File
      rows, vectors and existing exclusions (now global) are left exactly as they were.
    """
    connection.execute("""
        CREATE TABLE IF NOT EXISTS workspaces (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            created_at REAL NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS workspace_roots (
            workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
            path TEXT NOT NULL,
            display_path TEXT NOT NULL,
            added_at REAL NOT NULL,
            PRIMARY KEY (workspace_id, path)
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_workspace_roots_path ON workspace_roots(path)")

    columns = {row[1] for row in connection.execute("PRAGMA table_info(user_exclusions)")}
    if "workspace_id" not in columns:
        connection.execute("""
            CREATE TABLE user_exclusions_new (
                id INTEGER PRIMARY KEY,
                pattern TEXT NOT NULL,
                match_type TEXT NOT NULL CHECK (match_type IN ('directory', 'file', 'glob')),
                enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                created_at REAL NOT NULL,
                workspace_id INTEGER REFERENCES workspaces(id) ON DELETE CASCADE
            )
        """)
        connection.execute("INSERT INTO user_exclusions_new (id, pattern, match_type, enabled, created_at) "
                           "SELECT id, pattern, match_type, enabled, created_at FROM user_exclusions")
        connection.execute("DROP TABLE user_exclusions")
        connection.execute("ALTER TABLE user_exclusions_new RENAME TO user_exclusions")
    connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_user_exclusions_unique "
                       "ON user_exclusions(pattern, match_type, COALESCE(workspace_id, 0))")

    has_workspaces = connection.execute("SELECT 1 FROM workspaces LIMIT 1").fetchone() is not None
    folders = connection.execute(
        "SELECT path, COALESCE(display_path, path) AS shown, created_at FROM scan_scopes WHERE enabled = 1 ORDER BY id"
    ).fetchall()
    if folders and not has_workspaces:
        now = min(row[2] for row in folders)
        workspace_id = connection.execute("INSERT INTO workspaces (name, created_at) VALUES ('My folders', ?)",
                                          (now,)).lastrowid
        for path, shown, created_at in folders:
            connection.execute("INSERT INTO workspace_roots (workspace_id, path, display_path, added_at) "
                               "VALUES (?, ?, ?, ?)", (workspace_id, path, shown, created_at))
        connection.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('active_workspace', ?)",
                           (str(workspace_id),))


def _migration_9_task_journal(connection: sqlite3.Connection) -> None:
    """The file-task journal (M4; ASSISTANT_TASKS_MODELS §11; D-071, D-085).

    - `tasks`: one approved plan: its type, the hash of exactly what was previewed, the preview token it
      was approved under (UNIQUE: the same approval can never execute twice), its state and timestamps.
      AUTOINCREMENT, so a removed task's id is never reused and an expired id can be recognised (D-085).
    - `task_operations`: one row per primitive operation, with the fingerprints, digests, Syami's
      temporary name and the Recycle Bin item. Its state is committed before the step it describes.
    - `task_events`: every state change of every operation (the journal trace), for diagnosis.
    """
    connection.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_type TEXT NOT NULL,
            description TEXT NOT NULL,
            plan_hash TEXT NOT NULL,
            approval_token TEXT NOT NULL UNIQUE,
            state TEXT NOT NULL,
            undo_of INTEGER,
            created_at REAL NOT NULL,
            finished_at REAL,
            detail TEXT
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS task_operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
            seq INTEGER NOT NULL,
            kind TEXT NOT NULL,
            cross_volume INTEGER NOT NULL DEFAULT 0,
            source TEXT,
            destination TEXT,
            is_dir INTEGER NOT NULL DEFAULT 0,
            size INTEGER NOT NULL DEFAULT 0,
            source_fingerprint TEXT,
            source_digest TEXT,
            result_fingerprint TEXT,
            temp_path TEXT,
            bin_item TEXT,
            undo_of INTEGER,
            state TEXT NOT NULL,
            detail TEXT,
            started_at REAL,
            updated_at REAL NOT NULL,
            UNIQUE (task_id, seq)
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_task_operations_state ON task_operations(state)")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS task_events (
            operation_id INTEGER NOT NULL REFERENCES task_operations(id) ON DELETE CASCADE,
            state TEXT NOT NULL,
            at REAL NOT NULL,
            detail TEXT
        )
    """)


def _migration_10_image_vectors(connection: sqlite3.Connection) -> None:
    """M7 (D-104): one image vector per document and vision model, valid only while the file's size and
    modified time match what was encoded (otherwise it is re-encoded). Small: brute-force search."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS image_vectors (
            document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            model_id TEXT NOT NULL,
            size INTEGER NOT NULL,
            modified_at REAL NOT NULL,
            vector BLOB,
            error TEXT,
            encoded_at REAL NOT NULL,
            PRIMARY KEY (document_id, model_id)
        )
    """)


def _migration_11_attempt_guards(connection: sqlite3.Connection) -> None:
    """Group 1 (G1.3): `claim_seq` numbers each processing attempt of a document; a publication or failure is
    recorded only by the attempt that holds the latest claim. The publication tables are for the batched
    publisher (G1.5) and stay empty until then; they are created now so that Group 1 needs one schema bump.
    No table rebuild: the column is added without a CHECK."""
    columns = {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    if "claim_seq" not in columns:
        connection.execute("ALTER TABLE documents ADD COLUMN claim_seq INTEGER NOT NULL DEFAULT 0")
    connection.execute("""
        CREATE TABLE IF NOT EXISTS publication_batches (
            id INTEGER PRIMARY KEY,
            index_id INTEGER NOT NULL REFERENCES vector_indexes(id),
            mode TEXT NOT NULL CHECK (mode IN ('active', 'building')),
            batch_version INTEGER NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('open', 'committed')),
            created_at REAL NOT NULL
        )
    """)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS publication_items (
            batch_id INTEGER REFERENCES publication_batches(id) ON DELETE CASCADE,
            document_id INTEGER NOT NULL,
            claim_seq INTEGER NOT NULL,
            expected_hash TEXT,
            pipeline TEXT,
            wrote_chunks INTEGER NOT NULL,
            wrote_filename INTEGER NOT NULL,
            chunk_rows INTEGER NOT NULL,
            outcome TEXT CHECK (outcome IS NULL OR outcome IN ('admitted', 'rejected')),
            PRIMARY KEY (batch_id, document_id)
        )
    """)


def _migration_12_absence_holds(connection: sqlite3.Connection) -> None:
    """S4: reversible absence. A file confirmed gone after a complete scan is hidden at once (its document gets
    `deleted_at`, as before), but its row and search data are kept under an absence hold for a while, so a move
    into another folder, or the file coming back, reuses them instead of reading the file again. Holds are
    finalised (the ordinary tombstone clean-up) only after every scanned folder on that volume was checked again
    after the absence, and a minimum time. Deleting the document deletes its hold."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS absence_holds (
            document_id INTEGER PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
            file_id TEXT,
            volume TEXT NOT NULL,
            path TEXT NOT NULL,
            scope_id INTEGER,
            content_hash TEXT,
            absent_at REAL NOT NULL,
            scan_id INTEGER
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_absence_holds_file_id ON absence_holds(file_id)")


def _migration_13_scan_frontier(connection: sqlite3.Connection) -> None:
    """S6: durable traversal. A folder scan (a sweep: one scan session, possibly over several runs) keeps its
    folders to visit here: `pending` until listed, `listed` once every file of the listing was recorded (committed
    with them), `error` when the folder could not be listed. Files that could not be read are kept as `file_error`
    rows: an error covers the rows beneath it until the sweep ends, across restarts. A stopped sweep resumes from
    its pending folders; the rows go when the sweep ends."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS scan_frontier (
            id INTEGER PRIMARY KEY,
            scan_id INTEGER NOT NULL REFERENCES scan_sessions(id) ON DELETE CASCADE,
            path TEXT NOT NULL,
            state TEXT NOT NULL CHECK (state IN ('pending', 'listed', 'error', 'file_error')),
            identity TEXT,
            UNIQUE (scan_id, path)
        )
    """)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_scan_frontier_state ON scan_frontier(scan_id, state)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_scan_frontier_identity ON scan_frontier(scan_id, identity)")
    columns = {row[1] for row in connection.execute("PRAGMA table_info(scan_sessions)")}
    if "runs" not in columns:  # how many runs a sweep took (1 when it was never interrupted)
        connection.execute("ALTER TABLE scan_sessions ADD COLUMN runs INTEGER NOT NULL DEFAULT 1")


# The rows a worker may claim (worker.claim_documents): the partial indexes below cover only these, so a claim reads
# a few index entries instead of sorting the whole table (S8: 1.3 s per claim at 1M waiting rows before).
CLAIMABLE_INDEX_WHERE = "deleted_at IS NULL AND processing_status IN ('pending', 'processing', 'failed')"


_CLAIM_COLUMNS = "processing_status, processing_started_at, attempt_count, next_attempt_at"


def _migration_14_claim_and_status_indexes(connection: sqlite3.Connection) -> None:
    """S8, measured at 1M rows (docs/indexing/S8_RESULTS.md). Claims read two partial, covering indexes over the
    claimable rows only (in id order, and by workspace folder), never the table. /status counts from narrow indexes
    (state by status, live files per folder), and the measured processing pace reads the newest `processed_at`
    values from an index."""
    connection.execute(f"CREATE INDEX IF NOT EXISTS idx_documents_claim_id ON documents(id, path, {_CLAIM_COLUMNS}) "
                       f"WHERE {CLAIMABLE_INDEX_WHERE}")
    connection.execute(f"CREATE INDEX IF NOT EXISTS idx_documents_claim_path ON documents(path, id, {_CLAIM_COLUMNS}) "
                       f"WHERE {CLAIMABLE_INDEX_WHERE}")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_documents_state ON documents(processing_status, content_state, "
                       "deleted_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_documents_scope_live ON documents(scope_id, deleted_at)")
    connection.execute("DROP INDEX IF EXISTS idx_documents_scope_id")  # its leading column: the new one serves it
    connection.execute("CREATE INDEX IF NOT EXISTS idx_documents_processed_at ON documents(processed_at)")


# Claim order by cost (indexing performance pass, 2026-12-22): the claim takes cheap, high-value files first, so
# documents and notes become searchable before the long tail of images to OCR and large code or data files to embed.
# 0: documents (PDF, Office, OpenDocument, HTML, notebooks, RTF, e-mail, EPUB) up to 2 MiB, notes and prose up to
#    256 KiB, and any other file up to 16 KiB; 1: images (OCR; extracted in parallel); 2: documents up to 10 MiB and
#    other text and code up to 1 MiB; 3: JSON and XML data over 16 KiB (embedding time grows with size: a 40 KB JSON
#    file is ~250 passages, ~3 s on a laptop CPU) and everything larger. Refined in migration 16 (D-138).
# The expression is fixed here: the indexes below are built from it and the worker's claim queries name them with
# INDEXED BY, which fails if the text differs. Changing it needs a new migration that rebuilds both indexes.
_CLAIM_TIER_DOCUMENTS = ("'.pdf','.docx','.docm','.dotx','.dotm','.pptx','.pptm','.ppsx','.ppsm','.potx','.potm',"
                         "'.html','.htm','.xhtml','.ipynb','.rtf','.eml','.xlsx','.xlsm','.xltx','.xltm','.xls',"
                         "'.odt','.ott','.ods','.ots','.odp','.otp','.epub'")
_CLAIM_TIER_IMAGES = "'.png','.jpg','.jpeg','.bmp','.gif','.tif','.tiff','.webp'"
_CLAIM_TIER_PROSE = "'.txt','.md','.markdown','.rst','.org','.tex','.rmd','.qmd','.mdx','.adoc','.text'"
_CLAIM_TIER_DATA = "'.json','.jsonc','.xml','.geojson'"
CLAIM_TIER = (f"(CASE WHEN lower(extension) IN ({_CLAIM_TIER_DOCUMENTS}) AND size <= 2097152 THEN 0 "
              f"WHEN lower(extension) IN ({_CLAIM_TIER_IMAGES}) THEN 1 WHEN size <= 16384 THEN 0 "
              f"WHEN lower(extension) IN ({_CLAIM_TIER_PROSE}) AND size <= 262144 THEN 0 "
              f"WHEN lower(extension) IN ({_CLAIM_TIER_DATA}) THEN 3 "
              f"WHEN lower(extension) IN ({_CLAIM_TIER_DOCUMENTS}) AND size <= 10485760 THEN 2 "
              f"WHEN size <= 1048576 THEN 2 ELSE 3 END)")
CLAIM_TIERS = (0, 1, 2, 3)


def _migration_15_claim_by_cost(connection: sqlite3.Connection) -> None:
    """Claims in cost order (CLAIM_TIER), oldest first within a tier. The two claim indexes of migration 14 are
    replaced by the same partial, covering indexes led by the tier: in tier and id order, and by tier and folder."""
    connection.execute(f"CREATE INDEX IF NOT EXISTS idx_documents_claim_tier ON documents({CLAIM_TIER}, id, path, "
                       f"{_CLAIM_COLUMNS}) WHERE {CLAIMABLE_INDEX_WHERE}")
    connection.execute(f"CREATE INDEX IF NOT EXISTS idx_documents_claim_tier_path ON documents({CLAIM_TIER}, path, id, "
                       f"{_CLAIM_COLUMNS}) WHERE {CLAIMABLE_INDEX_WHERE}")
    connection.execute("DROP INDEX IF EXISTS idx_documents_claim_id")
    connection.execute("DROP INDEX IF EXISTS idx_documents_claim_path")


def _migration_16_refined_claim_tiers(connection: sqlite3.Connection) -> None:
    """Rebuild the tier claim indexes with size-bounded documents and Tier 3 structured data (json/xml/geojson)."""
    connection.execute("DROP INDEX IF EXISTS idx_documents_claim_tier")
    connection.execute("DROP INDEX IF EXISTS idx_documents_claim_tier_path")
    connection.execute(f"CREATE INDEX IF NOT EXISTS idx_documents_claim_tier ON documents({CLAIM_TIER}, id, path, "
                       f"{_CLAIM_COLUMNS}) WHERE {CLAIMABLE_INDEX_WHERE}")
    connection.execute(f"CREATE INDEX IF NOT EXISTS idx_documents_claim_tier_path ON documents({CLAIM_TIER}, path, id, "
                       f"{_CLAIM_COLUMNS}) WHERE {CLAIMABLE_INDEX_WHERE}")


MIGRATIONS: list[tuple[int, Callable[[sqlite3.Connection], None]]] = [
    (1, _migration_1_base_schema_and_identity_keys),
    (2, _migration_2_lifecycle),
    (3, _migration_3_live_vector_versions),
    (4, _migration_4_index_versions),
    (5, _migration_5_formats_and_exclusions),
    (6, _migration_6_folder_display_paths),
    (7, _migration_7_scan_outcome),
    (8, _migration_8_workspaces),
    (9, _migration_9_task_journal),
    (10, _migration_10_image_vectors),
    (11, _migration_11_attempt_guards),
    (12, _migration_12_absence_holds),
    (13, _migration_13_scan_frontier),
    (14, _migration_14_claim_and_status_indexes),
    (15, _migration_15_claim_by_cost),
    (16, _migration_16_refined_claim_tiers),
]

LATEST_SCHEMA_VERSION = MIGRATIONS[-1][0]

# Before migrating an existing database, the owner keeps a copy of it (G1.3, D-4): an older Syami refuses a
# migrated database, and this copy is how to go back. It is named after the version it precedes.
BACKUP_BEFORE_VERSION = LATEST_SCHEMA_VERSION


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
