"""Group 1 G1.4 acceptance: time from a restart to the first claim after a kill, on a 10k-document catalogue.

Usage: .venv\\Scripts\\python eval\\indexing\\g1_4_recovery_timing.py <disposable folder> [--files 10000]

Everything runs in one disk_guard scratch folder (60 GB floor, budget, watchdog, token-owned cleanup): synthetic
text files, a scratch SYAMI_HOME and scratch LOCALAPPDATA/APPDATA (a base under %LOCALAPPDATA%\\Temp is a
mandatory safety exclusion, D-094, as in tests/conftest.py). Never the real data folder.

1. Index the catalogue through an interactive session (tests/process_child.py `session`: index lock, background
   lane, isolated extraction child, the tests' bag-of-words embedder) until its first cycle ends.
2. For each kill point (after a claim, inside the extraction child, after the chunk append and before the SQLite
   commit): edit 40 files so there is work, start a session that stops at the barrier, kill its whole tree
   (taskkill /T /F), then start a normal session and measure from starting the process to its first claim (the
   `claimed` barrier, released at once). The restart's first cycle scans all files before it claims, so the time
   includes that scan. The bag-of-words embedder has no model to load: the plan's "plus model load" is zero here.
3. After the restart's first cycle: no row left `processing`, every document completed, consistency empty.

Writes eval/local/indexing/g1_4_recovery_timing_<time>.json.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
for entry in (ROOT / "src", ROOT, ROOT / "eval", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import disk_guard  # noqa: E402

OUT = ROOT / "eval" / "local" / "indexing"
POINTS = (("claimed", 1), ("extracting", 3), ("chunks_appended", 2))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--files", type=int, default=10_000)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"g1_4_recovery_timing_{time.strftime('%Y%m%d_%H%M%S')}.json"
    report: dict = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "files": args.files, "rounds": []}
    with disk_guard.Guard(Path(args.base), "g1_4_timing", budget_gb=2.0, stale_seconds=3600) as guard:
        os.environ["LOCALAPPDATA"] = str(guard.scratch / "localappdata")
        os.environ["APPDATA"] = str(guard.scratch / "appdata")
        from tests.process_harness import SyamiChild, database_state, setup_home, write_text_files

        run, home, folder = guard.scratch / "run", guard.scratch / "home", guard.scratch / "files"
        paths = write_text_files(folder, args.files, words=60)
        setup_home(run, home, folder)
        started = time.monotonic()
        initial = SyamiChild(run, home, "initial").start("session", "3600", "0")
        initial.wait_event("cycle", timeout=3 * 3600)
        report["initial_index_seconds"] = round(time.monotonic() - started, 1)
        initial.kill()
        report["initial_state"] = {k: v for k, v in database_state(home).items() if k != "processing_ids"}
        print(json.dumps({"initial": report["initial_index_seconds"], "state": report["initial_state"]["status"]}),
              flush=True)

        for number, (barrier, skip) in enumerate(POINTS):
            guard.check(f"round {barrier}")
            for path in paths[number * 40:(number + 1) * 40]:
                path.write_text(path.read_text(encoding="utf-8") + f" edited{number}", encoding="utf-8")
            victim = SyamiChild(run, home, f"victim_{barrier}", stop_at=[barrier], skip=skip)
            victim.start("session", "3600", "0")
            victim.wait_reached(barrier, timeout=1800)
            victim.kill()
            orphaned = database_state(home)["processing_ids"]

            restart = SyamiChild(run, home, f"restart_{barrier}", stop_at=["claimed"])
            begun = time.monotonic()
            restart.start("session", "3600", "0")
            restart.wait_reached("claimed", timeout=1800)
            first_claim = time.monotonic() - begun
            restart.release("claimed")
            started_event = restart.wait_event("started")
            restart.wait_event("cycle", timeout=3600)
            cycle_seconds = time.monotonic() - begun
            restart.kill()
            state = database_state(home)
            entry = {"barrier": barrier, "orphaned_claims": len(orphaned),
                     "recovery": started_event.get("recovery"),
                     "restart_to_first_claim_s": round(first_claim, 2),
                     "restart_to_first_cycle_end_s": round(cycle_seconds, 1),
                     "after": {"status": state["status"], "processing": len(state["processing_ids"]),
                               "live_missing": len(state["live_missing"]),
                               "unadmitted_versions": len(state["unadmitted_versions"]),
                               "inconsistencies": state["inconsistencies"]}}
            report["rounds"].append(entry)
            print(json.dumps(entry), flush=True)
            out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        report["min_free_gb"] = round(guard.min_free, 1)
    out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    print(f"report: {out}", flush=True)


if __name__ == "__main__":
    main()
