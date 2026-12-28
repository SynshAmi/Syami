"""What `/status` reports (M2): folders, index contents, the processing queue and failures.

`index_status` is read-only: it counts rows in SQLite and never touches files, LanceDB or the network.
`storage_status` (Group 0) is read-only too: it walks the data folder (cached for a minute), measures free
space, and reads the active index's own size from LanceDB without writing. The session adds what only it
knows (the background lane, the models) when it renders the report.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

from syami.application.folders import Folder, list_folders_in
from syami.domain.document import ContentState, ExtractionStatus
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.runtime.storage_accounting import Usage


@dataclass(frozen=True)
class Unread:
    """What happens next to the files Syami couldn't read, and whether names reach search (D-122)."""
    retrying: int = 0       # reading failed; another try is scheduled
    gave_up: int = 0        # reading failed MAX_ATTEMPTS times: not tried again unless the file changes
    names_waiting: int = 0  # unsupported or unread, and the name is not in search yet: found by exact name only


def _unread(connection, predicate_sql: str = "1", params=()) -> Unread:
    from syami.application.documents.lifecycle import MAX_ATTEMPTS

    row = connection.execute(
        "SELECT COALESCE(SUM(processing_status = 'failed' AND attempt_count < ?), 0) AS retrying, "
        "COALESCE(SUM(processing_status = 'failed' AND attempt_count >= ?), 0) AS gave_up, "
        "COALESCE(SUM(indexed_filename_version IS NULL), 0) AS names_waiting "
        f"FROM documents WHERE processing_status IN ('failed', 'unsupported') AND deleted_at IS NULL AND ({predicate_sql})",
        (MAX_ATTEMPTS, MAX_ATTEMPTS, *params)).fetchone()
    return Unread(int(row["retrying"]), int(row["gave_up"]), int(row["names_waiting"]))


@dataclass(frozen=True)
class IndexStatus:
    folders: tuple[Folder, ...]
    files: int  # live rows (every file in the folders, D-018)
    content: dict[str, int] = field(default_factory=dict)  # content_state -> count; "not_processed" for NULL
    queued: int = 0  # waiting for extraction (pending or in progress)
    failed: int = 0  # extraction failed (retried under P-010)
    awaiting_cleanup: int = 0  # tombstones the reconciler still has to finish
    index_model: str | None = None  # the active vector index's embedding model
    index_building: bool = False  # a separate index is being built (D-050)
    held: int = 0  # files gone since a scan, hidden, their search data kept in case they moved (S4)
    # S7: every live file in exactly one of COVERAGE_KEYS (they add up to `files`), and the measured time the
    # waiting files need at the recent pace (None until there is enough recent work to measure).
    coverage: dict[str, int] = field(default_factory=dict)
    remaining_seconds: float | None = None
    unread: Unread = field(default_factory=Unread)


# Non-overlapping, in this precedence: waiting to be read (pending or being read), could not be read yet,
# searchable by contents, by name and details only (no readable text), a type Syami cannot read, and anything else
# (searchable by name for now).
COVERAGE_KEYS = ("waiting", "failed", "content", "details", "unsupported", "other")



def category_of(status: str | None, state: str | None) -> str:
    """The one coverage category of a live file (COVERAGE_KEYS, in that precedence)."""
    if status in (ExtractionStatus.PENDING.value, ExtractionStatus.PROCESSING.value):
        return "waiting"
    if status == ExtractionStatus.FAILED.value:
        return "failed"
    if state == ContentState.CONTENT_INDEXED.value:
        return "content"
    if state == ContentState.METADATA_ONLY.value:
        return "details"
    if ExtractionStatus.UNSUPPORTED.value in (state, status):
        return "unsupported"
    return "other"

# The pace estimate (S7) is measured, never assumed: from the times the most recent files finished processing
# (at least RATE_SAMPLES in the last RATE_WINDOW seconds, at least RATE_MIN_SAMPLES). A pause between two of them
# counts as at most IDLE_GAP seconds of work, so time the lane spent idle or paused does not slow the pace down.
# When the latest RATE_SAMPLES files span less than RATE_TARGET_BUSY seconds of work (fast files, published in batches:
# D-124), older ones are added, up to RATE_MAX_SAMPLES, until they do.
# D-131: 5 files and 3 seconds of measured work are enough for a first, loosely rounded estimate ("about 2 minutes
# left"); with 20 and 10 a workspace of a few dozen files was nearly done before any estimate appeared, so the line
# said "estimating time…" at 14 of 23. The estimate is refined from every file that finishes after that.
RATE_SAMPLES = 50
RATE_MAX_SAMPLES = 2000
RATE_MIN_SAMPLES = 5
RATE_MIN_BUSY = 3.0  # enough for a first estimate
RATE_TARGET_BUSY = 10.0  # how much work the estimate reads when there is that much
RATE_WINDOW = 24 * 3600.0
IDLE_GAP = 120.0
SAME_BATCH = 0.05  # files recorded within this many seconds of each other were published together


