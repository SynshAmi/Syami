"""Quoted-phrase verification (D-007): the authority on whether a text contains a phrase.

The full-text index only proposes candidates. A candidate counts only if its stored text contains
the phrase's words consecutively after folding both sides the same way:
- case folded;
- accents folded ("café" = "cafe"), as the index folds them;
- every character that is not a letter, digit or combining mark separates words, so punctuation
  never matters ("don't" = "don t", "e-mail" = "e mail", "snake_case" = "snake case");
- no stemming: "run bridge" does not match "running bridges", and "cat" does not match "cats".
"""
from functools import lru_cache
import unicodedata

# Letters that have no Unicode decomposition but that the index's ASCII folding maps anyway.
_SPECIAL = {"ß": "ss", "æ": "ae", "œ": "oe", "ø": "o", "đ": "d", "ð": "d", "ł": "l", "þ": "th", "ı": "i"}


@lru_cache(maxsize=4096)
def _fold_char(char: str) -> str:
    if char in _SPECIAL:
        return _SPECIAL[char]
    decomposed = unicodedata.normalize("NFKD", char)
    base = "".join(c for c in decomposed if not unicodedata.combining(c))
    # Only Latin letters with an ASCII base are folded; other scripts keep their marks.
    return base if base and base.isascii() else char


def _is_word_char(char: str) -> bool:
    return unicodedata.category(char)[0] in "LNM"


def fold(text: str) -> str:
    """Words of `text`, folded and joined by single spaces."""
    folded = "".join(_fold_char(c) for c in text.lower())
    return " ".join("".join(c if _is_word_char(c) else " " for c in folded).split())


def contains_phrase(text: str, phrase: str) -> bool:
    """True when `text` contains the phrase's words consecutively (whole words, folded, no stemming)."""
    words = fold(phrase)
    if not words:
        raise ValueError("a quoted phrase needs at least one word")
    return f" {words} " in f" {fold(text)} "
