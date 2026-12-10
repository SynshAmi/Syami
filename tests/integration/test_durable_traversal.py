"""Durable traversal (S6, SYAMI_INDEXING_PLAN_REVIEW.md §2.6, §5.3): a sweep keeps its folders to visit in SQLite,
resumes after a stop or a crash without listing finished folders again, keeps its read errors across runs, and
judges absence only when the whole sweep has ended."""
import os
import time

import pytest

from syami.application import indexing
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import close_interrupted_scans, index_directory
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.filesystem import scanner

GROUPS, PER_GROUP = 6, 10


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "files"
    for group in range(GROUPS):
        (root / f"g{group}").mkdir(parents=True)
        for number in range(PER_GROUP):
            (root / f"g{group}" / f"f{number}.txt").write_text(f"text {group} {number}", encoding="utf-8")
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    return root, db


def sql(db, statement, parameters=()):
    connection = get_connection(db)
    try:
        rows = [dict(r) for r in connection.execute(statement, parameters)]
        connection.commit()
        return rows
    finally:
        connection.close()


def scan(root, db, **options):
    return index_directory(str(root), db_path=db, vector_store=active_store(db), **options)


def stop_after(commits):
    seen = []

    def checkpoint(stage):
        seen.append(stage)
        return len(seen) < commits

    return checkpoint


@pytest.fixture
def listings(monkeypatch):
    """The folders each run lists."""
    listed: list[str] = []
    real = indexing.list_directory

    def record(current, *args, **kwargs):
        listed.append(os.path.basename(current))
        return real(current, *args, **kwargs)

    monkeypatch.setattr(indexing, "list_directory", record)
    return listed


def test_a_stopped_sweep_resumes_without_listing_finished_folders_again(tree, listings):
    root, db = tree
    first = scan(root, db, checkpoint=stop_after(3), batch_entries=10)
    assert first.outcome == "stopped" and first.held == 0 and first.deleted == 0
    done_before = set(listings[:-1])  # the last folder was stopped part-way
    listings.clear()
    second = scan(root, db)
    assert second.scan_id == first.scan_id and second.resumed and second.outcome == "completed"
    assert not done_before & set(listings)  # finished folders were not listed again
    assert len(sql(db, "SELECT id FROM documents WHERE deleted_at IS NULL")) == GROUPS * PER_GROUP
    session = sql(db, "SELECT status, outcome, runs FROM scan_sessions WHERE id = ?", (first.scan_id,))[0]
    assert session == {"status": "completed", "outcome": "completed", "runs": 2}
    assert sql(db, "SELECT * FROM scan_frontier") == []  # the sweep's progress is gone once it ends


def test_a_sweep_resumes_after_the_process_died(tree, listings):
    root, db = tree
    first = scan(root, db, checkpoint=stop_after(3), batch_entries=10)
    sql(db, "UPDATE scan_sessions SET status = 'running', outcome = NULL WHERE id = ?", (first.scan_id,))  # killed
    connection = get_connection(db)
    try:
        assert close_interrupted_scans(connection, time.time() + 1) == 1  # the next owner's start-up recovery
        connection.commit()
    finally:
        connection.close()
    listings.clear()
    second = scan(root, db)
    assert second.scan_id == first.scan_id and second.outcome == "completed"
    assert len(listings) < GROUPS + 1
    assert len(sql(db, "SELECT id FROM documents WHERE deleted_at IS NULL")) == GROUPS * PER_GROUP


def test_a_time_slice_suspends_the_sweep_and_the_next_call_continues_it(tree, monkeypatch):
    root, db = tree
    real = indexing._record_seen_file

    def slow(*args, **kwargs):
        time.sleep(0.002)
        return real(*args, **kwargs)

    monkeypatch.setattr(indexing, "_record_seen_file", slow)
    reports = [scan(root, db, batch_entries=5, deadline=time.monotonic() + 0.03)]
    assert reports[0].outcome == "suspended"
    assert sql(db, "SELECT status FROM scan_sessions")[0]["status"] == "running"  # in progress, not failed
    while reports[-1].outcome == "suspended":
        reports.append(scan(root, db, batch_entries=5, deadline=time.monotonic() + 0.03))
    assert reports[-1].outcome == "completed" and {r.scan_id for r in reports} == {reports[0].scan_id}
    assert sum(r.new for r in reports) == GROUPS * PER_GROUP


