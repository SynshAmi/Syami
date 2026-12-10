"""How much space Syami's data folder takes, by category (Group 0, shown by `/status`).

One walk of the data folder assigns every file to exactly one category, so nothing is counted twice; links
and junctions are not followed. Sizes are file sizes as the file system reports them (measured). "On disk"
also rounds each file up to the volume's cluster size: an estimate, because very small files can live inside
NTFS's own records and compressed or sparse files take less.

Categories (`CATEGORIES`):
- `database`: syami.db; `database_journal`: its -wal, -shm and -journal files;
- per index folder (lancedb, lancedb-<id>): `index_data` (table data files: vectors, text and copied
  metadata together, they are stored in the same files), `index_fulltext` (the `_indices` folders: the
  full-text indexes and any other index), `index_metadata` (manifests, transaction and deletion files);
- `models`, `model_staging` (an interrupted model import, removed at the next import);
- `temporary` (Syami's own *.tmp files); `logs`; `other` (anything else in the folder).

Index folders are reported separately (`indexes`), because only the application knows which one is active,
being built or kept as the previous index.

The walk is cached for `ttl` seconds (default 60) and stops counting after `max_entries` entries (the report
is then marked incomplete), so `/status` stays fast and cheap. `invalidate` drops the cache (after a large
change, for example).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import ctypes
import os
from pathlib import Path
import threading
import time

CATEGORIES = ("database", "database_journal", "index_data", "index_fulltext", "index_metadata", "models",
              "model_staging", "temporary", "logs", "other")
INDEX_CATEGORIES = ("index_data", "index_fulltext", "index_metadata")
DEFAULT_TTL_SECONDS = 60.0
DEFAULT_MAX_ENTRIES = 300_000
DEFAULT_CLUSTER_BYTES = 4096


@dataclass
class Usage:
    files: int = 0
    bytes: int = 0
    on_disk: int = 0  # bytes rounded up to whole clusters (an estimate)

    def add(self, size: int, cluster: int) -> None:
        self.files += 1
        self.bytes += size
        self.on_disk += -(-size // cluster) * cluster if size else 0

    def plus(self, other: "Usage") -> "Usage":
        return Usage(self.files + other.files, self.bytes + other.bytes, self.on_disk + other.on_disk)


@dataclass
class StorageReport:
    root: Path
    exists: bool
    measured_at: float  # time.time() of the walk
    walk_seconds: float
    categories: dict[str, Usage] = field(default_factory=lambda: {name: Usage() for name in CATEGORIES})
    # index folder name -> category -> usage (the index_* categories)
    indexes: dict[str, dict[str, Usage]] = field(default_factory=dict)
    complete: bool = True  # False when the walk stopped at max_entries or hit unreadable folders
    unreadable: int = 0
    cluster_bytes: int = DEFAULT_CLUSTER_BYTES

    @property
    def total(self) -> Usage:
        result = Usage()
        for usage in self.categories.values():
            result = result.plus(usage)
        return result

    def index_total(self, folder: str | None = None) -> Usage:
        result = Usage()
        for name, usage in self.indexes.items():
            if folder is None or name == folder:
                for part in usage.values():
                    result = result.plus(part)
        return result


def cluster_size(path: Path) -> int:
    """The volume's cluster size (bytes per sector x sectors per cluster); 4096 when it cannot be read."""
    if os.name != "nt":
        return DEFAULT_CLUSTER_BYTES
    try:
        drive = os.path.splitdrive(str(Path(path).absolute()))[0]
        root = (drive + "\\") if drive and not drive.startswith("\\\\") else (drive.rstrip("\\") + "\\")
        sectors, sector_bytes = ctypes.c_ulong(), ctypes.c_ulong()
        free, total = ctypes.c_ulong(), ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetDiskFreeSpaceW(ctypes.c_wchar_p(root), ctypes.byref(sectors),
                                                      ctypes.byref(sector_bytes), ctypes.byref(free),
                                                      ctypes.byref(total))
        value = sectors.value * sector_bytes.value
        return value if ok and value > 0 else DEFAULT_CLUSTER_BYTES
    except (OSError, AttributeError, ValueError):
        return DEFAULT_CLUSTER_BYTES


def _is_index_folder(name: str) -> bool:
    lowered = name.lower()
    return lowered == "lancedb" or lowered.startswith("lancedb-")


