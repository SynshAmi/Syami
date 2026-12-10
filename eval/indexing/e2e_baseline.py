"""S0 end-to-end baseline of the CURRENT indexing implementation (SYAMI_INDEXING_PLAN_REVIEW.md §3.2).

Usage (repository root):
    .venv\\Scripts\\python eval\\indexing\\e2e_baseline.py --fixture small|large --base <disposable folder>
        [--runs 1] [--pause-every 0] [--keep-fixture]

Runs the real product path: SessionCoordinator(background=True) with its background lane, the real
all-MiniLM-L6-v2 model from the local cache (HF_HUB_OFFLINE=1: nothing is downloaded), isolated
extraction, SQLite and LanceDB in a scratch SYAMI_HOME. "Workspace acceptance" (t0) is the moment the
fixture becomes the active workspace through coordinator.create_workspace, as `/workspaces new` does.

Measured (no estimates):
- time to first content-searchable result and first useful result, seen by an INDEPENDENT reader process
  (reader_probe.py) and, separately, the first SQLite publication;
- the lane's stage timeline (scanning, processing, reconciling ...) and catalogue counts over time;
- discovery throughput (scan session duration and files), processing throughput, per-document
  extraction and embedding time by format;
- hash passes over fixture files in the indexing process (Python audit hook on open);
- process-tree peak private bytes / working set, CPU seconds and I/O bytes (winmetrics.py), for the
  indexing process tree and for the reader process separately;
- reader search latency during indexing versus idle; pause-request latency by lane stage;
- storage: SQLite + WAL size, LanceDB size, fragment and version file counts.
Timing wrappers only measure; they never change what the code does.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
import winmetrics  # noqa: E402


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def folder_size(path: Path) -> int:
    total = 0
    for dirpath, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, name))
            except OSError:
                pass
    return total


def lance_files(path: Path) -> dict[str, int]:
    counts = {"data_files": 0, "manifests": 0, "index_files": 0}
    for dirpath, _, files in os.walk(path):
        for name in files:
            if name.endswith(".lance") and os.sep + "data" in dirpath:
                counts["data_files"] += 1
            elif name.endswith(".manifest"):
                counts["manifests"] += 1
            elif os.sep + "_indices" in dirpath:
                counts["index_files"] += 1
    return counts


def run_once(fixture_root: Path, queries: list[dict], home: Path, pause_every: float, timeout: float) -> dict:
    home.mkdir(parents=True, exist_ok=False)
    os.environ["SYAMI_HOME"] = str(home)
    os.environ["HF_HUB_OFFLINE"] = "1"
    fixture_key = os.path.normcase(str(fixture_root))

    # --- measurement hooks (count and time only) -------------------------------------------------------
    hash_opens = {"n": 0, "bytes": 0}

    def audit(event, args):
        if event == "open" and args and isinstance(args[0], (str, os.PathLike)):
            path = os.fsdecode(args[0])
            if os.path.normcase(path).startswith(fixture_key):
                hash_opens["n"] += 1
                try:
                    hash_opens["bytes"] += os.path.getsize(path)
                except OSError:
                    pass
    sys.addaudithook(audit)  # audit hooks cannot be removed; each run is a fresh process (see main)

    from syami.infrastructure.documents import isolation
    from syami.infrastructure.embedding import embedder as embedder_module

    per_doc: list[dict] = []
    original_call = isolation.IsolatedExtractor.__call__

    def timed_extract(self, document_id, source_path):
        start = time.perf_counter()
        try:
            return original_call(self, document_id, source_path)
        finally:
            per_doc.append({"id": document_id, "ext": os.path.splitext(source_path)[1].lower(),
                            "size": os.path.getsize(source_path) if os.path.exists(source_path) else None,
                            "extract_s": time.perf_counter() - start})
    isolation.IsolatedExtractor.__call__ = timed_extract

    embed_calls: list[tuple[int, float]] = []
    original_embed = embedder_module.SentenceTransformerEmbedder.embed_chunks

    def timed_embed(self, texts, *a, **k):
        start = time.perf_counter()
        try:
            return original_embed(self, texts, *a, **k)
        finally:
            embed_calls.append((len(texts), time.perf_counter() - start))
    embedder_module.SentenceTransformerEmbedder.embed_chunks = timed_embed

    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.database.db import get_connection

    db = home / "syami.db"
    probe_dir = home.parent / (home.name + "_probe")
    probe_dir.mkdir()
    queries_file = probe_dir / "queries.json"
    queries_file.write_text(json.dumps({"root": str(fixture_root), "queries": queries}), encoding="utf-8")
    probe_out, stop_file = probe_dir / "probe.jsonl", probe_dir / "stop"

    sampler = winmetrics.TreeSampler(os.getpid()).start()
    coordinator = SessionCoordinator(background=True)
    coordinator.start()
    lane = coordinator._lane
    while lane.snapshot().cycles < 1:  # the first (empty) cycle: no folders yet
        time.sleep(0.1)
    # The reader starts against the initialised (empty) catalogue, before workspace acceptance.
    probe = subprocess.Popen([sys.executable, str(Path(__file__).with_name("reader_probe.py")), str(queries_file),
                              str(probe_out), str(stop_file)], env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    probe_sampler = winmetrics.TreeSampler(probe.pid).start()
    sampler.exclude.add(probe.pid)  # the reader is measured on its own
    deadline = time.time() + 300
    while time.time() < deadline:
        if probe_out.exists() and '"ready"' in probe_out.read_text(encoding="utf-8"):
            break
        time.sleep(0.2)

    t0 = time.time()
    outcome = coordinator.create_workspace("Bench", [str(fixture_root)])
    timeline: list[dict] = []
    pauses: list[dict] = []
    next_pause = time.time() + pause_every if pause_every else None
    idle_streak = 0
    reader = get_connection(db)
    try:
        while time.time() - t0 < timeout:
            snap = lane.snapshot()
            counts = {row[0] or "none": row[1] for row in reader.execute(
                "SELECT processing_status, COUNT(*) FROM documents WHERE deleted_at IS NULL GROUP BY 1")}
            scans = reader.execute("SELECT status, outcome, started_at, completed_at FROM scan_sessions "
                                   "ORDER BY id DESC LIMIT 1").fetchone()
            timeline.append({"t": time.time() - t0, "state": snap.state.value, "cycles": snap.cycles, **counts,
                             "scan": tuple(scans) if scans else None})
            if next_pause and time.time() >= next_pause and snap.state.value not in ("idle", "paused"):
                state_at = snap.state.value
                start = time.perf_counter()
                lane.pause()
                while lane.snapshot().state.value != "paused" and time.perf_counter() - start < 300:
                    time.sleep(0.01)
                pauses.append({"state_at_request": state_at, "latency_s": time.perf_counter() - start})
                lane.resume()
                next_pause = time.time() + pause_every
            pending = coordinator.pending_work()
            done_scan = scans is not None and scans[0] == "completed"
            if done_scan and pending == 0 and snap.state.value == "idle":
                idle_streak += 1
                if idle_streak >= 8:
                    break
            else:
                idle_streak = 0
            time.sleep(0.25)
        finished = time.time() - t0
    finally:
        reader.close()

    stop_file.write_text("stop")
    probe.wait(timeout=600)
    probe_resources = probe_sampler.stop()
    resources = sampler.stop()
    coordinator.shutdown()

    # --- results ---------------------------------------------------------------------------------------------
    connection = get_connection(db)
    try:
        scan_rows = [dict(r) for r in connection.execute("SELECT * FROM scan_sessions ORDER BY id")]
        status = {r[0]: r[1] for r in connection.execute(
            "SELECT processing_status || '/' || COALESCE(content_state, '-'), COUNT(*) FROM documents GROUP BY 1")}
        first_processed, last_processed = connection.execute(
            "SELECT MIN(processed_at), MAX(processed_at) FROM documents WHERE processing_status='completed'").fetchone()
        published = {}
        for index, item in enumerate(queries):
            key = os.path.normcase(os.path.join(str(fixture_root), item["relpath"]))
            row = connection.execute("SELECT processed_at FROM documents WHERE path = ?", (key,)).fetchone()
            published[f"{index}:{item['position']}"] = (row[0] - t0) if row and row[0] else None
        reasons = {r[0]: r[1] for r in connection.execute(
            "SELECT COALESCE(content_state_reason, processing_error, '-'), COUNT(*) FROM documents "
            "WHERE processing_status IN ('failed') OR content_state='metadata_only' GROUP BY 1")}
    finally:
        connection.close()

    probe_records = [json.loads(line) for line in probe_out.read_text(encoding="utf-8").splitlines()]
    first_found: dict[str, float | None] = {}
    for index, item in enumerate(queries):
        hits = [r["t"] - t0 for r in probe_records if r.get("event") == "search" and r["query"] == index and r["content_hit"]]
        first_found[f"{index}:{item['position']}"] = min(hits) if hits else None
    busy_lat = [r["latency"] for r in probe_records if r.get("event") == "search" and not r["idle"]]
    idle_lat = [r["latency"] for r in probe_records if r.get("event") == "search" and r["idle"]]
    errors = [r["error"] for r in probe_records if r.get("event") == "search" and r.get("error")]

    stage_seconds: dict[str, float] = {}
    for a, b in zip(timeline, timeline[1:]):
        stage_seconds[a["state"]] = stage_seconds.get(a["state"], 0.0) + (b["t"] - a["t"])

    by_ext: dict[str, list[float]] = {}
    for doc in per_doc:
        by_ext.setdefault(doc["ext"], []).append(doc["extract_s"])
    texts = sum(n for n, _ in embed_calls)
    embed_time = sum(s for _, s in embed_calls)
    bench_scan = [s for s in scan_rows if s["completed_at"]]
    first_pub = (first_processed - t0) if first_processed else None
    lancedb_dir = home / "lancedb"
    return {
        "outcome": type(outcome).__name__,
        "total_s": finished,
        "first_content_hit_reader_s": min((v for v in first_found.values() if v is not None), default=None),
        "first_found_by_query_s": first_found,
        "published_by_query_s": published,
        "reader_lag_by_query_s": {k: (first_found[k] - published[k]) if first_found[k] is not None and published[k] is not None
                                  else None for k in first_found},
        "first_sqlite_publication_s": first_pub,
        "last_publication_s": (last_processed - t0) if last_processed else None,
        "scan_sessions": [{"status": s["status"], "outcome": s.get("outcome"),
                           "start_s": s["started_at"] - t0, "duration_s": (s["completed_at"] or time.time()) - s["started_at"]}
                          for s in scan_rows],
        "stage_seconds": stage_seconds,
        "catalogue": status,
        "metadata_only_or_failed_reasons": reasons,
        "hash_opens_in_indexing_process": hash_opens["n"],
        "hash_bytes_mb": hash_opens["bytes"] / 2**20,
        "extraction": {ext: {"n": len(v), "p50_s": pct(v, .5), "p95_s": pct(v, .95), "max_s": max(v)} for ext, v in by_ext.items()},
        "embedding": {"calls": len(embed_calls), "texts": texts, "seconds": embed_time,
                      "texts_per_s": texts / embed_time if embed_time else None,
                      "max_call_s": max((s for _, s in embed_calls), default=None)},
        "resources_indexing_tree": resources,
        "resources_reader": probe_resources,
        "reader_latency_busy": {"n": len(busy_lat), "p50": pct(busy_lat, .5), "p95": pct(busy_lat, .95), "p99": pct(busy_lat, .99)},
        "reader_latency_idle": {"n": len(idle_lat), "p50": pct(idle_lat, .5), "p95": pct(idle_lat, .95), "p99": pct(idle_lat, .99)},
        "reader_errors": errors[:5],
        "pause_latency": pauses,
        "storage_mb": {"sqlite": sum(p.stat().st_size for p in home.glob("syami.db*")) / 2**20,
                       "lancedb": folder_size(lancedb_dir) / 2**20},
        "lance_files": lance_files(lancedb_dir),
        "timeline_tail": timeline[-3:],
        "timeline_samples": timeline[:: max(1, len(timeline) // 200)],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture", choices=["small", "large"], required=True)
    parser.add_argument("--base", required=True, help="disposable folder outside the repository and %%TEMP%%")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--pause-every", type=float, default=0.0)
    parser.add_argument("--timeout", type=float, default=4 * 3600)
    parser.add_argument("--keep-fixture", action="store_true")
    parser.add_argument("--one-run", help=argparse.SUPPRESS)  # internal: run once in this process
    parser.add_argument("--budget-gb", type=float, default=2.0)
    args = parser.parse_args()
    base = Path(args.base).resolve()
    guard = None
    if not args.one_run:
        if args.fixture == "large":
            # The large-tree run filled the disk on 2026-12-08 (README "Disk safety"); not run again here.
            raise SystemExit("the large fixture is not run (README: disk safety); use --fixture small")
        import disk_guard

        # S8: the whole run (fixture, data folders, reader) lives in the guard's own scratch folder, watched by
        # its independent watchdog, within --budget-gb above the floor.
        guard = disk_guard.Guard(base, f"e2e_{args.fixture}", budget_gb=args.budget_gb, stale_seconds=3600).__enter__()
        base = guard.scratch
    fixture_root = base / f"fixture_{args.fixture}"
    meta = base / f"fixture_{args.fixture}.fixture.json"

    if args.one_run:
        data = json.loads(meta.read_text(encoding="utf-8"))
        result = run_once(fixture_root, data["queries"], Path(args.one_run), args.pause_every, args.timeout)
        print("RESULT " + json.dumps(result, default=str))
        return

    if not fixture_root.exists():
        builder = fixtures.build_small if args.fixture == "small" else fixtures.build_large
        start = time.perf_counter()
        fixture = builder(fixture_root)
        print(f"fixture {args.fixture}: {fixture.files} files ({fixture.supported} supported, {fixture.unsupported} "
              f"unsupported, {fixture.excluded} in excluded folders), {fixture.bytes / 2**20:.0f} MB, built in "
              f"{time.perf_counter() - start:.0f}s", flush=True)
    data = json.loads(meta.read_text(encoding="utf-8"))
    out_dir = ROOT / "eval" / "local" / "indexing"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = {"machine": winmetrics.machine_info(), "fixture": {k: v for k, v in data.items() if k != "queries"},
              "queries": data["queries"], "runs": []}
    try:
        for run in range(args.runs):
            home = base / f"home_{args.fixture}_{run}_{int(time.time())}"
            proc = subprocess.run([sys.executable, __file__, "--fixture", args.fixture, "--base", str(base),
                                   "--pause-every", str(args.pause_every), "--timeout", str(args.timeout),
                                   "--one-run", str(home)], capture_output=True, text=True,  # inside the scratch
                                  env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
            line = next((l for l in proc.stdout.splitlines() if l.startswith("RESULT ")), None)
            if line is None:
                print(proc.stdout[-3000:], proc.stderr[-3000:], sep="\n")
                raise SystemExit(f"run {run} failed (exit {proc.returncode})")
            result = json.loads(line[len("RESULT "):])
            report["runs"].append(result)
            print(f"run {run}: total {result['total_s']:.1f}s, first reader content hit "
                  f"{result['first_content_hit_reader_s']}, first publication {result['first_sqlite_publication_s']}, "
                  f"peak private {result['resources_indexing_tree']['peak_private_mb']:.0f} MB", flush=True)
            import shutil
            shutil.rmtree(home, ignore_errors=True)
            shutil.rmtree(home.parent / (home.name + "_probe"), ignore_errors=True)
    finally:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        target = out_dir / f"e2e_{args.fixture}_{stamp}.json"
        target.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(f"report: {target}")
        if not args.keep_fixture:
            fixtures.remove(fixture_root)
        if guard is not None:
            report_guard = {"start_free_gb": guard.start_free, "min_free_gb": guard.min_free}
            print(f"disk guard: {report_guard}")
            guard.__exit__(None, None, None)


if __name__ == "__main__":
    main()
