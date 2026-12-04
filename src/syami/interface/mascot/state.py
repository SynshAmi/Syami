"""What Syami's face shows, decided only by genuine activity events and the user's keys (D-089).

A pure state machine with an injected clock: no threads, no terminal. The companion feeds it
`ActivityEvent`s from the session's bus and key presses from the input line, and asks it what to show
and when the picture next changes, so nothing redraws while nothing changes.

Priority, highest first:
1. **Asleep on request** (`/sleep`) until `/wake`.
2. **The user's turn is running** (starting, searching, working, a file operation).
3. **The outcome of the last turn** (success, error, off-topic), shown for a moment.
4. **Dozing:** no key and no turn for `AUTO_SLEEP_SECONDS`; any key or turn wakes it.
5. **Reading:** the background lane is indexing.
6. **Idle** (blinks and breathes).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from syami.application.session.events import Activity, ActivityEvent

AUTO_SLEEP_SECONDS = 120.0
FLASH_SECONDS = 2.0


class Expression(str, Enum):
    STARTUP = "startup"
    IDLE = "idle"
    SEARCHING = "searching"
    PROCESSING = "processing"
    READING = "reading"
    FILE_OPERATION = "file_operation"
    SUCCESS = "success"
    ERROR = "error"
    OFF_TOPIC = "off_topic"
    SLEEPING = "sleeping"


_BUSY = {
    Activity.STARTING: Expression.STARTUP,
    Activity.SEARCHING: Expression.SEARCHING,
    Activity.WORKING: Expression.PROCESSING,
    Activity.FILE_OPERATION: Expression.FILE_OPERATION,
}
_OUTCOMES = {
    Activity.SUCCESS: Expression.SUCCESS,
    Activity.ERROR: Expression.ERROR,
    Activity.OFF_TOPIC: Expression.OFF_TOPIC,
}


@dataclass(frozen=True)
class View:
    expression: Expression
    since: float  # when this expression began (animations start from here)
    dozing: bool = False  # asleep because nothing happened, not on request
    background: bool = False  # the background lane is indexing


class MascotState:
    def __init__(self, now: float, *, auto_sleep: float = AUTO_SLEEP_SECONDS, flash: float = FLASH_SECONDS):
        self._auto_sleep = auto_sleep
        self._flash_seconds = flash
        self._busy: Expression | None = None
        self._outcome: Expression | None = None
        self._outcome_until = 0.0
        self._background = False
        self._last_active = now
        self.asleep = False  # on request (/sleep)
        self._shown: Expression | None = None
        self._shown_since = now

    # --- inputs -------------------------------------------------------------------------------

    def on_event(self, event: ActivityEvent, now: float) -> None:
        activity = event.activity
        if event.background:
            self._background = activity is Activity.INDEXING
            return
        self._last_active = now
        if activity in _BUSY:
            self._busy, self._outcome = _BUSY[activity], None
        elif activity in _OUTCOMES:
            self._busy = None
            self._outcome, self._outcome_until = _OUTCOMES[activity], now + self._flash_seconds
        elif activity in (Activity.IDLE, Activity.STOPPING):
            self._busy = None

    def key(self, now: float) -> None:
        """A key was pressed in the input line: the user is here."""
        self._last_active = now

    def sleep(self) -> None:
        self.asleep = True

    def wake(self, now: float) -> None:
        self.asleep = False
        self._last_active = now

    # --- output -------------------------------------------------------------------------------

    def _expression(self, now: float) -> tuple[Expression, bool]:
        if self.asleep:
            return Expression.SLEEPING, False
        if self._busy is not None:
            return self._busy, False
        if self._outcome is not None and now < self._outcome_until:
            return self._outcome, False
        if now - self._last_active >= self._auto_sleep:
            return Expression.SLEEPING, True
        if self._background:
            return Expression.READING, False
        return Expression.IDLE, False

    def view(self, now: float) -> View:
        expression, dozing = self._expression(now)
        if expression is not self._shown:
            self._shown, self._shown_since = expression, now
        return View(expression, self._shown_since, dozing, self._background)

    def next_change(self, now: float, frame_seconds: float = float("inf")) -> float | None:
        """Seconds until the picture may change by itself: the current animation frame's remaining time
        (`frame_seconds`), the end of an outcome, or dozing off. None when it never changes on its own
        (asleep, or a static frame with no timer): then only an event or a key redraws it."""
        expression, _ = self._expression(now)
        waits = [frame_seconds]
        if not self.asleep and self._busy is None:
            if self._outcome is not None and now < self._outcome_until:
                waits.append(self._outcome_until - now)
            if expression is not Expression.SLEEPING:
                waits.append(self._last_active + self._auto_sleep - now)
        wait = min(waits)
        return None if wait == float("inf") else max(0.0, wait)
