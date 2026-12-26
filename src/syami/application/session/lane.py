"""The session's background lane (D-084; ASSISTANT_TASKS_MODELS §14).

One thread runs indexing cycles (scan, index maintenance, processing, reconciliation) inside the
Syami session: once at start, again when triggered (a folder added, `/scan`), and every
`interval_seconds` otherwise. It is the only heavy background job (one at a time).

Between steps (before each folder's scan, between processing batches) the cycle calls the lane's
checkpoint, which:
- waits while the lane is **paused**;
- waits while an **interactive turn** is running (interactive work comes first);
- waits while a caller holds the **exclusive** section (for example removing a folder), so no scan
  or batch touches the same rows at the same time;
- ends the cycle when the lane is **stopping**.

A single step is not interrupted for these, with one exception: when Syami closes, or a caller waits for the exclusive
section (a file change the user approved), a file being read or embedded is put down and stays due
(processing.stop_when); one file can take minutes, and the change would wait that long. Shutdown waits for the current
step up to a timeout; the thread is a daemon, so the process can still exit, and the next start recovers as after a crash.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import Enum
import logging
import threading
import time
from typing import Any

from syami.application.session.events import Activity, ActivityBus

logger = logging.getLogger(__name__)

Checkpoint = Callable[[str], bool]
Cycle = Callable[[Checkpoint], dict[str, Any]]


class LaneState(str, Enum):
    NOT_STARTED = "not_started"
    STARTING = "starting"  # loading the indexing components
    IDLE = "idle"
    SCANNING = "scanning"
    MAINTAINING = "maintaining"
    PROCESSING = "processing"
    RECONCILING = "reconciling"
    WAITING = "waiting"  # yielding to the user's turn or an exclusive section
    PAUSED = "paused"
    STOPPED = "stopped"


_STAGE_STATES = {"scan": LaneState.SCANNING, "maintain": LaneState.MAINTAINING,
                 "process": LaneState.PROCESSING, "reconcile": LaneState.RECONCILING}


@dataclass(frozen=True)
class LaneSnapshot:
    state: LaneState
    paused: bool
    cycles: int
    last_cycle_at: float | None
    last_result: dict[str, Any] | None
    last_error: str | None


class BackgroundLane:
    def __init__(self, cycle_factory: Callable[[], Cycle], *, interval_seconds: float = 1800.0,
                 after_cycle: Callable[[], None] | None = None, events: ActivityBus | None = None,
                 poll_seconds: float = 0.2):
        """`cycle_factory` is called once, on the lane's own thread, so heavy imports and model
        set-up never delay the session's start."""
        self._cycle_factory = cycle_factory
        self._interval = interval_seconds
        self._after_cycle = after_cycle
        self._events = events
        self._poll = poll_seconds
        self._cond = threading.Condition()
        self._work = threading.Lock()  # held while a step runs
        self._thread: threading.Thread | None = None
        self._state = LaneState.NOT_STARTED
        self._paused = False
        self._stop = False
        self._trigger = False
        self._interactive = 0
        self._exclusive = 0
        self._cycles = 0
        self._last_cycle_at: float | None = None
        self._last_result: dict[str, Any] | None = None
        self._last_error: str | None = None

    # --- control ------------------------------------------------------------------------------

    def start(self, run_now: bool = True) -> None:
        with self._cond:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop = False
            self._trigger = run_now
            self._state = LaneState.STARTING
            self._thread = threading.Thread(target=self._run, name="SyamiBackgroundLane", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 10.0) -> bool:
        """Ask the lane to stop at its next checkpoint; True if it stopped within `timeout`."""
        with self._cond:
            self._stop = True
            self._cond.notify_all()
            thread = self._thread
        if thread is None:
            return True
        deadline = time.monotonic() + timeout
        while thread.is_alive() and (left := deadline - time.monotonic()) > 0:
            thread.join(min(left, 0.2))  # in slices: on Windows, Ctrl+C can't interrupt one long join
        return not thread.is_alive()

    def trigger(self) -> None:
        """Run a cycle as soon as possible (after the current one, if one is running)."""
        with self._cond:
            self._trigger = True
            self._cond.notify_all()

    def pause(self) -> None:
        with self._cond:
            self._paused = True
            self._cond.notify_all()

    def resume(self) -> None:
        with self._cond:
            self._paused = False
            self._cond.notify_all()

    @contextmanager
    def interactive(self) -> Iterator[None]:
        """Mark a user turn: the lane yields at its next checkpoint until the turn ends."""
        with self._cond:
            self._interactive += 1
        try:
            yield
        finally:
            with self._cond:
                self._interactive -= 1
                self._cond.notify_all()

    @contextmanager
    def exclusive(self) -> Iterator[None]:
        """Run with no lane step in progress. Blocks until the current step (a scan or a batch; the file it is reading
        is put down, see `wanted`) finishes; the lane then waits until the section ends."""
        with self._cond:
            self._exclusive += 1
        self._work.acquire()
        try:
            yield
        finally:
            self._work.release()
            with self._cond:
                self._exclusive -= 1
                self._cond.notify_all()

    def wanted(self) -> bool:
        """True while a caller waits for, or holds, the exclusive section."""
        return self._exclusive > 0

    def will_yield(self) -> bool:
        """True when the cycle's next checkpoint would wait or stop: an interactive turn, a pause, an exclusive
        section or a stop is pending (G1.5: the batched publisher flushes before yielding)."""
        with self._cond:
            return bool(self._stop or self._paused or self._interactive or self._exclusive)

    def snapshot(self) -> LaneSnapshot:
        with self._cond:
            return LaneSnapshot(self._state, self._paused, self._cycles, self._last_cycle_at,
                                self._last_result, self._last_error)

    @property
    def busy(self) -> bool:
        """True while a cycle is in progress (including while it waits at a checkpoint) or about to start."""
        with self._cond:
            if self._state is LaneState.IDLE:
                return self._trigger and not self._paused
            return self._state not in (LaneState.NOT_STARTED, LaneState.PAUSED, LaneState.STOPPED)

    # --- the thread -----------------------------------------------------------------------------

    def _set_state(self, state: LaneState) -> None:
        with self._cond:
            if self._state is state:
                return
            self._state = state
        if self._events is not None:
            working = state in _STAGE_STATES.values() or state is LaneState.STARTING
            self._events.publish(Activity.INDEXING if working else Activity.IDLE, background=True)

    def _checkpoint(self, stage: str) -> bool:
        self._work.release()
        try:
            with self._cond:
                while not self._stop and (self._paused or self._interactive or self._exclusive):
                    state = LaneState.PAUSED if self._paused else LaneState.WAITING
                    paused_now = state is LaneState.PAUSED and self._state is not LaneState.PAUSED
                    self._state = state
                    if paused_now and self._events is not None:
                        # Paused by the user mid-cycle: no longer indexing. Reported outside the lock;
                        # resuming reports indexing again through _set_state.
                        self._cond.release()
                        try:
                            self._events.publish(Activity.IDLE, background=True)
                        finally:
                            self._cond.acquire()
                        continue
                    self._cond.wait(self._poll)
                stopping = self._stop
        finally:
            self._work.acquire()
        if stopping:
            return False
        self._set_state(_STAGE_STATES.get(stage, LaneState.PROCESSING))
        return True

    def _wait_for_work(self) -> bool:
        """Wait for a trigger or the interval. False when stopping."""
        deadline = time.monotonic() + self._interval
        with self._cond:
            while not self._stop:
                if self._paused:
                    self._state = LaneState.PAUSED
                    self._cond.wait(self._poll)
                    continue
                if self._trigger or time.monotonic() >= deadline:
                    self._trigger = False
                    return True
                self._cond.wait(min(self._poll * 5, max(0.0, deadline - time.monotonic())))
            return False

    def _run(self) -> None:
        try:
            cycle = self._cycle_factory()
        except Exception as error:
            logger.exception("The background lane could not start (%s).", type(error).__name__)
            with self._cond:
                self._last_error = type(error).__name__
                self._state = LaneState.STOPPED
            return
        self._set_state(LaneState.IDLE)
        while self._wait_for_work():
            self._work.acquire()
            self._set_state(LaneState.SCANNING)  # every cycle starts with the folders' scans
            try:
                result = cycle(self._checkpoint)
                with self._cond:
                    self._last_result, self._last_error = result, None
            except Exception as error:
                logger.exception("Background indexing cycle failed (%s).", type(error).__name__)
                with self._cond:
                    self._last_error = type(error).__name__
            finally:
                self._work.release()
            with self._cond:
                self._cycles += 1
                self._last_cycle_at = time.time()
            if self._after_cycle is not None:
                try:
                    self._after_cycle()
                except Exception as error:
                    logger.warning("After-cycle step failed (%s).", type(error).__name__)
            self._set_state(LaneState.IDLE)
        self._set_state(LaneState.STOPPED)
