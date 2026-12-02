"""A channel's budget cut is the same on every run even when the engine breaks ties arbitrarily
(invariant 9)."""
import random

from syami.application.search.execution import _top
from syami.domain.search import RetrievalChannel


def engine(rows):
    """A fake engine: correct top-n by score, ties returned in a random order."""
    def fetch(conditions, limit):
        shuffled = rows[:]
        random.shuffle(shuffled)
        return sorted(shuffled, key=lambda r: -r["_score"])[:limit]
    return fetch


def row(doc, score):
    return {"document_id": doc, "chunk_index": 0, "_score": score}


def test_ties_inside_the_fetched_page_are_cut_by_document_then_chunk():
    rows = [row(1, 9.0)] + [row(d, 5.0) for d in range(2, 8)] + [row(9, 1.0)]
    cuts = {tuple(r["document_id"] for r in _top(RetrievalChannel.CONTENT_BM25, engine(rows), (), 4)) for _ in range(30)}
    assert cuts == {(1, 2, 3, 4)}


def test_a_tie_that_may_continue_past_the_page_is_dropped_whole():
    rows = [row(1, 9.0)] + [row(d, 5.0) for d in range(2, 20)]  # 18 tied rows, budget 3, page 6
    cuts = {tuple(r["document_id"] for r in _top(RetrievalChannel.CONTENT_BM25, engine(rows), (), 3)) for _ in range(30)}
    assert cuts == {(1,)}


def test_distances_sort_ascending():
    rows = [{"document_id": d, "chunk_index": 0, "_distance": s} for d, s in ((1, 0.9), (2, 0.1), (3, 0.5))]
    fetch = lambda conditions, limit: rows[:limit]  # noqa: E731
    assert [r["document_id"] for r in _top(RetrievalChannel.CONTENT_VECTOR, fetch, (), 2)] == [2, 3]
