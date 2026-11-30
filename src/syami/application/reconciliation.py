"""Reconcile LanceDB (derived) with SQLite (authoritative) (IMPLEMENTATION_PLAN S2.5).

Every repair is idempotent and driven by SQLite state:

1. Finish tombstones: remove the vectors of confirmed-deleted documents, then
   their rows.
2. Repair projections flagged `vector_sync_pending` after a failed update.
3. Remove orphans: vectors for document ids SQLite does not know.
4. Re-queue documents SQLite records as content-indexed but whose vectors are
   missing.

If the vector store cannot be reached, nothing in SQLite is changed: an
unreachable store is uncertainty, not evidence that vectors are missing (D-020).
"""
from dataclasses import dataclass
import logging
from typing import Any

from syami.domain.document import ContentState, ExtractionStatus
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.vector.errors import VectorStoreError
from syami.infrastructure.vector.schema import PROJECTION_COLUMNS, projection


logger = logging.getLogger(__name__)


@dataclass
class ReconcileReport:
    tombstones_finished: int = 0
    projections_repaired: int = 0
    filenames_reembedded: int = 0
    projections_waiting: int = 0  # need a new filename vector but no embedder was given
    orphans_removed: int = 0
    requeued: int = 0
    errors: int = 0


def reconcile(db_path=None, vector_store: Any = None, embedder: Any = None) -> ReconcileReport:
    """Repair LanceDB from SQLite. `embedder` is needed only to re-embed renamed filenames; without
    it those documents stay flagged for a later run."""
    if vector_store is None:
        from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

        vector_store = LanceDBVectorStore()

    report = ReconcileReport()
    init_db(db_path=db_path)
    connection = get_connection(db_path=db_path)

    try:
        _finish_tombstones(connection, vector_store, report)
        _repair_projections(connection, vector_store, embedder, report)

        try:
            vector_ids = vector_store.list_document_ids()
        except VectorStoreError as error:
            report.errors += 1
            logger.warning("Reconciliation could not list vector ids (%s); skipped.", type(error).__name__)
            return report

        known_ids = {row["id"] for row in connection.execute("SELECT id FROM documents")}
        for orphan_id in sorted(vector_ids - known_ids):
            try:
                vector_store.delete_document(orphan_id)
                report.orphans_removed += 1
            except VectorStoreError as error:
                report.errors += 1
                logger.warning("Could not remove orphan vectors %s (%s).", orphan_id, type(error).__name__)

        indexed = connection.execute(
            """
            SELECT id FROM documents
            WHERE deleted_at IS NULL
              AND processing_status = ?
              AND content_state = ?
            """,
            (ExtractionStatus.COMPLETED.value, ContentState.CONTENT_INDEXED.value),
        ).fetchall()
        for row in indexed:
            if row["id"] in vector_ids:
                continue
            connection.execute(
                """
                UPDATE documents
                SET processing_status = ?,
                    content_state = NULL,
                    indexed_content_hash = NULL,
                    attempt_count = 0,
                    next_attempt_at = NULL
                WHERE id = ?
                """,
                (ExtractionStatus.PENDING.value, row["id"]),
            )
            report.requeued += 1
        connection.commit()

    finally:
        connection.close()

    logger.info(
        "Reconciliation: %d tombstones finished, %d projections repaired, "
        "%d orphans removed, %d re-queued, %d errors.",
        report.tombstones_finished,
        report.projections_repaired,
        report.orphans_removed,
        report.requeued,
        report.errors,
    )
    return report


def _finish_tombstones(connection, vector_store: Any, report: ReconcileReport) -> None:
    rows = connection.execute("SELECT id FROM documents WHERE deleted_at IS NOT NULL").fetchall()
    for row in rows:
        try:
            vector_store.delete_document(row["id"])
        except VectorStoreError as error:
            report.errors += 1
            logger.warning("Tombstone %s kept (%s).", row["id"], type(error).__name__)
            continue
        connection.execute("DELETE FROM documents WHERE id = ? AND deleted_at IS NOT NULL", (row["id"],))
        connection.commit()
        report.tombstones_finished += 1


def _repair_projections(connection, vector_store: Any, embedder: Any, report: ReconcileReport) -> None:
    """Bring flagged documents' LanceDB copies in line with SQLite.

    The copied metadata is always rewritten. The filename vector is recomputed only when the stored
    filename text differs from SQLite's, so a move or a touched file costs no embedding work. The
    flag is cleared only after every required write has succeeded.
    """
    rows = connection.execute(
        """
        SELECT id, filename, extension, size, created_at, modified_at
        FROM documents
        WHERE vector_sync_pending = 1 AND deleted_at IS NULL
        """
    ).fetchall()
    for row in rows:
        expected = projection(row["filename"], row["extension"], row["size"], row["created_at"], row["modified_at"])
        copied = {key: expected[key] for key in PROJECTION_COLUMNS}
        try:
            stored = vector_store.filename_texts(row["id"])
            renamed = bool(stored) and set(stored) != {expected["filename_text"]}
            if renamed and embedder is None:
                vector_store.update_document_metadata(row["id"], copied)
                report.projections_waiting += 1  # the flag stays until the filename is re-embedded
                continue
            if renamed:
                vector = embedder.embed_text(expected["filename_text"])
                vector_store.replace_filename(row["id"], {
                    "document_id": row["id"], "filename_text": expected["filename_text"],
                    "filename_vector": vector, **copied,
                })
                report.filenames_reembedded += 1
            vector_store.update_document_metadata(row["id"], copied)
        except Exception as error:  # store or model failure: keep the flag for the next run
            report.errors += 1
            logger.warning("Projection %s not repaired (%s).", row["id"], type(error).__name__)
            continue
        connection.execute("UPDATE documents SET vector_sync_pending = 0 WHERE id = ?", (row["id"],))
        connection.commit()
        report.projections_repaired += 1
