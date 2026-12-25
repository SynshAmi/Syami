"""Opening a file with its default application, and showing it in File Explorer (D-077, D-083).

Windows API only, with the resolved path as the only input: `ShellExecuteExW` with the default verb, and
`SHOpenFolderAndSelectItems`. No shell or PowerShell command is generated or run (D-088). The policy of
what may be opened lives in application/open_policy.py; this module only performs the launch.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
import os
from pathlib import Path
import subprocess
import sys


class LaunchError(OSError):
    pass


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.ULONG), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD), ("hIcon", wt.HANDLE),
                ("hProcess", wt.HANDLE)]


SEE_MASK_NOASYNC = 0x00000100
SEE_MASK_FLAG_NO_UI = 0x00000400
SW_SHOWNORMAL = 1
MOUSEEVENTF_MOVE = 0x0001
ASFW_ANY = 0xFFFFFFFF


def _com_init() -> None:
    try:
        ctypes.OleDLL("ole32").CoInitializeEx(None, 0x2 | 0x4)  # apartment-threaded, no OLE1 DDE
    except OSError:
        pass


def _let_it_come_forward() -> None:
    """Let the program about to open the file bring its window to the front.

    Windows allows that only to the program that had the last input, and Syami's process never has it: the user clicks
    in a window of Edge or of the terminal. File Explorer then opened behind it, only flashing in the taskbar. A mouse
    movement of nothing at all counts as input from this process, which may then pass the right on. If Windows refuses,
    the file still opens, as before."""
    user32 = ctypes.WinDLL("user32")
    user32.mouse_event.argtypes = [wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, ctypes.c_size_t]
    user32.mouse_event.restype = None
    user32.mouse_event(MOUSEEVENTF_MOVE, 0, 0, 0, 0)
    user32.AllowSetForegroundWindow(wt.DWORD(ASFW_ANY))


def _raise(error: int) -> None:
    if error == 1155:  # ERROR_NO_ASSOCIATION
        raise LaunchError(error, "no application is set to open this type of file")
    raise LaunchError(error, ctypes.FormatError(error).strip())


def _without_console() -> str | None:
    """The Python that has no console window, when this process has one; else None."""
    quiet = Path(sys.executable).with_name("pythonw.exe")
    return str(quiet) if ctypes.WinDLL("kernel32").GetConsoleCP() and quiet.is_file() else None


class WindowsLauncher:
    def open(self, path: str) -> None:
        """Open `path` with its registered default application (the default verb), in front. Raises LaunchError.

        Programs built on Electron (VS Code, for one) attach themselves to the console of the process that started them
        and write their log there: for a file opened from the terminal, that was Syami's own. So a short-lived helper
        that has no console opens it, and there is nothing to attach to."""
        quiet = _without_console()
        if quiet is None:
            return self._open(path)
        done = subprocess.run([quiet, "-I", "-S", os.path.abspath(__file__), path], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if done:
            _raise(done)

    def _open(self, path: str) -> None:
        _com_init()
        _let_it_come_forward()
        info = _SHELLEXECUTEINFOW()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = SEE_MASK_NOASYNC | SEE_MASK_FLAG_NO_UI
        info.lpVerb = None  # the default verb
        info.lpFile = path
        info.lpParameters = None
        info.lpDirectory = os.path.dirname(path)
        info.nShow = SW_SHOWNORMAL
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
        shell32.ShellExecuteExW.restype = wt.BOOL
        if not shell32.ShellExecuteExW(ctypes.byref(info)):
            _raise(ctypes.get_last_error())

    def show_in_explorer(self, path: str) -> None:
        """Open the containing folder in File Explorer with the item selected, in front. Raises LaunchError."""
        _com_init()
        _let_it_come_forward()
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ILCreateFromPathW.argtypes = [wt.LPCWSTR]
        shell32.ILCreateFromPathW.restype = ctypes.c_void_p
        shell32.ILFree.argtypes = [ctypes.c_void_p]
        shell32.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, wt.UINT, ctypes.c_void_p, wt.DWORD]
        shell32.SHOpenFolderAndSelectItems.restype = ctypes.HRESULT
        pidl = shell32.ILCreateFromPathW(path)
        if not pidl:
            raise LaunchError(2, "the item could not be found")
        try:
            shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
        except OSError as error:
            raise LaunchError(getattr(error, "winerror", 0) or 0, "File Explorer could not be opened") from error
        finally:
            shell32.ILFree(pidl)


if __name__ == "__main__":  # the helper of `WindowsLauncher.open`
    try:
        WindowsLauncher()._open(sys.argv[1])
    except LaunchError as error:
        sys.exit(error.errno or 1)
