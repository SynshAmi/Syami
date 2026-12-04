"""Physical memory, for the LLM's load check and the 8 GB policy (D-074, ASSISTANT_TASKS_MODELS §14).
Windows' GlobalMemoryStatusEx; no new dependency."""
from __future__ import annotations

import ctypes
from dataclasses import dataclass
import sys


@dataclass(frozen=True)
class Memory:
    total_bytes: int
    available_bytes: int


def memory_status() -> Memory | None:
    """Total and available physical memory, or None where it cannot be read."""
    if sys.platform != "win32":
        return None

    class _Status(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = _Status()
    status.dwLength = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return Memory(int(status.ullTotalPhys), int(status.ullAvailPhys))
