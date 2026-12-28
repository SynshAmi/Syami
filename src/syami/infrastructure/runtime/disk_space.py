"""Free-space protection for everything Syami writes to its data folder (Group 0).

Syami keeps at least a **reserve** of free space on the volume that holds its data folder (default 10 GB,
`"storage": {"min_free_gb": ...}` in settings.json). Before a write that grows storage (publishing a
document's rows, a scan's catalogue commit, index maintenance, creating a full-text index, image vectors),
the caller asks the data folder's guard:

    verdict = guard_for(root).check("publish", estimated_peak_bytes)

The write may start only when `free - estimated_peak >= reserve`. A refused check names one reason:
- `insufficient_free_space`: free space is already below the reserve;
- `operation_exceeds_reserve`: free space is above the reserve, but this operation's estimated peak would
  take it below;
- `temporary_storage_unavailable`: the temporary folder is on another volume and that volume is below the
  reserve (or cannot be measured);
- `free_space_unknown`: free space could not be measured (a missing volume, a failed query). Syami does not
  write when it cannot tell, so this refuses too;
- `disk_full`: the disk filled during a write that was allowed (the estimate was too low, or another program
  filled it); recorded by the caller through `record_disk_full`.

Estimates are estimates: a passing check is not a guarantee. The reserve is the margin that absorbs the error.

The guard remembers the latest refusal per operation until a check for that operation passes again, so
`/status` can say why indexing is paused. Free space is measured fresh at every check (one system call); only
the settings file is cached, and it is re-read when it changes.

This module never deletes anything to make space.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import logging
import math
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time

from syami.infrastructure.runtime import settings_file

logger = logging.getLogger(__name__)

GB = 2**30  # as Windows counts, so both show the same number
SETTINGS_KEY = "storage"
DEFAULT_MIN_FREE_GB = 10.0
MIN_ALLOWED_GB = 1.0  # a reserve below this is refused as invalid (it would let Syami fill the disk)
MAX_ALLOWED_GB = 10_000.0

# Estimated peak of the small writes, in bytes. Generous on purpose: measured costs are a few KB to a few MB
# per document (docs/indexing/S0_STORAGE_INVESTIGATION.md), but a manifest grows with the table's history.
PUBLISH_PEAK_BYTES = 64 * 2**20
SCAN_PEAK_BYTES = 64 * 2**20
SMALL_WRITE_PEAK_BYTES = 64 * 2**20

# Operations, as shown to the user. "maintenance" and "repair" are the recovery/maintenance group.
OPERATIONS = {
    "publish": "reading and indexing files",
    "scan": "scanning folders",
    "maintenance": "index maintenance (compaction and full-text index update)",
    "repair": "index repair",
    "index_setup": "creating a search index",
    "images": "reading images for visual search",
    "backup": "backing up your data before an update",
}
MAINTENANCE_OPERATIONS = frozenset({"maintenance", "repair"})

REASONS = {
    "insufficient_free_space": "free space is below the reserve",
    "operation_exceeds_reserve": "the operation could take free space below the reserve",
    "temporary_storage_unavailable": "the temporary folder's drive is low on space or could not be measured",
    "free_space_unknown": "free space could not be measured",
    "disk_full": "the disk filled during a write",
}

DiskUsage = Callable[[str], tuple[int, int, int]]  # shutil.disk_usage: (total, used, free)


@dataclass(frozen=True)
class StorageSettings:
    min_free_bytes: int
    configured: object | None = None  # the raw value from settings.json, when one was given
    problem: str | None = None  # why the configured value was not used (the default applies)


def parse_settings(data: dict | None) -> StorageSettings:
    """The storage settings from settings.json's data. An invalid value never applies: the default does, and
    the problem is reported."""
    default = StorageSettings(int(DEFAULT_MIN_FREE_GB * GB))
    if data is None:
        return replace(default, problem="settings.json exists but can't be read; the default reserve applies")
    section = data.get(SETTINGS_KEY)
    if section is None:
        return default
    if not isinstance(section, dict) or "min_free_gb" not in section:
        return replace(default, configured=section, problem="the storage settings are not in the expected form")
    value = section["min_free_gb"]
    valid = (isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
             and MIN_ALLOWED_GB <= value <= MAX_ALLOWED_GB)
    if not valid:
        return replace(default, configured=value,
                       problem=f"min_free_gb must be a number from {MIN_ALLOWED_GB:g} to {MAX_ALLOWED_GB:g} (GB)")
    return StorageSettings(int(value * GB), configured=value)


def save_settings(root: Path, min_free_gb: float) -> str | None:
    """Write the reserve (validated) into the data folder's settings.json, keeping other sections. None on
    success, else why nothing was written."""
    parsed = parse_settings({SETTINGS_KEY: {"min_free_gb": min_free_gb}})
    if parsed.problem:
        return parsed.problem
    return settings_file.update_section(Path(root) / "settings.json", SETTINGS_KEY, {"min_free_gb": min_free_gb})


@dataclass(frozen=True)
class SpaceVerdict:
    ok: bool
    operation: str
    reason: str | None  # a REASONS key when refused
    free_bytes: int | None
    reserve_bytes: int
    estimate_bytes: int  # the operation's estimated peak (an estimate, never a measurement)
    volume: str  # the path whose volume was measured
    checked_at: float  # time.time()
    detail: str | None = None

    def describe(self) -> str:
        what = OPERATIONS.get(self.operation, self.operation)
        if self.ok:
            return f"{what}: enough free space"
        free = "unknown" if self.free_bytes is None else f"{self.free_bytes / GB:.1f} GB"
        text = (f"{what} paused: {REASONS.get(self.reason or '', self.reason)} (free {free}, reserve "
                f"{self.reserve_bytes / GB:g} GB, estimated need {_size(self.estimate_bytes)})")
        return text + (f"; {self.detail}" if self.detail else "")


def _size(value: int) -> str:
    return f"{value / GB:.2f} GB" if value >= GB / 10 else f"{value / 2**20:.0f} MB"


def existing_ancestor(path: Path) -> Path:
    """The path itself, or its nearest existing parent (a data folder may not exist yet)."""
    path = Path(path).absolute()
    while not path.exists():
        if path.parent == path:
            break
        path = path.parent
    return path


def _volume_key(path: Path) -> str:
    drive = os.path.splitdrive(str(path))[0]
    return drive.lower() or str(path)


class StorageGuard:
    """Free-space checks for one data folder. Thread-safe; one per data folder per process (`guard_for`)."""

    def __init__(self, root: Path, *, disk_usage: DiskUsage | None = None, temp_dir: Path | None = None,
                 clock: Callable[[], float] = time.time):
        self.root = Path(root)
        self._disk_usage = disk_usage or (lambda p: tuple(shutil.disk_usage(p)))
        self._temp_dir = Path(temp_dir) if temp_dir is not None else None
        self._clock = clock
        self._lock = threading.Lock()
        self._settings: StorageSettings | None = None
        self._settings_key: tuple | None = None
        self._blocked: dict[str, SpaceVerdict] = {}
        self._settings_logged: str | None = None

    # --- settings -------------------------------------------------------------------------------

    @property
    def settings_path(self) -> Path:
        return self.root / "settings.json"

    def settings(self) -> StorageSettings:
        """The reserve settings, re-read whenever settings.json changes."""
        path = self.settings_path
        try:
            stat = path.stat()
            key = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            key = None
        with self._lock:
            if self._settings is not None and key == self._settings_key:
                return self._settings
        parsed = parse_settings(settings_file.read(path))
        with self._lock:
            self._settings, self._settings_key = parsed, key
            if parsed.problem and parsed.problem != self._settings_logged:
                logger.warning("Storage setting ignored (%s); the reserve is %g GB.", parsed.problem,
                               parsed.min_free_bytes / GB)
            self._settings_logged = parsed.problem
        return parsed

    # --- checks ---------------------------------------------------------------------------------

    def _free(self, path: Path) -> int | None:
        try:
            return int(self._disk_usage(str(existing_ancestor(path)))[2])
        except (OSError, ValueError, TypeError, IndexError):
            return None

    def check(self, operation: str, estimate_bytes: int = SMALL_WRITE_PEAK_BYTES) -> SpaceVerdict:
        """Whether `operation` may start now. Measures free space fresh; records the outcome for /status."""
        reserve = self.settings().min_free_bytes
        estimate = max(0, int(estimate_bytes))
        now = self._clock()
        volume = existing_ancestor(self.root)
        free = self._free(volume)
        reason, detail = None, None
        if free is None:
            reason = "free_space_unknown"
        elif free < reserve:
            reason = "insufficient_free_space"
        elif free - estimate < reserve:
            reason = "operation_exceeds_reserve"
        elif operation in ("publish", "maintenance", "index_setup"):
            reason, detail = self._temp_check(volume, reserve)
        verdict = SpaceVerdict(reason is None, operation, reason, free, reserve, estimate, str(volume), now, detail)
        self._record(verdict)
        return verdict

    def _temp_check(self, data_volume: Path, reserve: int) -> tuple[str | None, str | None]:
        """Libraries may use the temporary folder; when it is on another drive, that drive needs the reserve too."""
        temp = self._temp_dir if self._temp_dir is not None else Path(tempfile.gettempdir())
        if _volume_key(temp) == _volume_key(data_volume):
            return None, None
        free = self._free(temp)
        if free is None or free < reserve:
            shown = "unknown" if free is None else f"{free / GB:.1f} GB free"
            return "temporary_storage_unavailable", f"temporary folder {temp}: {shown}"
        return None, None

    def record_disk_full(self, operation: str, error: BaseException) -> SpaceVerdict:
        """A write that was allowed failed because the disk filled: remember it as a refusal."""
        settings = self.settings()
        verdict = SpaceVerdict(False, operation, "disk_full", self._free(self.root), settings.min_free_bytes, 0,
                               str(existing_ancestor(self.root)), self._clock(), type(error).__name__)
        self._record(verdict)
        return verdict

    def _record(self, verdict: SpaceVerdict) -> None:
        with self._lock:
            previous = self._blocked.get(verdict.operation)
            if verdict.ok:
                if previous is not None:
                    del self._blocked[verdict.operation]
            else:
                self._blocked[verdict.operation] = verdict
        # Logged on a change of state only, so a paused lane does not fill the log.
        if verdict.ok and previous is not None:
            logger.info("Storage: %s can continue (free space %.1f GB, reserve %g GB).",
                        OPERATIONS.get(verdict.operation, verdict.operation),
                        (verdict.free_bytes or 0) / GB, verdict.reserve_bytes / GB)
        elif not verdict.ok and (previous is None or previous.reason != verdict.reason):
            logger.warning("Storage: %s", verdict.describe())

    def blocked(self) -> dict[str, SpaceVerdict]:
        """The latest refusal of each operation that has not passed a check since."""
        with self._lock:
            return dict(self._blocked)

    def free_space(self) -> tuple[int | None, int | None]:
        """(free, total) bytes on the data folder's volume, measured now; None when unknown."""
        try:
            total, _, free = self._disk_usage(str(existing_ancestor(self.root)))
            return int(free), int(total)
        except (OSError, ValueError, TypeError, IndexError):
            return None, None


