"""Files whose own name, or whose folder's name, holds the words of a search. Pure but for one read of the names.

Spaces, punctuation, capitals and digits must not decide whether a name matches: people type "solar panel report" for
`solarpanel14-report22.pdf` and "waterquality" for `Water Quality.docx`. The index's word search needs whole words and
knows only separators, so a name is compared here instead, from SQLite: nothing in an existing index has to be renewed,
and a file that has not been read yet is found by its name, too.

A name is cut at separators, at capitals and between letters and digits, and also kept joined. A word of the search
counts when it is a word of the name (word forms and leading zeros aside), when it and its neighbours written together
are ("per vehicle" for "pervehicle"), and less when it is only the beginning or a part of one. Rare words count more.
A folder's words count for the files in it, less than a file's own name, and only as whole words.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
import math
import re
import sqlite3
import unicodedata

from syami.domain.phrases import fold

WHOLE, START, PART = 1.0, 0.7, 0.4  # how much a word counts by how it is in the name
NAME_LIFT, FOLDER_LIFT = 1.0, 1.0  # measured on invented names and on E16 (1.0.1)
MIN_SCORE = 0.35  # less of a search than this in a name says little: long descriptions share a word with many names
FOLDER = 0.5  # a word in a folder's name against one in the file's own
_PIECES = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_A-Za-z]+")


@dataclass(frozen=True)
class _Name:
    words: frozenset[str]  # stems of the whole words
    joined: str
    starts: frozenset[int]  # where words begin and end in `joined`


@dataclass(frozen=True)
class NameMatch:
    score: float
    in_name: frozenset[str]  # the search's words (stems) found in the name, and in the names of its folders
    in_folder: frozenset[str]
    folder: str = ""  # the folder that gave `in_folder`


def pieces(name: str) -> list[str]:
    """ "WaterQuality2023_v2" -> water, quality, 2023, v, 2."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))  # accents would cut a word
    found = (fold(piece).replace(" ", "") for piece in _PIECES.findall(plain))
    return [(piece.lstrip("0") or "0") if piece.isdigit() else piece for piece in found if piece]


@lru_cache(maxsize=200_000)
def _name(text: str) -> _Name:
    from syami.application.search.confidence import _stem

    words, starts, at = pieces(text), {0}, 0
    for word in words:
        at += len(word)
        starts.add(at)
    whole = {_stem(w) for w in words}
    whole.update(_stem("".join(fold(part).split())) for part in re.split(r"[\s_\-.]+", text) if part)  # "GitHub", "iPhone"
    return _Name(frozenset(whole), "".join(words), frozenset(starts))


def _within(name: _Name, typed: str) -> float:
    """How `typed` (one word, or neighbours written together) is in the joined name."""
    best, at = 0.0, name.joined.find(typed)
    while at >= 0:
        begins, ends = at in name.starts, at + len(typed) in name.starts
        if begins and ends:
            return WHOLE
        if begins and len(typed) >= 3 and not typed.isdigit():
            best = max(best, START)
        elif len(typed) >= 5:
            best = max(best, PART)
        at = name.joined.find(typed, at + 1)
    return best


def _compare(name: _Name, words: Sequence[tuple[str, str]], runs: Sequence[tuple[str, tuple[int, ...]]]) -> list[float]:
    found = [WHOLE if stem in name.words else max(_within(name, typed), START * _within(name, stem)) for typed, stem in words]
    for typed, places in runs:
        value = _within(name, typed)
        if value >= START:
            for place in places:
                found[place] = WHOLE
    return found


def words_of(text: str) -> list[tuple[str, str]]:
    """The words of a search as typed and as stems, without the ones that say nothing about a file."""
    from syami.application.search.confidence import _STOP, _stem

    out: list[tuple[str, str]] = []
    for word in re.findall(r"[^\W_]+", fold(text)):
        word = (word.lstrip("0") or "0") if word.isdigit() else word
        if word in _STOP or (len(word) < 2 and not word.isdigit()) or (word, _stem(word)) in out:
            continue
        out.append((word, _stem(word)))
    return out


