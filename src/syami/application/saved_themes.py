"""The themes of each workspace, kept between looks and starts (2026-12-29): the overview shows them at once, with the
names they have. New files join the theme their text fits, files that are gone leave it, and the grouping is made anew
only after a considerable change. Syami's own file in its data folder; nothing but the overview reads it."""
from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any

import numpy as np

from syami.application.themes import ALIKE, MIN_THEMES, Found, Theme, key_of

logger = logging.getLogger(__name__)

SHARE, LEAST = 0.10, 20  # regrouped after this share of the readable files, and at least this many, came or went
SMALL = 200  # without themes so few files are compared again after every change: it takes a moment, and one may appear


@dataclass(frozen=True)
class KeptTheme:
    key: str  # stays the same while files join and leave, and when the next grouping finds mostly the same files
    documents: tuple[int, ...]
    words: tuple[str, ...]
    center: tuple[float, ...]
    name: str | None = None  # the language model's; "" when its answer was no name, None before it was asked


@dataclass(frozen=True)
class Kept:
    """One workspace's themes and the files they were found among."""
    state: tuple[int, ...]  # overview.content_state when they were last looked at
    known: frozenset[int]
    changed: int  # files that came or went since the grouping
    compared: int
    reason: str
    themes: tuple[KeptTheme, ...]

    def found(self) -> Found:
        return Found(tuple(Theme(t.documents, t.words, ()) for t in self.themes), self.compared, self.reason or "unclear")

    def outdated(self, readable: Iterable[int], state: tuple[int, ...]) -> bool:
        """Whether so much changed that the files should be grouped anew."""
        readable = set(readable)
        if tuple(state) == self.state and not self.changed:
            return False
        moved = self.changed + len(self.known ^ readable)
        if not self.themes:
            return bool(moved) and (self.compared < SMALL or moved >= max(LEAST, SHARE * len(self.known)))
        return moved >= max(LEAST, SHARE * len(self.known))


def alike(one: Iterable[int], other: Iterable[int]) -> bool:
    """Mostly the same files."""
    a, b = set(one), set(other)
    return bool(a | b) and len(a & b) >= 0.5 * len(a | b)


def grouped(found: Found, readable: Iterable[int], state: tuple[int, ...], before: Kept | None) -> Kept:
    """A new grouping. A theme with mostly the files of an earlier one is that theme still, with its name."""
    left = list(before.themes) if before is not None else []
    themes = []
    for theme in found.themes:
        same = next((t for t in left if alike(t.documents, theme.documents)), None)
        if same is not None:
            left.remove(same)
        themes.append(KeptTheme(same.key if same else key_of(theme.documents), theme.documents, theme.words, theme.center,
                                same.name if same else None))
    return Kept(tuple(state), frozenset(readable), 0, found.compared, found.reason, tuple(themes))


def followed(kept: Kept, readable: Iterable[int], state: tuple[int, ...], vectors: Callable[[Sequence[int]], dict[int, Any]]) -> Kept:
    """The same themes after files came or went: each new one joins the theme it is alike to, by the rule the groups were
    made with (themes.ALIKE), or none."""
    readable = frozenset(readable)
    came, gone = readable - kept.known, kept.known - readable
    joining: dict[str, list[int]] = {}
    if came and kept.themes:
        centers = np.array([t.center for t in kept.themes], "f4")
        for document, vector in vectors(sorted(came)).items():
            vector = np.asarray(vector, "f4")
            if centers.ndim != 2 or vector.shape != centers.shape[1:]:
                break  # read by another model since: the next grouping puts it right
            closeness = centers @ (vector / max(float(np.linalg.norm(vector)), 1e-9))
            best = int(np.argmax(closeness))
            if closeness[best] >= ALIKE:
                joining.setdefault(kept.themes[best].key, []).append(document)
    themes = tuple(replace(t, documents=tuple(d for d in t.documents if d not in gone) + tuple(joining.get(t.key, ()))) for t in kept.themes)
    return replace(kept, state=tuple(state), known=readable, changed=kept.changed + len(came) + len(gone), themes=themes)


class SavedThemes:
    """By workspace id. A damaged file holds none: they are found again."""

    def __init__(self, path: Path):
        self._path, self._lock = path, threading.RLock()
        self._all: dict[int, Kept] | None = None

    def _load(self) -> dict[int, Kept]:
        if self._all is None:
            self._all = {}
            try:
                for number, k in json.loads(self._path.read_text(encoding="utf-8"))["workspaces"].items():
                    self._all[int(number)] = Kept(tuple(k["state"]), frozenset(k["known"]), int(k["changed"]), int(k["compared"]), str(k["reason"]), tuple(
                        KeptTheme(str(t["key"]), tuple(map(int, t["documents"])), tuple(map(str, t["words"])), tuple(map(float, t["center"])),
                                  None if t["name"] is None else str(t["name"])) for t in k["themes"]))
            except FileNotFoundError:
                pass
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                logger.warning("The saved themes could not be read (%s); they are found again.", type(error).__name__)
                self._all = {}
        return self._all

    def get(self, workspace_id: int) -> Kept | None:
        with self._lock:
            return self._load().get(workspace_id)

    def put(self, workspace_id: int, kept: Kept, workspaces: Iterable[int]) -> Kept:
        """`workspaces`: the ones there are now; the themes of others go."""
        with self._lock:
            known = set(workspaces)
            self._all = {i: k for i, k in {**self._load(), workspace_id: kept}.items() if i in known}
            data = {"workspaces": {str(i): {"state": k.state, "known": sorted(k.known), "changed": k.changed, "compared": k.compared, "reason": k.reason,
                                            "themes": [{"key": t.key, "documents": t.documents, "words": t.words, "center": [round(x, 4) for x in t.center],
                                                        "name": t.name} for t in k.themes]} for i, k in self._all.items()}}
            try:
                partial = self._path.with_suffix(".json.new")
                partial.write_text(json.dumps(data), encoding="utf-8")
                os.replace(partial, self._path)
            except OSError as error:  # they are only found again next time
                logger.warning("The themes could not be saved (%s).", type(error).__name__)
            return kept

    def name(self, workspace_id: int, key: str, name: str, workspaces: Iterable[int]) -> None:
        with self._lock:
            if (kept := self.get(workspace_id)) is not None:
                self.put(workspace_id, replace(kept, themes=tuple(replace(t, name=name) if t.key == key else t for t in kept.themes)), workspaces)

    def theme(self, key: str, workspace_id: int | None) -> KeptTheme | None:
        kept = self.get(workspace_id) if workspace_id is not None else None
        return next((t for t in kept.themes if t.key == key), None) if kept is not None else None
