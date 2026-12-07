"""The Windows Recycle Bin for the task engine (ASSISTANT_TASKS_MODELS §10.4, §11.2; D-071, D-087).

Ported from the M1 spike (`spikes/m1/fsops/winshell.py`), which E19 rounds 1–2 measured:
- `recycle()`: `IFileOperation` with `FOFX_RECYCLEONDELETE` and a progress sink that **aborts** every item
  the shell does not mark as recyclable (stops the no-bin case). One item per call.
- `check()`: the pre-check the sink cannot replace (an item over the bin's capacity is announced as
  recyclable and then deleted permanently; a full bin makes Windows purge its oldest items): drive type,
  file system (NTFS only), "don't use the bin" settings and policies, the bin's capacity and current size
  with the safety margin P-013.
  Anything that cannot be read means **refuse** (fail safe).
- the post-check (T10): the shell must report a bin item, the path must be gone, and the bin must have
  grown by exactly one item and by the item's size; a path gone without a bin item is a permanent deletion
  by Windows.
- `restore()`: undo by a validated no-replace move of the `$R` item, then removal of its `$I` record,
  only when the `$I` record parses, names the journaled original path and the item still matches its
  digest. The shell's own "restore" verb is not used (it left orphaned records in testing).

Never: emptying the bin, deleting bin items to make room, `SHFileOperationW`.
"""
from __future__ import annotations

import ctypes
from ctypes import POINTER, WINFUNCTYPE, byref, c_long, c_ulong, c_void_p, c_wchar_p
from ctypes import wintypes as wt
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import os
import struct

from syami.domain.tasks import RecycleCheck
from syami.infrastructure.filesystem import operations as fsops

logger = logging.getLogger(__name__)

# D-087 / P-013: the room the bin must keep after a recycle, max(5 % of capacity, 50 MiB). Validated by E19
# (2026-12-06, D-106) on one NTFS fixed volume with the default bin size: no eviction, no permanent deletion and
# zero accounting error at P-013, 10 MB, 1 MB and 0 margins (3 repetitions each, empty and half-full bin).
# Supported scope: NTFS fixed drives only (`check` refuses everything else).
MARGIN_FRACTION = 0.05
MARGIN_MIN_BYTES = 50 * 1024 * 1024
SUPPORTED_FILE_SYSTEMS = ("NTFS",)
# Post-check (T10): the bin must grow by exactly one item and by the item's size. E19 measured a byte delta equal
# to the logical size (error 0); the tolerance only absorbs folder bookkeeping. Anything larger, e.g. an older item
# purged in the same moment, stops the task.
SIZE_TOLERANCE = 1024 * 1024

S_OK = 0
E_NOINTERFACE = -2147467262
E_ABORT = -2147467260
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400
FOFX_RECYCLEONDELETE = 0x00080000
FOFX_EARLYFAILURE = 0x00100000
TSF_DELETE_RECYCLE_IF_POSSIBLE = 0x0080
SIGDN_FILESYSPATH = -2147123200
SIGDN_DESKTOPABSOLUTEPARSING = -2147319808


class RecycleBinError(OSError):
    pass


# --- COM plumbing (Windows only) -------------------------------------------------------------------

class GUID(ctypes.Structure):
    _fields_ = [("Data1", c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]

    def __eq__(self, other) -> bool:
        return bytes(self) == bytes(other)


def _guid(text: str) -> GUID:
    guid = GUID()
    ctypes.OleDLL("ole32").CLSIDFromString(c_wchar_p(text), byref(guid))
    return guid


def _method(ptr: int, index: int, *argtypes):
    vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p)))[0]
    return WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(vtbl[index])


def _release(ptr: int | None) -> None:
    if ptr:
        vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p)))[0]
        WINFUNCTYPE(c_ulong, c_void_p)(vtbl[2])(ptr)


