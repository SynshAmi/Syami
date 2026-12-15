"""Result-set references (ASSISTANT_TASKS_MODELS §5.1–§5.2; D-064, D-077).

Deterministic parsing and resolution of references to result items: "3", "R2.3", "1-3", "1, 4 and 7",
"the second one", "the first three from R1", "all of them", "the last two in the previous search".

Rules:
- No handle named → the **latest** result set.
- "the last/latest search" → the latest set. "the previous/earlier search" → the latest set only when it is
  the only one; with two or more it is **ambiguous** and asked about (never guessed).
- A handle no longer kept (Syami keeps the last 20) or never shown is reported, never substituted.
- "all"/"them"/"these" acts on a whole set only when the set is `complete`. A `ranked` set (a search, best
  matches first) is never treated as every matching file: the user picks items by number.
- Every resolved item is a document id; the session re-reads its current path from SQLite.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
             "ninth": 9, "tenth": 10, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6, "7th": 7, "8th": 8,
             "9th": 9, "10th": 10}
_COUNTS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
           "ten": 10}
_HANDLE_DOT = re.compile(r"\br(\d+)\.(\d+)(?:\s*(?:-|to|through|–)\s*(\d+))?\b", re.I)
_HANDLE = re.compile(r"\br(\d+)\b", re.I)
_SET_WORDS = r"(?:search(?:es)?|results?|list|set)"
_LATEST = re.compile(rf"\b(?:from|in|of)?\s*(?:the\s+)?(?:last|latest|most recent|current|these|those|that|this)\s+{_SET_WORDS}\b", re.I)
_PREVIOUS = re.compile(rf"\b(?:from|in|of)?\s*(?:the\s+)?(?:previous|earlier|prior|other)\s+{_SET_WORDS}\b", re.I)
_ALL = re.compile(r"\b(?:all(?:\s+of\s+(?:them|these|those))?|them|these|those|everything|every one|each of them|both)\b", re.I)
_RANGE = re.compile(r"\b(\d+)\s*(?:-|–|to|through|till|until)\s*(\d+)\b", re.I)
_FIRST_N = re.compile(r"\b(first|top|last)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b", re.I)
_LAST_ONE = re.compile(r"\b(?:the\s+)?last\s+(?:one|result|item|file)\b", re.I)
_NOISE = re.compile(r"\b(?:the|result|results|item|items|file|files|document|documents|one|ones|number|numbers|no|"
                    r"and|aur|or|plus|also|from|in|of|please|pls|#)\b|[,.;&#]", re.I)  # aur: Hindi "and" (D-123)


@dataclass(frozen=True)
class SelectionPhrase:
    """What the user referred to, before resolution against the session's result sets."""
    handle: str | None  # "R2"; "latest"; "previous"; None (the latest is implied)
    numbers: tuple[int, ...] = ()  # 1-based positions
    first: int = 0  # "the first N"
    last: int = 0  # "the last N"
    all_items: bool = False
    kind: str | None = None  # a type word naming the items ("all these PDFs"): checked against them, never a filter


@dataclass(frozen=True)
class ReferenceProblem:
    code: str  # no_results | no_handle | stale_handle | ambiguous_set | out_of_range | ranked_all | no_items | not_one
    message: str


_NUMBER_WORDS = {word: number for number, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
    "eighteen nineteen twenty".split(), start=1)}
_NOUN_NUMBER_WORD = re.compile(r"\b(file|result|item|number|document|doc|no\.?)\s+(" + "|".join(_NUMBER_WORDS) + r")\b",
                               re.I)


def _number_words(text: str) -> str:
    """"file one" -> "file 1", "item two" -> "item 2", and a lone number word -> its digits (D-129). A number word
    elsewhere is left alone: "the first one" still means the first."""
    stripped = text.strip()
    if stripped.lower() in _NUMBER_WORDS:
        return str(_NUMBER_WORDS[stripped.lower()])
    return _NOUN_NUMBER_WORD.sub(lambda m: f"{m.group(1)} {_NUMBER_WORDS[m.group(2).lower()]}", text)


