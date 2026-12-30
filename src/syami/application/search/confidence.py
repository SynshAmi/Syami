"""How strongly a ranked result is supported by evidence (D-131). Pure: no I/O.

Every topical search returns its nearest neighbours: a dense channel always has a nearest file, however unrelated,
so before D-131 every file of a small workspace came back for any line ("good work" found 22 of 22) and every
semantic neighbour counted as a "name" or "content" match. A result is now **confident** only on evidence:

- an exact name, path or identifier, or a verified quoted phrase;
- enough of the query's own words in the result's stored text or its name (`coverage`);
- or a content passage close enough in meaning (`content_cos`, cosine similarity of the best chunk).

The thresholds are measured, not chosen to look right: eval/d131/calibrate.py on the E16 development split and
development negative queries (results.md D-131). Weaker results are shown after the confident ones, labelled as weaker,
and a search with none says so. Among the confident ones, a file that only shares some words comes last (D-139).
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
import math
import re
from typing import Any

from syami.domain.phrases import fold
from syami.domain.search import EvidenceType, IdentityTier, RetrievalChannel

# Calibrated on development data (D-131; eval/d131/calibrate.py). See results.md D-131 for the grid.
MIN_COVERAGE = 0.5  # share of the query's words found in the result's text or name
MIN_CONTENT_COS = 0.40  # best passage's cosine similarity to the query (all-MiniLM-L6-v2)
STRONG_CONTENT_COS = 0.50  # a passage this close in meaning counts like the words themselves

_STOP = frozenset("""a an the and or of to in on for with about at by from into as is are was were be been it its this that
these those my our your their me i we you he she they them file files document documents doc docs notes note one
ones some any all every find show search look get""".split())
_SUFFIXES = ("ations", "ation", "ings", "ing", "ions", "ion", "ers", "er", "ed", "es", "s", "ly")


_SEPARATORS = re.compile(r"[_\-.]+")


@lru_cache(maxsize=256)
def _word_start(stem: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(stem))


def _folded(text: str) -> str:
    return text.lower().replace("_", " ") if text.isascii() else fold(text)  # fold is several times slower


def _stem(word: str) -> str:
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[:-len(suffix)]
    return word[:-1] if word.endswith("e") and len(word) >= 5 else word  # "resume" and "resumes" are one word


def query_terms(plan: Any) -> list[str]:
    """The query's own topic words (stems), stop words left out; quoted phrases' words included."""
    text = " ".join([plan.topic.lexical_text, *(q.text for q in plan.quoted_phrases)])
    seen: list[str] = []
    for word in re.findall(r"[a-z0-9]+", fold(text)):
        if len(word) < 2 or word in _STOP:
            continue
        stem = _stem(word)
        if stem not in seen:
            seen.append(stem)
    return seen


def _cos(distance: float | None) -> float:
    """Cosine similarity from LanceDB's squared L2 distance between unit vectors (d = 2 - 2 cos)."""
    return 0.0 if distance is None else 1.0 - float(distance) / 2.0


def evidence_features(result: Any, terms: list[str], named: Any = None) -> dict:
    """What supports one result: identity, phrase, the share of the query's words in its stored text or name, its
    closest passage's and its name's cosine similarity, and which channels found it. `named`: its NameMatch, if any."""
    scores = result.channel_scores or {}
    name = _folded(_SEPARATORS.sub(" ", result.document.filename)) if result.document is not None else ""
    texts = {p.text for p in result.passages if p.text}  # both content channels often give the same chunk
    haystack = " ".join([*(_folded(t) for t in texts), name])
    patterns = [_word_start(t) for t in terms]
    own, above = (named.in_name, named.in_folder) if named is not None else (frozenset(), frozenset())
    in_name = [t for t, p in zip(terms, patterns) if t in own or p.search(name)]
    found = [t for t, p in zip(terms, patterns) if t in in_name or t in above or p.search(haystack)]
    return {
        "found": tuple(found),
        "identity": result.identity_tier not in (None, IdentityTier.NONE),
        "phrase": any(e.evidence_type is EvidenceType.QUOTE_MATCH for e in result.evidence),
        "coverage": round(len(found) / len(terms), 3) if terms else 0.0,
        "name_coverage": round(len(in_name) / len(terms), 3) if terms else 0.0,
        "folder_coverage": round(sum(t in above for t in terms) / len(terms), 3) if terms else 0.0,
        "terms": len(terms),
        "content_cos": round(_cos(scores.get(RetrievalChannel.CONTENT_VECTOR.value)), 4)
        if RetrievalChannel.CONTENT_VECTOR.value in scores else 0.0,
        "title_cos": round(_cos(scores.get(RetrievalChannel.TITLE_VECTOR.value)), 4)
        if RetrievalChannel.TITLE_VECTOR.value in scores else 0.0,
        "content_bm25": RetrievalChannel.CONTENT_BM25.value in scores,
        "title_bm25": RetrievalChannel.TITLE_BM25.value in scores,
    }


@dataclass(frozen=True)
class Strength:
    confident: bool
    label: str  # "strong" | "good" | "weak"
    why: tuple[str, ...]  # plain words: "its exact name", "all your words in its text", "close in meaning"
    words_only: bool = False  # a "good" result that shares words with the query but has no passage close in meaning
    found: tuple[str, ...] = ()  # the query's words (stems) it has


def assess(result: Any, terms: list[str], named: Any = None) -> Strength:
    """The evidence strength of one ranked result (D-131)."""
    f = evidence_features(result, terms, named)
    why: list[str] = []
    if f["identity"]:
        return Strength(True, "strong", ("its exact name",), found=f["found"])
    if f["phrase"]:
        return Strength(True, "strong", ("the exact phrase",), found=f["found"])
    if f["coverage"] >= 1.0 and f["terms"]:
        why.append("all your words" if f["terms"] > 1 else "your word")
    elif f["coverage"] >= MIN_COVERAGE:
        why.append("most of your words")
    if f["name_coverage"] >= MIN_COVERAGE:
        why.append("in its name" if not why else "including its name")
    if f["folder_coverage"] >= MIN_COVERAGE:
        why.append(f"in the folder {named.folder}")
    if f["content_cos"] >= MIN_CONTENT_COS:
        why.append("a passage close in meaning")
    lexical = f["coverage"] >= MIN_COVERAGE
    semantic = f["content_cos"] >= MIN_CONTENT_COS
    if not (lexical or semantic):
        return Strength(False, "weak", tuple(why) or ("only loosely related",), found=f["found"])
    strong = (f["coverage"] >= 1.0 and (semantic or f["name_coverage"] >= MIN_COVERAGE or f["folder_coverage"] >= 1.0)) or \
        f["content_cos"] >= STRONG_CONTENT_COS
    return Strength(True, "strong" if strong else "good", tuple(why), words_only=not strong and not semantic, found=f["found"])


def only_common_words(strengths: Sequence[Strength], terms: Sequence[str]) -> set[int]:
    """The places in `strengths` of results that have only the ordinary words of the query, while another result has all
    of its words. "jee mains" is about "jee": half of it is no match when that half is "main", which many files have.
    A word counts by how few of the results have it (2026-12-30)."""
    if len(terms) < 2 or not any(len(s.found) == len(terms) for s in strengths):
        return set()
    weight = {t: math.log(1 + len(strengths) / (1 + sum(t in s.found for s in strengths))) for t in terms}
    enough = MIN_COVERAGE * sum(weight.values())
    return {i for i, s in enumerate(strengths) if s.words_only and sum(weight[t] for t in s.found) < enough}
