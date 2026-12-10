"""Disk safety for the S0 benchmarks (mandatory after the large-tree run filled the disk on 2026-12-08).

Three layers:

1. **A hard free-space floor** (default 60 GB on the drive that holds the scratch folder). `Guard.check()`
   raises `DiskFloorReached` once free space is at or below the floor, or once the benchmark has used its
   own budget (free space at start minus free space now). Benchmarks call it before every expensive write
   or compaction and stop gracefully.
2. **An independent watchdog process** (`python disk_guard.py watch …`). It polls free space every
   second, kills the benchmark's whole process tree (`taskkill /T /F`) if the floor or budget is crossed or
   the heartbeat goes stale, and records why in `WATCHDOG_REASON.txt`. It exits by itself when the
   benchmark process ends.
3. **Owned scratch folders only.** `Guard` creates a uniquely named folder holding a marker file with a
   random token. `Guard.cleanup()` deletes only a folder whose marker carries that exact token; never a
   folder chosen by its name.

Usage inside a benchmark:

    with Guard(base, "store", budget_gb=6) as guard:   # creates base/s0_store_<uuid>/ and starts the watchdog
        work = guard.scratch
        ...
        guard.check()      # before each expensive step
        guard.heartbeat()  # at least every `stale_seconds`
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

FLOOR_GB = 60.0
MARKER = ".syami_s0_scratch"


class DiskFloorReached(RuntimeError):
    """Free space reached the floor or the benchmark's budget; stop gracefully."""


def free_gb(path: Path) -> float:
    return shutil.disk_usage(path).free / 2**30


