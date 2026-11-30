"""Retrieval metrics over ranked document ids.

`relevance` maps document id -> graded relevance (0, 1 or 2; D-042 derives
target = 2, same topic = 1). Ids not in the mapping count as 0.
"""
from collections.abc import Hashable, Mapping, Sequence
from math import log2


def _gain(grade: int) -> float:
    return float(2**grade - 1)


def dcg_at_k(ranked: Sequence[Hashable], relevance: Mapping[Hashable, int], k: int = 10) -> float:
    return sum(
        _gain(relevance.get(doc_id, 0)) / log2(position + 2)
        for position, doc_id in enumerate(ranked[:k])
    )


def ndcg_at_k(ranked: Sequence[Hashable], relevance: Mapping[Hashable, int], k: int = 10) -> float:
    ideal = sorted((grade for grade in relevance.values() if grade > 0), reverse=True)[:k]
    ideal_dcg = sum(_gain(grade) / log2(position + 2) for position, grade in enumerate(ideal))
    if ideal_dcg == 0:
        return 0.0
    return dcg_at_k(ranked, relevance, k) / ideal_dcg


def _relevant(relevance: Mapping[Hashable, int]) -> set[Hashable]:
    return {doc_id for doc_id, grade in relevance.items() if grade > 0}


def recall_at_k(ranked: Sequence[Hashable], relevance: Mapping[Hashable, int], k: int = 10) -> float:
    relevant = _relevant(relevance)
    if not relevant:
        return 0.0
    return len(relevant & set(ranked[:k])) / len(relevant)


def precision_at_k(ranked: Sequence[Hashable], relevance: Mapping[Hashable, int], k: int = 10) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    relevant = _relevant(relevance)
    return sum(1 for doc_id in ranked[:k] if doc_id in relevant) / k


def reciprocal_rank(ranked: Sequence[Hashable], target: Hashable, k: int = 10) -> float:
    for position, doc_id in enumerate(ranked[:k]):
        if doc_id == target:
            return 1.0 / (position + 1)
    return 0.0


def success_at_k(ranked: Sequence[Hashable], target: Hashable, k: int = 1) -> float:
    return 1.0 if target in ranked[:k] else 0.0


def excluded_relevant(candidates_after_filters: set[Hashable], relevance: Mapping[Hashable, int]) -> bool:
    """True if hard filters removed any relevant document from the candidate set."""
    return bool(_relevant(relevance) - candidates_after_filters)
