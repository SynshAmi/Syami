from dataclasses import dataclass
from pathlib import Path
import os
import time
from collections.abc import Callable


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


def scan_directory(
    root_path: str,
    should_exclude: Callable[[str, bool], bool] | None = None,
    on_error: Callable[[str, OSError, bool], None] | None = None,
):
    """Yield metadata for every non-excluded file under root_path.

    `on_error(path, error, is_directory)` is called for every directory that
    cannot be listed and every file that cannot be read. Nothing is skipped
    silently, because a skipped path must not look deleted (D-020).
    """
    root = Path(root_path).resolve()

    if not root.exists():
        raise FileNotFoundError(
            f"Directory does not exist: {root}"
        )

    if not root.is_dir():
        raise NotADirectoryError(
            f"Not a directory: {root}"
        )

    if should_exclude is None:
        should_exclude = lambda path, is_directory: False

    def report_unlistable_directory(error: OSError) -> None:
        # Without a handler, os.walk silently skips directories it cannot list,
        # which made their files look deleted (D-020). Report them instead.
        if on_error is not None:
            on_error(str(error.filename or root), error, True)

    for current_root, directories, filenames in os.walk(
        root,
        onerror=report_unlistable_directory,
    ):
        current_path = Path(current_root)

        # Remove excluded directories from os.walk's
        # traversal list so their contents are never visited.
        directories[:] = [
            directory
            for directory in directories
            if not should_exclude(
                str(current_path / directory),
                True,
            )
        ]

        for filename in filenames:
            file_path = current_path / filename

            if should_exclude(
                str(file_path),
                False,
            ):
                continue

            try:
                stat = file_path.stat()
            except OSError as error:
                if on_error is not None:
                    on_error(
                        str(file_path),
                        error,
                        False,
                    )

                continue

            yield FileMetadata(
                path=str(file_path.resolve()),
                filename=file_path.name,
                extension=file_path.suffix.lower(),
                size=stat.st_size,
                created_at=creation_time(stat),
                modified_at=stat.st_mtime,
                indexed_at=time.time(),
                file_id=file_identity(stat),
            )
