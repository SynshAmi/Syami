"""G1.4: start-up recovery of claims, scan sessions and index folders (GROUP_1_REVISED_IMPLEMENTATION_PLAN.md §8).

The real-process tests (T1.4-a, T1.4-b) kill an interactive session (SessionCoordinator: index lock, background
lane, isolated extraction child) at a named barrier with `taskkill /T /F`, then start a new session through the
same path. Nothing is edited by hand between the kill and the restart, and no lease is expired: what is recovered
is recovered by the product. T1.4-b adds two leftovers a kill can cause elsewhere (a scan session left running and
an index folder whose deletion was cut short), written directly into the scratch data folder as fixture state.
The in-process tests cover each recovery step, its idempotence and its place in the start-up order (T1.4-c).
"""
from pathlib import Path
import shutil
import sys
import time

import pytest

from syami.application import index_registry
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import AttemptRejected, DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import (
    FTS_REPAIR_KEY,
    IndexRegistryError,
    active_store,
    discard_previous,
    finish_folder_deletions,
    request_fts_repair,
)
from syami.application.recovery import recover_index_state
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.runtime import test_barrier as tb
from syami.infrastructure.runtime.disk_space import SpaceVerdict
from syami.infrastructure.vector.errors import StoragePressure
from tests.process_harness import SyamiChild, database_state, setup_home, write_text_files
from tests.search_env import BagOfWordsEmbedder, SearchEnv

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the crash harness is Windows only")


# --- helpers ----------------------------------------------------------------------------------------------------------
@pytest.fixture
def env(tmp_path):
    env = SearchEnv(tmp_path / "files", tmp_path / "data" / "syami.db")
    for number in range(6):
        env.write(f"notes/n{number}.txt", f"uniqueword{number:04} kalman filters and orbit notes {number}")
    env.index()
    return env


def _service(env) -> DocumentProcessingService:
    embedder = BagOfWordsEmbedder()
    return DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens), embedder=embedder,
                                     db_path=env.db)  # type: ignore[arg-type]


def _sql(db, statement, parameters=()):
    connection = get_connection(db)
    try:
        rows = [dict(row) for row in connection.execute(statement, parameters)]
        connection.commit()
        return rows
    finally:
        connection.close()


def _rows(db, ids):
    marks = ",".join("?" * len(ids))
    return {row["id"]: row for row in _sql(db, f"SELECT * FROM documents WHERE id IN ({marks})", tuple(ids))}


def _add_index_record(db, directory: str, state: str) -> int:
    rows = _sql(db, "INSERT INTO vector_indexes (directory, schema_version, model_id, state, created_at, retired_at) "
                    "VALUES (?, 1, 'old-model', ?, ?, ?) RETURNING id", (directory, state, time.time(), time.time()))
    return rows[0]["id"]


def _leftover_folder(db, name: str) -> Path:
    folder = Path(db).parent / name
    (folder / "chunks.lance" / "data").mkdir(parents=True)
    (folder / "chunks.lance" / "data" / "part.lance").write_bytes(b"x" * 4096)
    return folder


# --- step 1: orphaned claims ------------------------------------------------------------------------------------------
def test_orphaned_claims_go_back_to_pending_without_an_attempt(env):
    env.write("notes/n0.txt", "changed content so the document is pending again")
    from syami.application.indexing import index_directory

    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))
    claims = DocumentProcessingWorker(processing_service=_service(env), db_path=env.db).claim_documents(10)
    assert claims, "the changed file was not claimable"
    ids = [claim.document_id for claim in claims]
    before = _rows(env.db, ids)

    report = recover_index_state(env.db)

    after = _rows(env.db, ids)
    assert report.claims_released == len(ids)
    for document_id in ids:
        assert after[document_id]["processing_status"] == "pending"
        assert after[document_id]["processing_started_at"] is None
        assert after[document_id]["claim_seq"] == before[document_id]["claim_seq"] + 1
        assert after[document_id]["attempt_count"] == before[document_id]["attempt_count"]  # no attempt used
    # The killed attempt can no longer publish anything (G1.3): its claim is stale.
    with pytest.raises(AttemptRejected):
        _service(env).process_document(claims[0].document_id, claim=claims[0])
    assert _rows(env.db, [claims[0].document_id])[claims[0].document_id]["processing_status"] == "pending"
    # And the documents are claimable at once, with no lease to wait out.
    again = DocumentProcessingWorker(processing_service=_service(env), db_path=env.db).run(batch_size=10)
    assert again["completed"] == len(ids)
    assert recover_index_state(env.db).claims_released == 0  # idempotent


