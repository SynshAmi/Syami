"""Reconcile LanceDB (derived) with SQLite (authoritative) (IMPLEMENTATION_PLAN S2.5, S4 M3a).

Every repair is idempotent and driven by SQLite state:

1. Finish tombstones: remove the vectors of confirmed-deleted documents, then their rows.
2. Repair projections flagged `vector_sync_pending`: copied metadata, and a new filename vector
   when the name changed (written, recorded as live, then the old row retired).
3. Remove orphans: vectors for document ids SQLite does not know.
4. Retire leftover versions: rows that are not a document's live version (e.g. after a crash
   between writing a new version and retiring the old one).
5. Re-queue processed documents whose live rows are missing.
6. Maintain the store: compact, update full-text indexes, and drop table snapshots older than
   the retention floor (SNAPSHOT_RETENTION, P-011).

If the vector store cannot be reached, nothing in SQLite is changed: an
unreachable store is uncertainty, not evidence that vectors are missing (D-020).

Every SQLite change is conditional on the state the reconciler observed (G1.3): a document published, moved
or removed after the observation is left alone, and leftovers are removed by their observed versions only.
"""
from dataclasses import dataclass
from datetime import timedelta
import logging
from typing import Any

from syami.domain.document import ContentState, ExtractionStatus
from syami.infrastructure.database.db import get_connection, index_write, init_db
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
    leftover_versions_removed: int = 0
    requeued: int = 0
    errors: int = 0


# D-016's version-retention floor: LanceDB table snapshots younger than this are kept (P-011).
SNAPSHOT_RETENTION = timedelta(seconds=1)


def reconcile(db_path=None, vector_store: Any = None, embedder: Any = None) -> ReconcileReport:
    """Repair LanceDB from SQLite. `embedder` is needed only to re-embed renamed filenames; without
    it those documents stay flagged for a later run."""
    if vector_store is None:
        from syami.application.index_registry import active_store

        vector_store = active_store(db_path)
        if vector_store is None:  # no active index yet (a first rebuild is in progress)
            return ReconcileReport()

    report = ReconcileReport()
    init_db(db_path=db_path)
    connection = get_connection(db_path=db_path)

    try:
        _finish_tombstones(connection, vector_store, report)
        try:
            summary = vector_store.version_summary()
        except VectorStoreError as error:
            report.errors += 1
            logger.warning("Reconciliation could not read the vector store (%s); skipped.", type(error).__name__)
            return report
        _repair_projections(connection, db_path, vector_store, embedder, summary, report)
        try:
            summary = vector_store.version_summary()  # repairs above wrote and retired rows
        except VectorStoreError as error:
            report.errors += 1
            logger.warning("Reconciliation could not re-read the vector store (%s).", type(error).__name__)
            return report
        documents = {row["id"]: dict(row) for row in connection.execute(
            """SELECT id, deleted_at, processing_status, content_state,
                      indexed_chunk_version, indexed_filename_version FROM documents""")}
        _remove_orphans(vector_store, summary, documents, report)
        _retire_leftovers(vector_store, summary, documents, report)
        _requeue_missing(connection, summary, documents, report)
        try:
            vector_store.maintain(SNAPSHOT_RETENTION)
        except VectorStoreError as error:
            report.errors += 1
            logger.warning("Vector store maintenance failed (%s); it runs again next cycle.", type(error).__name__)
    finally:
        connection.close()

    logger.info(
        "Reconciliation: %d tombstones finished, %d projections repaired (%d filenames re-embedded, "
        "%d waiting), %d orphans removed, %d leftover versions removed, %d re-queued, %d errors.",
        report.tombstones_finished, report.projections_repaired, report.filenames_reembedded,
        report.projections_waiting, report.orphans_removed, report.leftover_versions_removed,
        report.requeued, report.errors,
    )
    return report


def _finish_tombstones(connection, vector_store: Any, report: ReconcileReport) -> None:
    """Delete the search data of removed documents, then their rows. A document under an absence hold (S4,
    absence.py) is skipped: it may have moved, and its data is reused when it is found. Holds whose post-absence
    round is complete are ended first, which makes their documents ordinary tombstones."""
    from syami.application import absence

    absence.finalize_due(connection)
    connection.commit()
    rows = connection.execute("SELECT id FROM documents WHERE deleted_at IS NOT NULL "
                              "AND id NOT IN (SELECT document_id FROM absence_holds)").fetchall()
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