def match_names(files: Iterable[tuple[int, str, str]], text: str) -> dict[int, NameMatch]:
    """`files` (id, name, folder below the workspace's own) that hold words of `text`, each with how well."""
    words = words_of(text)
    if not words or all(w.isdigit() for w, _ in words):
        return {}
    runs = [("".join(w for w, _ in words[i:i + n - 1]) + last, tuple(range(i, i + n)))
            for n in (2, 3) for i in range(len(words) - n + 1) for last in set(words[i + n - 1])]  # "wind turbines": WindTurbine
    runs = [(typed, places) for typed, places in runs if len(typed) >= 5]
    folders: dict[str, tuple[list[float], str]] = {}
    rows: list[tuple[int, str, list[float], list[float], str]] = []
    total = 0
    seen = [0] * len(words)
    for document_id, filename, folder in files:
        total += 1
        own = _compare(_name(filename), words, runs)
        if folder not in folders:
            folders[folder] = _folder(folder, words, runs)
        above, where = folders[folder]
        if not any(own) and not any(above):
            continue
        for i, value in enumerate(own):
            seen[i] += value >= START or above[i] > 0
        rows.append((document_id, filename, own, above, where))
    rare = [math.log(1 + total / (1 + n)) for n in seen]
    whole = sum(rare) or 1.0
    out: dict[int, NameMatch] = {}
    for document_id, filename, own, above, where in rows:
        score = sum(weight * max(value, FOLDER * other) for weight, value, other in zip(rare, own, above)) / whole
        if score < MIN_SCORE:
            continue
        used = sum(value >= START for value in own) / max(len(_name(filename).words), 1)
        out[document_id] = NameMatch(score + 0.1 * min(used, 1.0), frozenset(s for (_, s), v in zip(words, own) if v >= START),
                                     frozenset(s for (_, s), v in zip(words, above) if v), where)
    return out


def lift(match: NameMatch | None, said: set[str]) -> float:
    """An extra vote, as a share of a first place in one channel, for a file whose name (or whose folder's name) says
    everything that was asked for. One word in common is not that (D-139): then the usual channels decide."""
    if match is None or not said:
        return 0.0
    return NAME_LIFT if said <= match.in_name else FOLDER_LIFT if said <= match.in_name | match.in_folder else 0.0


def _folder(folder: str, words: Sequence[tuple[str, str]], runs: Sequence[tuple[str, tuple[int, ...]]]) -> tuple[list[float], str]:
    best, where = [0.0] * len(words), ""
    for part in re.split(r"[\\/]+", folder):
        found = [v if v == WHOLE else 0.0 for v in _compare(_name(part), words, runs)] if part else []
        if sum(found) > sum(best):
            best, where = found, part
    return best, where


def file_names(connection: sqlite3.Connection) -> list[tuple[int, str, str]]:
    """Every file's id, name and folder below its workspace's folder, for `match_names`."""
    roots = sorted((r["path"].rstrip("\\/") for r in connection.execute("SELECT path FROM scan_scopes")), key=len, reverse=True)
    folders: dict[str, str] = {}
    out = []
    for row in connection.execute("SELECT id, filename, path FROM documents WHERE deleted_at IS NULL"):
        folder = row["path"][:-len(row["filename"])] if len(row["filename"]) < len(row["path"]) else ""
        if folder not in folders:
            low = folder.lower()
            root = next((r for r in roots if low.startswith(r.lower() + "\\") or low.startswith(r.lower() + "/")), None)
            folders[folder] = folder[len(root):] if root is not None else ""
        out.append((row["id"], row["filename"], folders[folder]))
    return out


__all__ = ["NameMatch", "file_names", "match_names", "pieces", "words_of"]
