"""Windows file operations for the task engine (ASSISTANT_TASKS_MODELS §10; D-071; CODING_RULES §4.6).

Mechanisms (approved by D-071, measured in M1/E19):
- same-volume move or rename: one `MoveFileExW` **without** `MOVEFILE_REPLACE_EXISTING` and without
  `MOVEFILE_COPY_ALLOWED`: it fails if the destination exists, and fails across volumes instead of
  silently copying and deleting;
- copy: write to an exclusive temporary name (`open(..., "xb")`), `fsync`, verify SHA-256 against the
  source, publish with a no-replace rename;
- create folder: `os.mkdir`, which fails if anything exists at the path.

Never used here: `shutil.move`, `os.replace`, `shutil.copy*` onto an existing path, `MoveFileEx` with
`MOVEFILE_COPY_ALLOWED`, `SHFileOperationW`.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
from dataclasses import dataclass
import hashlib
import os
import shutil
import stat

from syami.domain.tasks import PARTIAL_SUFFIX, Fingerprint

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None
MOVEFILE_WRITE_THROUGH = 0x8
ERROR_NOT_SAME_DEVICE = 17
ERROR_ALREADY_EXISTS = 183
ERROR_FILE_EXISTS = 80
FILE_ATTRIBUTE_REPARSE_POINT = 0x400

DRIVE_UNKNOWN, DRIVE_NO_ROOT_DIR, DRIVE_REMOVABLE, DRIVE_FIXED, DRIVE_REMOTE, DRIVE_CDROM, DRIVE_RAMDISK = range(7)
DRIVE_TYPE_NAMES = {DRIVE_UNKNOWN: "unknown", DRIVE_NO_ROOT_DIR: "unavailable", DRIVE_REMOVABLE: "removable",
                    DRIVE_FIXED: "fixed", DRIVE_REMOTE: "network", DRIVE_CDROM: "optical", DRIVE_RAMDISK: "RAM disk"}

if _kernel32 is not None:
    _kernel32.MoveFileExW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.DWORD]
    _kernel32.MoveFileExW.restype = wt.BOOL
    _kernel32.GetDriveTypeW.argtypes = [wt.LPCWSTR]
    _kernel32.GetDriveTypeW.restype = wt.UINT
    _kernel32.GetVolumePathNameW.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD]
    _kernel32.GetVolumePathNameW.restype = wt.BOOL
    _kernel32.GetVolumeNameForVolumeMountPointW.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD]
    _kernel32.GetVolumeNameForVolumeMountPointW.restype = wt.BOOL
    _kernel32.GetVolumeInformationW.argtypes = [wt.LPCWSTR, wt.LPWSTR, wt.DWORD, ctypes.POINTER(wt.DWORD),
                                                ctypes.POINTER(wt.DWORD), ctypes.POINTER(wt.DWORD), wt.LPWSTR,
                                                wt.DWORD]
    _kernel32.GetVolumeInformationW.restype = wt.BOOL


class DestinationExists(FileExistsError):
    """The destination appeared: nothing was replaced."""


class NotSameVolume(OSError):
    """A plain rename cannot cross volumes; the staged cross-volume move is needed."""


@dataclass(frozen=True)
class TreeSummary:
    files: int
    folders: int
    size: int
    reparse_points: int  # symbolic links or junctions inside: never followed


def _is_reparse(st: os.stat_result) -> bool:
    return bool(getattr(st, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT) or stat.S_ISLNK(st.st_mode)


def is_reparse_point(path: str) -> bool:
    try:
        return _is_reparse(os.lstat(path))
    except OSError:
        return False


def tree_summary(folder: str) -> TreeSummary:
    """Counts and total size of a folder's contents, without following links or junctions."""
    files = folders = size = reparse = 0
    stack = [folder]
    while stack:
        current = stack.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                st = entry.stat(follow_symlinks=False)
                if _is_reparse(st):
                    reparse += 1
                elif stat.S_ISDIR(st.st_mode):
                    folders += 1
                    stack.append(entry.path)
                else:
                    files += 1
                    size += st.st_size
    return TreeSummary(files, folders, size, reparse)


