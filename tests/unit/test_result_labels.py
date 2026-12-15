"""D-129: result presentation: an evidence-based relevance word per result (never a score or a percentage) and a
"Best match" line naming the top result and why it matched."""
from types import SimpleNamespace
from typing import Any

from syami.domain.search import EvidenceType, IdentityTier, ResultGroup
from syami.interface.render import best_match_line, relevance


def result(*evidence, identity=None, group=ResultGroup.PRIMARY, ocr=False, name="notes.txt") -> Any:
    return SimpleNamespace(
        group=group, identity_tier=identity, final_score=0.5, document_id=1,
        evidence=[SimpleNamespace(evidence_type=e) for e in evidence],
        passages=[SimpleNamespace(unit_type="ocr_image")] if ocr else [],
        document=SimpleNamespace(filename=name))


def test_relevance_follows_what_matched_never_the_score():
    assert relevance(result(EvidenceType.TITLE_LEXICAL, EvidenceType.CONTENT_SEMANTIC)) == "high"
    assert relevance(result(identity=IdentityTier.EXACT_FILENAME)) == "high"
    assert relevance(result(EvidenceType.QUOTE_MATCH, EvidenceType.CONTENT_LEXICAL)) == "high"
    assert relevance(result(EvidenceType.CONTENT_SEMANTIC)) == "medium"
    assert relevance(result(EvidenceType.CONTENT_LEXICAL, ocr=True)) == "medium"  # OCR text alone
    assert relevance(result(EvidenceType.TITLE_SEMANTIC)) == "low"
    assert relevance(result(EvidenceType.METADATA)) == "low"
    strong_but_missing = result(EvidenceType.TITLE_LEXICAL, EvidenceType.CONTENT_SEMANTIC, group=ResultGroup.ALTERNATIVE)
    assert relevance(strong_but_missing) == "low"  # shown because it misses something the user preferred


def test_the_best_match_line_says_why_in_plain_words():
    line = best_match_line(result(EvidenceType.TITLE_LEXICAL, EvidenceType.CONTENT_SEMANTIC, name="kalman.txt")).plain
    assert line == "Best match: kalman.txt (its name and its contents match)"
    assert best_match_line(result(EvidenceType.CONTENT_LEXICAL, ocr=True, name="shot.png")).plain == (
        "Best match: shot.png (the text in the picture matches)")
    assert best_match_line(result(identity=IdentityTier.EXACT_FILENAME, name="a.pdf")).plain == (
        "Best match: a.pdf (its exact name matches)")
    assert "%" not in line and "score" not in line
