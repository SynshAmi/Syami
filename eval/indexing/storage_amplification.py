"""S0 storage write-amplification investigation (Work Package 1).

Usage: .venv\\Scripts\\python eval\\indexing\\storage_amplification.py <base folder> [--docs 1500] [--budget-gb 7]
           [--variants current no_auto_optimize batched]

Publishes a realistic, seeded document stream into Syami's own LanceDBVectorStore (its schema, FTS
configuration, write_document/retire path and auto-optimisation), one variant per disposable scratch
folder under disk_guard (60 GB floor, per-run budget, independent watchdog), and accounts for every
byte on disk:

- Physical bytes: the folder on disk, by category: data files (`data/*.lance`), deletion files,
  manifests (`_versions`), transaction files, FTS/vector index files (`_indices`).
- Logical bytes: `table.stats()["total_bytes"]` (the data files of the current version only).
- Every `LanceTable.optimize` call (wrapped, timing and accounting only): who called it and with which
  `cleanup_older_than`, its duration, and bytes created and removed by category; peak folder size during
  the call is sampled by a thread.

Variants:
- current: the product as shipped. Per-document `write_document` + `retire`, auto-optimise when an FTS
  index has ≥ 50 unindexed rows (`table.optimize()` with LanceDB's default 7-day cleanup).
- no_auto_optimize: the same per-document writes, auto-optimise disabled. Isolates fragments and manifests.
- batched: documents buffered and appended 100 at a time, no auto-optimise, one optimize at the end.
  A candidate publication pattern, measured, not adopted.

After each variant, the reclamation phase measures:
1. `maintain(SNAPSHOT_RETENTION)` as the reconciler calls it (1 h);
2. `optimize(cleanup_older_than=0)`;
3. with `delete_unverified=True`.

Vectors are random unit vectors and text is seeded pseudo-words: storage cost, not retrieval quality.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
import traceback
from datetime import timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import disk_guard  # noqa: E402
import winmetrics  # noqa: E402

CATEGORIES = ("data", "deletions", "manifests", "transactions", "indices", "other")


def category(rel: str) -> str:
    parts = rel.replace("\\", "/").split("/")
    if "_indices" in parts:
        return "indices"
    if "_versions" in parts:
        return "manifests"
    if "_transactions" in parts:
        return "transactions"
    if "_deletions" in parts:
        return "deletions"
    if "data" in parts and rel.endswith(".lance"):
        return "data"
    return "other"


def snapshot(folder: Path) -> dict[str, int]:
    files: dict[str, int] = {}
    for dirpath, _, names in os.walk(folder):
        for name in names:
            full = os.path.join(dirpath, name)
            try:
                files[os.path.relpath(full, folder)] = os.path.getsize(full)
            except OSError:
                pass
    return files


def by_category(files: dict[str, int]) -> dict[str, dict[str, float]]:
    out = {c: {"files": 0, "mb": 0.0} for c in CATEGORIES}
    for rel, size in files.items():
        c = out[category(rel)]
        c["files"] += 1
        c["mb"] += size / 2**20
    out["total"] = {"files": len(files), "mb": sum(files.values()) / 2**20}
    return out


def diff(before: dict[str, int], after: dict[str, int]) -> dict:
    created = {k: v for k, v in after.items() if k not in before}
    removed = {k: v for k, v in before.items() if k not in after}
    return {"created": by_category(created), "removed": by_category(removed)}


class FolderPeak:
    """Samples the folder size during an operation (peak temporary storage)."""

    def __init__(self, folder: Path, interval: float = 0.2):
        self.folder, self.interval, self.peak = folder, interval, 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, sum(snapshot(self.folder).values()))
            self._stop.wait(self.interval)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()
        self.peak = max(self.peak, sum(snapshot(self.folder).values()))


# --- workload ---------------------------------------------------------------------------------------------------
def vocabulary(seed: int, size: int = 6000) -> list[str]:
    rng = random.Random(seed)
    letters = "abcdefghijklmnopqrstuvwxyz"
    return ["".join(rng.choice(letters) for _ in range(rng.randint(3, 10))) for _ in range(size)]


def documents(n: int, seed: int = 21):
    """Seeded stream of (document_id, n_chunks). Chunk counts follow the measured small-corpus shape (about
    two chunks per document) with a tail of long documents: 96% 1-4 chunks, 3.5% 10-60, 0.5% 150-400."""
    rng = random.Random(seed)
    for doc in range(1, n + 1):
        r = rng.random()
        k = rng.randint(1, 4) if r < 0.96 else rng.randint(10, 60) if r < 0.995 else rng.randint(150, 400)
        yield doc, k


class Records:
    def __init__(self, seed: int):
        self.rng = np.random.default_rng(seed)
        self.prng = random.Random(seed)
        self.vocab = vocabulary(seed)

    def text(self) -> str:  # about 1,200 characters, like a ~256-token chunk
        return " ".join(self.prng.choice(self.vocab) for _ in range(180))[:1200]

    def vectors(self, n: int) -> np.ndarray:
        v = self.rng.standard_normal((n, 384)).astype(np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def document(self, doc: int, k: int) -> tuple[dict, list[dict]]:
        vec = self.vectors(k + 1)
        meta = {"extension": ".txt", "size": 4000 * k, "created_at": 1.0, "modified_at": 1.0}
        chunks = [{"document_id": doc, "chunk_index": j, "content_hash": f"h{doc}", "text": self.text(),
                   "vector": vec[j].tolist(), **meta, "unit_type": "paragraph", "locator": ""} for j in range(k)]
        record = {"document_id": doc, "filename_text": f"document {doc} txt", "filename_vector": vec[-1].tolist(), **meta}
        return record, chunks


def batch_add(store, table_name: str, records: list[dict], version: int) -> None:
    """Append rows of many documents in ONE LanceDB commit (the batched pattern under test). Uses the store's
    own schema validation (`_rows`) and table creation; Syami's `_add` accepts one document per call."""
    if not records:
        return
    rows = store._rows(table_name, records, version)
    table = store._get_table(table_name) or store._create_table(table_name)
    table.add(rows)


