"""Separate-index rebuild for embedding-model or layout changes (S4 M3b; D-050).

The active index keeps serving searches while a new index is built in its own folder. Progress is
kept per file in `rebuild_items`; the `documents` state columns keep describing the active index
until the switch. The switch happens only after validation passes, in one SQLite transaction. If
any file would lose content search (its build failed for good, it gave no text, or its source is
unavailable, e.g. on an unplugged drive), the switch waits for an explicit decision naming those
files (`accept_content_loss=[ids]`). The previous index is kept until the owner discards it.

While a build is in progress, normal content processing pauses (the scheduler skips it): with a
model change, it would otherwise write vectors from the new model into the old index. Scans
continue; files that change during the build are rebuilt before validation can pass.
"""
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from syami.application.documents.lifecycle import MAX_ATTEMPTS, retry_delay_seconds, uses_no_attempt
from syami.application.documents.upkeep import upkeep_for
from syami.application.documents.processing import DOCUMENT_COLUMNS, AttemptRejected, DocumentProcessingService, ReuseSource
from syami.application.index_registry import (
    CURRENT_SPEC,
    IndexRecord,
    IndexRegistryError,
    base_dir,
    ensure_registry,
    index_in_state,
    open_store,
)
from syami.domain.document import CONTENT_INDEXED_EXTENSIONS, ContentState, ExtractionStatus
from syami.domain.phrases import fold
from syami.infrastructure.database.db import get_connection, index_write
from syami.infrastructure.documents.isolation import ProcessingStopped
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.runtime.disk_space import PUBLISH_PEAK_BYTES, guard_for_database
from syami.infrastructure.runtime.paths import LANCEDB_DIRNAME
from syami.infrastructure.vector.errors import StoragePressure, VectorStoreError
from syami.infrastructure.vector.filters import Condition
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

logger = logging.getLogger(__name__)

SMOKE_SAMPLE = 20  # files whose own phrase must be found in the new index before a switch


# Why a file searchable now would not be after a switch.
LOSS_REASONS = {
    "failed": "its build failed on every attempt",
    "unavailable": "its source could not be read (e.g. an unplugged drive or a locked file)",
    "no_text": "the new build found no indexable text",
}


@dataclass
class ValidationReport:
    """`ready`: the build itself is valid. A switch also needs `content_loss` to be empty, or the
    owner's explicit acceptance of exactly those files."""
    ready: bool
    problems: list[str] = field(default_factory=list)
    waiting: list[int] = field(default_factory=list)  # not built yet, or failed with retries left
    content_loss: list[int] = field(default_factory=list)  # searchable now, would not be after a switch
    loss_reasons: dict[int, str] = field(default_factory=dict)  # document id -> a LOSS_REASONS key
    unavailable: list[int] = field(default_factory=list)  # source unreadable (lost or not), retried each step

    def describe_loss(self) -> list[str]:
        """One line per file that would be absent from content search after the switch."""
        return [f"document {document_id}: {LOSS_REASONS[self.loss_reasons[document_id]]}; after the switch it is "
                f"found by name and metadata only until it is processed again"
                for document_id in self.content_loss]


class SwitchRefused(RuntimeError):
    def __init__(self, report: ValidationReport):
        super().__init__("; ".join(report.problems) or "the new index is not ready")
        self.report = report


def _extensions_sql() -> str:
    return ",".join(f"'{e}'" for e in sorted(CONTENT_INDEXED_EXTENSIONS))


def _signature(document) -> str:
    """What a built row depends on: if any of it changes, the file is rebuilt."""
    return "|".join(str(document[k]) for k in ("content_hash", "filename", "extension", "size",
                                                 "created_at", "modified_at"))


def rebuild_needed(db_path=None) -> bool:
    ensure_registry(db_path)
    active = index_in_state(db_path, "active")
    return active is None or not active.is_current


