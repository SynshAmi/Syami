"""The file this process is preparing for search right now, and which step it is in (D-122).

A large file can take a minute: its text is taken out in the extraction child, then its passages are embedded in
one call. Counts in `/status` do not move meanwhile, so `/status` names the file and the step once it has taken
longer than LONG_READ_SECONDS. Only the step is known, never how far through it the work is: no percentage is
shown. One file at a time per process (the lane reads one file at a time).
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


_lock = threading.Lock()
_current: Reading | None = None


def begin(path: str, size: int | None) -> None:
    global _current
    with _lock:
        _current = Reading(os.path.basename(path), int(size or 0), "checking", time.time())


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
