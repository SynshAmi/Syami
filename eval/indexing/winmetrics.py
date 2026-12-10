"""Windows process-tree measurements for the S0 indexing baseline (no third-party dependency).

Samples a process and all of its descendants (extraction and model children included):
private bytes, working set, CPU time and I/O counters, via Toolhelp32, OpenProcess,
GetProcessMemoryInfo, GetProcessTimes and GetProcessIoCounters.

Used only by the evaluation scripts in eval/indexing; nothing in src/ depends on it.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import threading
import time
from dataclasses import dataclass, field

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_psapi = ctypes.WinDLL("psapi", use_last_error=True)

TH32CS_SNAPPROCESS = 0x00000002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_VM_READ = 0x0010
INVALID_HANDLE_VALUE = wt.HANDLE(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", wt.WCHAR * 260)]


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in
                ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                 "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


_k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(wt.FILETIME)] * 4
_k32.GetProcessIoCounters.argtypes = [wt.HANDLE, ctypes.POINTER(IO_COUNTERS)]
_psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wt.DWORD]


def _children_map() -> dict[int, list[int]]:
    snapshot = _k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        return {}
    tree: dict[int, list[int]] = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(entry)
        ok = _k32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            tree.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
            ok = _k32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        _k32.CloseHandle(snapshot)
    return tree


def _created_at(pid: int) -> int | None:
    """The process's creation time (FILETIME ticks), or None if it cannot be opened (gone, or not ours)."""
    handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        creation, exit_, kernel, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        if not _k32.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_), ctypes.byref(kernel),
                                    ctypes.byref(user)):
            return None
        return (creation.dwHighDateTime << 32) | creation.dwLowDateTime
    finally:
        _k32.CloseHandle(handle)


def process_tree(root_pid: int, exclude: frozenset[int] = frozenset()) -> list[int]:
    """root_pid and its descendants, leaving out any pid in `exclude` and that pid's own subtree.

    Windows reuses process ids and keeps a process's parent id after the parent exits, so a process started
    long ago can name, as its "parent", a pid that now belongs to one of ours. A child is followed only if it
    was created after its parent (and both can be opened): otherwise an unrelated process would be listed,
    killed and then reported as having survived."""
    tree = _children_map()
    seen, stack = [], [root_pid]
    created = {root_pid: _created_at(root_pid)}
    while stack:
        pid = stack.pop()
        if pid in seen or pid in exclude:
            continue
        seen.append(pid)
        parent_time = created.get(pid)
        for child in tree.get(pid, []):
            child_time = _created_at(child)
            if parent_time is None or child_time is None or child_time < parent_time:
                continue  # not provably a descendant: a reused parent pid
            created[child] = child_time
            stack.append(child)
    return seen


def _filetime(ft: wt.FILETIME) -> float:
    return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7


@dataclass
class ProcessSample:
    pid: int
    private_bytes: int = 0
    working_set: int = 0
    peak_working_set: int = 0
    cpu_seconds: float = 0.0
    read_bytes: int = 0
    write_bytes: int = 0


def sample_process(pid: int) -> ProcessSample | None:
    handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        handle = _k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
    try:
        s = ProcessSample(pid)
        mem = PROCESS_MEMORY_COUNTERS_EX()
        mem.cb = ctypes.sizeof(mem)
        if _psapi.GetProcessMemoryInfo(handle, ctypes.byref(mem), mem.cb):
            s.private_bytes, s.working_set, s.peak_working_set = mem.PrivateUsage, mem.WorkingSetSize, mem.PeakWorkingSetSize
        creation, exit_, kernel, user = wt.FILETIME(), wt.FILETIME(), wt.FILETIME(), wt.FILETIME()
        if _k32.GetProcessTimes(handle, ctypes.byref(creation), ctypes.byref(exit_), ctypes.byref(kernel), ctypes.byref(user)):
            s.cpu_seconds = _filetime(kernel) + _filetime(user)
        io = IO_COUNTERS()
        if _k32.GetProcessIoCounters(handle, ctypes.byref(io)):
            s.read_bytes, s.write_bytes = io.ReadTransferCount, io.WriteTransferCount
        return s
    finally:
        _k32.CloseHandle(handle)


@dataclass
class TreeTotals:
    processes: int
    private_bytes: int
    working_set: int
    cpu_seconds: float
    read_bytes: int
    write_bytes: int


def sample_tree(root_pid: int) -> TreeTotals:
    samples = [s for s in (sample_process(p) for p in process_tree(root_pid)) if s is not None]
    return TreeTotals(len(samples), sum(s.private_bytes for s in samples), sum(s.working_set for s in samples),
                      sum(s.cpu_seconds for s in samples), sum(s.read_bytes for s in samples),
                      sum(s.write_bytes for s in samples))


@dataclass
class TreeSampler:
    """Background sampler: peak private bytes / working set of the whole tree, and per-process
    cumulative CPU and I/O (children that exit keep their last sample, so their work is counted)."""
    root_pid: int
    interval: float = 0.25
    exclude: set[int] = field(default_factory=set)
    peak_private: int = 0
    peak_working_set: int = 0
    peak_processes: int = 0
    _last: dict[int, ProcessSample] = field(default_factory=dict)
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _base: dict[int, ProcessSample] = field(default_factory=dict)

    def start(self) -> "TreeSampler":
        for pid in process_tree(self.root_pid, frozenset(self.exclude)):
            s = sample_process(pid)
            if s is not None:
                self._base[pid] = s
        self._thread = threading.Thread(target=self._run, daemon=True, name="TreeSampler")
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.is_set():
            self.tick()
            self._stop.wait(self.interval)

    def tick(self) -> None:
        samples = [s for s in (sample_process(p) for p in process_tree(self.root_pid, frozenset(self.exclude))) if s is not None]
        for s in samples:
            self._last[s.pid] = s
        self.peak_private = max(self.peak_private, sum(s.private_bytes for s in samples))
        self.peak_working_set = max(self.peak_working_set, sum(s.working_set for s in samples))
        self.peak_processes = max(self.peak_processes, len(samples))

    def stop(self) -> dict[str, float]:
        self.tick()
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

        def delta(attr: str) -> float:
            total = 0.0
            for pid, s in self._last.items():
                base = self._base.get(pid)
                total += getattr(s, attr) - (getattr(base, attr) if base else 0)
            return total

        return {"peak_private_mb": self.peak_private / 2**20, "peak_working_set_mb": self.peak_working_set / 2**20,
                "peak_processes": self.peak_processes, "cpu_seconds": delta("cpu_seconds"),
                "read_mb": delta("read_bytes") / 2**20, "write_mb": delta("write_bytes") / 2**20}


def machine_info() -> dict[str, str]:
    import os
    import platform
    import sqlite3
    import sys

    info = {"python": sys.version.split()[0], "platform": platform.platform(), "sqlite": sqlite3.sqlite_version,
            "cpu_count": str(os.cpu_count())}
    try:
        import lancedb
        import pyarrow
        info["lancedb"], info["pyarrow"] = lancedb.__version__, pyarrow.__version__
    except Exception:
        pass
    try:
        import torch
        info["torch"], info["torch_threads"] = torch.__version__, str(torch.get_num_threads())
    except Exception:
        pass

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", wt.DWORD), ("dwMemoryLoad", wt.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    if _k32.GlobalMemoryStatusEx(ctypes.byref(status)):
        info["ram_gb"] = f"{status.ullTotalPhys / 2**30:.1f}"
        info["ram_available_gb_at_start"] = f"{status.ullAvailPhys / 2**30:.1f}"
    return info
