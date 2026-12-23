"""Exact duplicates and guided cleanup (M6, D-079). Read-only: finding never changes a file.

Duplicates are files with identical content: grouped by size first, then confirmed by SHA-256 of the
current bytes (the index is only a candidate list; every file is re-read from disk). Hard links to one
file are the same file, not duplicates, and are reported separately. Online-only cloud placeholders
are not read (that would download them) and are counted as skipped. In each group the oldest copy
(earliest modified, then the shortest path) is the one kept; the others are offered as a complete
list the user can act on with the ordinary, previewed tasks.

Cleanup gathers three explicit lists for a folder: large files (at least LARGE_BYTES), files not
modified for OLD_DAYS days, and the extra copies of duplicates. It proposes nothing on its own.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
import os

from syami.infrastructure.filesystem import cloud
from syami.infrastructure.filesystem import operations as fsops

LARGE_BYTES = 100 * 1024 * 1024
OLD_DAYS = 730


@dataclass(frozen=True)
class Candidate:
    """One indexed file: its document id, current path, size and modified time from the index."""
    document_id: int
    path: str
    size: int
    modified_at: float


@dataclass(frozen=True)
class DuplicateGroup:
    digest: str
    size: int
    kept: Candidate
    copies: tuple[Candidate, ...]

    @property
    def reclaimable(self) -> int:
        return self.size * len(self.copies)


@dataclass
class DuplicateReport:
    groups: list[DuplicateGroup] = field(default_factory=list)
    hard_links: int = 0  # extra names of one file (not duplicates)
    placeholders: int = 0  # online-only files not read
    unreadable: int = 0  # gone or locked since indexing
    checked: int = 0  # files hashed

    @property
    def copies(self) -> list[Candidate]:
        return [c for g in self.groups for c in g.copies]

    @property
    def reclaimable(self) -> int:
        return sum(g.reclaimable for g in self.groups)

    def keep_only(self, candidates: Iterable[Candidate]) -> None:
        """Drop every other file from the groups: the oldest one left is kept, and one file alone is no duplicate."""
        wanted = {c.document_id for c in candidates}
        left = [(g, [c for c in (g.kept, *g.copies) if c.document_id in wanted]) for g in self.groups]
        self.groups = _ordered([DuplicateGroup(g.digest, g.size, files[0], tuple(files[1:]))
                                for g, files in left if len(files) > 1])


def _ordered(groups: list[DuplicateGroup]) -> list[DuplicateGroup]:
    return sorted(groups, key=lambda g: (-g.reclaimable, g.kept.path.lower()))


def find_duplicates(candidates: Iterable[Candidate], digest: Callable[[str], str] = fsops.content_digest,
                    identity: Callable[[str], tuple[int, int] | None] | None = None,
                    cancelled: Callable[[], bool] = lambda: False,
                    wanted: Callable[[Candidate], bool] = lambda candidate: True) -> DuplicateReport:
    """Groups of identical files among `candidates` (size prefilter, then SHA-256 of the bytes on disk). `wanted` is
    asked right before each file is opened; a file it refuses is passed over."""
    identity = identity or _identity
    report = DuplicateReport()
    by_size: dict[int, list[Candidate]] = defaultdict(list)
    for candidate in candidates:
        if candidate.size > 0:
            by_size[candidate.size].append(candidate)
    for size, same_size in sorted(by_size.items(), reverse=True):
        if len(same_size) < 2:
            continue
        by_digest: dict[str, list[Candidate]] = defaultdict(list)
        seen_ids: set[tuple[int, int]] = set()
        for candidate in same_size:
            if cancelled():
                return report
            if not wanted(candidate):
                continue
            if cloud.is_cloud_only(candidate.path):
                report.placeholders += 1
                continue
            file_id = identity(candidate.path)
            if file_id is None:
                report.unreadable += 1
                continue
            if file_id in seen_ids:
                report.hard_links += 1
                continue
            seen_ids.add(file_id)
            try:
                if os.path.getsize(candidate.path) != size:
                    continue  # changed since indexing: not a candidate any more
                value = digest(candidate.path)
            except OSError:
                report.unreadable += 1
                continue
            report.checked += 1
            by_digest[value].append(candidate)
        for value, files in by_digest.items():
            if len(files) > 1:
                ordered = sorted(files, key=lambda c: (c.modified_at, len(c.path), c.path.lower()))
                report.groups.append(DuplicateGroup(value, size, ordered[0], tuple(ordered[1:])))
    report.groups = _ordered(report.groups)
    return report


def _identity(path: str) -> tuple[int, int] | None:
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (info.st_dev, info.st_ino)


def large_files(candidates: Iterable[Candidate], threshold: int = LARGE_BYTES) -> list[Candidate]:
    return sorted((c for c in candidates if c.size >= threshold), key=lambda c: -c.size)


def old_files(candidates: Iterable[Candidate], now: float, days: int = OLD_DAYS) -> list[Candidate]:
    cutoff = now - days * 86400
    return sorted((c for c in candidates if c.modified_at < cutoff), key=lambda c: c.modified_at)
