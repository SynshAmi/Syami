"""Separate-index rebuild for embedding-model or layout changes (S4 M3b; D-050).

The active index keeps serving searches while a new index is built in its own folder. Progress is
kept per file in `rebuild_items`; the `documents` state columns keep describing the active index
until the switch. The switch happens only after validation passes, in one SQLite transaction. If
any file would lose content search, the switch waits for an explicit decision
(`accept_content_loss=True`). The previous index is kept until the owner discards it.

While a build is in progress, normal content processing pauses (the scheduler skips it): with a
model change, it would otherwise write vectors from the new model into the old index. Scans
continue; files that change during the build are rebuilt before validation can pass.
"""
from dataclasses import dataclass, field
import logging
import time
from typing import Any

from syami.application.documents.lifecycle import MAX_ATTEMPTS, retry_delay_seconds
from syami.application.documents.processing import DOCUMENT_COLUMNS, DocumentProcessingService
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
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.runtime.paths import LANCEDB_DIRNAME
from syami.infrastructure.vector.errors import VectorStoreError
from syami.infrastructure.vector.filters import Condition
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

logger = logging.getLogger(__name__)

SMOKE_SAMPLE = 20  # files whose own phrase must be found in the new index before a switch


@dataclass
class ValidationReport:
    ready: bool
    problems: list[str] = field(default_factory=list)
    waiting: list[int] = field(default_factory=list)  # still pending or source unavailable
    content_loss: list[int] = field(default_factory=list)  # searchable now, would not be after a switch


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


def build_step(db_path, service: DocumentProcessingService, batch_size: int = 50) -> dict[str, int]:
    """Build every due file of the building index (in batches) into its own folder."""
    build = index_in_state(db_path, "building")
    stats = {"done": 0, "failed": 0, "unavailable": 0}
    if build is None:
        return stats
    store = open_store(build, auto_optimize_threshold=50)
    _refresh_items(db_path, build, store)
    while True:
        connection = get_connection(db_path)
        try:
            due = [row["document_id"] for row in connection.execute(
                """SELECT document_id FROM rebuild_items WHERE index_id = :index AND (
                       status IN ('pending', 'unavailable')
                       OR (status = 'failed' AND attempt_count < :max AND next_attempt_at <= :now))
                   ORDER BY document_id LIMIT :limit""",
                {"index": build.id, "max": MAX_ATTEMPTS, "now": time.time(), "limit": batch_size})]
        finally:
            connection.close()
        if not due:
            return stats
        progressed = False
        for document_id in due:
            outcome = _build_one(db_path, build, store, service, document_id)
            stats[outcome] += 1
            progressed = progressed or outcome != "unavailable"
        if not progressed:  # only unavailable files remain: try again next cycle
            return stats


def _build_one(db_path, build: IndexRecord, store: LanceDBVectorStore, service: DocumentProcessingService,
               document_id: int) -> str:
    connection = get_connection(db_path)
    try:
        document = connection.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = ?",
                                      (document_id,)).fetchone()
        try:
            prepared = service.prepare(document)
            version = store.write_document(document_id, prepared.document_record, prepared.chunk_records)
        except (FileNotFoundError, PermissionError) as error:  # e.g. an unplugged drive: wait, no attempt used
            connection.execute("UPDATE rebuild_items SET status = 'unavailable', error = ? "
                               "WHERE index_id = ? AND document_id = ?",
                               (f"{type(error).__name__}: {error}", build.id, document_id))
            connection.commit()
            return "unavailable"
        except Exception as error:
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
        chunk_version = version if prepared.chunk_records else None
        connection.execute(
            """UPDATE rebuild_items SET status = 'done', attempt_count = 0, next_attempt_at = NULL, error = NULL,
                   signature = ?, built_content_hash = ?, chunk_version = ?, filename_version = ?,
                   content_state = ?, content_state_reason = ?, pipeline = ?
               WHERE index_id = ? AND document_id = ?""",
            (_signature(document), document["content_hash"], chunk_version, version, prepared.content_state,
             prepared.content_state_reason, prepared.pipeline, build.id, document_id))
        connection.commit()
    finally:
        connection.close()
    try:
        store.retire(document_id, chunk_version, version)
    except VectorStoreError:
        pass  # validation retires leftovers before a switch
    return "done"


