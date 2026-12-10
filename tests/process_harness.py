"""Real-process crash-test harness (Group 1, G1.0). Windows only.

Starts Syami's indexing in child processes (tests/process_child.py) against a scratch SYAMI_HOME, stops them at
named barriers (syami.infrastructure.runtime.test_barrier), kills the whole process tree without any graceful
shutdown (`taskkill /T /F`, i.e. TerminateProcess on every process in the tree, the isolated extraction child
included), and starts fresh processes through the same path to observe recovery. It never edits a database,
expires a lease or deletes index files by hand: whatever recovery happens is the product's own.

    child = SyamiChild(run_dir, home, "a", stop_at=["admitted"], skip=2).start("cycle")
    child.wait_reached("admitted")        # the third document's admission is committed; the child waits
    killed = child.kill()                 # every pid of its tree, verified gone
    SyamiChild(run_dir, home, "b").start("cycle").wait()   # the restart

Diagnostics: each child writes stdout and stderr to `<run_dir>/<name>.log`; a timeout raises `HarnessError`
with the log tail and the barrier files present, so a failure says where the child was.
"""
from __future__ import annotations

from collections.abc import Iterable
import ctypes
import ctypes.wintypes as wt
from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CHILD = ROOT / "tests" / "process_child.py"

_spec = importlib.util.spec_from_file_location("_syami_winmetrics", ROOT / "eval" / "indexing" / "winmetrics.py")
winmetrics = sys.modules.get("_syami_winmetrics") or importlib.util.module_from_spec(_spec)  # standard library only
if "_syami_winmetrics" not in sys.modules:
    sys.modules["_syami_winmetrics"] = winmetrics  # dataclasses look their module up while executing it
    _spec.loader.exec_module(winmetrics)  # type: ignore[union-attr]

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_QUERY = 0x1000  # PROCESS_QUERY_LIMITED_INFORMATION
_STILL_ACTIVE = 259


class HarnessError(AssertionError):
    """The child did not do what the test waited for; the message carries the diagnostics."""