# --- step 2: interrupted scans ----------------------------------------------------------------------------------------
def test_running_scan_sessions_from_before_the_owner_started_are_closed(env):
    scope = _sql(env.db, "SELECT id FROM scan_scopes LIMIT 1")[0]["id"]
    owner_since = time.time()
    _sql(env.db, "INSERT INTO scan_sessions (scope_id, started_at, status) VALUES (?, ?, 'running')",
         (scope, owner_since - 600))
    _sql(env.db, "INSERT INTO scan_sessions (scope_id, started_at, status) VALUES (?, ?, 'running')",
         (scope, owner_since + 1))  # this process's own scan, started after it became the owner

    report = recover_index_state(env.db, owner_since=owner_since)

    sessions = _sql(env.db, "SELECT started_at, status, outcome, completed_at FROM scan_sessions ORDER BY id")
    old = [s for s in sessions if s["started_at"] == owner_since - 600][0]
    mine = [s for s in sessions if s["started_at"] == owner_since + 1][0]
    assert report.scans_closed == 1
    assert (old["status"], old["outcome"]) == ("failed", "stopped") and old["completed_at"] is not None
    assert mine["status"] == "running"


# --- step 3: interrupted folder deletions -----------------------------------------------------------------------------
def test_folders_of_discarded_and_abandoned_indexes_are_finished(env):
    discarded = _leftover_folder(env.db, "lancedb-old1")
    abandoned = _leftover_folder(env.db, "lancedb-old2")
    _add_index_record(env.db, "lancedb-old1", "discarded")
    _add_index_record(env.db, "lancedb-old2", "abandoned")
    active = active_store(env.db)._db_path

    report = recover_index_state(env.db)

    assert sorted(report.folders_removed) == ["lancedb-old1", "lancedb-old2"]
    assert not discarded.exists() and not abandoned.exists()
    assert active.exists() and env.search("kalman").results  # the active index is untouched
    assert recover_index_state(env.db).folders_removed == []  # idempotent


def test_a_folder_outside_the_data_root_or_still_live_is_never_deleted(env, tmp_path):
    outside = tmp_path / "elsewhere" / "lancedb-x"
    outside.mkdir(parents=True)
    (outside / "keep.txt").write_text("keep")
    _sql(env.db, "INSERT INTO vector_indexes (directory, state, created_at) VALUES (?, 'discarded', 0)",
         ("../elsewhere/lancedb-x",))
    not_an_index = Path(env.db).parent / "notes"
    not_an_index.mkdir()
    _sql(env.db, "INSERT INTO vector_indexes (directory, state, created_at) VALUES ('notes', 'abandoned', 0)")

    removed, left = finish_folder_deletions(env.db)

    assert removed == [] and sorted(left) == ["lancedb-x", "notes"]
    assert (outside / "keep.txt").exists() and not_an_index.exists()


def test_discard_previous_records_the_state_before_deleting(env, monkeypatch):
    folder = _leftover_folder(env.db, "lancedb-prev")
    index_id = _add_index_record(env.db, "lancedb-prev", "previous")

    def cut_short(path, *args, **kwargs):
        raise PermissionError("a file is held open")  # e.g. a kill or a reader's handle part-way through

    real_rmtree = shutil.rmtree
    monkeypatch.setattr(index_registry.shutil, "rmtree", cut_short)
    with pytest.raises(PermissionError):
        discard_previous(env.db, index_id)
    assert _sql(env.db, "SELECT state FROM vector_indexes WHERE id = ?", (index_id,))[0]["state"] == "discarded"
    assert folder.exists()
    with pytest.raises(IndexRegistryError):  # it is no longer a previous index: no second deletion request
        discard_previous(env.db, index_id)

    left = recover_index_state(env.db)  # still failing: kept for the next start
    assert left.folders_left == ["lancedb-prev"] and folder.exists()
    monkeypatch.setattr(index_registry.shutil, "rmtree", real_rmtree)
    assert recover_index_state(env.db).folders_removed == ["lancedb-prev"] and not folder.exists()


