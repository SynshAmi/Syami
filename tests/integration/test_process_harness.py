"""The real-process crash-test harness itself (Group 1, G1.0): a child stops at a named barrier, is killed with
its whole process tree (no graceful shutdown), and a fresh process continues through the normal indexing path.

These are tests of the harness, plus characterisation of today's behaviour where noted. They do not test Group 1
fixes (G1.1 owner lock, G1.4 claim recovery); those groups change the assertions marked "today".
"""
import os

import pytest

from syami.infrastructure.runtime import test_barrier as tb
from tests.process_harness import SyamiChild, database_state, setup_home, write_text_files

pytestmark = pytest.mark.skipif(os.name != "nt", reason="the harness uses Windows process APIs")


def _home(tmp_path, files: int):
    folder = tmp_path / "files"
    write_text_files(folder, files)
    home = tmp_path / "syami_home"
    setup_home(tmp_path / "run", home, folder)
    return home


SINGLE = {"SYAMI_INDEXING_PUBLISHER": "single"}  # tests that count per-document barriers pin the default publisher


def test_kill_at_a_barrier_then_restart(tmp_path):
    home = _home(tmp_path, 12)
    run = tmp_path / "run"
    # Counts per-document publication barriers: the single publisher (batched publishes per batch, G1.5).
    child = SyamiChild(run, home, "first", stop_at=[tb.ADMITTED], skip=2, extra_env=SINGLE).start("cycle")
    child.wait_reached(tb.ADMITTED)  # the third document is live in SQLite; its older rows not yet retired
    killed = child.kill()
    assert len(killed) >= 2, f"expected the child and its extraction process, got {killed}"
    assert child.process.returncode != 0  # killed, not a normal exit

    after_kill = database_state(home)
    # One batch of 10 was claimed: 3 published, 7 still claimed; 2 never claimed.
    assert after_kill["status"] == {"completed": 3, "processing": 7, "pending": 2}
    assert after_kill["live_missing"] == []

    restart = SyamiChild(run, home, "restart", extra_env=SINGLE).start("cycle").wait()
    assert restart.returncode == 0, restart.output[-3000:]
    end = database_state(home)
    assert end["live_missing"] == []
    assert set(end["status"]) <= {"completed", "processing"}
    # `cycle` is the raw scheduler, which runs no start-up recovery: documents claimed by the killed process wait
    # out the 30-minute lease here. An interactive session recovers them at start (G1.4, test_startup_recovery.py).
    assert end["processing_ids"] == after_kill["processing_ids"]
    assert end["status"]["completed"] == 5


def test_a_kill_at_a_named_barrier_is_reproducible(tmp_path):
    """G1.0 acceptance: the same kill, five times, leaves the same state each time."""
    signatures = []
    for round_number in range(5):
        base = tmp_path / f"round{round_number}"
        home = _home(base, 8)
        child = SyamiChild(base / "run", home, "victim", stop_at=[tb.WRITTEN], skip=2, extra_env=SINGLE).start("cycle")
        child.wait_reached(tb.WRITTEN)  # third document: both LanceDB appends committed, SQLite unchanged
        child.kill()
        state = database_state(home)
        signatures.append((tuple(sorted(state["status"].items())), tuple(state["processing_ids"]),
                           tuple(sorted(state["unadmitted_versions"].items())), tuple(state["live_missing"])))
    assert len(set(signatures)) == 1, signatures
    status, processing, unadmitted, missing = signatures[0]
    assert dict(status) == {"completed": 2, "processing": 6}
    assert dict(unadmitted) == {3: 1}  # the third document's written, never admitted version
    assert missing == ()


def test_two_processes_on_one_data_folder(tmp_path):
    """Two raw schedulers (process_child `cycle`: no session, so no owner lock; tools and tests only) on one data
    folder. Their claims are disjoint because claiming is one atomic UPDATE. Interactive sessions take the index
    lock (G1.1); their two-window behaviour is tested in test_index_owner.py."""
    from syami.application.documents.lifecycle import MAX_ATTEMPTS
    from syami.infrastructure.database.db import get_connection

    home = _home(tmp_path, 30)
    run = tmp_path / "run"
    first = SyamiChild(run, home, "a", stop_at=[tb.CLAIMED]).start("cycle")
    second = SyamiChild(run, home, "b", stop_at=[tb.CLAIMED]).start("cycle")
    first.wait_reached(tb.CLAIMED)
    second.wait_reached(tb.CLAIMED)
    connection = get_connection(home / "syami.db")  # SQLite only: opening the store would write (FTS on open)
    try:
        claimed = connection.execute("SELECT COUNT(*) FROM documents WHERE processing_status = 'processing'"
                                     ).fetchone()[0]
    finally:
        connection.close()
    assert claimed == 20  # two batches of 10, no document claimed twice
    first.release(tb.CLAIMED)
    second.release(tb.CLAIMED)
    results = [first.wait(), second.wait()]
    assert [r.returncode for r in results] == [0, 0], [r.output[-2000:] for r in results]
    # Without the owner lock, two processes publishing into a new, empty index can race to create the same
    # LanceDB table; the loser's document fails ("Table 'chunks' exists but could not be loaded") and is retried
    # under the normal policy (observed 1 of 30 on 2026-12-08). Sessions cannot do this since G1.1: only the
    # owner indexes (test_index_owner.py::test_two_windows_one_writer). Nothing may be lost or left claimed.
    end = database_state(home)
    assert set(end["status"]) <= {"completed", "failed"}
    assert end["processing_ids"] == []
    assert end["live_missing"] == []
    connection = get_connection(home / "syami.db")
    try:
        unretried = connection.execute(
            "SELECT id, processing_error FROM documents WHERE processing_status = 'failed' "
            "AND (next_attempt_at IS NULL OR attempt_count >= ?)", (MAX_ATTEMPTS,)).fetchall()
    finally:
        connection.close()
    assert [tuple(row) for row in unretried] == []
