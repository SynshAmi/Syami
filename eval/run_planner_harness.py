"""Run a planner adapter over a query set and record plans, latency and resources.

Usage (from the repository root):
    .venv\\Scripts\\python eval\\run_planner_harness.py d1 [queries.jsonl]

Without a queries file, the 60 H-001 queries (dev / failure bank only) are used.
Results go to eval/local/reports/ (git-ignored).
"""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parent

from syami_eval.planner_harness import (  # noqa: E402
    DeterministicPlannerAdapter,
    load_h001_queries,
    run_planner,
    write_results,
)

ADAPTERS = {"d1": DeterministicPlannerAdapter}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ADAPTERS:
        print(__doc__)
        sys.exit(2)
    adapter = ADAPTERS[sys.argv[1]]()
    if len(sys.argv) > 2:
        lines = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
        queries = [json.loads(line) for line in lines if line.strip()]
    else:
        queries = load_h001_queries(REPO / "scratch" / "held_out_benchmark_dataset.json")
    calls, summary = run_planner(adapter, queries)
    out = write_results(HERE / "local" / "reports", calls, summary)
    print(json.dumps(summary, indent=2))
    print(f"Summary: {out}")
