"""Windows' own window for choosing several folders at once (IFileOpenDialog, through ctypes: no new dependency). Tk's folder window,
used before, returns one only; `folder_picker` still falls back to it when this one can't be opened."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
import uuid

_CANCELLED = -2147023673  # HRESULT_FROM_WIN32(ERROR_CANCELLED)
_PICK_FOLDERS, _REAL_FOLDERS, _MUST_EXIST, _SEVERAL, _NOT_RECENT = 0x20, 0x40, 0x800, 0x200, 0x2000000
_FILE_PATH = 0x80058000  # SIGDN_FILESYSPATH
# Places in the methods of each object: IUnknown has 0-2, IModalWindow.Show 3, then IFileDialog's own, then IFileOpenDialog's
_RELEASE, _SHOW, _SET_OPTIONS, _GET_OPTIONS, _SET_FOLDER, _SET_TITLE, _RESULTS = 2, 3, 9, 10, 12, 17, 27
_COUNT, _ITEM_AT, _NAME = 7, 8, 5


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_byte * 16)]

    def __init__(self, text: str):
        super().__init__((ctypes.c_byte * 16)(*uuid.UUID(text).bytes_le))


_DIALOG, _OPEN_DIALOG = _Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7"), _Guid("D57C7288-D4AD-4768-BE02-9D969532D960")
_ITEM = _Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE")


def _do(thing: ctypes.c_void_p, place: int, *args, types: tuple = ()) -> int:
    methods = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(methods[place])(thing, *args)


def _checked(result: int) -> None:
    if result < 0:
        raise OSError(f"The folder window failed (0x{result & 0xffffffff:08X}).")


def choose_folders(title: str, initial: str | None = None, *, show: bool = True) -> list[str]:
    """The folders chosen, [] when cancelled. OSError when Windows can't show the window. `show=False` prepares everything and
    asks nothing: for tests."""
    found: list[str] = []
    failed: list[BaseException] = []

    def work() -> None:  # a thread of its own: the window needs an apartment, whatever the caller's thread is set to
        try:
            found.extend(_choose(title, initial, show))
        except BaseException as error:
            failed.append(error)
    thread = threading.Thread(target=work, name="folder-window")
    thread.start()
    thread.join()
    if failed:
        raise failed[0] if isinstance(failed[0], OSError) else OSError(str(failed[0]))
    return found


def _choose(title: str, initial: str | None, show: bool) -> list[str]:
    ole, shell = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32")
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _checked(ole.CoInitializeEx(None, 0x2 | 0x4))  # apartment-threaded, no OLE1
    dialog, chosen = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        _checked(ole.CoCreateInstance(ctypes.byref(_DIALOG), None, 1, ctypes.byref(_OPEN_DIALOG), ctypes.byref(dialog)))
        options = wintypes.DWORD()
        _checked(_do(dialog, _GET_OPTIONS, ctypes.byref(options), types=(ctypes.POINTER(wintypes.DWORD),)))
        wanted = options.value | _PICK_FOLDERS | _REAL_FOLDERS | _MUST_EXIST | _SEVERAL | _NOT_RECENT
        _checked(_do(dialog, _SET_OPTIONS, wanted, types=(wintypes.DWORD,)))
        _checked(_do(dialog, _SET_TITLE, title, types=(wintypes.LPCWSTR,)))
        if initial:
            start = ctypes.c_void_p()
            if shell.SHCreateItemFromParsingName(wintypes.LPCWSTR(initial), None, ctypes.byref(_ITEM), ctypes.byref(start)) >= 0:
                _do(dialog, _SET_FOLDER, start, types=(ctypes.c_void_p,))
                _do(start, _RELEASE)
        if not show:
            return []
        # over the window in front, which is Syami's: the click that opened this was in it
        front = ctypes.WinDLL("user32").GetForegroundWindow
        front.restype = wintypes.HWND
        result = _do(dialog, _SHOW, front(), types=(wintypes.HWND,))
        if result == _CANCELLED:
            return []
        _checked(result)
        _checked(_do(dialog, _RESULTS, ctypes.byref(chosen), types=(ctypes.POINTER(ctypes.c_void_p),)))
        count = wintypes.DWORD()
        _checked(_do(chosen, _COUNT, ctypes.byref(count), types=(ctypes.POINTER(wintypes.DWORD),)))
        paths = []
        for number in range(count.value):
            item, name = ctypes.c_void_p(), ctypes.c_void_p()
            _checked(_do(chosen, _ITEM_AT, number, ctypes.byref(item), types=(wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))))
            if _do(item, _NAME, _FILE_PATH, ctypes.byref(name), types=(wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p))) >= 0:
                paths.append(ctypes.wstring_at(name.value))
                ole.CoTaskMemFree(name)
            _do(item, _RELEASE)
        return paths
    finally:
        for thing in (chosen, dialog):
            if thing:
                _do(thing, _RELEASE)
        ole.CoUninitialize()


__all__ = ["choose_folders"]
