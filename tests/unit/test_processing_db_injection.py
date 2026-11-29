"""IMPLEMENTATION_PLAN S1.4: processing components use an injected database
path instead of a hard-coded default."""
from syami.application.documents.worker import DocumentProcessingWorker
from syami.domain.document import ExtractionStatus
from syami.infrastructure.database.db import get_connection, init_db


class NullProcessingService:
    def __init__(self):
        self.processed = []

    def process_document(self, document_id):
        self.processed.append(document_id)
        return None


def _insert_pending(db_path, path):
    connection = get_connection(db_path)
    try:
        connection.execute(
            """
            INSERT INTO documents (path, filename, extension, size, created_at, modified_at, processing_status)
            VALUES (?, ?, '.txt', 1, 1.0, 1.0, ?)
            """,
            (path, path.rsplit("\\", 1)[-1], ExtractionStatus.PENDING.value),
        )
        connection.commit()
    finally:
        connection.close()


def test_worker_claims_from_the_injected_database(tmp_path, syami_home):
    db_path = tmp_path / "injected.db"
    init_db(db_path=db_path)
    _insert_pending(db_path, "c:\\docs\\a.txt")

    service = NullProcessingService()
    worker = DocumentProcessingWorker(processing_service=service, db_path=db_path)
    stats = worker.run_once(batch_size=5)

    assert stats["claimed"] == 1
    assert len(service.processed) == 1
    # The default data root was never created.
    assert not (syami_home / "syami.db").exists()


def test_processing_service_reads_the_injected_database(tmp_path):
    from syami.application.documents.processing import DocumentProcessingService

    db_path = tmp_path / "injected.db"
    init_db(db_path=db_path)
    _insert_pending(db_path, "c:\\docs\\a.unsupportedext")

    service = DocumentProcessingService(embedder=object(), vector_store=object(), db_path=db_path)
    assert service.process_document(1) is None  # no extractor for this type

    connection = get_connection(db_path)
    try:
        status = connection.execute("SELECT processing_status FROM documents WHERE id = 1").fetchone()[0]
    finally:
        connection.close()
    assert status == ExtractionStatus.UNSUPPORTED.value