def validate_build(db_path=None) -> ValidationReport:
    """Every check that must pass before the new index may become active."""
    build = index_in_state(db_path, "building")
    if build is None:
        return ValidationReport(False, ["no index is being built"])
    store = open_store(build, auto_optimize_threshold=0)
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
        if item["status"] in ("pending", "unavailable") or (
                item["status"] == "failed" and item["attempt_count"] < MAX_ATTEMPTS):
            report.waiting.append(document_id)
        elif item["status"] == "failed" or item["content_state"] != ContentState.CONTENT_INDEXED.value:
            if searchable_now:
                report.content_loss.append(document_id)
        elif item["signature"] != _signature(documents[document_id]):
            report.waiting.append(document_id)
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


def switch_to_build(db_path=None, accept_content_loss: bool = False) -> IndexRecord:
    """Make the validated new index active, in one SQLite transaction.

    Raises SwitchRefused when validation fails, or when files would lose content search and the
    owner has not accepted that. The old active index becomes `previous` and is kept.
    """
    report = validate_build(db_path)
    if not report.ready or (report.content_loss and not accept_content_loss):
        if report.content_loss and not accept_content_loss:
            report.problems.append(f"{len(report.content_loss)} file(s) would lose content search")
        raise SwitchRefused(report)
    build = index_in_state(db_path, "building")
    assert build is not None
    now = time.time()
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN")
        connection.execute("UPDATE vector_indexes SET state = 'previous', retired_at = ? WHERE state = 'active'", (now,))
        connection.execute("UPDATE vector_indexes SET state = 'active', activated_at = ? WHERE id = ?", (now, build.id))
        for item in connection.execute("SELECT * FROM rebuild_items WHERE index_id = ?", (build.id,)).fetchall():
            if item["status"] == "done":
                connection.execute(
                    """UPDATE documents SET processing_status = ?, processing_error = NULL, attempt_count = 0,
                           next_attempt_at = NULL, indexed_content_hash = ?, content_state = ?,
                           content_state_reason = ?, indexed_chunk_version = ?, indexed_filename_version = ?,
                           indexed_pipeline = ?, vector_sync_pending = 0
                       WHERE id = ?""",
                    (ExtractionStatus.COMPLETED.value, item["built_content_hash"], item["content_state"],
                     item["content_state_reason"], item["chunk_version"], item["filename_version"], item["pipeline"],
                     item["document_id"]))
            else:  # accepted loss: no rows in the new index; normal processing keeps retrying
                connection.execute(
                    """UPDATE documents SET processing_status = ?, processing_error = ?, attempt_count = 0,
                           next_attempt_at = NULL, indexed_content_hash = NULL, content_state = ?,
                           content_state_reason = 'rebuild_failed', indexed_chunk_version = NULL,
                           indexed_filename_version = NULL, indexed_pipeline = NULL, vector_sync_pending = 0
                       WHERE id = ?""",
                    (ExtractionStatus.PENDING.value, item["error"], ContentState.METADATA_ONLY.value,
                     item["document_id"]))
        # Files of other types have no rows in any index; nothing to carry.
        connection.execute("DELETE FROM rebuild_items WHERE index_id = ?", (build.id,))
        connection.execute("COMMIT")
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


def maintain_indexes(db_path, service: DocumentProcessingService) -> dict[str, Any]:
    """One scheduler step: start a build when the code needs a new index, advance it, and switch
    when validation passes with no content loss. Returns a status for reporting."""
    if not rebuild_needed(db_path):
        return {"state": "current"}
    start_rebuild(db_path)
    built = build_step(db_path, service)
    report = validate_build(db_path)
    if report.ready and not report.content_loss:
        switch_to_build(db_path)
        return {"state": "switched", "built": built}
    state = "awaiting_decision" if report.ready else "building"
    return {"state": state, "built": built, "waiting": len(report.waiting),
            "content_loss": report.content_loss, "problems": report.problems}
