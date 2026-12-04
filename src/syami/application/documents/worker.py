import logging
import time

from syami.application.documents.lifecycle import LEASE_SECONDS, MAX_ATTEMPTS
from syami.application.documents.processing import DocumentProcessingService
from syami.domain.document import ExtractionStatus
from syami.infrastructure.database.db import get_connection


logger = logging.getLogger(__name__)


class DocumentProcessingWorker:

    def __init__(
        self,
        processing_service: DocumentProcessingService | None = None,
        db_path=None,
    ):
        # None means the configured data root (D-022).
        self._db_path = db_path
        self._processing_service = (
            processing_service or DocumentProcessingService(db_path=db_path)
        )

    def claim_pending_documents(
        self,
        batch_size: int = 10,
    ) -> list[int]:

        if batch_size <= 0:
            return []

        connection = get_connection(self._db_path)
        now = time.time()

        try:
            # Claimable: pending; abandoned by a crashed worker (lease expired);
            # or failed with a retry due and attempts remaining (S2.6).
            cursor = connection.execute(
                """
                WITH candidate_docs AS (
                    SELECT id
                    FROM documents
                    WHERE deleted_at IS NULL
                      AND (
                          processing_status = :pending
                          OR (processing_status = :processing
                              AND processing_started_at < :lease_cutoff)
                          OR (processing_status = :failed
                              AND attempt_count < :max_attempts
                              AND next_attempt_at IS NOT NULL
                              AND next_attempt_at <= :now)
                      )
                    -- The active workspace's files first (D-094), then the rest in order.
                    ORDER BY CASE WHEN EXISTS (
                        SELECT 1 FROM workspace_roots r
                        JOIN meta m ON m.key = 'active_workspace' AND r.workspace_id = CAST(m.value AS INTEGER)
                        WHERE substr(documents.path, 1, length(rtrim(r.path, '\\')) + 1) = rtrim(r.path, '\\') || '\\'
                    ) THEN 0 ELSE 1 END, id ASC
                    LIMIT :batch_size
                )
                UPDATE documents
                SET
                    processing_status = :processing,
                    processing_started_at = :now
                WHERE id IN (SELECT id FROM candidate_docs)
                RETURNING id
                """,
                {
                    "pending": ExtractionStatus.PENDING.value,
                    "processing": ExtractionStatus.PROCESSING.value,
                    "failed": ExtractionStatus.FAILED.value,
                    "lease_cutoff": now - LEASE_SECONDS,
                    "max_attempts": MAX_ATTEMPTS,
                    "now": now,
                    "batch_size": batch_size,
                },
            )

            rows = cursor.fetchall()
            connection.commit()

            return [row["id"] for row in rows]

        finally:
            connection.close()

    def process_claimed_documents(
        self,
        document_ids: list[int],
    ) -> dict[str, int]:

        stats = {
            "claimed": len(document_ids),
            "completed": 0,
            "unsupported": 0,
            "failed": 0,
        }

        for document_id in document_ids:
            try:
                result = self._processing_service.process_document(
                    document_id=document_id
                )

                if result is None:
                    stats["unsupported"] += 1
                else:
                    stats["completed"] += 1

            except Exception as error:
                # One document's failure must not stop the batch. The service has
                # already recorded the failure and its message in SQLite.
                stats["failed"] += 1
                logger.warning(
                    "Processing failed for document %s (%s).",
                    document_id,
                    type(error).__name__,
                )

        return stats

    def run_once(
        self,
        batch_size: int = 10,
    ) -> dict[str, int]:

        claimed_ids = self.claim_pending_documents(batch_size=batch_size)

        if not claimed_ids:
            return {
                "claimed": 0,
                "completed": 0,
                "unsupported": 0,
                "failed": 0,
            }

        return self.process_claimed_documents(claimed_ids)

    def run(
        self,
        batch_size: int = 10,
    ) -> dict[str, int]:

        total_stats = {
            "claimed": 0,
            "completed": 0,
            "unsupported": 0,
            "failed": 0,
        }

        while True:
            batch_stats = self.run_once(batch_size=batch_size)

            if batch_stats["claimed"] == 0:
                break

            total_stats["claimed"] += batch_stats["claimed"]
            total_stats["completed"] += batch_stats["completed"]
            total_stats["unsupported"] += batch_stats["unsupported"]
            total_stats["failed"] += batch_stats["failed"]

        return total_stats