class Guard:
    def __init__(self, base: Path | str, label: str, budget_gb: float, floor_gb: float = FLOOR_GB,
                 stale_seconds: float = 900.0, keep: bool = False):
        self.base = Path(base).resolve()
        self.base.mkdir(parents=True, exist_ok=True)
        self.label, self.budget_gb, self.floor_gb, self.stale_seconds, self.keep = label, budget_gb, floor_gb, stale_seconds, keep
        self.token = uuid.uuid4().hex
        self.scratch = self.base / f"s0_{label}_{self.token[:12]}"
        self.start_free = free_gb(self.base)
        self.min_free = self.start_free
        self._watchdog: subprocess.Popen | None = None

    # --- lifecycle ---------------------------------------------------------------------------------------------
    def __enter__(self) -> "Guard":
        if self.start_free - self.floor_gb < 0.5:
            raise DiskFloorReached(f"only {self.start_free:.1f} GB free; the floor is {self.floor_gb:.0f} GB")
        allowed = self.start_free - self.floor_gb
        if self.budget_gb > allowed:
            print(f"[disk_guard] budget lowered from {self.budget_gb:.1f} to {allowed:.1f} GB (floor {self.floor_gb:.0f} GB)")
            self.budget_gb = allowed
        self.scratch.mkdir(parents=False)
        (self.scratch / MARKER).write_text(self.token, encoding="utf-8")
        self.heartbeat()
        # The base interpreter, not the venv launcher: killing a launcher in the guarded tree would take the
        # watchdog with it (the watchdog needs only the standard library and winmetrics.py).
        interpreter = getattr(sys, "_base_executable", None) or sys.executable
        self._watchdog = subprocess.Popen(
            [interpreter, str(Path(__file__).resolve()), "watch", str(os.getpid()), str(self.scratch),
             str(self.start_free), str(self.budget_gb), str(self.floor_gb), str(self.stale_seconds)],
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print(f"[disk_guard] {self.scratch.name}: {self.start_free:.1f} GB free, floor {self.floor_gb:.0f} GB, "
              f"budget {self.budget_gb:.1f} GB, watchdog pid {self._watchdog.pid}", flush=True)
        return self

    def __exit__(self, *exc) -> None:
        self.stop_watchdog()
        if not self.keep:
            self.cleanup()

    def stop_watchdog(self) -> None:
        if self._watchdog is not None and self._watchdog.poll() is None:
            self._watchdog.terminate()
            try:
                self._watchdog.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self._watchdog.kill()
        self._watchdog = None

    # --- checks ------------------------------------------------------------------------------------------------
    def used_gb(self) -> float:
        return self.start_free - free_gb(self.base)

    def check(self, what: str = "") -> float:
        free = free_gb(self.base)
        self.min_free = min(self.min_free, free)
        used = self.start_free - free
        if free <= self.floor_gb or used >= self.budget_gb:
            raise DiskFloorReached(f"{what or 'step'}: {free:.2f} GB free (floor {self.floor_gb:.0f}), "
                                   f"used {used:.2f} of {self.budget_gb:.2f} GB budget")
        self.heartbeat()
        return free

    def heartbeat(self) -> None:
        (self.scratch / "HEARTBEAT").write_text(str(time.time()), encoding="utf-8")

    # --- cleanup -----------------------------------------------------------------------------------------------
    def cleanup(self) -> bool:
        return remove_owned(self.scratch, self.token)


def remove_owned(folder: Path, token: str) -> bool:
    """Delete `folder` only if it carries this run's marker token."""
    marker = folder / MARKER
    try:
        if marker.read_text(encoding="utf-8").strip() != token:
            print(f"[disk_guard] NOT removing {folder}: marker token differs")
            return False
    except OSError:
        print(f"[disk_guard] NOT removing {folder}: no marker")
        return False
    subprocess.run(["icacls", str(folder), "/reset", "/T", "/Q"], capture_output=True)
    shutil.rmtree("\\\\?\\" + str(folder), ignore_errors=True)
    return not folder.exists()


# --- the watchdog process --------------------------------------------------------------------------------------
def _alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
    return str(pid) in out


def watch(pid: int, scratch: Path, start_free: float, budget: float, floor: float, stale: float) -> None:
    reason = None
    last_alive_check = 0.0
    while True:
        time.sleep(1.0)
        now = time.time()
        if now - last_alive_check > 5:
            last_alive_check = now
            if not _alive(pid):
                return
        free = free_gb(scratch.parent)
        if free <= floor:
            reason = f"free space {free:.2f} GB reached the {floor:.0f} GB floor"
        elif start_free - free >= budget + min(0.5, max(0.02, 0.1 * budget)):  # backstop just past the in-process stop
            reason = f"benchmark used {start_free - free:.2f} GB, over its {budget:.2f} GB budget"
        else:
            try:
                beat = float((scratch / "HEARTBEAT").read_text(encoding="utf-8"))
                if now - beat > stale:
                    reason = f"no heartbeat for {now - beat:.0f} s (limit {stale:.0f} s)"
            except (OSError, ValueError):
                pass
        if reason:
            # Record first, then kill the benchmark tree EXCEPT this watchdog (it is the benchmark's own child,
            # so `taskkill /T` on the benchmark would kill the watchdog before it finished).
            try:
                (scratch / "WATCHDOG_REASON.txt").write_text(f"{time.ctime()}: killing pid {pid}: {reason}\n", encoding="utf-8")
            except OSError:
                pass
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from winmetrics import _children_map, process_tree
            parents = {child: parent for parent, kids in _children_map().items() for child in kids}
            spare, current = {os.getpid()}, os.getpid()
            while current in parents and parents[current] != pid:  # the watchdog and any launcher above it
                current = parents[current]
                spare.add(current)
            for victim in reversed(process_tree(pid, frozenset(spare))):  # children before parents
                subprocess.run(["taskkill", "/F", "/PID", str(victim)], capture_output=True)
            print(f"[disk_guard watchdog] killed {pid}: {reason}", flush=True)
            return


if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "watch":
    _, _, pid, scratch, start_free, budget, floor, stale = sys.argv
    watch(int(pid), Path(scratch), float(start_free), float(budget), float(floor), float(stale))