def _index_category(parts: tuple[str, ...]) -> str:
    """parts: the path below the index folder, e.g. ("chunks.lance", "data", "x.lance")."""
    folders = parts[:-1]  # the file's own name (data files also end in .lance) is not a table folder
    for position, part in enumerate(folders):
        if part.lower().endswith(".lance"):
            below = folders[position + 1].lower() if position + 1 < len(folders) else ""
            if below == "data":
                return "index_data"
            if below == "_indices":
                return "index_fulltext"
            return "index_metadata"  # _versions, _transactions, _deletions, files in the table folder
    return "index_metadata"


def _category(parts: tuple[str, ...]) -> str:
    first = parts[0].lower()
    if len(parts) == 1:
        if first == "syami.db":
            return "database"
        if first in ("syami.db-wal", "syami.db-shm", "syami.db-journal"):
            return "database_journal"
        if first.endswith(".tmp"):
            return "temporary"
        return "other"
    if first == "models":
        return "model_staging" if parts[1].startswith(".staging-") else "models"
    if first == "logs":
        return "logs"
    if parts[-1].lower().endswith(".tmp"):
        return "temporary"
    return "other"


def measure(root: Path, max_entries: int = DEFAULT_MAX_ENTRIES) -> StorageReport:
    """Walk the data folder once (no cache)."""
    root = Path(root)
    started = time.perf_counter()
    report = StorageReport(root, root.is_dir(), time.time(), 0.0)
    if not report.exists:
        return report
    cluster = cluster_size(root)
    report.cluster_bytes = cluster
    entries = 0
    stack: list[tuple[Path, tuple[str, ...]]] = [(root, ())]
    while stack:
        folder, prefix = stack.pop()
        try:
            iterator = os.scandir(folder)
        except OSError:
            report.unreadable += 1
            report.complete = False
            continue
        with iterator:
            for entry in iterator:
                entries += 1
                if entries > max_entries:
                    report.complete = False
                    stack.clear()
                    break
                parts = prefix + (entry.name,)
                try:
                    if entry.is_symlink() or _is_junction(entry):
                        continue  # never followed: it may point outside the folder or back into it
                    if entry.is_dir(follow_symlinks=False):
                        stack.append((Path(entry.path), parts))
                        continue
                    size = entry.stat(follow_symlinks=False).st_size
                except OSError:  # removed while walking (LanceDB replaces files): not counted
                    continue
                if len(parts) > 1 and _is_index_folder(parts[0]):
                    category = _index_category(parts[1:])
                    folder_usage = report.indexes.setdefault(parts[0], {name: Usage() for name in INDEX_CATEGORIES})
                    folder_usage[category].add(size, cluster)
                else:
                    category = _category(parts)
                report.categories[category].add(size, cluster)
    report.walk_seconds = time.perf_counter() - started
    return report


def _is_junction(entry: os.DirEntry) -> bool:
    is_junction = getattr(entry, "is_junction", None)
    if callable(is_junction):
        try:
            return bool(is_junction())
        except OSError:
            return False
    return False


class StorageAccounting:
    """A cached `measure` for one data folder."""

    def __init__(self, root: Path, ttl: float = DEFAULT_TTL_SECONDS, max_entries: int = DEFAULT_MAX_ENTRIES,
                 clock: Callable[[], float] = time.monotonic,
                 measure_function: Callable[[Path, int], StorageReport] = measure):
        self.root = Path(root)
        self.ttl = ttl
        self.max_entries = max_entries
        self._clock = clock
        self._measure = measure_function
        self._lock = threading.Lock()
        self._cached: tuple[float, StorageReport] | None = None

    def report(self, refresh: bool = False) -> StorageReport:
        with self._lock:
            cached = self._cached
            if cached is not None and not refresh and self._clock() - cached[0] < self.ttl:
                return cached[1]
        report = self._measure(self.root, self.max_entries)
        with self._lock:
            self._cached = (self._clock(), report)
        return report

    def invalidate(self) -> None:
        with self._lock:
            self._cached = None


_ACCOUNTING: dict[str, StorageAccounting] = {}
_ACCOUNTING_LOCK = threading.Lock()


def accounting_for(root: Path | str) -> StorageAccounting:
    key = os.path.normcase(str(Path(root).resolve()))
    with _ACCOUNTING_LOCK:
        accounting = _ACCOUNTING.get(key)
        if accounting is None:
            accounting = _ACCOUNTING[key] = StorageAccounting(Path(root))
        return accounting
