"""
Analyzes held-out benchmark results across all 60 queries.
"""
import json
import numpy as np

from pathlib import Path

def main():
    path = Path(__file__).resolve().parent / "held_out_benchmark_results.json"
    with open(path, "r", encoding="utf-8") as f:
        results = json.load(f)

    total = len(results)
    categories = sorted(list(set(r["category"] for r in results)))

    orig_corr = sum(1 for r in results if r["original_deterministic"]["correct"])
    exp_corr = sum(1 for r in results if r["experimental_deterministic"]["correct"])
    llm_corr = sum(1 for r in results if r["grounded_llm"]["correct"])

    orig_harm = sum(1 for r in results if r["original_deterministic"]["harmful"])
    exp_harm = sum(1 for r in results if r["experimental_deterministic"]["harmful"])
    llm_harm = sum(1 for r in results if r["grounded_llm"]["harmful"])

    orig_lats = [r["original_deterministic"]["latency_ms"] for r in results]
    exp_lats = [r["experimental_deterministic"]["latency_ms"] for r in results]
    llm_lats = [r["grounded_llm"]["latency_ms"] for r in results]

    print("=" * 70)
    print("HELD-OUT BENCHMARK SUMMARY (N = 60)")
    print("=" * 70)
    print(f"Original Deterministic Correct:     {orig_corr:2d} / {total} ({orig_corr/total*100:5.1f}%) | Harmful Filters: {orig_harm:2d}")
    print(f"Experimental Deterministic Correct: {exp_corr:2d} / {total} ({exp_corr/total*100:5.1f}%) | Harmful Filters: {exp_harm:2d}")
    print(f"Grounded LLM Correct:               {llm_corr:2d} / {total} ({llm_corr/total*100:5.1f}%) | Harmful Filters: {llm_harm:2d}")
    print("-" * 70)
    print("LATENCY PROFILES:")
    print(f"Original Deterministic:     Median: {np.median(orig_lats):5.2f} ms | p90: {np.percentile(orig_lats, 90):5.2f} ms | Max: {np.max(orig_lats):6.2f} ms")
    print(f"Experimental Deterministic: Median: {np.median(exp_lats):5.2f} ms | p90: {np.percentile(exp_lats, 90):5.2f} ms | Max: {np.max(exp_lats):6.2f} ms")
    print(f"Grounded LLM:               Median: {np.median(llm_lats):5.1f} ms | p90: {np.percentile(llm_lats, 90):5.1f} ms | Max: {np.max(llm_lats):6.1f} ms")
    print("-" * 70)

    print("CATEGORY BREAKDOWN:")
    print(f"{'Category':<28} | {'Orig':<8} | {'Exp':<8} | {'LLM':<8}")
    print("-" * 62)
    for cat in categories:
        cat_items = [r for r in results if r["category"] == cat]
        c_tot = len(cat_items)
        c_orig = sum(1 for r in cat_items if r["original_deterministic"]["correct"])
        c_exp = sum(1 for r in cat_items if r["experimental_deterministic"]["correct"])
        c_llm = sum(1 for r in cat_items if r["grounded_llm"]["correct"])
        print(f"{cat:<28} | {c_orig:2d}/{c_tot:2d}    | {c_exp:2d}/{c_tot:2d}    | {c_llm:2d}/{c_tot:2d}")

    # Detailed Router analysis
    print("-" * 70)
    print("ROUTING IMPLICATION ANALYSIS:")
    needs_llm_from_orig = [r for r in results if r["needs_llm_from_baseline"]]
    needs_llm_from_exp = [r for r in results if r["needs_llm_from_experimental"]]

    print(f"Queries needing LLM from Baseline:     {len(needs_llm_from_orig)} / {total} ({len(needs_llm_from_orig)/total*100:5.1f}%)")
    for r in needs_llm_from_orig:
        print(f"  [{r['qid']}] '{r['query']}'")

    print(f"\nQueries needing LLM from Experimental: {len(needs_llm_from_exp)} / {total} ({len(needs_llm_from_exp)/total*100:5.1f}%)")
    for r in needs_llm_from_exp:
        print(f"  [{r['qid']}] '{r['query']}'")

if __name__ == "__main__":
    main()