def fingerprint(path: str) -> Fingerprint:
    """§10.1. Raises FileNotFoundError (or another OSError) when the item cannot be read.
    On Windows `st_dev` is the volume serial number and `st_ino` the file index (the file id)."""
    st = os.lstat(path)
    is_dir = stat.S_ISDIR(st.st_mode) and not _is_reparse(st)
    if is_dir:
        summary = tree_summary(path)
        return Fingerprint(path, True, st.st_dev, st.st_ino, summary.size, st.st_mtime_ns, summary.files,
                           summary.folders)
    return Fingerprint(path, False, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def try_fingerprint(path: str | None) -> Fingerprint | None:
    if not path:
        return None
    try:
        return fingerprint(path)
    except OSError:
        return None


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_digest(folder: str) -> str:
    """A folder's content digest: sorted (relative path, size, SHA-256) of every file, plus empty folders."""
    lines = []
    for dirpath, dirnames, filenames in os.walk(folder, followlinks=False):
        dirnames.sort()
        rel_dir = os.path.relpath(dirpath, folder)
        if not dirnames and not filenames:
            lines.append(f"D {os.path.normcase(rel_dir)}")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            lines.append(f"F {os.path.normcase(os.path.join(rel_dir, name))} {os.path.getsize(full)} {sha256_file(full)}")
    return hashlib.sha256("\n".join(sorted(lines)).encode("utf-8")).hexdigest()


def content_digest(path: str) -> str:
    return tree_digest(path) if os.path.isdir(path) and not is_reparse_point(path) else sha256_file(path)


def volume_serial(path: str) -> int:
    """The volume serial of `path`, or of its nearest existing parent (a destination that does not exist yet)."""
    current = os.path.abspath(path)
    while True:
        try:
            return os.stat(current).st_dev
        except OSError:
            parent = os.path.dirname(current)
            if parent == current:
                raise
            current = parent


def same_volume(a: str, b: str) -> bool:
    return volume_serial(a) == volume_serial(b)


def real_path(path: str) -> str:
    """The real location of `path` (D-112): an extended-length prefix is removed, then 8.3 short names, junctions,
    symbolic links and substituted drives are resolved (for a path that does not exist yet, its existing part is).
    os.path.realpath alone mangles a "\\\\?\\C:\\..." path, hence the prefix handling."""
    text = path
    if text.startswith("\\\\?\\UNC\\"):
        text = "\\\\" + text[8:]
    elif text.startswith("\\\\?\\") or text.startswith("\\\\.\\"):
        text = text[4:]
    try:
        return os.path.realpath(text)
    except (OSError, ValueError):
        return os.path.abspath(text)


def volume_root(path: str) -> str:
    """The mount point holding `path` ("C:\\", or a folder mount point)."""
    if _kernel32 is None:
        return os.path.splitdrive(os.path.abspath(path))[0] + os.sep
    buffer = ctypes.create_unicode_buffer(1024)
    if not _kernel32.GetVolumePathNameW(os.path.abspath(path), buffer, len(buffer)):
        raise ctypes.WinError(ctypes.get_last_error())
    return buffer.value


def volume_guid(path: str) -> str | None:
    """"{GUID}" of the volume holding `path`, as the Recycle Bin settings key names it; None if unknown."""
    if _kernel32 is None:
        return None
    buffer = ctypes.create_unicode_buffer(1024)
    if not _kernel32.GetVolumeNameForVolumeMountPointW(volume_root(path), buffer, len(buffer)):
        return None
    name = buffer.value  # \\?\Volume{GUID}\
    start, end = name.find("{"), name.find("}")
    return name[start:end + 1] if start >= 0 and end > start else None


def drive_type(path: str) -> int:
    if _kernel32 is None:
        return DRIVE_FIXED
    return int(_kernel32.GetDriveTypeW(volume_root(path)))


def file_system(path: str) -> str | None:
    """The file system name of the volume holding `path` ("NTFS", "ReFS", "exFAT", ...); None if unknown."""
    if _kernel32 is None:
        return None
    name = ctypes.create_unicode_buffer(64)
    if not _kernel32.GetVolumeInformationW(volume_root(path), None, 0, None, None, None, name, len(name)):
        return None
    return name.value or None


def free_space(path: str) -> int:
    current = os.path.abspath(path)
    while not os.path.exists(current):
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return shutil.disk_usage(current).free


def volume_size(path: str) -> int:
    return shutil.disk_usage(volume_root(path)).total


# --- mutations ---------------------------------------------------------------------------------------

def move_no_replace(source: str, destination: str) -> None:
    """One rename that never replaces and never crosses volumes. Raises DestinationExists, NotSameVolume
    or OSError; on any failure nothing changed (§10.2)."""
    if _kernel32 is None:  # pragma: no cover - Windows only
        if os.path.lexists(destination):
            raise DestinationExists(destination)
        os.rename(source, destination)
        return
    if _kernel32.MoveFileExW(source, destination, MOVEFILE_WRITE_THROUGH):
        return
    error = ctypes.get_last_error()
    if error in (ERROR_ALREADY_EXISTS, ERROR_FILE_EXISTS):
        raise DestinationExists(destination)
    if error == ERROR_NOT_SAME_DEVICE:
        raise NotSameVolume(error, "the destination is on another volume", source)
    raise ctypes.WinError(error)


def create_folder(path: str) -> None:
    """Creates one folder; FileExistsError if anything is there (never re-created or replaced)."""
    os.mkdir(path)


def _copy_file_exclusive(source: str, target: str, hook=None) -> None:
    with open(source, "rb") as reader, open(target, "xb") as writer:  # "x": never overwrite, even our own name
        first = True
        for block in iter(lambda: reader.read(1 << 20), b""):
            writer.write(block)
            if first and hook is not None:
                writer.flush()
                hook()
                first = False
        writer.flush()
        os.fsync(writer.fileno())
    shutil.copystat(source, target)  # times and attributes onto Syami's own new file


def copy_to_partial(source: str, partial: str, hook=None) -> None:
    """Copy a file, or a folder recursively, to Syami's temporary name `partial` (which must end with the
    partial suffix and must not exist). Links and junctions inside a folder are refused, never followed."""
    if not partial.endswith(PARTIAL_SUFFIX):
        raise ValueError("a temporary copy must use Syami's partial suffix")
    if os.path.isdir(source) and not is_reparse_point(source):
        os.mkdir(partial)  # fails if it exists: never merge into anything
        for dirpath, dirnames, filenames in os.walk(source, followlinks=False):
            dirnames.sort()
            rel = os.path.relpath(dirpath, source)
            target_dir = partial if rel == "." else os.path.join(partial, rel)
            if rel != ".":
                os.mkdir(target_dir)
            for name in sorted(filenames):
                full = os.path.join(dirpath, name)
                if is_reparse_point(full):
                    raise OSError(f"a link or junction inside the folder is not copied: {full}")
                _copy_file_exclusive(full, os.path.join(target_dir, name), hook)
                hook = None
            for name in dirnames:
                if is_reparse_point(os.path.join(dirpath, name)):
                    raise OSError(f"a link or junction inside the folder is not copied: {os.path.join(dirpath, name)}")
    else:
        _copy_file_exclusive(source, partial, hook)


def remove_partial(partial: str) -> bool:
    """Remove Syami's own temporary output, and nothing else: the name must carry the partial suffix.
    True if something was removed."""
    if not partial.endswith(PARTIAL_SUFFIX) or not os.path.lexists(partial):
        return False
    if os.path.isdir(partial) and not is_reparse_point(partial):
        shutil.rmtree(partial)
    else:
        os.remove(partial)
    return True


def remove_empty_folder(path: str) -> None:
    """`os.rmdir`: fails unless the folder is empty (undo of a created folder)."""
    os.rmdir(path)
