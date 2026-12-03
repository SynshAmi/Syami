"""M1 spike (disposable, not product code): Windows shell file operations through ctypes.

- `recycle(path)`: IFileOperation delete with FOFX_RECYCLEONDELETE and a progress sink that
  *aborts* any item the shell reports it would not recycle (PreDeleteItem without
  TSF_DELETE_RECYCLE_IF_POSSIBLE). Returns what happened and the Recycle Bin item path.
- `shfileop_delete_allowundo(path)`: the common SHFileOperationW(FO_DELETE, FOF_ALLOWUNDO |
  FOF_NOCONFIRMATION | ...) call, used only to demonstrate its failure mode on disposable files.
- Recycle Bin helpers: the current user's bin folder, `$I` metadata parsing.

Standard library only (ctypes). Windows 8+.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import struct
from ctypes import POINTER, WINFUNCTYPE, byref, c_long, c_ulong, c_void_p, c_wchar_p
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

ole32 = ctypes.OleDLL("ole32")
shell32 = ctypes.OleDLL("shell32")
shell32_raw = ctypes.WinDLL("shell32")
advapi32 = ctypes.WinDLL("advapi32")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

S_OK = 0
E_NOINTERFACE = -2147467262  # 0x80004002
E_ABORT = -2147467260  # 0x80004004
COPYENGINE_E_USER_CANCELLED = -2144927744  # 0x80270000

# Operation flags
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOCONFIRMMKDIR = 0x0200
FOF_NOERRORUI = 0x0400
FOFX_RECYCLEONDELETE = 0x00080000
FOFX_EARLYFAILURE = 0x00100000
# Sink flags (TRANSFER_SOURCE_FLAGS)
TSF_DELETE_RECYCLE_IF_POSSIBLE = 0x0080

SIGDN_FILESYSPATH = -2147123200  # 0x80058000
SIGDN_DESKTOPABSOLUTEPARSING = -2147319808  # 0x80028000


class GUID(ctypes.Structure):
    _fields_ = [("Data1", c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]

    @classmethod
    def from_string(cls, text: str) -> "GUID":
        guid = cls()
        ole32.CLSIDFromString(c_wchar_p(text), byref(guid))
        return guid

    def __eq__(self, other) -> bool:  # noqa: D105
        return bytes(self) == bytes(other)


CLSID_FileOperation = GUID.from_string("{3ad05575-8857-4850-9277-11b85bdb8e09}")
IID_IFileOperation = GUID.from_string("{947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8}")
IID_IFileOperationProgressSink = GUID.from_string("{04b0f1a7-9490-44bc-96e1-4296a31252e2}")
IID_IShellItem = GUID.from_string("{43826d1e-e718-42ee-bc55-a1e261c37bfe}")
IID_IUnknown = GUID.from_string("{00000000-0000-0000-C000-000000000046}")


def _method(ptr: int, index: int, *argtypes):
    vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p)))[0]
    return WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(vtbl[index])


def _release(ptr: int | None) -> None:
    if ptr:
        vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p)))[0]
        WINFUNCTYPE(c_ulong, c_void_p)(vtbl[2])(ptr)


def com_init() -> None:
    try:
        ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    except OSError:
        pass  # already initialised on this thread


def shell_item(path: str) -> int:
    out = c_void_p()
    shell32.SHCreateItemFromParsingName(c_wchar_p(path), None, byref(IID_IShellItem), byref(out))
    if not out.value:
        raise OSError(f"no shell item for {path!r}")
    return out.value


def item_name(item: int, sigdn: int = SIGDN_FILESYSPATH) -> str | None:
    if not item:
        return None
    out = c_wchar_p()
    try:
        _method(item, 5, c_long, POINTER(c_wchar_p))(item, sigdn, byref(out))
    except OSError:
        return None
    text = out.value
    ole32.CoTaskMemFree(out)
    return text


# --------------------------------------------------------------------------- progress sink
@dataclass
class SinkLog:
    policy_refuse_permanent: bool = True
    pre_delete: list[tuple[str | None, int, bool]] = field(default_factory=list)  # path, flags, allowed
    post_delete: list[tuple[str | None, int, str | None]] = field(default_factory=list)  # path, hr, bin item
    finish_hr: int | None = None


_P = c_void_p
_SINK_PROTOS = [
    WINFUNCTYPE(c_long, _P, POINTER(GUID), POINTER(c_void_p)),  # 0 QueryInterface
    WINFUNCTYPE(c_ulong, _P),  # 1 AddRef
    WINFUNCTYPE(c_ulong, _P),  # 2 Release
    WINFUNCTYPE(c_long, _P),  # 3 StartOperations
    WINFUNCTYPE(c_long, _P, c_long),  # 4 FinishOperations
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p),  # 5 PreRenameItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p, c_long, _P),  # 6 PostRenameItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p),  # 7 PreMoveItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p, c_long, _P),  # 8 PostMoveItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p),  # 9 PreCopyItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p, c_long, _P),  # 10 PostCopyItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P),  # 11 PreDeleteItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_long, _P),  # 12 PostDeleteItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p),  # 13 PreNewItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p, c_wchar_p, wt.DWORD, c_long, _P),  # 14 PostNewItem
    WINFUNCTYPE(c_long, _P, ctypes.c_uint, ctypes.c_uint),  # 15 UpdateProgress
    WINFUNCTYPE(c_long, _P),  # 16 ResetTimer
    WINFUNCTYPE(c_long, _P),  # 17 PauseTimer
    WINFUNCTYPE(c_long, _P),  # 18 ResumeTimer
]


class _SinkObject(ctypes.Structure):
    _fields_ = [("lpVtbl", POINTER(c_void_p * len(_SINK_PROTOS)))]


class ProgressSink:
    """A minimal COM IFileOperationProgressSink implemented with ctypes."""

    def __init__(self, log: SinkLog):
        self.log = log

        def query_interface(this, riid, ppv):
            if riid[0] == IID_IUnknown or riid[0] == IID_IFileOperationProgressSink:
                ppv[0] = this
                return S_OK
            ppv[0] = None
            return E_NOINTERFACE

        def pre_delete(this, flags, item):
            will_recycle = bool(flags & TSF_DELETE_RECYCLE_IF_POSSIBLE)
            allowed = will_recycle or not self.log.policy_refuse_permanent
            self.log.pre_delete.append((item_name(item), flags, allowed))
            return S_OK if allowed else E_ABORT

        def post_delete(this, flags, item, hr, created):
            created_name = item_name(created) or item_name(created, SIGDN_DESKTOPABSOLUTEPARSING)
            self.log.post_delete.append((item_name(item), hr & 0xFFFFFFFF, created_name))
            return S_OK

        def finish(this, hr):
            self.log.finish_hr = hr & 0xFFFFFFFF
            return S_OK

        ok = lambda *a: S_OK  # noqa: E731
        impl = [query_interface, lambda this: 1, lambda this: 1, ok, finish, ok, ok, ok, ok, ok, ok,
                pre_delete, post_delete, ok, ok, ok, ok, ok, ok]
        self._callbacks = [proto(fn) for proto, fn in zip(_SINK_PROTOS, impl)]
        self._vtbl = (c_void_p * len(_SINK_PROTOS))(*[ctypes.cast(cb, c_void_p) for cb in self._callbacks])
        self._obj = _SinkObject(ctypes.pointer(self._vtbl))

    @property
    def pointer(self) -> int:
        return ctypes.addressof(self._obj)


# --------------------------------------------------------------------------- operations
@dataclass
class RecycleResult:
    path: str
    performed_hr: int | None
    aborted: bool
    log: SinkLog
    exists_after: bool

    @property
    def bin_item(self) -> str | None:
        for _, hr, created in self.log.post_delete:
            if not (hr & 0x80000000) and created:  # SUCCEEDED(hr); success codes such as 0x00270008 occur
                return created
        return None


def recycle(path: str, refuse_permanent: bool = True, extra_flags: int = 0) -> RecycleResult:
    """Send one file or folder to the Recycle Bin. With refuse_permanent, items the shell says it
    will not recycle are aborted. NOT sufficient on its own: an item larger than the bin's capacity
    is announced as recyclable and then permanently deleted (M1 round 2, X13); see query_bin()."""
    com_init()
    op_ref = c_void_p()
    ole32.CoCreateInstance(byref(CLSID_FileOperation), None, 0x17, byref(IID_IFileOperation), byref(op_ref))
    if not op_ref.value:
        raise OSError("CoCreateInstance returned no IFileOperation")
    op: int = op_ref.value
    item = None
    log = SinkLog(policy_refuse_permanent=refuse_permanent)
    sink = ProgressSink(log)
    try:
        cookie = wt.DWORD()
        _method(op, 3, c_void_p, POINTER(wt.DWORD))(op, sink.pointer, byref(cookie))  # Advise
        flags = (FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
                 | FOFX_RECYCLEONDELETE | FOFX_EARLYFAILURE | extra_flags)
        _method(op, 5, wt.DWORD)(op, flags)  # SetOperationFlags
        item = shell_item(path)
        _method(op, 18, c_void_p, c_void_p)(op, item, None)  # DeleteItem
        hr = 0
        try:
            _method(op, 21)(op)  # PerformOperations
        except OSError as exc:
            hr = (exc.winerror if exc.winerror is not None else -1) & 0xFFFFFFFF
        aborted = wt.BOOL()
        _method(op, 22, POINTER(wt.BOOL))(op, byref(aborted))  # GetAnyOperationsAborted
        _method(op, 4, wt.DWORD)(op, cookie)  # Unadvise
        return RecycleResult(path, hr, bool(aborted.value), log, os.path.lexists(path))
    finally:
        _release(item)
        _release(op)


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("wFunc", ctypes.c_uint), ("pFrom", c_wchar_p), ("pTo", c_wchar_p),
                ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wt.BOOL),
                ("hNameMappings", c_void_p), ("lpszProgressTitle", c_wchar_p)]


def shfileop_delete_allowundo(path: str) -> int:
    """The widespread 'send to Recycle Bin' call (as used by many libraries). Returns its result code."""
    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = path + "\0"  # double-NUL terminated
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    return shell32_raw.SHFileOperationW(byref(op))


class SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def query_bin(root: str) -> tuple[int, int]:
    """Documented SHQueryRecycleBinW: (bytes, items) currently in the Recycle Bin of a drive root."""
    info = SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    shell32_raw.SHQueryRecycleBinW.argtypes = [c_wchar_p, POINTER(SHQUERYRBINFO)]
    hr = shell32_raw.SHQueryRecycleBinW(root, byref(info))
    if hr:
        raise OSError(f"SHQueryRecycleBinW 0x{hr & 0xFFFFFFFF:08x}")
    return info.i64Size, info.i64NumItems


def bin_settings(volume_guid: str) -> dict:
    """Per-volume bin settings Explorer keeps in HKCU (undocumented location; created lazily):
    MaxCapacity in MB, NukeOnDelete (1 = 'don't move files to the Recycle Bin')."""
    import winreg
    out: dict = {}
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{volume_guid}")
    except OSError:
        return out
    for name in ("MaxCapacity", "NukeOnDelete"):
        try:
            out[name] = int(winreg.QueryValueEx(key, name)[0])
        except OSError:
            pass
    return out


FOF_WANTNUKEWARNING = 0x4000


# --------------------------------------------------------------------------- Recycle Bin internals
_SID: list[str] = []


def current_user_sid() -> str:
    if not _SID:
        import subprocess
        out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True)
        _SID.append(out.stdout.strip().split(",")[-1].strip('"'))
    return _SID[0]


