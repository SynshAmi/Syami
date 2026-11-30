"""Timing and resource measurement helpers (S3a task 8; E13, E15)."""
from collections.abc import Sequence
import csv
import ctypes
import io
import subprocess
import sys


def percentile(values: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile, q in [0, 100]."""
    if not values:
        raise ValueError("No values.")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q / 100.0
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


def latency_summary(milliseconds: Sequence[float]) -> dict[str, float]:
    return {
        "n": len(milliseconds),
        "p50_ms": percentile(milliseconds, 50),
        "p90_ms": percentile(milliseconds, 90),
        "p95_ms": percentile(milliseconds, 95),
        "max_ms": max(milliseconds),
    }


def process_rss_mb() -> float | None:
    """Resident set (working set) of this process, in MB; None where unsupported."""
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        kernel32, psapi = ctypes.windll.kernel32, ctypes.windll.psapi
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            return counters.WorkingSetSize / 2**20
        return None
    try:
        import resource

        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    except ImportError:
        return None


def process_memory_mb(image_name: str) -> float | None:
    """Total memory of processes with this image name (Windows tasklist); e.g. 'ollama.exe'."""
    if sys.platform != "win32":
        return None
    try:
        output = subprocess.run(
            ["tasklist", "/fo", "csv", "/nh", "/fi", f"IMAGENAME eq {image_name}"],
            capture_output=True, text=True, timeout=10, check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    total = 0.0
    for row in csv.reader(io.StringIO(output)):
        if len(row) >= 5 and row[0].lower().startswith(image_name.lower()[:8]):
            total += float(row[4].replace("K", "").replace(",", "").replace(".", "").strip() or 0) / 1024
    return total or None


def gpu_memory_used_mb() -> float | None:
    """Device-wide GPU memory in use (nvidia-smi); None without an NVIDIA GPU."""
    try:
        output = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10, check=False,
        ).stdout.strip()
        return float(output.splitlines()[0]) if output else None
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