_GUARDS: dict[str, StorageGuard] = {}
_GUARDS_LOCK = threading.Lock()


def guard_for(root: Path | str) -> StorageGuard:
    """The process's guard for a data folder (one per folder, so every caller sees the same pause state)."""
    key = os.path.normcase(str(Path(root).resolve()))
    with _GUARDS_LOCK:
        guard = _GUARDS.get(key)
        if guard is None:
            guard = _GUARDS[key] = StorageGuard(Path(root))
        return guard


def guard_for_database(db_path=None) -> StorageGuard:
    """The guard of the data folder that holds this SQLite file (the default data folder for None)."""
    from syami.infrastructure.runtime.paths import data_root_for

    return guard_for(data_root_for(db_path))


def is_disk_full(error: BaseException) -> bool:
    """Whether an error (possibly from LanceDB's Rust code, wrapped) says the disk is full."""
    seen = 0
    current: BaseException | None = error
    while current is not None and seen < 5:
        if isinstance(current, OSError) and (current.errno == 28 or getattr(current, "winerror", None) in (39, 112)):
            return True
        text = str(current).lower()
        if ("os error 112" in text or "os error 39" in text or "os error 28" in text
                or "not enough space on the disk" in text or "no space left on device" in text):
            return True
        current, seen = current.__cause__ or current.__context__, seen + 1
    return False
