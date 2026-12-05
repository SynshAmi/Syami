"""Opening a file with its default application, and showing it in File Explorer (D-077, D-083).

Windows API only, with the resolved path as the only input: `ShellExecuteExW` with the default verb, and
`SHOpenFolderAndSelectItems`. No shell or PowerShell command is generated or run (D-088). The policy of
what may be opened lives in application/open_policy.py; this module only performs the launch.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
import os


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


def _com_init() -> None:
    try:
        ctypes.OleDLL("ole32").CoInitializeEx(None, 0x2 | 0x4)  # apartment-threaded, no OLE1 DDE
    except OSError:
        pass


class WindowsLauncher:
    def open(self, path: str) -> None:
        """Open `path` with its registered default application (the default verb). Raises LaunchError."""
        _com_init()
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
            error = ctypes.get_last_error()
            if error == 1155:  # ERROR_NO_ASSOCIATION
                raise LaunchError(error, "no application is set to open this type of file")
            raise LaunchError(error, ctypes.FormatError(error).strip())

    def show_in_explorer(self, path: str) -> None:
        """Open the containing folder in File Explorer with the item selected. Raises LaunchError."""
        _com_init()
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
