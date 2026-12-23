"""Batched publication with a destination-aware journal (Group 1, G1.5). The default since the indexing
stabilization (D-122).

`indexing.publisher` in settings.json selects the publisher: `batched` (the default, and what any unreadable file
or unknown value means) or `single`: one document published at a time (processing.py `_publish_one`, two LanceDB
appends and two deletes per document), kept for diagnostics and comparison. The environment variable
SYAMI_INDEXING_PUBLISHER, when set to a valid value, overrides the file (tests and measurements run the suite with
either publisher). A replacement processing service without the two-stage interface (tests, tools) always
publishes one document at a time (worker.py).

The batched publisher buffers prepared documents (extracted, chunked, embedded; nothing written) and publishes
them together. One flush:
1. **Space:** the data folder's guard must allow `max(64 MiB, 4 x the batch's Arrow bytes)`. Refused: the claims
   are released (back to pending, no attempt used, `claim_seq`-guarded) and nothing is written.
2. **Journal:** a `publication_batches` row (`open`, its index, its mode, `batch_version = time_ns()`) and one
   `publication_items` row per document, committed first. G1.6 replays it after a kill; until then a journal row
   left by a kill is inert, and start-up recovery (G1.4) plus the reconciler clear its effects.
3. **Append:** all chunk rows in one commit, then all filename rows in one commit, under `batch_version`. Nothing
   becomes visible: search admits only the versions SQLite records as live.
4. **Admit:** one SQLite transaction. Per document, the destination's guarded update:
   - `active`: the G1.3 publish guard (the attempt still holds the latest claim and hash, the document is not
     deleted, the index is still active);
   - `building`: the rebuild item of a still-`building` index, only while the document still has the signature
     it was built from.
   Each item's outcome is journalled; the batch becomes `committed`.
5. **Retire:** one delete per table for the admitted documents' older versions, one for the rejected documents'
   batch rows. A failure here leaves only rows that are not live (the reconciler removes them).
6. **Close:** the journal rows are deleted.

So a batch costs 2 appends and at most 4 deletes, against 4 commits per document for `single`.

**When it flushes** (`Bounds`, provisional): before adding a document that would take the buffer past B
documents, R rows or S bytes of Arrow; when the oldest buffered document is older than T (checked after each
document is prepared, so a long extraction delays it: T is cooperative); after every document while the active
workspace has no content-indexed document yet (first result); and when the caller asks (the lane will yield, the
cycle ends, it stops). One document over a bound is published alone. At most one flush runs at a time.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable

import pyarrow as pa

from syami.application.documents.processing import (
    _ACTIVE_INDEX,
    _ATTEMPT_GUARD,
    _PUBLISH_SET,
    PreparedDocument,
    ReadyDocument,
    publish_values,
)
from syami.infrastructure.database.db import get_connection, index_write
from syami.infrastructure.runtime import settings_file, test_barrier
from syami.infrastructure.runtime.disk_space import PUBLISH_PEAK_BYTES, StorageGuard, guard_for_database
from syami.infrastructure.vector.errors import StoragePressure, VectorStoreError

logger = logging.getLogger(__name__)

SETTINGS_KEY = "indexing"
MODES = ("single", "batched")
DEFAULT_MODE = "batched"
ENV_MODE = "SYAMI_INDEXING_PUBLISHER"


def publisher_mode(db_path=None) -> str:
    """`single` or `batched`: the environment override, else settings.json's `indexing.publisher`, else
    `batched`. An unreadable file or an unknown value means the default, `batched`."""
    override = os.environ.get(ENV_MODE, "").strip().lower()
    if override in MODES:
        return override
    from syami.infrastructure.runtime.paths import data_root_for

    data = settings_file.read(Path(data_root_for(db_path)) / "settings.json") or {}
    section = data.get(SETTINGS_KEY)
    value = section.get("publisher") if isinstance(section, dict) else None
    if isinstance(value, str) and value.strip().lower() in MODES:
        return value.strip().lower()
    if value is not None:
        logger.warning("Unknown indexing.publisher setting %r; using %r.", value, DEFAULT_MODE)
    return DEFAULT_MODE


@dataclass(frozen=True)
class Bounds:
    documents: int = 64            # B
    rows: int = 2000               # R (chunk rows plus filename rows)
    arrow_bytes: int = 16 * 2**20  # S
    seconds: float = 2.0           # T, since the oldest buffered document was added


@dataclass
class _Item:
    document_id: int
    prepared: PreparedDocument
    store: Any
    index_id: int | None
    claim: Any = None                      # processing.Claim (active)
    document: dict[str, Any] | None = None  # the row the rows describe (building: its signature)
    chunks: pa.Table | None = None
    filenames: pa.Table | None = None
    added_at: float = 0.0

    @property
    def rows(self) -> int:
        return (self.chunks.num_rows if self.chunks is not None else 0) + (
            self.filenames.num_rows if self.filenames is not None else 0)

    @property
    def nbytes(self) -> int:
        return (self.chunks.nbytes if self.chunks is not None else 0) + (
            self.filenames.nbytes if self.filenames is not None else 0)


@dataclass
class FlushReport:
    reason: str
    documents: int
    rows: int
    arrow_bytes: int
    admitted: list[int] = field(default_factory=list)
    rejected: list[int] = field(default_factory=list)
    released: list[int] = field(default_factory=list)  # back to pending, untouched (space)
    failed: list[int] = field(default_factory=list)    # recorded as failures (a write that failed)
    storage: Any = None                                 # the SpaceVerdict that refused it
    commits: int = 0                                    # LanceDB commits made by this flush
    seconds: float = 0.0
    oldest_wait: float = 0.0                            # the oldest document's time in the buffer


def _destination(item: _Item) -> tuple:
    """Where an item's rows go: its index and folder (each document's store object may be a fresh one)."""
    folder = getattr(item.store, "_db_path", None)
    return (item.index_id, os.path.normcase(str(Path(folder).resolve())) if folder is not None else id(item.store))


class Publisher:
    """Buffers prepared documents for one destination mode and publishes them in batches (see the module).

    `mode`: `active` (documents of the active index; items carry their claim) or `building` (a rebuild's
    `rebuild_items`; items carry their document row). `record_failure(document_id, error, claim)` records an
    active document whose write failed (the processing service's, so the single path's rules apply);
    `build_failure(document_id, error)` does the same for a build."""

    def __init__(self, db_path=None, mode: str = "active", bounds: Bounds | None = None,
                 space_guard: StorageGuard | None = None,
                 record_failure: Callable[[int, Exception, Any], bool] | None = None,
                 build_failure: Callable[[int, Exception], None] | None = None,
                 first_result: bool = True, clock: Callable[[], float] = time.monotonic):
        if mode not in ("active", "building"):
            raise ValueError(f"unknown publication mode {mode!r}")
        self._db_path = db_path
        self.mode = mode
        self.bounds = bounds or Bounds()
        self._space_guard = space_guard
        self._record_failure = record_failure
        self._build_failure = build_failure
        self._first_result_open = first_result and mode == "active"
        self._clock = clock
        self._items: list[_Item] = []
        self._isolate = 0  # after a failed batch: publish this many documents one at a time
        self._flushing = threading.Lock()  # single-flight: at most one open journal batch per publisher
        self.history: deque[FlushReport] = deque(maxlen=1000)

    # --- buffer ----------------------------------------------------------------------------------------------------
    @property
    def buffered(self) -> int:
        return len(self._items)

    @property
    def isolating(self) -> bool:
        """A failed batch's documents are being retried one at a time."""
        return self._isolate > 0

    @property
    def space_guard(self) -> StorageGuard:
        return self._space_guard if self._space_guard is not None else guard_for_database(self._db_path)

    def add_ready(self, ready: ReadyDocument) -> list[FlushReport]:
        """Buffer an active document prepared under its claim. Returns the flushes this caused."""
        return self._add(_Item(ready.document["id"], ready.prepared, ready.store, ready.index_id, claim=ready.claim,
                               document=ready.document))

    def add_build(self, document: dict[str, Any], prepared: PreparedDocument, store: Any,
                  index_id: int) -> list[FlushReport]:
        """Buffer a document prepared for the index being built."""
        return self._add(_Item(int(document["id"]), prepared, store, index_id, document=dict(document)))

    def _add(self, item: _Item) -> list[FlushReport]:
        item.chunks = item.store.arrow_rows("chunks", item.prepared.chunk_records) if item.prepared.chunk_records else None
        record = item.prepared.document_record
        item.filenames = item.store.arrow_rows("filenames", [record]) if record is not None else None
        item.added_at = self._clock()
        reports = []
        if self._items and (self._would_exceed(item) or _destination(item) != _destination(self._items[0])
                            or any(i.document_id == item.document_id for i in self._items)):
            reports.append(self.flush("bound" if self._would_exceed(item) else "destination"))
        self._items.append(item)
        if self._over_bounds():  # a single document over a bound is published alone
            reports.append(self.flush("single_over_bound"))
        return [r for r in reports if r is not None]

    def _would_exceed(self, item: _Item) -> bool:
        b = self.bounds
        return (len(self._items) + 1 > b.documents or sum(i.rows for i in self._items) + item.rows > b.rows
                or sum(i.nbytes for i in self._items) + item.nbytes > b.arrow_bytes)

    def _over_bounds(self) -> bool:
        b = self.bounds
        return (len(self._items) > b.documents or sum(i.rows for i in self._items) > b.rows
                or sum(i.nbytes for i in self._items) > b.arrow_bytes)

    def due(self) -> str | None:
        """Why the buffer should be flushed now (`age`, `first_result`), or None."""
        if not self._items:
            return None
        if self._isolate > 0:
            return "isolate"
        if self._clock() - self._items[0].added_at >= self.bounds.seconds:
            return "age"
        if self._first_result_open:
            if self._has_first_result():
                self._first_result_open = False
            else:
                return "first_result"
        return None

    def flush_if_due(self) -> FlushReport | None:
        reason = self.due()
        return self.flush(reason) if reason else None

    def _has_first_result(self) -> bool:
        """Whether the active workspace (or, with none, the catalogue) has a content-indexed document."""
        connection = get_connection(self._db_path)
        try:
            return connection.execute(
                """
                SELECT 1 FROM documents d
                WHERE d.deleted_at IS NULL AND d.content_state = 'content_indexed' AND (
                    NOT EXISTS (SELECT 1 FROM workspace_roots r JOIN meta m ON m.key = 'active_workspace'
                                AND r.workspace_id = CAST(m.value AS INTEGER))
                    OR EXISTS (SELECT 1 FROM workspace_roots r JOIN meta m ON m.key = 'active_workspace'
                               AND r.workspace_id = CAST(m.value AS INTEGER)
                               WHERE substr(d.path, 1, length(rtrim(r.path, '\\')) + 1) = rtrim(r.path, '\\') || '\\'))
                LIMIT 1
                """).fetchone() is not None
        finally:
            connection.close()

    # --- flush -----------------------------------------------------------------------------------------------------
    def flush(self, reason: str = "requested") -> FlushReport | None:
        """Publish everything buffered as one batch. None when the buffer is empty."""
        with self._flushing:
            items, self._items = self._items, []
            if not items:
                return None
            started = self._clock()
            report = FlushReport(reason, len(items), sum(i.rows for i in items), sum(i.nbytes for i in items),
                                 oldest_wait=started - items[0].added_at)
            try:
                self._publish(items, report)
            finally:
                report.seconds = self._clock() - started
                self.history.append(report)
            return report

    def _publish(self, items: list[_Item], report: FlushReport) -> None:
        items = self._still_included(items, report)
        if not items:
            return
        store, index_id = items[0].store, items[0].index_id
        if self._isolate > 0 and len(items) == 1:
            self._isolate -= 1
        verdict = self.space_guard.check("publish", max(PUBLISH_PEAK_BYTES, 4 * report.arrow_bytes))
        if not verdict.ok:
            report.storage = verdict
            report.released = self._release(items)
            return

        test_barrier.barrier(test_barrier.PREPARED)  # as with `single`: prepared, nothing written yet
        batch_version = time.time_ns()
        batch_id: int | None = None
        wrote: list[str] = []
        ids = [item.document_id for item in items]
        try:
            batch_id = self._open_journal(items, index_id, batch_version)
            test_barrier.barrier(test_barrier.JOURNAL_COMMITTED)
            with index_write(self._db_path, ids) as included:
                chunks = [i.chunks for i in items if i.chunks is not None and i.document_id in included]
                if chunks:
                    store.append_rows("chunks", pa.concat_tables(chunks), batch_version)
            if chunks:
                wrote.append("chunks")
                report.commits += 1
                test_barrier.barrier(test_barrier.CHUNKS_APPENDED)
            with index_write(self._db_path, ids) as included:
                filenames = [i.filenames for i in items if i.filenames is not None and i.document_id in included]
                if filenames:
                    store.append_rows("filenames", pa.concat_tables(filenames), batch_version)
            if filenames:
                wrote.append("filenames")
                report.commits += 1
                test_barrier.barrier(test_barrier.FILENAMES_APPENDED)
            test_barrier.barrier(test_barrier.WRITTEN)  # as with `single`: both appends made, nothing admitted
            admitted, rejected = self._admit(items, batch_id, index_id, batch_version)
        except Exception as error:
            self._write_failed(items, store, wrote, batch_version, error, report)
            self._close_journal(batch_id)
            return
        report.admitted = admitted
        report.rejected += rejected
        test_barrier.barrier(test_barrier.ADMITTED)

        # Retire. Not live either way: a failure leaves rows the reconciler removes.
        for table in ("chunks", "filenames"):
            try:
                if admitted:
                    store.retire_others(table, admitted, batch_version)
                    report.commits += 1
                if rejected and table in wrote:
                    store.delete_versions(table, rejected, batch_version)
                    report.commits += 1
            except VectorStoreError as error:
                logger.warning("Older rows of a published batch were not removed from %s (%s); the reconciler "
                               "will.", table, type(error).__name__)
        test_barrier.barrier(test_barrier.RETIRED)
        self._close_journal(batch_id)
        if rejected:
            logger.info("%d document(s) of a batch were superseded meanwhile and discarded.", len(rejected))

    def _still_included(self, items: list[_Item], report: FlushReport) -> list[_Item]:
        """Without the documents left out or removed while they waited. (Each append checks again under the write
        lock, `index_write`, and so does admission.)"""
        connection = get_connection(self._db_path)
        try:
            marks = ", ".join("?" * len(items))
            gone = {row["id"] for row in connection.execute(
                f"SELECT id FROM documents WHERE id IN ({marks}) AND deleted_at IS NOT NULL",
                [item.document_id for item in items])}
        finally:
            connection.close()
        report.rejected += [item.document_id for item in items if item.document_id in gone]
        return [item for item in items if item.document_id not in gone]

    def _open_journal(self, items: list[_Item], index_id: int | None, batch_version: int) -> int | None:
        """Journal the batch before any LanceDB write. A store given directly (tools, tests) has no registry
        index to name: its batches are not journalled."""
        if index_id is None:
            return None
        connection = get_connection(self._db_path)
        try:
            batch_id = connection.execute(
                "INSERT INTO publication_batches (index_id, mode, batch_version, state, created_at) "
                "VALUES (?, ?, ?, 'open', ?) RETURNING id",
                (index_id, self.mode, batch_version, time.time())).fetchone()[0]
            connection.executemany(
                "INSERT INTO publication_items (batch_id, document_id, claim_seq, expected_hash, pipeline, "
                "wrote_chunks, wrote_filename, chunk_rows) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(batch_id, i.document_id, i.claim.claim_seq if i.claim is not None else 0,
                  i.claim.content_hash if i.claim is not None else (i.document or {}).get("content_hash"),
                  i.prepared.pipeline, int(i.chunks is not None), int(i.filenames is not None),
                  i.chunks.num_rows if i.chunks is not None else 0) for i in items])
            connection.commit()
            return int(batch_id)
        finally:
            connection.close()

    def _close_journal(self, batch_id: int | None) -> None:
        if batch_id is None:
            return
        connection = get_connection(self._db_path)
        try:
            connection.execute("DELETE FROM publication_items WHERE batch_id = ?", (batch_id,))
            connection.execute("DELETE FROM publication_batches WHERE id = ?", (batch_id,))
            connection.commit()
        except Exception as error:  # left for G1.6's recovery; inert meanwhile
            logger.warning("A publication journal entry could not be closed (%s).", type(error).__name__)
        finally:
            connection.close()

    def _admit(self, items: list[_Item], batch_id: int | None, index_id: int | None,
               batch_version: int) -> tuple[list[int], list[int]]:
        admitted: list[int] = []
        rejected: list[int] = []
        connection = get_connection(self._db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            for item in items:
                if self.mode == "active":
                    claim = item.claim
                    guard = {"id": item.document_id, "claim": claim.claim_seq, "expected": claim.content_hash,
                             "index": index_id}
                    ok = connection.execute(
                        f"UPDATE documents SET {_PUBLISH_SET} WHERE {_ATTEMPT_GUARD} AND {_ACTIVE_INDEX}",
                        {**guard, **publish_values(item.prepared, batch_version)}).rowcount
                else:
                    ok = self._admit_build(connection, item, index_id, batch_version)
                (admitted if ok else rejected).append(item.document_id)
                if batch_id is not None:
                    connection.execute("UPDATE publication_items SET outcome = ? WHERE batch_id = ? AND document_id = ?",
                                       ("admitted" if ok else "rejected", batch_id, item.document_id))
            if batch_id is not None:
                connection.execute("UPDATE publication_batches SET state = 'committed' WHERE id = ?", (batch_id,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return admitted, rejected

    @staticmethod
    def _admit_build(connection, item: _Item, index_id: int | None, batch_version: int) -> int:
        from syami.application.index_rebuild import _signature

        document, prepared = item.document or {}, item.prepared
        return connection.execute(
            """
            UPDATE rebuild_items SET status = 'done', attempt_count = 0, next_attempt_at = NULL, error = NULL,
                signature = :signature, built_content_hash = :built, chunk_version = :chunk_version,
                filename_version = :version, content_state = :state, content_state_reason = :reason,
                pipeline = :pipeline
            WHERE index_id = :index AND document_id = :id
              AND EXISTS (SELECT 1 FROM vector_indexes WHERE id = :index AND state = 'building')
              AND EXISTS (SELECT 1 FROM documents d WHERE d.id = :id AND d.deleted_at IS NULL
                          AND d.content_hash IS :hash AND d.filename IS :filename AND d.extension IS :extension
                          AND d.size IS :size AND d.created_at IS :created AND d.modified_at IS :modified)
            """,
            {"signature": _signature(document), "hash": document.get("content_hash"),
             "built": prepared.content_hash or document.get("content_hash"),
             "chunk_version": batch_version if prepared.chunk_records else None, "version": batch_version,
             "state": prepared.content_state, "reason": prepared.content_state_reason, "pipeline": prepared.pipeline,
             "index": index_id, "id": item.document_id, "filename": document.get("filename"),
             "extension": document.get("extension"), "size": document.get("size"),
             "created": document.get("created_at"), "modified": document.get("modified_at")}).rowcount

    def _release(self, items: list[_Item]) -> list[int]:
        """Space refused: active claims go back to pending (no attempt used); build items stay due."""
        if self.mode != "active":
            return [i.document_id for i in items]
        connection = get_connection(self._db_path)
        try:
            released = []
            for item in items:
                if connection.execute(
                        "UPDATE documents SET processing_status = 'pending', processing_started_at = NULL "
                        "WHERE id = ? AND claim_seq = ? AND processing_status = 'processing'",
                        (item.document_id, item.claim.claim_seq)).rowcount:
                    released.append(item.document_id)
            connection.commit()
            return released
        finally:
            connection.close()

    def _write_failed(self, items: list[_Item], store: Any, wrote: list[str], batch_version: int,
                      error: Exception, report: FlushReport) -> None:
        """An append or the admission failed: nothing of the batch is live. Its rows are removed (best effort;
        else the reconciler does), and each document is handled as the single path would handle the same error:
        refused for space, back to pending; otherwise recorded as a failure under its claim."""
        for table in wrote:
            try:
                store.delete_versions(table, [i.document_id for i in items], batch_version)
                report.commits += 1
            except Exception as cleanup:
                logger.warning("Rows of a failed batch were not removed from %s (%s); the reconciler will.",
                               table, type(cleanup).__name__)
        if isinstance(error, StoragePressure):
            report.storage = error.verdict
            report.released = self._release(items)
            return
        if len(items) > 1:
            # One failure says nothing about which document caused it. Nobody is charged: the claims go back
            # (no attempt used) and the next documents are published one at a time, so a document that fails
            # again on its own is charged alone, as with `single`.
            logger.warning("Publishing a batch of %d documents failed (%s); they are retried one at a time.",
                           len(items), type(error).__name__)
            report.released = self._release(items)
            self._isolate = max(self._isolate, len(items))
            return
        logger.warning("Publishing a document failed (%s).", type(error).__name__)
        for item in items:
            try:
                if self.mode == "active" and self._record_failure is not None:
                    recorded = self._record_failure(item.document_id, error, item.claim)
                    (report.failed if recorded else report.rejected).append(item.document_id)
                elif self.mode == "building" and self._build_failure is not None:
                    self._build_failure(item.document_id, error)
                    report.failed.append(item.document_id)
                else:
                    report.failed.append(item.document_id)
            except Exception as record_error:  # the lease and the next cycle remain the fallback
                logger.warning("A failed batch item could not be recorded (%s).", type(record_error).__name__)
                report.failed.append(item.document_id)
