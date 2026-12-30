"""What Windows calls Syami with while another program is in front: the shortcut key of the quick search, and the icon by
the clock while Syami is ready without a window. One hidden window on a thread of its own; it waits for messages and costs
nothing until one comes."""
from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes as wt
import logging
import os
from pathlib import Path
import re
import sys
import threading
import winreg

logger = logging.getLogger(__name__)

_MODIFIERS = {"Ctrl": 2, "Alt": 1, "Shift": 4, "Win": 8}
_NO_REPEAT = 0x4000
_WM_HOTKEY, _WM_COMMAND, _WM_CLOSE, _WM_DESTROY, _WM_APP = 0x312, 0x111, 0x10, 0x02, 0x8000
_USE, _TRAY, _CLICK = _WM_APP + 1, _WM_APP + 2, _WM_APP + 3
_OPEN, _QUIT = 1, 2
_ICON = Path(__file__).with_name("web") / "assets" / "icon.ico"
_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Syami"

_LRESULT = ctypes.c_ssize_t
_PROC = ctypes.WINFUNCTYPE(_LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class _Class(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("proc", _PROC), ("extra", ctypes.c_int), ("more", ctypes.c_int), ("instance", wt.HINSTANCE),
                ("icon", wt.HANDLE), ("cursor", wt.HANDLE), ("brush", wt.HANDLE), ("menu", wt.LPCWSTR), ("name", wt.LPCWSTR)]


class _Tray(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("hwnd", wt.HWND), ("id", wt.UINT), ("flags", wt.UINT), ("message", wt.UINT), ("icon", wt.HANDLE),
                ("tip", wt.WCHAR * 128), ("state", wt.DWORD), ("mask", wt.DWORD), ("info", wt.WCHAR * 256), ("version", wt.UINT),
                ("title", wt.WCHAR * 64), ("info_flags", wt.DWORD), ("guid", ctypes.c_byte * 16), ("balloon", wt.HANDLE)]


def parse(keys: str) -> tuple[int, int] | None:
    """"Ctrl+Shift+Space" as Windows wants it, or None. Shift alone is no shortcut: Shift+A is typing."""
    *held, key = (part.strip() for part in keys.split("+"))
    if not held or len(set(held)) != len(held) or not set(held) <= set(_MODIFIERS) or set(held) == {"Shift"}:
        return None
    if re.fullmatch(r"[A-Z0-9]", key):
        code = ord(key)
    elif match := re.fullmatch(r"F([1-9]|1[0-2])", key):
        code = 0x6F + int(match[1])
    elif key == "Space":
        code = 0x20
    else:
        return None
    return sum(_MODIFIERS[name] for name in held), code


def everyday(keys: str) -> bool:
    """Whether other programs need these keys themselves, like Ctrl+C or Alt+F4: Syami would take them away everywhere."""
    return bool(re.fullmatch(r"Ctrl\+[A-Z0-9]|(Alt|Ctrl)\+F4", keys))


def _windows() -> tuple[ctypes.WinDLL, ctypes.WinDLL, ctypes.WinDLL]:
    user, shell, kernel = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32"), ctypes.WinDLL("kernel32")
    user.DefWindowProcW.argtypes, user.DefWindowProcW.restype = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM], _LRESULT
    user.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, *[ctypes.c_int] * 4, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
    user.CreateWindowExW.restype = wt.HWND
    user.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
    user.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
    user.DestroyWindow.argtypes = user.SetForegroundWindow.argtypes = [wt.HWND]
    user.LoadImageW.argtypes, user.LoadImageW.restype = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT], wt.HANDLE
    user.CreatePopupMenu.restype = wt.HMENU
    user.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
    user.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.LPVOID]
    user.DestroyMenu.argtypes = [wt.HMENU]
    user.UnregisterClassW.argtypes = [wt.LPCWSTR, wt.HINSTANCE]
    shell.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(_Tray)]
    kernel.GetModuleHandleW.argtypes, kernel.GetModuleHandleW.restype = [wt.LPCWSTR], wt.HMODULE
    return user, shell, kernel


