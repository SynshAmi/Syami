"""E2: planner v2 (D1) against the version 1 planner (B1), plan level (results.md E2).

Usage (from the repository root):
    .venv\\Scripts\\python eval\\run_e2.py            # dev split and the failure bank
    .venv\\Scripts\\python eval\\run_e2.py --show-failures
    .venv\\Scripts\\python eval\\run_e2.py --split test   # once (M9, D-125)

The test split is scored once (S9, now M9): `--split test` refuses to run when a test report already exists in
eval/local/reports. Per-query results go to
eval/local/reports/ (git-ignored); the printed summary holds aggregates only.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))  # `experiments` (B1)

from syami_eval.frozen_gold import load_gold  # noqa: E402
from syami_eval.plan_scoring import (  # noqa: E402
    E2_STRATA,
    compare,
    from_b1,
    from_gold,
    from_v2,
    score,
    summarise,
)
from syami_eval.planner_harness import DeterministicPlannerAdapter, PlannerV2Adapter, run_planner  # noqa: E402
from syami_eval.perf import latency_summary  # noqa: E402

FAILURE_BANK = HERE / "data" / "failure_bank" / "failure_bank.jsonl"


def load_failure_bank() -> list[dict]:
    return [json.loads(line) for line in FAILURE_BANK.read_text(encoding="utf-8").splitlines() if line.strip()]


def scored(records: list[dict], adapter, normalise) -> tuple[list[dict], dict]:
    calls, summary = run_planner(adapter, records)
    rows = []
    for record, call in zip(records, calls):
        if call.plan is None:
            raise RuntimeError(f"{adapter.name} failed on {record['query_id']}: {call.error}")
        plan = normalise(call.plan, datetime.fromisoformat(record["reference_time"]))
        rows.append({"query_id": record["query_id"], "group": E2_STRATA.get(record["stratum"], record["stratum"]),
                     "scores": score(from_gold(record), plan), "latency_ms": call.latency_ms})
    return rows, summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument("--show-failures", action="store_true", help="print D1's failing dev query ids and metrics")
    args = parser.parse_args()

    out_dir = HERE / "local" / "reports"
    if args.split == "test" and any(out_dir.glob("e2_test_*.json")):
        print("The E2 test split has already been scored (eval/local/reports/e2_test_*.json); it is scored once.")
        return 2
    sets = {args.split: load_gold(HERE, split=args.split), "failure_bank": load_failure_bank()}
    report: dict = {"generated": datetime.now().isoformat(timespec="seconds"), "sets": {}}
    for name, records in sets.items():
        b1, b1_summary = scored(records, DeterministicPlannerAdapter(), lambda p, ref: from_b1(p, ref))
        d1, d1_summary = scored(records, PlannerV2Adapter(), lambda p, ref: from_v2(p))
        report["sets"][name] = {
            "queries": len(records),
            "B1": summarise(b1), "D1": summarise(d1),
            "screen": compare(b1, d1),
            "latency_ms": {"B1": latency_summary([r["latency_ms"] for r in b1]),
                           "D1": latency_summary([r["latency_ms"] for r in d1])},
            "pins": {"B1": b1_summary["pins"], "D1": d1_summary["pins"]},
            "per_query": {"B1": b1, "D1": d1},
        }
        if args.show_failures:
            for row in d1:
                bad = [m for m, v in row["scores"].items() if v is not None and (
                    (m in ("harmful_hard", "missed_explicit") and v) or
                    (m not in ("harmful_hard", "missed_explicit", "topic_recall") and not v) or
                    (m == "topic_recall" and v < 1))]
                if bad:
                    print(name, row["query_id"], row["group"], bad)

    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"e2_{'test_' if args.split == 'test' else ''}{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    for name, entry in report["sets"].items():
        print(f"\n== {name} ({entry['queries']} queries) ==")
        print(json.dumps({"B1": entry["B1"]["all"], "D1": entry["D1"]["all"], "latency_ms": entry["latency_ms"]}, indent=1))
    print(f"\nFull report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