def _com_init() -> None:
    try:
        ctypes.OleDLL("ole32").CoInitializeEx(None, 0x2)  # apartment-threaded, per thread
    except OSError:
        pass  # already initialised on this thread


def _item_name(item: int, sigdn: int = SIGDN_FILESYSPATH) -> str | None:
    if not item:
        return None
    out = c_wchar_p()
    try:
        _method(item, 5, c_long, POINTER(c_wchar_p))(item, sigdn, byref(out))
    except OSError:
        return None
    text = out.value
    ctypes.OleDLL("ole32").CoTaskMemFree(out)
    return text


@dataclass
class _SinkLog:
    pre_delete: list[tuple[str | None, int, bool]] = field(default_factory=list)
    post_delete: list[tuple[str | None, int, str | None]] = field(default_factory=list)


_P = c_void_p
_SINK_PROTOS = [
    WINFUNCTYPE(c_long, _P, POINTER(GUID), POINTER(c_void_p)),  # QueryInterface
    WINFUNCTYPE(c_ulong, _P), WINFUNCTYPE(c_ulong, _P),  # AddRef, Release
    WINFUNCTYPE(c_long, _P), WINFUNCTYPE(c_long, _P, c_long),  # StartOperations, FinishOperations
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p),  # PreRenameItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p, c_long, _P),  # PostRenameItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p),  # PreMoveItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p, c_long, _P),  # PostMoveItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p),  # PreCopyItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, _P, c_wchar_p, c_long, _P),  # PostCopyItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P),  # PreDeleteItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_long, _P),  # PostDeleteItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p),  # PreNewItem
    WINFUNCTYPE(c_long, _P, wt.DWORD, _P, c_wchar_p, c_wchar_p, wt.DWORD, c_long, _P),  # PostNewItem
    WINFUNCTYPE(c_long, _P, ctypes.c_uint, ctypes.c_uint),  # UpdateProgress
    WINFUNCTYPE(c_long, _P), WINFUNCTYPE(c_long, _P), WINFUNCTYPE(c_long, _P),  # timers
]


class _SinkObject(ctypes.Structure):
    _fields_ = [("lpVtbl", POINTER(c_void_p * len(_SINK_PROTOS)))]


class _RefusingSink:
    """IFileOperationProgressSink that aborts any item the shell would not recycle."""

    def __init__(self, log: _SinkLog, iid_sink: GUID, iid_unknown: GUID):
        self.log = log

        def query_interface(this, riid, ppv):
            if riid[0] == iid_unknown or riid[0] == iid_sink:
                ppv[0] = this
                return S_OK
            ppv[0] = None
            return E_NOINTERFACE

        def pre_delete(this, flags, item):
            allowed = bool(flags & TSF_DELETE_RECYCLE_IF_POSSIBLE)
            self.log.pre_delete.append((_item_name(item), flags, allowed))
            return S_OK if allowed else E_ABORT

        def post_delete(this, flags, item, hr, created):
            created_name = _item_name(created) or _item_name(created, SIGDN_DESKTOPABSOLUTEPARSING)
            self.log.post_delete.append((_item_name(item), hr & 0xFFFFFFFF, created_name))
            return S_OK

        def ok(*_args):
            return S_OK

        impl = [query_interface, lambda this: 1, lambda this: 1, ok, ok, ok, ok, ok, ok, ok, ok,
                pre_delete, post_delete, ok, ok, ok, ok, ok, ok]
        self._callbacks = [proto(fn) for proto, fn in zip(_SINK_PROTOS, impl)]
        self._vtbl = (c_void_p * len(_SINK_PROTOS))(*[ctypes.cast(cb, c_void_p) for cb in self._callbacks])
        self._obj = _SinkObject(ctypes.pointer(self._vtbl))

    @property
    def pointer(self) -> int:
        return ctypes.addressof(self._obj)


class _SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


