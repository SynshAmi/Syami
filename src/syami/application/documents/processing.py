from collections.abc import Callable
import logging
from pathlib import Path
import time

from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.lifecycle import retry_delay_seconds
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


class FileChangedDuringProcessing(RuntimeError):
    """The file's content no longer matches the hash recorded by the last scan."""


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

        if set(self._processors) != CONTENT_INDEXED_EXTENSIONS:
            raise RuntimeError("Registered processors must match CONTENT_INDEXED_EXTENSIONS.")

        self._embedder = embedder or SentenceTransformerEmbedder()
        # Chunks are measured with the embedding model's own tokenizer (S4 task 7); the lambda
        # defers loading the model until the first document is chunked.
        self._chunker = chunker or DocumentChunker(count_tokens=lambda text: self._embedder.count_tokens(text))
        self._vector_store = vector_store or LanceDBVectorStore()

    def process_document(
        self,
        document_id: int,
    ) -> ProcessedDocument | None:

        connection = get_connection(self._db_path)

        try:
            document = connection.execute(
                """
                SELECT
                    id,
                    path,
                    filename,
                    extension,
                    size,
                    created_at,
                    modified_at,
                    processing_status,
                    content_hash
                FROM documents
                WHERE id = ?
                """,
                (document_id,),
            ).fetchone()

            if document is None:
                raise ValueError(
                    f"Document not found: {document_id}"
                )

            extension = Path(document["path"]).suffix.lower()

            processor = self._processors.get(extension)

            if processor is None:
                connection.execute(
                    """
                    UPDATE documents
                    SET
                        processing_status = ?,
                        content_state = ?,
                        processed_at = ?
                    WHERE id = ?
                    """,
                    (
                        ExtractionStatus.UNSUPPORTED.value,
                        ContentState.UNSUPPORTED.value,
                        time.time(),
                        document_id,
                    ),
                )

                connection.commit()

                return None

            processed_document = processor.process(
                document_id=document["id"],
                source_path=document["path"],
            )

            chunks = self._chunker.chunk(processed_document)

            # Copied metadata for prefiltering (D-049); never folder paths (D-016).
            copied = {
                "extension": (document["extension"] or "").lower(),
                "size": int(document["size"]),
                "created_at": float(document["created_at"]),
                "modified_at": float(document["modified_at"]),
            }

            chunk_records = []
            if chunks:
                texts = [c.text for c in chunks]
                embeddings = self._embedder.embed_chunks(texts)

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
            document_record = {
                "document_id": document["id"],
                "filename_text": name_text,
                "filename_vector": self._embedder.embed_text(name_text),
                **copied,
            }

            # The chunks must describe the content SQLite records. If the file changed after the
            # scan hashed it, the extracted text is newer than that hash: write nothing and leave
            # the file to the next scan (it is retried under the normal policy).
            if self._hash_file(document["path"]) != document["content_hash"]:
                raise FileChangedDuringProcessing(
                    "the file changed after it was scanned; it will be processed after the next scan"
                )

            # 1. Add the new version; the previous version stays live until SQLite says otherwise.
            version = self._vector_store.write_document(
                document_id=document["id"],
                document_record=document_record,
                chunk_records=chunk_records,
            )
            chunk_version = version if chunk_records else None

            # A document with no extractable text (e.g. a scanned PDF) stays
            # findable by name and metadata, and says so (D-018).
            if chunk_records:
                content_state, reason = ContentState.CONTENT_INDEXED.value, None
            else:
                content_state, reason = ContentState.METADATA_ONLY.value, "no_text"

            connection.execute(
                """
                UPDATE documents
                SET
                    processing_status = ?,
                    processed_at = ?,
                    processing_error = NULL,
                    attempt_count = 0,
                    next_attempt_at = NULL,
                    indexed_content_hash = ?,
                    content_state = ?,
                    content_state_reason = ?,
                    indexed_chunk_version = ?,
                    indexed_filename_version = ?
                WHERE id = ?
                """,
                (
                    ExtractionStatus.COMPLETED.value,
                    time.time(),
                    document["content_hash"],
                    content_state,
                    reason,
                    chunk_version,
                    version,
                    document_id,
                ),
            )

            # 2. Record the new version as live (search admits only live versions).
            connection.commit()

            # 3. Retire older versions. A failure here is harmless: the leftovers are not live,
            # so search ignores them, and the reconciler removes them.
            try:
                self._vector_store.retire(document["id"], chunk_version, version)
            except VectorStoreError as error:
                logger.warning(
                    "Older vector rows of document %s were not removed (%s); the reconciler will.",
                    document["id"], type(error).__name__,
                )

            return processed_document

        except Exception as error:
            # Record the failure, schedule a retry with backoff, and keep any
            # earlier content: it becomes stale, not lost (D-017).
            connection.rollback()
            row = connection.execute(
                "SELECT attempt_count, indexed_content_hash FROM documents WHERE id = ?",
                (document_id,),
            ).fetchone()
            if row is not None:
                attempts = row["attempt_count"] + 1
                now = time.time()
                if row["indexed_content_hash"] is not None:
                    content_state, reason = ContentState.STALE_CONTENT.value, None
                else:
                    content_state, reason = ContentState.METADATA_ONLY.value, "extraction_failed"
                connection.execute(
                    """
                    UPDATE documents
                    SET
                        processing_status = ?,
                        processing_error = ?,
                        processed_at = ?,
                        attempt_count = ?,
                        next_attempt_at = ?,
                        content_state = ?,
                        content_state_reason = ?
                    WHERE id = ?
                    """,
                    (
                        ExtractionStatus.FAILED.value,
                        f"{type(error).__name__}: {error}",
                        now,
                        attempts,
                        now + retry_delay_seconds(attempts),
                        content_state,
                        reason,
                        document_id,
                    ),
                )
                connection.commit()

            raise

        finally:
            connection.close()