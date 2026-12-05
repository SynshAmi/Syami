from collections.abc import Callable
from dataclasses import dataclass, replace
import logging
import math
from pathlib import Path
import time
from typing import Any

from syami.application.documents.chunker import CHUNKER_VERSION, DocumentChunker
from syami.application.documents.lifecycle import (
    UNAVAILABLE_RETRY_SECONDS,
    is_embedding_model_missing,
    uses_no_attempt,
    retry_delay_seconds,
)
from syami.domain.document import (
    CONTENT_INDEXED_EXTENSIONS,
    FORMAT_FAMILIES,
    LIMIT_REASONS,
    ContentState,
    ExtractionStatus,
    NoIndexableText,
    ProcessedDocument,
)
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.documents.registry import build_processors, extract_with
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder
from syami.infrastructure.filesystem.cloud import CloudOnlyFile, ensure_local
from syami.infrastructure.filesystem.hasher import calculate_file_hash
from syami.infrastructure.vector.errors import VectorStoreError
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
from syami.infrastructure.vector.schema import EMBEDDING_DIMENSIONS, filename_text


logger = logging.getLogger(__name__)

# Version of each extractor family's output (FORMAT_FAMILIES). Bump one when an extractor change
# alters the text it produces: files of that family are then reprocessed in place (D-050).
# 2 (D-051): PDF locked/scanned states; Word tables, headers and footers; PowerPoint groups, tables
# and notes; text encodings.
EXTRACTOR_VERSIONS = {"image": 1, "pdf": 3, "docx": 3, "pptx": 3, "text": 2, "html": 1, "rtf": 1, "notebook": 1, "email": 1,
                      "xlsx": 1, "xls": 1, "csv": 1, "odf": 1, "epub": 1}
# docx and pptx 3 (S7b, D-058): password-protected files are `encrypted` instead of failures, and
# the macro-enabled, template and slideshow variants are read. Existing files are reprocessed in
# place (D-050); embedding reuse (D-053) makes an unchanged result free to re-record.


def pipeline_version(extension: str) -> str:
    """The compatible-change version of a file's rows: chunker plus that format's extractor."""
    return f"chunker={CHUNKER_VERSION};extractor={EXTRACTOR_VERSIONS[FORMAT_FAMILIES[extension.lower()]]}"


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
    embedded: int = 0  # texts sent to the embedding model (chunks and filename)
    reused: int = 0  # texts whose stored vector was reused instead
    # True when nothing was written because the file is unchanged and the new attempt stopped at a
    # resource limit: the earlier extraction stays live (D-054).
    kept_previous: bool = False


@dataclass(frozen=True)
class ReuseSource:
    """Where a document's existing vectors may be read from: the live versions of its rows in the
    index the new rows are written to. Either version may be None (nothing stored)."""
    store: Any
    chunk_version: int | None
    filename_version: int | None


