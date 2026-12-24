"""`python -m syami.interface.desktop`: Syami in a window."""
from __future__ import annotations

import ctypes
import logging
import sys

logger = logging.getLogger(__name__)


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
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.infrastructure.runtime.owner_lock import SchemaUpgradeBlocked
    from syami.interface.cli import _quiet_libraries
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
        window = Window()
        bridge = Bridge(session, window.send)
        try:
            window.load(bridge.receive)
            window.closed.wait()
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
