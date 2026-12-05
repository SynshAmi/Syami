"""Test doubles for the task engine (E19): a Recycle Bin that moves items into a folder and models
capacity, a "disabled" bin, refusal, and Windows' permanent-deletion failure mode; and crash injection."""
from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import time

from syami.application.tasks.planning import TaskEnvironment
from syami.domain.tasks import RecycleCheck
from syami.infrastructure.filesystem import operations as fsops
from syami.infrastructure.filesystem.recycle_bin import RecycleOutcome, margin_for


class SimulatedCrash(BaseException):
    """Raised at a checkpoint: like a kill, nothing after it runs (no cleanup handler catches BaseException)."""


@dataclass
class FakeRecycleBin:
    folder: Path
    capacity: int = 10 * 1024**3
    disabled: bool = False
    refuse: bool = False  # the shell refuses (no bin item, the item stays)
    permanent: bool = False  # Windows deletes permanently and reports no bin item (T10)
    unreadable: bool = False
    records: dict[str, tuple[str, float]] = field(default_factory=dict)  # bin item -> (original, deleted at)
    counter: int = 0

    def used(self) -> int:
        total = 0
        for item in self.records:
            if os.path.lexists(item):
                total += fsops.tree_summary(item).size if os.path.isdir(item) else os.path.getsize(item)
        return total

    def check(self, items):
        batch = sum(size for _, size in items)
        drive = fsops.volume_root(items[0][0]) if items else "C:\\"
        if self.unreadable:
            return [RecycleCheck(drive, False, "the Recycle Bin's size for this drive cannot be read", batch=batch)]
        if self.disabled:
            return [RecycleCheck(drive, False, "the Recycle Bin is turned off for this drive", batch=batch)]
        margin = margin_for(self.capacity)
        current = self.used()
        if max(size for _, size in items) > self.capacity - margin:
            return [RecycleCheck(drive, False, "an item is too large for this drive's Recycle Bin", self.capacity,
                                 current, batch, margin)]
        if current + batch + margin > self.capacity:
            return [RecycleCheck(drive, False, "the Recycle Bin is nearly full", self.capacity, current, batch, margin)]
        return [RecycleCheck(drive, True, None, self.capacity, current, batch, margin)]

    def recycle(self, path: str) -> RecycleOutcome:
        if self.refuse:
            return RecycleOutcome(None, False, "refused by the shell")
        if self.permanent:
            if os.path.isdir(path):
                import shutil

                shutil.rmtree(path)
            else:
                os.remove(path)
            return RecycleOutcome(None, True, "")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.counter += 1
        target = str(self.folder / f"$R{self.counter:06d}{os.path.splitext(path)[1]}")
        os.rename(path, target)
        self.records[target] = (os.path.abspath(path), time.time())
        return RecycleOutcome(target, True, "")

    def locate(self, original, digest, since):
        for item, (path, at) in self.records.items():
            if os.path.normcase(path) == os.path.normcase(original) and at >= since - 2 and os.path.lexists(item):
                return item
        if digest and self.folder.exists():
            for name in os.listdir(self.folder):
                item = str(self.folder / name)
                if fsops.content_digest(item) == digest:
                    return item
        return None

    def in_bin(self, bin_item):
        return bool(bin_item) and os.path.lexists(bin_item)

    def restore(self, bin_item, original, digest):
        if not os.path.lexists(bin_item):
            return "the item is no longer in the Recycle Bin"
        record = self.records.get(bin_item)
        if record is None:
            return "its Recycle Bin record is missing"
        if os.path.normcase(record[0]) != os.path.normcase(original):
            return "the Recycle Bin record names a different original location"
        if digest and fsops.content_digest(bin_item) != digest:
            return "the item in the Recycle Bin differs from what was removed"
        try:
            fsops.move_no_replace(bin_item, original)
        except fsops.DestinationExists:
            return "something now occupies its original location"
        del self.records[bin_item]
        return None

    def recycle_external(self, path: str) -> str:
        """Simulate an item the user recycled earlier (fills the bin)."""
        return self.recycle(path).bin_item or ""


def make_env(tmp_path: Path, *, cross: bool = False, crash_at: str | None = None, crash_kind: str | None = None,
             hooks: dict | None = None, protected: tuple[str, ...] = (), allow_recycle: bool = True,
             **bin_options) -> TaskEnvironment:
    bin_ = FakeRecycleBin(tmp_path / "_bin", **bin_options)
    hooks = hooks or {}

    def checkpoint(label, op):
        if label in hooks:
            hooks[label](op)
        if label == crash_at and (crash_kind is None or getattr(op, "kind").value == crash_kind):
            raise SimulatedCrash(label)

    # The engine's recycle paths are tested against the double with recycling allowed; the build's restriction
    # (RECYCLING_ENABLED = False) has its own tests (pass allow_recycle=False).
    env = TaskEnvironment(bin_, protected=protected,
                          same_volume=(lambda a, b: False) if cross else fsops.same_volume,
                          checkpoint=checkpoint, allow_recycle=allow_recycle)
    return env


def write(path: Path, text: str = "content") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def snapshot(root: Path) -> dict[str, str]:
    """Relative path -> content digest (folders: 'D'), excluding the fake bin."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "_bin" and d != "syami_home" and d != "localappdata" and d != "appdata"]
        for name in dirnames:
            out[os.path.relpath(os.path.join(dirpath, name), root)] = "D"
        for name in filenames:
            full = os.path.join(dirpath, name)
            out[os.path.relpath(full, root)] = fsops.sha256_file(full)
    return out
