"""`python -m syami.interface.desktop`: Syami in a window."""
from __future__ import annotations

import ctypes
import logging
import sqlite3
import sys
import traceback

logger = logging.getLogger(__name__)

LOOK = 3.0  # seconds between looks at the window's size


def _say(text: str) -> None:
    """A message box: started from a shortcut there is no terminal to print to."""
    if sys.stderr is not None and sys.stderr.isatty():
        print(text, file=sys.stderr)
    else:
        ctypes.windll.user32.MessageBoxW(None, text, "Syami", 0x10)


def _pick(title: str) -> str | None:
    from syami.interface.desktop.service import DesktopError
    from syami.interface.folder_picker import PickerUnavailable, pick_folder

    try:
        return pick_folder(title)
    except PickerUnavailable as error:
        raise DesktopError("The folder window could not be opened.") from error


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
        return "Its installation looks incomplete. Double-click setup.cmd in Syami's folder to repair it."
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


def _run() -> int:
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.infrastructure.runtime.owner_lock import SchemaUpgradeBlocked
    from syami.interface.cli import _quiet_libraries
    from syami.interface.desktop import settings
    from syami.interface.desktop.bridge import Bridge
    from syami.interface.desktop.service import DesktopSession
    from syami.interface.desktop.window import Window, WindowUnavailable

    _quiet_libraries()
    configure_logging()
    try:
        session = DesktopSession(SessionCoordinator(), pick_folder=_pick)
        session.start()  # before the window: an index another version is using is said here, not in an empty window
    except SchemaUpgradeBlocked as error:
        _say(str(error))
        return 1
    try:
        saved = settings.load()
        window = Window(size=(saved["window_width"], saved["window_height"]), maximized=saved["maximized"])
        bridge = Bridge(session, window.send)
        try:
            window.load(bridge.receive)
            known = window.shape()
            while not window.closed.wait(LOOK):
                known = _remember(window.shape(), known)
        finally:
            bridge.close()
            window.close()
        return 0
    except WindowUnavailable as error:
        _say(str(error))
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
