"""D-124 real-folder reliability run: one real folder, read only, indexed by the product's own session into a
disposable data folder. Nothing in the folder is written, moved or deleted; the run checks that afterwards.

Usage (repository root):
    .venv\\Scripts\\python eval\\indexing\\real_folder_run.py <real folder> --base <disposable folder>
        [--first-minutes 25] [--second-minutes 15] [--known-items 40] [--budget-gb 2]

1. A metadata snapshot of the folder (relative path, size, modified time of every file).
2. Session A: `SessionCoordinator()` exactly as `syami lockin` builds it (background lane, real search model,
   visual model and OCR when available; HF_HUB_OFFLINE=1, nothing is downloaded), with a scratch SYAMI_HOME.
   The folder becomes the active workspace as onboarding does. After --first-minutes the parent kills the whole
   process tree (taskkill /T /F): an abrupt stop, as a crash or power loss.
3. Session B on the same data folder: the workspace is restored; measured: time to the first newly read file
   and to the first full look. After --second-minutes it shuts down normally.
4. Checks: no row left `processing`, the consistency check (find_inconsistencies), `/status` as rendered, and
   known-item searches through the product search path: a passage of a read file's own text (must find that
   file) and a file's exact name. Only ranks, extensions and counts are recorded, never names or text.
5. The metadata snapshot again: the folder must be unchanged (or the differences are listed as counts).

Every 5 s the parent samples the session's process tree (CPU, private memory, working set; winmetrics) and the
catalogue (counts by state and by format family, the lane state, the /status estimate). Disk use is bounded by
disk_guard (60 GB floor, budget, watchdog, token-owned cleanup of the scratch folder). Reports go to
eval/local/indexing/real_folder_<time>.json (git-ignored); the scratch folder is deleted.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import random
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import disk_guard  # noqa: E402
import winmetrics  # noqa: E402

SAMPLE_SECONDS = 5.0


def snapshot(folder: Path) -> dict:
    entries, errors = [], 0
    for dirpath, _, files in os.walk(folder):
        for name in files:
            path = os.path.join(dirpath, name)
            try:
                st = os.stat(path)
            except OSError:
                errors += 1
                continue
            entries.append((os.path.relpath(path, folder).lower(), st.st_size, st.st_mtime_ns))
    entries.sort()
    digest = hashlib.sha256(repr(entries).encode("utf-8")).hexdigest()
    return {"files": len(entries), "bytes": sum(e[1] for e in entries), "sha256": digest, "stat_errors": errors,
            "_entries": entries}


def compare(before: dict, after: dict) -> dict:
    a = {e[0]: e[1:] for e in before["_entries"]}
    b = {e[0]: e[1:] for e in after["_entries"]}
    return {"identical": before["sha256"] == after["sha256"],
            "added": len(b.keys() - a.keys()), "removed": len(a.keys() - b.keys()),
            "changed": sum(1 for k in a.keys() & b.keys() if a[k] != b[k])}


def catalogue(db: Path) -> dict:
    """Read-only counts (a separate connection in read-only mode: never a writer)."""
    if not db.exists():
        return {}
    from syami.domain.document import FORMAT_FAMILIES

    connection = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        states = {f"{s or 'none'}": n for s, n in connection.execute(
            "SELECT processing_status, COUNT(*) FROM documents WHERE deleted_at IS NULL GROUP BY 1")}
        families: dict[str, dict[str, int]] = {}
        for ext, status, n in connection.execute(
                "SELECT lower(extension), processing_status, COUNT(*) FROM documents WHERE deleted_at IS NULL "
                "GROUP BY 1, 2"):
            family = FORMAT_FAMILIES.get(ext or "", "unsupported")
            families.setdefault(family, {})
            families[family][status or "none"] = families[family].get(status or "none", 0) + n
        scan = connection.execute("SELECT status, started_at, completed_at FROM scan_sessions "
                                  "ORDER BY id DESC LIMIT 1").fetchone()
        names = connection.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND "
                                   "indexed_filename_version IS NOT NULL").fetchone()[0]
    except sqlite3.Error as error:
        return {"error": type(error).__name__}
    finally:
        connection.close()
    return {"states": states, "families": families, "scan": list(scan) if scan else None, "name_rows": names}


# --- the session (a child process) ----------------------------------------------------------------------------

def child(folder: str, home: str, minutes: float, out: str, phase: str) -> None:
    os.environ["SYAMI_HOME"], os.environ["HF_HUB_OFFLINE"] = home, "1"
    from syami.application.session.coordinator import SessionCoordinator
    from syami.application.status import index_status

    def note(**event):
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps({"phase": phase, "wall": time.time(), **event}, default=str) + "\n")

    start = time.time()
    coordinator = SessionCoordinator()  # as `syami lockin` builds it
    coordinator.start()
    restored = bool(coordinator.workspace_summaries())
    note(event="started", restored=restored, start_s=time.time() - start)
    if not restored:
        coordinator.create_workspace("Real folder run", [folder])
        note(event="workspace_created")
    lane = coordinator.lane
    deadline = start + minutes * 60
    while time.time() < deadline:
        snap = lane.snapshot() if lane else None
        status = index_status(coordinator.db_path)
        note(event="tick", lane=snap.state.value if snap else None, cycles=snap.cycles if snap else None,
             queued=status.queued, coverage=status.coverage, remaining_s=status.remaining_seconds,
             pending_work=coordinator.pending_work(),
             folders=[(f.last_full_check_at is not None, f.folders_to_list, f.documents) for f in status.folders])
        time.sleep(SAMPLE_SECONDS)
    stopped = coordinator.shutdown(timeout=120)
    note(event="shutdown", clean=stopped, after_s=time.time() - start)


# --- the parent -------------------------------------------------------------------------------------------------

def run_session(args, home: Path, phase: str, minutes: float, kill: bool, events: Path, guard) -> dict:
    command = [sys.executable, str(Path(__file__).resolve()), args.folder, "--base", args.base, "--child", phase,
               "--home", str(home), "--minutes", str(minutes if not kill else minutes + 30), "--events", str(events)]
    started = time.time()
    process = subprocess.Popen(command, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    sampler = winmetrics.TreeSampler(process.pid, interval=1.0).start()
    samples: list[dict] = []
    last_cpu: float | None = None
    last_t = 0.0
    stop_reason: str | None = None
    try:
        while process.poll() is None:
            if kill and time.time() - started >= minutes * 60:
                stop_reason = "killed"
                break
            try:
                guard.check(phase)
            except disk_guard.DiskFloorReached as error:
                stop_reason = f"disk: {error}"
                break
            tree = winmetrics.sample_tree(process.pid)
            now = time.time()
            cpu_pct = None
            if last_cpu is not None and last_t and now > last_t:
                cpu_pct = 100.0 * (tree.cpu_seconds - last_cpu) / (now - last_t) / (os.cpu_count() or 1)
            last_cpu, last_t = tree.cpu_seconds, now
            samples.append({"t": now - started, "processes": tree.processes, "private_mb": tree.private_bytes / 2**20,
                            "working_set_mb": tree.working_set / 2**20, "cpu_pct_of_machine": cpu_pct,
                            "data_mb": disk_guard_size(home) / 2**20, "catalogue": catalogue(home / "syami.db")})
            time.sleep(SAMPLE_SECONDS)
    finally:
        if process.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
            process.wait(timeout=60)
        resources = sampler.stop()
    return {"phase": phase, "stop": stop_reason or f"exit {process.returncode}", "wall_s": time.time() - started,
            "resources": resources, "samples": samples}


def disk_guard_size(path: Path) -> int:
    total = 0
    for dirpath, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def checks(home: Path, folder: Path, known_items: int, seed: int) -> dict:
    os.environ["SYAMI_HOME"], os.environ["HF_HUB_OFFLINE"] = str(home), "1"
    from syami.application.consistency import find_inconsistencies
    from syami.application.index_registry import active_store
    from syami.application.session.coordinator import SessionCoordinator, StatusOutcome
    from syami.domain.document import FORMAT_FAMILIES
    from syami.infrastructure.documents.registry import build_processors, extract_with
    from syami.interface.console import make_console as console_for
    from syami.interface.render import render_status

    db = home / "syami.db"
    result: dict = {"catalogue": catalogue(db)}
    connection = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    result["left_processing"] = connection.execute(
        "SELECT COUNT(*) FROM documents WHERE processing_status = 'processing' AND deleted_at IS NULL").fetchone()[0]
    readable = [dict(r) for r in connection.execute(
        "SELECT id, path, filename, lower(extension) AS ext FROM documents WHERE deleted_at IS NULL "
        "AND content_state = 'content_indexed'")]
    named = [dict(r) for r in connection.execute(
        "SELECT d.id, d.path, d.filename, lower(d.extension) AS ext, d.processing_status, "
        "(SELECT COUNT(*) FROM documents x WHERE x.filename_key = d.filename_key AND x.deleted_at IS NULL) AS same_name "
        "FROM documents d WHERE d.deleted_at IS NULL "
        "AND (d.content_state = 'content_indexed' OR d.indexed_filename_version IS NOT NULL)")]
    connection.close()
    store = active_store(db)
    result["inconsistencies"] = sorted({i.kind for i in find_inconsistencies(db, store)}) if store else ["no store"]

    session = SessionCoordinator(background=False)
    session.start()
    buffer = io.StringIO()
    status = session._command("status", ())
    assert isinstance(status, StatusOutcome)
    render_status(console_for(file=buffer, width=160, color_system=None), status)
    status_text = buffer.getvalue()
    result["status_lines"] = [re.sub(re.escape(str(folder)), "<FOLDER>", line, flags=re.I)
                              for line in status_text.splitlines() if line.strip()]

    def rank(query: str, target_id: int) -> int | None:
        outcome = session.search(query, everywhere=True)
        results = outcome.result_set.response.results if outcome.result_set else []
        for position, item in enumerate(results, 1):
            if item.document and item.document.id == target_id:
                return position
        return None

    rng = random.Random(seed)
    processors = build_processors()
    content: list[dict[str, Any]] = []
    for doc in rng.sample(readable, min(known_items, len(readable))):
        family = FORMAT_FAMILIES.get(doc["ext"], "?")
        try:
            text = " ".join(unit.text for unit in extract_with(processors, doc["id"], doc["path"]).units)
        except Exception as error:  # read again, outside the session: the file may have changed or be unreadable
            content.append({"family": family, "rank": None, "skipped": type(error).__name__})
            continue
        # 8 consecutive words exactly as they stand in the text (a literal phrase: quoted search must find it)
        words = [w for w in text.replace('"', " ").split() if w]
        if len(words) < 20 or sum(1 for w in words if re.search(r"[A-Za-z]{3}", w)) < 10:
            content.append({"family": family, "rank": None, "skipped": "too few words"})
            continue
        middle = rng.randrange(0, len(words) - 8)
        phrase = " ".join(words[middle:middle + 8])
        quoted = session.search(f'"{phrase}"', everywhere=True)
        holders = quoted.result_set.response.results if quoted.result_set else []
        in_quoted = any(item.document and item.document.id == doc["id"] for item in holders)
        content.append({"family": family, "rank": rank(phrase, doc["id"]), "files_with_phrase": len(holders),
                        "found_by_quoted_phrase": in_quoted, "unique": in_quoted and len(holders) == 1})
    names: list[dict[str, Any]] = []
    # Half with a name no other indexed file has (an exact name can single them out), half with a shared name.
    unique_named = [d for d in named if d["same_name"] == 1]
    shared_named = [d for d in named if d["same_name"] > 1]
    half = known_items // 2
    picked = rng.sample(unique_named, min(half, len(unique_named)))
    picked += rng.sample(shared_named, min(known_items - len(picked), len(shared_named)))
    for doc in picked:
        family = FORMAT_FAMILIES.get(doc["ext"], "unsupported")
        names.append({"family": family, "read": doc["processing_status"] == "completed",
                      "same_name": doc["same_name"], "unique": doc["same_name"] == 1,
                      "rank": rank(doc["filename"], doc["id"]),
                      "name_rank": rank(f"name:{Path(doc['filename']).stem}", doc["id"])})
    session.shutdown(timeout=30)

    def summary(items: list[dict], key: str = "rank") -> dict:
        scored = [i for i in items if not i.get("skipped")]
        ranks = [i[key] for i in scored]
        return {"n": len(scored), "skipped": len(items) - len(scored),
                "top1": sum(1 for r in ranks if r == 1), "top10": sum(1 for r in ranks if r and r <= 10),
                "not_found": sum(1 for r in ranks if r is None),
                "mrr10": round(sum(1 / r for r in ranks if r and r <= 10) / len(ranks), 3) if ranks else None}

    unique_content = [i for i in content if i.get("unique")]
    unique_names = [i for i in names if i.get("unique")]
    result["known_item_content"] = {
        "all": summary(content), "unique_phrase": summary(unique_content),
        "quoted_phrase_found": sum(1 for i in content if i.get("found_by_quoted_phrase")),
        "phrase_shared_by_other_files": sum(1 for i in content if i.get("files_with_phrase", 0) > 1), "items": content}
    result["known_item_name"] = {
        "exact": summary(names), "name_operator": summary(names, "name_rank"),
        "unique_name_exact": summary(unique_names), "unique_name_operator": summary(unique_names, "name_rank"),
        "shared_names": sum(1 for i in names if not i.get("unique")), "items": names}
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder")
    parser.add_argument("--base", required=True)
    parser.add_argument("--first-minutes", type=float, default=25.0)
    parser.add_argument("--second-minutes", type=float, default=15.0)
    parser.add_argument("--known-items", type=int, default=40)
    parser.add_argument("--budget-gb", type=float, default=2.0)
    parser.add_argument("--floor-gb", type=float, default=disk_guard.FLOOR_GB,
                        help="free-space floor for this run (default: disk_guard.FLOOR_GB)")
    parser.add_argument("--seed", type=int, default=124)
    parser.add_argument("--child", help=argparse.SUPPRESS)
    parser.add_argument("--home", help=argparse.SUPPRESS)
    parser.add_argument("--minutes", type=float, help=argparse.SUPPRESS)
    parser.add_argument("--events", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        child(args.folder, args.home, args.minutes, args.events, args.child)
        return

    folder = Path(args.folder).resolve()
    info = winmetrics.machine_info()
    guard = disk_guard.Guard(Path(args.base), "real", budget_gb=args.budget_gb, floor_gb=args.floor_gb,
                             stale_seconds=3600).__enter__()
    report: dict = {"machine": info, "started": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "settings": {k: getattr(args, k) for k in ("first_minutes", "second_minutes", "known_items",
                                                               "budget_gb", "floor_gb", "seed")}}
    try:
        home = guard.scratch / "home"
        events = guard.scratch / "events.jsonl"
        t = time.time()
        before = snapshot(folder)
        report["folder_before"] = {k: v for k, v in before.items() if k != "_entries"}
        report["snapshot_s"] = time.time() - t
        report["session_a"] = run_session(args, home, "A", args.first_minutes, True, events, guard)
        report["session_b"] = run_session(args, home, "B", args.second_minutes, False, events, guard)
        report["events"] = [json.loads(line) for line in events.read_text(encoding="utf-8").splitlines()]
        report["checks"] = checks(home, folder, args.known_items, args.seed)
        report["data_folder_mb"] = disk_guard_size(home) / 2**20
        after = snapshot(folder)
        report["folder_after"] = {k: v for k, v in after.items() if k != "_entries"}
        report["folder_unchanged"] = compare(before, after)
    finally:
        out = ROOT / "eval" / "local" / "indexing" / f"real_folder_{time.strftime('%Y%m%d_%H%M%S')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(report, indent=1, default=str).replace(str(folder), "<FOLDER>")
        out.write_text(text, encoding="utf-8")
        print(f"report: {out}")
        guard.__exit__(None, None, None)


if __name__ == "__main__":
    main()
