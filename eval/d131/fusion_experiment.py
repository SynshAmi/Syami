"""D-131: does changing the fusion of search channels help? E16 development split only.

Replaces the fusion function inside this process (no product change) and scores every dev query, as
run_e16_baseline.py does: nDCG@10, MRR@10, Recall@10, Success@1 with a paired bootstrap of the difference to the
current fusion (equal-weight RRF, k = 60). Variants were fixed before the first run:
  tv=0.5 / tv=0.25 / tv=0   the filename-vector channel's vote multiplied by that weight
  cos-rrf                   each vector channel's vote multiplied by the hit's cosine similarity (score-aware)
  combsum                   sum of BM25 score / channel maximum and cosine, no ranks

    .venv\\Scripts\\python eval\\d131\\fusion_experiment.py
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(HERE.parent), str(REPO / "src")]
METRICS = ("ndcg@10", "mrr@10", "recall@10", "success@1")


def main() -> int:
    from syami.application.index_registry import active_store
    from syami.application.search import execution as execution_module
    from syami.application.search.planning import QueryPlanner
    from syami.domain.search import ResponseState
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder
    from syami_eval.corpus import plan_corpus
    from syami_eval.e16_baseline import choose_answer, path_index, ranked_ids, retrieval_records
    from syami_eval.frozen_gold import load_gold
    from syami_eval.retrieval_runner import evaluate
    from syami_eval.stats import paired_bootstrap_ci

    execution: Any = execution_module  # its fusion functions are replaced below, in this process only
    db = REPO / "eval" / "local" / "e16" / "syami.db"
    embedder = SentenceTransformerEmbedder()
    store = active_store(db)
    docs = plan_corpus()
    index = path_index(str(REPO / "eval" / "data" / "generated" / "corpus"), docs)
    records = retrieval_records(load_gold(REPO / "eval", split="dev"), docs)
    original_fuse, original_merge = execution.fuse, execution.merge_lanes
    merged: list = []

    def recording_merge(relaxed, strict, higher):
        hits = original_merge(relaxed, strict, higher)
        merged.append(hits)
        return hits

    def custom(kind: str, weight: float = 1.0):
        def fuse(rankings, active, k=60):
            lists = merged[-len(rankings):] if rankings else []
            scores = {name: {h.document_id: h.score for h in hits} for name, hits in zip(rankings, lists)}
            out: dict[int, float] = {}
            for name, ranking in rankings.items():
                vector = name.endswith("vector")
                top = max((scores[name].get(d, 0.0) for d in ranking), default=0.0) or 1.0
                for rank, doc in enumerate(ranking, 1):
                    cos = max(0.0, 1.0 - scores[name].get(doc, 2.0) / 2.0) if vector else 1.0
                    if kind == "combsum":
                        vote = cos if vector else scores[name].get(doc, 0.0) / top
                    else:
                        vote = (k + 1) / (k + rank)
                        if kind == "cos-rrf":
                            vote *= cos
                        elif name == "title_vector":
                            vote *= weight
                    out[doc] = out.get(doc, 0.0) + vote
            return {d: v / max(1, active) for d, v in out.items()}
        return fuse

    variants = {"current": original_fuse, "tv=0.5": custom("w", 0.5), "tv=0.25": custom("w", 0.25),
                "tv=0": custom("w", 0.0), "cos-rrf": custom("cos-rrf"), "combsum": custom("combsum")}
    execution.merge_lanes = recording_merge

    def system(record):
        search = execution.SearchCoordinator(db, QueryPlanner(datetime.fromisoformat(record["reference_time"])),
                                             store=store, embedder=embedder)
        merged.clear()
        response = search.search(record["query"])
        if response.state is ResponseState.CLARIFICATION_REQUIRED:
            answers = choose_answer(response, record)
            if answers is None:
                return []
            merged.clear()
            response = search.search(record["query"], answers=answers)
        return ranked_ids(response, index)

    report = {}
    base = None
    for name, fuse in variants.items():
        execution.fuse = fuse
        rows = evaluate(system, records)["per_query"]
        if base is None:
            base = rows
        entry = {}
        for metric in METRICS:
            if metric not in rows[0]:
                continue
            mean = sum(r[metric] for r in rows) / len(rows)
            diff, low, high = paired_bootstrap_ci([r[metric] - b[metric] for r, b in zip(rows, base)], seed=0)
            entry[metric] = {"mean": round(mean, 4), "diff": round(diff, 4), "ci95": [round(low, 4), round(high, 4)]}
        strata = {}
        for stratum in sorted({r["stratum"] for r in rows}):
            values = [r["ndcg@10"] for r in rows if r["stratum"] == stratum]
            strata[stratum] = round(sum(values) / len(values), 3)
        report[name] = {"metrics": entry, "ndcg_by_stratum": strata}
        print(name, json.dumps(entry))
        print("   ", json.dumps(strata), flush=True)
    execution.fuse, execution.merge_lanes = original_fuse, original_merge
    out = REPO / "eval" / "local" / "d131" / "reports" / f"fusion_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
