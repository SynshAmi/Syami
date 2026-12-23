"""Controlled before/after indexing benchmark (one workload, one code variant, a fresh SYAMI_HOME).

    set PYTHONPATH=<variant>\\src  &  set SYAMI_HOME=<scratch run dir>
    python run.py index  --out <dir> <folder>           the product session indexes <folder> until quiet
    python run.py search --out <dir> --queries <json>   a new session on the same data: searches (product path)

Samples every 2 s: system CPU busy % (GetSystemTimes) and memory in use (GlobalMemoryStatusEx); the data folder
size every 10 s. At the end: every document's processed time relative to the workspace creation, and every image's
encoded time, so time-to-searchable per type can be computed. Only reads <folder>. Never proposes or approves tasks.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import sqlite3
import sys
import time
from ctypes import wintypes
from pathlib import Path


class FILETIME(ctypes.Structure):
    _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD), ("ullTotalPhys", ctypes.c_uint64),
                ("ullAvailPhys", ctypes.c_uint64), ("ullTotalPageFile", ctypes.c_uint64),
                ("ullAvailPageFile", ctypes.c_uint64), ("ullTotalVirtual", ctypes.c_uint64),
                ("ullAvailVirtual", ctypes.c_uint64), ("ullAvailExtendedVirtual", ctypes.c_uint64)]


def system_times():
    idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
    v = lambda f: (f.hi << 32) | f.lo
    return v(idle), v(kernel) + v(user)  # kernel time includes idle


def memory_used():
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.ullTotalPhys - m.ullAvailPhys


def dir_size(path: Path) -> int:
    total = 0
    for dirpath, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def index(args) -> None:
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.infrastructure.runtime.paths import resolve_home
    from syami.application.session.coordinator import SessionCoordinator
    from syami.application.images import counts as image_counts
    from syami.application.status import index_status

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    home = resolve_home()
    configure_logging()
    coordinator = SessionCoordinator()
    coordinator.start()
    if bool(coordinator.workspace_summaries()) != (args.mode == "resume"):
        raise SystemExit("index needs a fresh data folder; resume needs an existing one")
    idle0, total0 = system_times()
    mem0 = memory_used()
    t0 = time.time()
    if args.mode == "index":
        coordinator.create_workspace("Benchmark", [args.folder])  # resume: the start-up cycle scans and continues
    db = Path(coordinator.db_path or home / "syami.db")
    vision = coordinator.vision()
    model_id = getattr(vision, "model_id", None)
    samples, quiet, last_size = [], 0, 0.0
    prev = system_times()
    while time.time() - t0 < args.max_minutes * 60:
        time.sleep(2.0)
        now = system_times()
        busy = 1 - (now[0] - prev[0]) / max(1, now[1] - prev[1])
        prev = now
        sample = {"t": time.time() - t0, "cpu": round(busy * 100, 1), "mem": memory_used()}
        if time.time() - last_size > 10:
            sample["data"], last_size = dir_size(home), time.time()
        samples.append(sample)
        pending = coordinator.pending_work()
        imgs = image_counts(coordinator.db_path, model_id) if model_id else None
        status = index_status(db)
        swept = bool(status.folders) and all(f.last_full_check_at is not None for f in status.folders)
        done = swept and pending == 0 and not coordinator.indexing and (imgs is None or imgs[0] == imgs[1])
        done = done and (args.mode == "index" or time.time() - t0 > 20)
        quiet = quiet + 1 if done else 0
        if quiet >= 3:
            break
    t_done = time.time() - t0
    idle1, total1 = system_times()
    clean = coordinator.shutdown(timeout=600)
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    docs = [{"id": i, "name": n, "ext": e, "size": s, "status": st, "state": cs, "t": (p - t0) if p else None,
             "deleted": d is not None, "hash": h}
            for i, n, e, s, st, cs, p, d, h in c.execute(
                "SELECT id, filename, lower(extension), size, processing_status, content_state, processed_at, "
                "deleted_at, indexed_content_hash FROM documents")]
    integrity = c.execute("PRAGMA integrity_check").fetchone()[0]
    images = [{"t": (e - t0) if e else None, "ok": v is not None}
              for e, v in c.execute("SELECT encoded_at, vector FROM image_vectors")]
    c.close()
    result = {"folder": args.folder, "code": os.environ.get("PYTHONPATH"), "finished": quiet >= 3,
              "indexing_s": t_done, "clean_shutdown": clean,
              "cpu_avg": round((1 - (idle1 - idle0) / max(1, total1 - total0)) * 100, 1),
              "mem_baseline": mem0, "mem_peak": max(s["mem"] for s in samples),
              "data_bytes": dir_size(home), "integrity": integrity, "docs": docs, "images": images, "samples": samples}
    (out / f"{args.mode}.json").write_text(json.dumps(result), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("docs", "images", "samples")}))


def search(args) -> None:
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.application.session.coordinator import SessionCoordinator

    configure_logging()
    session = SessionCoordinator(background=False)
    session.start()
    found = []
    for query in json.loads(Path(args.queries).read_text(encoding="utf-8")):
        outcome = session.search(query, everywhere=True)
        results = outcome.result_set.response.results if outcome.result_set else []
        found.append({"query": query, "top": [Path(r.document.path).name for r in results if r.document][:10]})
    session.shutdown(timeout=60)
    Path(args.out, "search.json").write_text(json.dumps(found, indent=1), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["index", "resume", "search"])
    parser.add_argument("folder", nargs="?")
    parser.add_argument("--out", required=True)
    parser.add_argument("--queries")
    parser.add_argument("--max-minutes", type=float, default=90)
    args = parser.parse_args()
    if "syami-bench" not in os.environ.get("SYAMI_HOME", ""):  # never a real data folder
        raise SystemExit("SYAMI_HOME must be inside a scratch folder named syami-bench")
    search(args) if args.mode == "search" else index(args)


if __name__ == "__main__":
    main()