class Calls:
    """`pressed`, `opened` and `quits` run on this thread and must return at once."""

    def __init__(self, pressed: Callable[[], None], opened: Callable[[], None], quits: Callable[[], None]):
        self._pressed, self._opened, self._quits = pressed, opened, quits
        self._user, self._shell, self._kernel = _windows()
        self._hwnd: int | None = None
        self._keys: tuple[int, int] | None = None
        self._asked = threading.Lock()
        self._answered = threading.Event()
        self._works = False
        self._shown = False
        self._begun = threading.Event()
        self._thread = threading.Thread(target=self._run, name="desktop-hotkey", daemon=True)
        self._thread.start()
        self._begun.wait(5)

    def use(self, keys: str | None) -> bool:
        """This shortcut from now on, or none. False when another program has it: then there is none."""
        with self._asked:
            self._keys = parse(keys) if keys else None
            if keys and self._keys is None or not self._post(_USE):
                return False
            return self._works

    def show_icon(self, on: bool) -> None:
        with self._asked:
            self._post(_TRAY, int(on))

    def close(self) -> None:
        if self._hwnd:
            self._user.PostMessageW(self._hwnd, _WM_CLOSE, 0, 0)
        self._thread.join(3)

    def _post(self, message: int, value: int = 0) -> bool:
        self._answered.clear()
        return bool(self._hwnd and self._user.PostMessageW(self._hwnd, message, value, 0) and self._answered.wait(3))

    # --- on its own thread ----------------------------------------------------------------------------------------

    def _run(self) -> None:
        user, name = self._user, f"SyamiCalls{id(self)}"
        proc = _PROC(self._message)  # kept for as long as the window lives
        module = self._kernel.GetModuleHandleW(None)
        made = _Class(proc=proc, instance=module, name=name)
        self._restarted = user.RegisterWindowMessageW("TaskbarCreated")  # Explorer started again: its icons are gone
        if user.RegisterClassW(ctypes.byref(made)):
            self._hwnd = user.CreateWindowExW(0, name, "Syami", 0, 0, 0, 0, 0, None, None, module, None)
        self._begun.set()
        if not self._hwnd:
            logger.warning("The shortcut key is not available (%s).", ctypes.get_last_error())
            return
        message = wt.MSG()
        while user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user.DispatchMessageW(ctypes.byref(message))
        self._hwnd = None
        user.UnregisterClassW(name, module)

    def _message(self, hwnd: int, message: int, value: int, more: int) -> int:
        try:
            if message == _WM_HOTKEY:
                self._pressed()
            elif message == _USE:
                self._user.UnregisterHotKey(hwnd, 1)
                self._works = self._keys is not None and bool(self._user.RegisterHotKey(hwnd, 1, self._keys[0] | _NO_REPEAT, self._keys[1]))
                self._answered.set()
            elif message == _TRAY:
                self._icon(hwnd, bool(value))
                self._answered.set()
            elif message == self._restarted and self._shown:
                self._shown = False
                self._icon(hwnd, True)
            elif message == _CLICK and more & 0xFFFF == 0x202:  # left button up
                self._opened()
            elif message == _CLICK and more & 0xFFFF == 0x205:
                self._menu(hwnd)
            elif message == _WM_CLOSE:
                self._user.UnregisterHotKey(hwnd, 1)
                self._icon(hwnd, False)
                self._user.DestroyWindow(hwnd)
            elif message == _WM_DESTROY:
                self._user.PostQuitMessage(0)
            else:
                return self._user.DefWindowProcW(hwnd, message, value, more)
        except Exception as error:  # nothing may be raised into Windows
            logger.error("A call from Windows failed (%s).", type(error).__name__)
        return 0

    def _icon(self, hwnd: int, on: bool) -> None:
        if on == self._shown:
            return
        entry = _Tray(size=ctypes.sizeof(_Tray), hwnd=hwnd, id=1, flags=1 | 2 | 4, message=_CLICK, tip="Syami is ready")
        if on:
            entry.icon = self._user.LoadImageW(None, str(_ICON), 1, self._user.GetSystemMetrics(49), self._user.GetSystemMetrics(50), 0x10)
        self._shown = bool(self._shell.Shell_NotifyIconW(0 if on else 2, ctypes.byref(entry))) and on

    def _menu(self, hwnd: int) -> None:
        user, menu, at = self._user, self._user.CreatePopupMenu(), wt.POINT()
        user.AppendMenuW(menu, 0, _OPEN, "Open Syami")
        user.AppendMenuW(menu, 0, _QUIT, "Quit Syami")
        user.GetCursorPos(ctypes.byref(at))
        user.SetForegroundWindow(hwnd)  # else the menu stays when one clicks elsewhere
        chosen = user.TrackPopupMenu(menu, 0x100 | 0x80, at.x, at.y, 0, hwnd, None)  # returns the choice
        user.DestroyMenu(menu)
        if chosen == _OPEN:
            self._opened()
        elif chosen == _QUIT:
            self._quits()


