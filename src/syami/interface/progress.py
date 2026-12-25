"""The indexing progress line under the input (D-129): what Syami is doing with the files, how far it is and about
how long it will take, without the user asking.

A background thread reads the active workspace's progress (`coordinator.workspace_start`, the same counts and
measured estimate as `/status`) every few seconds; the prompt's bottom toolbar shows the last text it made, so
drawing the prompt never waits for the database.

- Looking through folders: "Looking through your folders… 1,234 files found so far".
- Reading: "Preparing files for search: 45 of 120 ready ▕██████░░░░▏ about 5 minutes left", with no time
  until a pace has been measured (each kind of file at its own pace, `status.remaining_seconds`).
- Done: "✓ All 120 files are ready to search" for a few seconds, with how many couldn't be read, if any.
- Nothing at all when nothing waits, and nothing for work that finishes within `show_after` seconds (a small
  folder), so tiny folders don't flash a progress line.
"""
from __future__ import annotations

from collections.abc import Callable
import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

BUSY_STAGES = ("first_look", "looking", "reading")
BAR_CELLS = 10


def time_left(seconds: float | None) -> str:
    """The measured time left, as loosely as an estimate deserves; nothing without a measured pace (D-134: a
    placeholder that stayed until the end of a small workspace told the user nothing; the bar shows progress)."""
    if seconds is None:
        return ""
    minutes = seconds / 60
    if minutes < 1:
        return "less than a minute left"
    if minutes < 2:
        return "about a minute left"
    if minutes < 10:  # whole minutes: in 5-minute steps, 2 to 7 minutes all read "about 5" (D-134)
        return f"about {round(minutes)} minutes left"
    if minutes < 90:
        return f"about {round(minutes / 5) * 5} minutes left"
    hours = minutes / 60
    return f"about {round(hours):,} hours left" if hours < 48 else f"about {round(hours / 24):,} days left"


def bar(done: int, total: int, cells: int = BAR_CELLS) -> str:
    filled = 0 if total <= 0 else min(cells, round(cells * done / total))
    return "▕" + "█" * filled + "░" * (cells - filled) + "▏"


def describe(start: Any) -> tuple[str, str | None]:
    """(stage, the line for it or None) for a `WorkspaceStart` (or None: no workspace). The same whichever Syami
    process does the work: every window reads the counts from the one shared index."""
    if start is None:
        return "none", None
    progress = start.progress
    stage = progress.stage
    files = progress.files
    if stage in ("first_look", "looking"):
        return stage, f"Looking through your folders… {files:,} file{'s' if files != 1 else ''} found so far"
    if stage == "reading":
        waiting = progress.coverage.get("waiting", 0)
        ready = max(0, files - waiting)
        return stage, (f"Preparing files for search: {ready:,} of {files:,} ready {bar(ready, files)} "
                       f"{time_left(progress.remaining_seconds)}").rstrip()
    if stage == "ready":
        unread = progress.coverage.get("failed", 0)
        if unread:  # found by name, but nothing inside them is in search: never "all ready"
            return stage, f"{files - unread:,} of {files:,} files are ready to search · {unread:,} couldn't be read (/status)"
        return stage, f"✓ All {files:,} file{'s' if files != 1 else ''} are ready to search"
    return stage, None


class IndexProgress:
    def __init__(self, coordinator: Any, *, interval: float = 3.0, show_after: float = 2.0, done_for: float = 10.0,
                 clock: Callable[[], float] = time.monotonic):
        self._coordinator = coordinator
        self._interval, self._show_after, self._done_for, self._clock = interval, show_after, done_for, clock
        self._text: str | None = None
        self._busy_since: float | None = None
        self._shown_busy = False
        self._done_until: float | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._session: Any = None

    def attach(self, session: Any) -> None:
        """Give the prompt session a bottom toolbar only while there is a line to show (D-131). prompt_toolkit shows
        its toolbar whenever one is set, whatever it returns, as a full-width reverse-video bar: a toolbar function
        that returns nothing still left a white line under the input."""
        self._session = session
        self._sync()

    def _sync(self) -> None:
        session = self._session
        if session is None:
            return
        wanted = self.toolbar if self._text is not None else None
        if (session.bottom_toolbar is None) != (wanted is None):
            session.bottom_toolbar = wanted
            app = getattr(session, "app", None)
            if app is not None and getattr(app, "is_running", False):
                app.invalidate()  # thread-safe: redraw with or without the line now

    def poll(self) -> None:
        """Read the progress once and decide what the line says."""
        try:
            stage, line = describe(self._coordinator.workspace_start(restored=True))
        except Exception as error:  # progress is a courtesy: never break the prompt
            logger.debug("Progress line not updated (%s).", type(error).__name__)
            return
        now = self._clock()
        if stage in BUSY_STAGES:
            self._done_until = None
            if self._busy_since is None:
                self._busy_since = now
            if now - self._busy_since >= self._show_after:
                self._shown_busy = True
                self._text = line
            return
        self._busy_since = None
        if stage == "ready" and self._shown_busy:  # finishing is said once, after a progress line was seen
            self._shown_busy = False
            self._done_until = now + self._done_for
            self._text = line
        elif self._done_until is None or now >= self._done_until:
            self._done_until = None
            self._text = None

    def toolbar(self) -> Any:
        """For the prompt's `bottom_toolbar`: the line, or None (no toolbar)."""
        text = self._text
        if text is None:
            return None
        from prompt_toolkit.formatted_text import FormattedText

        return FormattedText([("class:syami.progress", f" {text} ")])

    @property
    def text(self) -> str | None:
        return self._text

    def start(self) -> "IndexProgress":
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="SyamiProgressLine", daemon=True)
            self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.is_set():
            self.poll()
            self._sync()
            self._stop.wait(self._interval)

    def stop(self) -> None:
        self._stop.set()
