"""Messages between the page and the session: `{"id", "method", "args"}` in, `{"id", "result" | "error"}` out.

Three threads, because the page stays usable while a search or a change runs: everything that takes a turn runs on one
thread, in order (the session holds one conversation); reading a tab or the progress runs on the second; finding
themes, which takes seconds and nothing waits for, on the third. Only the methods named here can be called."""
from __future__ import annotations

from collections.abc import Callable
import json
import logging
import queue
import threading
import traceback
from typing import Any

from syami.interface.desktop.service import DesktopError, DesktopSession

logger = logging.getLogger(__name__)

TURNS = frozenset({"start", "search", "answer", "broader", "clear", "group", "folder", "theme", "ask", "choose", "approve",
                   "reject", "leave_out", "send_to", "name_folder", "show_change", "drop", "undo", "history", "clear_history", "open_file", "open_anyway", "pick_folder", "pick_folders", "pick_left_out", "create_workspace", "use_workspace", "add_folders",
                   "remove_folders", "language", "rename_workspace", "remove_workspace", "remove_workspace_now", "exclusions", "exclude", "include_again", "about", "plan_review"})
READS = frozenset({"overview", "glance", "themes_kept", "status", "settings", "show", "close_view", "attach", "files_of", "workspace", "hide_theme",
                   "restore_theme", "leave", "install_model", "speed", "keep_folder", "quick", "read_skipped", "asked_for"})
SLOW = frozenset({"themes", "large_folders"})
LANES = {**dict.fromkeys(TURNS, "turns"), **dict.fromkeys(READS, "reads"), **dict.fromkeys(SLOW, "slow"),
         **dict.fromkeys(("plan_start", "plan_files", "plan_check", "plan_close"), "plan"),  # asked while the user types
         "examples": "examples", "update": "update", "changing": "changing", "suggest": "suggest"}  # each on its own: "Update now" once waited half a minute behind the naming of themes (2026-12-29)
MAX_MESSAGE = 1_000_000  # characters; a page message is a line of text and some file numbers
FAILED = "Something went wrong with that. Details are in Syami's log."


class Bridge:
    def __init__(self, session: DesktopSession, send: Callable[[dict[str, Any]], None]):
        self._session, self._send = session, send
        self._queues: dict[str, queue.Queue] = {name: queue.Queue() for name in dict.fromkeys(LANES.values())}
        self._running: str | None = None
        self._closed = threading.Event()
        self._threads = {name: threading.Thread(target=self._work, args=(name,), name=f"desktop-{name}", daemon=True)
                         for name in self._queues}
        self._unsubscribe = session.coordinator.events.subscribe(
            lambda event: None if event.background else self._post({"activity": event.activity.value}))
        for thread in self._threads.values():
            thread.start()

    def receive(self, payload: str) -> None:
        """One message from the page; anything that is not a known call is dropped."""
        if len(payload) > MAX_MESSAGE:
            return
        try:
            message = json.loads(payload)
            number, method, args = int(message["id"]), message["method"], message.get("args") or {}
        except (ValueError, KeyError, TypeError):
            logger.warning("The page sent a message that could not be read.")
            return
        lane = LANES.get(method)
        if lane is None or not isinstance(args, dict):
            self._post({"id": number, "error": FAILED})
            return
        if not self._closed.is_set():
            self._queues[lane].put((number, method, args))

    def _work(self, lane: str) -> None:
        while (item := self._queues[lane].get()) is not None:
            number, method, args = item
            if self._closed.is_set():
                continue
            if lane == "turns":
                self._running = method
            try:
                reply = {"id": number, "result": getattr(self._session, method)(**args)}
            except DesktopError as error:
                reply = {"id": number, "error": str(error)}
            except Exception as error:
                # the type and the lines of code, never the error's own message: it may name a file
                logger.error("A desktop request failed (%s, %s).\n%s", method, type(error).__name__,
                             "".join(traceback.format_tb(error.__traceback__)))
                reply = {"id": number, "error": FAILED}
            finally:
                if lane == "turns":
                    self._running = None
            self._post(reply)

    def _post(self, message: dict[str, Any]) -> None:
        if not self._closed.is_set():
            self._send(message)

    def close(self, wait: float = 10.0) -> None:
        """The window is gone: nothing new starts. A change to files that is running is finished first, however long
        it takes; other work gets `wait` seconds."""
        self._closed.set()
        self._unsubscribe()
        for waiting in self._queues.values():
            waiting.put(None)
        self._threads["turns"].join(None if self._running == "approve" else wait)
        for name in self._threads.keys() - {"turns"}:
            self._threads[name].join(wait)