def processing_rate(connection, now: float, extensions: tuple[str, ...] | None = None) -> float | None:
    """Files per second at the recent pace (of files with these extensions, when given), or None when too little
    recent work was measured."""
    only = ""
    params: tuple = (now - RATE_WINDOW,)
    if extensions:
        only = f"AND lower(extension) IN ({', '.join('?' * len(extensions))}) "
        params += tuple(extensions)
    rows = connection.execute(  # newest first, read only as far as needed
        "SELECT processed_at FROM documents WHERE processed_at > ? "
        # `+`: read the newest from the processed_at index, never the status index (S8)
        "AND +processing_status IN ('completed', 'unsupported', 'failed') " + only +
        "ORDER BY processed_at DESC LIMIT ?", params + (RATE_MAX_SAMPLES,))
    first = rows.fetchone()
    if first is None:
        return None
    later, count, busy = first[0], 1, 0.0
    for (earlier,) in rows:
        if count >= RATE_SAMPLES and busy >= RATE_TARGET_BUSY:
            break
        busy += min(later - earlier, IDLE_GAP)
        later, count = earlier, count + 1
    if count < RATE_MIN_SAMPLES or busy < RATE_MIN_BUSY:  # e.g. one batch published at once: no pace in it
        return None
    return (count - 1) / busy


def kind_costs(connection, now: float) -> dict[str, float]:
    """Seconds one file of each kind took lately. The time between two finished files belongs to the later one alone, so
    the kinds' costs add up to the time that really passed: counting it for every kind being read at the time told the
    owner "about 6 hours" for 90 minutes (2026-12-28). A batch published at once shares its time evenly."""
    from syami.domain.document import FORMAT_FAMILIES

    rows = connection.execute(  # newest first; `+` as in processing_rate
        "SELECT processed_at, lower(extension) FROM documents WHERE processed_at > ? "
        "AND +processing_status IN ('completed', 'unsupported', 'failed') ORDER BY processed_at DESC LIMIT ?",
        (now - RATE_WINDOW, RATE_MAX_SAMPLES)).fetchall()
    spent: dict[str, float] = {}
    count: dict[str, int] = {}
    batch: list[str] = []
    for position, (finished, extension) in enumerate(rows):
        batch.append(FORMAT_FAMILIES.get(extension or "", "other"))
        earlier = rows[position + 1][0] if position + 1 < len(rows) else None
        if earlier is None:
            break  # when the oldest one began is not known
        if finished - earlier < SAME_BATCH:
            continue
        for family in batch if finished - earlier <= IDLE_GAP else ():  # longer: Syami was closed or paused
            spent[family] = spent.get(family, 0.0) + (finished - earlier) / len(batch)
            count[family] = count.get(family, 0) + 1
        batch = []
    return {family: spent[family] / n for family, n in count.items() if n >= RATE_MIN_SAMPLES}


def remaining_seconds(connection, now: float, predicate_sql: str = "1", params: tuple = ()) -> float | None:
    """The measured time the waiting files need (D-129): each kind of file (pictures, PDFs, text ...) at its own
    recent cost, since they differ by orders of magnitude (D-124: about 5 pictures a second, 0.3 large text files a
    second). A kind with too few recent files uses the overall pace; None when no pace is measured yet."""
    from syami.domain.document import FORMAT_FAMILIES

    waiting: dict[str, int] = {}
    for extension, count in connection.execute(
            "SELECT lower(extension), COUNT(*) FROM documents WHERE deleted_at IS NULL "
            f"AND processing_status IN ('pending', 'processing') AND ({predicate_sql}) GROUP BY 1", params):
        family = FORMAT_FAMILIES.get(extension or "", "other")
        waiting[family] = waiting.get(family, 0) + count
    if not waiting:
        return None
    overall = processing_rate(connection, now)
    if overall is None:
        return None
    costs = kind_costs(connection, now)
    return sum(count * costs.get(family, 1 / overall) for family, count in waiting.items())


