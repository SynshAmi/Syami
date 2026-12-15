"""E16: end-to-end retrieval baseline of the S6 search pipeline on the frozen dev split (results.md E16).

Builds a fresh index of the synthetic corpus (eval/data/generated/corpus) with the real embedding model
in eval/local/e16/ (reused on later runs unless --rebuild), then scores every gated dev query through
SearchCoordinator: nDCG@10, MRR@10, Recall@10/@50 and Success@1, overall and by stratum, each with a
bootstrap 95 % CI of the mean (10,000 resamples, seed 0). Clarifications follow
syami_eval.e16_baseline.CLARIFICATION_POLICY. The test split is loaded only with `--split test`, which is scored
once (M9, D-125): the runner refuses it when a test report already exists in eval/local/reports.

Writes eval/local/reports/e16_<timestamp>.json (per-query scores: query ids only, no query text) and
prints the summary.

Run from the repository root:  .venv\\Scripts\\python eval\\run_e16_baseline.py [--rebuild] [--split test [--final-for D-131]]
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from syami.application.documents.processing import DocumentProcessingService  # noqa: E402
from syami.application.documents.worker import DocumentProcessingWorker  # noqa: E402
from syami.application.index_registry import active_store, ensure_registry  # noqa: E402
from syami.application.indexing import index_directory  # noqa: E402
from syami.application.search.execution import SearchCoordinator  # noqa: E402
from syami.application.search.planning import QueryPlanner  # noqa: E402
from syami.domain.search import ResponseState  # noqa: E402
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder  # noqa: E402
from syami_eval.corpus import plan_corpus  # noqa: E402
from syami_eval.e16_baseline import CLARIFICATION_POLICY, choose_answer, path_index, ranked_ids, retrieval_records  # noqa: E402
from syami_eval.frozen_gold import DATASET_VERSION, load_gold  # noqa: E402
from syami_eval.retrieval_runner import METRICS, evaluate  # noqa: E402
from syami_eval.stats import paired_bootstrap_ci  # noqa: E402

CORPUS = HERE / "data" / "generated" / "corpus"
WORK = HERE / "local" / "e16"
REPORTS = HERE / "local" / "reports"
SEED = 0


def build_index(db: Path, embedder) -> float:
    started = time.perf_counter()
    WORK.mkdir(parents=True, exist_ok=True)
    ensure_registry(db)
    index_directory(str(CORPUS), db_path=db, vector_store=active_store(db))
    service = DocumentProcessingService(embedder=embedder, db_path=db)
    worker = DocumentProcessingWorker(processing_service=service, db_path=db)
    while worker.run(batch_size=100)["claimed"]:
        pass
    store = active_store(db)
    assert store is not None
    store.optimize()
    return time.perf_counter() - started


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=HERE.parent, capture_output=True, text=True).stdout.strip()


def with_ci(rows: list[dict], metric: str) -> dict:
    mean, lower, upper = paired_bootstrap_ci([r[metric] for r in rows], seed=SEED)
    return {"mean": round(mean, 4), "ci95": [round(lower, 4), round(upper, 4)]}


def main() -> int:
    if not (CORPUS / "manifest.json").exists():
        print("Build the corpus first: .venv\\Scripts\\python eval\\build_corpus.py")
        return 2
    split = "test" if "--split" in sys.argv and sys.argv[sys.argv.index("--split") + 1:][:1] == ["test"] else "dev"
    # A later cycle's final check (asked for by the owner, e.g. D-131) is named: each name is scored once.
    final_for = sys.argv[sys.argv.index("--final-for") + 1] if "--final-for" in sys.argv else None
    earlier = REPORTS.glob(f"e16_test_{final_for}_*.json" if final_for else "e16_test_*.json")
    if split == "test" and any(earlier):
        print("The E16 test split has already been scored (eval/local/reports/e16_test_*.json); it is scored once.")
        return 2
    if "--rebuild" in sys.argv and WORK.exists():
        shutil.rmtree(WORK)
    embedder = SentenceTransformerEmbedder()
    db = WORK / "syami.db"
    index_seconds = None if db.exists() else round(build_index(db, embedder), 1)
    store = active_store(db)
    docs = plan_corpus()
    index = path_index(str(CORPUS), docs)
    records = retrieval_records(load_gold(HERE, split=split), docs)
    answered = {"asked": 0, "answered": 0, "unanswerable": 0}

    def system(record: dict) -> list[str]:
        planner = QueryPlanner(datetime.fromisoformat(record["reference_time"]))
        search = SearchCoordinator(db, planner, store=store, embedder=embedder)
        response = search.search(record["query"])
        if response.state is ResponseState.CLARIFICATION_REQUIRED:
            answered["asked"] += 1
            answers = choose_answer(response, record)
            if answers is None:
                answered["unanswerable"] += 1
                return []
            answered["answered"] += 1
            response = search.search(record["query"], answers=answers)
            if response.state is ResponseState.CLARIFICATION_REQUIRED:
                answered["unanswerable"] += 1
                return []
        return ranked_ids(response, index)

    started = time.perf_counter()
    result = evaluate(system, records)
    rows = result["per_query"]
    summary = {
        "experiment": "E16", "generated": datetime.now().isoformat(timespec="seconds"),
        "dataset": DATASET_VERSION, "split": split, "queries": len(records),
        "commit": _git("rev-parse", "--short", "HEAD"), "worktree_clean": _git("status", "--porcelain") == "",
        "model": embedder.model_id, "store_model_id": store.model_id if store else None,
        "clarification_policy": CLARIFICATION_POLICY, "clarifications": answered,
        "ci": {"method": "bootstrap of the per-query mean", "resamples": 10_000, "seed": SEED},
        "index_build_seconds": index_seconds, "score_seconds": round(time.perf_counter() - started, 1),
        "latency_ms": result["latency"],
        "overall": {"n": len(rows), **{m: with_ci(rows, m) for m in METRICS}},
        "by_stratum": {s: {"n": v["n"], **{m: with_ci([r for r in rows if r["stratum"] == s], m) for m in METRICS}}
                       for s, v in result["by_stratum"].items()},
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    prefix = (f"e16_test_{final_for}_" if final_for else "e16_test_") if split == "test" else "e16_"
    out = REPORTS / f"{prefix}{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps({**summary, "per_query": rows}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print(f"Report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
