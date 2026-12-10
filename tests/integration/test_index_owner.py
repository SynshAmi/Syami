"""G1.1: one indexing owner per data folder (owner_lock), with real processes where the plan asks for them.

T1.1-a exactly one owner (50 trials); T1.1-b takeover after the owner is killed (and the lock's release delay);
T1.1-c an observer's folder removal leaves tombstones and no LanceDB commit, the owner finishes it; T1.1-d the
extraction child never holds the lock; T1.1-e `syami search` needs no lock and writes nothing; T1.1-f an older
schema plus a running owner: the one-shot command refuses and changes nothing; T1.1-g lock ordering, no
deadlock; and the two-window run: every LanceDB commit comes from the owner, the observer's searches see 0 errors.
"""
import hashlib
import json
import os
import random
import sqlite3
import subprocess
import threading
import time

import pytest

from syami.infrastructure.runtime.owner_lock import LOCK_FILENAME, FileLock
from tests.process_harness import SyamiChild, pid_alive, process_tree, setup_home, write_text_files

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the harness uses Windows process APIs")


def _indexed_home(tmp_path, files: int, index: bool = True):
    folder = tmp_path / "files"
    write_text_files(folder, files)
    home = tmp_path / "syami_home"
    run = tmp_path / "run"
    setup_home(run, home, folder)
    if index:
        result = SyamiChild(run, home, "indexer").start("cycle").wait()
        assert result.returncode == 0, result.output[-3000:]
    return home, run, folder


def _table_versions(home) -> dict:
    import lancedb

    connection = lancedb.connect(str(home / "lancedb"))
    listing = connection.list_tables()
    names = listing.tables if hasattr(listing, "tables") else list(listing)
    return {name: connection.open_table(name).version for name in names}


def _files_of(folder) -> dict:
    return {str(p.relative_to(folder)): p.stat().st_size for p in folder.rglob("*") if p.is_file()}


def _user_version(db) -> int:
    connection = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        return connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()