def _repair_projections(connection, db_path, vector_store: Any, embedder: Any, summary: dict,
                        report: ReconcileReport) -> None:
    """Bring flagged documents' LanceDB copies in line with SQLite.

    The copied metadata is always rewritten. The filename vector is recomputed only when the live
    filename text differs from SQLite's, so a move or a touched file costs no embedding work. A new
    filename row is written, recorded as live, and only then are older ones retired. The flag is
    cleared only after every required write has succeeded.
    """
    rows = connection.execute(
        """
        SELECT id, filename, extension, size, created_at, modified_at,
               indexed_chunk_version, indexed_filename_version
        FROM documents
        WHERE vector_sync_pending = 1 AND deleted_at IS NULL
        """
    ).fetchall()
    for row in rows:
        expected = projection(row["filename"], row["extension"], row["size"], row["created_at"], row["modified_at"])
        copied = {key: expected[key] for key in PROJECTION_COLUMNS}
        live_name = row["indexed_filename_version"]
        names = summary.get(row["id"], {}).get("filenames", {})
        renamed = live_name is not None and names.get(live_name, {}).get("filename_text") != expected["filename_text"]
        try:
            with index_write(db_path, [row["id"]]) as included:
                if not included:  # left out or removed meanwhile
                    continue
                vector_store.update_document_metadata(row["id"], copied)
            if renamed and embedder is None:
                report.projections_waiting += 1  # the flag stays until the filename is re-embedded
                continue
            if renamed:
                vector = embedder.embed_text(expected["filename_text"])
                with index_write(db_path, [row["id"]]) as included:
                    if not included:  # left out or removed meanwhile
                        continue
                    version = vector_store.write_filename(row["id"], {
                        "document_id": row["id"], "filename_text": expected["filename_text"],
                        "filename_vector": vector, **copied,
                    })
                recorded = connection.execute(
                    "UPDATE documents SET indexed_filename_version = ?, vector_sync_pending = 0 "
                    "WHERE id = ? AND indexed_filename_version IS ? AND deleted_at IS NULL",
                    (version, row["id"], live_name),
                ).rowcount
                connection.commit()
                if not recorded:  # published or removed meanwhile: drop only the row written here
                    vector_store.retire_version(row["id"], version)
                    continue
                report.filenames_reembedded += 1
                vector_store.retire(row["id"], row["indexed_chunk_version"], version)
            else:
                connection.execute("UPDATE documents SET vector_sync_pending = 0 "
                                   "WHERE id = ? AND indexed_filename_version IS ? AND deleted_at IS NULL",
                                   (row["id"], live_name))
                connection.commit()
        except Exception as error:  # store or model failure: keep the flag (or leftovers) for the next run
            report.errors += 1
            logger.warning("Projection %s not repaired (%s).", row["id"], type(error).__name__)
            continue
        report.projections_repaired += 1


def _remove_orphans(vector_store: Any, summary: dict, documents: dict, report: ReconcileReport) -> None:
    for orphan_id in sorted(set(summary) - set(documents)):
        try:
            vector_store.delete_document(orphan_id)
            report.orphans_removed += 1
        except VectorStoreError as error:
            report.errors += 1
            logger.warning("Could not remove orphan vectors %s (%s).", orphan_id, type(error).__name__)


def _retire_leftovers(vector_store: Any, summary: dict, documents: dict, report: ReconcileReport) -> None:
    """Remove row versions that are not live, e.g. after a crash between writing and retiring."""
    for document_id, stored in sorted(summary.items()):
        document = documents.get(document_id)
        if document is None or document["deleted_at"] is not None:
            continue
        live_chunks, live_name = document["indexed_chunk_version"], document["indexed_filename_version"]
        extra_chunks = set(stored["chunks"]) - {live_chunks}
        extra_names = set(stored["filenames"]) - {live_name}
        if not (extra_chunks or extra_names):
            continue
        try:
            vector_store.retire_versions(document_id, extra_chunks, extra_names)
            report.leftover_versions_removed += len(extra_chunks | extra_names)
        except VectorStoreError as error:
            report.errors += 1
            logger.warning("Could not retire old versions of %s (%s).", document_id, type(error).__name__)


def _requeue_missing(connection, summary: dict, documents: dict, report: ReconcileReport) -> None:
    """Re-queue processed documents whose live rows are missing from the vector store. A file found by name only
    (unsupported or unread, D-122) whose filename row is missing loses its recorded version instead: the name
    step (names.py) writes a new row, without reading the file."""
    for document_id, document in sorted(documents.items()):
        if document["deleted_at"] is not None:
            continue
        if (document["processing_status"] in (ExtractionStatus.UNSUPPORTED.value, ExtractionStatus.FAILED.value)
                and document["indexed_chunk_version"] is None and document["indexed_filename_version"] is not None
                and document["indexed_filename_version"] not in summary.get(document_id, {}).get("filenames", {})):
            report.requeued += connection.execute(
                "UPDATE documents SET indexed_filename_version = NULL WHERE id = ? AND deleted_at IS NULL "
                "AND indexed_chunk_version IS NULL AND indexed_filename_version IS ?",
                (document_id, document["indexed_filename_version"])).rowcount
            continue
        if document["processing_status"] != ExtractionStatus.COMPLETED.value:
            continue
        stored = summary.get(document_id, {"chunks": {}, "filenames": {}})
        chunks_missing = (document["content_state"] == ContentState.CONTENT_INDEXED.value
                          and document["indexed_chunk_version"] not in stored["chunks"])
        name_missing = (document["indexed_filename_version"] is not None
                        and document["indexed_filename_version"] not in stored["filenames"])
        if not (chunks_missing or name_missing):
            continue
        requeued = connection.execute(
            """
            UPDATE documents
            SET processing_status = ?,
                content_state = NULL,
                indexed_content_hash = NULL,
                indexed_chunk_version = NULL,
                indexed_filename_version = NULL,
                attempt_count = 0,
                next_attempt_at = NULL
            WHERE id = ? AND processing_status = ? AND deleted_at IS NULL
              AND indexed_chunk_version IS ? AND indexed_filename_version IS ?
            """,
            (ExtractionStatus.PENDING.value, document_id, ExtractionStatus.COMPLETED.value,
             document["indexed_chunk_version"], document["indexed_filename_version"]),
        ).rowcount
        report.requeued += requeued
    connection.commit()
