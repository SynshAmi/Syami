"""Controllable free space for storage-guard tests (Group 0): no test depends on the real disk's free space."""
from pathlib import Path

from syami.infrastructure.runtime.disk_space import GB, StorageGuard


class FakeDisk:
    """shutil.disk_usage stand-in. `free` may be changed between checks; `fail` makes the query raise;
    `free_by_drive` gives other drives (the temporary folder's) their own value."""

    def __init__(self, free: float = 500 * GB, total: float = 1000 * GB):
        self.free, self.total, self.fail = int(free), int(total), False
        self.free_by_drive: dict[str, int | None] = {}
        self.calls = 0

    def __call__(self, path: str):
        self.calls += 1
        if self.fail:
            raise OSError(21, "The device is not ready")
        drive = path[:2].lower()
        if drive in self.free_by_drive:
            free = self.free_by_drive[drive]
            if free is None:
                raise OSError(3, "The system cannot find the path specified")
            return (self.total, self.total - free, free)
        return (self.total, self.total - self.free, self.free)


def guard(root: Path, free: float = 500 * GB, **options) -> tuple[StorageGuard, FakeDisk]:
    disk = FakeDisk(free)
    return StorageGuard(Path(root), disk_usage=disk, **options), disk