def index_status(db_path=None) -> IndexStatus:
    init_db(db_path)
    connection = get_connection(db_path)
    try:
        # One read transaction: every count and the folders below come from the same snapshot, so a scan that
        # commits meanwhile is either wholly seen or not at all (a folder's finished first look with its files not
        # yet counted read as "nothing waiting").
        connection.execute("BEGIN")
        # Every count from one pass over the table (S8: six passes took 4 s at 1M rows).
        files = queued = failed = removed = 0
        content = {state.value: 0 for state in ContentState}
        content["not_processed"] = 0
        coverage = dict.fromkeys(COVERAGE_KEYS, 0)
        for row in connection.execute(
                "SELECT processing_status AS status, content_state AS state, deleted_at IS NULL AS live, "
                "COUNT(*) AS n FROM documents GROUP BY processing_status, content_state, deleted_at IS NULL"):
            if not row["live"]:
                removed += row["n"]
                continue
            files += row["n"]
            content[row["state"] or "not_processed"] = content.get(row["state"] or "not_processed", 0) + row["n"]
            coverage[category_of(row["status"], row["state"])] += row["n"]
        queued, failed = coverage["waiting"], coverage["failed"]
        held = connection.execute("SELECT COUNT(*) FROM absence_holds").fetchone()[0]
        held_removed = connection.execute(
            "SELECT COUNT(*) FROM absence_holds h JOIN documents d ON d.id = h.document_id "
            "WHERE d.deleted_at IS NOT NULL").fetchone()[0]
        cleanup = removed - held_removed  # tombstones the reconciler still has to finish (held rows are kept)
        remaining = remaining_seconds(connection, time.time()) if coverage["waiting"] else None
        unread = _unread(connection)
        active = connection.execute("SELECT model_id FROM vector_indexes WHERE state = 'active'").fetchone()
        building = connection.execute("SELECT 1 FROM vector_indexes WHERE state = 'building'").fetchone() is not None
        folders = tuple(list_folders_in(connection))
    finally:
        connection.close()  # ends the read transaction (nothing was written)
    return IndexStatus(folders, files, content, queued, failed, cleanup,
                       active["model_id"] if active else None, building, held, coverage, remaining, unread)


# --- one workspace, for the session's start-up lines (D-121) ---------------------------------------------------------

@dataclass(frozen=True)
class WorkspaceProgress:
    """One workspace's files and how far Syami has got with them: its folders as `/folders` shows them, each of its
    live files counted once (COVERAGE_KEYS, the same categories as `/status`), and the measured time left."""
    folders: tuple[Folder, ...]
    files: int
    coverage: dict[str, int]
    remaining_seconds: float | None = None
    unread: Unread = field(default_factory=Unread)

    @property
    def outcome(self) -> str:
        """Once nothing waits (`stage` ready): `complete` (every file read, or of a type Syami can't read), `retrying`
        (some files couldn't be read and another try is scheduled) or `partial` (some couldn't be read and won't be
        tried again unless they change)."""
        if self.unread.retrying:
            return "retrying"
        if self.coverage.get("failed"):
            return "partial"
        return "complete"

    @property
    def stage(self) -> str:
        """`no_folders` (the workspace has none yet), `not_started` (no folder looked at yet), `first_look` (a folder's
        first look through has not reached its end), `looking` (a look resumed after a break is unfinished), `reading`
        (files wait to be read) or `ready`. Never `ready` while a folder's first look is unfinished: until then nothing
        says how much there is."""
        if not self.folders:
            return "no_folders"
        if all(folder.last_scan_at is None for folder in self.folders):
            return "not_started"
        if any(folder.last_full_check_at is None for folder in self.folders):
            return "first_look"
        if any(folder.folders_to_list for folder in self.folders):
            return "looking"
        if self.coverage.get("waiting"):
            return "reading"
        return "ready"


def workspace_progress(db_path, workspace) -> WorkspaceProgress:
    """Read-only, like `index_status`, but only the workspace's files (its roots minus its own exclusions)."""
    from syami.application.workspaces import root_folders_in, workspace_predicate

    init_db(db_path)
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN")  # one snapshot for the counts and the folders, as in index_status
        predicate = workspace_predicate(connection, workspace)
        coverage = dict.fromkeys(COVERAGE_KEYS, 0)
        for row in connection.execute(
                "SELECT processing_status AS status, content_state AS state, COUNT(*) AS n FROM documents "
                f"WHERE deleted_at IS NULL AND ({predicate.sql}) GROUP BY processing_status, content_state",
                predicate.params):
            coverage[category_of(row["status"], row["state"])] += row["n"]
        remaining = (remaining_seconds(connection, time.time(), predicate.sql, tuple(predicate.params))
                     if coverage["waiting"] else None)
        unread = _unread(connection, predicate.sql, predicate.params)
        folders = tuple(root_folders_in(connection, workspace)) if workspace is not None else ()
    finally:
        connection.close()  # ends the read transaction (nothing was written)
    return WorkspaceProgress(folders, sum(coverage.values()), coverage, remaining, unread)


