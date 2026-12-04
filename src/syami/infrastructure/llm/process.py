"""A child process bound to Syami's lifetime (D-072; ASSISTANT_TASKS_MODELS §13.3).

The process is created **suspended**, assigned to a kill-on-close Windows Job Object, and only then
resumed, so it cannot run (or start anything) before it is bound. When Syami exits, however it exits,
Windows closes the job handle and ends the process (M1: gone within 0.05 s of the parent's death).
Outside Windows the process is started normally.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
from typing import IO, Any

CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
TH32CS_SNAPTHREAD = 0x00000004
THREAD_SUSPEND_RESUME = 0x0002


class JobError(OSError):
    """The process could not be bound to a job; it was not left running."""


if sys.platform == "win32":
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    _kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _kernel32.OpenThread.restype = wintypes.HANDLE
    _kernel32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.ResumeThread.argtypes = [wintypes.HANDLE]
    _kernel32.ResumeThread.restype = wintypes.DWORD

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in ("r", "w", "o", "rb", "wb", "ob")]

    class _BasicLimits(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class _ThreadEntry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ThreadID", wintypes.DWORD),
                    ("th32OwnerProcessID", wintypes.DWORD), ("tpBasePri", wintypes.LONG),
                    ("tpDeltaPri", wintypes.LONG), ("dwFlags", wintypes.DWORD)]

    _kernel32.Thread32First.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]
    _kernel32.Thread32Next.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ThreadEntry)]


def _kill_on_close_job() -> int:
    job = _kernel32.CreateJobObjectW(None, None)
    if not job:
        raise JobError(ctypes.get_last_error(), "CreateJobObject failed")
    limits = _ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not _kernel32.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                                             ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.get_last_error()
        _kernel32.CloseHandle(job)
        raise JobError(error, "SetInformationJobObject failed")
    return job


def _resume(pid: int) -> int:
    """Resume every thread of a suspended process (it has one). Returns how many were resumed."""
    snapshot = _kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0)
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        raise JobError(ctypes.get_last_error(), "CreateToolhelp32Snapshot failed")
    resumed = 0
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(entry)
        more = _kernel32.Thread32First(snapshot, ctypes.byref(entry))
        while more:
            if entry.th32OwnerProcessID == pid:
                thread = _kernel32.OpenThread(THREAD_SUSPEND_RESUME, False, entry.th32ThreadID)
                if thread:
                    if _kernel32.ResumeThread(thread) != 0xFFFFFFFF:
                        resumed += 1
                    _kernel32.CloseHandle(thread)
            more = _kernel32.Thread32Next(snapshot, ctypes.byref(entry))
    finally:
        _kernel32.CloseHandle(snapshot)
    return resumed


class JobProcess:
    """A running child and the job that ends it with Syami."""

    def __init__(self, process: subprocess.Popen, job: int | None):
        self.process = process
        self._job = job

    @property
    def pid(self) -> int:
        return self.process.pid

    def poll(self) -> int | None:
        return self.process.poll()

    def stop(self, timeout: float = 5.0) -> None:
        """End the process (TerminateProcess: the server keeps no state to flush) and close the job."""
        try:
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout)
                except subprocess.TimeoutExpired:
                    self.process.kill()
        finally:
            self.close_job()

    def close_job(self) -> None:
        if self._job is not None and sys.platform == "win32":
            _kernel32.CloseHandle(self._job)  # kill-on-close: anything still in the job ends now
        self._job = None


def start_in_job(args: list[str], *, stdout: IO[Any] | int | None = None, stderr: IO[Any] | int | None = None,
                 cwd: str | None = None) -> JobProcess:
    """Start `args` bound to Syami's lifetime (see the module notes). Raises OSError if it cannot start,
    JobError if it cannot be bound (it is then ended, never left running unbound)."""
    if sys.platform != "win32":
        return JobProcess(subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, cwd=cwd), None)
    job = _kill_on_close_job()
    try:
        process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, cwd=cwd,
                                   creationflags=CREATE_SUSPENDED | CREATE_NO_WINDOW)
    except OSError:
        _kernel32.CloseHandle(job)
        raise
    handle = int(process._handle)  # type: ignore[attr-defined]  # the Popen's process handle
    if not _kernel32.AssignProcessToJobObject(job, handle):
        error = ctypes.get_last_error()
        process.kill()
        _kernel32.CloseHandle(job)
        raise JobError(error, "AssignProcessToJobObject failed")
    if _resume(process.pid) == 0:
        process.kill()
        _kernel32.CloseHandle(job)
        raise JobError(0, "the process could not be resumed")
    return JobProcess(process, job)