def parse_selection(text: str) -> SelectionPhrase | None:
    """A reference phrase, or None if `text` is not (only) a reference. Never guesses: anything left over
    that is not a reference word makes it None."""
    rest = f" {_number_words(text).strip()} "
    handle: str | None = None
    numbers: list[int] = []
    if match := _HANDLE_DOT.search(rest):
        handle = f"R{int(match.group(1))}"
        start, end = int(match.group(2)), int(match.group(3) or match.group(2))
        if end < start or end - start > 500:
            return None
        numbers += range(start, end + 1)
        rest = rest[:match.start()] + " " + rest[match.end():]
    if handle is None and (match := _HANDLE.search(rest)):
        handle = f"R{int(match.group(1))}"
        rest = rest[:match.start()] + " " + rest[match.end():]
    for pattern, name in ((_PREVIOUS, "previous"), (_LATEST, "latest")):
        if match := pattern.search(rest):
            if handle is not None:
                return None  # two set references: not a single, clear reference
            handle = name
            rest = rest[:match.start()] + " " + rest[match.end():]
    first = last = 0
    all_items = False
    if match := _FIRST_N.search(rest):
        count = int(match.group(2)) if match.group(2).isdigit() else _COUNTS[match.group(2).lower()]
        if match.group(1).lower() == "last":
            last = count
        else:
            first = count
        rest = rest[:match.start()] + " " + rest[match.end():]
    if match := _LAST_ONE.search(rest):
        last = 1
        rest = rest[:match.start()] + " " + rest[match.end():]
    while match := _RANGE.search(rest):
        start, end = int(match.group(1)), int(match.group(2))
        if end < start or end - start > 500:
            return None
        numbers += range(start, end + 1)
        rest = rest[:match.start()] + " " + rest[match.end():]
    for word, value in _ORDINALS.items():
        pattern = re.compile(rf"\b{re.escape(word)}\b", re.I)
        if pattern.search(rest):
            numbers.append(value)
            rest = pattern.sub(" ", rest)
    for token in re.findall(r"\b\d+\b", rest):
        numbers.append(int(token))
    rest = re.sub(r"\b\d+\b", " ", rest)
    while match := _ALL.search(rest):  # "all these", "all of them": every all-word is consumed
        all_items = True
        rest = rest[:match.start()] + " " + rest[match.end():]
    kind = None
    leftover = _NOISE.sub(" ", rest).split()
    if len(leftover) == 1:
        from syami.application.search.planning.vocabulary import type_family

        if type_family(leftover[0]) is not None:  # "all these PDFs": the items are said to be PDFs (checked)
            kind, leftover = leftover[0], []
    if leftover:
        return None  # words that are not part of a reference
    if not (numbers or first or last or all_items):
        return None
    if all_items and (numbers or first or last):
        all_items = False  # "all of 1-3": the explicit numbers decide
    unique = tuple(dict.fromkeys(numbers))
    return SelectionPhrase(handle, unique, first, last, all_items, kind)


def resolve(phrase: SelectionPhrase, sets: list, issued: int) -> tuple[Any, tuple[int, ...]] | ReferenceProblem:
    """(the result set, the 1-based positions) or a problem. `sets` are the kept result sets, oldest first;
    `issued` is the number of handles shown so far this session."""
    if not sets:
        return ReferenceProblem("no_results", "There are no results to refer to yet. Search for something first.")
    if phrase.handle in (None, "latest"):
        target = sets[-1]
    elif phrase.handle == "previous":
        if len(sets) == 1:
            target = sets[-1]
        else:
            latest, before = sets[-1], sets[-2]
            return ReferenceProblem(
                "ambiguous_set",
                f"Which results do you mean: {latest.handle} (the latest, \"{latest.search_text}\") or "
                f"{before.handle} (\"{before.search_text}\")? Name it, e.g. \"from {latest.handle}\".")
    else:
        target = next((s for s in sets if s.handle.lower() == phrase.handle.lower()), None)
        if target is None:
            number = int(phrase.handle[1:])
            if 1 <= number <= issued:
                return ReferenceProblem("stale_handle", f"{phrase.handle} is no longer kept (Syami keeps the last 20 "
                                                        "result sets this session). Search again.")
            return ReferenceProblem("no_handle", f"There is no {phrase.handle} in this session.")
    count = len(target.items)
    if count == 0:
        return ReferenceProblem("no_items", f"{target.handle} has no results to pick from.")
    if phrase.all_items:
        if target.kind != "complete":
            return ReferenceProblem(
                "ranked_all",
                f"{target.handle} is a search ranked by relevance, not a complete list of matching files, so Syami "
                f"won't act on \"all\" of it. Pick items by number (e.g. 1-{min(count, 5)}), or ask for a complete "
                "list with /list (e.g. /list pdf files in Downloads).")
        return _kind_checked(phrase, target, tuple(range(1, count + 1)))
    numbers = list(phrase.numbers)
    if phrase.first:
        numbers += range(1, phrase.first + 1)
    if phrase.last:
        numbers += range(count - phrase.last + 1, count + 1)
    bad = [n for n in numbers if not 1 <= n <= count]
    if bad or (phrase.first and phrase.first > count) or (phrase.last and phrase.last > count):
        return ReferenceProblem("out_of_range", f"{target.handle} has {count} result{'s' if count != 1 else ''}; "
                                                f"pick numbers from 1 to {count}.")
    return _kind_checked(phrase, target, tuple(dict.fromkeys(numbers)))


def _kind_checked(phrase: SelectionPhrase, target: Any, positions: tuple[int, ...]):
    """A type word in the reference ("all these PDFs") must be true of every item it picks; it never filters
    them silently. If one is not, the user is asked to filter first."""
    if phrase.kind is None:
        return target, positions
    import os

    from syami.application.search.planning.vocabulary import type_family

    family = type_family(phrase.kind) or frozenset()
    for number in positions:
        document = target.items[number - 1].document
        if document is None or os.path.splitext(document.path)[1].lower() not in family:
            return ReferenceProblem(
                "kind_mismatch",
                f"Not everything picked in {target.handle} is {phrase.kind}. To act only on those, filter first "
                f"(only the {phrase.kind} in {target.handle}), then use the new list.")
    return target, positions
