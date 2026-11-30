from math import isclose, log2

import pytest

from syami_eval.metrics import (
    excluded_relevant,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    success_at_k,
)
from syami_eval.stats import (
    classify_against_threshold,
    mcnemar_exact,
    paired_bootstrap_ci,
    wilson_interval,
)


# --- statistics -----------------------------------------------------------------

def test_mcnemar_matches_known_values():
    # H-001: A-only 0, B-only 6 -> 0.031; B-only 8, C-only 6 -> 0.791.
    assert isclose(mcnemar_exact(0, 6), 0.03125)
    assert isclose(round(mcnemar_exact(8, 6), 3), 0.791)
    assert mcnemar_exact(0, 0) == 1.0
    assert isclose(mcnemar_exact(0, 5), 0.0625)


def test_wilson_matches_known_values():
    lower, upper = wilson_interval(47, 60)
    assert round(lower, 3) == 0.664 and round(upper, 3) == 0.869


def test_bootstrap_is_deterministic_and_brackets_the_mean():
    diffs = [0.1, -0.05, 0.2, 0.0, 0.15, 0.05, -0.1, 0.3]
    first = paired_bootstrap_ci(diffs, resamples=2000, seed=7)
    second = paired_bootstrap_ci(diffs, resamples=2000, seed=7)
    assert first == second
    mean, lower, upper = first
    assert lower <= mean <= upper


def test_bootstrap_of_constant_differences_has_zero_width():
    assert paired_bootstrap_ci([0.2] * 10, resamples=500) == pytest.approx((0.2, 0.2, 0.2))


def test_bootstrap_rejects_empty_input():
    with pytest.raises(ValueError):
        paired_bootstrap_ci([])


@pytest.mark.parametrize(
    ("lower", "upper", "tau", "expected"),
    [
        (0.02, 0.05, 0.01, "above"),
        (-0.03, 0.005, 0.01, "below"),
        (-0.02, 0.04, 0.01, "inconclusive"),
        (0.01, 0.03, 0.01, "inconclusive"),  # touching the threshold is not "above"
    ],
)
def test_threshold_classification(lower, upper, tau, expected):
    assert classify_against_threshold(lower, upper, tau) == expected


# --- retrieval metrics --------------------------------------------------------------

def test_ndcg_hand_computed():
    relevance = {"target": 2, "related": 1}
    ranked = ["other", "target", "related"]
    dcg = 3 / log2(3) + 1 / log2(4)
    ideal = 3 / log2(2) + 1 / log2(3)
    assert isclose(ndcg_at_k(ranked, relevance, 10), dcg / ideal)
    assert ndcg_at_k(["target", "related"], relevance) == pytest.approx(1.0)
    assert ndcg_at_k(["x"], {}) == 0.0


def test_recall_precision_rr_success():
    relevance = {"a": 2, "b": 1, "c": 0}
    ranked = ["c", "a", "x", "b"]
    assert recall_at_k(ranked, relevance, 2) == 0.5
    assert recall_at_k(ranked, relevance, 10) == 1.0
    assert precision_at_k(ranked, relevance, 4) == 0.5
    assert reciprocal_rank(ranked, "a") == 0.5
    assert reciprocal_rank(ranked, "zz") == 0.0
    assert success_at_k(ranked, "a", 1) == 0.0 and success_at_k(ranked, "a", 2) == 1.0


def test_excluded_relevant():
    relevance = {"a": 2, "b": 1}
    assert excluded_relevant({"a", "b", "x"}, relevance) is False
    assert excluded_relevant({"a"}, relevance) is True
