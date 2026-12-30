"""The window: Microsoft Edge (part of Windows) showing Syami's own page as an app window, driven over a private pair
of pipes with the DevTools protocol. There is no local server and no open port, and nothing on the page can reach the
network: every host name is mapped to "not found".

Everything about Edge is in this file. The page only knows `window.syamiSend(text)` and `window.syamiReceive(text)`,
so another host (WebView2) can replace this one without changing anything else.
"""
from __future__ import annotations

import base64
from collections.abc import Callable
import ctypes
from ctypes import wintypes
import json
import logging
import msvcrt
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any
import winreg

from syami.infrastructure.runtime.paths import resolve_home

logger = logging.getLogger(__name__)

PAGE = Path(__file__).with_name("web") / "index.html"
# The bar at the top of the window (red, green, blue). Edge draws it, black unless it has a colour of its own, and
# takes that only at the start: after a change between dark and light it follows at the next start.
_BAR = {"dark": "37,34,44", "light": "237,235,242"}
_FLAGS = ("--no-first-run", "--no-default-browser-check", "--disable-background-networking", "--disable-sync",
          "--disable-extensions", "--disable-component-update", "--disable-domain-reliability", "--disable-breakpad",
          "--no-pings", "--no-service-autorun",
          # Every connection goes to a proxy that does not exist (port 9, "discard"), this computer's own addresses too.
          # --host-rules did the same, but Edge shows a warning bar above the page for it.
          "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>",
          "--allow-browser-signin=false", "--disable-pinch",
          # The proxy covers the page, but Edge's own account sign-in (OneAuth) connects past it, to
          # Microsoft's login service, a few seconds after the start. Without these features nothing connects
          # (measured with Edge 159, 2026-12-24; the names are not documented, so
          # tests/integration/test_desktop_window.py checks the result).
          "--disable-features=msEdgeSidebarV2,Translate,msUndersideButton,msLoadOneAuthInBackground,msIdentityCore,"
          "msImplicitSignin,msOneAuthWAM,msOneAuthIDHRD,msIdentityHelperStartOnWorkerThread,"
          "msImplicitSignInNetworkRetry,msEmxFetchPoliciesOnProfileSignin,msAutoToggleAADPrtSSOForNonAADProfile,"
          "msForceOneAuthWAM")


class WindowUnavailable(Exception):
    """No window can be shown; its text says why and what to do."""


class NoAnswer(WindowUnavailable):
    """Edge started and gave no sign. A second start often works."""


def edge_path() -> Path:
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as key:
                found = Path(winreg.QueryValueEx(key, "")[0])
        except OSError:
            continue
        if found.is_file():
            return found
    raise WindowUnavailable("Syami Desktop shows its window with Microsoft Edge, which was not found on this computer. "
                            "Syami in the terminal works without it: syami lockin")


def _same(url: str, page: str) -> bool:
    """Whether the window shows this page. The browser writes the drive's letter its own way ("c:" becomes "C:")."""
    return re.split("[?#]", url)[0].casefold() == re.split("[?#]", page)[0].casefold()


def _fitting(size: tuple[int, int]) -> tuple[int, int]:
    """No larger than the main screen without its taskbar, so the message box and the buttons below are never cut off."""
    area = wintypes.RECT()
    if not ctypes.windll.user32.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
        return size
    return min(size[0], area.right - area.left), min(size[1], area.bottom - area.top)


def _profile() -> Path:
    """A fresh browser profile for this run. Ones a crash left behind are removed; one in use can't be renamed, so
    another open window keeps its own."""
    home = resolve_home() / "desktop-window"
    home.mkdir(parents=True, exist_ok=True)
    for old in home.glob("run-*"):
        aside = old.with_name(f"old-{old.name}")
        try:
            os.rename(old, aside)
        except OSError:
            continue
    for aside in home.glob("old-*"):
        shutil.rmtree(aside, ignore_errors=True)
    return Path(tempfile.mkdtemp(prefix="run-", dir=home))