def test_absence_is_judged_only_when_the_whole_sweep_ended(tree):
    root, db = tree
    scan(root, db)
    (root / "g5" / "f0.txt").unlink()
    stopped = scan(root, db, checkpoint=stop_after(2), batch_entries=10)
    assert stopped.held == 0 and stopped.deleted == 0
    finished = scan(root, db)
    assert finished.scan_id == stopped.scan_id and finished.held == 1


def test_read_errors_protect_rows_across_runs(tree, monkeypatch):
    root, db = tree
    scan(root, db)
    (root / "g0" / "f0.txt").unlink()  # really gone, but beneath a folder this sweep cannot list
    real = os.scandir

    def scandir(path):
        if os.path.basename(str(path)) == "g0":
            raise PermissionError("access denied")
        return real(path)

    monkeypatch.setattr(scanner.os, "scandir", scandir)
    stopped = scan(root, db, checkpoint=stop_after(4), batch_entries=10)
    assert stopped.outcome == "stopped" and stopped.errors == 1
    monkeypatch.setattr(scanner.os, "scandir", real)  # readable again, but this sweep listed it with an error
    finished = scan(root, db)
    assert finished.outcome == "unreadable" and finished.held == 0 and finished.kept_uncertain >= 1
    assert len(sql(db, "SELECT id FROM documents WHERE filename = 'f0.txt' AND path LIKE '%g0%' "
                       "AND deleted_at IS NULL")) == 1
    again = scan(root, db)  # a fresh sweep lists it: now the absence is confirmed
    assert again.outcome == "completed" and again.held == 1


def test_a_folder_stopped_half_way_is_listed_again_from_its_start(tmp_path):
    root = tmp_path / "flat"
    root.mkdir()
    for number in range(40):
        (root / f"f{number:02}.txt").write_text(str(number), encoding="utf-8")
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    stopped = scan(root, db, checkpoint=stop_after(2), batch_entries=10)
    assert stopped.outcome == "stopped" and 0 < stopped.new < 40
    finished = scan(root, db)
    assert finished.new == 40 - stopped.new and finished.unchanged == stopped.new
    assert len(sql(db, "SELECT id FROM documents")) == 40


def test_a_sweep_whose_folder_is_gone_fails_and_is_not_resumed(tree):
    root, db = tree
    stopped = scan(root, db, checkpoint=stop_after(2), batch_entries=10)
    away = root.parent / "away"
    os.rename(root, away)
    with pytest.raises(OSError):
        scan(root, db)
    assert sql(db, "SELECT status, outcome FROM scan_sessions WHERE id = ?", (stopped.scan_id,))[0] == {
        "status": "failed", "outcome": "failed"}
    assert sql(db, "SELECT * FROM scan_frontier") == []
    os.rename(away, root)
    fresh = scan(root, db)
    assert fresh.scan_id != stopped.scan_id and not fresh.resumed and fresh.outcome == "completed"


def test_an_old_stopped_sweep_is_not_resumed(tree):
    root, db = tree
    stopped = scan(root, db, checkpoint=stop_after(2), batch_entries=10)
    sql(db, "UPDATE scan_sessions SET started_at = ? WHERE id = ?",
        (time.time() - indexing.RESUME_MAX_SECONDS - 60, stopped.scan_id))
    fresh = scan(root, db)
    assert fresh.scan_id != stopped.scan_id and not fresh.resumed
    assert sql(db, "SELECT DISTINCT scan_id FROM scan_frontier") == []


def test_a_move_between_folders_is_kept_in_any_walk_order(tree):
    root, db = tree
    scan(root, db)
    before = sql(db, "SELECT id FROM documents WHERE path LIKE '%g0%f1.txt'")[0]["id"]
    os.rename(root / "g0" / "f1.txt", root / "g5" / "moved.txt")  # g5 is listed before g0's absence is judged
    report = scan(root, db)
    assert report.moved == 1 and report.new == 0 and report.held == 0
    assert sql(db, "SELECT filename FROM documents WHERE id = ?", (before,))[0]["filename"] == "moved.txt"


def test_a_hard_link_is_not_a_move(tree):
    root, db = tree
    scan(root, db)
    try:
        os.link(root / "g0" / "f1.txt", root / "g5" / "link.txt")
    except OSError:
        pytest.skip("hard links are not available here")
    report = scan(root, db)
    assert report.moved == 0 and report.new == 1
    assert len(sql(db, "SELECT id FROM documents WHERE deleted_at IS NULL")) == GROUPS * PER_GROUP + 1
