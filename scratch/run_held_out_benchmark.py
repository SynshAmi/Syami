"""
Reproducible evaluation runner for the 60-query held-out benchmark.
Evaluates:
1. Original Deterministic Planner (QueryPlanner)
2. Experimental Deterministic Planner (ExperimentalQueryPlanner)
3. Grounded LLM Planner (LLMQueryPlanner + GroundingValidator)
"""
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time

from syami.application.search.experimental_planning import ExperimentalQueryPlanner
from syami.application.search.llm_planning import LLMQueryPlanner
from syami.application.search.planning import QueryPlanner
from syami.domain.search import SearchQueryPlan


def serialize_plan(plan: SearchQueryPlan | None) -> dict | None:
    if plan is None:
        return None
    return {
        "original_text": plan.original_text,
        "normalized_text": plan.normalized_text,
        "topical_text": plan.topical_text,
        "semantic_text": plan.semantic_text,
        "quoted_phrases": plan.quoted_phrases,
        "identity_probes": [
            {
                "raw_value": ip.raw_value,
                "normalized_value": ip.normalized_value,
                "kind": ip.kind.value,
                "origin": ip.origin,
            }
            for ip in plan.identity_probes
        ],
        "metadata_predicates": [
            {
                "field": mp.field,
                "operator": mp.operator,
                "canonical_value": mp.canonical_value,
                "confidence": mp.confidence.value,
                "enforcement": mp.enforcement.value,
            }
            for mp in plan.metadata_predicates
        ],
        "mode": plan.mode.value,
        "implied_sort": plan.implied_sort.value if plan.implied_sort else None,
        "diagnostics": plan.diagnostics,
    }


def evaluate_plan_correctness(actual_plan: SearchQueryPlan | None, expected: dict, raw_query: str) -> tuple[bool, list[str], bool]:
    """
    Evaluates plan correctness and checks for harmful constraints.
    Returns: (is_correct, failure_reasons, is_harmful_constraint)
    """
    if actual_plan is None:
        return False, ["Plan is None / LLM call or validation failed"], False

    reasons = []
    is_harmful = False

    # 1. Check Identity Probes
    expected_probes = expected.get("identity_probes", [])
    actual_probes_raw = [p.raw_value.lower() for p in actual_plan.identity_probes]

    if expected_probes:
        # Check that at least the core filename/path probe was extracted without truncation
        core_expected = expected_probes[0].lower().replace("\\", "/")
        match_found = any(
            core_expected in p.replace("\\", "/") or p.replace("\\", "/") in core_expected
            for p in actual_probes_raw
        )
        if not match_found:
            reasons.append(f"Missing expected identity probe: {expected_probes[0]}")
    else:
        # If no probes expected, check if ungrounded probe was invented
        if actual_plan.identity_probes:
            reasons.append(f"Invented ungrounded identity probe: {[p.raw_value for p in actual_plan.identity_probes]}")
            is_harmful = True

    # 2. Check Metadata Predicates
    expected_preds = expected.get("metadata_predicates", [])
    actual_preds = actual_plan.metadata_predicates

    # Check for harmful ungrounded predicates
    for act in actual_preds:
        # Check if actual predicate matches any expected
        matched = False
        for exp in expected_preds:
            if act.field == exp["field"]:
                if exp["field"] == "extension":
                    if act.canonical_value == exp["canonical_value"]:
                        matched = True
                elif exp["field"] == "path_prefix":
                    if exp["canonical_value"].lower() in str(act.canonical_value).lower():
                        matched = True
                elif exp["field"] == "size":
                    matched = True
                elif exp["field"] == "modified_at":
                    matched = True
        if not matched:
            # An ungrounded or misclassified predicate was emitted
            reasons.append(f"Harmful/ungrounded predicate: {act.field}={act.canonical_value}")
            # If it's a strict or mandatory filter, it will exclude documents
            if act.enforcement.value in {"mandatory", "strict_preferred"}:
                is_harmful = True

    # Check that expected predicates are present
    for exp in expected_preds:
        found = False
        for act in actual_preds:
            if act.field == exp["field"]:
                if exp["field"] == "extension":
                    if act.canonical_value == exp["canonical_value"]:
                        found = True
                elif exp["field"] == "path_prefix":
                    if exp["canonical_value"].lower() in str(act.canonical_value).lower():
                        found = True
                elif exp["field"] == "size":
                    found = True
                elif exp["field"] == "modified_at":
                    found = True
        if not found:
            reasons.append(f"Missing expected predicate: {exp['field']}={exp.get('canonical_value')}")

    # 3. Check Topical Text
    exp_topic = expected.get("topical_text")
    if exp_topic is None:
        if actual_plan.topical_text is not None and actual_plan.mode.value == "identity_dominant":
            reasons.append(f"Topical text should be None in identity dominant mode, got '{actual_plan.topical_text}'")
    else:
        if actual_plan.topical_text is None and actual_plan.mode.value != "metadata_dominant":
            reasons.append(f"Expected topical text containing '{exp_topic}', got None")
        elif actual_plan.topical_text is not None:
            # Check if conversational preamble leaked into topic
            scaffolding_leaks = [
                "can you find", "could you please", "where did i", "i need to find",
                "find the file named", "find the paper discussing", "look for the file"
            ]
            for leak in scaffolding_leaks:
                if leak in actual_plan.topical_text.lower():
                    reasons.append(f"Conversational preamble leaked into topic: '{leak}'")

    is_correct = len(reasons) == 0
    return is_correct, reasons, is_harmful


