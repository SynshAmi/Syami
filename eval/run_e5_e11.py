"""E5 (dense-retrieval input) and E11 (filename-vector channel), dev split, on the E16 index (results.md D-125).

Arms, each scored like E16 (same index, same clarification policy) and compared with the baseline per query:
- baseline: the product as it is (P-001: dense input = the planner topic; all four channels);
- E5 `raw_dense`: the dense channels embed the whole normalised query instead of the planner topic;
- E11 `no_title_vector`: the filename (title) vector channel is left out of fusion.

Pre-registered decision rules (results.md E5, E11): E5 adopts the alternative only with a significant gain (95 %
CI of the paired nDCG@10 difference excluding 0), per stratum for nDCG@10 and Recall@50; E11 keeps the channel only
with a significant gain on MRR@10 or Success@1. Measurement only: the product is not changed here.

Run from the repository root after `eval\\run_e16_baseline.py` has built eval/local/e16/:
    .venv\\Scripts\\python eval\\run_e5_e11.py
Writes eval/local/reports/e5_e11_<time>.json (query ids and scores only).
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from syami.application.index_registry import active_store  # noqa: E402
from syami.application.search import execution  # noqa: E402
from syami.application.search.execution import SearchCoordinator  # noqa: E402
from syami.application.search.planning import QueryPlanner  # noqa: E402
from syami.domain.search import ResponseState, RetrievalChannel  # noqa: E402
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder  # noqa: E402
from syami_eval.corpus import plan_corpus  # noqa: E402
from syami_eval.e16_baseline import choose_answer, path_index, ranked_ids, retrieval_records  # noqa: E402
from syami_eval.frozen_gold import load_gold  # noqa: E402
from syami_eval.retrieval_runner import evaluate  # noqa: E402
from syami_eval.stats import paired_bootstrap_ci  # noqa: E402

DB = HERE / "local" / "e16" / "syami.db"
METRICS = ("ndcg@10", "mrr@10", "recall@50", "success@1")


def main() -> int:
    if not DB.exists():
        print("Build the E16 index first: .venv\\Scripts\\python eval\\run_e16_baseline.py")
        return 2
    embedder = SentenceTransformerEmbedder()
    store = active_store(DB)
    index = path_index(str(HERE / "data" / "generated" / "corpus"), plan_corpus())
    records = retrieval_records(load_gold(HERE, split="dev"), plan_corpus())
    original_jobs = SearchCoordinator._channel_jobs

    def no_title_vector(self, plan, store, phrases, outcome):
        jobs = original_jobs(self, plan, store, phrases, outcome)
        jobs.pop(RetrievalChannel.TITLE_VECTOR, None)
        return jobs

    def raw_dense(self, plan, store, phrases, outcome):
        whole = plan.normalised.replace('"', " ").strip()
        return original_jobs(self, replace(plan, topic=replace(plan.topic, dense_text=whole)), store, phrases, outcome)

    arms = {"baseline": original_jobs, "raw_dense": raw_dense, "no_title_vector": no_title_vector}
    scored: dict[str, dict] = {}
    for name, jobs in arms.items():
        execution.SearchCoordinator._channel_jobs = jobs
        try:
            def system(record: dict) -> list[str]:
                search = SearchCoordinator(DB, QueryPlanner(datetime.fromisoformat(record["reference_time"])),
                                           store=store, embedder=embedder)
                response = search.search(record["query"])
                if response.state is ResponseState.CLARIFICATION_REQUIRED:
                    answers = choose_answer(response, record)
                    if answers is None:
                        return []
                    response = search.search(record["query"], answers=answers)
                    if response.state is ResponseState.CLARIFICATION_REQUIRED:
                        return []
                return ranked_ids(response, index)

            scored[name] = {row["query_id"]: row for row in evaluate(system, records)["per_query"]}
        finally:
            execution.SearchCoordinator._channel_jobs = original_jobs

    def compare(arm: str, rows: list[str] | None = None) -> dict:
        ids = rows or list(scored["baseline"])
        out: dict[str, Any] = {"n": len(ids)}
        for metric in METRICS:
            diffs = [scored[arm][q][metric] - scored["baseline"][q][metric] for q in ids]
            mean, lower, upper = paired_bootstrap_ci(diffs, seed=0)
            out[metric] = {"baseline": round(sum(scored["baseline"][q][metric] for q in ids) / len(ids), 4),
                           "arm": round(sum(scored[arm][q][metric] for q in ids) / len(ids), 4),
                           "diff": round(mean, 4), "ci95": [round(lower, 4), round(upper, 4)],
                           "significant": lower > 0 or upper < 0}
        return out

    strata = sorted({row["stratum"] for row in scored["baseline"].values()})
    report: dict[str, Any] = {"generated": datetime.now().isoformat(timespec="seconds"), "split": "dev", "queries": len(records)}
    for arm in ("raw_dense", "no_title_vector"):
        report[arm] = {"all": compare(arm), "by_stratum": {
            s: compare(arm, [q for q, r in scored["baseline"].items() if r["stratum"] == s]) for s in strata}}
    out = HERE / "local" / "reports" / f"e5_e11_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({**report, "per_query": scored}, indent=1), encoding="utf-8")
    print(json.dumps({arm: report[arm]["all"] for arm in ("raw_dense", "no_title_vector")}, indent=1))
    print(f"Report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