def bin_folder(drive: str = "C:") -> str:
    return os.path.join(drive + "\\", "$Recycle.Bin", current_user_sid())


@dataclass
class BinEntry:
    info_path: str  # $I file
    data_path: str  # $R file or folder
    original_path: str
    size: int
    deleted_at: datetime


def parse_info_file(info_path: str) -> BinEntry:
    """Parse a $I file (format version 2, Windows 10+; version 1 on older systems)."""
    with open(info_path, "rb") as handle:
        raw = handle.read()
    version, size, filetime = struct.unpack_from("<qqq", raw, 0)
    if version == 2:
        (length,) = struct.unpack_from("<i", raw, 24)
        original = raw[28:28 + 2 * length].decode("utf-16-le").rstrip("\0")
    else:
        original = raw[24:24 + 520].decode("utf-16-le").split("\0", 1)[0]
    deleted = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=filetime / 10)
    folder, name = os.path.split(info_path)
    return BinEntry(info_path, os.path.join(folder, "$R" + name[2:]), original, size, deleted)


def normalise(path: str) -> str:
    """Comparable form of a path: no long-path prefix, case-folded."""
    prefix = "\\\\?\\"
    return os.path.normcase(path[len(prefix):] if path.startswith(prefix) else path)


def list_bin(drive: str = "C:") -> list[BinEntry]:
    folder = bin_folder(drive)
    entries = []
    for name in os.listdir(folder):
        if name.startswith("$I"):
            try:
                entries.append(parse_info_file(os.path.join(folder, name)))
            except (OSError, struct.error, UnicodeDecodeError):
                continue
    return entries


MOVEFILE_WRITE_THROUGH = 0x8


def move_no_replace(source: str, destination: str) -> int:
    """MoveFileExW without MOVEFILE_REPLACE_EXISTING: fails if the destination exists. Returns 0 or a Win32 error."""
    ok = kernel32.MoveFileExW(c_wchar_p(source), c_wchar_p(destination), MOVEFILE_WRITE_THROUGH)
    return 0 if ok else ctypes.get_last_error()


def restore_by_move(entry: BinEntry) -> int:
    """Restore a bin item by moving its $R data back (no replace), then removing its $I record."""
    error = move_no_replace(entry.data_path, entry.original_path)
    if error == 0:
        os.remove(entry.info_path)
    return error