def main():
    base_dir = Path(__file__).resolve().parent
    dataset_path = base_dir / "held_out_benchmark_dataset.json"
    results_path = base_dir / "held_out_benchmark_results.json"

    with open(dataset_path, "r", encoding="utf-8") as f:
        dataset = json.load(f)

    ref_time = datetime(2026, 9, 12, 12, 0, 0).timestamp()
    orig_planner = QueryPlanner(reference_time=ref_time)
    exp_planner = ExperimentalQueryPlanner(reference_time=ref_time)
    llm_planner = LLMQueryPlanner()

    results = []

    print(f"Starting held-out benchmark evaluation on {len(dataset)} queries...")
    print("=" * 105)

    for idx, item in enumerate(dataset):
        qid = item["qid"]
        query = item["query"]
        category = item["category"]
        expected = item["expected_plan"]

        # 1. Original Deterministic
        t0 = time.perf_counter_ns()
        plan_orig = orig_planner.plan(query)
        lat_orig_ms = (time.perf_counter_ns() - t0) / 1_000_000.0
        corr_orig, reasons_orig, harm_orig = evaluate_plan_correctness(plan_orig, expected, query)

        # 2. Experimental Deterministic
        t1 = time.perf_counter_ns()
        plan_exp = exp_planner.plan(query)
        lat_exp_ms = (time.perf_counter_ns() - t1) / 1_000_000.0
        corr_exp, reasons_exp, harm_exp = evaluate_plan_correctness(plan_exp, expected, query)

        # 3. Grounded LLM Planner
        t2 = time.perf_counter_ns()
        plan_llm, llm_metrics = llm_planner.plan_llm_only(query, apply_grounding=True)
        lat_llm_ms = (time.perf_counter_ns() - t2) / 1_000_000.0
        corr_llm, reasons_llm, harm_llm = evaluate_plan_correctness(plan_llm, expected, query)

        # Router Necessity Classification
        # Needs LLM: Deterministic materially failed, and LLM succeeded without harmful errors
        needs_llm_baseline = (not corr_orig) and corr_llm and (not harm_llm)
        needs_llm_experimental = (not corr_exp) and corr_llm and (not harm_llm)

        record = {
            "qid": qid,
            "query": query,
            "category": category,
            "expected_plan": expected,
            "original_deterministic": {
                "correct": corr_orig,
                "reasons": reasons_orig,
                "harmful": harm_orig,
                "latency_ms": round(lat_orig_ms, 3),
                "plan": serialize_plan(plan_orig),
            },
            "experimental_deterministic": {
                "correct": corr_exp,
                "reasons": reasons_exp,
                "harmful": harm_exp,
                "latency_ms": round(lat_exp_ms, 3),
                "plan": serialize_plan(plan_exp),
            },
            "grounded_llm": {
                "correct": corr_llm,
                "reasons": reasons_llm,
                "harmful": harm_llm,
                "latency_ms": round(lat_llm_ms, 1),
                "eval_count": llm_metrics.get("eval_count"),
                "prompt_eval_count": llm_metrics.get("prompt_eval_count"),
                "grounding_corrections": llm_metrics.get("grounding_corrections", []),
                "plan": serialize_plan(plan_llm),
            },
            "needs_llm_from_baseline": needs_llm_baseline,
            "needs_llm_from_experimental": needs_llm_experimental,
        }

        results.append(record)

        # Progress reporting
        o_tag = "PASS" if corr_orig else "FAIL"
        e_tag = "PASS" if corr_exp else "FAIL"
        l_tag = "PASS" if corr_llm else "FAIL"
        print(f"[{idx+1:02d}/60] {qid} ({category[:18]:<18}) | Orig: {o_tag:<4} ({lat_orig_ms:5.2f}ms) | Exp: {e_tag:<4} ({lat_exp_ms:5.2f}ms) | LLM: {l_tag:<4} ({lat_llm_ms/1000:4.1f}s)")
        if not corr_orig:
            print(f"       -> Orig fail: {reasons_orig[:2]}")
        if not corr_exp:
            print(f"       -> Exp fail:  {reasons_exp[:2]}")
        if not corr_llm:
            print(f"       -> LLM fail:  {reasons_llm[:2]}")
        sys.stdout.flush()

        # Incremental save every 5 queries
        if (idx + 1) % 5 == 0 or idx == len(dataset) - 1:
            with open(results_path, "w", encoding="utf-8") as f:
                json.dump(results, f, indent=2)

    print("=" * 105)
    print(f"Evaluation complete! Machine-readable results saved to {results_path}")


if __name__ == "__main__":
    main()
