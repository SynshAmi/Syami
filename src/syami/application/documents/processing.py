from collections.abc import Callable
from dataclasses import dataclass
import logging
from pathlib import Path
import time
from typing import Any

from syami.application.documents.chunker import CHUNKER_VERSION, DocumentChunker
from syami.application.documents.lifecycle import (
    UNAVAILABLE_RETRY_SECONDS,
    is_source_unavailable,
    retry_delay_seconds,
)
from syami.domain.document import (
    CONTENT_INDEXED_EXTENSIONS,
    ContentState,
    ExtractionStatus,
    ProcessedDocument,
)
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.documents.docx_processor import DOCXProcessor
from syami.infrastructure.documents.pdf_processor import PDFProcessor
from syami.infrastructure.documents.pptx_processor import PPTXProcessor
from syami.infrastructure.documents.text_processor import TextProcessor
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder
from syami.infrastructure.filesystem.hasher import calculate_file_hash
from syami.infrastructure.vector.errors import VectorStoreError
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
from syami.infrastructure.vector.schema import filename_text


logger = logging.getLogger(__name__)

# Version of each extractor's output. Bump one when an extractor change alters the text it
# produces: files of that type are then reprocessed in place (D-050).
EXTRACTOR_VERSIONS = {".pdf": 1, ".docx": 1, ".pptx": 1, ".txt": 1, ".text": 1, ".md": 1}


def pipeline_version(extension: str) -> str:
    """The compatible-change version of a file's rows: chunker plus that format's extractor."""
    return f"chunker={CHUNKER_VERSION};extractor={EXTRACTOR_VERSIONS[extension.lower()]}"


class FileChangedDuringProcessing(RuntimeError):
    """The file's content no longer matches the hash recorded by the last scan."""


class IncompatibleIndex(RuntimeError):
    """No index to write to, or the index holds vectors from a different embedding model."""


@dataclass
class PreparedDocument:
    """Rows ready to write for one document, plus the state they establish."""
    document_record: dict[str, Any]
    chunk_records: list[dict[str, Any]]
    content_state: str
    content_state_reason: str | None
    pipeline: str


DOCUMENT_COLUMNS = "id, path, filename, extension, size, created_at, modified_at, processing_status, content_hash"


def _locator(metadata: dict) -> str:
    """Where a chunk sits in its file, e.g. "page_index=3"; empty when unknown."""
    return ";".join(f"{key}={metadata[key]}" for key in sorted(metadata) if key != "unit_type")


