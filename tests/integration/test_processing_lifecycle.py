"""S2.6 processing lifecycle: lease expiry, retry with backoff, content states."""
import time

from syami.application.documents.processor import DocumentProcessor
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import (
    LEASE_SECONDS,
    MAX_ATTEMPTS,
    DocumentProcessingWorker,
)
from syami.domain.document import ContentState, ExtractionStatus, ProcessedDocument
from syami.infrastructure.database.db import get_connection, init_db


def _file(db_path, name):
    """A real file beside the database: extraction checks the source exists before reading it."""
    path = db_path.parent / name
    path.write_text("x", encoding="utf-8")
    return str(path)


def insert(db_path, path, status="pending", **extra):
    columns = {"path": path, "filename": path.rsplit("\\", 1)[-1].rsplit("/", 1)[-1], "extension": ".txt", "size": 1,
               "created_at": 1.0, "modified_at": 1.0, "processing_status": status, "content_hash": "h1"}
    columns.update(extra)
    connection = get_connection(db_path)
    try:
        cursor = connection.execute(
            f"INSERT INTO documents ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})",
            tuple(columns.values()),
        )
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def row(db_path, document_id):
    connection = get_connection(db_path)
    try:
        return dict(connection.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone())
    finally:
        connection.close()


class FailingService:
    def __init__(self, db_path):
        self.db_path = db_path

    def process_document(self, document_id):
        raise RuntimeError("extraction exploded")


def test_stuck_processing_document_is_reclaimed_after_lease(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    stale = insert(db, _file(db, "a.txt"), status="processing", processing_started_at=time.time() - LEASE_SECONDS - 5)
    fresh = insert(db, _file(db, "b.txt"), status="processing", processing_started_at=time.time())

    worker = DocumentProcessingWorker(processing_service=FailingService(db), db_path=db)
    assert worker.claim_pending_documents(batch_size=10) == [stale]


def test_failed_document_is_retried_with_backoff_then_given_up(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    document_id = insert(db, _file(db, "a.txt"))
    service = DocumentProcessingService(embedder=object(), vector_store=object(), db_path=db)
    service._processors[".txt"] = _ExplodingProcessor()
    worker = DocumentProcessingWorker(processing_service=service, db_path=db)

    stats = worker.run(batch_size=5)
    after_first = row(db, document_id)
    assert stats["failed"] == 1
    assert after_first["processing_status"] == ExtractionStatus.FAILED.value
    assert after_first["attempt_count"] == 1
    assert after_first["next_attempt_at"] > time.time()
    assert "exploded" in after_first["processing_error"]
    # Not retried before the backoff elapses.
    assert worker.claim_pending_documents(batch_size=5) == []

    for _ in range(MAX_ATTEMPTS):
        _make_retry_due(db, document_id)
        worker.run(batch_size=5)
    final = row(db, document_id)
    assert final["attempt_count"] == MAX_ATTEMPTS
    _make_retry_due(db, document_id)
    assert worker.claim_pending_documents(batch_size=5) == []  # given up


def test_document_without_text_is_metadata_only(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    document_id = insert(db, _file(db, "scan.txt"))
    store = _RecordingVectorStore()
    service = DocumentProcessingService(embedder=_FakeEmbedder(), file_hasher=lambda path: "h1", vector_store=store, db_path=db)
    service._processors[".txt"] = _EmptyProcessor()

    service.process_document(document_id)

    result = row(db, document_id)
    assert result["processing_status"] == ExtractionStatus.COMPLETED.value
    assert result["content_state"] == ContentState.METADATA_ONLY.value
    assert result["content_state_reason"] == "no_text"
    assert result["indexed_content_hash"] == "h1"


def test_successful_processing_marks_content_indexed(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    document_id = insert(db, _file(db, "a.txt"), content_state="stale_content", indexed_content_hash="old")
    service = DocumentProcessingService(embedder=_FakeEmbedder(), file_hasher=lambda path: "h1", vector_store=_RecordingVectorStore(), db_path=db)
    service._processors[".txt"] = _TextProcessor()

    service.process_document(document_id)

    result = row(db, document_id)
    assert result["content_state"] == ContentState.CONTENT_INDEXED.value
    assert result["indexed_content_hash"] == "h1"
    assert result["attempt_count"] == 0


def test_failure_keeps_stale_state_when_old_content_exists(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    document_id = insert(db, _file(db, "a.txt"), content_state="stale_content", indexed_content_hash="old")
    service = DocumentProcessingService(embedder=object(), vector_store=object(), db_path=db)
    service._processors[".txt"] = _ExplodingProcessor()

    try:
        service.process_document(document_id)
    except RuntimeError:
        pass

    result = row(db, document_id)
    assert result["content_state"] == ContentState.STALE_CONTENT.value
    assert result["indexed_content_hash"] == "old"


# --- helpers ----------------------------------------------------------------

def _make_retry_due(db_path, document_id):
    connection = get_connection(db_path)
    try:
        connection.execute("UPDATE documents SET next_attempt_at = ? WHERE id = ?", (time.time() - 1, document_id))
        connection.commit()
    finally:
        connection.close()


class _ExplodingProcessor(DocumentProcessor):
    def process(self, document_id, source_path):
        raise RuntimeError("extraction exploded")


class _EmptyProcessor(DocumentProcessor):
    def process(self, document_id, source_path):
        return ProcessedDocument(document_id=document_id, source_path=source_path, document_type="text", title="scan", units=[])


class _TextProcessor(DocumentProcessor):
    def process(self, document_id, source_path):
        from syami.domain.document import ContentUnit

        return ProcessedDocument(
            document_id=document_id, source_path=source_path, document_type="text", title="a",
            units=[ContentUnit(text="hello kalman", unit_type="line", unit_index=1)],
        )


class _FakeEmbedder:
    def count_tokens(self, text):
        return len(text.split())

    def embed_chunks(self, texts):
        return [[0.0] * 384 for _ in texts]

    def embed_text(self, text):
        return [0.0] * 384


class _RecordingVectorStore:
    def __init__(self):
        self.replaced = []

    def write_document(self, document_id, document_record, chunk_records):
        self.replaced.append((document_id, len(chunk_records)))
        return 1

    def retire(self, document_id, chunk_version, filename_version):
        pass
