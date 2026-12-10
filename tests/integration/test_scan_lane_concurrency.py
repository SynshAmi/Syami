"""The background lane and a long folder scan (D-094): pausing, a user turn and stopping take effect
between batches inside the scan, never only after the whole folder; reads work meanwhile."""
import time
from typing import Any, cast

import pytest

from syami.application import indexing
from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.indexing import index_directory
from syami.application.session.lane import BackgroundLane, LaneState
from syami.infrastructure.database.db import get_connection, init_db

FILES = 300


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "big"
    for group in range(10):
        (root / f"g{group}").mkdir(parents=True)
        for number in range(FILES // 10):
            (root / f"g{group}" / f"f{number}.txt").write_text(f"{group}-{number}", encoding="utf-8")
    db = tmp_path / "syami_home" / "syami.db"
    init_db(db)
    real = indexing._record_seen_file

    def slow(*args, **kwargs):  # a few ms per file: the scan of one folder lasts about two seconds
        time.sleep(0.008)
        return real(*args, **kwargs)

    monkeypatch.setattr(indexing, "_record_seen_file", slow)
    return root, db


def count(db) -> int:
    connection = get_connection(db)  # a reader, as a search would be
    try:
        return connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    finally:
        connection.close()


def wait_for(condition, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


def lane_for(root, db):
    cycle = lambda checkpoint: {"report": index_directory(str(root), db_path=db, checkpoint=checkpoint,  # noqa: E731
                                                          batch_entries=10)}
    return BackgroundLane(lambda: cycle, interval_seconds=3600, poll_seconds=0.01)


def test_pause_takes_effect_inside_a_folder_scan(setup):
    root, db = setup
    lane = lane_for(root, db)
    lane.start()
    try:
        assert wait_for(lambda: count(db) >= 10)
        lane.pause()
        assert wait_for(lambda: lane.snapshot().state is LaneState.PAUSED, timeout=1.0)
        paused_at = count(db)
        time.sleep(0.3)
        assert count(db) == paused_at < FILES  # stopped mid-folder, and stays stopped
        lane.resume()
        assert wait_for(lambda: count(db) == FILES and lane.snapshot().cycles == 1)
    finally:
        lane.stop()


def test_a_user_turn_pauses_scanning_and_reads_work_meanwhile(setup):
    root, db = setup
    lane = lane_for(root, db)
    lane.start()
    try:
        assert wait_for(lambda: count(db) >= 10)
        with lane.interactive():
            assert wait_for(lambda: lane.snapshot().state is LaneState.WAITING, timeout=1.0)
            during = count(db)
            time.sleep(0.3)
            assert count(db) == during < FILES  # no scanning while the turn runs
        assert wait_for(lambda: count(db) == FILES)
    finally:
        lane.stop()


def test_stopping_inside_a_scan_ends_the_cycle(setup):
    root, db = setup

    class Worker:
        def run_once(self, batch_size=10, will_yield=None):
            raise AssertionError("processing must not start after a stop")

    scheduler = DocumentProcessingScheduler(worker=cast(Any, Worker()), embedder=object(), vector_store=object(), db_path=db,
                                            reconcile_function=lambda **kw: None,
                                            index_maintenance=lambda db_path: {"state": "current"})
    scheduler._enabled_scope_paths = lambda: [str(root)]  # type: ignore[method-assign]
    calls = []

    def checkpoint(stage):
        calls.append(stage)
        return len(calls) < 4  # the scan's own checkpoints, then stop

    result = scheduler.run_cycle(checkpoint)

    assert result["stopped"] == "scan" and calls == ["scan"] * 4
    assert 0 < count(db) < FILES