def _valid_vector(vector: Any) -> bool:
    return (isinstance(vector, (list, tuple)) and len(vector) == EMBEDDING_DIMENSIONS
            and all(isinstance(x, float) and math.isfinite(x) for x in vector))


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
        isolated_extractor: Callable[[int, str], ProcessedDocument] | None = None,
    ):
        # None means the configured data root (D-022).
        self._db_path = db_path
        self._hash_file = file_hasher
        # In-process extractors (tests and tools may replace one). With `isolated_extractor`
        # (isolation.IsolatedExtractor, used by the scheduler), extraction runs in a child process
        # with a time limit instead; the same limits apply in both (registry.extract_with).
        self._processors = build_processors()
        self._isolated_extractor = isolated_extractor

        if set(self._processors) != CONTENT_INDEXED_EXTENSIONS or set(EXTRACTOR_VERSIONS) != set(FORMAT_FAMILIES.values()):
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

    def _reusable(self, source: ReuseSource | None, document_id: int
                  ) -> tuple[dict[str, list[float]], tuple[str, list[float]] | None]:
        """Stored vectors that may stand in for embedding the same text again.

        Only from the index the new rows go to, and only when that index's model and this
        embedder's model are both known and equal: a vector depends only on its text and the model
        (S4 M3c). Any read problem means nothing is reused, never that processing fails.
        """
        if source is None:
            return {}, None
        index_model = getattr(source.store, "model_id", None)
        model = getattr(self._embedder, "model_id", None)
        if index_model is None or model is None or index_model != model:
            return {}, None
        try:
            chunks = (source.store.chunk_embeddings(document_id, source.chunk_version)
                      if source.chunk_version is not None else {})
            name = (source.store.filename_embedding(document_id, source.filename_version)
                    if source.filename_version is not None else None)
        except (VectorStoreError, AttributeError) as error:
            logger.warning("Stored vectors of document %s could not be read (%s); embedding all text.",
                           document_id, type(error).__name__)
            return {}, None
        chunks = {text: list(vector) for text, vector in chunks.items() if _valid_vector(vector)}
        if name is not None and not _valid_vector(name[1]):
            name = None
        return chunks, (name[0], list(name[1])) if name is not None else None

    def prepare(self, document, reuse: ReuseSource | None = None) -> PreparedDocument:
        """Extract, check the file is unchanged since the scan, chunk and embed one document.

        `document` is a SQLite row with DOCUMENT_COLUMNS. With `reuse`, chunk texts (and the
        filename text) identical to ones already stored for this document take their stored vector;
        only new or changed texts are embedded, each distinct text once. Writes nothing.
        """
        extension = Path(document["path"]).suffix.lower()
        no_text_reason = None
        ensure_local(document["path"])  # never download a cloud-only file to read it (D-094)
        try:
            if self._isolated_extractor is not None:
                processed = self._isolated_extractor(document["id"], document["path"])
            else:
                processed = extract_with(self._processors, document["id"], document["path"])
            chunks = self._chunker.chunk(processed)
        except NoIndexableText as outcome:  # locked, scanned, undecodable or over a limit: not retried
            no_text_reason, chunks = outcome.reason, []

        # Copied metadata for prefiltering (D-049); never folder paths (D-016).
        copied = {
            "extension": (document["extension"] or "").lower(),
            "size": int(document["size"]),
            "created_at": float(document["created_at"]),
            "modified_at": float(document["modified_at"]),
        }
        stored_chunks, stored_name = self._reusable(reuse, document["id"])
        missing = [text for text in dict.fromkeys(c.text for c in chunks) if text not in stored_chunks]
        fresh = dict(zip(missing, self._embedder.embed_chunks(missing))) if missing else {}
        embedded, reused = len(missing), len({c.text for c in chunks}) - len(missing)
        chunk_records = []
        if chunks:
            for chunk in chunks:
                # Position, locator and metadata always come from the new chunk; only the vector of
                # an identical text is taken from storage.
                vector = fresh[chunk.text] if chunk.text in fresh else stored_chunks[chunk.text]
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
        if stored_name is not None and stored_name[0] == name_text:
            name_vector, reused = stored_name[1], reused + 1
        else:
            name_vector, embedded = self._embedder.embed_text(name_text), embedded + 1
        document_record = {"document_id": document["id"], "filename_text": name_text,
                           "filename_vector": name_vector, **copied}

        # The chunks must describe the content SQLite records. If the file changed after the scan
        # hashed it, the extracted text is newer than that hash: write nothing (retried later).
        if self._hash_file(document["path"]) != document["content_hash"]:
            raise FileChangedDuringProcessing(
                "the file changed after it was scanned; it will be processed after the next scan")

        # A document with no extractable text (e.g. a scanned PDF) stays findable by name and
        # metadata, and says why (D-018, NO_TEXT_REASONS).
        if chunk_records:
            state, reason = ContentState.CONTENT_INDEXED.value, None
        else:
            state, reason = ContentState.METADATA_ONLY.value, no_text_reason or "no_text"
        return PreparedDocument(document_record, chunk_records, state, reason, pipeline_version(extension),
                                embedded=embedded, reused=reused)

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
            live = connection.execute(
                "SELECT indexed_chunk_version, indexed_filename_version, indexed_content_hash, content_state "
                "FROM documents WHERE id = ?", (document_id,)).fetchone()
            prepared = self.prepare(document, ReuseSource(store, live["indexed_chunk_version"],
                                                          live["indexed_filename_version"]))

            if self._keeps_previous(prepared, live, document["content_hash"]):
                # The bytes are the ones already indexed; only a resource safeguard stopped this
                # attempt (e.g. a newer extractor now reads more text than the limit). The earlier
                # extraction is still a correct description of the file, so its rows stay live and
                # nothing is written. Recording the attempted pipeline stops queue_outdated from
                # retrying the same deterministic outcome; a content change or the next extractor
                # version tries again (D-054).
                connection.execute(
                    """
                    UPDATE documents
                    SET processing_status = ?, processed_at = ?, processing_error = NULL, attempt_count = 0,
                        next_attempt_at = NULL, content_state_reason = ?, attempted_pipeline = ?
                    WHERE id = ?
                    """,
                    (ExtractionStatus.COMPLETED.value, time.time(), prepared.content_state_reason,
                     prepared.pipeline, document_id),
                )
                connection.commit()
                logger.warning("Document %s: reprocessing stopped at a limit (%s); its earlier content stays "
                               "searchable.", document_id, prepared.content_state_reason)
                return replace(prepared, chunk_records=[], content_state=ContentState.CONTENT_INDEXED.value,
                               kept_previous=True)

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
                    indexed_pipeline = ?, attempted_pipeline = ?
                WHERE id = ?
                """,
                (ExtractionStatus.COMPLETED.value, time.time(), document["content_hash"], prepared.content_state,
                 prepared.content_state_reason, chunk_version, version, prepared.pipeline, prepared.pipeline,
                 document_id),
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
    def _keeps_previous(prepared: PreparedDocument, live, content_hash: str | None) -> bool:
        """Whether a limit outcome leaves the earlier extraction live instead of replacing it:
        only for a file whose current bytes are the ones indexed, which is searchable now, and
        only for resource limits. A content verdict from a newer extractor (no text, encrypted,
        undecodable) describes the file itself and replaces the earlier rows."""
        return (not prepared.chunk_records
                and prepared.content_state_reason in LIMIT_REASONS
                and live["content_state"] == ContentState.CONTENT_INDEXED.value
                and live["indexed_chunk_version"] is not None
                and content_hash is not None
                and live["indexed_content_hash"] == content_hash)

    @staticmethod
    def _record_failure(connection, document_id: int, error: Exception) -> None:
        """Record the failure and schedule a retry. Earlier content is never lost:
        - the file changed since it was indexed: the old rows become stale (hidden, D-017);
        - the file is unchanged (a reprocess after a pipeline change failed): the old rows are
          still correct and stay searchable (D-050);
        - never indexed: the file is metadata-only.
        A source that cannot be read (unplugged drive, locked file), or an embedding model that is
        not installed (D-057), uses no attempt and is retried every UNAVAILABLE_RETRY_SECONDS, so it
        recovers when the drive returns or the model is downloaded."""
        row = connection.execute(
            "SELECT attempt_count, content_hash, indexed_content_hash, content_state, content_state_reason, extension "
            "FROM documents WHERE id = ?", (document_id,),
        ).fetchone()
        if row is None:
            return
        now = time.time()
        unavailable = uses_no_attempt(error)
        if unavailable:
            attempts, next_attempt = row["attempt_count"], now + UNAVAILABLE_RETRY_SECONDS
        else:
            attempts = row["attempt_count"] + 1
            next_attempt = now + retry_delay_seconds(attempts)
        if row["indexed_content_hash"] is None:
            reason = ("embedding_model_unavailable" if is_embedding_model_missing(error) else
                      "cloud_only" if isinstance(error, CloudOnlyFile) else
                      "source_unavailable" if unavailable else getattr(error, "reason", "extraction_failed"))
            state = ContentState.METADATA_ONLY.value
        elif row["indexed_content_hash"] == row["content_hash"]:
            state, reason = row["content_state"], row["content_state_reason"]
        else:
            state, reason = ContentState.STALE_CONTENT.value, None
        connection.execute(
            """
            UPDATE documents
            SET processing_status = ?, processing_error = ?, processed_at = ?, attempt_count = ?,
                next_attempt_at = ?, content_state = ?, content_state_reason = ?, attempted_pipeline = ?
            WHERE id = ?
            """,
            (ExtractionStatus.FAILED.value, f"{type(error).__name__}: {error}", now, attempts,
             next_attempt, state, reason, _attempted_pipeline(row["extension"]), document_id),
        )
        connection.commit()


def _attempted_pipeline(extension: str | None) -> str | None:
    extension = (extension or "").lower()
    return pipeline_version(extension) if extension in CONTENT_INDEXED_EXTENSIONS else None


def queue_outdated(db_path=None) -> int:
    """Queue files whose last processing used an older chunker or extractor (D-050):
    - completed files whose rows came from an older pipeline; their content state, hash and live
      versions are left as they are, so the old rows stay searchable until the new ones are recorded.
      Not when the current pipeline was already tried and stopped at a limit (D-054): the same bytes
      give the same outcome, so the earlier rows stay live without a retry loop;
    - failed files whose last attempt used an older pipeline (an extractor fix may now read them);
      their attempts start again. Failures under the current pipeline are left to the retry policy.
    `attempted_pipeline` is the pipeline of the latest attempt, whatever its outcome.
    """
    by_pipeline: dict[str, list[str]] = {}
    for extension in sorted(CONTENT_INDEXED_EXTENSIONS):
        by_pipeline.setdefault(pipeline_version(extension), []).append(extension)
    connection = get_connection(db_path)
    try:
        queued = 0
        for pipeline, extensions in by_pipeline.items():
            placeholders = ",".join("?" for _ in extensions)
            cursor = connection.execute(
                f"""
                UPDATE documents
                SET processing_status = ?, attempt_count = 0, next_attempt_at = NULL
                WHERE deleted_at IS NULL AND lower(extension) IN ({placeholders}) AND (
                    (processing_status = ? AND (indexed_pipeline IS NULL OR indexed_pipeline <> ?)
                        AND (attempted_pipeline IS NULL OR attempted_pipeline <> ?))
                    OR (processing_status = ? AND (attempted_pipeline IS NULL OR attempted_pipeline <> ?)))
                """,
                (ExtractionStatus.PENDING.value, *extensions, ExtractionStatus.COMPLETED.value, pipeline,
                 pipeline, ExtractionStatus.FAILED.value, pipeline),
            )
            queued += cursor.rowcount
        connection.commit()
        return queued
    finally:
        connection.close()
