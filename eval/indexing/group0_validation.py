"""Group 0 controlled experiments (docs/indexing/GROUP_0_COMPLETION_REPORT.md). Synthetic data only, never the real
workspace or the real Syami home; every part runs in its own disk_guard scratch folder (60 GB floor, budget,
independent watchdog, token-owned cleanup).

Usage: .venv\\Scripts\\python eval\\indexing\\group0_validation.py <base folder> [--parts storage lifecycle kill]

Parts:
- storage: the S0 workload (same seed, same 1,500 documents, store-level per-document publication) through the
  Group 0 store plus the interim upkeep (maintain every 250 documents, 1 h retention), sampled every 100
  documents. Variant `group0_scaled_retention` repeats it with the retention shortened to 20 s, a scaled model
  of a run that lasts longer than the 1 h floor (labelled as a model, not product behaviour). The as-shipped
  numbers come from S0 (storage_amplification.py, same workload and seed), not rerun here.
- lifecycle: 400 small text files scanned and processed by the real scheduler (lane-style checkpoints, real
  SQLite and LanceDB, a deterministic bag-of-words embedder), with a search thread running throughout. Free space
  is simulated through the data folder's StorageGuard (FakeDisk): plenty, then below the reserve mid-run (pause),
  then plenty again (resume). Records storage accounting before and after, the /status storage lines, search
  errors, consistency, duplicates.
- kill: a child process indexes 600 files; the parent kills it (TerminateProcess) mid-processing, three times at
  different points, then resumes and reconciles; records the state left by each kill. As run for Group 0, the
  parent expires the killed child's leases by hand. With `--recovery` (Group 1, G1.4) it does not: every restart
  first runs the owner's start-up recovery (application/recovery.py, as a session does once it holds the index
  lock), and the report records what each recovery released.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import disk_guard  # noqa: E402

OUT = ROOT / "eval" / "local" / "indexing"


# --- part: storage -----------------------------------------------------------------------------------------------
def part_storage(base: Path, n_docs: int, report: dict) -> None:
    from datetime import timedelta

    import storage_amplification as amp

    from syami.application.documents import upkeep as upkeep_module
    from syami.application import reconciliation
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    results = []
    for variant, retention in (("group0", None), ("group0_scaled_retention", timedelta(seconds=20))):
        with disk_guard.Guard(base, f"g0_{variant}", budget_gb=2.5) as guard:
            os.environ["SYAMI_HOME"] = str(guard.scratch / "_home")
            if retention is not None:
                reconciliation.SNAPSHOT_RETENTION = retention
            lance = guard.scratch / "lancedb"
            store = LanceDBVectorStore(db_path=lance, model_id="all-MiniLM-L6-v2")
            upkeep = upkeep_module.PublicationUpkeep()
            records = amp.Records(42)
            samples, latencies, maintains = [], [], []
            peak = {"bytes": 0}
            published = chunks = 0
            started = time.perf_counter()
            stopped = None
            try:
                for doc, k in amp.documents(n_docs):
                    record, chunk_records = records.document(doc, k)
                    if doc % 25 == 0:
                        guard.check(f"doc {doc}")
                    t = time.perf_counter()
                    version = store.write_document(document_id=doc, document_record=record, chunk_records=chunk_records)
                    store.retire(doc, version, version)
                    latencies.append(time.perf_counter() - t)
                    published, chunks = doc, chunks + k
                    t = time.perf_counter()
                    outcome = upkeep.published(store, 1)  # the lane calls it per batch; per document is equivalent
                    if outcome:
                        maintains.append({"doc": doc, "outcome": outcome, "seconds": time.perf_counter() - t,
                                          "folder_mb_after": sum(amp.snapshot(lance).values()) / 2**20})
                    if doc % 100 == 0:
                        files = amp.snapshot(lance)
                        total = sum(files.values())
                        peak["bytes"] = max(peak["bytes"], total)
                        entry = {"docs": doc, "chunks": chunks, "elapsed_s": time.perf_counter() - started,
                                 "physical": amp.by_category(files)}
                        for name in ("chunks", "documents"):
                            table = store._get_table(name)
                            stats = table.stats()
                            entry[f"{name}_logical_mb"] = stats["total_bytes"] / 2**20
                            entry[f"{name}_versions"] = len(table.list_versions())
                        samples.append(entry)
                        print(f"   [{variant}] {doc} docs: {total / 2**20:.1f} MB on disk in {len(files)} files "
                              f"(manifests {entry['physical']['manifests']['mb']:.1f} MB), logical chunks "
                              f"{entry['chunks_logical_mb']:.1f} MB, maintains {len(maintains)}", flush=True)
            except disk_guard.DiskFloorReached as error:
                stopped = str(error)
            finally:
                reconciliation.SNAPSHOT_RETENTION = timedelta(hours=1)
            ordered = sorted(latencies)
            final = amp.by_category(amp.snapshot(lance))
            # Reclamation as in S0, for comparison with its numbers.
            reclaim = {}
            if stopped is None:
                for step, call in (("maintain(1h)", lambda: store.maintain(timedelta(hours=1))),
                                   ("optimize(cleanup_older_than=0)", lambda: [store._get_table(t).optimize(
                                       cleanup_older_than=timedelta(0)) for t in ("chunks", "documents")])):
                    guard.check(step)
                    call()
                    reclaim[step] = amp.by_category(amp.snapshot(lance))["total"]
            results.append({"variant": variant, "retention_s": retention.total_seconds() if retention else 3600,
                            "docs": published, "chunks": chunks, "stopped": stopped, "samples": samples,
                            "maintains": maintains, "final": final, "peak_sampled_mb": peak["bytes"] / 2**20,
                            "publish_ms": {"p50": ordered[len(ordered) // 2] * 1000,
                                           "p95": ordered[int(0.95 * (len(ordered) - 1))] * 1000,
                                           "max": ordered[-1] * 1000},
                            "elapsed_s": time.perf_counter() - started, "reclaim": reclaim,
                            "guard": {"start_free_gb": guard.start_free, "min_free_gb": guard.min_free}})
            print(f"   [{variant}] final {final['total']['mb']:.1f} MB in {final['total']['files']} files; "
                  f"reclaim {json.dumps(reclaim)}", flush=True)
    report["storage"] = results


# --- shared set-up for the product-path parts -----------------------------------------------------------------------
def _files(root: Path, count: int) -> None:
    import random

    rng = random.Random(7)
    words = ["kalman", "filter", "budget", "reserve", "storage", "lattice", "harbour", "violet", "ember", "quartz",
             "meadow", "signal", "orbit", "cobalt", "saffron", "tundra", "garnet", "willow", "pixel", "anchor"]
    for number in range(count):
        folder = root / f"group{number % 8}"
        folder.mkdir(parents=True, exist_ok=True)
        body = " ".join(rng.choice(words) for _ in range(rng.randint(60, 400)))
        (folder / f"note_{number:04}.txt").write_text(f"uniqueword{number:04} {body}", encoding="utf-8")


def _pipeline(home: Path):
    from syami.application.documents.chunker import DocumentChunker
    from syami.application.documents.processing import DocumentProcessingService
    from syami.application.documents.worker import DocumentProcessingWorker
    from tests.search_env import BagOfWordsEmbedder

    embedder = BagOfWordsEmbedder()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=home / "syami.db")
    return embedder, DocumentProcessingWorker(service, db_path=home / "syami.db")


def _counts(db: Path) -> dict:
    from syami.infrastructure.database.db import get_connection

    connection = get_connection(db)
    try:
        return {row[0]: row[1] for row in connection.execute(
            "SELECT processing_status, COUNT(*) FROM documents WHERE deleted_at IS NULL GROUP BY processing_status")}
    finally:
        connection.close()


def _live_duplicates(db: Path, store) -> dict:
    """Documents with more than one stored version, and documents whose live version is missing."""
    from syami.infrastructure.database.db import get_connection

    summary = store.version_summary()
    connection = get_connection(db)
    try:
        rows = connection.execute("SELECT id, indexed_chunk_version, indexed_filename_version FROM documents "
                                  "WHERE deleted_at IS NULL AND processing_status = 'completed'").fetchall()
    finally:
        connection.close()
    multi = sum(1 for entry in summary.values() if len(entry["chunks"]) > 1 or len(entry["filenames"]) > 1)
    missing = sum(1 for row in rows if row["indexed_filename_version"] not in summary.get(row["id"], {}).get("filenames", {}))
    return {"documents_with_several_versions": multi, "live_version_missing": missing, "completed": len(rows)}


# --- part: lifecycle -------------------------------------------------------------------------------------------------
def part_lifecycle(base: Path, report: dict) -> None:
    from syami.application.consistency import find_inconsistencies
    from syami.application.documents.scheduler import DocumentProcessingScheduler
    from syami.application.index_registry import active_store, ensure_registry
    from syami.application.search.execution import SearchCoordinator
    from syami.application.search.planning import QueryPlanner
    from syami.application.status import storage_status
    from syami.infrastructure.runtime import disk_space
    from syami.infrastructure.runtime.disk_space import GB, StorageGuard
    from syami.interface.render import storage_lines
    from tests.storage_fakes import FakeDisk

    with disk_guard.Guard(base, "g0_lifecycle", budget_gb=1.0) as guard:
        home, files = guard.scratch / "home", guard.scratch / "files"
        os.environ["SYAMI_HOME"] = str(home)
        home.mkdir(parents=True)
        _files(files, 400)
        fake = FakeDisk(free=400 * GB)
        disk_space._GUARDS[os.path.normcase(str(home.resolve()))] = StorageGuard(home, disk_usage=fake)
        db = home / "syami.db"
        ensure_registry(db)
        embedder, worker = _pipeline(home)
        from syami.application.folders import add_folder

        add_folder(db, str(files))
        before = storage_status(db, refresh=True)
        result: dict = {"accounting_before": _accounting(before), "status_lines_before": storage_lines(before)}

        searches = {"count": 0, "errors": [], "latency_ms": []}
        stop = threading.Event()

        def searching():
            coordinator = SearchCoordinator(db, QueryPlanner(), embedder=embedder)
            number = 0
            while not stop.is_set():
                query = f'"uniqueword{number % 400:04}"'
                started = time.perf_counter()
                try:
                    coordinator.search(query)
                    searches["latency_ms"].append((time.perf_counter() - started) * 1000)
                except Exception as error:  # recorded, never hidden
                    searches["errors"].append(f"{type(error).__name__}: {error}"[:200])
                searches["count"] += 1
                number += 7
                stop.wait(0.05)

        reader = threading.Thread(target=searching, daemon=True)
        reader.start()

        batches = {"n": 0}

        def checkpoint(stage: str) -> bool:
            guard.check(stage)
            if stage == "process":
                batches["n"] += 1
                if batches["n"] == 12:  # about 110 documents in: free space falls below the reserve
                    fake.free = 9 * GB
            return True

        scheduler = DocumentProcessingScheduler(worker=worker, embedder=embedder, db_path=db,
                                                index_maintenance=lambda db_path: {"state": "current"})
        first = scheduler.run_cycle(checkpoint)
        lance = home / "lancedb"
        size_at_pause = _folder_bytes(lance)
        counts_at_pause = _counts(db)
        paused_status = storage_status(db, refresh=True)
        second = scheduler.run_cycle(checkpoint)  # still low: must change nothing
        size_after_second = _folder_bytes(lance)
        counts_after_second = _counts(db)
        fake.free = 400 * GB  # space freed
        third = scheduler.run_cycle(checkpoint)
        stop.set()
        reader.join(5)
        store = active_store(db)
        after = storage_status(db, refresh=True)
        latencies = sorted(searches["latency_ms"])
        result.update({
            "first_cycle": _plain(first), "counts_at_pause": counts_at_pause, "lancedb_bytes_at_pause": size_at_pause,
            "second_cycle_while_low": _plain(second), "lancedb_bytes_after_second": size_after_second,
            "counts_after_second": counts_after_second, "third_cycle_after_space_returned": _plain(third),
            "counts_end": _counts(db), "status_lines_paused": storage_lines(paused_status),
            "accounting_after": _accounting(after), "status_lines_after": storage_lines(after),
            "inconsistencies": [str(i) for i in find_inconsistencies(db, store)],
            "versions": _live_duplicates(db, store),
            "own_phrase_found": _own_phrases(db, embedder, 40),
            "searches": {"count": searches["count"], "errors": searches["errors"][:10], "error_count": len(searches["errors"]),
                         "p50_ms": latencies[len(latencies) // 2] if latencies else None,
                         "p95_ms": latencies[int(0.95 * (len(latencies) - 1))] if latencies else None}})
        report["lifecycle"] = result
        print(json.dumps({k: result[k] for k in ("counts_at_pause", "counts_after_second", "counts_end",
                                                  "lancedb_bytes_at_pause", "lancedb_bytes_after_second",
                                                  "inconsistencies", "versions", "own_phrase_found", "searches")},
                         indent=1, default=str), flush=True)


def _own_phrases(db: Path, embedder, sample: int) -> dict:
    from syami.application.search.execution import SearchCoordinator
    from syami.application.search.planning import QueryPlanner

    coordinator = SearchCoordinator(db, QueryPlanner(), embedder=embedder)
    found = 0
    for number in range(0, 400, max(1, 400 // sample)):
        response = coordinator.search(f'"uniqueword{number:04}"')
        names = [r.document.filename for r in response.results]
        found += names == [f"note_{number:04}.txt"]
    return {"checked": len(range(0, 400, max(1, 400 // sample))), "exactly_one_correct_result": found}


def _folder_bytes(folder: Path) -> int:
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) if folder.exists() else 0


def _plain(value):
    return json.loads(json.dumps(value, default=lambda o: o.__dict__ if hasattr(o, "__dict__") else str(o)))


def _accounting(status) -> dict:
    report = status.report
    return {"exists": report.exists, "total_bytes": report.total.bytes, "files": report.total.files,
            "on_disk_estimate": report.total.on_disk, "walk_seconds": report.walk_seconds,
            "categories": {k: v.bytes for k, v in report.categories.items()},
            "indexes": [{"name": i.name, "state": i.state, "data": i.data.bytes, "fulltext": i.fulltext.bytes,
                         "metadata": i.metadata.bytes, "live_bytes": i.live_bytes} for i in status.indexes],
            "free_bytes": status.free_bytes, "reserve_bytes": status.reserve_bytes,
            "blocked": [v.reason for v in status.blocked]}


# --- part: kill ------------------------------------------------------------------------------------------------------
def child(home: str, recover: bool = False) -> dict | None:
    """Index whatever is pending, batch by batch, until the parent kills this process. With `recover`, the owner's
    start-up recovery runs first (G1.4); its report is printed as a JSON line and returned."""
    os.environ["SYAMI_HOME"] = home
    from syami.application.documents.scheduler import DocumentProcessingScheduler

    recovered = None
    if recover:
        from syami.application.recovery import recover_index_state

        report = recover_index_state(Path(home) / "syami.db")
        recovered = {"claims_released": report.claims_released, "scans_closed": report.scans_closed,
                     "errors": report.errors, "seconds": report.seconds}
        print(json.dumps({"recovery": recovered}), flush=True)

    embedder, worker = _pipeline(Path(home))
    scheduler = DocumentProcessingScheduler(worker=worker, embedder=embedder, db_path=Path(home) / "syami.db",
                                            index_maintenance=lambda db_path: {"state": "current"},
                                            reconcile_function=lambda **kw: None)
    scheduler._enabled_scope_paths = lambda: []
    scheduler.run_cycle(lambda stage: True)
    return recovered


def part_kill(base: Path, report: dict, recover: bool = False) -> None:
    from syami.application.consistency import find_inconsistencies
    from syami.application.index_registry import active_store, ensure_registry
    from syami.application.indexing import index_directory
    from syami.application.reconciliation import reconcile
    from syami.infrastructure.database.db import get_connection

    with disk_guard.Guard(base, "g1_recovery" if recover else "g0_kill", budget_gb=1.0) as guard:
        home, files = guard.scratch / "home", guard.scratch / "files"
        os.environ["SYAMI_HOME"] = str(home)
        home.mkdir(parents=True)
        _files(files, 600)
        db = home / "syami.db"
        ensure_registry(db)
        index_directory(str(files), db_path=db, vector_store=active_store(db))
        rounds = []
        for target in (60, 250, 430):
            guard.check(f"kill round {target}")
            command = [sys.executable, __file__, "--child", str(home)] + (["--recover"] if recover else [])
            log_path = guard.scratch / f"child_{target}.log"
            with open(log_path, "wb") as log:
                process = subprocess.Popen(command, cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT)
                started = time.time()
                while time.time() - started < 300:
                    if _counts(db).get("completed", 0) >= target or process.poll() is not None:
                        break
                    time.sleep(0.05)
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                process.wait(30)
            recovered = [json.loads(line)["recovery"] for line in log_path.read_text("utf-8", "replace").splitlines()
                         if line.startswith('{"recovery"')]
            store = active_store(db)
            state = {"target": target, "recovery_at_this_start": recovered[0] if recovered else None,
                     "counts_after_kill": _counts(db),
                     "inconsistencies_before_recovery": sorted({i.kind for i in find_inconsistencies(db, store)}),
                     "versions_after_kill": _live_duplicates(db, store)}
            connection = get_connection(db)
            try:
                if recover:  # nothing is edited: the next child's start-up recovery releases them (G1.4)
                    state["left_processing"] = connection.execute(
                        "SELECT COUNT(*) FROM documents WHERE processing_status = 'processing'").fetchone()[0]
                else:
                    # Documents left 'processing' by the kill are claimable again only after the 30-minute lease
                    # (Group 0 code). To continue now, the experiment expires their lease explicitly.
                    state["left_processing"] = connection.execute(
                        "UPDATE documents SET processing_started_at = processing_started_at - 3600 "
                        "WHERE processing_status = 'processing'").rowcount
                connection.commit()
            finally:
                connection.close()
            rounds.append(state)
            print(json.dumps(state), flush=True)
        guard.check("final resume")
        final_recovery = child(str(home), recover)  # finish in this process
        store = active_store(db)
        before_reconcile = sorted({i.kind for i in find_inconsistencies(db, store)})
        reconcile(db_path=db, vector_store=store)
        report["kill"] = {"recovery_mode": recover, "manual_lease_expiry": not recover,
                          "final_recovery": final_recovery, "rounds": rounds, "counts_end": _counts(db),
                          "inconsistencies_before_reconcile": before_reconcile,
                          "inconsistencies_after_reconcile": [str(i) for i in find_inconsistencies(db, store)],
                          "versions_end": _live_duplicates(db, store)}
        print(json.dumps(report["kill"], indent=1, default=str), flush=True)


def main() -> None:
    if len(sys.argv) >= 3 and sys.argv[1] == "--child":
        child(sys.argv[2], "--recover" in sys.argv[3:])
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--parts", nargs="+", default=["storage", "lifecycle", "kill"])
    parser.add_argument("--docs", type=int, default=1500)
    parser.add_argument("--recovery", action="store_true",
                        help="kill part: no manual lease expiry; each restart runs the owner's recovery (G1.4)")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"group0_validation_{time.strftime('%Y%m%d_%H%M%S')}.json"
    report: dict = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "parts": args.parts}
    try:
        for part in args.parts:
            print(f"== {part}", flush=True)
            if part == "storage":
                part_storage(Path(args.base), args.docs, report)
            elif part == "lifecycle":
                part_lifecycle(Path(args.base), report)
            elif part == "kill":
                part_kill(Path(args.base), report, args.recovery)
            out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    finally:
        out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(f"report: {out}; free now {disk_guard.free_gb(Path(args.base)):.1f} GB", flush=True)


if __name__ == "__main__":
    main()