def start_rebuild(db_path=None) -> IndexRecord:
    """Register a new index folder for the current model and layout. Idempotent while building."""
    ensure_registry(db_path)
    existing = index_in_state(db_path, "building")
    if existing is not None:
        return existing
    connection = get_connection(db_path)
    try:
        cursor = connection.execute(
            "INSERT INTO vector_indexes (directory, schema_version, model_id, state, created_at) "
            "VALUES (?, ?, ?, 'building', ?)",
            (f"{LANCEDB_DIRNAME}-pending-{time.time_ns()}", CURRENT_SPEC[0], CURRENT_SPEC[1], time.time()))
        index_id = cursor.lastrowid
        connection.execute("UPDATE vector_indexes SET directory = ? WHERE id = ?",
                           (f"{LANCEDB_DIRNAME}-{index_id}", index_id))
        connection.commit()
    finally:
        connection.close()
    _refresh_items(db_path, index_in_state(db_path, "building"))
    record = index_in_state(db_path, "building")
    assert record is not None
    return record


def _refresh_items(db_path, build: IndexRecord | None, store: LanceDBVectorStore | None = None) -> None:
    """Keep the work list in step with SQLite: add new files, drop deleted ones, and rebuild files
    whose content, name or metadata changed after they were built."""
    if build is None:
        return
    connection = get_connection(db_path)
    try:
        documents = {row["id"]: row for row in connection.execute(
            f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE deleted_at IS NULL "
            f"AND lower(extension) IN ({_extensions_sql()})")}
        items = {row["document_id"]: row for row in connection.execute(
            "SELECT document_id, status, signature FROM rebuild_items WHERE index_id = ?", (build.id,))}
        for document_id in documents.keys() - items.keys():
            connection.execute("INSERT INTO rebuild_items (index_id, document_id, status) VALUES (?, ?, 'pending')",
                               (build.id, document_id))
        gone = items.keys() - documents.keys()
        for document_id in gone:
            connection.execute("DELETE FROM rebuild_items WHERE index_id = ? AND document_id = ?",
                               (build.id, document_id))
        for document_id, item in items.items():
            if document_id in documents and item["status"] == "done" and item["signature"] != _signature(
                    documents[document_id]):
                connection.execute(
                    "UPDATE rebuild_items SET status = 'pending', attempt_count = 0, next_attempt_at = NULL "
                    "WHERE index_id = ? AND document_id = ?", (build.id, document_id))
        connection.commit()
    finally:
        connection.close()
    if gone and store is not None:
        for document_id in gone:
            store.delete_document(document_id)


# A file removed or left out of the index after the work list was made is not built.
_LIVE_ITEM = "EXISTS (SELECT 1 FROM documents d WHERE d.id = document_id AND d.deleted_at IS NULL)"