# --- storage (Group 0) ---------------------------------------------------------------------------------------

@dataclass(frozen=True)
class IndexFolderUsage:
    name: str
    state: str  # active | building | previous | abandoned | discarded | unregistered
    data: Usage
    fulltext: Usage
    metadata: Usage
    live_bytes: int | None = None  # active index only: LanceDB's own size of the latest version (logical)

    @property
    def total(self) -> Usage:
        return self.data.plus(self.fulltext).plus(self.metadata)

    @property
    def older_versions_estimate(self) -> int | None:
        """Table data held only by older versions (data files minus the latest version's size): an estimate."""
        if self.live_bytes is None:
            return None
        return max(0, self.data.bytes - self.live_bytes)


@dataclass(frozen=True)
class StorageStatus:
    """What `/status` shows about space: measured file sizes by category, free space, the reserve, and
    whether anything is paused for space (and why)."""
    report: Any  # storage_accounting.StorageReport
    indexes: tuple[IndexFolderUsage, ...]
    free_bytes: int | None  # measured now
    total_bytes: int | None
    reserve_bytes: int
    reserve_problem: str | None  # an invalid setting was ignored (the default reserve applies)
    blocked: tuple[Any, ...]  # disk_space.SpaceVerdict, one per paused operation
    measured_seconds_ago: float
    backup: tuple[str, int] | None = None  # the copy taken before the schema-11 upgrade (G1.3): (name, bytes)
    sqlite: tuple[str, bool] | None = None  # (SQLite version, in the affected range) (G1.7)


def storage_status(db_path=None, refresh: bool = False) -> StorageStatus:
    """Read-only. The folder walk is cached (storage_accounting); free space is measured now."""
    from syami.infrastructure.runtime.disk_space import guard_for_database
    from syami.infrastructure.runtime.paths import data_root_for
    from syami.infrastructure.runtime.storage_accounting import accounting_for

    root = data_root_for(db_path)
    report = accounting_for(root).report(refresh=refresh)
    guard = guard_for_database(db_path)
    settings = guard.settings()
    free, total = guard.free_space()
    states = _index_states(db_path)
    indexes = []
    for name, parts in sorted(report.indexes.items()):
        state = states.get(name.lower(), "unregistered")
        live = _live_bytes(root / name, report.measured_at) if state == "active" else None
        indexes.append(IndexFolderUsage(name, state, parts["index_data"], parts["index_fulltext"],
                                        parts["index_metadata"], live))
    blocked = tuple(sorted(guard.blocked().values(), key=lambda verdict: verdict.operation))
    return StorageStatus(report, tuple(indexes), free, total, settings.min_free_bytes, settings.problem, blocked,
                         max(0.0, time.time() - report.measured_at), _backup(db_path), _sqlite())


def _sqlite() -> tuple[str, bool]:
    from syami.infrastructure.database.db import sqlite_runtime

    return sqlite_runtime()


def _backup(db_path) -> tuple[str, int] | None:
    """The newest copy taken before a database update (`syami.db.pre<version>.bak`), if any is still there."""
    from pathlib import Path

    from syami.infrastructure.runtime.paths import default_sqlite_path

    db = Path(db_path if db_path is not None else default_sqlite_path())
    try:
        copies = sorted(db.parent.glob(db.name + ".pre*.bak"), key=lambda p: p.stat().st_mtime)
        return (copies[-1].name, copies[-1].stat().st_size) if copies else None
    except OSError:  # none (a new data folder, or the owner deleted it)
        return None


def _index_states(db_path) -> dict[str, str]:
    try:
        connection = get_connection(db_path)
        try:
            return {row["directory"].lower(): row["state"]
                    for row in connection.execute("SELECT directory, state FROM vector_indexes ORDER BY id")}
        finally:
            connection.close()
    except Exception:  # no registry yet (a fresh data folder): every folder is unregistered
        return {}


_LIVE_CACHE: dict[str, tuple[float, int | None]] = {}


def _live_bytes(folder, measured_at: float) -> int | None:
    """The active index's live bytes, read once per accounting walk (opens LanceDB read-only)."""
    key = str(folder).lower()
    cached = _LIVE_CACHE.get(key)
    if cached is not None and cached[0] == measured_at:
        return cached[1]
    try:
        from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

        sizes = LanceDBVectorStore(db_path=folder, read_only=True).live_bytes()
        value = None if any(v is None for v in sizes.values()) else sum(v or 0 for v in sizes.values())
    except Exception:
        value = None
    _LIVE_CACHE[key] = (measured_at, value)
    return value