class Window:
    def __init__(self, *, page: Path = PAGE, size: tuple[int, int] = (1280, 820), maximized: bool = False,
                 flags: tuple[str, ...] = (), first: str = "system", look: str = "dark"):
        self._on_message: Callable[[str], None] | None = None
        self._home = f"{page.as_uri()}?{first}"  # its colours and measures: known before Syami can answer the page
        self._profile = _profile()
        self._bar = _BAR[look]
        self._waiting: dict[int, tuple[threading.Event, list]] = {}
        self._count = 0
        self._lock = threading.Lock()
        self._at_home = False
        self._session: str | None = None
        self._target: str | None = None
        self.closed = threading.Event()
        try:
            self._start(edge_path(), _fitting(size), (*flags, "--start-maximized") if maximized else flags)
        except BaseException:
            self.close()
            raise

    @classmethod
    def opened(cls, **how: Any) -> Window:
        """A window, with a second try when Edge does not answer."""
        try:
            return cls(**how)
        except NoAnswer:
            return cls(**how)

    def _start(self, edge: Path, size: tuple[int, int], flags: tuple[str, ...]) -> None:
        read_there, self._write = os.pipe()
        self._read, write_there = os.pipe()
        handles = [msvcrt.get_osfhandle(read_there), msvcrt.get_osfhandle(write_there)]
        try:
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            info = subprocess.STARTUPINFO()
            info.lpAttributeList = {"handle_list": handles}  # nothing else is inherited
            self._process = subprocess.Popen(
                [str(edge), f"--app={self._home}", f"--user-data-dir={self._profile}", "--remote-debugging-pipe",
                 f"--remote-debugging-io-pipes={handles[0]},{handles[1]}", f"--window-size={size[0]},{size[1]}",
                 f"--install-autogenerated-theme={self._bar}", *_FLAGS, *flags], startupinfo=info, close_fds=True)
        finally:
            os.close(read_there)
            os.close(write_there)
        threading.Thread(target=self._listen, name="desktop-window", daemon=True).start()
        try:
            self._attach()
        except (OSError, TimeoutError) as error:
            logger.warning("Edge did not answer (%s: %s).", type(error).__name__, error)
            raise NoAnswer("Microsoft Edge started but did not answer, so Syami's window could not be shown. "
                                    "Close Syami and try again.") from error

    def _attach(self) -> None:
        self.call("Target.setDiscoverTargets", {"discover": True}, page=False)
        end = time.monotonic() + 20  # a busy computer: 5 seconds were too few on 2026-12-29
        while not (pages := [t for t in self.call("Target.getTargets", page=False)["targetInfos"] if t["type"] == "page"]):
            if self.closed.wait(0.05) or time.monotonic() > end:
                raise TimeoutError("no page")
        self._target = pages[0]["targetId"]
        self._session = self.call("Target.attachToTarget", {"targetId": self._target, "flatten": True},
                                  page=False)["sessionId"]
        self.call("Runtime.enable")
        self.call("Page.enable")
        self.call("Runtime.addBinding", {"name": "syamiSend"})

    # --- the protocol ---------------------------------------------------------------------------------------------

    def call(self, method: str, params: dict[str, Any] | None = None, *, page: bool = True, timeout: float = 20.0) -> Any:
        done: threading.Event = threading.Event()
        answer: list[dict[str, Any]] = []
        with self._lock:
            self._count = number = self._count + 1
            self._waiting[number] = (done, answer)
            message: dict[str, Any] = {"id": number, "method": method, "params": params or {}}
            if page:
                message["sessionId"] = self._session
            self._write_all(message)
        try:
            if not done.wait(timeout):
                raise TimeoutError(method)
        finally:
            self._waiting.pop(number, None)
        if not answer or "error" in answer[0]:
            raise OSError(f"{method}: {answer[0]['error'].get('message') if answer else 'the window closed'}")
        return answer[0]["result"]

    def _write_all(self, message: dict[str, Any]) -> None:
        data = json.dumps(message).encode() + b"\0"
        while data:
            data = data[os.write(self._write, data):]

    def _listen(self) -> None:
        pending = b""
        try:
            while chunk := os.read(self._read, 1 << 16):
                *messages, pending = (pending + chunk).split(b"\0")
                for raw in messages:
                    self._received(json.loads(raw))
        except OSError:
            pass  # the browser is gone
        finally:
            for done, _ in list(self._waiting.values()):
                done.set()
            self.closed.set()

    def _received(self, message: dict[str, Any]) -> None:
        if (waiting := self._waiting.get(message.get("id", 0))) is not None:
            waiting[1].append(message)
            waiting[0].set()
            return
        method, params = message.get("method"), message.get("params", {})
        if method == "Runtime.bindingCalled" and params.get("name") == "syamiSend":
            if self._at_home and self._on_message is not None:  # only Syami's own page is listened to
                self._on_message(params.get("payload", ""))
        elif method == "Page.frameNavigated" and "parentId" not in params["frame"]:
            was, self._at_home = self._at_home, _same(params["frame"]["url"], self._home)
            if was and not self._at_home:
                logger.warning("The window left Syami's page; going back.")
                self._quietly("Page.navigate", {"url": self._home})
        elif method == "Page.javascriptDialogOpening":
            # The page asks to stay while files are being indexed. The browser's own box can't say why, so it is
            # answered here with "stay", and the page asks in its own words.
            stay = params.get("type") == "beforeunload"
            self._quietly("Page.handleJavaScriptDialog", {"accept": False})
            if stay:
                self.send({"closing": True})
        elif method == "Target.targetDestroyed" and params.get("targetId") == self._target:
            self._quietly("Browser.close", {}, page=False)  # the window was closed: end the browser too

    def _quietly(self, method: str, params: dict[str, Any], page: bool = True) -> None:
        """Send without waiting for the answer (this may be the thread that reads answers)."""
        try:
            with self._lock:
                self._count += 1
                message: dict[str, Any] = {"id": self._count, "method": method, "params": params}
                if page:
                    message["sessionId"] = self._session
                self._write_all(message)
        except OSError:
            pass  # closing

    # --- for Syami --------------------------------------------------------------------------------------------------

    def load(self, on_message: Callable[[str], None]) -> None:
        """Load the page, whose first message goes to `on_message`: the page asks once, so nothing may be missed."""
        self._on_message = on_message
        try:
            self.call("Page.navigate", {"url": self._home})  # again, now that it can reach Syami
        except (OSError, TimeoutError) as error:
            if not self.closed.is_set():
                raise WindowUnavailable("Microsoft Edge did not show Syami's window. Close Syami and try again.") from error

    def send(self, message: dict[str, Any]) -> None:
        """Hand one message to the page, as text the page parses: it never becomes code."""
        text = json.dumps(json.dumps(message))
        # As if the user had acted: a page nobody has clicked in may not ask to stay open when its window is closed.
        self._quietly("Runtime.evaluate", {"expression": f"window.syamiReceive && syamiReceive({text})", "userGesture": True})

    def to_front(self) -> None:
        from syami.interface.desktop.hotkey import to_front

        to_front(self._process.pid)

    def end(self) -> None:
        """Close the window without waiting for it (`closed` is set then)."""
        self._quietly("Browser.close", {}, page=False)

    def shape(self) -> tuple[int, int, bool] | None:
        """Width, height and whether it is maximized; None while minimized or closing."""
        try:
            now = self.call("Browser.getWindowForTarget", {"targetId": self._target}, page=False, timeout=5.0)["bounds"]
        except (OSError, TimeoutError, KeyError):
            return None
        if now.get("windowState") not in ("normal", "maximized"):
            return None
        return int(now["width"]), int(now["height"]), now["windowState"] == "maximized"

    def screenshot(self) -> bytes:
        return base64.b64decode(self.call("Page.captureScreenshot")["data"])

    def close(self) -> None:
        process = getattr(self, "_process", None)
        if process is not None:
            self._quietly("Browser.close", {}, page=False)
            try:
                process.wait(8)
            except subprocess.TimeoutExpired:
                process.kill()  # Syami's own window process
                process.wait(5)
            for pipe in (self._write, self._read):
                try:
                    os.close(pipe)
                except OSError:
                    pass
        for _ in range(20):  # Edge's helper processes can hold a file for a moment longer; the next start removes the rest
            shutil.rmtree(self._profile, ignore_errors=True)
            if not self._profile.exists():
                break
            time.sleep(0.1)
