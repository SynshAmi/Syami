"""Group 1 baseline (G1.0): today's single-document publication measured with the Audit §3.4 accounting
(storage_measure.py), so G1.3-G1.6 compare like with like. Synthetic data only, never the real workspace or the
real Syami home; every part runs in its own disk_guard scratch folder (60 GB floor, budget, independent
watchdog, token-owned cleanup).

Usage: .venv\\Scripts\\python eval\\indexing\\group1_baseline.py <base folder> [--parts s0_store pipeline]

Parts:
- s0_store: the S0 workload (storage_amplification.py: seed 42, 1,500 documents, 6,948 chunks) published through
  Syami's own LanceDBVectorStore per document (write_document + retire) with the interim upkeep (maintain every
  250 documents, 1 h retention): the Group 0 product path at store level. Two hash variants:
  `s0_hashes` (content_hash "h{doc}", locator "", exactly as S0/Group 0, for continuity) and
  `realistic_hashes` (64-character hex content hashes and "paragraph_index=n" locators, as the product writes).
  Time points: end of publication; after maintain(1 h); after full reclamation (optimize(cleanup_older_than=0),
  a reference only). Peak sampled every 0.2 s during publication.
- pipeline: the Group 0 lifecycle fixture (400 seeded text files) through the real scan, the real worker, the
  real processing service, real SQLite and LanceDB, one scheduler cycle with the lane's checkpoint (scan,
  maintain, process in batches of 10 with upkeep, reconcile), the deterministic bag-of-words embedder, and a
  search thread throughout (the 135 ms Group 0 reference was measured the same way). Every §3.4 category
  including SQLite main/WAL/SHM.

Not covered (labelled in the report): realistic natural-language text (needs the D6 corpus decision), real model
embeddings, images, steady state over two 1 h retention windows, rebuilds.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
for entry in (ROOT / "src", ROOT, ROOT / "eval", Path(__file__).resolve().parent):
    if str(entry) not in sys.path:
        sys.path.insert(0, str(entry))

import disk_guard  # noqa: E402
import storage_measure as sm  # noqa: E402
import winmetrics  # noqa: E402

OUT = ROOT / "eval" / "local" / "indexing"


def _percentiles(values: list[float], scale: float = 1000.0) -> dict:
    ordered = sorted(values)
    if not ordered:
        return {}
    pick = lambda q: round(ordered[min(len(ordered) - 1, int(q * (len(ordered) - 1)))] * scale, 2)  # noqa: E731
    return {"n": len(ordered), "p50": pick(0.5), "p95": pick(0.95), "max": round(ordered[-1] * scale, 2)}


def _table_versions(store) -> dict[str, int]:
    out = {}
    for name in ("chunks", "documents"):
        table = store._get_table(name)
        out[name] = table.version if table is not None else 0
    return out


# --- part: s0_store --------------------------------------------------------------------------------------------------
def part_s0_store(base: Path, n_docs: int, report: dict, peak_interval: float = 0.2,
                  variants: tuple[str, ...] = ("s0_hashes", "realistic_hashes")) -> None:
    from datetime import timedelta

    import storage_amplification as amp
    from syami.application.documents.upkeep import PublicationUpkeep
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    class RealisticRecords(amp.Records):
        def document(self, doc, k):
            record, chunks = super().document(doc, k)
            digest = hashlib.sha256(f"document {doc}".encode()).hexdigest()
            for chunk in chunks:
                chunk["content_hash"] = digest
                chunk["locator"] = f"paragraph_index={chunk['chunk_index']}"
            return record, chunks

    results = []
    for variant, records in (("s0_hashes", amp.Records(42)), ("realistic_hashes", RealisticRecords(42))):
        if variant not in variants:
            continue
        with disk_guard.Guard(base, f"g1b_{variant}", budget_gb=2.0) as guard:
            os.environ["SYAMI_HOME"] = str(guard.scratch / "_home")
            lance = guard.scratch / "lancedb"
            store = LanceDBVectorStore(db_path=lance, model_id="all-MiniLM-L6-v2")
            upkeep = PublicationUpkeep()
            publish_s, maintain_log = [], []
            maintenance_commits = 0
            published = chunks = text_bytes = hash_bytes = 0
            stopped = None
            started = time.perf_counter()
            with sm.ProcessPeakSampler(lance, peak_interval or 3600.0) as peak:
                try:
                    for doc, k in amp.documents(n_docs):
                        record, chunk_records = records.document(doc, k)
                        text_bytes += sum(len(c["text"].encode()) for c in chunk_records)
                        hash_bytes += sum(len(c["content_hash"]) + len(c["locator"]) for c in chunk_records)
                        if doc % 25 == 0:
                            guard.check(f"doc {doc}")
                        t = time.perf_counter()
                        version = store.write_document(document_id=doc, document_record=record,
                                                       chunk_records=chunk_records)
                        store.retire(doc, version, version)
                        publish_s.append(time.perf_counter() - t)
                        published, chunks = doc, chunks + k
                        before = sum(_table_versions(store).values())
                        t = time.perf_counter()
                        outcome = upkeep.published(store, 1)
                        if outcome:
                            commits = sum(_table_versions(store).values()) - before
                            maintenance_commits += commits
                            maintain_log.append({"doc": doc, "outcome": str(outcome), "commits": commits,
                                                 "seconds": round(time.perf_counter() - t, 3)})
                except disk_guard.DiskFloorReached as error:
                    stopped = str(error)
            elapsed = time.perf_counter() - started
            versions = _table_versions(store)
            total_commits = sum(versions.values())
            points = {"end_of_publication": sm.measure(lance, index_root_name="lancedb"),
                      "tables_end_of_publication": sm.lancedb_tables(lance)}
            if stopped is None:
                guard.check("maintain(1h)")
                store.maintain(timedelta(hours=1))
                points["after_maintain_1h"] = sm.measure(lance, index_root_name="lancedb")
                guard.check("full reclamation")
                for name in ("chunks", "documents"):
                    store._get_table(name).optimize(cleanup_older_than=timedelta(0))
                points["after_full_reclamation_reference"] = sm.measure(lance, index_root_name="lancedb")
                points["tables_after_full_reclamation"] = sm.lancedb_tables(lance)
            end = points["end_of_publication"]
            results.append({
                "variant": variant, "stopped": stopped,
                "workload": {"documents": published, "chunks": chunks, "chunk_text_utf8_bytes": text_bytes,
                             "hash_and_locator_bytes": hash_bytes, "vectors": "random unit float32 x 384",
                             "text": "seeded pseudo-words, ~1,200 characters per chunk"},
                "time_points": points, "peak_during_publication": peak.report(),
                "commits": {"chunks_table_latest_version": versions["chunks"],
                            "documents_table_latest_version": versions["documents"],
                            "total": total_commits, "maintenance": maintenance_commits,
                            "publication": total_commits - maintenance_commits},
                "ratios": sm.ratios(end, published, chunks, text_bytes, total_commits - maintenance_commits),
                "publish_ms": _percentiles(publish_s), "maintains": maintain_log,
                "elapsed_s": round(elapsed, 1), "docs_per_s": round(published / elapsed, 2),
                "guard": {"start_free_gb": round(guard.start_free, 2), "min_free_gb": round(guard.min_free, 2),
                          "budget_gb": guard.budget_gb}})
            r = results[-1]
            print(f"   [{variant}] {published} docs {chunks} chunks in {elapsed:.0f}s; end "
                  f"{end['total']['logical']['MiB']} MiB logical / {end['total']['allocated']['MiB']} MiB allocated "
                  f"in {end['total']['files']} files; commits pub {r['commits']['publication']} "
                  f"maint {maintenance_commits}; peak {r['peak_during_publication']['peak_logical']['MiB']} MiB",
                  flush=True)
    report["s0_store"] = results


# --- part: pipeline ----------------------------------------------------------------------------------------------------
def part_pipeline(base: Path, report: dict, peak_interval: float = 0.2) -> None:
    from datetime import timedelta

    from group0_validation import _files, _pipeline
    from syami.application.consistency import find_inconsistencies
    from syami.application.documents.scheduler import DocumentProcessingScheduler
    from syami.application.folders import add_folder
    from syami.application.index_registry import active_store, ensure_registry
    from syami.application.search.execution import SearchCoordinator
    from syami.application.search.planning import QueryPlanner
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    with disk_guard.Guard(base, "g1b_pipeline", budget_gb=1.0) as guard:
        home, files = guard.scratch / "home", guard.scratch / "files"
        os.environ["SYAMI_HOME"] = str(home)
        # A scratch base under %LOCALAPPDATA%\Temp is a mandatory safety exclusion (D-094); as tests/conftest.py
        # does, point the application-data variables at scratch folders so the fixture can be indexed.
        saved_env = {key: os.environ.get(key) for key in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = str(guard.scratch / "localappdata")
        os.environ["APPDATA"] = str(guard.scratch / "appdata")
        home.mkdir(parents=True)
        _files(files, 400)
        source_bytes = sum(p.stat().st_size for p in files.rglob("*.txt"))
        db = home / "syami.db"
        ensure_registry(db)
        add_folder(db, str(files))
        embedder, worker = _pipeline(home)

        # Timing and commit counting only (wrapping, no behaviour change).
        timings = {"write_document": [], "retire": [], "maintain": []}
        maintenance_commits = {"n": 0}
        original_write, original_retire = LanceDBVectorStore.write_document, LanceDBVectorStore.retire
        original_maintain = LanceDBVectorStore.maintain

        def write_document(self, *args, **kwargs):
            t = time.perf_counter()
            try:
                return original_write(self, *args, **kwargs)
            finally:
                timings["write_document"].append(time.perf_counter() - t)

        def retire(self, *args, **kwargs):
            t = time.perf_counter()
            try:
                return original_retire(self, *args, **kwargs)
            finally:
                timings["retire"].append(time.perf_counter() - t)

        def maintain(self, *args, **kwargs):
            before = sum(_table_versions(self).values())
            t = time.perf_counter()
            try:
                return original_maintain(self, *args, **kwargs)
            finally:
                timings["maintain"].append(time.perf_counter() - t)
                maintenance_commits["n"] += sum(_table_versions(self).values()) - before

        LanceDBVectorStore.write_document, LanceDBVectorStore.retire = write_document, retire
        LanceDBVectorStore.maintain = maintain
        # Search channel failures (the search degrades and carries on): recorded with their message and time.
        from syami.infrastructure.vector.errors import ChannelUnavailable

        channel_failures: list[dict] = []
        original_search, original_get = LanceDBVectorStore._search, LanceDBVectorStore._get_table_for_search
        run_started = time.perf_counter()

        def _recorded(function):
            def wrapper(self, *args, **kwargs):
                try:
                    return function(self, *args, **kwargs)
                except ChannelUnavailable as error:
                    channel_failures.append({"at_s": round(time.perf_counter() - run_started, 2),
                                             "error": str(error)[:400]})
                    raise
            return wrapper

        LanceDBVectorStore._search = _recorded(original_search)
        LanceDBVectorStore._get_table_for_search = _recorded(original_get)

        searches = {"count": 0, "errors": [], "latency": []}
        stop = threading.Event()

        def searching():
            coordinator = SearchCoordinator(db, QueryPlanner(), embedder=embedder)
            number = 0
            while not stop.is_set():
                started = time.perf_counter()
                try:
                    coordinator.search(f'"uniqueword{number % 400:04}"')
                    searches["latency"].append(time.perf_counter() - started)
                except Exception as error:  # recorded, never hidden
                    searches["errors"].append(f"{type(error).__name__}: {error}"[:200])
                searches["count"] += 1
                number += 7
                stop.wait(0.05)

        def checkpoint(stage: str) -> bool:
            guard.check(stage)
            return True

        try:
            before = sm.measure(home)
            reader = threading.Thread(target=searching, daemon=True)
            scheduler = DocumentProcessingScheduler(worker=worker, embedder=embedder, db_path=db,
                                                    index_maintenance=lambda db_path: {"state": "current"})
            started = time.perf_counter()
            with sm.ProcessPeakSampler(home, peak_interval or 3600.0) as peak:
                reader.start()
                cycle = scheduler.run_cycle(checkpoint)
                stop.set()
                reader.join(10)
            elapsed = time.perf_counter() - started
            store = active_store(db)
            index_folder = Path(store._db_path) if hasattr(store, "_db_path") else home / "lancedb"
            tables_end = sm.lancedb_tables(index_folder)
            commits_total = sum(t["latest_version"] for t in tables_end.values())
            end = sm.measure(home)
            chunk_tokens = _chunk_tokens(index_folder)
            inconsistencies = sorted({i.kind for i in find_inconsistencies(db, store)})
            guard.check("maintain(1h)")
            store.maintain(timedelta(hours=1))
            after_maintain = sm.measure(home)
            documents = sm.sqlite_payloads(db).get("documents", {}).get("completed", 0)
            chunks = tables_end.get("chunks", {}).get("rows", 0)
            report["pipeline"] = {
                "workload": {"files": 400, "format": ".txt only", "source_text_utf8_bytes": source_bytes,
                             "documents_completed": documents, "chunks": chunks,
                             "chunk_tokens_whitespace_words": chunk_tokens,
                             "embedder": "bag-of-words (deterministic, 384-d, real model id); not quality"},
                "cycle": _plain(cycle), "elapsed_s": round(elapsed, 2),
                "docs_per_s": round(documents / elapsed, 2) if elapsed else None,
                "time_points": {"before": before, "end_of_cycle": end, "after_maintain_1h": after_maintain},
                "tables_end_of_cycle": tables_end, "sqlite": sm.sqlite_payloads(db),
                "peak_during_cycle": peak.report(),
                "commits": {"total": commits_total, "maintenance": maintenance_commits["n"],
                            "publication": commits_total - maintenance_commits["n"]},
                "ratios": sm.ratios(end, documents, chunks, source_bytes, commits_total - maintenance_commits["n"]),
                "timing_ms": {name: _percentiles(values) for name, values in timings.items()},
                "searches": {"count": searches["count"], "error_count": len(searches["errors"]),
                             "errors": searches["errors"][:10], "latency_ms": _percentiles(searches["latency"])},
                "search_channel_failures": {"count": len(channel_failures), "first": channel_failures[:10]},
                "inconsistencies": inconsistencies,
                "guard": {"start_free_gb": round(guard.start_free, 2), "min_free_gb": round(guard.min_free, 2)}}
        finally:
            LanceDBVectorStore.write_document, LanceDBVectorStore.retire = original_write, original_retire
            LanceDBVectorStore.maintain = original_maintain
            LanceDBVectorStore._search, LanceDBVectorStore._get_table_for_search = original_search, original_get
            for key, value in saved_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        p = report["pipeline"]
        print(f"   [pipeline] {documents} docs {chunks} chunks in {elapsed:.1f}s; end total "
              f"{end['total']['logical']['MiB']} MiB (sqlite {end['sqlite_total']['logical']['MiB']} MiB); commits "
              f"pub {p['commits']['publication']} maint {p['commits']['maintenance']}; search p95 "
              f"{p['searches']['latency_ms'].get('p95')} ms, errors {p['searches']['error_count']}", flush=True)


def _chunk_tokens(index_folder: Path) -> dict:
    import lancedb

    table = lancedb.connect(str(index_folder)).open_table("chunks")
    counts = sorted(len(text.split()) for text in table.to_arrow().column("text").to_pylist())
    if not counts:
        return {}
    return {"p50": counts[len(counts) // 2], "p95": counts[int(0.95 * (len(counts) - 1))], "max": counts[-1]}


def _plain(value):
    return json.loads(json.dumps(value, default=lambda o: getattr(o, "__dict__", str(o))))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--parts", nargs="+", default=["s0_store", "pipeline"])
    parser.add_argument("--docs", type=int, default=1500)
    parser.add_argument("--pipeline-peak-interval", type=float, default=0.2,
                        help="0 samples only at the start and end (to check the sampler's own cost)")
    parser.add_argument("--s0-peak-interval", type=float, default=0.2, help="0: timing-only run")
    parser.add_argument("--s0-variants", nargs="+", default=["s0_hashes", "realistic_hashes"])
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    out = OUT / f"group1_baseline_{time.strftime('%Y%m%d_%H%M%S')}.json"
    base = Path(args.base)
    report: dict = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "parts": args.parts,
                    "environment": {**winmetrics.machine_info(), **sm.volume_info(base)},
                    "settings": {"publisher": "single (per document; today's only path)", "retention": "1 h",
                                 "upkeep_every_documents": 250, "lane_batch": 10},
                    "measurement": "eval/indexing/storage_measure.py (Audit §3.4); bytes are integers, MiB = 2^20, "
                                   "MB = 10^6"}
    try:
        for part in args.parts:
            print(f"== {part}", flush=True)
            if part == "s0_store":
                part_s0_store(base, args.docs, report, args.s0_peak_interval, tuple(args.s0_variants))
            elif part == "pipeline":
                part_pipeline(base, report, args.pipeline_peak_interval)
            out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    finally:
        report["free_gb_end"] = round(disk_guard.free_gb(base), 2)
        out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(f"report: {out}; free now {report['free_gb_end']} GB", flush=True)


if __name__ == "__main__":
    main()
