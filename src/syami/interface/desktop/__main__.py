"""`python -m syami.interface.desktop`: Syami in a window."""
from __future__ import annotations

import ctypes
import logging
import queue
import sqlite3
import sys
import threading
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
        return _run("--ready" in sys.argv[1:])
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


class _Opening:
    """The window, opened while the rest of Syami still loads: it is on screen a second or two earlier. `now` False: only
    when it is asked for."""

    def __init__(self, now: bool = True) -> None:
        self._made: list[Any] = []
        self._thread = threading.Thread(target=self._open if now else lambda: None, name="desktop-opening", daemon=True)
        self._thread.start()

    def _open(self) -> None:
        try:
            self._made.append(_window())
        except Exception as error:
            self._made.append(error)

    def take(self) -> Any:
        """The window, once: a later one is opened anew. Raises what went wrong while it opened."""
        self._thread.join()
        made = self._made.pop() if self._made else _window()
        if isinstance(made, Exception):
            raise made
        return made

    def drop(self) -> None:
        """Syami can't start: no empty window stays behind the message that says why."""
        self._thread.join()
        if self._made and not isinstance(made := self._made.pop(), Exception):
            made.close()


def _window() -> Any:
    from syami.interface.desktop import settings
    from syami.interface.desktop.window import Window

    saved = settings.load()
    return Window.opened(size=(saved["window_width"], saved["window_height"]), maximized=saved["maximized"], look=_look(),
                         first=f"{saved['mode']}&{saved['left_width'] if saved['left_open'] else 0}&{saved['rooms']}&{int(saved['dragon_home'])}")


class _Ready:
    """The shortcut key and its quick search, the icon by the clock, and Syami without a window: what is waited for then."""

    def __init__(self, session: Any) -> None:
        from syami.interface.desktop.hotkey import Calls
        from syami.interface.desktop.quick import Finder, Quick

        self._session, self._asked = session, queue.Queue()
        self.window: Any = None  # the one that is open, and what tells its page something
        self.send: Callable[[dict[str, Any]], None] | None = None
        self._quick = Quick(Finder(session.places, session.look_up, session.open_found, _look, self._show_all))
        self._calls = Calls(self._quick.press, self._open, self._quit)
        self.over = False  # "Quit Syami" was chosen while the window was open
        self._keys: str | None = None
        self._works = self._starts = False
        session.shortcut = self.use
        self.use(settings_now())

    def _open(self) -> None:
        if self.window is not None:
            self.window.to_front()
        else:
            self._asked.put("open")

    def _quit(self) -> None:
        if self.window is not None:
            self.over = True
            self.window.end()
        else:
            self._asked.put("quit")

    def _show_all(self, text: str, workspace_id: int | None) -> None:
        """The same search in Syami's window. Runs in the quick search, which is in front: only it may hand that on."""
        self._session.ask_for(text, workspace_id)
        window, send = self.window, self.send
        if window is not None and send is not None:
            send({"asked": True})
            window.to_front()
        else:
            ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)  # the window it opens may come to the front
            self._asked.put("open")

    def use(self, wanted: dict[str, Any]) -> bool:
        from syami.interface.desktop.hotkey import start_with_windows

        keys = wanted["quick_keys"] if wanted["quick"] != "off" else None
        if keys != self._keys or not self._works:
            self._keys, self._works = keys, self._calls.use(keys)
        always = wanted["quick"] == "always"
        if always != self._starts:
            self._calls.show_icon(always)
            try:
                start_with_windows(always)
                self._starts = always
            except OSError as error:
                logger.warning("Starting with Windows could not be changed (%s).", type(error).__name__)
        return self._works

    def wait(self) -> bool:
        """No window: until one is asked for (True), or Syami is to end."""
        from syami.interface.desktop.hotkey import Doorbell

        while not self._asked.empty():
            self._asked.get_nowait()
        bell = Doorbell(lambda: self._asked.put("open"))
        try:
            return self._asked.get() == "open"
        finally:
            bell.close()

    def close(self) -> None:
        self._session.shortcut = None
        self._calls.close()
        self._quick.close()


def settings_now() -> dict[str, Any]:
    from syami.interface.desktop import settings

    return settings.load()


def _look() -> str:
    """Dark or light, as the window would be."""
    import winreg

    if (mode := settings_now()["mode"]) != "system":
        return mode
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return "light" if winreg.QueryValueEx(key, "AppsUseLightTheme")[0] else "dark"
    except OSError:
        return "light"


def _run(hidden: bool = False) -> int:
    from syami.application import updates
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.infrastructure.runtime.paths import CODE_ROOT
    from syami.interface.desktop.hotkey import ring

    if updates.interrupted():  # put back what an update left half done; that opens Syami again
        updates.start_finishing(CODE_ROOT, "-Recover", "-Relaunch", "-Wait", "60")
        return 0
    if not hidden and ring():  # one is ready without a window: it opens it
        return 0
    configure_logging()
    opening = _Opening(not hidden)
    try:
        return _show(opening, hidden)
    finally:
        opening.drop()


def _show(opening: _Opening, hidden: bool = False) -> int:
    from syami.application import updates
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.owner_lock import SchemaUpgradeBlocked
    from syami.infrastructure.runtime.paths import CODE_ROOT
    from syami.interface.cli import _quiet_libraries
    from syami.interface.desktop.bridge import Bridge
    from syami.interface.desktop.hotkey import start_with_windows
    from syami.interface.desktop.service import DesktopSession
    from syami.interface.desktop.window import WindowUnavailable

    _quiet_libraries()
    try:
        session = DesktopSession(SessionCoordinator(), pick_folder=_pick, pick_left_out=_pick_left_out)
        session.begin()
    except SchemaUpgradeBlocked as error:
        opening.drop()
        if not hidden:
            _say(str(error))
        return 1
    ready = _Ready(session)
    try:
        if hidden and not session.stays():  # turned off, but Windows still starts it
            start_with_windows(False)
            return 0
        while True:
            if not hidden:
                window = opening.take()
                session.on_leave = window.end
                bridge = Bridge(session, window.send)
                try:
                    ready.window, ready.send = window, window.send
                    window.load(bridge.receive)
                    known = window.shape()
                    while not window.closed.wait(LOOK):
                        known = _remember(window.shape(), known)
                finally:
                    ready.window = ready.send = None
                    bridge.close()
                    window.close()
                    ready.use(settings_now())  # closed while new keys were awaited: the old ones work again
            hidden = False
            if session.updating:
                return 0
            if session.stays() and not ready.over and ready.wait():
                session.left = False
            elif _may_leave(session):
                return 0
            ready.over = False
    except WindowUnavailable as error:
        _say(str(error))
        return 1
    finally:
        ready.close()
        session.close()
        if session.updating:
            updates.start_finishing(CODE_ROOT, "-Relaunch", "-Wait", "60")


if __name__ == "__main__":
    sys.exit(main())
