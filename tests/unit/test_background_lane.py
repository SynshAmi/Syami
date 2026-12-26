"""The session's background lane (D-084): pausable, stoppable, yields to the user's turn, gives way to an
exclusive section, and never lets a failing cycle stop the session."""
import signal
import threading
import time

import pytest

from syami.application.session.events import Activity, ActivityBus
from syami.application.session.lane import BackgroundLane, LaneState


def wait_for(condition, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.01)
    return False


class StepCycle:
    """A cycle of `steps` checkpointed steps; records each completed step."""

    def __init__(self, steps=3, step_seconds=0.02, fail=False):
        self.steps, self.step_seconds, self.fail = steps, step_seconds, fail
        self.done: list[int] = []
        self.calls = 0
        self.in_step = threading.Event()

    def __call__(self, checkpoint):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        for step in range(self.steps):
            if not checkpoint("process"):
                return {"stopped": True, "done": len(self.done)}
            self.in_step.set()
            time.sleep(self.step_seconds)
            self.in_step.clear()
            self.done.append(step)
        return {"done": len(self.done)}


def make(cycle, **kwargs):
    return BackgroundLane(lambda: cycle, interval_seconds=kwargs.pop("interval", 3600), poll_seconds=0.01, **kwargs)


def test_it_runs_at_start_then_waits_for_a_trigger():
    cycle = StepCycle()
    lane = make(cycle)
    lane.start()
    assert wait_for(lambda: lane.snapshot().cycles == 1)
    assert lane.snapshot().state is LaneState.IDLE and cycle.done == [0, 1, 2]
    lane.trigger()
    assert wait_for(lambda: lane.snapshot().cycles == 2)
    assert lane.stop(2)
    assert lane.snapshot().state is LaneState.STOPPED


def test_start_without_running_now_and_the_interval():
    cycle = StepCycle(steps=1)
    lane = make(cycle, interval=0.05)
    lane.start(run_now=False)
    assert wait_for(lambda: lane.snapshot().cycles >= 2, timeout=3)
    lane.stop(2)


def test_pause_holds_it_at_the_next_checkpoint_and_resume_continues():
    cycle = StepCycle(steps=5, step_seconds=0.05)
    lane = make(cycle)
    lane.start()
    assert wait_for(lambda: len(cycle.done) >= 1)
    lane.pause()
    assert wait_for(lambda: lane.snapshot().state is LaneState.PAUSED)
    held = len(cycle.done)
    time.sleep(0.2)
    assert len(cycle.done) == held  # nothing ran while paused
    lane.resume()
    assert wait_for(lambda: lane.snapshot().cycles == 1)
    assert cycle.done == [0, 1, 2, 3, 4]
    lane.stop(2)


def test_it_yields_to_an_interactive_turn_at_batch_boundaries():
    cycle = StepCycle(steps=6, step_seconds=0.03)
    lane = make(cycle)
    lane.start()
    assert wait_for(lambda: len(cycle.done) >= 1)
    with lane.interactive():
        assert wait_for(lambda: lane.snapshot().state is LaneState.WAITING)
        held = len(cycle.done)
        time.sleep(0.15)
        assert len(cycle.done) == held
    assert wait_for(lambda: lane.snapshot().cycles == 1)
    lane.stop(2)


def test_an_exclusive_section_never_overlaps_a_step():
    cycle = StepCycle(steps=20, step_seconds=0.02)
    lane = make(cycle)
    lane.start()
    assert wait_for(cycle.in_step.is_set)
    with lane.exclusive():
        assert not cycle.in_step.is_set()  # the running step finished first
        held = len(cycle.done)
        time.sleep(0.1)
        assert len(cycle.done) == held and not cycle.in_step.is_set()
    lane.stop(2)


def test_stop_ends_the_cycle_at_its_next_checkpoint():
    cycle = StepCycle(steps=200, step_seconds=0.01)
    lane = make(cycle)
    lane.start()
    assert wait_for(lambda: len(cycle.done) >= 2)
    assert lane.stop(2)
    assert len(cycle.done) < 200
    last = lane.snapshot().last_result
    assert last is not None and last["stopped"] is True


def test_a_failing_cycle_is_recorded_and_the_lane_keeps_going():
    cycle = StepCycle(fail=True)
    after = []
    lane = make(cycle, after_cycle=lambda: after.append(1))
    lane.start()
    assert wait_for(lambda: lane.snapshot().cycles == 1)
    assert lane.snapshot().last_error == "RuntimeError" and after == [1]
    lane.trigger()
    assert wait_for(lambda: lane.snapshot().cycles == 2)
    lane.stop(2)