def build_step(db_path, service: DocumentProcessingService, batch_size: int = 50,
               proceed: Callable[[], bool] | None = None, will_yield: Callable[[], bool] | None = None
               ) -> dict[str, Any]:
    """Build every due file of the building index (in batches) into its own folder.

    With `proceed` (the background lane's checkpoint) the step can pause, or stop when it returns False, between
    files: `will_yield` tells when that is wanted, and what is prepared is published first. Files not built yet
    stay due, so a stopped build continues in the next cycle, also after a restart (`stats["stopped"]`).

    Free space (Group 0): each file is checked before it is built; a refusal (or a write refused by the store)
    stops the step with the file still pending (`stats["storage"]` = the refusal). The new index gets the same
    interim upkeep as the active one (upkeep.py), after each batch.

    With the batched publisher (`indexing.publisher`, G1.5), each due batch is prepared file by file and
    published together into the new index (`building` mode): an item is admitted only while the build is still
    `building` and its document still has the signature it was built from; a rejected item stays due."""
    build = index_in_state(db_path, "building")
    stats: dict[str, Any] = {"done": 0, "failed": 0, "unavailable": 0}
    if build is None:
        return stats
    store = open_store(build)
    _refresh_items(db_path, build, store)
    from syami.application.documents.publisher import Publisher, publisher_mode

    publisher = None
    if publisher_mode(db_path) == "batched":
        publisher = Publisher(db_path, "building", first_result=False,
                              build_failure=lambda document_id, error: _record_build_failure_for(
                                  db_path, build, document_id, error))
    while True:
        if proceed is not None and not proceed():
            stats["stopped"] = True
            return stats
        connection = get_connection(db_path)
        try:
            due = [row["document_id"] for row in connection.execute(
                f"""SELECT document_id FROM rebuild_items WHERE index_id = :index AND {_LIVE_ITEM} AND (
                       status IN ('pending', 'unavailable')
                       OR (status = 'failed' AND attempt_count < :max AND next_attempt_at <= :now))
                   ORDER BY document_id LIMIT :limit""",
                {"index": build.id, "max": MAX_ATTEMPTS, "now": time.time(), "limit": batch_size})]
        finally:
            connection.close()
        if not due:
            return stats
        progressed = False
        built = 0
        guard = guard_for_database(db_path)
        if publisher is not None:
            return_now, built, progressed = _build_batch(db_path, build, store, service, due, publisher, guard, stats,
                                                         will_yield)
            upkeep_for(store).published(store, built)
            if return_now or not progressed:
                return stats
            continue
        for document_id in due:
            verdict = guard.check("publish", PUBLISH_PEAK_BYTES)
            if verdict.ok:
                outcome = _build_one(db_path, build, store, service, document_id)
            else:
                outcome = "storage"
            if outcome == "storage":
                upkeep_for(store).published(store, built)
                stats["storage"] = guard.blocked().get("publish", verdict)
                return stats
            stats[outcome] = stats.get(outcome, 0) + 1
            built += outcome == "done"
            progressed = progressed or outcome != "unavailable"
            if will_yield is not None and will_yield():
                progressed = True  # the rest of the batch is still due
                break
        upkeep_for(store).published(store, built)
        if not progressed:  # only unavailable files remain: try again next cycle
            return stats


def _build_batch(db_path, build: IndexRecord, store: LanceDBVectorStore, service: DocumentProcessingService,
                 due: list[int], publisher, guard, stats: dict[str, Any],
                 will_yield: Callable[[], bool] | None = None) -> tuple[bool, int, bool]:
    """Batched build of one due batch (G1.5): prepare each file, publish them together, flush at the batch's end
    (an unflushed item is still due, so it must not wait into the next query). Returns (stop the step now,
    documents built, progress made)."""
    built, progressed = 0, False

    def take(report) -> bool:
        nonlocal built, progressed
        if report is None:
            return False
        stats["done"] += len(report.admitted)
        stats["failed"] += len(report.failed)
        if report.rejected:
            stats["rejected"] = stats.get("rejected", 0) + len(report.rejected)
        built += len(report.admitted)
        progressed = progressed or bool(report.admitted or report.failed)
        if report.storage is not None:
            stats["storage"] = report.storage
            return True
        return False

    for document_id in due:
        verdict = guard.check("publish", PUBLISH_PEAK_BYTES)
        if not verdict.ok:
            take(publisher.flush("storage"))
            stats["storage"] = guard.blocked().get("publish", verdict)
            return True, built, progressed
        outcome = _prepare_build(db_path, build, store, service, document_id)
        if outcome == "storage":
            take(publisher.flush("storage"))
            stats["storage"] = guard.blocked().get("publish", verdict)
            return True, built, progressed
        if isinstance(outcome, str):
            stats[outcome] = stats.get(outcome, 0) + 1
            progressed = progressed or outcome != "unavailable"
        else:
            document, prepared = outcome
            for report in publisher.add_build(document, prepared, store, build.id):
                if take(report):
                    return True, built, progressed
            if take(publisher.flush_if_due()):
                return True, built, progressed
        if will_yield is not None and will_yield():
            progressed = True  # the rest of the batch is still due: publish what is ready, then yield
            break
    if take(publisher.flush("batch_end")):
        return True, built, progressed
    return False, built, progressed


