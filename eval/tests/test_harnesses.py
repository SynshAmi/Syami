import json
import time
from datetime import datetime, timezone

import pytest

from syami_eval.perf import latency_summary, percentile
from syami_eval.planner_harness import DeterministicPlannerAdapter, run_planner, to_plain
from syami_eval.retrieval_runner import compare, evaluate, run

REF = datetime(2026, 11, 26, 12, tzinfo=timezone.utc).isoformat()


def test_percentile():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([5], 95) == 5
    assert latency_summary([1, 2, 3])["max_ms"] == 3


class SlowAdapter:
    name, pins = "slow", {}

    def plan(self, query, reference_time):
        time.sleep(0.5)
        return {"slow": True}


class FailingAdapter:
    name, pins = "failing", {}

    def plan(self, query, reference_time):
        raise RuntimeError("bad output")


class EchoAdapter:
    name, pins = "echo", {}

    def plan(self, query, reference_time):
        return {"echo": query}


def test_harness_records_timeouts_errors_and_fallbacks():
    queries = [{"query_id": "q1", "query": "kalman", "reference_time": REF}]
    calls, summary = run_planner(SlowAdapter(), queries, timeout_s=0.05, fallback=EchoAdapter())
    assert calls[0].timed_out and calls[0].fallback_used and calls[0].plan == {"echo": "kalman"}
    assert summary["timeouts"] == 1 and summary["fallbacks"] == 1

    calls, summary = run_planner(FailingAdapter(), queries, fallback=EchoAdapter())
    assert "RuntimeError" in calls[0].error and summary["errors"] == 1 and summary["fallbacks"] == 1

    calls, summary = run_planner(FailingAdapter(), queries)
    assert calls[0].plan is None and summary["fallbacks"] == 0


def test_d1_adapter_produces_serialisable_plans():
    adapter = DeterministicPlannerAdapter()
    queries = [{"query_id": "h1", "query": "only PDFs about kalman filters", "reference_time": REF}]
    calls, summary = run_planner(adapter, queries)
    plan = calls[0].plan
    json.dumps(plan)  # serialisable
    assert plan["metadata_predicates"][0]["enforcement"] == "mandatory"
    assert summary["pins"]["planner"].endswith("QueryPlanner")


def test_to_plain_handles_enums_and_nesting():
    from experiments.legacy_plan import SearchMode

    assert to_plain({"m": [SearchMode.STANDARD]}) == {"m": ["standard"]}


def _records():
    return [
        {"query_id": "a", "query": "x", "stratum": "s1", "target": "d1", "relevance": {"d1": 2, "d2": 1}},
        {"query_id": "b", "query": "y", "stratum": "s2", "target": "d3", "relevance": {"d3": 2}},
    ]


def perfect_system(record):
    return sorted(record["relevance"], key=lambda d: -record["relevance"][d])


def reversed_system(record):
    return ["zz"] + list(reversed(perfect_system(record)))


def test_evaluate_and_compare():
    good, bad = evaluate(perfect_system, _records()), evaluate(reversed_system, _records())
    assert good["overall"]["ndcg@10"] == pytest.approx(1.0)
    assert bad["overall"]["success@1"] == 0.0
    assert set(good["by_stratum"]) == {"s1", "s2"}
    comparison = compare(bad, good)
    assert comparison["mean_difference"] > 0 and comparison["by_threshold"]["0.0"] == "above"


def test_one_command_run_writes_a_results_file(tmp_path):
    queries = tmp_path / "q.jsonl"
    queries.write_text("\n".join(json.dumps(r) for r in _records()), encoding="utf-8")
    out = tmp_path / "out" / "results.json"
    result = run("test_harnesses:perfect_system", queries, out)
    assert out.exists() and json.loads(out.read_text(encoding="utf-8"))["overall"]["n"] == 2
    assert result["system"] == "test_harnesses:perfect_system"