def _restore_as_shipped_auto_optimize(store, threshold: int = 50) -> None:
    """Group 0 removed the optimise-after-append from the store. To keep the S0 "current" variant reproducible,
    this re-applies the removed behaviour (lancedb_store._maybe_auto_optimize at 53593c5) to one store instance:
    after each append, `table.optimize()` (LanceDB's default 7-day cleanup) when an FTS index has at least
    `threshold` unindexed rows."""
    original_add = store._add

    def _maybe_auto_optimize(table):
        for index in table.list_indices():
            if str(getattr(index, "index_type", "")).upper() != "FTS":
                continue
            if getattr(index, "num_unindexed_rows", 0) >= threshold:
                table.optimize()
                return

    def add_then_optimize(table_name, document_id, records, version, operation="publish"):
        original_add(table_name, document_id, records, version, operation)
        if records:
            table = store._get_table(table_name)
            if table is not None:
                _maybe_auto_optimize(table)

    store._add = add_then_optimize


# --- one variant --------------------------------------------------------------------------------------------------
def run_variant(variant: str, work: Path, n_docs: int, guard: disk_guard.Guard, sample_every: int) -> dict:
    import lancedb.table as lt
    from syami.application.reconciliation import SNAPSHOT_RETENTION
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    lance = work / "lancedb"
    store = LanceDBVectorStore(db_path=lance, model_id="all-MiniLM-L6-v2")
    if variant == "current":
        _restore_as_shipped_auto_optimize(store)
    records = Records(42)
    optimize_log: list[dict] = []
    original = lt.LanceTable.optimize

    def wrapped(self, *args, **kwargs):
        guard.check("before optimize")
        caller = "".join(traceback.format_stack(limit=4)[:-1])
        who = "auto_optimize" if "_maybe_auto_optimize" in caller else "maintain" if "maintain" in caller else "explicit"
        before = snapshot(lance)
        stats_before = self.stats()
        start = time.perf_counter()
        with FolderPeak(lance) as peak:
            result = original(self, *args, **kwargs)
        after = snapshot(lance)
        entry = {"table": self.name, "who": who, "cleanup_older_than": str(kwargs.get("cleanup_older_than")),
                 "seconds": time.perf_counter() - start, "logical_mb_before": stats_before["total_bytes"] / 2**20,
                 "fragments_before": stats_before["fragment_stats"]["num_fragments"],
                 "folder_mb_before": sum(before.values()) / 2**20, "folder_mb_after": sum(after.values()) / 2**20,
                 "peak_mb_during": peak.peak / 2**20, **diff(before, after)}
        optimize_log.append(entry)
        return result
    lt.LanceTable.optimize = wrapped

    samples: list[dict] = []
    chunks_total = 0
    publish_lat: list[float] = []
    published = 0
    stopped = None
    buffered_records: list[dict] = []
    buffered_chunks: list[dict] = []
    version = 0
    t_start = time.perf_counter()

    def sample(label: str) -> None:
        files = snapshot(lance)
        entry = {"label": label, "docs": published, "chunks": chunks_total, "elapsed_s": time.perf_counter() - t_start,
                 "physical": by_category(files), "optimize_calls": len(optimize_log),
                 "publish_p50_ms": (sorted(publish_lat)[len(publish_lat) // 2] * 1000) if publish_lat else None,
                 "publish_p95_ms": (sorted(publish_lat)[int(0.95 * (len(publish_lat) - 1))] * 1000) if publish_lat else None}
        for name in ("chunks", "documents"):
            table = store._get_table(name)
            if table is not None:
                s = table.stats()
                entry[f"{name}_logical_mb"] = s["total_bytes"] / 2**20
                entry[f"{name}_rows"] = s["num_rows"]
                entry[f"{name}_fragments"] = s["fragment_stats"]["num_fragments"]
                entry[f"{name}_versions"] = len(table.list_versions())
        samples.append(entry)
        print(f"   [{variant}] {label}: docs={published} chunks={chunks_total} disk={entry['physical']['total']['mb']:.1f} MB "
              f"(data {entry['physical']['data']['mb']:.1f}, idx {entry['physical']['indices']['mb']:.1f}, files "
              f"{entry['physical']['total']['files']}) logical chunks={entry.get('chunks_logical_mb', 0):.1f} MB "
              f"optimize={len(optimize_log)}", flush=True)

    try:
        for doc, k in documents(n_docs):
            record, chunks = records.document(doc, k)
            if variant == "batched":
                buffered_records.append(record)
                buffered_chunks.extend(chunks)
                if len(buffered_records) == 100:
                    guard.check(f"batch at doc {doc}")
                    s = time.perf_counter()
                    version += 1
                    batch_add(store, "chunks", buffered_chunks, version)
                    batch_add(store, "documents", buffered_records, version)
                    publish_lat.append((time.perf_counter() - s) / len(buffered_records))
                    buffered_records, buffered_chunks = [], []
            else:
                if doc % 25 == 0:
                    guard.check(f"doc {doc}")
                s = time.perf_counter()
                v = store.write_document(document_id=doc, document_record=record, chunk_records=chunks)
                store.retire(doc, v, v)
                publish_lat.append(time.perf_counter() - s)
            published, chunks_total = doc, chunks_total + k
            if doc % sample_every == 0:
                guard.check(f"sample at {doc}")
                sample(f"after {doc}")
        if buffered_records:
            version += 1
            batch_add(store, "chunks", buffered_chunks, version)
            batch_add(store, "documents", buffered_records, version)
        if variant == "batched":
            for name in ("chunks", "documents"):
                store._get_table(name).optimize()
    except disk_guard.DiskFloorReached as error:
        stopped = str(error)
        print(f"   [{variant}] STOPPED by disk guard: {error}", flush=True)
    sample("end of publication")

    reclaim: dict = {}
    if stopped is None:
        try:
            for step, call in (("maintain(SNAPSHOT_RETENTION=1h) as the reconciler", lambda: store.maintain(SNAPSHOT_RETENTION)),
                               ("optimize(cleanup_older_than=0)", lambda: [store._get_table(t).optimize(cleanup_older_than=timedelta(0))
                                                                         for t in ("chunks", "documents")]),
                               ("optimize(cleanup_older_than=0, delete_unverified=True)",
                                lambda: [store._get_table(t).optimize(cleanup_older_than=timedelta(0), delete_unverified=True)
                                         for t in ("chunks", "documents")])):
                guard.check(step)
                before = snapshot(lance)
                start = time.perf_counter()
                with FolderPeak(lance) as peak:
                    call()
                after = snapshot(lance)
                reclaim[step] = {"seconds": time.perf_counter() - start, "mb_before": sum(before.values()) / 2**20,
                                 "mb_after": sum(after.values()) / 2**20, "peak_mb_during": peak.peak / 2**20,
                                 "files_before": len(before), "files_after": len(after), "after": by_category(after)}
                print(f"   [{variant}] {step}: {reclaim[step]['mb_before']:.1f} -> {reclaim[step]['mb_after']:.1f} MB "
                      f"(peak {reclaim[step]['peak_mb_during']:.1f}) in {reclaim[step]['seconds']:.1f}s", flush=True)
        except disk_guard.DiskFloorReached as error:
            reclaim["stopped"] = str(error)
    lt.LanceTable.optimize = original
    final = store._get_table("chunks").stats() if store._get_table("chunks") is not None else None
    return {"variant": variant, "docs_requested": n_docs, "docs_published": published, "chunks": chunks_total,
            "stopped": stopped, "samples": samples, "optimize_calls": optimize_log, "reclamation": reclaim,
            "final_chunks_logical_mb": final["total_bytes"] / 2**20 if final else None,
            "raw_vector_mb": (chunks_total + published) * 384 * 4 / 2**20}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--docs", type=int, default=1500)
    parser.add_argument("--budget-gb", type=float, default=7.0)
    parser.add_argument("--sample-every", type=int, default=100)
    parser.add_argument("--variants", nargs="+", default=["current", "no_auto_optimize", "batched"])
    args = parser.parse_args()
    report = {"machine": winmetrics.machine_info(), "docs": args.docs, "variants": []}
    out = ROOT / "eval" / "local" / "indexing" / f"storage_amplification_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        for variant in args.variants:
            with disk_guard.Guard(Path(args.base), f"amp_{variant}", budget_gb=args.budget_gb) as guard:
                os.environ["SYAMI_HOME"] = str(guard.scratch / "_home")
                result = run_variant(variant, guard.scratch, args.docs, guard, args.sample_every)
                result["disk_guard"] = {"start_free_gb": guard.start_free, "min_free_gb": guard.min_free,
                                        "budget_gb": guard.budget_gb}
                report["variants"].append(result)
                out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
            print(f"[{variant}] scratch removed; free now {disk_guard.free_gb(Path(args.base)):.1f} GB", flush=True)
    finally:
        out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(f"report: {out}")


if __name__ == "__main__":
    main()