def _prepare_build(db_path, build: IndexRecord, store: LanceDBVectorStore, service: DocumentProcessingService,
                   document_id: int):
    """Prepare one file for the new index, writing nothing: (document, prepared), or an outcome name
    ("storage", "failed", "unavailable") recorded as `_build_one` records it, or "gone": removed or left out
    since the batch was chosen, so not read."""
    connection = get_connection(db_path)
    try:
        document = connection.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = ? AND deleted_at IS NULL",
                                      (document_id,)).fetchone()
        if document is None:
            return "gone"
        earlier = connection.execute("SELECT chunk_version, filename_version FROM rebuild_items "
                                     "WHERE index_id = ? AND document_id = ?", (build.id, document_id)).fetchone()
        try:
            if earlier is None:
                raise ValueError(f"Document not found: {document_id}")
            prepared = service.prepare(document, ReuseSource(store, earlier["chunk_version"],
                                                             earlier["filename_version"]))
        except StoragePressure:
            return "storage"
        except ProcessingStopped:
            return "stopped"  # Syami is closing: nothing recorded, the file stays due
        except AttemptRejected:
            return "gone"
        except Exception as error:
            if not uses_no_attempt(error):
                return _record_build_failure(connection, build, document_id, error)
            connection.execute("UPDATE rebuild_items SET status = 'unavailable', error = ? "
                               "WHERE index_id = ? AND document_id = ?",
                               (f"{type(error).__name__}: {error}", build.id, document_id))
            connection.commit()
            return "unavailable"
        return dict(document), prepared
    finally:
        connection.close()


def _record_build_failure_for(db_path, build: IndexRecord, document_id: int, error: Exception) -> None:
    connection = get_connection(db_path)
    try:
        _record_build_failure(connection, build, document_id, error)
    finally:
        connection.close()


def _build_one(db_path, build: IndexRecord, store: LanceDBVectorStore, service: DocumentProcessingService,
               document_id: int) -> str:
    connection = get_connection(db_path)
    try:
        document = connection.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = ? AND deleted_at IS NULL",
                                      (document_id,)).fetchone()
        if document is None:  # removed or left out since the batch was chosen
            return "gone"
        # A file rebuilt again (it changed during the build) may reuse vectors from its earlier
        # build in this same new index, never from the old index (another model or layout).
        earlier = connection.execute("SELECT chunk_version, filename_version FROM rebuild_items "
                                     "WHERE index_id = ? AND document_id = ?", (build.id, document_id)).fetchone()
        try:
            prepared = service.prepare(document, ReuseSource(store, earlier["chunk_version"],
                                                             earlier["filename_version"]))
            with index_write(db_path, [document_id]) as included:
                if not included:
                    return "gone"
                version = store.write_document(document_id, prepared.document_record, prepared.chunk_records)
        except StoragePressure:
            return "storage"  # nothing recorded: the file stays due and is built after a fresh space check
        except ProcessingStopped:
            return "stopped"
        except AttemptRejected:  # left out while it was read
            return "gone"
        except Exception as error:
            if not uses_no_attempt(error):
                return _record_build_failure(connection, build, document_id, error)
            # e.g. an unplugged drive or a missing embedding model: retried every step, no attempt used
            connection.execute("UPDATE rebuild_items SET status = 'unavailable', error = ? "
                               "WHERE index_id = ? AND document_id = ?",
                               (f"{type(error).__name__}: {error}", build.id, document_id))
            connection.commit()
            return "unavailable"
        chunk_version = version if prepared.chunk_records else None
        connection.execute(
            """UPDATE rebuild_items SET status = 'done', attempt_count = 0, next_attempt_at = NULL, error = NULL,
                   signature = ?, built_content_hash = ?, chunk_version = ?, filename_version = ?,
                   content_state = ?, content_state_reason = ?, pipeline = ?
               WHERE index_id = ? AND document_id = ?""",
            # The hash the rows were built from: the scan's, or the build's own for a change the scan recorded
            # without reading the file (S5). The signature keeps the document's (possibly NULL) hash.
            (_signature(document), prepared.content_hash or document["content_hash"], chunk_version, version,
             prepared.content_state,
             prepared.content_state_reason, prepared.pipeline, build.id, document_id))
        connection.commit()
    finally:
        connection.close()
    try:
        store.retire(document_id, chunk_version, version)
    except VectorStoreError:
        pass  # validation retires leftovers before a switch
    return "done"


