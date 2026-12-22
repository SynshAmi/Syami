"""S0 catalogue-scale measurements (SYAMI_INDEXING_PLAN_REVIEW.md §3.2: claims and workspace filtering).

Usage: .venv\\Scripts\\python eval\\indexing\\scale_catalogue.py <disposable folder> [--sizes 10000 100000 1000000]

Builds synthetic catalogues on the real migrated schema (init_db) with three distributions:
- all_pending: every row waits for processing;
- ready_heavy: 94% processed, 3% pending, 1% failed with a retry due, 2% unsupported;
- changed_heavy: 60% processed, 30% pending re-processing of previously indexed content, 10% unsupported;
and three workspaces: the whole root, a nested active workspace (~5% of rows) and a sibling subtree.

Measured with the real functions: DocumentProcessingWorker.claim_pending_documents (claimed rows are put
back between repetitions), workspace_document_count, get_metadata_candidates with a folder prefix,
index_status, the image-pending query and queue_outdated; plus EXPLAIN QUERY PLAN of the claim and the
process's private bytes. Nothing outside the folder is written.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import disk_guard  # noqa: E402
import winmetrics  # noqa: E402

FAKE_ROOT = "c:\\bench\\root"


def build(db: Path, n: int, distribution: str, seed: int = 5) -> None:
    from syami.domain.search import generate_identity_keys
    from syami.infrastructure.database.db import get_connection, init_db

    init_db(db)
    rng = random.Random(seed)
    c = get_connection(db)
    c.execute("PRAGMA synchronous = OFF")
    c.execute("INSERT INTO scan_scopes (id, path, display_path, enabled, created_at) VALUES (1, ?, ?, 1, 0)",
              (FAKE_ROOT, FAKE_ROOT))
    c.execute("INSERT INTO scan_sessions (id, scope_id, started_at, completed_at, status, outcome) VALUES (1, 1, 0, 1, 'completed', 'completed')")
    for wid, name, root in ((1, "All", FAKE_ROOT), (2, "Semester", FAKE_ROOT + "\\a01"), (3, "Work", FAKE_ROOT + "\\a05")):
        c.execute("INSERT INTO workspaces (id, name, created_at) VALUES (?, ?, 0)", (wid, name))
        c.execute("INSERT INTO workspace_roots (workspace_id, path, display_path, added_at) VALUES (?, ?, ?, 0)", (wid, root, root))
    c.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('active_workspace', '2')")
    now = time.time()
    rows = []
    exts = [".txt", ".pdf", ".docx", ".md", ".png", ".jpg", ".xlsx", ".pptx"]
    for i in range(n):
        path = f"{FAKE_ROOT}\\a{i % 20:02d}\\b{(i // 20) % 50:02d}\\c{(i // 1000) % 40:02d}\\file{i:07d}{exts[i % len(exts)]}"
        f, s, p = generate_identity_keys(path)
        r = rng.random()
        status, state, indexed, attempts, next_at = "pending", None, None, 0, None
        if distribution == "ready_heavy":
            if r < 0.94:
                status, state, indexed = "completed", "content_indexed", "h"
            elif r < 0.97:
                status = "pending"
            elif r < 0.98:
                status, state, attempts, next_at = "failed", "metadata_only", 1, now - 10
            else:
                status, state = "unsupported", "unsupported"
        elif distribution == "changed_heavy":
            if r < 0.6:
                status, state, indexed = "completed", "content_indexed", "h"
            elif r < 0.9:
                status, state, indexed = "pending", "stale_content", "old"
            else:
                status, state = "unsupported", "unsupported"
        rows.append((path, path, os.path.basename(path), os.path.splitext(path)[1], 1000 + i, now - i, now - i, f"{i:x}",
                     status, state, indexed, attempts, next_at, 1, 1, f, s, p, f"vol:{i:x}"))
        if len(rows) == 50_000:
            c.executemany("""INSERT INTO documents (path, display_path, filename, extension, size, created_at, modified_at,
                content_hash, processing_status, content_state, indexed_content_hash, attempt_count, next_attempt_at,
                scope_id, last_seen_scan_id, filename_key, stem_key, path_key, file_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
            rows = []
    if rows:
        c.executemany("""INSERT INTO documents (path, display_path, filename, extension, size, created_at, modified_at,
            content_hash, processing_status, content_state, indexed_content_hash, attempt_count, next_attempt_at,
            scope_id, last_seen_scan_id, filename_key, stem_key, path_key, file_id)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", rows)
    c.commit()
    c.execute("ANALYZE")
    c.commit()
    c.close()


def timed(fn, repeat: int) -> dict:
    values = []
    result = None
    for _ in range(repeat):
        start = time.perf_counter()
        result = fn()
        values.append(time.perf_counter() - start)
    values.sort()
    return {"p50_ms": values[len(values) // 2] * 1000, "p95_ms": values[min(len(values) - 1, int(0.95 * len(values)))] * 1000,
            "max_ms": values[-1] * 1000, "n": repeat, "result": result if isinstance(result, (int, float, str, type(None))) else None}


def measure(db: Path, repeat: int) -> dict:
    from syami.application import workspaces as ws
    from syami.application.documents.worker import DocumentProcessingWorker
    from syami.application.documents.processing import DocumentProcessingService, queue_outdated
    from syami.application.images import pending as image_pending
    from syami.application.status import index_status
    from syami.infrastructure.database.db import get_connection, get_metadata_candidates

    class NoService(DocumentProcessingService):  # the worker's claim path does not touch the service
        def __init__(self):
            pass

    worker = DocumentProcessingWorker(processing_service=NoService(), db_path=db)

    def claim():
        ids = worker.claim_pending_documents(batch_size=10)
        c = get_connection(db)
        try:  # put them back so every repetition sees the same queue
            if ids:
                c.execute(f"UPDATE documents SET processing_status = CASE WHEN attempt_count > 0 THEN 'failed' ELSE 'pending' END, "
                          f"processing_started_at = NULL WHERE id IN ({','.join('?' * len(ids))})", ids)
                c.commit()
        finally:
            c.close()
        return len(ids)

    from syami.application.documents.worker import _CLAIMABLE_POSITIONAL
    from syami.infrastructure.database.migrations import CLAIM_TIER
    c = get_connection(db)
    # S8: the claim's two index-driven queries (worker.claim_documents); before S8 it was one full-table sort.
    plan = {"outside": [tuple(r)[-1] for r in c.execute(
        f"EXPLAIN QUERY PLAN SELECT id FROM documents INDEXED BY idx_documents_claim_tier WHERE {_CLAIMABLE_POSITIONAL} "
        f"AND NOT (path >= ? AND path < ?) ORDER BY {CLAIM_TIER}, id LIMIT 10", (0, 5, 1e12, "a\\", "a]"))],
            "inside": [tuple(r)[-1] for r in c.execute(
        f"EXPLAIN QUERY PLAN SELECT id FROM documents INDEXED BY idx_documents_claim_tier_path WHERE {_CLAIMABLE_POSITIONAL} "
        f"AND {CLAIM_TIER} = 0 AND path >= ? AND path < ? ORDER BY id LIMIT 10", (0, 5, 1e12, "a\\", "a]"))]}
    c.close()
    workspaces = {w.name: w for w in ws.list_workspaces(db)}
    before = winmetrics.sample_process(os.getpid())
    out = {
        "claim_batch10": timed(claim, repeat),
        "claim_plan": plan,
        "workspace_count_active_nested": timed(lambda: ws.workspace_document_count(db, workspaces["Semester"]), repeat),
        "workspace_count_whole_root": timed(lambda: ws.workspace_document_count(db, workspaces["All"]), repeat),
        "metadata_candidates_prefix_ext": timed(lambda: len(_meta(db, get_connection, get_metadata_candidates)), repeat),
        "index_status": timed(lambda: index_status(db).queued, max(3, repeat // 3)),
        "image_pending_query": timed(lambda: len(image_pending(db, "clip", 16)), repeat),
    }
    start = time.perf_counter()
    queued = queue_outdated(db)
    out["queue_outdated_once"] = {"ms": (time.perf_counter() - start) * 1000, "queued": queued}
    after = winmetrics.sample_process(os.getpid())
    out["process_private_mb_after"] = after.private_bytes / 2**20 if after else None
    out["process_private_mb_delta"] = (after.private_bytes - before.private_bytes) / 2**20 if after and before else None
    return out


def _meta(db, get_connection, get_metadata_candidates):
    c = get_connection(db)
    try:
        return get_metadata_candidates(c, extension=".pdf", path_prefix=FAKE_ROOT + "\\a01\\", limit=100)
    finally:
        c.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--sizes", type=int, nargs="+", default=[10_000, 100_000, 1_000_000])
    parser.add_argument("--repeat", type=int, default=30)
    parser.add_argument("--budget-gb", type=float, default=5.0)
    args = parser.parse_args()
    guard = disk_guard.Guard(Path(args.base), "catalogue", budget_gb=args.budget_gb, stale_seconds=3600).__enter__()
    base = guard.scratch
    report = {"machine": winmetrics.machine_info(), "results": []}
    try:
        for n in args.sizes:
            for distribution in ("all_pending", "ready_heavy", "changed_heavy"):
                db = base / f"cat_{n}_{distribution}" / "syami.db"
                db.parent.mkdir(parents=True)
                guard.check(f"build {n} {distribution}")
                start = time.perf_counter()
                build(db, n, distribution)
                built = time.perf_counter() - start
                result = measure(db, args.repeat)
                size = sum(p.stat().st_size for p in db.parent.glob("syami.db*")) / 2**20
                report["results"].append({"rows": n, "distribution": distribution, "build_s": built, "db_mb": size, **result})
                print(f"{n:>8} {distribution:14s} claim p50 {result['claim_batch10']['p50_ms']:8.1f} ms p95 "
                      f"{result['claim_batch10']['p95_ms']:8.1f} | ws nested {result['workspace_count_active_nested']['p50_ms']:7.1f} ms "
                      f"| status {result['index_status']['p50_ms']:7.1f} ms | img {result['image_pending_query']['p50_ms']:7.1f} ms "
                      f"| queue_outdated {result['queue_outdated_once']['ms']:8.1f} ms | db {size:6.0f} MB", flush=True)
                shutil.rmtree(db.parent, ignore_errors=True)
    except disk_guard.DiskFloorReached as error:
        report["stopped"] = str(error)
        print("STOPPED by disk guard:", error)
    finally:
        report["disk_guard"] = {"start_free_gb": guard.start_free, "min_free_gb": guard.min_free}
        guard.__exit__(None, None, None)
        out = ROOT / "eval" / "local" / "indexing" / f"scale_catalogue_{time.strftime('%Y%m%d_%H%M%S')}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
        print(f"report: {out}")


if __name__ == "__main__":
    main()
