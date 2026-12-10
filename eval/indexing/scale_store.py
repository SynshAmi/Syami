"""S0 derived-store measurements (SYAMI_INDEXING_PLAN_REVIEW.md §3.2: reconciliation, summaries, fragments).

Usage: .venv\\Scripts\\python eval\\indexing\\scale_store.py <disposable folder> [--docs 10000 50000 100000]
       [--chunks-per-doc 5] [--interleaved 1000]

Part 1 (scale): for each size, a LanceDB index in Syami's own schema (LanceDBVectorStore, FTS created as
the product does) bulk-loaded with random unit vectors and text, plus a matching SQLite catalogue
(completed rows whose live versions point at the loaded rows). Measures version_summary and a full
reconcile() (time and the process's peak private bytes, sampled), and vector / full-text search latency.

Part 2 (write amplification): starting from the compacted 10k index, publishes documents one at a time
through the product path (write_document, then retire), as the processing worker does, and records
data files, manifests, per-write latency and search latency as fragments accumulate; then the time of
maintain() (compaction, FTS update, snapshot cleanup) and the state after it.
Random vectors measure cost, not retrieval quality.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pyarrow as pa

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import disk_guard  # noqa: E402
import winmetrics  # noqa: E402
from e2e_baseline import lance_files, folder_size, pct  # noqa: E402

WORDS = "kernel ledger thesis cluster pipeline semester harvest vendor protocol syllabus matrix tensor archive".split()


class PeakPrivate:
    def __init__(self):
        self.peak, self._stop = 0, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            s = winmetrics.sample_process(os.getpid())
            if s:
                self.peak = max(self.peak, s.private_bytes)
            self._stop.wait(0.05)

    def __enter__(self):
        s = winmetrics.sample_process(os.getpid())
        self.base = s.private_bytes if s else 0
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()

    @property
    def peak_delta_mb(self):
        return (self.peak - self.base) / 2**20


def unit_vectors(rng: np.random.Generator, n: int) -> np.ndarray:
    v = rng.standard_normal((n, 384)).astype(np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def build(base: Path, docs: int, per_doc: int, seed: int = 3):
    from syami.infrastructure.database.db import get_connection, init_db
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
    from syami.infrastructure.vector.schema import CHUNKS_SCHEMA, FILENAMES_SCHEMA

    db = base / "syami.db"
    init_db(db)
    store = LanceDBVectorStore(db_path=base / "lancedb", model_id="all-MiniLM-L6-v2")
    rng = np.random.default_rng(seed)
    prng = random.Random(seed)
    version = 1_000
    chunks_table = store._create_table("chunks")
    names_table = store._create_table("documents")
    batch_docs = 5_000
    for start in range(0, docs, batch_docs):
        ids = list(range(start + 1, min(docs, start + batch_docs) + 1))
        n_chunks = len(ids) * per_doc
        cv = unit_vectors(rng, n_chunks)
        chunks = pa.table({
            "document_id": pa.array([i for i in ids for _ in range(per_doc)], pa.int64()),
            "chunk_index": pa.array([k for _ in ids for k in range(per_doc)], pa.int32()),
            "row_version": pa.array([version] * n_chunks, pa.int64()),
            "content_hash": pa.array([f"h{i}" for i in ids for _ in range(per_doc)]),
            "text": pa.array([" ".join(prng.choice(WORDS) for _ in range(60)) + f" doc{i}" for i in ids for _ in range(per_doc)]),
            "vector": pa.FixedSizeListArray.from_arrays(pa.array(cv.ravel(), pa.float32()), 384).cast(CHUNKS_SCHEMA.field("vector").type),
            "extension": pa.array([".txt"] * n_chunks), "size": pa.array([1000] * n_chunks, pa.int64()),
            "created_at": pa.array([1.0] * n_chunks), "modified_at": pa.array([1.0] * n_chunks),
            "unit_type": pa.array(["paragraph"] * n_chunks), "locator": pa.array([""] * n_chunks),
        }, schema=CHUNKS_SCHEMA)
        chunks_table.add(chunks)
        nv = unit_vectors(rng, len(ids))
        names = pa.table({
            "document_id": pa.array(ids, pa.int64()), "row_version": pa.array([version] * len(ids), pa.int64()),
            "filename_text": pa.array([f"file {i} txt" for i in ids]),
            "filename_vector": pa.FixedSizeListArray.from_arrays(pa.array(nv.ravel(), pa.float32()), 384).cast(FILENAMES_SCHEMA.field("filename_vector").type),
            "extension": pa.array([".txt"] * len(ids)), "size": pa.array([1000] * len(ids), pa.int64()),
            "created_at": pa.array([1.0] * len(ids)), "modified_at": pa.array([1.0] * len(ids)),
        }, schema=FILENAMES_SCHEMA)
        names_table.add(names)
    from datetime import timedelta
    for table in (chunks_table, names_table):  # compact once and drop the load's history (no extra copy kept)
        table.optimize(cleanup_older_than=timedelta(0))
    c = get_connection(db)
    c.execute("PRAGMA synchronous = OFF")
    c.execute("INSERT INTO scan_scopes (id, path, display_path, enabled, created_at) VALUES (1, 'c:\\bench', 'c:\\bench', 1, 0)")
    c.executemany("""INSERT INTO documents (id, path, display_path, filename, extension, size, created_at, modified_at,
        content_hash, processing_status, content_state, indexed_content_hash, indexed_chunk_version, indexed_filename_version, scope_id)
        VALUES (?, ?, ?, ?, '.txt', 1000, 1.0, 1.0, ?, 'completed', 'content_indexed', ?, ?, ?, 1)""",
                  [(i, f"c:\\bench\\file{i}.txt", f"c:\\bench\\file{i}.txt", f"file{i}.txt", f"h{i}", f"h{i}", version, version)
                   for i in range(1, docs + 1)])
    c.commit()
    c.close()
    from syami.application.index_registry import ensure_registry
    return db, store


def search_latency(store, rng, n: int = 20) -> dict:
    vec, lex = [], []
    for _ in range(n):
        q = unit_vectors(rng, 1)[0].tolist()
        s = time.perf_counter(); store.search_chunks_vector(q, limit=20); vec.append(time.perf_counter() - s)
        s = time.perf_counter(); store.search_chunks_lexical(random.choice(WORDS) + " " + random.choice(WORDS), limit=20); lex.append(time.perf_counter() - s)
    return {"vector_p50_ms": pct(vec, .5) * 1000, "vector_p95_ms": pct(vec, .95) * 1000,
            "fts_p50_ms": pct(lex, .5) * 1000, "fts_p95_ms": pct(lex, .95) * 1000}


def part1(base: Path, docs: int, per_doc: int) -> dict:
    from syami.application.reconciliation import reconcile

    work = base / f"store_{docs}"
    work.mkdir(parents=True)
    start = time.perf_counter()
    db, store = build(work, docs, per_doc)
    out = {"docs": docs, "chunks": docs * per_doc, "build_s": time.perf_counter() - start,
           "lancedb_mb": folder_size(work / "lancedb") / 2**20}
    with PeakPrivate() as peak:
        s = time.perf_counter(); summary = store.version_summary(); out["version_summary_s"] = time.perf_counter() - s
    out["version_summary_peak_private_delta_mb"] = peak.peak_delta_mb
    out["version_summary_documents"] = len(summary)
    del summary
    with PeakPrivate() as peak:
        s = time.perf_counter(); report = reconcile(db_path=db, vector_store=store, embedder=None)
        out["reconcile_s"] = time.perf_counter() - s
    out["reconcile_peak_private_delta_mb"] = peak.peak_delta_mb
    out["reconcile_report"] = report.__dict__
    out["search"] = search_latency(store, np.random.default_rng(1))
    return out, work, db, store


def part2(work: Path, db: Path, store, writes: int, per_doc: int) -> dict:
    from syami.infrastructure.database.db import get_connection
    from syami.infrastructure.vector.schema import filename_text

    rng = np.random.default_rng(9)
    prng = random.Random(9)
    lance = work / "lancedb"
    samples, write_lat = [], []
    c = get_connection(db)
    for k in range(writes):
        doc = 1 + (k * 7919) % 10_000
        vectors = unit_vectors(rng, per_doc + 1)
        chunk_records = [{"document_id": doc, "chunk_index": j, "content_hash": f"n{k}",
                          "text": " ".join(prng.choice(WORDS) for _ in range(60)), "vector": vectors[j].tolist(),
                          "extension": ".txt", "size": 1000, "created_at": 1.0, "modified_at": 1.0,
                          "unit_type": "paragraph", "locator": ""} for j in range(per_doc)]
        record = {"document_id": doc, "filename_text": filename_text(f"file{doc}.txt"), "filename_vector": vectors[-1].tolist(),
                  "extension": ".txt", "size": 1000, "created_at": 1.0, "modified_at": 1.0}
        s = time.perf_counter()
        version = store.write_document(document_id=doc, document_record=record, chunk_records=chunk_records)
        c.execute("UPDATE documents SET indexed_chunk_version = ?, indexed_filename_version = ?, content_hash = ?, "
                  "indexed_content_hash = ? WHERE id = ?", (version, version, f"n{k}", f"n{k}", doc))
        c.commit()
        store.retire(doc, version, version)
        write_lat.append(time.perf_counter() - s)
        if (k + 1) in (1, 10, 100, 250, 500, 1000, 2000, 5000) or k + 1 == writes:
            samples.append({"writes": k + 1, **lance_files(lance), "lancedb_mb": folder_size(lance) / 2**20,
                            "write_p50_ms": pct(write_lat, .5) * 1000, "write_p95_ms": pct(write_lat, .95) * 1000,
                            **search_latency(store, rng, 10)})
            print("   ", samples[-1], flush=True)
    c.close()
    from syami.application.reconciliation import SNAPSHOT_RETENTION
    s = time.perf_counter()
    store.maintain(SNAPSHOT_RETENTION)
    maintain_s = time.perf_counter() - s
    after = {**lance_files(lance), "lancedb_mb": folder_size(lance) / 2**20, **search_latency(store, rng, 10)}
    from datetime import timedelta
    s = time.perf_counter()
    store.maintain(timedelta(seconds=0))
    cleanup_s = time.perf_counter() - s
    after_cleanup = {**lance_files(lance), "lancedb_mb": folder_size(lance) / 2**20}
    return {"writes": writes, "samples": samples, "maintain_s": maintain_s, "after_maintain": after,
            "maintain_zero_retention_s": cleanup_s, "after_zero_retention": after_cleanup}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--docs", type=int, nargs="+", default=[10_000, 50_000, 100_000])
    parser.add_argument("--chunks-per-doc", type=int, default=5)
    parser.add_argument("--interleaved", type=int, default=0)  # superseded by storage_amplification.py
    parser.add_argument("--budget-gb", type=float, default=8.0)
    args = parser.parse_args()
    guard = disk_guard.Guard(Path(args.base), "store", budget_gb=args.budget_gb, stale_seconds=3600).__enter__()
    base = guard.scratch
    os.environ["SYAMI_HOME"] = str(base / "_home")
    report = {"machine": winmetrics.machine_info(), "part1": [], "part2": None}
    try:
        for docs in sorted(args.docs):
            guard.check(f"build {docs}")
            out, work, db, store = part1(base, docs, args.chunks_per_doc)
            out["disk_free_gb_after"] = disk_guard.free_gb(base)
            report["part1"].append(out)
            print(json.dumps({k: v for k, v in out.items() if k != "reconcile_report"}, default=str), flush=True)
            if docs == min(args.docs) and args.interleaved:
                report["part2"] = part2(work, db, store, args.interleaved, 3)
            shutil.rmtree(work, ignore_errors=True)
    except disk_guard.DiskFloorReached as error:
        report["stopped"] = str(error)
        print("STOPPED by disk guard:", error)
    finally:
        report["disk_guard"] = {"start_free_gb": guard.start_free, "min_free_gb": guard.min_free}
        guard.__exit__(None, None, None)
        out_file = ROOT / "eval" / "local" / "indexing" / f"scale_store_{time.strftime('%Y%m%d_%H%M%S')}.json"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(f"report: {out_file}")


if __name__ == "__main__":
    main()