def _record_build_failure(connection, build: IndexRecord, document_id: int, error: Exception) -> str:
    row = connection.execute("SELECT attempt_count FROM rebuild_items WHERE index_id = ? AND document_id = ?",
                             (build.id, document_id)).fetchone()
    attempts = row["attempt_count"] + 1
    connection.execute(
        "UPDATE rebuild_items SET status = 'failed', attempt_count = ?, next_attempt_at = ?, error = ? "
        "WHERE index_id = ? AND document_id = ?",
        (attempts, time.time() + retry_delay_seconds(attempts), f"{type(error).__name__}: {error}",
         build.id, document_id))
    connection.commit()
    logger.warning("Rebuild of document %s failed (%s).", document_id, type(error).__name__)
    return "failed"


def validate_build(db_path=None) -> ValidationReport:
    """Every check that must pass before the new index may become active."""
    build = index_in_state(db_path, "building")
    if build is None:
        return ValidationReport(False, ["no index is being built"])
    store = open_store(build)
    _refresh_items(db_path, build, store)
    report = ValidationReport(ready=False)
    connection = get_connection(db_path)
    try:
        items = {row["document_id"]: dict(row) for row in connection.execute(
            "SELECT * FROM rebuild_items WHERE index_id = ?", (build.id,))}
        documents = {row["id"]: dict(row) for row in connection.execute(
            f"SELECT {DOCUMENT_COLUMNS}, content_state FROM documents WHERE id IN "
            f"(SELECT document_id FROM rebuild_items WHERE index_id = ?)", (build.id,))}
    finally:
        connection.close()

    for document_id, item in sorted(items.items()):
        searchable_now = documents[document_id]["content_state"] == ContentState.CONTENT_INDEXED.value
        loss = None
        if item["status"] == "pending" or (item["status"] == "failed" and item["attempt_count"] < MAX_ATTEMPTS):
            report.waiting.append(document_id)
        elif item["status"] == "unavailable":
            # Never treated as built. It is retried every step; if it was searchable, switching
            # without it needs the owner's decision.
            report.unavailable.append(document_id)
            loss = "unavailable"
        elif item["status"] == "failed":
            loss = "failed"
        elif item["signature"] != _signature(documents[document_id]):
            report.waiting.append(document_id)
        elif item["content_state"] != ContentState.CONTENT_INDEXED.value:
            loss = "no_text"
        if loss is not None and searchable_now:
            report.content_loss.append(document_id)
            report.loss_reasons[document_id] = loss
    if report.waiting:
        report.problems.append(f"{len(report.waiting)} file(s) not built yet")

    try:
        summary = store.version_summary()
        for document_id in sorted(set(summary) - set(items)):
            store.delete_document(document_id)  # rows for files no longer in the work list
        for document_id, item in items.items():
            if item["status"] == "done" and document_id in summary:
                store.retire(document_id, item["chunk_version"], item["filename_version"])
        summary = store.version_summary()
    except VectorStoreError as error:
        report.problems.append(f"the new index cannot be read ({type(error).__name__}: {error})")
        return report
    for document_id, item in items.items():
        if item["status"] != "done":
            continue
        stored = summary.get(document_id, {"chunks": {}, "filenames": {}})
        if item["filename_version"] not in stored["filenames"] or (
                item["chunk_version"] is not None and item["chunk_version"] not in stored["chunks"]):
            report.problems.append(f"document {document_id}: built rows are missing from the new index")
    report.problems.extend(_smoke_test(store, items))
    report.ready = not report.problems
    return report


