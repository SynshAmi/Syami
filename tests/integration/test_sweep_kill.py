"""S8 acceptance (SYAMI_INDEXING_PLAN_REVIEW.md §7.1 barriers 1, 2 and 9): a real process is killed in the middle
of a folder sweep, right after a discovery batch committed; files change while it is down; a fresh process
continues as an interactive session (the product path: the owner's start-up recovery closes the interrupted
sweep, then the lane's cycle continues it). The sweep resumes, the folders it had listed are revalidated, and the
catalogue converges: nothing found is lost, the change made during the downtime is seen, nothing is left claimed."""
import os

import pytest

from syami.infrastructure.database.db import get_connection
from syami.infrastructure.runtime import test_barrier as tb
from tests.process_harness import SyamiChild, setup_home

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the harness uses Windows process APIs")

GROUPS, PER_GROUP = 4, 150  # 600 files: the sweep commits every 500 entries, so it is killed part-way


def rows(home, statement, parameters=()):
    connection = get_connection(home / "syami.db")
    try:
        return [dict(row) for row in connection.execute(statement, parameters)]
    finally:
        connection.close()


def test_a_sweep_killed_after_a_commit_resumes_and_revalidates_after_downtime_changes(tmp_path):
    folder = tmp_path / "files"
    for group in range(GROUPS):
        (folder / f"g{group}").mkdir(parents=True)
        for number in range(PER_GROUP):
            (folder / f"g{group}" / f"n{number:03}.txt").write_text(f"word{group}x{number} text", encoding="utf-8")
    home = tmp_path / "syami_home"
    run = tmp_path / "run"
    setup_home(run, home, folder)

    child = SyamiChild(run, home, "first", stop_at=[tb.SCAN_COMMITTED]).start("session", "1", "0")
    child.wait_reached(tb.SCAN_COMMITTED)  # the first discovery batch is durable; the sweep is mid-way
    child.kill()

    session = rows(home, "SELECT id, status, outcome FROM scan_sessions")
    assert len(session) == 1 and session[0]["status"] == "running"  # killed: nothing recorded its end
    frontier = {r["path"]: r["state"] for r in rows(home, "SELECT path, state FROM scan_frontier")}
    listed = sorted(os.path.basename(p) for p, state in frontier.items() if state == "listed" and p != str(folder))
    pending = [p for p, state in frontier.items() if state == "pending"]
    assert listed and pending  # some folders finished and committed with their files, some still to visit
    found = rows(home, "SELECT COUNT(*) AS n FROM documents")[0]["n"]
    assert 0 < found < GROUPS * PER_GROUP

    # While Syami is down: a file is added to and another removed from a folder the sweep had already listed.
    done = folder / listed[0]
    (done / "added_while_down.txt").write_text("arrived during downtime", encoding="utf-8")
    (done / "n000.txt").unlink()

    second = SyamiChild(run, home, "second").start("session", "1", "0")
    second.wait_event("cycle", timeout=300)  # one lane cycle: resume, revalidate, read, reconcile
    second.kill()

    sessions = rows(home, "SELECT id, status, outcome, runs FROM scan_sessions ORDER BY id")
    assert sessions[0] == {"id": session[0]["id"], "status": "completed", "outcome": "completed", "runs": 2}
    assert len(sessions) == 2 and sessions[1]["status"] == "completed" and sessions[1]["runs"] == 1  # revalidation
    assert rows(home, "SELECT * FROM scan_frontier") == []

    live = {os.path.relpath(r["path"], os.path.normcase(str(folder))): r["processing_status"]
            for r in rows(home, "SELECT path, processing_status FROM documents WHERE deleted_at IS NULL")}
    expected = {os.path.normcase(os.path.join(f"g{g}", f"n{n:03}.txt")) for g in range(GROUPS)
                for n in range(PER_GROUP)}
    expected.discard(os.path.normcase(os.path.join(listed[0], "n000.txt")))
    expected.add(os.path.normcase(os.path.join(listed[0], "added_while_down.txt")))
    assert set(live) == expected  # every file found once; the downtime change seen in a folder listed before
    assert set(live.values()) == {"completed"}  # and every one read: nothing lost or left claimed
    gone = rows(home, "SELECT d.id, h.document_id FROM documents d LEFT JOIN absence_holds h ON h.document_id = d.id "
                      "WHERE d.deleted_at IS NOT NULL")
    assert len(gone) == 1 and gone[0]["document_id"] is not None  # hidden and held (it may have moved), not destroyed