# --- step 4: a reader's full-text repair request ----------------------------------------------------------------------
def _drop_fts(folder: Path, table: str) -> None:
    import lancedb

    opened = lancedb.connect(str(folder)).open_table(table)
    for index in opened.list_indices():
        if str(getattr(index, "index_type", "")).upper() == "FTS":
            opened.drop_index(index.name)


def _has_fts(folder: Path, table: str) -> bool:
    import lancedb

    opened = lancedb.connect(str(folder)).open_table(table)
    return any(str(getattr(i, "index_type", "")).upper() == "FTS" for i in opened.list_indices())


def test_a_requested_fulltext_index_is_created_at_recovery(env):
    folder = active_store(env.db)._db_path
    _drop_fts(folder, "chunks")
    request_fts_repair(env.db, "chunks")

    report = recover_index_state(env.db)

    assert report.fulltext == "repaired" and _has_fts(folder, "chunks")
    assert _sql(env.db, "SELECT 1 FROM meta WHERE key = ?", (FTS_REPAIR_KEY,)) == []
    assert recover_index_state(env.db).fulltext == "none"


def test_a_fulltext_repair_refused_for_space_stays_requested(env, monkeypatch):
    folder = active_store(env.db)._db_path
    _drop_fts(folder, "chunks")
    request_fts_repair(env.db, "chunks")
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    def refused(self, operation, estimate):
        raise StoragePressure(SpaceVerdict(False, operation, "insufficient_free_space", 0, 10**9, estimate, "C:", time.time()))

    monkeypatch.setattr(LanceDBVectorStore, "_require_space", refused)
    report = recover_index_state(env.db)

    assert report.fulltext == "waiting_for_space" and not _has_fts(folder, "chunks")
    assert _sql(env.db, "SELECT value FROM meta WHERE key = ?", (FTS_REPAIR_KEY,)) == [{"value": "chunks"}]


# --- T1.4-c: the order at start-up -------------------------------------------------------------------------------------
class _RecordingLane:
    def __init__(self, order):
        self.order, self.busy = order, False

    def start(self, run_now=False):
        self.order.append("lane")

    def stop(self, timeout=None):
        return True


def test_task_recovery_runs_first_then_index_recovery_then_the_lane(env, monkeypatch):
    from syami.application.session import coordinator as coordinator_module
    from syami.application.session.coordinator import SessionCoordinator

    order: list[str] = []
    monkeypatch.setattr(SessionCoordinator, "recover_tasks", lambda self: order.append("tasks"))
    real = coordinator_module.SessionCoordinator.recover_index

    def recover_index(self, owner_since):
        order.append("index")
        real(self, owner_since)

    monkeypatch.setattr(SessionCoordinator, "recover_index", recover_index)
    session = SessionCoordinator(env.db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                                 owner_retry_seconds=3600, lane=_RecordingLane(order))  # type: ignore[arg-type]
    session.start()
    try:
        assert session.is_index_owner
        assert order == ["tasks", "index", "lane"]
        assert session.recovery_report is not None
    finally:
        session.shutdown()


