"""Result labels. D-129 introduced an evidence word per result (never a score or a percentage) and a "Best match"
line; D-131 bases them on calibrated evidence strength (application/search/confidence.py): a semantic neighbour is
no longer a "name" or "content" match by itself, and file-detail lists say they satisfy the filter."""
from types import SimpleNamespace
from typing import Any

from syami.application.search.confidence import MIN_CONTENT_COS, assess, query_terms
from syami.domain.search import EvidenceType, IdentityTier, ResultGroup, RetrievalChannel
from syami.interface.render import best_match_line, relevance


def result(*evidence, identity=IdentityTier.NONE, group=ResultGroup.PRIMARY, name="notes.txt", text="",
           cos: float | None = None, strength=None, why=(), final_score=0.5) -> Any:
    scores = {}
    if cos is not None:
        scores[RetrievalChannel.CONTENT_VECTOR.value] = 2.0 - 2.0 * cos  # LanceDB's squared L2 distance
    return SimpleNamespace(
        group=group, identity_tier=identity, final_score=final_score, document_id=1,
        evidence=[SimpleNamespace(evidence_type=e) for e in evidence],
        passages=[SimpleNamespace(text=text, unit_type=None)] if text else [],
        channel_scores=scores, strength=strength, strength_why=why,
        document=SimpleNamespace(filename=name))


def plan(text: str) -> Any:
    return SimpleNamespace(topic=SimpleNamespace(lexical_text=text), quoted_phrases=())


def test_a_semantic_neighbour_alone_is_weak_not_a_match():
    """D-130: every file of a small workspace came back as "name, content" (high) for any line."""
    terms = query_terms(plan("blood bank coordination"))
    neighbour = result(EvidenceType.TITLE_SEMANTIC, EvidenceType.CONTENT_SEMANTIC, name="grocery_list.txt",
                       text="milk, eggs, bread", cos=0.05)
    strength = assess(neighbour, terms)
    assert not strength.confident and strength.label == "weak"


def test_evidence_makes_a_result_confident_and_says_why():
    terms = query_terms(plan("blood bank coordination"))
    words = assess(result(text="coordinates blood banks and donors", name="pitch.pptx", cos=0.30), terms)
    assert words.confident and "all your words" in words.why
    meaning = assess(result(text="hospitals share stock of donated units", cos=MIN_CONTENT_COS + 0.05), terms)
    assert meaning.confident and meaning.why == ("a passage close in meaning",)
    exact = assess(result(identity=IdentityTier.EXACT_FILENAME, name="plan.md"), terms)
    assert exact.confident and exact.label == "strong" and exact.why == ("its exact name",)
    phrase = assess(result(EvidenceType.QUOTE_MATCH, text="x"), terms)
    assert phrase.label == "strong"


def test_query_terms_leave_out_stop_words_and_fold_word_forms():
    assert query_terms(plan("the files about coordinating blood banks")) == ["coordinat", "blood", "bank"]


def test_labels_follow_strength_and_lists_say_they_match_the_filter():
    assert relevance(result(strength="strong")) == "high"
    assert relevance(result(strength="good")) == "medium"
    assert relevance(result(strength="weak")) == "low"
    assert relevance(result(EvidenceType.METADATA)) == "filter"  # "pdf files": every one satisfies the type
    assert relevance(result(identity=IdentityTier.EXACT_FILENAME)) == "exact"
    assert relevance(result(final_score=0.31)) == "visual"  # a picture search: no text evidence, not calibrated


def test_the_best_match_line_says_why_in_plain_words():
    line = best_match_line(result(strength="strong", why=("all your words", "a passage close in meaning"),
                                  name="kalman.txt")).plain
    assert line == "Best match: kalman.txt (all your words, a passage close in meaning)"
    assert "%" not in line and "score" not in line
