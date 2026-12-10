"""Benchmark storage measurement to the specification in docs/indexing/SYAMI_GROUP_1_REPOSITORY_AUDIT.md §3.4
(Group 1, G1.0). Evaluation only: nothing in src/ uses it, and it never writes to what it measures.

**Boundaries.** One walk of a Syami data folder (SYAMI_HOME, or a bare LanceDB folder) puts every file in exactly
one category; links and junctions are never followed:
- `sqlite_main` (syami.db), `sqlite_wal` (-wal), `sqlite_shm` (-shm), `sqlite_journal` (-journal);
- per index folder (lancedb, lancedb-<id>) and per table (`chunks.lance`, `documents.lance`): `data`
  (data/*.lance: vectors, text and metadata together), `deletions` (_deletions), `manifests` (_versions),
  `transactions` (_transactions), `indices` (_indices; Syami creates only full-text indexes, no vector index,
  so today this is all full-text), `other`;
- `models`, `model_staging`, `temporary` (*.tmp, *.part and LanceDB staging files anywhere outside the index
  tables), `logs`, `other`.

**Two metrics per file:** `logical` = file length (st_size); `allocated` = the space the file system reserved
(Windows `GetFileInformationByHandleEx(FileStandardInfo).AllocationSize`; resident files report 0; when it
cannot be read the cluster-rounded length is used and counted in `allocated_estimated_files`).

**Units:** every size is an integer number of bytes. `units(n)` adds MiB (2^20) and decimal MB (10^6), both
named; "MB" is never used for MiB.

Live versus retained (LanceDB): `live_data` = `stats()["total_bytes"]` of each table (the current version's data
files); `retained_data_estimate` = the `data` category minus live, labelled an estimate. Commits per table =
the table's latest version number (each commit makes one version; creation is version 1).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
from pathlib import Path
import sqlite3
import threading
import time

INDEX_PARTS = ("data", "deletions", "manifests", "transactions", "indices", "other")
TOP_CATEGORIES = ("sqlite_main", "sqlite_wal", "sqlite_shm", "sqlite_journal", "models", "model_staging",
                  "temporary", "logs", "other")


def units(n: int) -> dict:
    return {"bytes": int(n), "MiB": round(n / 2**20, 3), "MB": round(n / 1e6, 3)}


# --- allocated size (Windows) --------------------------------------------------------------------------------------
class _FILE_STANDARD_INFO(ctypes.Structure):
    _fields_ = [("AllocationSize", ctypes.c_longlong), ("EndOfFile", ctypes.c_longlong),
                ("NumberOfLinks", wt.DWORD), ("DeletePending", ctypes.c_ubyte), ("Directory", ctypes.c_ubyte)]


if os.name == "nt":
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateFileW.restype = wt.HANDLE
    _k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
    _k32.GetFileInformationByHandleEx.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
    _k32.CloseHandle.argtypes = [wt.HANDLE]
_INVALID = wt.HANDLE(-1).value
_FILE_READ_ATTRIBUTES, _SHARE_ALL, _OPEN_EXISTING = 0x80, 0x7, 3
_FLAGS = 0x02000000 | 0x00200000  # FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT


def allocated_size(path: str) -> int | None:
    """Bytes the file system has allocated to the file, or None when it cannot be read."""
    if os.name != "nt":
        try:
            return os.stat(path, follow_symlinks=False).st_blocks * 512  # type: ignore[attr-defined]
        except (OSError, AttributeError):
            return None
    handle = _k32.CreateFileW("\\\\?\\" + os.path.abspath(path), _FILE_READ_ATTRIBUTES, _SHARE_ALL, None,
                              _OPEN_EXISTING, _FLAGS, None)
    if handle in (None, _INVALID):
        return None
    try:
        info = _FILE_STANDARD_INFO()
        if not _k32.GetFileInformationByHandleEx(handle, 1, ctypes.byref(info), ctypes.sizeof(info)):
            return None
        return int(info.AllocationSize)
    finally:
        _k32.CloseHandle(handle)


def volume_info(path: Path) -> dict:
    """File system name, cluster size and drive type of the volume holding `path`."""
    from syami.infrastructure.runtime.storage_accounting import cluster_size

    info: dict = {"cluster_bytes": cluster_size(path)}
    if os.name != "nt":
        return info
    root = os.path.splitdrive(str(Path(path).absolute()))[0] + "\\"
    name, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
    serial, length, flags = wt.DWORD(), wt.DWORD(), wt.DWORD()
    if ctypes.windll.kernel32.GetVolumeInformationW(root, name, 261, ctypes.byref(serial), ctypes.byref(length),
                                                    ctypes.byref(flags), fs, 261):
        info["filesystem"] = fs.value
    kinds = {2: "removable", 3: "fixed", 4: "remote", 5: "cdrom", 6: "ramdisk"}
    info["drive_type"] = kinds.get(ctypes.windll.kernel32.GetDriveTypeW(root), "unknown")
    return info


# --- the walk --------------------------------------------------------------------------------------------------------
class Usage:
    __slots__ = ("files", "logical", "allocated", "estimated")

    def __init__(self):
        self.files = self.logical = self.allocated = self.estimated = 0

    def add(self, logical: int, allocated: int | None, cluster: int) -> None:
        self.files += 1
        self.logical += logical
        if allocated is None:
            self.estimated += 1
            allocated = -(-logical // cluster) * cluster
        self.allocated += allocated

    def as_dict(self) -> dict:
        return {"files": self.files, "logical": units(self.logical), "allocated": units(self.allocated),
                "allocated_estimated_files": self.estimated}


def _is_index_folder(name: str) -> bool:
    lowered = name.lower()
    return lowered == "lancedb" or lowered.startswith("lancedb-")


def _index_part(below_table: tuple[str, ...]) -> str:
    folders = [part.lower() for part in below_table[:-1]]
    if not folders:
        return "other"
    return {"data": "data", "_deletions": "deletions", "_versions": "manifests", "_transactions": "transactions",
            "_indices": "indices"}.get(folders[0], "other")


def _top_category(parts: tuple[str, ...]) -> str:
    name = parts[-1].lower()
    if len(parts) == 1 and name == "syami.db":
        return "sqlite_main"
    if len(parts) == 1 and name in ("syami.db-wal", "syami.db-shm", "syami.db-journal"):
        return "sqlite_" + name.rsplit("-", 1)[1]
    if parts[0].lower() == "models":
        return "model_staging" if len(parts) > 1 and parts[1].startswith(".staging-") else "models"
    if parts[0].lower() == "logs":
        return "logs"
    if name.endswith((".tmp", ".part")):
        return "temporary"
    return "other"


def measure(root: Path, allocated: bool = True, index_root_name: str | None = None) -> dict:
    """Walk `root` once. With `index_root_name`, `root` itself is a bare index folder of that name."""
    root = Path(root)
    started = time.perf_counter()
    cluster = volume_info(root)["cluster_bytes"] if root.exists() else 4096
    top = {name: Usage() for name in TOP_CATEGORIES}
    indexes: dict[str, dict[str, dict[str, Usage]]] = {}
    index_extra: dict[str, Usage] = {}
    stack: list[tuple[Path, tuple[str, ...]]] = [(root, (index_root_name,) if index_root_name else ())]
    unreadable = 0
    while stack:
        folder, prefix = stack.pop()
        try:
            iterator = os.scandir(folder)
        except OSError:
            unreadable += 1
            continue
        with iterator:
            for entry in iterator:
                parts = prefix + (entry.name,)
                try:
                    if entry.is_symlink() or (hasattr(entry, "is_junction") and entry.is_junction()):
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        stack.append((Path(entry.path), parts))
                        continue
                    size = entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue  # replaced while walking (LanceDB rewrites files): not counted
                alloc = allocated_size(entry.path) if allocated else None
                if len(parts) > 1 and _is_index_folder(parts[0]):
                    if len(parts) > 2 and parts[1].lower().endswith(".lance"):
                        table = indexes.setdefault(parts[0], {}).setdefault(
                            parts[1][:-len(".lance")], {p: Usage() for p in INDEX_PARTS})
                        table[_index_part(parts[2:])].add(size, alloc, cluster)
                    else:
                        index_extra.setdefault(parts[0], Usage()).add(size, alloc, cluster)
                else:
                    top[_top_category(parts)].add(size, alloc, cluster)
    report = {"root": str(root), "exists": root.exists(), "walk_seconds": round(time.perf_counter() - started, 3),
              "unreadable_folders": unreadable, "allocated_metric": "AllocationSize" if allocated else "cluster",
              "cluster_bytes": cluster, "categories": {k: v.as_dict() for k, v in top.items()}, "indexes": {}}
    totals = Usage()
    for usage in top.values():
        _merge(totals, usage)
    for folder, tables in indexes.items():
        folder_total = Usage()
        out = {"tables": {}}
        for table, parts in tables.items():
            table_total = Usage()
            for usage in parts.values():
                _merge(table_total, usage)
            _merge(folder_total, table_total)
            out["tables"][table] = {**{k: v.as_dict() for k, v in parts.items()}, "total": table_total.as_dict()}
        if folder in index_extra:
            out["outside_tables"] = index_extra[folder].as_dict()
            _merge(folder_total, index_extra[folder])
        out["total"] = folder_total.as_dict()
        report["indexes"][folder] = out
        _merge(totals, folder_total)
    for folder, usage in index_extra.items():
        if folder not in indexes:
            report["indexes"][folder] = {"tables": {}, "outside_tables": usage.as_dict(), "total": usage.as_dict()}
            _merge(totals, usage)
    sqlite = Usage()
    for name in ("sqlite_main", "sqlite_wal", "sqlite_shm", "sqlite_journal"):
        _merge(sqlite, top[name])
    report["sqlite_total"] = sqlite.as_dict()
    report["total"] = totals.as_dict()
    return report


def _merge(into: Usage, other: Usage) -> None:
    into.files += other.files
    into.logical += other.logical
    into.allocated += other.allocated
    into.estimated += other.estimated


def folder_logical_bytes(root: Path) -> int:
    """Fast total of file lengths (for peak sampling)."""
    total = 0
    stack = [str(root)]
    while stack:
        try:
            with os.scandir(stack.pop()) as iterator:
                for entry in iterator:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


class PeakSampler:
    """Samples the folder's total logical bytes every `interval` seconds in a thread; reports the peak and the
    cost of each walk (a walk slower than the interval lowers the effective sampling rate, reported too).

    Measured on 2026-12-08: in the benchmark's own process this sampler slowed the 400-file pipeline run from
    83 s to 210 s and tripled search p95 (GIL contention). Use `ProcessPeakSampler` whenever timings are reported
    from the same run."""

    def __init__(self, root: Path, interval: float = 0.2):
        self.root, self.interval = Path(root), interval
        self.peak = 0
        self.samples = 0
        self.walk_seconds: list[float] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            started = time.perf_counter()
            self.peak = max(self.peak, folder_logical_bytes(self.root))
            self.walk_seconds.append(time.perf_counter() - started)
            self.samples += 1
            self._stop.wait(self.interval)

    def __enter__(self) -> "PeakSampler":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        self._thread.join()
        self.peak = max(self.peak, folder_logical_bytes(self.root))

    def report(self) -> dict:
        walks = sorted(self.walk_seconds)
        return {"peak_logical": units(self.peak), "samples": self.samples, "interval_s": self.interval,
                "walk_s_p50": round(walks[len(walks) // 2], 4) if walks else None,
                "walk_s_max": round(walks[-1], 4) if walks else None,
                "note": "logical bytes only; transient files living less than one walk can be missed"}


# --- LanceDB live versus retained, commits; SQLite payloads (read-only) --------------------------------------------
def lancedb_tables(index_folder: Path) -> dict:
    """Per table: rows, live data bytes, latest version (= commits), versions still retained, fragments.
    Opens the tables with lancedb directly (Syami's store would create missing full-text indexes on open)."""
    import lancedb

    out = {}
    if not Path(index_folder).exists():
        return out
    connection = lancedb.connect(str(index_folder))
    listing = connection.list_tables()
    names = listing.tables if hasattr(listing, "tables") else list(listing)
    for name in names:
        table = connection.open_table(name)
        stats = table.stats()
        out[name] = {"rows": stats["num_rows"], "live_data": units(stats["total_bytes"]),
                     "fragments": stats["fragment_stats"]["num_fragments"], "latest_version": table.version,
                     "retained_versions": len(table.list_versions()),
                     "indices": [str(getattr(i, "index_type", "")) for i in table.list_indices()]}
    return out


def sqlite_payloads(db: Path) -> dict:
    """Read-only (mode=ro) figures from syami.db: image-vector payload, row counts, index folder states."""
    if not Path(db).exists():
        return {}
    connection = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    try:
        out = {"sqlite_runtime": sqlite3.sqlite_version,
               "page_size": connection.execute("PRAGMA page_size").fetchone()[0],
               "page_count": connection.execute("PRAGMA page_count").fetchone()[0],
               "freelist_count": connection.execute("PRAGMA freelist_count").fetchone()[0]}
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "image_vectors" in tables:
            count, payload = connection.execute(
                "SELECT COUNT(*), COALESCE(SUM(length(vector)), 0) FROM image_vectors").fetchone()
            out["image_vectors"] = {"rows": count, "payload_logical_estimate": units(payload)}
        if "documents" in tables:
            out["documents"] = dict(connection.execute(
                "SELECT processing_status, COUNT(*) FROM documents WHERE deleted_at IS NULL "
                "GROUP BY processing_status").fetchall())
        if "vector_indexes" in tables:
            out["index_folders"] = {row[0]: row[1] for row in connection.execute(
                "SELECT directory, state FROM vector_indexes")}
        return out
    finally:
        connection.close()


def ratios(measured: dict, documents: int, chunks: int, extracted_bytes: int | None, commits: int | None) -> dict:
    """Spec §3.4 item 8, from a `measure` report."""
    index_logical = sum(f["total"]["logical"]["bytes"] for f in measured["indexes"].values())
    index_files = sum(f["total"]["files"] for f in measured["indexes"].values())
    out = {"index_bytes_per_document": round(index_logical / documents) if documents else None,
           "index_bytes_per_chunk": round(index_logical / chunks) if chunks else None,
           "index_files_per_document": round(index_files / documents, 2) if documents else None,
           "commits_per_document": round(commits / documents, 3) if documents and commits is not None else None}
    if extracted_bytes:
        out["index_bytes_per_extracted_byte"] = round(index_logical / extracted_bytes, 3)
    return out


class ProcessPeakSampler:
    """`PeakSampler` in a separate process (`python storage_measure.py sample <root> <interval> <out>`), so the
    walks do not compete with the measured process for its interpreter. Same report."""

    def __init__(self, root: Path, interval: float = 0.2):
        self.root, self.interval = Path(root), interval
        self._out = Path(root).parent / f".peak_{os.getpid()}_{time.time_ns()}.json"
        self._process = None
        self._report: dict = {}

    def __enter__(self) -> "ProcessPeakSampler":
        import subprocess
        import sys

        interpreter = getattr(sys, "_base_executable", None) or sys.executable
        self._process = subprocess.Popen([interpreter, str(Path(__file__).resolve()), "sample", str(self.root),
                                          str(self.interval), str(self._out)],
                                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return self

    def __exit__(self, *exc) -> None:
        (self._out.parent / (self._out.name + ".stop")).write_text("stop", encoding="ascii")
        try:
            self._process.wait(60)
        except Exception:
            self._process.kill()
        try:
            self._report = json.loads(self._out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._report = {"error": "the sampler process wrote no report"}
        for leftover in (self._out, self._out.parent / (self._out.name + ".stop")):
            try:
                leftover.unlink()
            except OSError:
                pass

    def report(self) -> dict:
        return {**self._report, "sampler": "separate process"}


def _sample_main(root: str, interval: str, out: str) -> None:
    stop_file = Path(out + ".stop")
    sampler = PeakSampler(Path(root), float(interval))
    with sampler:
        while not stop_file.exists():
            time.sleep(0.05)
    Path(out).write_text(json.dumps(sampler.report()), encoding="utf-8")


if __name__ == "__main__" and len(__import__("sys").argv) == 5 and __import__("sys").argv[1] == "sample":
    import sys as _sys

    _sample_main(*_sys.argv[2:5])
