"""The recursive folder walk (D-020, D-094).

Safety rules:
- **Links are never followed.** A folder that is a junction, a mount point, a symbolic link or any other
  name-surrogate reparse point is not entered, and a symbolic link to a file is not indexed: either can
  point outside the selected folder or back into it (a junction loop recursed without end with
  `os.walk`, which follows junctions). Each one is reported through `on_skip("link", path)`.
- **Each folder is visited once** (by volume and file index), as a second guard against loops.
- **Cloud-only placeholders are never opened.** Their metadata comes from the directory listing
  (`FindFirstFile` data, which opens nothing); `FileMetadata.cloud_only` tells the caller not to hash or
  read them (infrastructure/filesystem/cloud.py).
- **Nothing is skipped silently.** `on_error(path, error, is_directory)` reports every folder that cannot
  be listed and every file that cannot be read, because a skipped path must not look deleted (D-020).

Other reparse points (OneDrive's own folders, deduplicated files) are ordinary entries and are walked.
"""
from collections.abc import Callable, Iterator
from dataclasses import dataclass
import os
from pathlib import PurePath
import time

from syami.infrastructure.filesystem.cloud import attributes_cloud_only

FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_NAME_SURROGATE_BIT = 0x20000000  # IsReparseTagNameSurrogate: the reparse point names another location


@dataclass
class FileMetadata:
    path: str  # absolute path with the filesystem's original casing
    filename: str
    extension: str
    size: int
    created_at: float  # when the file appeared on this disk (QUERY_ARCHITECTURE §9.3)
    modified_at: float
    indexed_at: float
    file_id: str | None = None  # volume serial + file index; None if unavailable
    cloud_only: bool = False  # content only in the cloud: never hash or read it (D-094)


def file_identity(stat_result: os.stat_result) -> str | None:
    """Stable identity of a file across renames and same-volume moves (D-020).

    On NTFS this is the volume serial number and the 64-bit file index. Some
    filesystems (FAT, some network shares) report 0, which is not an identity.
    """
    if not stat_result.st_ino:
        return None
    return f"{stat_result.st_dev:x}:{stat_result.st_ino:x}"


def creation_time(stat_result: os.stat_result) -> float:
    # st_birthtime is the creation time on Windows (Python 3.12+). Where it is
    # unavailable, fall back to st_ctime.
    return getattr(stat_result, "st_birthtime", stat_result.st_ctime)


def is_link(entry: os.DirEntry) -> bool:
    """A symbolic link, junction, mount point or other name-surrogate reparse point."""
    try:
        if entry.is_symlink() or entry.is_junction():
            return True
        info = entry.stat(follow_symlinks=False)
    except OSError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    tag = getattr(info, "st_reparse_tag", 0)
    return bool(attributes & FILE_ATTRIBUTE_REPARSE_POINT) and bool(tag & _NAME_SURROGATE_BIT)


def true_case_root(path: str) -> str:
    """The folder as spelled on disk. Only a casing difference is accepted: if resolving changes anything
    else (the folder itself is a link), the path is kept as given, so files stay under the chosen folder."""
    absolute = os.path.abspath(path)
    try:
        resolved = os.path.realpath(absolute)
    except (OSError, ValueError):
        return absolute
    return resolved if os.path.normcase(resolved) == os.path.normcase(absolute) else absolute


def _directory_identity(path: str) -> tuple[int, int] | None:
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (info.st_dev, info.st_ino) if info.st_ino else None


def directory_identity(path: str) -> tuple[int, int] | None:
    """(volume, file index) of a folder, or None: the loop guard's key (also kept by durable traversal, S6)."""
    return _directory_identity(path)


def check_root(root_path: str) -> str:
    """The root as spelled on disk; raises if it is missing or not a folder."""
    root = true_case_root(root_path)
    if not os.path.exists(root):
        raise FileNotFoundError(f"Directory does not exist: {root}")
    if not os.path.isdir(root):
        raise NotADirectoryError(f"Not a directory: {root}")
    return root


def list_directory(
    current: str,
    folders: list[str],
    should_exclude: Callable[[str, bool], bool] | None = None,
    on_error: Callable[[str, OSError, bool], None] | None = None,
    on_skip: Callable[[str, str], None] | None = None,
) -> Iterator[FileMetadata]:
    """One folder's files (rules above), not recursive. Its child folders to visit (not links, not excluded) are
    appended to `folders` once the listing has been read. A folder that cannot be listed is reported through
    `on_error(current, error, True)` and yields nothing."""
    exclude = should_exclude or (lambda path, is_directory: False)

    def error(path: str, problem: OSError, is_directory: bool) -> None:
        if on_error is not None:
            on_error(path, problem, is_directory)

    def skip(kind: str, path: str) -> None:
        if on_skip is not None:
            on_skip(kind, path)

    try:
        with os.scandir(current) as listing:
            entries = list(listing)  # closed at once: no handle is held while the caller pauses
    except OSError as problem:
        error(current, problem, True)
        return

    for entry in entries:
        path = entry.path
        if is_link(entry):
            skip("link", path)
            continue
        try:
            is_directory = entry.is_dir(follow_symlinks=False)
        except OSError:
            is_directory = False
        if is_directory:
            if not exclude(path, True):
                folders.append(path)
            continue
        if exclude(path, False):
            continue
        try:
            listed = entry.stat(follow_symlinks=False)  # from the directory listing: opens nothing
        except OSError as problem:
            error(path, problem, False)
            continue
        name = entry.name
        if attributes_cloud_only(getattr(listed, "st_file_attributes", 0)):
            yield FileMetadata(path=path, filename=name, extension=PurePath(name).suffix.lower(),
                               size=listed.st_size, created_at=creation_time(listed),
                               modified_at=listed.st_mtime, indexed_at=time.time(), file_id=None,
                               cloud_only=True)
            continue
        try:
            info = os.stat(path)  # a local file: the full record, with its file identity
        except OSError as problem:
            error(path, problem, False)
            continue
        yield FileMetadata(path=path, filename=name, extension=PurePath(name).suffix.lower(),
                           size=info.st_size, created_at=creation_time(info), modified_at=info.st_mtime,
                           indexed_at=time.time(), file_id=file_identity(info))


def scan_directory(
    root_path: str,
    should_exclude: Callable[[str, bool], bool] | None = None,
    on_error: Callable[[str, OSError, bool], None] | None = None,
    on_skip: Callable[[str, str], None] | None = None,
) -> Iterator[FileMetadata]:
    """Yield metadata for every non-excluded file under root_path, recursively (rules above), in one pass held in
    memory. The scanner proper (application/indexing.py) walks the same folders through a durable frontier."""
    root = check_root(root_path)
    visited: set[tuple[int, int]] = set()
    stack = [root]
    while stack:
        current = stack.pop()
        identity = _directory_identity(current)
        if identity is not None:
            if identity in visited:
                if on_skip is not None:
                    on_skip("loop", current)
                continue
            visited.add(identity)
        folders: list[str] = []
        yield from list_directory(current, folders, should_exclude, on_error, on_skip)
        stack.extend(reversed(folders))
