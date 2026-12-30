"""Which files a plan (/plan) is about: a clue in the user's own words, narrowed by filters. It finds and changes nothing, makes
no list in the conversation and asks nothing back: what is certain comes first, what is less certain apart from it.

Typos are read as the word they stand for when the words as typed find nothing certain, from the names in this workspace and the
names of file types; what was read is said (`read_as`). No language model."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
import os
import re
import time
from typing import Any

from syami.application.overview import group_of
from syami.application.programs import Programs
from syami.application.search.planning.vocabulary import SUBJECT_TOO, spelled_out, type_family
from syami.domain.phrases import fold
from syami.domain.search import ResponseState

CLOSEST = 3  # with nothing certain, so few of the closest files
LESS_CERTAIN = 5
# How far a file's meaning may be from the clue (squared distance of the embeddings, 0 to 4) to be worth a look: beside certain
# files, and with none. In a small mixed workspace related files were at 1.3 to 1.45 and unrelated ones from 1.5 up (2026-12-30).
NEAR, NEAREST = 1.45, 1.6
RECENT_DAYS = 7
DAYS = {"day": 1, "week": 7, "month": 30.44, "year": 365.25}
BYTES = {"KB": 1024, "MB": 1024**2, "GB": 1024**3}
_ALL = re.compile(r"(?:all|every|any)?\s*(?:of\s+)?(?:(?:the|my|these)\s+)?(?:files?|everything|all|items?|stuff)", re.I)
_DOCUMENTS = re.compile(r"(?:all\s+)?(?:(?:the|my|these)\s+)?documents?", re.I)
_RECENT = re.compile(r"(?:(?:all|the|my)\s+)*(?:(?:most\s+)?recent|latest|newest)\s+(?P<rest>.+)", re.I)
_FILE_WORDS = ("files", "file", "photos", "pictures", "images", "documents", "videos", "presentations", "slides", "spreadsheets", "notes", "screenshots",
               "word", "excel", "powerpoint", "music", "songs", "pdfs", "text", *sorted(w for w in SUBJECT_TOO if len(w) > 2))
DOCUMENT_GROUPS = frozenset({"pdf", "word", "slides", "spreadsheet", "markdown", "text"})
_SMALL = frozenset("a an the of for from in on at to and or with my our your all any every about are is was that this these those i me it its by as not".split())


@dataclass(frozen=True)
class Known:
    """A file as the index has it."""
    id: int
    path: str
    size: int
    modified: float

    @property
    def name(self) -> str:
        return os.path.basename(self.path)


@dataclass(frozen=True)
class Chosen:
    sure: tuple[Known, ...] = ()
    less: tuple[Known, ...] = ()
    asked: bool = True  # False: neither a clue nor a filter says anything yet
    read_as: str = ""  # the clue as it was read, when a typo was in the way
    in_programs: int = 0  # files that fit but belong to a program, so they are left alone
    whole: bool = False  # the clue names a kind of file, or all files, and `sure` is every one of them
    relax: tuple[int, int] | None = None  # nothing is left: (the filter to remove, the files there would be then)


def passes(filters: Sequence[Mapping[str, Any]], now: float) -> list[Callable[[Known], bool]]:
    """A test for each filter; one that is not filled in yet lets everything through."""
    return [_test(f, now) for f in filters]


def _test(f: Mapping[str, Any], now: float) -> Callable[[Known], bool]:
    kind, value = f.get("t"), f.get("v")
    try:
        number = float(f.get("k") or 0)
    except (TypeError, ValueError):
        number = 0.0
    if kind == "date" and number > 0 and f.get("u") in DAYS:
        since = now - number * DAYS[f["u"]] * 86400
        return (lambda x: x.modified < since) if f.get("op") == "older" else (lambda x: x.modified >= since)
    if kind == "size" and number > 0 and f.get("u") in BYTES:
        limit = number * BYTES[f["u"]]
        return (lambda x: x.size < limit) if f.get("op") == "under" else (lambda x: x.size > limit)
    if kind == "folder" and value:
        inside = os.path.normcase(str(value)).rstrip("\\/") + os.sep
        return lambda x: os.path.normcase(x.path).startswith(inside)
    if kind == "type" and value:
        wanted = frozenset(str(value).lower().split())
        return lambda x: (os.path.splitext(x.path)[1].lower() or ".") in wanted
    if kind == "name" and fold(str(value or "")):
        word = fold(str(value))
        return lambda x: word not in fold(x.name)
    return lambda x: True


def choose(clue: str, filters: Sequence[Mapping[str, Any]], files: Sequence[Known], roots: Sequence[str], searcher: Callable[[Iterable[int] | None], Any],
           in_folder: Callable[[str], str]) -> Chosen:
    """`searcher(ids)`: the search over the workspace, or only over these files; `in_folder(clue)`: "PDFs in Study" with Study
    read as the folder."""
    tests, clue = passes(filters, time.time()), " ".join(clue.split())
    if not clue and not filters:
        return Chosen(asked=False)
    fits = [f for f in files if all(test(f) for test in tests)]
    found = _find(clue, fits, len(fits) < len(files), roots, searcher, in_folder)
    if not found.sure and filters and files and ((whole := _find(clue, files, False, roots, searcher, in_folder)).sure or not found.less):
        found, base = Chosen(read_as=whole.read_as), whole.sure or whole.less  # what the words mean is there, only not with these filters
        without = [(sum(all(test(f) for j, test in enumerate(tests) if j != i) for f in base), i) for i in range(len(tests))]
        if base and (best := max(without, key=lambda x: (x[0], -x[1])))[0]:
            found = replace(found, relax=(best[1], best[0]))
        elif base:
            found = replace(found, relax=(-1, 0))
    return found


def _find(clue: str, files: Sequence[Known], narrowed: bool, roots: Sequence[str], searcher: Callable[[Iterable[int] | None], Any],
          in_folder: Callable[[str], str]) -> Chosen:
    by_name = lambda f: (fold(f.name), f.path)  # noqa: E731
    if not files:
        return Chosen()
    if not clue or _ALL.fullmatch(clue):
        return _outside_programs(Chosen(tuple(sorted(files, key=by_name)), whole=True), roots)
    if _DOCUMENTS.fullmatch(clue):  # what people write and read, not every file
        return _outside_programs(Chosen(tuple(sorted((f for f in files if group_of(os.path.splitext(f.path)[1].lower()) in DOCUMENT_GROUPS), key=by_name)), whole=True), roots)
    if recent := _RECENT.fullmatch(clue):
        of_kind = _find(recent["rest"], files, narrowed, roots, searcher, in_folder)
        if of_kind.whole:  # "recent photos", not "latest resume"
            since, newest = time.time() - RECENT_DAYS * 86400, sorted(of_kind.sure, key=lambda f: -f.modified)
            sure = tuple(f for f in newest if f.modified >= since)
            return replace(of_kind, sure=sure, less=() if sure else tuple(newest[:CLOSEST]),
                           read_as=f"{of_kind.read_as or recent['rest']} changed in the last {RECENT_DAYS} days")
    known, search = {f.id: f for f in files}, searcher(known_ids(files) if narrowed else None)

    def look(text: str) -> tuple[list[Known], list[Known], bool]:
        """(certain, less certain, whether the words name a kind of file and all of that kind are here)"""
        from syami.application.session.coordinator import confident_first, match_count

        text = in_folder(text)
        plain = spelled_out(text)
        if search.asks_for_complete_set(plain) and not isinstance(listed := search.complete(plain), str) and listed.results:
            sure = [known[r.document_id] for r in listed.results if r.document_id in known]
            about = " ".join(w for w in re.findall(r"[^\s,]+", text.lower()) if w not in ("files", "file", "documents", "the", "my", "all", "and"))
            others = look(about)[:2] if about in SUBJECT_TOO else ([], [])  # "java files": also a note about Java, to tick
            return sure, [f for f in others[0] if f not in sure], True
        response = search.search(text)
        if response.state is ResponseState.CLARIFICATION_REQUIRED:
            response = search.search(text, broader=True)  # nobody is asked here
        response = confident_first(response)
        cut = match_count(response)
        near = [r for r in response.results[cut:] if any("bm25" in name for name in r.channel_scores)
                or min((v for name, v in r.channel_scores.items() if "vector" in name), default=9.0) < (NEAR if cut else NEAREST)]
        sure, less = ([known[r.document_id] for r in part if r.document_id in known] for part in (response.results[:cut], near))
        if not sure:  # a word that is only in the names: "notes"
            words = [w for w in fold(text).split() if w not in _SMALL]
            sure = [f for f in files if words and all(w in _words_of(f) for w in words)]
            less = [f for f in less if f not in sure]
        return sure, less, False

    sure, less, whole = look(clue)
    read = ""
    if not whole and (other := corrected(clue, lambda: _names(files), kinds=True)) and other != clue and not _ALL.fullmatch(other):
        again = look(other)
        if again[2]:  # "jva files"
            sure, less, whole, read = *again, other
    if not sure and (other := corrected(clue, lambda: _names(files))) and other != clue:
        again = look(other)
        if again[0]:
            sure, less, read = again[0], again[1], other
    kind = type_family(last) if not whole and (last := (read or clue).split()[-1].lower()) not in SUBJECT_TOO and " " in clue else None
    if kind and any(typed := [os.path.splitext(f.path)[1].lower() in kind for f in sure]):  # "goa photos": a text about Goa is only less certain
        sure, less = [f for f, fits in zip(sure, typed) if fits], [f for f, fits in zip(sure, typed) if not fits] + less
    return _outside_programs(Chosen(tuple(sure), tuple(less[:LESS_CERTAIN if sure else CLOSEST]), read_as=read, whole=whole), roots)


def known_ids(files: Iterable[Known]) -> frozenset[int]:
    return frozenset(f.id for f in files)


def _outside_programs(found: Chosen, roots: Sequence[str]) -> Chosen:
    """Without the files of programs: taking them out can break the program. And without those that are gone since; of a very long
    list that is only looked at when the plan is made."""
    programs = Programs(roots)
    parts, left = [], 0
    look = len(found.sure) <= 3000
    for part in (found.sure, found.less):
        good = [f for f in part if programs.folder_of(f.path) is None]
        left += len(part) - len(good) if part is found.sure else 0
        parts.append(tuple(f for f in good if not look or os.path.isfile(f.path)))
    return replace(found, sure=parts[0], less=parts[1], in_programs=left)


# --- typos ----------------------------------------------------------------------------------------------------------

def _words_of(f: Known) -> list[str]:
    return fold(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", f.name)).split() + fold(f.name).split() + fold(os.path.basename(os.path.dirname(f.path))).split()


def _names(files: Iterable[Known]) -> Counter:
    return Counter(word for f in files for word in set(_words_of(f)))


def corrected(clue: str, names: Callable[[], Mapping[str, int]], kinds: bool = False) -> str:
    """The clue with each unknown word as the known one closest to it: of the file types (`kinds`), or of the names of the files.
    A word that is a name here, or a type, stays."""
    here = names()
    pool = {word: len(_FILE_WORDS) - n for n, word in enumerate(_FILE_WORDS)} if kinds else {**here, **{word: max(here.get(word, 0), 1) for word in _FILE_WORDS}}

    def one(match: re.Match[str]) -> str:
        said = match[0]
        word = fold(said)
        if len(word) < 3 or " " in word or word in _SMALL or word in pool or word in here or type_family(word) or any(c.isdigit() for c in word):
            return said
        far = 1 if len(word) < 8 else 2
        near = [(d, -count, name) for name, count in pool.items() if abs(len(name) - len(word)) <= far and len(name) > 2
                and (name[0] == word[0] or name[:2] == word[1::-1]) and (d := distance(word, name, far)) <= far]
        return min(near)[2] if near else said
    return re.sub(r"[^\W_]+", one, clue)


def distance(a: str, b: str, most: int = 2) -> int:
    """How many letters are missing, too many, wrong or swapped with their neighbour; more than `most` is only "more"."""
    before, row = [], list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, before, row = before, row, [i]
        for j, y in enumerate(b, 1):
            row.append(min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (x != y)))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                row[j] = min(row[j], last[j - 2] + 1)
        if min(row) > most:
            return most + 1
    return row[-1]