def query_bin(path: str) -> tuple[int, int]:
    """SHQueryRecycleBinW (documented): (bytes, items) in the current user's bin for the drive of `path`."""
    info = _SHQUERYRBINFO()
    info.cbSize = ctypes.sizeof(info)
    shell32 = ctypes.WinDLL("shell32")
    shell32.SHQueryRecycleBinW.argtypes = [c_wchar_p, POINTER(_SHQUERYRBINFO)]
    shell32.SHQueryRecycleBinW.restype = c_long
    hr = shell32.SHQueryRecycleBinW(fsops.volume_root(path), byref(info))
    if hr:
        raise RecycleBinError(f"SHQueryRecycleBinW failed (0x{hr & 0xFFFFFFFF:08x})")
    return int(info.i64Size), int(info.i64NumItems)


# --- settings ----------------------------------------------------------------------------------------

def _registry_value(root, key: str, name: str) -> int | None:
    import winreg

    try:
        with winreg.OpenKey(root, key) as handle:
            return int(winreg.QueryValueEx(handle, name)[0])
    except (OSError, ValueError):
        return None


@dataclass(frozen=True)
class BinSettings:
    capacity: int | None  # bytes; None when it cannot be read
    disabled: bool  # "don't move files to the Recycle Bin" (per drive) or a policy forbidding the bin
    source: str  # where the capacity came from


def bin_settings(path: str) -> BinSettings:
    """The current user's bin settings for the drive of `path`. Group Policy overrides the per-volume
    values (M1 findings §12.1). The per-volume key is an undocumented location: if it cannot be read,
    `capacity` is None and the caller refuses."""
    import winreg

    policies = r"Software\Microsoft\Windows\CurrentVersion\Policies\Explorer"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        if _registry_value(root, policies, "NoRecycleFiles") == 1:
            return BinSettings(None, True, "policy")
    disabled = False
    guid = fsops.volume_guid(path)
    capacity = None
    source = "unreadable"
    if guid:
        key = rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{guid}"
        disabled = _registry_value(winreg.HKEY_CURRENT_USER, key, "NukeOnDelete") == 1
        megabytes = _registry_value(winreg.HKEY_CURRENT_USER, key, "MaxCapacity")
        if megabytes is not None and megabytes > 0:
            capacity, source = megabytes * 1024 * 1024, "volume setting"
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        percent = _registry_value(root, policies, "RecycleBinSize")
        if percent is not None and 0 < percent <= 100:
            capacity, source = fsops.volume_size(path) * percent // 100, "policy"
            break
    return BinSettings(capacity, disabled, source)


def margin_for(capacity: int) -> int:
    return max(int(capacity * MARGIN_FRACTION), MARGIN_MIN_BYTES)


def bin_changed_unexpectedly(before: tuple[int, int], after: tuple[int, int], expected_size: int | None) -> bool:
    """The post-check (T10) on SHQueryRecycleBinW (bytes, items) before and after one recycle: anything but
    exactly one more item and a byte growth within SIZE_TOLERANCE of the item's size is unexpected. An unknown
    item size cannot be verified, so it counts as unexpected (fail safe)."""
    if after[1] - before[1] != 1 or expected_size is None:
        return True
    return abs((after[0] - before[0]) - expected_size) > SIZE_TOLERANCE


def _logical_size(path: str) -> int | None:
    """The item's size as the bin accounts it: a file's length, or the total of a folder's files."""
    try:
        if os.path.isdir(path) and not fsops.is_reparse_point(path):
            return fsops.tree_summary(path).size
        return os.lstat(path).st_size
    except OSError:
        return None


# --- the current user's bin folder and $I records --------------------------------------------------------

_SID: list[str] = []