# --- T1.1-a -------------------------------------------------------------------------------------------------------
def test_exactly_one_process_owns_the_index(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    for trial in range(50):
        children = [SyamiChild(tmp_path / "run", home, f"t{trial}_{side}").start("hold_lock") for side in "ab"]
        try:
            outcomes = [child.wait_event("held", timeout=60)["ok"] for child in children]
        finally:
            for child in children:
                child.kill()
        assert sorted(outcomes) == [False, True], f"trial {trial}: {outcomes}"


# --- T1.1-b -------------------------------------------------------------------------------------------------------
def test_the_lock_is_free_soon_after_its_holder_is_killed(tmp_path):
    """Audit U1: how long Windows takes to release a killed process's byte-range lock (recorded)."""
    home = tmp_path / "home"
    home.mkdir()
    delays = []
    for trial in range(5):
        holder = SyamiChild(tmp_path / "run", home, f"holder{trial}").start("hold_lock")
        assert holder.wait_event("held", timeout=60)["ok"]
        killed_at = time.monotonic()
        holder.kill()
        lock = FileLock(home / LOCK_FILENAME)
        while not lock.acquire():
            assert time.monotonic() - killed_at < 10, "the lock was not released within 10 s of the kill"
            time.sleep(0.005)
        delays.append(time.monotonic() - killed_at)
        lock.release()
    print(f"\nlock free after kill (s, includes taskkill's own wait): {[round(d, 3) for d in delays]}")


def test_an_observer_takes_over_when_the_owner_is_killed(tmp_path):
    home, run, _ = _indexed_home(tmp_path, 6)
    owner = SyamiChild(run, home, "owner").start("session", "1", "0")
    assert owner.wait_event("started", timeout=120)["owner"] is True
    observer = SyamiChild(run, home, "observer").start("session", "1", "0")
    started = observer.wait_event("started", timeout=120)
    assert started["owner"] is False and started["observing"] is True
    killed_at = time.time()
    owner.kill()
    took_over = observer.wait_event("owner", timeout=30)
    delay = took_over["t"] - killed_at
    print(f"\nobserver became the owner {delay:.2f} s after the kill (retry interval 1 s)")
    assert delay <= 10 + 1
    observer.wait_event("cycle", timeout=120)  # and it indexes: its lane ran a cycle
    observer.kill()


# --- T1.1-c (in process: two sessions on one data folder) ----------------------------------------------------------
def test_an_observer_removal_leaves_tombstones_and_the_owner_finishes_it(tmp_path):
    from syami.application.session.coordinator import FolderRemoved, SessionCoordinator
    from tests.search_env import BagOfWordsEmbedder

    folder = tmp_path / "files"
    write_text_files(folder, 8)
    db = tmp_path / "home" / "syami.db"
    owner = SessionCoordinator(db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                               owner_retry_seconds=3600)
    owner.start()
    observer = SessionCoordinator(db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                                  owner_retry_seconds=3600)
    try:
        assert owner.is_index_owner
        owner._folders(("add", str(folder)))  # triggers the lane
        deadline = time.monotonic() + 120
        while _completed(db) < 8:
            assert time.monotonic() < deadline, owner.lane.snapshot()
            time.sleep(0.05)
        while owner.lane.busy:  # let that cycle finish (reconcile) before the observer acts
            assert time.monotonic() < deadline, owner.lane.snapshot()
            time.sleep(0.05)

        observer.start()
        assert observer.observing and not observer.is_index_owner
        before = _table_versions(db.parent)
        outcome = observer._folders(("remove", str(folder)))
        assert isinstance(outcome, FolderRemoved)
        assert outcome.removal.pending_vector_cleanup == 8 and outcome.removal.documents_removed == 0
        assert _table_versions(db.parent) == before  # no LanceDB commit from the observer
        assert _tombstones(db) == 8
        assert observer.search("uniqueword0003").result_set.response.results == ()  # tombstones are hidden

        cycles = owner.lane.snapshot().cycles
        owner.lane.trigger()
        _wait_cycles(owner, cycles + 1)
        assert _tombstones(db) == 0
        summary = owner._active_store().version_summary()
        assert summary == {}  # the owner deleted their vectors, then the rows
    finally:
        observer.shutdown()
        owner.shutdown()


def _wait_cycles(coordinator, cycles: int, timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while coordinator.lane.snapshot().cycles < cycles:
        assert time.monotonic() < deadline, f"lane did not finish cycle {cycles}: {coordinator.lane.snapshot()}"
        time.sleep(0.05)


def _completed(db) -> int:
    connection = sqlite3.connect(db)
    try:
        return connection.execute("SELECT COUNT(*) FROM documents WHERE processing_status = 'completed' "
                                  "AND deleted_at IS NULL").fetchone()[0]
    finally:
        connection.close()


def _tombstones(db) -> int:
    connection = sqlite3.connect(db)
    try:
        return connection.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NOT NULL").fetchone()[0]
    finally:
        connection.close()


# --- T1.1-d -------------------------------------------------------------------------------------------------------
def test_the_extraction_child_does_not_hold_the_lock(tmp_path):
    from syami.infrastructure.runtime import test_barrier as tb

    home, run, _ = _indexed_home(tmp_path, 4, index=False)
    session = SyamiChild(run, home, "session", stop_at=[tb.PREPARED]).start("session", "3600", "0")
    main_pid = session.wait_event("started", timeout=120)["pid"]
    session.wait_reached(tb.PREPARED)  # the first file was extracted: the extraction child is running
    tree = process_tree(session.pid)
    extraction = [pid for pid in tree if pid not in (session.pid, main_pid)]
    assert extraction, f"no extraction child in {tree}"
    subprocess.run(["taskkill", "/PID", str(main_pid), "/F"], capture_output=True)  # the session only
    killed_at = time.monotonic()
    lock = FileLock(home / LOCK_FILENAME)
    try:
        while not lock.acquire():
            assert time.monotonic() - killed_at < 10, "the lock stayed held after the session died"
            time.sleep(0.01)
        time.sleep(2)
        survivors = [pid for pid in extraction if pid_alive(pid)]
        print(f"\nAudit U2: extraction child alive 2 s after its parent's kill: {bool(survivors)} {survivors}")
    finally:
        lock.release()
        for pid in tree:
            if pid_alive(pid):
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)


# --- T1.1-e -------------------------------------------------------------------------------------------------------
def test_search_needs_no_lock_and_writes_nothing(tmp_path):
    home, run, _ = _indexed_home(tmp_path, 6)
    db = home / "syami.db"
    log = tmp_path / "commits.log"
    lock = FileLock(home / LOCK_FILENAME)
    assert lock.acquire()  # as if a session owned the index
    try:
        before = (_user_version(db), _table_versions(home), _files_of(home / "lancedb"))
        result = SyamiChild(run, home, "search", extra_env={"SYAMI_DEBUG_COMMIT_LOG": str(log)}).start(
            "search", "uniqueword0003").wait()
        assert result.returncode == 0, result.output[-3000:]
        assert result.result["result"]["results"] >= 1
        assert (_user_version(db), _table_versions(home), _files_of(home / "lancedb")) == before
        assert not log.exists() or log.read_text() == ""
    finally:
        lock.release()


# --- T1.1-f -------------------------------------------------------------------------------------------------------
def test_an_older_schema_with_a_running_owner_is_refused_unchanged(tmp_path):
    from syami.infrastructure.database.migrations import LATEST_SCHEMA_VERSION, MIGRATIONS

    home = tmp_path / "home"
    home.mkdir()
    db = home / "syami.db"
    older = LATEST_SCHEMA_VERSION - 1
    connection = sqlite3.connect(db)
    try:
        for version, apply in MIGRATIONS:
            if version <= older:
                connection.execute("BEGIN")
                apply(connection)
                connection.execute(f"PRAGMA user_version = {version}")
                connection.execute("COMMIT")
    finally:
        connection.close()
    digest = hashlib.sha256(db.read_bytes()).hexdigest()
    lock = FileLock(home / LOCK_FILENAME)
    assert lock.acquire()  # a running owner (of the older version)
    try:
        result = SyamiChild(tmp_path / "run", home, "search").start("search", "anything").wait()
    finally:
        lock.release()
    assert result.returncode == 1, result.output[-3000:]
    assert "needs an update" in result.output
    assert _user_version(db) == older
    assert hashlib.sha256(db.read_bytes()).hexdigest() == digest
    assert sorted(p.name for p in home.iterdir()) == sorted([LOCK_FILENAME, "syami.db"])


def test_an_older_schema_without_an_owner_is_upgraded(tmp_path):
    from syami.infrastructure.database.db import init_db
    from syami.infrastructure.database.migrations import LATEST_SCHEMA_VERSION

    db = tmp_path / "home" / "syami.db"
    init_db(db)
    connection = sqlite3.connect(db)
    connection.execute(f"PRAGMA user_version = {LATEST_SCHEMA_VERSION - 1}")
    connection.close()
    result = SyamiChild(tmp_path / "run", db.parent, "search").start("search", "anything").wait()
    assert result.returncode == 0, result.output[-3000:]
    assert _user_version(db) == LATEST_SCHEMA_VERSION


# --- T1.1-g -------------------------------------------------------------------------------------------------------
def test_lock_order_never_deadlocks(tmp_path):
    """200 random interleavings of the index and task locks (separate handles conflict like separate processes):
    index before tasks, never the reverse, both only tried; every attempt finishes and each lock has at most one
    holder at a time."""
    rng = random.Random(11)
    plans = [[rng.choice(("both", "index", "tasks")) for _ in range(50)] for _ in range(4)]
    holders = {"index": 0, "tasks": 0}
    guard = threading.Lock()
    violations = []

    def hold(name):
        with guard:
            holders[name] += 1
            if holders[name] > 1:
                violations.append(name)

    def drop(name):
        with guard:
            holders[name] -= 1

    def worker(plan):
        index, tasks = FileLock(tmp_path / LOCK_FILENAME), FileLock(tmp_path / "tasks.lock")
        for step in plan:
            got_index = got_tasks = False
            if step in ("both", "index"):
                got_index = index.acquire()
                if got_index:
                    hold("index")
            if step in ("both", "tasks"):
                got_tasks = tasks.acquire()
                if got_tasks:
                    hold("tasks")
            time.sleep(rng.random() * 0.002)
            if got_tasks:
                drop("tasks")
                tasks.release()
            if got_index:
                drop("index")
                index.release()

    threads = [threading.Thread(target=worker, args=(plan,), daemon=True) for plan in plans]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert not any(thread.is_alive() for thread in threads), "an interleaving did not finish"
    assert violations == []


# --- the two-window run ---------------------------------------------------------------------------------------------
def test_two_windows_one_writer(tmp_path):
    """Acceptance (shortened from the plan's 10 minutes to one full indexing run of 120 files): every LanceDB
    commit comes from the owner; the observer's searches return 0 errors; no schema change from the observer."""
    from syami.infrastructure.database.migrations import LATEST_SCHEMA_VERSION

    home, run, _ = _indexed_home(tmp_path, 120, index=False)
    db = home / "syami.db"
    log = tmp_path / "commits.log"
    env = {"SYAMI_DEBUG_COMMIT_LOG": str(log)}
    owner = SyamiChild(run, home, "owner", extra_env=env).start("session", "2", "0")
    owner_pid = owner.wait_event("started", timeout=120)["pid"]
    deadline = time.monotonic() + 120
    while _completed(db) < 1:  # the tables and their full-text indexes exist (see G1.2 for the window before)
        assert time.monotonic() < deadline, owner.diagnostics()
        time.sleep(0.05)
    observer = SyamiChild(run, home, "observer", extra_env=env).start("session", "2", "45", "search")
    assert observer.wait_event("started", timeout=120)["observing"] is True
    owner.wait_event("cycle", timeout=300)
    result = observer.wait(240)
    owner.kill()
    assert result.returncode == 0, result.output[-3000:]
    summary = result.result["result"]
    print(f"\nobserver: {summary}")
    assert summary["searches"] > 20 and summary["search_errors"] == []
    assert _completed(db) == 120
    writers = {int(line.split()[0]) for line in log.read_text().splitlines() if line.strip()}
    assert writers == {owner_pid}, f"commits from {writers}, owner {owner_pid}"
    assert _user_version(db) == LATEST_SCHEMA_VERSION