def test_a_factory_failure_stops_the_lane_without_raising():
    def factory():
        raise ImportError("no")

    lane = BackgroundLane(factory, poll_seconds=0.01)
    lane.start()
    assert wait_for(lambda: lane.snapshot().state is LaneState.STOPPED)
    assert lane.snapshot().last_error == "ImportError"


def test_background_activity_is_published_as_background():
    bus = ActivityBus()
    seen = []
    bus.subscribe(seen.append)
    lane = make(StepCycle(steps=1), events=bus)
    lane.start()
    assert wait_for(lambda: lane.snapshot().cycles == 1)
    lane.stop(2)
    assert all(e.background for e in seen)
    assert Activity.INDEXING in [e.activity for e in seen] and seen[-1].activity is Activity.IDLE


def test_a_failing_subscriber_never_breaks_publishing():
    bus = ActivityBus()
    seen = []
    def failing(event) -> None:
        raise ZeroDivisionError

    bus.subscribe(failing)
    unsubscribe = bus.subscribe(seen.append)
    bus.publish(Activity.SEARCHING)
    unsubscribe()
    bus.publish(Activity.IDLE)
    assert [e.activity for e in seen] == [Activity.SEARCHING]


def test_yielding_to_a_turn_is_not_reported_as_idle():
    """The lane waiting for a user's turn is still mid-cycle: indexing stays shown through the turn (D-121)."""
    bus = ActivityBus()
    seen = []
    bus.subscribe(lambda e: seen.append(e.activity))
    cycle = StepCycle(steps=6, step_seconds=0.05)
    lane = make(cycle, events=bus)
    lane.start()
    assert wait_for(lambda: len(cycle.done) >= 1 and seen and seen[-1] is Activity.INDEXING)
    with lane.interactive():
        assert wait_for(lambda: lane.snapshot().state is LaneState.WAITING)
        time.sleep(0.1)
        assert seen[-1] is Activity.INDEXING
    assert wait_for(lambda: lane.snapshot().cycles == 1)
    lane.stop(2)


def test_pausing_mid_cycle_reports_idle_and_resuming_reports_indexing_again():
    """Presentation follows the truth: a lane paused by the user is not shown as indexing (D-089)."""
    bus = ActivityBus()
    seen = []
    bus.subscribe(lambda e: seen.append(e.activity))
    cycle = StepCycle(steps=6, step_seconds=0.05)
    lane = make(cycle, events=bus)
    lane.start()
    assert wait_for(lambda: len(cycle.done) >= 1)
    lane.pause()
    assert wait_for(lambda: lane.snapshot().state is LaneState.PAUSED)
    assert seen[-1] is Activity.IDLE
    assert seen.count(Activity.IDLE) == 2  # once when it started waiting for work, once paused
    lane.resume()
    assert wait_for(lambda: seen[-1] is Activity.INDEXING or lane.snapshot().cycles == 1)
    assert Activity.INDEXING in seen[seen.index(Activity.IDLE, 1) + 1:]
    assert wait_for(lambda: lane.snapshot().cycles == 1)
    lane.stop(2)
    assert seen[-1] is Activity.IDLE


def test_ctrl_c_ends_the_wait_for_a_long_step_at_once():
    """On Windows a plain join(30) isn't interrupted by Ctrl+C until its time is up."""
    entered, release = threading.Event(), threading.Event()

    def cycle(checkpoint):
        entered.set()
        release.wait(20)
        return {}
    lane = make(cycle)
    lane.start()
    assert entered.wait(5)
    threading.Timer(0.3, signal.raise_signal, [signal.SIGINT]).start()
    began = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            lane.stop(6)
        assert time.monotonic() - began < 3
    finally:
        release.set()
    assert lane.stop(5)


def test_a_caller_waiting_for_the_exclusive_section_can_have_the_running_step_put_down():
    """A change the user approved waited for a file that took two minutes to read (2026-12-26)."""
    began, put_down = threading.Event(), []

    def cycle(checkpoint):
        assert checkpoint("process")
        began.set()
        put_down.append(wait_for(lane.wanted, 10))  # the step looks, as reading a file does
        return {}
    lane = make(cycle)
    assert not lane.wanted()
    lane.start()
    try:
        assert began.wait(5)
        with lane.exclusive():
            assert put_down == [True] and lane.wanted()
        assert not lane.wanted()
    finally:
        lane.stop(5)
