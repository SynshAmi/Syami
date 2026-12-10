"""S0 discovery, rewalk and resume measurements of the CURRENT scan (SYAMI_INDEXING_PLAN_REVIEW.md §3.2).

Usage: .venv\\Scripts\\python eval\\indexing\\rewalk_resume.py <disposable folder> [--files 100000] [--session 30]

Scan-only (application.indexing.index_directory, no content processing) on two disposable shapes:
- tree: `--files` small supported text files in a balanced folder tree;
- flat: `--files` entries in ONE directory (every 10th supported).
For each shape:
1. discovery cost split: enumeration alone (scanner.scan_directory), hashing alone (every supported file),
   and the full first scan; SQLite time is the remainder;
2. unchanged rewalk: wall time, rows rewritten (SQLite total_changes), WAL growth, process read bytes;
3. resume: a FRESH catalogue scanned in repeated sessions that each stop after `--session` seconds
   (the lane's checkpoint returning False, as when Syami closes), counting rows and repeated hashing per
   session, then one uninterrupted scan to completion.
Warm file cache throughout (the fixture was just written); cold-cache figures need a reboot and are not claimed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
import disk_guard  # noqa: E402
import winmetrics  # noqa: E402


def read_mb() -> float:
    s = winmetrics.sample_process(os.getpid())
    return s.read_bytes / 2**20 if s else 0.0


def run_shape(base: Path, shape: str, files: int, session: float) -> dict:
    import syami.application.indexing as indexing
    from syami.infrastructure.database.db import get_connection
    from syami.infrastructure.filesystem.hasher import calculate_file_hash
    from syami.infrastructure.filesystem.scanner import scan_directory

    root = base / f"{shape}_fixture"
    start = time.perf_counter()
    fx = fixtures.build_tree(root, files) if shape == "tree" else fixtures.build_flat(root, files, supported_every=10)
    out: dict = {"shape": shape, "files": fx.files, "supported": fx.supported, "fixture_mb": fx.bytes / 2**20,
                 "build_s": time.perf_counter() - start}

    hashes = {"n": 0}
    real_hash = indexing.calculate_file_hash

    def counting(path):
        hashes["n"] += 1
        return real_hash(path)
    indexing.calculate_file_hash = counting

    # 1. cost split
    s = time.perf_counter(); listed = sum(1 for _ in scan_directory(str(root))); out["enumerate_s"] = time.perf_counter() - s
    out["enumerated"] = listed
    s = time.perf_counter()
    for entry in scan_directory(str(root)):
        if entry.extension == ".txt":
            calculate_file_hash(entry.path)
    out["hash_all_supported_s"] = time.perf_counter() - s

    home = base / f"{shape}_home"
    db = home / "syami.db"
    r0 = read_mb(); hashes["n"] = 0
    s = time.perf_counter(); report = indexing.index_directory(str(root), db_path=db); out["first_scan_s"] = time.perf_counter() - s
    out["first_scan"] = {"new": report.new, "hashes": hashes["n"], "read_mb": read_mb() - r0, "outcome": report.outcome}
    out["sqlite_and_overhead_s_est"] = out["first_scan_s"] - out["enumerate_s"] - out["hash_all_supported_s"]

    # 2. unchanged rewalk
    wal = db.with_name("syami.db-wal")
    c = get_connection(db); c.execute("PRAGMA wal_checkpoint(TRUNCATE)"); c.close()
    wal0 = wal.stat().st_size if wal.exists() else 0
    changes_probe = get_connection(db)
    r0 = read_mb(); hashes["n"] = 0
    s = time.perf_counter(); report = indexing.index_directory(str(root), db_path=db); rewalk = time.perf_counter() - s
    c = get_connection(db)
    rows_seen = c.execute("SELECT COUNT(*) FROM documents WHERE last_seen_scan_id = (SELECT MAX(id) FROM scan_sessions)").fetchone()[0]
    c.close()
    changes_probe.close()
    out["unchanged_rewalk"] = {"seconds": rewalk, "files_per_s": fx.files / rewalk, "unchanged": report.unchanged,
                               "hashes": hashes["n"], "rows_rewritten_last_seen": rows_seen,
                               "wal_growth_mb": ((wal.stat().st_size if wal.exists() else 0) - wal0) / 2**20,
                               "read_mb": read_mb() - r0}
    shutil.rmtree(home, ignore_errors=True)

    # 3. resume in short sessions on a fresh catalogue
    home = base / f"{shape}_home_resume"
    db = home / "syami.db"
    sessions = []
    for k in range(5):
        deadline = time.monotonic() + session
        hashes["n"] = 0
        s = time.perf_counter()
        report = indexing.index_directory(str(root), db_path=db, checkpoint=lambda stage: time.monotonic() < deadline)
        c = get_connection(db)
        rows = c.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL").fetchone()[0]
        c.close()
        sessions.append({"session": k + 1, "seconds": time.perf_counter() - s, "outcome": report.outcome,
                         "rows_after": rows, "new_reported": report.new, "unchanged": report.unchanged, "hashes": hashes["n"]})
        print("   ", shape, sessions[-1], flush=True)
        if report.outcome != "stopped":
            break
    hashes["n"] = 0
    s = time.perf_counter(); report = indexing.index_directory(str(root), db_path=db)
    c = get_connection(db); rows = c.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL").fetchone()[0]; c.close()
    out["resume_sessions"] = sessions
    out["resume_then_uninterrupted"] = {"seconds": time.perf_counter() - s, "outcome": report.outcome, "rows": rows,
                                        "hashes": hashes["n"], "new": report.new}
    indexing.calculate_file_hash = real_hash
    shutil.rmtree(home, ignore_errors=True)
    fixtures.remove(root)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--files", type=int, default=100_000)
    parser.add_argument("--session", type=float, default=30.0)
    parser.add_argument("--shapes", nargs="+", default=["tree", "flat"])
    parser.add_argument("--budget-gb", type=float, default=4.0)
    args = parser.parse_args()
    guard = disk_guard.Guard(Path(args.base), "rewalk", budget_gb=args.budget_gb, stale_seconds=3600).__enter__()
    base = guard.scratch
    os.environ["SYAMI_HOME"] = str(base / "_home")
    report = {"machine": winmetrics.machine_info(), "session_seconds": args.session, "results": []}
    try:
        for shape in args.shapes:
            guard.check(f"shape {shape}")
            result = run_shape(base, shape, args.files, args.session)
            report["results"].append(result)
            print(json.dumps({k: v for k, v in result.items() if k != "resume_sessions"}, default=str), flush=True)
    except disk_guard.DiskFloorReached as error:
        report["stopped"] = str(error)
        print("STOPPED by disk guard:", error)
    finally:
        report["disk_guard"] = {"start_free_gb": guard.start_free, "min_free_gb": guard.min_free}
        guard.__exit__(None, None, None)
        out = ROOT / "eval" / "local" / "indexing" / f"rewalk_resume_{time.strftime('%Y%m%d_%H%M%S')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(f"report: {out}")


if __name__ == "__main__":
    main()
