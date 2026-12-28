"""How much of the computer reading files may use (owner's decision, 2026-12-28).

`gentle` (the default): Syami steps back while the computer is in use, on battery or short of memory, and speeds up by
itself once nobody has touched it for AWAY_SECONDS, nothing runs full screen and other programs are quiet. `fast`: as much
as helps, unless memory is short. The reading processes always run at a lower Windows priority, so other programs go first.

`settings.json` "indexing": {"speed": "gentle" | "fast"}. "Speed up now" (`boost`) holds until the current reading is done.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any

SPEEDS = ("gentle", "fast")
AWAY_SECONDS = 180.0
LOW_MEMORY_BYTES = 1024 ** 3        # free memory below which Syami slows down, whatever was chosen
BUSY_ELSEWHERE = 0.25               # share of the processors other programs use: not idle, e.g. a video being made
LOOK_SECONDS = 2.0                  # how long one look at the computer is good for
_FULL = max(1, min(10, (os.cpu_count() or 2) * 5 // 8))
_SMALL = max(1, (os.cpu_count() or 2) // 4)
_LEAST = max(1, (os.cpu_count() or 2) // 8)


@dataclass(frozen=True)
class Computer:
    """What the pace depends on. Anything that cannot be read counts as "in use"."""
    idle_seconds: float = 0.0
    on_battery: bool = False
    full_screen: bool = False
    free_memory: int | None = None
    busy_elsewhere: float = 0.0


@dataclass(frozen=True)
class Pace:
    level: str      # "full" | "gentle" | "least"
    reason: str     # "fast" | "away" | "in_use" | "battery" | "memory"
    threads: int    # for the text and image models
    readers: float  # share of the reading processes that may run at once

    @property
    def full(self) -> bool:
        return self.level == "full"


def decide(speed: str, computer: Computer) -> Pace:
    if computer.free_memory is not None and computer.free_memory < LOW_MEMORY_BYTES:
        return Pace("least", "memory", _LEAST, 0.25)
    if speed == "fast":
        return Pace("full", "fast", _FULL, 1.0)
    if computer.on_battery:
        return Pace("least", "battery", _LEAST, 0.25)
    if computer.idle_seconds >= AWAY_SECONDS and not computer.full_screen and computer.busy_elsewhere < BUSY_ELSEWHERE:
        return Pace("full", "away", _FULL, 1.0)
    return Pace("gentle", "in_use", _SMALL, 0.5)


# --- the choice -------------------------------------------------------------------------------------------------------

def _settings_path() -> Path:
    from syami.infrastructure.runtime.paths import resolve_home

    return resolve_home() / "settings.json"


def chosen_speed(path: Path | None = None) -> str:
    from syami.infrastructure.runtime import settings_file

    section = (settings_file.read(path or _settings_path()) or {}).get("indexing")
    speed = section.get("speed") if isinstance(section, dict) else None
    return speed if speed in SPEEDS else "gentle"


def choose_speed(speed: str, path: Path | None = None) -> str | None:
    """Save the choice. None on success, else why it was not saved."""
    from syami.infrastructure.runtime import settings_file

    if speed not in SPEEDS:
        raise ValueError(f"not a speed: {speed}")
    target = path or _settings_path()
    try:
        with settings_file.changing(target):
            section = (settings_file.read(target) or {}).get("indexing")
            problem = settings_file.update_section(target, "indexing", {**(section if isinstance(section, dict) else {}), "speed": speed})
    except OSError as error:
        return str(error)
    _governor.forget()
    return problem


# --- Windows ----------------------------------------------------------------------------------------------------------

def _seconds(times: Any) -> float:
    return sum((t.dwHighDateTime << 32 | t.dwLowDateTime) for t in times) / 1e7


def _process_seconds(pid: int) -> float | None:
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        made, ended, system, user = (wintypes.FILETIME() for _ in range(4))
        ok = kernel.GetProcessTimes(wintypes.HANDLE(handle), *(ctypes.byref(t) for t in (made, ended, system, user)))
        return _seconds((system, user)) if ok else None
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def lower_priority() -> None:
    """This process lets other programs go first (called in the processes that read and embed). Never raises."""
    if sys.platform == "win32":
        try:
            kernel = ctypes.WinDLL("kernel32")
            kernel.GetCurrentProcess.restype = wintypes.HANDLE
            kernel.SetPriorityClass(wintypes.HANDLE(kernel.GetCurrentProcess()), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS
        except OSError:
            pass


class _Looker:
    """Looks at the computer. Keeps the processor times of the last look, to tell what other programs use."""

    def __init__(self) -> None:
        self.helpers: set[int] = set()  # process ids of Syami's reading processes
        self._last: tuple[float, float, dict[int, float]] | None = None

    def _elsewhere(self) -> float:
        idle, system, user = (wintypes.FILETIME() for _ in range(3))
        if not ctypes.WinDLL("kernel32").GetSystemTimes(*(ctypes.byref(t) for t in (idle, system, user))):
            return 1.0
        total = _seconds((system, user))  # the system's time includes the idle time
        ours = {pid: used for pid in (os.getpid(), *self.helpers) if (used := _process_seconds(pid)) is not None}
        now = (total, total - _seconds((idle,)), ours)
        last, self._last = self._last, now
        if last is None or now[0] <= last[0]:
            return 1.0
        mine = sum(used - last[2].get(pid, used) for pid, used in ours.items())
        return max(0.0, now[1] - last[1] - mine) / (now[0] - last[0])

    def __call__(self) -> Computer:
        if sys.platform != "win32":
            return Computer()
        from syami.infrastructure.llm.system import memory_status

        class LastInput(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        class Power(ctypes.Structure):
            _fields_ = [("line", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                        ("left", wintypes.DWORD), ("full", wintypes.DWORD)]
        try:
            kernel, user = ctypes.WinDLL("kernel32"), ctypes.WinDLL("user32")
            touched = LastInput(ctypes.sizeof(LastInput), 0)
            idle = 0.0
            if user.GetLastInputInfo(ctypes.byref(touched)):
                idle = ((kernel.GetTickCount() - touched.dwTime) & 0xFFFFFFFF) / 1000
            power = Power()
            battery = bool(kernel.GetSystemPowerStatus(ctypes.byref(power))) and (power.line == 0 or power.saver == 1)
            state = ctypes.c_int(0)
            # 2: a full-screen program, 3: full-screen Direct3D, 4: presentation mode
            asked = ctypes.WinDLL("shell32").SHQueryUserNotificationState(ctypes.byref(state)) == 0
            memory = memory_status()
            return Computer(idle, battery, asked and state.value in (2, 3, 4), memory.available_bytes if memory else None, self._elsewhere())
        except OSError:
            return Computer()


class Governor:
    """The pace now: looks at the computer at most every LOOK_SECONDS."""

    def __init__(self, look: Any = None, speed: Any = None):
        self._look = look or _Looker()
        self._speed = speed or chosen_speed
        self._lock = threading.Lock()
        self._pace: Pace | None = None
        self._until = 0.0
        self.boosted = False

    def forget(self) -> None:
        with self._lock:
            self._until = 0.0

    def boost(self, on: bool) -> None:
        self.boosted = on
        self.forget()

    def helper(self, pid: int | None, running: bool) -> None:
        """A reading process of Syami's started or ended: its work is not another program's."""
        helpers = getattr(self._look, "helpers", None)
        if helpers is not None and pid is not None:
            with self._lock:
                (helpers.add if running else helpers.discard)(pid)

    def now(self) -> Pace:
        with self._lock:
            if self._pace is None or time.monotonic() >= self._until:
                self._pace = decide("fast" if self.boosted else self._speed(), self._look())
                self._until = time.monotonic() + LOOK_SECONDS
            return self._pace


_governor = Governor()
now, boost, helper = _governor.now, _governor.boost, _governor.helper


def boosted() -> bool:
    return _governor.boosted