def test_an_observer_recovers_only_when_it_takes_over(env, monkeypatch):
    from syami.application.session.coordinator import SessionCoordinator

    first_order: list[str] = []
    second_order: list[str] = []
    owner = SessionCoordinator(env.db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                               owner_retry_seconds=3600, lane=_RecordingLane(first_order))  # type: ignore[arg-type]
    observer = SessionCoordinator(env.db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                                  owner_retry_seconds=0.05, lane=_RecordingLane(second_order))  # type: ignore[arg-type]
    owner.start()
    _sql(env.db, "UPDATE documents SET processing_status = 'processing', processing_started_at = ? "
                 "WHERE id = (SELECT MIN(id) FROM documents)", (time.time(),))  # the owner's claim in progress
    real = SessionCoordinator.recover_index
    monkeypatch.setattr(SessionCoordinator, "recover_index",
                        lambda self, since: (second_order.append("index") if self is observer else None,
                                             real(self, since)))
    observer.start()
    try:
        time.sleep(0.3)
        assert observer.observing and second_order == []  # an observer never recovers: the owner's claim stays
        assert _sql(env.db, "SELECT COUNT(*) AS n FROM documents WHERE processing_status = 'processing'")[0]["n"] == 1
        owner.shutdown()  # the owner leaves (here gracefully, its claim still recorded): the observer takes over
        deadline = time.monotonic() + 10
        while "lane" not in second_order and time.monotonic() < deadline:
            time.sleep(0.02)
        assert second_order == ["index", "lane"]
        assert observer.recovery_report.claims_released == 1
    finally:
        observer.shutdown()
        owner.shutdown()


# --- T1.4-a: a real kill, then a normal restart -----------------------------------------------------------------------
def _restart_until_first_cycle(run: Path, home: Path, name: str) -> tuple[SyamiChild, dict, float]:
    """A normal session restart. Returns the child (still running), its `started` event and the seconds from
    starting the process to its first claim (the `claimed` barrier, released at once)."""
    child = SyamiChild(run, home, name, stop_at=[tb.CLAIMED])
    started = time.monotonic()
    child.start("session", "3600", "0")
    child.wait_reached(tb.CLAIMED, timeout=180)
    first_claim = time.monotonic() - started
    child.release(tb.CLAIMED)  # the release file stays: every later claim passes straight through
    started_event = child.wait_event("started")
    child.wait_event("cycle", timeout=300)
    return child, started_event, first_claim


@windows_only
@pytest.mark.parametrize("barrier,skip", [(tb.CLAIMED, 1), (tb.EXTRACTING, 3), (tb.CHUNKS_APPENDED, 2)],
                         ids=["after_claim", "during_extraction", "after_append_before_commit"])
def test_a_killed_owner_is_recovered_at_the_next_start_without_the_lease(tmp_path, barrier, skip):
    run, home, folder = tmp_path / "run", tmp_path / "home", tmp_path / "files"
    write_text_files(folder, 24)
    setup_home(run, home, folder)

    # `skip` counts documents: the single publisher (with batching, publication barriers come once per batch).
    victim = SyamiChild(run, home, "victim", stop_at=[barrier], skip=skip,
                        extra_env={"SYAMI_INDEXING_PUBLISHER": "single"}).start("session", "3600", "0")
    victim.wait_reached(barrier, timeout=180)
    victim.kill()
    killed = database_state(home)
    orphaned = killed["processing_ids"]
    assert orphaned, f"nothing was left claimed by the kill at {barrier}: {killed}"

    restart, started, first_claim = _restart_until_first_cycle(run, home, "restart")
    try:
        assert started["owner"] is True
        assert started["recovery"]["claims_released"] == len(orphaned)
        assert first_claim < 60, f"first claim {first_claim:.1f} s after the restart"
        end = database_state(home)
    finally:
        restart.kill()
    # The killed attempt's documents were claimed and completed in the first cycle: no lease was waited out.
    assert end["processing_ids"] == []
    assert end["status"] == {"completed": 24}, end
    assert end["live_missing"] == [] and end["unadmitted_versions"] == {} and end["inconsistencies"] == []
    print(f"\n{barrier}: {len(orphaned)} orphaned claim(s); first claim {first_claim:.2f} s after the restart")