def pid_alive(pid: int) -> bool:
    handle = _k32.OpenProcess(_QUERY, False, pid)
    if not handle:
        return False
    try:
        code = wt.DWORD()
        return bool(_k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == _STILL_ACTIVE
    finally:
        _k32.CloseHandle(handle)


def _handle_alive(handle) -> bool:
    """Whether the process behind an open handle still runs (False for a handle that could not be opened)."""
    if not handle:
        return False
    code = wt.DWORD()
    return bool(_k32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == _STILL_ACTIVE


def process_tree(pid: int) -> list[int]:
    """pid and every descendant (Toolhelp32 snapshot), parents first."""
    return winmetrics.process_tree(pid)


@dataclass
class ChildResult:
    returncode: int
    output: str
    result: dict | None  # the child's final JSON line, when it finished normally


class SyamiChild:
    def __init__(self, run_dir: Path, home: Path, name: str, stop_at: Iterable[str] = (), skip: int = 0,
                 barrier_timeout: float = 120.0, extra_env: dict[str, str] | None = None):
        self.run_dir, self.home, self.name = Path(run_dir), Path(home), name
        self.extra_env = dict(extra_env or {})
        self.stop_at, self.skip, self.barrier_timeout = list(stop_at), skip, barrier_timeout
        self.barrier_dir = self.run_dir / f"barriers_{name}"
        self.log_path = self.run_dir / f"{name}.log"
        self.process: subprocess.Popen | None = None
        self._log = None

    # --- starting and stopping -----------------------------------------------------------------------------------
    def environment(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("SYAMI_TEST_BARRIER")}
        env["SYAMI_HOME"] = str(self.home)
        env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), str(ROOT), str(ROOT / "eval")])
        env["PYTHONUNBUFFERED"] = "1"
        env.update(self.extra_env)
        if self.stop_at:
            self.barrier_dir.mkdir(parents=True, exist_ok=True)
            env["SYAMI_TEST_BARRIER_DIR"] = str(self.barrier_dir)
            env["SYAMI_TEST_BARRIERS"] = ",".join(self.stop_at)
            env["SYAMI_TEST_BARRIER_SKIP"] = str(self.skip)
            env["SYAMI_TEST_BARRIER_TIMEOUT"] = str(self.barrier_timeout)
        return env

    def start(self, mode: str, *args: str) -> "SyamiChild":
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self._log = open(self.log_path, "ab")
        self._log.write(f"--- {mode} {' '.join(args)} at {time.strftime('%H:%M:%S')}\n".encode())
        self._log.flush()
        self.process = subprocess.Popen([sys.executable, str(CHILD), str(self.home), mode, *args], cwd=str(ROOT),
                                        env=self.environment(), stdout=self._log, stderr=subprocess.STDOUT,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return self

    @property
    def pid(self) -> int:
        assert self.process is not None, "not started"
        return self.process.pid

    def wait(self, timeout: float = 180.0) -> ChildResult:
        assert self.process is not None, "not started"
        try:
            code = self.process.wait(timeout)
        except subprocess.TimeoutExpired:
            self.kill()
            raise HarnessError(f"{self.name}: did not finish within {timeout:.0f} s\n{self.diagnostics()}")
        self._close_log()
        output = self.output()
        result = None
        for line in reversed(output.splitlines()):
            if line.startswith("{") and '"mode"' in line:
                try:
                    result = json.loads(line)
                except ValueError:
                    pass
                break
        return ChildResult(code, output, result)

    def kill(self, settle_seconds: float = 15.0) -> list[int]:
        """Terminate the child's whole tree with no graceful shutdown; return the pids, all verified gone."""
        assert self.process is not None, "not started"
        tree = process_tree(self.pid)
        # Handles to the processes themselves: a pid can be reused by a new process during the wait below.
        handles = {pid: _k32.OpenProcess(_QUERY, False, pid) for pid in tree}
        try:
            subprocess.run(["taskkill", "/PID", str(self.pid), "/T", "/F"], capture_output=True)
            for pid in tree:  # anything taskkill missed (e.g. re-parented while it walked the tree)
                if _handle_alive(handles[pid]):
                    subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
            deadline = time.monotonic() + settle_seconds
            while any(_handle_alive(handle) for handle in handles.values()):
                if time.monotonic() >= deadline:
                    alive = [pid for pid, handle in handles.items() if _handle_alive(handle)]
                    raise HarnessError(f"{self.name}: processes {alive} survived the kill\n{self.diagnostics()}")
                time.sleep(0.05)
        finally:
            for handle in handles.values():
                if handle:
                    _k32.CloseHandle(handle)
        try:
            self.process.wait(settle_seconds)
        except subprocess.TimeoutExpired:
            raise HarnessError(f"{self.name}: Popen did not observe the exit\n{self.diagnostics()}")
        self._close_log()
        return tree

    def _close_log(self) -> None:
        if self._log is not None:
            self._log.close()
            self._log = None

    # --- barriers --------------------------------------------------------------------------------------------------
    def reached_count(self, barrier: str) -> int:
        total = 0
        for path in self.barrier_dir.glob(f"{barrier}.*.reached"):
            try:
                total += int(path.read_text(encoding="ascii") or "0")
            except (OSError, ValueError):
                pass
        return total

    def wait_reached(self, barrier: str, count: int | None = None, timeout: float = 120.0) -> None:
        """Wait until the child is held at `barrier` (by default: the first arrival after the skipped ones)."""
        assert barrier in self.stop_at, f"{barrier} is not one of this child's barriers"
        wanted = count if count is not None else self.skip + 1
        deadline = time.monotonic() + timeout
        while self.reached_count(barrier) < wanted:
            if self.process is not None and self.process.poll() is not None:
                raise HarnessError(f"{self.name}: exited ({self.process.returncode}) before reaching {barrier} "
                                   f"#{wanted}\n{self.diagnostics()}")
            if time.monotonic() >= deadline:
                raise HarnessError(f"{self.name}: {barrier} #{wanted} not reached within {timeout:.0f} s\n"
                                   f"{self.diagnostics()}")
            time.sleep(0.02)

    def release(self, barrier: str) -> None:
        (self.barrier_dir / f"{barrier}.release").write_text("go", encoding="ascii")

    # --- events (JSON lines the child prints, process_child._event) --------------------------------------------------
    def events(self, name: str | None = None) -> list[dict]:
        found = []
        for line in self.output().splitlines():
            if line.startswith('{"event"'):
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if name is None or event.get("event") == name:
                    found.append(event)
        return found

    def wait_event(self, name: str, timeout: float = 120.0, where=lambda event: True) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            for event in self.events(name):
                if where(event):
                    return event
            if self.process is not None and self.process.poll() is not None:
                raise HarnessError(f"{self.name}: exited ({self.process.returncode}) before event {name}\n"
                                   f"{self.diagnostics()}")
            if time.monotonic() >= deadline:
                raise HarnessError(f"{self.name}: no event {name} within {timeout:.0f} s\n{self.diagnostics()}")
            time.sleep(0.02)

    # --- diagnostics -----------------------------------------------------------------------------------------------
    def output(self) -> str:
        try:
            return self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def diagnostics(self, tail: int = 40) -> str:
        barriers = sorted(p.name for p in self.barrier_dir.glob("*")) if self.barrier_dir.exists() else []
        lines = self.output().splitlines()[-tail:]
        return f"barrier files: {barriers}\nlog tail ({self.log_path}):\n" + "\n".join(lines)


def setup_home(run_dir: Path, home: Path, folder: Path) -> None:
    """Create a data folder with `folder` indexed, through the product's own calls, in a child process (so the
    test process never opens the store before the children do)."""
    result = SyamiChild(run_dir, home, "setup").start("setup", str(folder)).wait(120)
    if result.returncode != 0:
        raise HarnessError(f"setup failed ({result.returncode}):\n{result.output[-3000:]}")


def write_text_files(folder: Path, count: int, words: int = 120, seed: int = 7) -> list[Path]:
    """`count` small, distinct .txt files (each starts with its own unique word, e.g. uniqueword0003)."""
    import random

    rng = random.Random(seed)
    vocabulary = ["kalman", "filter", "budget", "reserve", "storage", "lattice", "harbour", "violet", "ember",
                  "quartz", "meadow", "signal", "orbit", "cobalt", "saffron", "tundra", "garnet", "willow"]
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for number in range(count):
        path = folder / f"note_{number:04}.txt"
        path.write_text(f"uniqueword{number:04} " + " ".join(rng.choice(vocabulary) for _ in range(words)),
                        encoding="utf-8")
        paths.append(path)
    return paths


def database_state(home: Path) -> dict:
    """What SQLite and LanceDB say now, read in this process (open, read, close), for assertions and reports.

    - status: documents by processing_status;
    - processing_ids: documents still claimed;
    - live_missing: completed documents whose live filename version is absent from LanceDB;
    - unadmitted_versions: LanceDB versions that are not the SQLite live version (leftovers), per document;
    - inconsistencies: find_inconsistencies kinds (what the reconciler would repair).
    """
    from syami.application.consistency import find_inconsistencies
    from syami.application.index_registry import active_store
    from syami.infrastructure.database.db import get_connection

    db = home / "syami.db"
    connection = get_connection(db)
    try:
        rows = [dict(row) for row in connection.execute(
            "SELECT id, processing_status, indexed_chunk_version, indexed_filename_version FROM documents "
            "WHERE deleted_at IS NULL ORDER BY id")]
    finally:
        connection.close()
    store = active_store(db)
    summary = store.version_summary() if store is not None else {}
    status: dict[str, int] = {}
    for row in rows:
        status[row["processing_status"]] = status.get(row["processing_status"], 0) + 1
    unadmitted: dict[int, int] = {}
    missing = []
    for row in rows:
        entry = summary.get(row["id"], {"chunks": {}, "filenames": {}})
        live = {row["indexed_chunk_version"], row["indexed_filename_version"]} - {None}
        extra = (set(entry["chunks"]) | set(entry["filenames"])) - live
        if extra:
            unadmitted[row["id"]] = len(extra)
        if row["processing_status"] == "completed" and row["indexed_filename_version"] not in entry["filenames"]:
            missing.append(row["id"])
    return {"documents": len(rows), "status": status,
            "processing_ids": [row["id"] for row in rows if row["processing_status"] == "processing"],
            "live_missing": missing, "unadmitted_versions": unadmitted,
            "inconsistencies": sorted({item.kind for item in find_inconsistencies(db, store)}) if store else []}