def _smoke_test(store: LanceDBVectorStore, items: dict[int, dict[str, Any]]) -> list[str]:
    """A phrase taken from each sampled file's own chunk must find that file."""
    problems = []
    sample = [i for i in sorted(items) if items[i]["status"] == "done" and items[i]["chunk_version"] is not None]
    table = store._get_table("chunks")
    for document_id in sample[:SMOKE_SAMPLE]:
        rows = (table.search().where(f"document_id = {document_id} AND row_version = {items[document_id]['chunk_version']}")
                .select(["text"]).limit(1).to_list()) if table is not None else []
        words = fold(rows[0]["text"]).split()[:4] if rows else []
        if not words:
            continue
        hits = store.search_chunks_phrase(" ".join(words), conditions=[Condition("document_id", "eq", document_id)])
        if not hits.rows:
            problems.append(f"document {document_id}: its own phrase is not found in the new index")
    return problems


def switch_to_build(db_path=None, accept_content_loss: Collection[int] = ()) -> IndexRecord:
    """Make the validated new index active, in one SQLite transaction.

    `accept_content_loss` is the owner's decision: the ids of the files (from a validation report)
    they accept will be absent from content search after the switch. Raises SwitchRefused when
    validation fails, or when any file would lose content search that is not in that list (for
    example one that became unavailable after the owner looked). The old active index becomes
    `previous` and is kept.

    A built file that changed after validation (a scan recorded new content, a rename, a removal) refuses the
    whole switch (G1.3): the transaction is rolled back, SwitchRefused is raised, and the next build step
    rebuilds that file before the switch is tried again. Nothing stale becomes live.
    """
    if isinstance(accept_content_loss, (bool, int)):
        raise TypeError("accept_content_loss names the accepted files: a collection of document ids")
    report = validate_build(db_path)
    accepted = set(accept_content_loss)
    unaccepted = [i for i in report.content_loss if i not in accepted]
    if not report.ready or unaccepted:
        if unaccepted:
            report.problems.append(f"{len(unaccepted)} file(s) would lose content search without an accepted decision")
        raise SwitchRefused(report)
    build = index_in_state(db_path, "building")
    assert build is not None
    test_barrier.barrier(test_barrier.BEFORE_SWITCH)
    now = time.time()
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")  # the write lock first: nothing changes between check and switch
        changed = []
        for item in connection.execute("SELECT document_id, signature FROM rebuild_items "
                                       "WHERE index_id = ? AND status = 'done'", (build.id,)).fetchall():
            current = connection.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = ? "
                                         "AND deleted_at IS NULL", (item["document_id"],)).fetchone()
            if current is None or _signature(current) != item["signature"]:
                changed.append(item["document_id"])
        if changed:
            connection.execute("ROLLBACK")
            report.ready = False
            report.waiting.extend(changed)
            report.problems.append(f"{len(changed)} file(s) changed after validation; they are rebuilt first")
            raise SwitchRefused(report)
        connection.execute("UPDATE vector_indexes SET state = 'previous', retired_at = ? WHERE state = 'active'", (now,))
        connection.execute("UPDATE vector_indexes SET state = 'active', activated_at = ? WHERE id = ?", (now, build.id))
        for item in connection.execute("SELECT * FROM rebuild_items WHERE index_id = ?", (build.id,)).fetchall():
            if item["status"] == "done":
                connection.execute(
                    # A document whose change was recorded without reading it (S5) takes the hash its rows were
                    # built from: the signature check above proved nothing about it changed since.
                    """UPDATE documents SET processing_status = ?, processing_error = NULL, attempt_count = 0,
                           next_attempt_at = NULL, content_hash = COALESCE(content_hash, ?),
                           indexed_content_hash = ?, content_state = ?,
                           content_state_reason = ?, indexed_chunk_version = ?, indexed_filename_version = ?,
                           indexed_pipeline = ?, vector_sync_pending = 0
                       WHERE id = ?""",
                    (ExtractionStatus.COMPLETED.value, item["built_content_hash"], item["built_content_hash"],
                     item["content_state"],
                     item["content_state_reason"], item["chunk_version"], item["filename_version"], item["pipeline"],
                     item["document_id"]))
            else:
                # Failed or unavailable: no rows in the new index, never recorded as indexed. If it was
                # searchable, the owner accepted the loss above. Normal processing tries it again.
                reason = "rebuild_unavailable" if item["status"] == "unavailable" else "rebuild_failed"
                connection.execute(
                    """UPDATE documents SET processing_status = ?, processing_error = ?, attempt_count = 0,
                           next_attempt_at = NULL, indexed_content_hash = NULL, content_state = ?,
                           content_state_reason = ?, indexed_chunk_version = NULL,
                           indexed_filename_version = NULL, indexed_pipeline = NULL, vector_sync_pending = 0
                       WHERE id = ?""",
                    (ExtractionStatus.PENDING.value, item["error"], ContentState.METADATA_ONLY.value, reason,
                     item["document_id"]))
        # Files of other types have no content rows in any index. Their filename rows (found by name only, D-122)
        # are in the old index: their version no longer names a row, and the name step writes them in this one.
        connection.execute("UPDATE documents SET indexed_filename_version = NULL WHERE indexed_filename_version "
                           "IS NOT NULL AND id NOT IN (SELECT document_id FROM rebuild_items WHERE index_id = ?)",
                           (build.id,))
        connection.execute("DELETE FROM rebuild_items WHERE index_id = ?", (build.id,))
        connection.execute("COMMIT")
        if report.content_loss:
            logger.warning("Switched to index %s; the owner accepted that %d file(s) lose content search until "
                           "they are processed again.", build.id, len(report.content_loss))
    except SwitchRefused:
        raise
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    active = index_in_state(db_path, "active")
    assert active is not None
    return active


