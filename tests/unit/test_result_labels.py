"""Result labels. D-129 introduced an evidence word per result (never a score or a percentage) and a "Best match"
line; D-131 bases them on calibrated evidence strength (application/search/confidence.py): a semantic neighbour is
no longer a "name" or "content" match by itself, and file-detail lists say they satisfy the filter."""
from types import SimpleNamespace
from typing import Any

from syami.application.search.confidence import MIN_CONTENT_COS, assess, query_terms
from syami.application.search.execution import SearchCoordinator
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


def test_a_file_sharing_one_word_in_its_name_does_not_outrank_files_about_the_topic():
    """D-139: "drone project" listed Winter_Project_Shortlist.md (medium: "project" won both filename channels) above
    files about drones (high). An order the user asked for (newest first) is left alone."""
    terms = query_terms(plan("drone project"))
    ranked = [result(name="Winter_Project_Shortlist.md", text="project ideas", cos=0.33),
              result(name="uav.pdf", text="hardening agentic UAV systems", cos=0.56),
              result(name="data.md", text="drone telemetry", cos=0.48),
              result(name="cake.txt", text="flour", cos=0.1)]

    def order(by_relevance):
        outcome: Any = SimpleNamespace(results=list(ranked), confident_count=0)
        SearchCoordinator._by_strength(terms, outcome, [slice(0, 4)], by_relevance)
        return [r.document.filename for r in outcome.results], outcome.confident_count

    assert order(True) == (["uav.pdf", "data.md", "Winter_Project_Shortlist.md", "cake.txt"], 3)
    assert order(False) == (["Winter_Project_Shortlist.md", "uav.pdf", "data.md", "cake.txt"], 3)


def test_half_of_a_search_is_no_match_when_it_is_the_half_many_files_have():
    """ "jee mains" listed main.wav: one of two words was "most of your words" (2026-12-30)."""
    def order(query, *results):
        outcome: Any = SimpleNamespace(results=list(results), confident_count=0)
        SearchCoordinator._by_strength(query_terms(plan(query)), outcome, [slice(0, len(results))], True)
        return [r.document.filename for r in outcome.results][:outcome.confident_count]

    common = [result(name=f"main_{i}.wav", text="", cos=0.0) for i in range(6)]
    form = result(name="orchid main form.pdf", text="", cos=0.2)
    other = result(name="orchid advice.pdf", text="", cos=0.1)
    assert order("orchid mains", *common, form, other) == ["orchid main form.pdf", "orchid advice.pdf"]
    # with no file that has every word, half of them is still the best there is
    assert len(order("orchid mains", *common, other)) == 7
    # and a file about the topic stays, whatever words it has
    near = result(name="main hall.pdf", text="", cos=0.45)
    assert "main hall.pdf" in order("orchid mains", *common, form, near)
