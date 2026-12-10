"""S0 micro-experiment: full-text and vector search cost with rows not yet in the indexes (Work Package 4 input).

Usage: .venv\\Scripts\\python eval\\indexing\\fts_unindexed.py <base folder> [--indexed 50000] [--unindexed 0 1000 5000 20000 50000]

Syami's FTS index is created once and brought up to date by optimize(); rows appended since then are
still searched (D-048) by a flat scan. This measures search latency (Syami's own search_chunks_lexical and
search_chunks_vector) as unindexed rows accumulate, and the time and disk cost of one optimize()
that folds them in. It answers whether the FTS index can be updated periodically instead of every
50 rows. Disk use is bounded by disk_guard.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from datetime import timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import disk_guard  # noqa: E402
from storage_amplification import Records, batch_add, snapshot  # noqa: E402


def latency(store, records: Records, words: list[str], n: int = 15) -> dict:
    fts, vec = [], []
    for _ in range(n):
        q = " ".join(random.choice(words) for _ in range(2))
        s = time.perf_counter(); store.search_chunks_lexical(q, limit=20); fts.append(time.perf_counter() - s)
        v = records.vectors(1)[0].tolist()
        s = time.perf_counter(); store.search_chunks_vector(v, limit=20); vec.append(time.perf_counter() - s)
    fts.sort(); vec.sort()
    return {"fts_p50_ms": fts[len(fts) // 2] * 1000, "fts_p95_ms": fts[int(0.95 * (len(fts) - 1))] * 1000,
            "vector_p50_ms": vec[len(vec) // 2] * 1000, "vector_p95_ms": vec[int(0.95 * (len(vec) - 1))] * 1000}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--indexed", type=int, default=50_000)
    parser.add_argument("--unindexed", type=int, nargs="+", default=[0, 1000, 5000, 20000, 50000])
    args = parser.parse_args()
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    report = {"indexed_rows": args.indexed, "points": []}
    with disk_guard.Guard(Path(args.base), "fts", budget_gb=4.0, stale_seconds=3600) as guard:
        os.environ["SYAMI_HOME"] = str(guard.scratch / "_home")
        store = LanceDBVectorStore(db_path=guard.scratch / "lancedb", model_id="all-MiniLM-L6-v2")
        records = Records(7)
        words = records.vocab

        def add(n: int, start_doc: int) -> None:
            batch = []
            for i in range(n):
                vec = records.vectors(1)[0].tolist()
                batch.append({"document_id": start_doc + i, "chunk_index": 0, "content_hash": "h", "text": records.text(),
                              "vector": vec, "extension": ".txt", "size": 1, "created_at": 1.0, "modified_at": 1.0,
                              "unit_type": "paragraph", "locator": ""})
                if len(batch) == 5000:
                    batch_add(store, "chunks", batch, 1); batch = []
            if batch:
                batch_add(store, "chunks", batch, 1)

        add(args.indexed, 1)
        table = store._get_table("chunks")
        table.optimize(cleanup_older_than=timedelta(0))  # everything indexed, history dropped
        base_mb = sum(snapshot(guard.scratch / "lancedb").values()) / 2**20
        added = 0
        for target in args.unindexed:
            guard.check(f"unindexed {target}")
            add(target - added, args.indexed + added + 1)
            added = target
            point = {"unindexed_rows": target, **latency(store, records, words)}
            report["points"].append(point)
            print(point, flush=True)
        guard.check("final optimize")
        before = sum(snapshot(guard.scratch / "lancedb").values()) / 2**20
        stale = store._get_table("chunks") is not table
        table = store._get_table("chunks")  # a fresh handle: a handle opened before the appends stays on its old version
        s = time.perf_counter()
        table.optimize(cleanup_older_than=timedelta(0))
        report["handle_was_reopened"] = stale
        report["fold_in"] = {"unindexed_rows": added, "optimize_s": time.perf_counter() - s, "mb_before": before,
                             "mb_after": sum(snapshot(guard.scratch / "lancedb").values()) / 2**20, "mb_base_indexed_only": base_mb,
                             **latency(store, records, words)}
        print(report["fold_in"], flush=True)
    out = ROOT / "eval" / "local" / "indexing" / f"fts_unindexed_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"report: {out}")


if __name__ == "__main__":
    main()
