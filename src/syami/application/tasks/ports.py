"""What the task engine needs from the Recycle Bin (implemented by infrastructure/filesystem/recycle_bin.py;
tests use a double that moves items into a folder and models capacity)."""
from __future__ import annotations

from typing import Protocol

from syami.domain.tasks import RecycleCheck
from syami.infrastructure.filesystem.recycle_bin import RecycleOutcome


class Recycler(Protocol):
    def check(self, items: list[tuple[str, int]]) -> list[RecycleCheck]: ...

    def recycle(self, path: str) -> RecycleOutcome: ...

    def locate(self, original: str, digest: str | None, since: float) -> str | None: ...

    def in_bin(self, bin_item: str | None) -> bool: ...

    def restore(self, bin_item: str, original: str, digest: str | None) -> str | None: ...
