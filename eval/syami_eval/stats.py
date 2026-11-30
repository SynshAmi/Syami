"""Statistics for pre-registered experiments (docs/results.md, shared rules).

Pure Python and deterministic for a given seed.
"""
from collections.abc import Sequence
from math import comb, sqrt
import random


def paired_bootstrap_ci(
    differences: Sequence[float],
    resamples: int = 10_000,
    seed: int = 0,
    confidence: float = 0.95,
) -> tuple[float, float, float]:
    """Mean of per-query paired differences and its percentile bootstrap CI.

    Returns (mean, lower, upper).
    """
    n = len(differences)
    if n == 0:
        raise ValueError("No differences to resample.")

    rng = random.Random(seed)
    means = sorted(
        sum(differences[rng.randrange(n)] for _ in range(n)) / n
        for _ in range(resamples)
    )
    tail = (1.0 - confidence) / 2.0
    lower = means[int(tail * resamples)]
    upper = means[min(resamples - 1, int((1.0 - tail) * resamples))]
    return sum(differences) / n, lower, upper


def mcnemar_exact(only_first: int, only_second: int) -> float:
    """Two-sided exact McNemar p-value from the discordant pair counts."""
    n = only_first + only_second
    if n == 0:
        return 1.0
    smaller = min(only_first, only_second)
    tail = sum(comb(n, i) for i in range(smaller + 1)) / 2**n
    return min(1.0, 2.0 * tail)


def wilson_interval(successes: int, trials: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion."""
    if trials <= 0:
        raise ValueError("trials must be positive")
    p = successes / trials
    denominator = 1.0 + z * z / trials
    centre = p + z * z / (2 * trials)
    half = z * sqrt(p * (1 - p) / trials + z * z / (4 * trials * trials))
    return max(0.0, (centre - half) / denominator), min(1.0, (centre + half) / denominator)


def classify_against_threshold(lower: float, upper: float, threshold: float) -> str:
    """E15 classification of a CI against a threshold tau.

    'above' if the whole CI exceeds tau, 'below' if it lies under tau,
    otherwise 'inconclusive'. An inconclusive result is never evidence of
    equivalence (D-042).
    """
    if lower > threshold:
        return "above"
    if upper < threshold:
        return "below"
    return "inconclusive"
