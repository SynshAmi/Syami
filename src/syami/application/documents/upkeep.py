"""Interim index upkeep at processing-batch boundaries (Group 0).

Until Group 0, the vector store optimised a table (compaction plus a full rebuild of the full-text index)
after every ~50 unindexed rows, inside the write of a single document: about every 15 documents. Each run
rewrote most of the table and nothing was reclaimed for an hour, so storage grew with the square of the data
(1,279 MB for 1,500 documents; 62.6 GB at about 7,800; docs/indexing/S0_STORAGE_INVESTIGATION.md).

Writes no longer optimise. Without any compaction, though, one LanceDB commit per document makes every new
manifest larger than the last (453 MB for 1,500 documents, measured), and the reconciler's maintenance runs
only at the end of a completed cycle, which a long first index does not reach. So the same lane step that
publishes documents runs the existing maintenance (`maintain(SNAPSHOT_RETENTION)`: compaction, full-text
update, removal of snapshots older than the retention floor) once every `MAINTAIN_EVERY_DOCUMENTS` documents
it published into a store. It is the same operation, by the same writer, with the same retention, as the
reconciler's; only less often than before Group 0 and at a batch boundary instead of inside a write.

This is not the Group 1/2 design (batched publication, measured compaction and full-text triggers, a short
retention): it only keeps the interim per-document write path from accumulating history without bound.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
import threading
from typing import Any

from syami.infrastructure.vector.errors import StoragePressure, VectorStoreError

logger = logging.getLogger(__name__)

MAINTAIN_EVERY_DOCUMENTS = 250


class PublicationUpkeep:
    """Counts documents published into one index folder and maintains it every `every` documents."""

    def __init__(self, every: int = MAINTAIN_EVERY_DOCUMENTS):
        self.every = every
        self._since = 0
        self._lock = threading.Lock()

    @property
    def pending(self) -> int:
        with self._lock:
            return self._since

    def published(self, store: Any, count: int) -> str | None:
        """Record `count` newly published documents; maintain the store when due. Returns None (not due),
        "maintained", "blocked" (not enough free space: retried at the next batch boundary) or "failed"."""
        if count <= 0 or store is None or not hasattr(store, "maintain"):
            return None
        with self._lock:
            self._since += count
            due = self._since >= self.every
        if not due:
            return None
        from syami.application.reconciliation import SNAPSHOT_RETENTION

        try:
            store.maintain(SNAPSHOT_RETENTION)
        except StoragePressure:
            return "blocked"  # the guard recorded why; the count stays, so the next boundary tries again
        except VectorStoreError as error:
            logger.warning("Index upkeep failed (%s); it runs again after the next %d documents.",
                           type(error).__name__, self.every)
            with self._lock:
                self._since = 0
            return "failed"
        with self._lock:
            self._since = 0
        return "maintained"


_UPKEEP: dict[str, PublicationUpkeep] = {}
_UPKEEP_LOCK = threading.Lock()


def upkeep_for(store: Any) -> PublicationUpkeep:
    """The process's counter for a store's index folder (stores are reopened every cycle)."""
    folder = getattr(store, "_db_path", None)
    key = os.path.normcase(str(Path(folder).resolve())) if folder is not None else f"id:{id(store)}"
    with _UPKEEP_LOCK:
        upkeep = _UPKEEP.get(key)
        if upkeep is None:
            upkeep = _UPKEEP[key] = PublicationUpkeep()
        return upkeep
