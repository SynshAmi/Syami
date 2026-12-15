"""D-131: relevance calibration data and the abstention / label rule, on development data only.

Runs the E16 dev split (s3a-m4-v1, 261 queries, graded relevance) and NEGATIVE_DEV (30 queries about things the
synthetic corpus does not contain; written for D-131, separate from the ablation set's off-corpus items) through
the search pipeline on the E16 index (eval/local/e16), and records for every shown result its evidence features
and its gold grade. Then it measures candidate rules:

- confident: identity or quoted phrase, or at least `coverage` of the query's words in the result's own text or
  name, or a content cosine of at least `cos`;
- the rule is chosen to keep paraphrase recall (relevant results in the top 10 stay confident) while removing
  the most non-relevant results and negative-query matches.

    .venv\\Scripts\\python eval\\d131\\calibrate.py collect     features -> eval/local/d131/calibration_rows.json
    .venv\\Scripts\\python eval\\d131\\calibrate.py fit         the grid and the chosen rule's numbers

The held-out test split is never read here.
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import statistics
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(HERE.parent), str(REPO / "src")]

ROWS = REPO / "eval" / "local" / "d131" / "calibration_rows.json"
CORPUS = REPO / "eval" / "data" / "generated" / "corpus"
NEGATIVE_DEV = ["tomato plant watering schedule", "cricket world cup tickets", "electricity bill for october",
                "birthday party decorations", "yoga for back pain", "hindi movie songs playlist",
                "driving licence test slots", "cat vaccination record", "laptop warranty claim",
                "mutual fund statement", "apartment rent agreement", "marathon training shoes",
                "chess opening traps", "wedding photographer quote", "volcano eruption facts",
                "solar panel installation cost", "knitting patterns for scarves", "airport lounge access",
                "medical insurance claim form", "bike servicing checklist", "diwali gift ideas",
                "chemistry lab safety rules", "stock market candlestick patterns", "plumber contact number",
                "kitchen renovation ideas", "telescope buying guide", "origami crane steps",
                "noise cancelling headphones review", "good work", "nice"]


def features(result, terms: list[str]) -> dict:
    from syami.application.search.confidence import evidence_features

    return evidence_features(result, terms)


def collect() -> int:
    from syami.application.index_registry import active_store
    from syami.application.search.confidence import query_terms
    from syami.application.search.execution import SearchCoordinator
    from syami.application.search.planning import QueryPlanner
    from syami.domain.search import ResponseState
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder
    from syami_eval.corpus import plan_corpus
    from syami_eval.e16_baseline import choose_answer, doc_id_for, path_index, retrieval_records
    from syami_eval.frozen_gold import load_gold

    db = REPO / "eval" / "local" / "e16" / "syami.db"
    if not db.exists():
        print("Build the E16 index first: .venv\\Scripts\\python eval\\run_e16_baseline.py")
        return 2
    embedder = SentenceTransformerEmbedder()
    store = active_store(db)
    docs = plan_corpus()
    index = path_index(str(CORPUS), docs)
    records = retrieval_records(load_gold(REPO / "eval", split="dev"), docs)
    records += [{"query_id": f"NEG{n:02d}", "query": q, "stratum": "negative", "relevance": {},
                 "reference_time": "2026-12-02T12:00:00+05:30", "gold_constraints": []}
                for n, q in enumerate(NEGATIVE_DEV, 1)]
    rows = []
    for record in records:
        planner = QueryPlanner(datetime.fromisoformat(record["reference_time"]))
        search = SearchCoordinator(db, planner, store=store, embedder=embedder)
        response = search.search(record["query"])
        if response.state is ResponseState.CLARIFICATION_REQUIRED:
            answers = choose_answer(response, record)
            if answers is None:
                continue
            response = search.search(record["query"], answers=answers)
        mode = response.plan.mode.name
        terms = query_terms(response.plan)
        for rank, result in enumerate(response.results[:20], 1):
            doc = doc_id_for(result.document.path, index) if result.document is not None else None
            rows.append({"query_id": record["query_id"], "stratum": record["stratum"], "mode": mode, "rank": rank,
                         "grade": record["relevance"].get(doc, 0) if doc else 0, "group": result.group.value,
                         **features(result, terms)})
    ROWS.parent.mkdir(parents=True, exist_ok=True)
    ROWS.write_text(json.dumps(rows), encoding="utf-8")
    print(f"{len(rows)} result rows from {len(records)} queries -> {ROWS}")
    return 0


def confident(row: dict, coverage: float, cos: float) -> bool:
    return bool(row["identity"] or row["phrase"] or row["coverage"] >= coverage or row["content_cos"] >= cos)


def evaluate_rule(rows: list[dict], coverage: float, cos: float) -> dict:
    topical = [r for r in rows if r["mode"] == "TOPICAL" and r["stratum"] != "negative"]
    negatives = [r for r in rows if r["stratum"] == "negative"]
    top10 = [r for r in topical if r["rank"] <= 10]
    relevant = [r for r in top10 if r["grade"] > 0]
    kept = [r for r in relevant if confident(r, coverage, cos)]
    irrelevant = [r for r in top10 if r["grade"] == 0]
    dropped = [r for r in irrelevant if not confident(r, coverage, cos)]
    by_stratum = {}
    for stratum in sorted({r["stratum"] for r in relevant}):
        rel = [r for r in relevant if r["stratum"] == stratum]
        by_stratum[stratum] = round(sum(1 for r in rel if confident(r, coverage, cos)) / len(rel), 3)
    neg_queries = {r["query_id"] for r in negatives}
    neg_with = {r["query_id"] for r in negatives if confident(r, coverage, cos)}
    return {"coverage": coverage, "cos": cos, "relevant_top10_kept": round(len(kept) / len(relevant), 4),
            "irrelevant_top10_removed": round(len(dropped) / len(irrelevant), 4),
            "negative_queries_with_a_confident_result": f"{len(neg_with)}/{len(neg_queries)}",
            "kept_by_stratum": by_stratum}


def fit() -> int:
    rows = json.loads(ROWS.read_text(encoding="utf-8"))
    grid = [evaluate_rule(rows, c, t) for c in (0.5, 0.6, 0.67, 0.75, 1.0) for t in
            (0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 2.0)]
    for g in grid:
        print(json.dumps(g))
    topical = [r for r in rows if r["mode"] == "TOPICAL" and r["rank"] <= 10]
    for grade in (2, 1, 0):
        sel = [r["content_cos"] for r in topical if r["grade"] == grade and r["stratum"] != "negative"]
        if sel:
            q = statistics.quantiles(sel, n=20)
            print(f"grade {grade}: n={len(sel)} content cos p5 {q[0]:.3f} p25 {q[4]:.3f} median {q[9]:.3f} p95 {q[18]:.3f}")
    neg = [r["content_cos"] for r in rows if r["stratum"] == "negative"]
    q = statistics.quantiles(neg, n=20)
    print(f"negatives: n={len(neg)} content cos median {q[9]:.3f} p95 {q[18]:.3f} max {max(neg):.3f}")
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    raise SystemExit(collect() if command == "collect" else fit() if command == "fit" else (print(__doc__) or 2))
