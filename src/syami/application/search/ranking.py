"""Pure ranking (QUERY_ARCHITECTURE §15-§16; S6 tasks 5 and 6). No I/O, no randomness.

- MaxP: a document's rank in a content channel comes from its best chunk (§15.1).
- Lanes: the strict and relaxed lanes of one channel are merged before fusion; a document appears
  once and the strict lane adds no vote (§14.3).
- RRF: reciprocal-rank fusion of the topical channels, k = 60, equal weights, normalised to [0, 1] by
  the maximum attainable for the active channels (§15.2, §15.3; P-004). Raw scores of different
  channels are never added together.
- Soft adjustment: +0.05 per matched soft constraint, -0.02 per contradicted one, total capped at
  +0.05 / -0.02 (§15.3; P-003, provisional).
- Order: identity tier, adjusted score, base topical score, best channel rank, document id (§15.4).
- Sections: preferred, alternative (margin δ, cap N; P-009, provisional) and other matches (D-031).
"""
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, TypeVar

from syami.domain.search import IdentityTier, Satisfaction

RRF_K = 60  # P-004 (provisional)
SOFT_MATCH = 0.05  # P-003 (provisional)
SOFT_CONTRADICTION = -0.02  # P-003 (provisional)
ALTERNATIVE_MARGIN = 0.10  # δ, as a share of the normalised fused-score range (P-009, provisional)
ALTERNATIVE_CAP = 2  # N (P-009, provisional)

TIER_ORDER = {IdentityTier.EXACT_PATH: 0, IdentityTier.EXACT_FILENAME: 1, IdentityTier.EXACT_STEM: 2,
              IdentityTier.IDENTIFIER: 3, IdentityTier.NONE: 4}

T = TypeVar("T")


@dataclass(frozen=True)
class Hit:
    """One document in one channel: its raw channel score (comparable only within that channel) and
    the row that earned it (the best chunk, or the filename row), kept as evidence."""
    document_id: int
    score: float
    row: Mapping[str, Any]


def _sort_key(score: float, higher_is_better: bool, document_id: int, chunk_index: int) -> tuple:
    return (-score if higher_is_better else score, document_id, chunk_index)


def maxp(rows: Iterable[Mapping[str, Any]], score_key: str, higher_is_better: bool) -> list[Hit]:
    """One hit per document, from its best row; ties broken by document id and chunk index, so the
    order never depends on the engine's tie order."""
    ordered = sorted(rows, key=lambda r: _sort_key(float(r[score_key]), higher_is_better, int(r["document_id"]),
                                                  int(r.get("chunk_index") or 0)))
    hits: dict[int, Hit] = {}
    for row in ordered:
        document_id = int(row["document_id"])
        if document_id not in hits:
            hits[document_id] = Hit(document_id, float(row[score_key]), row)
    return list(hits.values())


def merge_lanes(relaxed: Sequence[Hit], strict: Sequence[Hit], higher_is_better: bool) -> list[Hit]:
    """The two lanes of one channel as one ranked list. Both lanes ran the same query on the same
    channel, so their scores are comparable; each document keeps its better score."""
    best: dict[int, Hit] = {}
    for hit in (*relaxed, *strict):
        current = best.get(hit.document_id)
        if current is None or (hit.score > current.score if higher_is_better else hit.score < current.score):
            best[hit.document_id] = hit
    return sorted(best.values(), key=lambda h: _sort_key(h.score, higher_is_better, h.document_id, 0))


def fuse(channel_rankings: Mapping[str, Sequence[int]], active_channels: int, k: int = RRF_K) -> dict[int, float]:
    """Normalised RRF: sum of 1 / (k + rank) over the channels a document appears in, divided by the
    maximum attainable, active_channels / (k + 1). A healthy channel that found nothing still counts
    as active; a failed one does not (§15.2)."""
    if active_channels <= 0:
        return {}
    maximum = active_channels / (k + 1)
    scores: dict[int, float] = {}
    for ranking in channel_rankings.values():
        for rank, document_id in enumerate(ranking, start=1):
            scores[document_id] = scores.get(document_id, 0.0) + 1.0 / (k + rank)
    return {document_id: score / maximum for document_id, score in scores.items()}


def soft_adjustment(statuses: Iterable[Satisfaction]) -> float:
    total = 0.0
    for status in statuses:
        if status is Satisfaction.SATISFIED:
            total += SOFT_MATCH
        elif status is Satisfaction.NOT_SATISFIED:
            total += SOFT_CONTRADICTION
    return max(SOFT_CONTRADICTION, min(SOFT_MATCH, total))


@dataclass(frozen=True)
class Scored:
    document_id: int
    tier: IdentityTier = IdentityTier.NONE
    adjusted: float = 0.0
    base: float = 0.0
    best_rank: int | None = None  # best rank in any channel; None when found by no ranked channel


def order_key(item: Scored) -> tuple:
    """§15.4: identity tier, adjusted score, base topical score, best channel rank, document id."""
    rank = item.best_rank if item.best_rank is not None else 1 << 30
    return (TIER_ORDER[item.tier], -item.adjusted, -item.base, rank, item.document_id)


def place(items: Sequence[T], key: Callable[[T], tuple], preferred: Callable[[T], bool],
          may_be_alternative: Callable[[T], bool], base: Callable[[T], float],
          margin: float = ALTERNATIVE_MARGIN, cap: int = ALTERNATIVE_CAP) -> tuple[list[T], list[T], list[T]]:
    """The three sections of normal results (D-031): items satisfying every strict-preferred
    constraint; the alternative group (failing items whose base topical score exceeds the best
    preferred item's by `margin`, at most `cap`); and every other failing item. Each item appears
    once and each section keeps `key` order. With no preferred item, the best preferred score is 0."""
    ordered = sorted(items, key=key)
    first = [item for item in ordered if preferred(item)]
    failing = [item for item in ordered if not preferred(item)]
    threshold = max((base(item) for item in first), default=0.0) + margin
    alternatives = [item for item in failing if may_be_alternative(item) and base(item) > threshold][:cap]
    chosen = {id(item) for item in alternatives}
    return first, alternatives, [item for item in failing if id(item) not in chosen]