class DocumentProcessingService:

    def __init__(
        self,
        chunker: DocumentChunker | None = None,
        embedder: SentenceTransformerEmbedder | None = None,
        vector_store: LanceDBVectorStore | None = None,
        db_path=None,
        file_hasher: Callable[[str], str] = calculate_file_hash,
    ):
        # None means the configured data root (D-022).
        self._db_path = db_path
        self._hash_file = file_hasher
        text_processor = TextProcessor()

        self._processors = {
            ".pdf": PDFProcessor(),
            ".docx": DOCXProcessor(),
            ".pptx": PPTXProcessor(),
            ".txt": text_processor,
            ".text": text_processor,
            ".md": text_processor,
        }

        if set(self._processors) != CONTENT_INDEXED_EXTENSIONS or set(EXTRACTOR_VERSIONS) != CONTENT_INDEXED_EXTENSIONS:
            raise RuntimeError("Processors and extractor versions must match CONTENT_INDEXED_EXTENSIONS.")

        self._embedder = embedder or SentenceTransformerEmbedder()
        # Chunks are measured with the embedding model's own tokenizer (S4 task 7); the lambda
        # defers loading the model until the first document is chunked.
        self._chunker = chunker or DocumentChunker(count_tokens=lambda text: self._embedder.count_tokens(text))
        # None: use the active index from the registry, resolved when a document is processed.
        self._vector_store = vector_store

    @property
    def embedder(self) -> Any:
        return self._embedder

    def _store(self) -> LanceDBVectorStore:
        store = self._vector_store
        if store is None:
            from syami.application.index_registry import active_store

            store = active_store(self._db_path)
        if store is None:
            raise IncompatibleIndex("no active index (a rebuild is in progress)")
        index_model, model = getattr(store, "model_id", None), getattr(self._embedder, "model_id", None)
        if index_model is not None and model is not None and index_model != model:
            raise IncompatibleIndex(f"the index holds {index_model} vectors; this embedder is {model}")
        return store

    def prepare(self, document) -> PreparedDocument:
        """Extract, check the file is unchanged since the scan, chunk and embed one document.

        `document` is a SQLite row with DOCUMENT_COLUMNS. Writes nothing.
        """
        extension = Path(document["path"]).suffix.lower()
        processed: ProcessedDocument = self._processors[extension].process(
            document_id=document["id"], source_path=document["path"])
        chunks = self._chunker.chunk(processed)

        # Copied metadata for prefiltering (D-049); never folder paths (D-016).
        copied = {
            "extension": (document["extension"] or "").lower(),
            "size": int(document["size"]),
            "created_at": float(document["created_at"]),
            "modified_at": float(document["modified_at"]),
        }
        chunk_records = []
        if chunks:
            embeddings = self._embedder.embed_chunks([c.text for c in chunks])
            for chunk, vector in zip(chunks, embeddings):
                chunk_records.append({
                    "document_id": document["id"],
                    "chunk_index": chunk.chunk_index,
                    "content_hash": document["content_hash"],
                    "text": chunk.text,
                    "vector": vector,
                    **copied,
                    "unit_type": str(chunk.source_metadata.get("unit_type", "")),
                    "locator": _locator(chunk.source_metadata),
                })
        name_text = filename_text(document["filename"])
        document_record = {"document_id": document["id"], "filename_text": name_text,
                           "filename_vector": self._embedder.embed_text(name_text), **copied}

        # The chunks must describe the content SQLite records. If the file changed after the scan
        # hashed it, the extracted text is newer than that hash: write nothing (retried later).
        if self._hash_file(document["path"]) != document["content_hash"]:
            raise FileChangedDuringProcessing(
                "the file changed after it was scanned; it will be processed after the next scan")

        # A document with no extractable text (e.g. a scanned PDF) stays findable by name and
        # metadata, and says so (D-018).
        if chunk_records:
            state, reason = ContentState.CONTENT_INDEXED.value, None
        else:
            state, reason = ContentState.METADATA_ONLY.value, "no_text"
        return PreparedDocument(document_record, chunk_records, state, reason, pipeline_version(extension))

    def process_document(self, document_id: int) -> ProcessedDocument | PreparedDocument | None:
        connection = get_connection(self._db_path)
        try:
            document = connection.execute(f"SELECT {DOCUMENT_COLUMNS} FROM documents WHERE id = ?",
                                          (document_id,)).fetchone()
            if document is None:
                raise ValueError(f"Document not found: {document_id}")

            if Path(document["path"]).suffix.lower() not in self._processors:
                connection.execute(
                    "UPDATE documents SET processing_status = ?, content_state = ?, processed_at = ? WHERE id = ?",
                    (ExtractionStatus.UNSUPPORTED.value, ContentState.UNSUPPORTED.value, time.time(), document_id),
                )
                connection.commit()
                return None

            store = self._store()
            prepared = self.prepare(document)

            # 1. Add the new version; the previous version stays live until SQLite says otherwise.
            version = store.write_document(document_id=document["id"], document_record=prepared.document_record,
                                           chunk_records=prepared.chunk_records)
            chunk_version = version if prepared.chunk_records else None
            connection.execute(
                """
                UPDATE documents
                SET processing_status = ?, processed_at = ?, processing_error = NULL, attempt_count = 0,
                    next_attempt_at = NULL, indexed_content_hash = ?, content_state = ?,
                    content_state_reason = ?, indexed_chunk_version = ?, indexed_filename_version = ?,
                    indexed_pipeline = ?
                WHERE id = ?
                """,
                (ExtractionStatus.COMPLETED.value, time.time(), document["content_hash"], prepared.content_state,
                 prepared.content_state_reason, chunk_version, version, prepared.pipeline, document_id),
            )
            # 2. Record the new version as live (search admits only live versions).
            connection.commit()

            # 3. Retire older versions. A failure here is harmless: the leftovers are not live,
            # so search ignores them, and the reconciler removes them.
            try:
                store.retire(document["id"], chunk_version, version)
            except VectorStoreError as error:
                logger.warning("Older vector rows of document %s were not removed (%s); the reconciler will.",
                               document["id"], type(error).__name__)
            return prepared

        except Exception as error:
            connection.rollback()
            self._record_failure(connection, document_id, error)
            raise

        finally:
            connection.close()

    @staticmethod
    def _record_failure(connection, document_id: int, error: Exception) -> None:
        """Record the failure and schedule a retry. Earlier content is never lost:
        - the file changed since it was indexed: the old rows become stale (hidden, D-017);
        - the file is unchanged (a reprocess after a pipeline change failed): the old rows are
          still correct and stay searchable (D-050);
        - never indexed: the file is metadata-only.
        A source that cannot be read (unplugged drive, locked file) uses no attempt and is retried
        every UNAVAILABLE_RETRY_SECONDS, so it recovers when the drive returns."""
        row = connection.execute(
            "SELECT attempt_count, content_hash, indexed_content_hash, content_state, content_state_reason "
            "FROM documents WHERE id = ?", (document_id,),
        ).fetchone()
        if row is None:
            return
        now = time.time()
        unavailable = is_source_unavailable(error)
        if unavailable:
            attempts, next_attempt = row["attempt_count"], now + UNAVAILABLE_RETRY_SECONDS
        else:
            attempts = row["attempt_count"] + 1
            next_attempt = now + retry_delay_seconds(attempts)
        if row["indexed_content_hash"] is None:
            reason = "source_unavailable" if unavailable else getattr(error, "reason", "extraction_failed")
            state = ContentState.METADATA_ONLY.value
        elif row["indexed_content_hash"] == row["content_hash"]:
            state, reason = row["content_state"], row["content_state_reason"]
        else:
            state, reason = ContentState.STALE_CONTENT.value, None
        connection.execute(
            """
            UPDATE documents
            SET processing_status = ?, processing_error = ?, processed_at = ?, attempt_count = ?,
                next_attempt_at = ?, content_state = ?, content_state_reason = ?
            WHERE id = ?
            """,
            (ExtractionStatus.FAILED.value, f"{type(error).__name__}: {error}", now, attempts,
             next_attempt, state, reason, document_id),
        )
        connection.commit()


def queue_outdated(db_path=None) -> int:
    """Queue processed files whose rows came from an older chunker or extractor (D-050).

    Their content state, hash and live versions are left as they are, so the old rows stay
    searchable until the new ones are recorded. Failed files are left to the retry policy.
    """
    connection = get_connection(db_path)
    try:
        queued = 0
        for extension in sorted(CONTENT_INDEXED_EXTENSIONS):
            cursor = connection.execute(
                """
                UPDATE documents
                SET processing_status = ?, attempt_count = 0, next_attempt_at = NULL
                WHERE deleted_at IS NULL AND processing_status = ? AND lower(extension) = ?
                  AND (indexed_pipeline IS NULL OR indexed_pipeline <> ?)
                """,
                (ExtractionStatus.PENDING.value, ExtractionStatus.COMPLETED.value, extension,
                 pipeline_version(extension)),
            )
            queued += cursor.rowcount
        connection.commit()
        return queued
    finally:
        connection.close()