# --- ready without a window ----------------------------------------------------------------------------------------

def _event_name() -> str:
    from hashlib import sha256

    from syami.infrastructure.runtime.paths import resolve_home

    return "Local\\Syami-" + sha256(os.path.normcase(resolve_home()).encode()).hexdigest()[:24]


class Doorbell:
    """Rung by a Syami that is started while one waits here without a window: this one opens it, at once."""

    def __init__(self, rung: Callable[[], None]):
        self._kernel = ctypes.WinDLL("kernel32")
        self._kernel.CreateEventW.argtypes, self._kernel.CreateEventW.restype = [wt.LPVOID, wt.BOOL, wt.BOOL, wt.LPCWSTR], wt.HANDLE
        self._kernel.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
        self._kernel.SetEvent.argtypes = self._kernel.CloseHandle.argtypes = [wt.HANDLE]
        self._event, self._over = self._kernel.CreateEventW(None, False, False, _event_name()), False
        self._thread = threading.Thread(target=self._wait, args=(rung,), name="desktop-doorbell", daemon=True)
        self._thread.start()

    def _wait(self, rung: Callable[[], None]) -> None:
        self._kernel.WaitForSingleObject(self._event, 0xFFFFFFFF)
        if not self._over:
            rung()

    def close(self) -> None:
        self._over = True
        self._kernel.SetEvent(self._event)
        self._thread.join(3)
        self._kernel.CloseHandle(self._event)


def to_front(process: int) -> None:
    """The window of this program, in front. Windows allows it to the one the user is working with: call it from there."""
    user, found = ctypes.WinDLL("user32"), []
    each = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    user.EnumWindows.argtypes = [each, wt.LPARAM]
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user.IsWindowVisible.argtypes = user.IsIconic.argtypes = user.SetForegroundWindow.argtypes = user.GetWindowTextLengthW.argtypes = [wt.HWND]
    user.ShowWindowAsync.argtypes = [wt.HWND, ctypes.c_int]

    def look(hwnd: int, _: int) -> bool:
        owner = wt.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == process and user.IsWindowVisible(hwnd) and user.GetWindowTextLengthW(hwnd):
            found.append(hwnd)
        return not found

    user.EnumWindows(each(look), 0)
    if found:
        if user.IsIconic(found[0]):
            user.ShowWindowAsync(found[0], 9)  # as it was before it was minimized
        user.SetForegroundWindow(found[0])


def ring() -> bool:
    """Whether a Syami waited without a window. It opens one now."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenEventW.argtypes, kernel.OpenEventW.restype = [wt.DWORD, wt.BOOL, wt.LPCWSTR], wt.HANDLE
    kernel.SetEvent.argtypes = kernel.CloseHandle.argtypes = [wt.HANDLE]
    event = kernel.OpenEventW(2, False, _event_name())  # EVENT_MODIFY_STATE
    if not event:
        return False
    ctypes.windll.user32.AllowSetForegroundWindow(0xFFFFFFFF)  # the window it opens may come to the front
    rung = bool(kernel.SetEvent(event))
    kernel.CloseHandle(event)
    return rung


def start_with_windows(on: bool, key: str = _RUN) -> None:
    """Syami, ready without a window, each time this user signs in. Raises OSError."""
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as run:
        if on:
            quiet = Path(sys.executable).with_name("pythonw.exe")
            winreg.SetValueEx(run, RUN_NAME, 0, winreg.REG_SZ, f'"{quiet if quiet.is_file() else sys.executable}" -m syami.interface.desktop --ready')
        else:
            try:
                winreg.DeleteValue(run, RUN_NAME)
            except FileNotFoundError:
                pass
