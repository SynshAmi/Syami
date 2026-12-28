"""`python -m syami.interface.desktop`: Syami in a window."""
from __future__ import annotations

import ctypes
import logging
import sqlite3
import sys
import traceback
from typing import Any

logger = logging.getLogger(__name__)

LOOK = 3.0  # seconds between looks at the window's size


def _say(text: str) -> None:
    """A message box: started from a shortcut there is no terminal to print to."""
    if sys.stderr is not None and sys.stderr.isatty():
        print(text, file=sys.stderr)
    else:
        ctypes.windll.user32.MessageBoxW(None, text, "Syami", 0x10)


def _pick(title: str, start: str | None = None, kind: str = "folder") -> list[str]:
    from syami.interface.desktop.service import DesktopError
    from syami.interface.folder_picker import PickerUnavailable, pick_files, pick_folders

    try:
        return (pick_folders if kind == "folder" else pick_files)(title, start)
    except PickerUnavailable as error:
        raise DesktopError("The folder window could not be opened.") from error


def _pick_left_out(kind: str, start: str) -> list[str]:
    return _pick(f"Choose the {kind}s to leave out", start, kind)


def main() -> int:
    """Started without a terminal, anything that goes wrong before the window shows must still be said."""
    try:
        return _run()
    except Exception as error:
        logger.error("Syami Desktop could not start (%s).\n%s", type(error).__name__,
                     "".join(traceback.format_tb(error.__traceback__)))  # not the error's own words: they may name a file
        _say(f"Syami could not start ({type(error).__name__}). Your files were not touched.\n\n{_advice(error)}")
        return 1


def _advice(error: Exception) -> str:
    if isinstance(error, ImportError):
        return ("Its installation looks incomplete. To repair it, double-click setup.cmd in Syami's folder, or install Syami "
                "Desktop again; your workspaces, index and settings stay.")
    from syami.infrastructure.runtime.paths import resolve_home

    log = resolve_home() / "logs" / "syami.log"
    if isinstance(error, sqlite3.DatabaseError) and not isinstance(error, sqlite3.OperationalError):
        return f"Its index file is damaged: {resolve_home() / 'syami.db'}\nDetails: {log}"
    return f"Close other Syami windows and try again. Details: {log}"


def _remember(shape: tuple[int, int, bool] | None, known: tuple[int, int, bool] | None) -> tuple[int, int, bool] | None:
    """The next window opens as large as this one was left. Only a change is saved: Windows rounds a size at some
    display scales, and saving that each time would let the window grow."""
    from syami.interface.desktop import settings

    if shape is None or shape == known:
        return known
    width, height, maximized = shape
    try:
        settings.save({"maximized": True} if maximized else
                      {"maximized": False, "window_width": width, "window_height": height})
    except (OSError, ValueError):
        pass  # a size is not worth a message
    return shape


_QUESTION = """Indexing is still in progress. Closing Syami stops it, unless you let it continue in the background.

Yes: continue indexing in the background and exit.
No: stop indexing and exit. It resumes from where it left off when you open Syami again.
Cancel: keep Syami open. Indexing continues normally."""


def _may_leave(session: Any) -> bool:
    """The page asks before its window closes while files are being indexed. When it could not (Edge ended, or indexing
    began in the last seconds), the question is asked here; False opens the window again."""
    from syami.interface.background import continue_in_background

    user32 = ctypes.windll.user32
    shutting_down = user32.GetSystemMetrics(0x2000)  # SM_SHUTTINGDOWN: nobody can answer, and nothing would go on
    if session.left or shutting_down or session.coordinator.closing_state() != "indexing":
        return True
    answer = user32.MessageBoxW(None, _QUESTION, "Syami", 0x3 | 0x20 | 0x10000)  # Yes, No and Cancel
    if answer == 6 and not continue_in_background():
        _say("Indexing could not be started in the background, so Syami stays open. Details are in Syami's log.")
        return False
    return answer in (6, 7)


def _run() -> int:
    from syami.application.session.coordinator import SessionCoordinator
    from syami.application import updates
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.infrastructure.runtime.owner_lock import SchemaUpgradeBlocked
    from syami.infrastructure.runtime.paths import CODE_ROOT
    from syami.interface.cli import _quiet_libraries
    from syami.interface.desktop import settings
    from syami.interface.desktop.bridge import Bridge
    from syami.interface.desktop.service import DesktopSession
    from syami.interface.desktop.window import Window, WindowUnavailable

    _quiet_libraries()
    if updates.interrupted():  # put back what an update left half done; that opens Syami again
        updates.start_finishing(CODE_ROOT, "-Recover", "-Relaunch", "-Wait", "60")
        return 0
    configure_logging()
    try:
        session = DesktopSession(SessionCoordinator(), pick_folder=_pick, pick_left_out=_pick_left_out)
        session.start()  # before the window: an index another version is using is said here, not in an empty window
    except SchemaUpgradeBlocked as error:
        _say(str(error))
        return 1
    try:
        while True:
            saved = settings.load()
            window = Window.opened(size=(saved["window_width"], saved["window_height"]), maximized=saved["maximized"])
            session.on_leave = window.end
            bridge = Bridge(session, window.send)
            try:
                window.load(bridge.receive)
                known = window.shape()
                while not window.closed.wait(LOOK):
                    known = _remember(window.shape(), known)
            finally:
                bridge.close()
                window.close()
            if _may_leave(session):
                return 0
    except WindowUnavailable as error:
        _say(str(error))
        return 1
    finally:
        session.close()
        if session.updating:
            updates.start_finishing(CODE_ROOT, "-Relaunch", "-Wait", "60")


if __name__ == "__main__":
    sys.exit(main())