# --- T1.4-b: a kill during recovery, then a restart --------------------------------------------------------------------
@windows_only
def test_a_kill_during_recovery_converges_at_the_next_start(tmp_path):
    run, home, folder = tmp_path / "run", tmp_path / "home", tmp_path / "files"
    write_text_files(folder, 24)
    setup_home(run, home, folder)
    db = home / "syami.db"

    victim = SyamiChild(run, home, "victim", stop_at=[tb.CLAIMED], skip=1).start("session", "3600", "0")
    victim.wait_reached(tb.CLAIMED, timeout=180)
    victim.kill()
    orphaned = database_state(home)["processing_ids"]
    assert orphaned
    # Two more leftovers a kill can leave: a scan session still `running`, and an index folder whose deletion was
    # cut short (state recorded, folder still there).
    scope = _sql(db, "SELECT id FROM scan_scopes LIMIT 1")[0]["id"]
    _sql(db, "INSERT INTO scan_sessions (scope_id, started_at, status) VALUES (?, ?, 'running')",
         (scope, time.time() - 60))
    leftover = _leftover_folder(db, "lancedb-gone")
    _add_index_record(db, "lancedb-gone", "discarded")

    # A restart killed inside recovery: the claims were released (committed), the folder not yet removed.
    interrupted = SyamiChild(run, home, "interrupted", stop_at=[tb.RECOVERING]).start("session", "3600", "0")
    interrupted.wait_reached(tb.RECOVERING, timeout=180)
    interrupted.kill()
    middle = database_state(home)
    assert middle["processing_ids"] == []
    assert leftover.exists()
    assert _sql(db, "SELECT COUNT(*) AS n FROM scan_sessions WHERE status = 'running'")[0]["n"] == 0

    restart, started, _ = _restart_until_first_cycle(run, home, "restart")
    try:
        assert started["recovery"]["claims_released"] == 0  # already released by the interrupted recovery
        assert started["recovery"]["folders_removed"] == ["lancedb-gone"]
        end = database_state(home)
    finally:
        restart.kill()
    assert not leftover.exists()
    assert end["processing_ids"] == [] and end["status"] == {"completed": 24}, end
    assert end["live_missing"] == [] and end["unadmitted_versions"] == {} and end["inconsistencies"] == []
    assert _sql(db, "SELECT COUNT(*) AS n FROM scan_sessions WHERE status = 'running'")[0]["n"] == 0


# --- /status lists the copy taken before the schema-11 upgrade (G1.3 follow-up) -----------------------------------------
def test_status_lists_the_pre_update_backup_while_it_exists(env):
    from syami.application.status import storage_status
    from syami.infrastructure.database.db import backup_path
    from syami.interface.render import storage_lines

    def backup_rows():
        return [row for row in storage_lines(storage_status(env.db, refresh=True)) if row[0] == "Backup"]

    assert backup_rows() == []  # a new data folder: no upgrade, no copy
    backup_path(env.db).write_bytes(b"\0" * 2048)
    rows = backup_rows()
    assert len(rows) == 1 and backup_path(env.db).name in rows[0][1] and "older Syami version" in rows[0][1]
    backup_path(env.db).unlink()  # the owner deleted it
    assert backup_rows() == []


# --- G1.7: SQLite runtime visibility ---------------------------------------------------------------------------------------
@pytest.mark.parametrize("version, affected", [("3.44.5", True), ("3.44.6", False), ("3.45.0", True), ("3.49.1", True),
                                               ("3.50.6", True), ("3.50.7", False), ("3.51.2", True),
                                               ("3.51.3", False), ("3.52.0", False)])
def test_the_sqlite_version_is_checked_against_the_affected_ranges(monkeypatch, version, affected):
    import sqlite3

    from syami.infrastructure.database.db import sqlite_runtime

    monkeypatch.setattr(sqlite3, "sqlite_version", version)
    assert sqlite_runtime() == (version, affected)


def test_the_sqlite_version_is_logged_not_shown_to_users(env, monkeypatch, caplog):
    """G1.7 visibility is for diagnostics: the start-up log names the version and the affected range; /status
    does not (a user can do nothing with it)."""
    import logging
    import sqlite3

    from syami.application.session.coordinator import SessionCoordinator
    from syami.application.status import storage_status
    from syami.interface.render import storage_lines

    monkeypatch.setattr(sqlite3, "sqlite_version", "3.49.1")
    rows = storage_lines(storage_status(env.db, refresh=True))
    assert not any("SQLite" in text or "3.49.1" in text for _, text, _ in rows)
    with caplog.at_level(logging.INFO):
        SessionCoordinator(env.db, embedder=BagOfWordsEmbedder(), background=False).start()
    assert any("SQLite 3.49.1" in r.getMessage() and "3.51.3" in r.getMessage() for r in caplog.records)
