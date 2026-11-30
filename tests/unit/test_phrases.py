"""Quoted-phrase verification (D-007): folded case, accents and punctuation; whole words; no stemming."""
import pytest

from syami.domain.phrases import contains_phrase, fold


@pytest.mark.parametrize("text, phrase", [
    ("The Crimson Bridge principle holds.", "crimson bridge principle"),
    ("THE CRIMSON-BRIDGE, principle", "crimson bridge principle"),
    ("Notes on the café naïve approach", "cafe naive approach"),
    ("Résumé TIPS 2026 edition", "resume tips 2026"),
    ("Résumé TIPS", "résumé tips"),
    ("Straße und Ørsted", "strasse und orsted"),
    ("I don't panic", "don't panic"),
    ("I don't panic", "don t panic"),
    ("send an e-mail today", "e mail"),
    ("the snake_case_name variable", "snake case name"),
    ("line one ends here\nand the next line", "here and the"),
    ("यह हिंदी वाक्य है", "हिंदी वाक्य"),
    ("version 2.0 release", "2 0 release"),
])
def test_matches(text, phrase):
    assert contains_phrase(text, phrase)


@pytest.mark.parametrize("text, phrase", [
    ("Running bridges were built", "run bridge"),  # no stemming
    ("the category of cats", "cat"),  # whole words only
    ("concatenate strings", "cat"),
    ("bridge crimson principle", "crimson bridge"),  # order matters
    ("crimson and bridge", "crimson bridge"),  # consecutive words only
])
def test_rejections(text, phrase):
    assert not contains_phrase(text, phrase)


def test_empty_phrase_is_refused():
    for phrase in ("", "  ", "!!"):
        with pytest.raises(ValueError):
            contains_phrase("anything", phrase)


def test_fold_is_stable():
    assert fold("  Héllo,   WORLD!! ") == "hello world"
    assert fold(fold("Crème Brûlée")) == fold("Crème Brûlée") == "creme brulee"
