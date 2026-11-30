"""Retrieval evaluation runner (S3a acceptance: one command, any `plan -> ranked ids` callable).

A system is any callable taking a query record and returning ranked document
ids. Query records carry `query_id`, `query`, `stratum`, `target`,
`relevance` ({doc_id: grade}) and `reference_time`.
"""
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime
import importlib
import json
from pathlib import Path
import time
from typing import Any

from syami_eval.metrics import ndcg_at_k, recall_at_k, reciprocal_rank, success_at_k
from syami_eval.perf import latency_summary
from syami_eval.stats import classify_against_threshold, paired_bootstrap_ci

METRICS = ("ndcg@10", "recall@10", "recall@50", "mrr@10", "success@1")


def score_query(ranked: list[str], record: dict[str, Any]) -> dict[str, float]:
    relevance = record["relevance"]
    target = record["target"]
    return {
        "ndcg@10": ndcg_at_k(ranked, relevance, 10),
        "recall@10": recall_at_k(ranked, relevance, 10),
        "recall@50": recall_at_k(ranked, relevance, 50),
        "mrr@10": reciprocal_rank(ranked, target, 10),
        "success@1": success_at_k(ranked, target, 1),
    }


def evaluate(system: Callable[[dict[str, Any]], list[str]], records: list[dict[str, Any]]) -> dict[str, Any]:
    per_query, latencies = [], []
    for record in records:
        start = time.perf_counter()
        ranked = list(system(record))
        latencies.append((time.perf_counter() - start) * 1000)
        per_query.append({"query_id": record["query_id"], "stratum": record.get("stratum"),
                          **score_query(ranked, record)})
    by_stratum: dict[str, list[dict]] = defaultdict(list)
    for row in per_query:
        by_stratum[row["stratum"]].append(row)
    summary = {
        stratum: {"n": len(rows), **{m: sum(r[m] for r in rows) / len(rows) for m in METRICS}}
        for stratum, rows in sorted(by_stratum.items(), key=lambda kv: str(kv[0]))
    }
    overall = {"n": len(per_query), **{m: sum(r[m] for r in per_query) / len(per_query) for m in METRICS}} if per_query else {}
    return {"per_query": per_query, "by_stratum": summary, "overall": overall,
            "latency": latency_summary(latencies) if latencies else None}


def compare(a: dict[str, Any], b: dict[str, Any], metric: str = "ndcg@10",
            thresholds: tuple[float, ...] = (0.0, 0.005, 0.01, 0.02, 0.03), seed: int = 0) -> dict[str, Any]:
    """Paired comparison B - A over shared queries, with the E15 threshold sensitivity."""
    a_scores = {row["query_id"]: row[metric] for row in a["per_query"]}
    b_scores = {row["query_id"]: row[metric] for row in b["per_query"]}
    shared = sorted(set(a_scores) & set(b_scores))
    differences = [b_scores[q] - a_scores[q] for q in shared]
    mean, lower, upper = paired_bootstrap_ci(differences, seed=seed)
    return {"metric": metric, "n": len(shared), "mean_difference": mean, "ci95": [lower, upper],
            "by_threshold": {str(t): classify_against_threshold(lower, upper, t) for t in thresholds}}


def load_system(spec: str) -> Callable[[dict[str, Any]], list[str]]:
    """'package.module:function' -> callable."""
    module_name, _, attribute = spec.partition(":")
    return getattr(importlib.import_module(module_name), attribute)


def run(system_spec: str, queries_path: Path, out_path: Path) -> dict[str, Any]:
    records = [json.loads(line) for line in queries_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    result = evaluate(load_system(system_spec), records)
    result["system"] = system_spec
    result["queries_file"] = str(queries_path)
    result["run_at"] = datetime.now().isoformat(timespec="seconds")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result
