"""The file this process is preparing for search right now, and which step it is in (D-122).

A large file can take a minute: its text is taken out in the extraction child, then its passages are embedded in
slices. Counts in `/status` do not move meanwhile, so `/status` names the file and the step once it has taken
longer than LONG_READ_SECONDS. Only the step is known, never how far through it the work is: no percentage is
shown. One file at a time per process is prepared; files whose text takes long are set aside meanwhile (worker.py).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import os
import threading
import time

LONG_READ_SECONDS = 10.0


@dataclass(frozen=True)
class Reading:
    filename: str
    size: int
    step: str                   # "checking" (hashing) | "extracting" | "chunking" | "embedding"
    started_at: float           # when this file's preparation began
    passages: int | None = None  # embedding: how many passages are being embedded
    document_id: int | None = None


_lock = threading.Lock()
_current: Reading | None = None
_aside: dict[int, Reading] = {}  # slow files whose text is still being read while others go on
_for_last: dict[int, str] = {}   # long files that wait until the others are done: document id -> name
_skipped: set[int] = set()       # files the user chose not to wait for


def begin(path: str, size: int | None, document_id: int | None = None) -> None:
    """`document_id`'s turn. A file its text was already waited for (`waiting_for`) keeps the time it has taken so far."""
    global _current
    with _lock:
        waited = _current is not None and document_id is not None and _current.document_id == document_id
        since = _current.started_at if waited and _current is not None else time.time()
        _current = Reading(os.path.basename(path), int(size or 0), "checking", since, document_id=document_id)


def waiting_for(document_id: int, path: str, size: int | None, started_at: float) -> None:
    """Nothing else can be prepared until this file's text is there."""
    global _current
    with _lock:
        _current = Reading(os.path.basename(path), int(size or 0), "extracting", started_at, document_id=document_id)


def step(name: str, passages: int | None = None) -> None:
    global _current
    with _lock:
        if _current is not None:
            _current = replace(_current, step=name, passages=passages)


def end() -> None:
    global _current
    with _lock:
        _current = None


def current() -> Reading | None:
    with _lock:
        return _current


def long_reading(now: float | None = None) -> Reading | None:
    """The file being prepared, if it has taken at least LONG_READ_SECONDS so far."""
    reading = current()
    if reading is None or (now if now is not None else time.time()) - reading.started_at < LONG_READ_SECONDS:
        return None
    return reading


def set_aside(document_id: int, path: str, size: int | None, started_at: float) -> None:
    with _lock:
        _aside[document_id] = Reading(os.path.basename(path), int(size or 0), "extracting", started_at, document_id=document_id)


def back(document_id: int) -> None:
    with _lock:
        _aside.pop(document_id, None)


def keep_for_last(document_id: int, path: str) -> None:
    with _lock:
        _for_last[document_id] = os.path.basename(path)


def its_turn(document_id: int) -> None:
    with _lock:
        _for_last.pop(document_id, None)


def kept_for_last() -> dict[int, str]:
    with _lock:
        return dict(_for_last)


def skip(document_id: int, on: bool = True) -> None:
    """The user doesn't want to wait for this file: it is found by its name only."""
    with _lock:
        (_skipped.add if on else _skipped.discard)(document_id)


def skipped(document_id: int) -> bool:
    return document_id in _skipped


def slow_files(now: float | None = None) -> list[Reading]:
    """Every file that has taken LONG_READ_SECONDS so far, the one being prepared first."""
    with _lock:
        found = [_current] if _current is not None else []
        found += [r for i, r in _aside.items() if _current is None or i != _current.document_id]
        found = [r for r in found if r.document_id not in _skipped]
    now = time.time() if now is None else now
    return [r for r in found if now - r.started_at >= LONG_READ_SECONDS]