def _token_api():
    """advapi32 and kernel32 with full signatures for the token calls. Without argtypes, ctypes passes Python
    ints as 32-bit C ints: the current-process pseudo-handle (-1, i.e. 0xFFFFFFFFFFFFFFFF as a 64-bit HANDLE)
    then fails with OverflowError, and handles or pointers could be truncated."""
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wt.HANDLE
    advapi32.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, POINTER(wt.HANDLE)]
    advapi32.OpenProcessToken.restype = wt.BOOL
    advapi32.GetTokenInformation.argtypes = [wt.HANDLE, ctypes.c_int, c_void_p, wt.DWORD, POINTER(wt.DWORD)]
    advapi32.GetTokenInformation.restype = wt.BOOL
    advapi32.ConvertSidToStringSidW.argtypes = [c_void_p, POINTER(c_wchar_p)]
    advapi32.ConvertSidToStringSidW.restype = wt.BOOL
    kernel32.LocalFree.argtypes = [c_void_p]
    kernel32.LocalFree.restype = c_void_p
    kernel32.CloseHandle.argtypes = [wt.HANDLE]
    kernel32.CloseHandle.restype = wt.BOOL
    return advapi32, kernel32


def current_user_sid() -> str:
    if _SID:
        return _SID[0]
    advapi32, kernel32 = _token_api()
    token = wt.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, byref(token)):  # TOKEN_QUERY
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = wt.DWORD()
        advapi32.GetTokenInformation(token, 1, None, 0, byref(size))  # TokenUser
        buffer = ctypes.create_string_buffer(size.value)
        if not advapi32.GetTokenInformation(token, 1, buffer, size, byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid_pointer = ctypes.cast(buffer, POINTER(c_void_p))[0]
        text = c_wchar_p()
        if not advapi32.ConvertSidToStringSidW(sid_pointer, byref(text)):
            raise ctypes.WinError(ctypes.get_last_error())
        _SID.append(text.value or "")
        kernel32.LocalFree(text)
    finally:
        kernel32.CloseHandle(token)
    return _SID[0]


def bin_folder(path: str) -> str:
    return os.path.join(fsops.volume_root(path), "$Recycle.Bin", current_user_sid())


@dataclass(frozen=True)
class BinEntry:
    info_path: str  # $I record
    data_path: str  # $R item
    original_path: str
    size: int
    deleted_at: datetime


def parse_info_file(info_path: str) -> BinEntry:
    """A `$I` record (version 2 on Windows 10+, version 1 before). Raises on anything unexpected."""
    with open(info_path, "rb") as handle:
        raw = handle.read()
    version, size, filetime = struct.unpack_from("<qqq", raw, 0)
    if version == 2:
        (length,) = struct.unpack_from("<i", raw, 24)
        if length <= 0 or 28 + 2 * length > len(raw):
            raise ValueError("malformed $I record")
        original = raw[28:28 + 2 * length].decode("utf-16-le").rstrip("\0")
    elif version == 1:
        original = raw[24:24 + 520].decode("utf-16-le").split("\0", 1)[0]
    else:
        raise ValueError(f"unknown $I version {version}")
    deleted = datetime(1601, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=filetime / 10)
    folder, name = os.path.split(info_path)
    return BinEntry(info_path, os.path.join(folder, "$R" + name[2:]), original, size, deleted)


def comparable(path: str) -> str:
    prefix = "\\\\?\\"
    return os.path.normcase(os.path.normpath(path[len(prefix):] if path.startswith(prefix) else path))


def info_path_for(data_path: str) -> str:
    folder, name = os.path.split(data_path)
    return os.path.join(folder, "$I" + name[2:])


# --- the adapter the task engine uses -------------------------------------------------------------------

@dataclass(frozen=True)
class RecycleOutcome:
    bin_item: str | None  # the $R item Windows reported
    gone: bool  # the source path no longer exists
    detail: str = ""
    bin_changed_unexpectedly: bool = False  # the bin did not grow by exactly this one item and its size


class WindowsRecycleBin:
    """The real Recycle Bin. Every method may raise OSError; callers treat that as "refuse"."""

    def check(self, items: list[tuple[str, int]]) -> list[RecycleCheck]:
        """§10.4 pre-check per drive for the items to recycle ((path, size) pairs): refuse network,
        removable and unknown drives, file systems other than NTFS, a disabled bin, unreadable settings, an item larger than the bin,
        and a batch total that would bring the bin within the safety margin of its capacity (D-087)."""
        by_drive: dict[str, list[tuple[str, int]]] = {}
        for path, size in items:
            # the real location (D-112): a path through a junction is checked on the volume it really lives on
            by_drive.setdefault(fsops.volume_root(fsops.real_path(path)), []).append((path, size))
        checks = []
        for drive, drive_items in by_drive.items():
            batch = sum(size for _, size in drive_items)
            try:
                kind = fsops.drive_type(drive)
                if kind != fsops.DRIVE_FIXED:
                    checks.append(RecycleCheck(drive, False, f"{fsops.DRIVE_TYPE_NAMES.get(kind, 'this')} drives are "
                                               "not recycled by Syami (Windows may delete permanently there)", batch=batch))
                    continue
                system = fsops.file_system(drive)
                if system not in SUPPORTED_FILE_SYSTEMS:
                    checks.append(RecycleCheck(drive, False, f"Syami recycles only on NTFS drives (this drive is "
                                               f"{system or 'of an unknown file system'}), the only kind its "
                                               "Recycle Bin check was validated on", batch=batch))
                    continue
                settings = bin_settings(drive)
                if settings.disabled:
                    checks.append(RecycleCheck(drive, False, "the Recycle Bin is turned off for this drive, so Windows "
                                               "would delete permanently", batch=batch))
                    continue
                if settings.capacity is None:
                    checks.append(RecycleCheck(drive, False, "the Recycle Bin's size for this drive cannot be read, "
                                               "so Syami cannot tell whether Windows would delete permanently",
                                               batch=batch))
                    continue
                current, _count = query_bin(drive)
            except OSError as error:
                checks.append(RecycleCheck(drive, False, f"the Recycle Bin could not be checked ({error})", batch=batch))
                continue
            margin = margin_for(settings.capacity)
            largest = max(size for _, size in drive_items)
            if largest > settings.capacity - margin:
                reason = "an item is too large for this drive's Recycle Bin, so Windows would delete it permanently"
            elif current + batch + margin > settings.capacity:
                reason = ("the Recycle Bin is nearly full: recycling this would make Windows permanently remove "
                          "older items already in it")
            else:
                reason = None
            checks.append(RecycleCheck(drive, reason is None, reason, settings.capacity, current, batch, margin))
        return checks

    def recycle(self, path: str) -> RecycleOutcome:
        """Recycle one item (one call per item) and post-check it (T10)."""
        before = query_bin(fsops.real_path(path))  # the volume it really lives on (D-112)
        expected_size = _logical_size(path)
        _com_init()
        ole32 = ctypes.OleDLL("ole32")
        shell32 = ctypes.OleDLL("shell32")
        clsid = _guid("{3ad05575-8857-4850-9277-11b85bdb8e09}")
        iid_op = _guid("{947aab5f-0a5c-4c13-b4d6-4bf7836fc9f8}")
        iid_sink = _guid("{04b0f1a7-9490-44bc-96e1-4296a31252e2}")
        iid_item = _guid("{43826d1e-e718-42ee-bc55-a1e261c37bfe}")
        iid_unknown = _guid("{00000000-0000-0000-C000-000000000046}")
        op_ref = c_void_p()
        ole32.CoCreateInstance(byref(clsid), None, 0x17, byref(iid_op), byref(op_ref))
        if not op_ref.value:
            raise RecycleBinError("IFileOperation is unavailable")
        operation: int = op_ref.value
        item = c_void_p()
        log = _SinkLog()
        sink = _RefusingSink(log, iid_sink, iid_unknown)
        try:
            cookie = wt.DWORD()
            _method(operation, 3, c_void_p, POINTER(wt.DWORD))(operation, sink.pointer, byref(cookie))
            flags = (FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOFX_RECYCLEONDELETE
                     | FOFX_EARLYFAILURE)
            _method(operation, 5, wt.DWORD)(operation, flags)
            shell32.SHCreateItemFromParsingName(c_wchar_p(path), None, byref(iid_item), byref(item))
            if not item.value:
                raise RecycleBinError("the item could not be opened by the shell")
            _method(operation, 18, c_void_p, c_void_p)(operation, item.value, None)  # DeleteItem
            hr = 0
            try:
                _method(operation, 21)(operation)  # PerformOperations
            except OSError as exc:
                hr = (exc.winerror if exc.winerror is not None else -1) & 0xFFFFFFFF
            _method(operation, 4, wt.DWORD)(operation, cookie)
        finally:
            _release(item.value)
            _release(operation)
        bin_item = next((created for _, code, created in log.post_delete
                         if not (code & 0x80000000) and created), None)
        gone = not os.path.lexists(path)
        unexpected = False
        try:
            after = query_bin(fsops.real_path(path))
            unexpected = bool(bin_item) and bin_changed_unexpectedly(before, after, expected_size)
        except OSError:
            unexpected = True
        detail = "" if bin_item else f"the shell did not recycle it (0x{hr:08x})"
        return RecycleOutcome(bin_item, gone, detail, unexpected)

    def locate(self, original: str, digest: str | None, since: float) -> str | None:
        """After a crash between the recycle call and journaling it: the item's `$R` path, found by its
        `$I` record (original path, deleted after `since`), falling back to the content digest."""
        folder = bin_folder(original)
        if not os.path.isdir(folder):
            return None
        threshold = datetime.fromtimestamp(since - 2, timezone.utc)
        wanted = comparable(original)
        for name in os.listdir(folder):
            if not name.startswith("$I"):
                continue
            try:
                entry = parse_info_file(os.path.join(folder, name))
            except (OSError, ValueError, struct.error, UnicodeDecodeError):
                continue
            if comparable(entry.original_path) == wanted and entry.deleted_at >= threshold \
                    and os.path.lexists(entry.data_path):
                return entry.data_path
        if digest:
            for name in os.listdir(folder):
                path = os.path.join(folder, name)
                if name.startswith("$R"):
                    try:
                        if fsops.content_digest(path) == digest:
                            return path
                    except OSError:
                        continue
        return None

    def in_bin(self, bin_item: str | None) -> bool:
        return bool(bin_item) and os.path.lexists(bin_item or "")

    def restore(self, bin_item: str, original: str, digest: str | None) -> str | None:
        """Validated restore. None on success, else why it was not restored (the item stays in the bin)."""
        if not os.path.lexists(bin_item):
            return "the item is no longer in the Recycle Bin"
        info = info_path_for(bin_item)
        if not os.path.exists(info):
            return "its Recycle Bin record is missing; restore it from the Recycle Bin yourself"
        try:
            entry = parse_info_file(info)
        except (OSError, ValueError, struct.error, UnicodeDecodeError):
            return "its Recycle Bin record could not be read; restore it from the Recycle Bin yourself"
        if comparable(entry.original_path) != comparable(original):
            return "the Recycle Bin record names a different original location"
        if digest and fsops.content_digest(bin_item) != digest:
            return "the item in the Recycle Bin differs from what was removed"
        if not os.path.isdir(os.path.dirname(original)):
            return "its original folder no longer exists"
        try:
            fsops.move_no_replace(bin_item, original)
        except fsops.DestinationExists:
            return "something now occupies its original location; nothing was replaced"
        except OSError as error:
            return f"Windows refused the restore ({error})"
        try:
            os.remove(info)  # Syami removes only the record of the item it just restored
        except OSError:
            logger.warning("A restored item's Recycle Bin record could not be removed.")
        return None
