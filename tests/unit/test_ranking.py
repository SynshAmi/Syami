"""ranking.py: MaxP, lane merge, RRF, soft adjustment, order and sections (QUERY_ARCHITECTURE §14.3, §15, §16)."""
import pytest

from syami.application.search import ranking as R
from syami.domain.search import IdentityTier, Satisfaction


def rows(*items):
    return [{"document_id": d, "chunk_index": c, "_score": s} for d, c, s in items]


def test_maxp_gives_each_document_one_hit_from_its_best_chunk():
    hits = R.maxp(rows((1, 0, 2.0), (2, 0, 5.0), (1, 3, 9.0), (2, 1, 1.0)), "_score", True)
    assert [(h.document_id, h.score, h.row["chunk_index"]) for h in hits] == [(1, 9.0, 3), (2, 5.0, 0)]


def test_maxp_orders_distances_ascending_and_breaks_ties_by_id_then_chunk():
    data = [{"document_id": d, "chunk_index": c, "_distance": s} for d, c, s in ((3, 0, 0.5), (2, 1, 0.5), (2, 0, 0.5), (1, 0, 0.9))]
    hits = R.maxp(data, "_distance", False)
    assert [(h.document_id, h.row["chunk_index"]) for h in hits] == [(2, 0), (3, 0), (1, 0)]


def test_merge_lanes_keeps_each_document_once_with_its_better_score():
    relaxed = [R.Hit(1, 5.0, {}), R.Hit(2, 4.0, {})]
    strict = [R.Hit(3, 1.0, {}), R.Hit(2, 4.5, {})]
    merged = R.merge_lanes(relaxed, strict, True)
    assert [(h.document_id, h.score) for h in merged] == [(1, 5.0), (2, 4.5), (3, 1.0)]


def test_rrf_is_normalised_by_the_active_channels_and_counts_each_channel_once():
    fused = R.fuse({"a": [1, 2], "b": [1], "c": []}, active_channels=3)
    assert fused[1] == pytest.approx((2 / 61) / (3 / 61))
    assert fused[2] == pytest.approx((1 / 62) / (3 / 61))
    # A failed channel leaves the denominator: the same lists over two active channels score higher.
    assert R.fuse({"a": [1, 2], "b": [1]}, active_channels=2)[1] == pytest.approx(1.0)
    assert R.fuse({}, active_channels=0) == {}


def test_soft_adjustment_is_bounded():
    S, N, U = Satisfaction.SATISFIED, Satisfaction.NOT_SATISFIED, Satisfaction.UNKNOWN
    assert R.soft_adjustment([S]) == pytest.approx(0.05)
    assert R.soft_adjustment([S, S]) == pytest.approx(0.05)
    assert R.soft_adjustment([N, N, N]) == pytest.approx(-0.02)
    assert R.soft_adjustment([S, N]) == pytest.approx(0.03)
    assert R.soft_adjustment([U]) == 0.0


def test_order_is_tier_then_adjusted_then_base_then_rank_then_id():
    items = [R.Scored(5, adjusted=0.9, base=0.9, best_rank=1),
             R.Scored(4, IdentityTier.EXACT_FILENAME, 0.1, 0.1, None),
             R.Scored(3, adjusted=0.9, base=0.8, best_rank=1),
             R.Scored(2, adjusted=0.9, base=0.9, best_rank=2),
             R.Scored(1, adjusted=0.9, base=0.9, best_rank=2),
             R.Scored(6, IdentityTier.EXACT_PATH, 0.0, 0.0, None)]
    assert [i.document_id for i in sorted(items, key=R.order_key)] == [6, 4, 5, 1, 2, 3]


def test_sections_place_preferred_then_at_most_n_meaningfully_stronger_then_the_rest():
    items = [R.Scored(d, adjusted=b, base=b) for d, b in ((1, 0.50), (2, 0.95), (3, 0.90), (4, 0.70), (5, 0.61), (6, 0.85))]
    preferred = {1}
    first, alternative, other = R.place(items, R.order_key, lambda s: s.document_id in preferred,
                                        lambda s: True, lambda s: s.base)
    assert [s.document_id for s in first] == [1]
    assert [s.document_id for s in alternative] == [2, 3]  # > 0.50 + 0.10, capped at N = 2
    assert [s.document_id for s in other] == [6, 4, 5]
    first, alternative, other = R.place(items, R.order_key, lambda s: s.document_id in preferred,
                                        lambda s: s.document_id != 2, lambda s: s.base)
    assert [s.document_id for s in alternative] == [3, 6]  # 2 misses a size preference: not eligible


def test_with_no_preferred_result_the_margin_is_measured_from_zero():
    items = [R.Scored(1, base=0.05, adjusted=0.05), R.Scored(2, base=0.5, adjusted=0.5)]
    first, alternative, other = R.place(items, R.order_key, lambda s: False, lambda s: True, lambda s: s.base)
    assert first == [] and [s.document_id for s in alternative] == [2] and [s.document_id for s in other] == [1]