def abandon_build(db_path=None) -> None:
    """Give up the index being built and delete its folder (it was never active)."""
    import shutil

    build = index_in_state(db_path, "building")
    if build is None:
        return
    if build.directory.resolve().parent != base_dir(db_path):
        raise IndexRegistryError(f"refusing to delete {build.directory}: not an index folder of this data root")
    connection = get_connection(db_path)
    try:
        connection.execute("UPDATE vector_indexes SET state = 'abandoned', retired_at = ? WHERE id = ?",
                           (time.time(), build.id))
        connection.execute("DELETE FROM rebuild_items WHERE index_id = ?", (build.id,))
        connection.commit()
    finally:
        connection.close()
    if build.directory.exists():
        shutil.rmtree(build.directory)


def maintain_indexes(db_path, service: DocumentProcessingService, proceed: Callable[[], bool] | None = None,
                     will_yield: Callable[[], bool] | None = None) -> dict[str, Any]:
    """One scheduler step: start a build when the code needs a new index, advance it, and switch
    when validation passes with no content loss. Returns a status for reporting. `proceed` and `will_yield`:
    see `build_step`."""
    if not rebuild_needed(db_path):
        return {"state": "current"}
    start_rebuild(db_path)
    built = build_step(db_path, service, proceed=proceed, will_yield=will_yield)
    if built.get("stopped"):
        return {"state": "building", "built": built}
    report = validate_build(db_path)
    if report.ready and not report.content_loss:
        try:
            switch_to_build(db_path)
            return {"state": "switched", "built": built}
        except SwitchRefused as refused:  # a file changed meanwhile (G1.3): rebuilt next step, then switched
            report = refused.report
    state = "awaiting_decision" if report.ready else "building"
    return {"state": state, "built": built, "waiting": len(report.waiting), "unavailable": len(report.unavailable),
            "content_loss": report.content_loss, "loss_reasons": report.loss_reasons,
            "consequences": report.describe_loss(), "problems": report.problems}
