from collections.abc import Callable
from dataclasses import dataclass, replace
import logging
import math
import os
from pathlib import Path
import time
from typing import Any

from syami.application.documents import activity
from syami.application.documents.chunker import CHUNKER_VERSION, DocumentChunker
from syami.application.documents.lifecycle import (
    MAX_ATTEMPTS,
    TIMEOUT_ATTEMPTS,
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
from syami.infrastructure.database.db import get_connection, index_write
from syami.infrastructure.documents.isolation import ExtractionTimeout, ProcessingStopped
from syami.infrastructure.documents.limits import LAST_TRY_SECONDS
from syami.infrastructure.documents.registry import build_processors, extract_with
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder
from syami.infrastructure.filesystem.cloud import CloudOnlyFile, ensure_local
from syami.infrastructure.filesystem.hasher import calculate_file_hash
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.vector.errors import StoragePressure, VectorStoreError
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
    """The file's content no longer matches the hash recorded by the last scan, or the file was replaced or
    touched while it was read (its size, modified time or file id changed). Uses no attempt (G1.3)."""


@dataclass(frozen=True)
class Claim:
    """One processing attempt of a document (G1.3): the claim that started it (`claim_seq`) and the content hash
    the scan had recorded then. The attempt's result is recorded only while the document still holds this
    claim and hash, is still processing and not deleted, and (for a publication) an index is active; otherwise
    the attempt is rejected and changes nothing."""
    document_id: int
    claim_seq: int
    content_hash: str | None


class AttemptRejected(RuntimeError):
    """A newer claim, a scan, a removal or an index switch superseded this attempt: nothing was recorded, and the
    rows it wrote were removed. Not a failure of the file."""


# The publish guard (G1.3): the attempt still holds the document's latest claim and the hash it extracted.
_ATTEMPT_GUARD = ("id = :id AND claim_seq = :claim AND processing_status = 'processing' "
                  "AND content_hash IS :expected AND deleted_at IS NULL")
# ... and the index the rows went to is still the active one (a store from the registry knows its index id;
# a store given directly, by tools and tests, has none and is not checked).
_ACTIVE_INDEX = "(:index IS NULL OR EXISTS (SELECT 1 FROM vector_indexes WHERE id = :index AND state = 'active'))"


def take_claim(connection, document_id: int) -> Claim | None:
    """Start an attempt outside the worker (tools and tests call process_document directly): marks the document
    processing under a new claim. None if it does not exist. Commits."""
    row = connection.execute(
        "UPDATE documents SET claim_seq = claim_seq + 1, processing_status = ?, processing_started_at = ? "
        "WHERE id = ? RETURNING claim_seq, content_hash",
        (ExtractionStatus.PROCESSING.value, time.time(), document_id)).fetchone()
    connection.commit()
    return Claim(document_id, int(row["claim_seq"]), row["content_hash"]) if row else None


def _stat_fingerprint(path: str) -> tuple[int, int, int, int] | None:
    """(size, modified time in ns, volume, file id): what must still hold after the file was read (G1.3)."""
    try:
        info = os.stat(path)
    except OSError:
        return None
    return (info.st_size, info.st_mtime_ns, info.st_dev, info.st_ino)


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
    # resource limit: the earlier extraction stays live (D-054), or because the bytes of a file whose size or
    # date changed turned out to be the ones already indexed (S5): its rows stay live, nothing is read again.
    kept_previous: bool = False
    # The content hash the rows describe: the scan's, or (metadata-first discovery, S5) the one this attempt
    # computed for a change the scan recorded without reading the file.
    content_hash: str | None = None


@dataclass(frozen=True)
class ReuseSource:
    """Where a document's existing vectors may be read from: the live versions of its rows in the
    index the new rows are written to. Either version may be None (nothing stored)."""
    store: Any
    chunk_version: int | None
    filename_version: int | None


@dataclass
class ReadyDocument:
    """A prepared attempt waiting to be published (G1.5): its claim, the document row it describes (with the
    claim's hash), the rows, and the store and index they go to."""
    claim: Claim
    document: dict[str, Any]
    prepared: PreparedDocument
    store: Any
    index_id: int | None


# What a successful publication records (single and batched publishers alike). The guard compares the claim's
# hash (`:expected`, NULL for a change the scan recorded without reading the file, S5); the hash the attempt
# observed and its rows carry (`:observed`) becomes the document's.
_PUBLISH_SET = """processing_status = :status, processed_at = :now, processing_error = NULL, attempt_count = 0,
                    next_attempt_at = NULL, content_hash = COALESCE(:observed, :expected),
                    indexed_content_hash = COALESCE(:observed, :expected), content_state = :state,
                    content_state_reason = :reason, indexed_chunk_version = :chunk_version,
                    indexed_filename_version = :version, indexed_pipeline = :pipeline, attempted_pipeline = :pipeline"""


def publish_values(prepared: PreparedDocument, version: int) -> dict[str, Any]:
    return {"status": ExtractionStatus.COMPLETED.value, "now": time.time(), "state": prepared.content_state,
            "reason": prepared.content_state_reason,
            "chunk_version": version if prepared.chunk_records else None, "version": version,
            "pipeline": prepared.pipeline, "observed": prepared.content_hash}


def _valid_vector(vector: Any) -> bool:
    return (isinstance(vector, (list, tuple)) and len(vector) == EMBEDDING_DIMENSIONS
            and all(isinstance(x, float) and math.isfinite(x) for x in vector))


DOCUMENT_COLUMNS = "id, path, filename, extension, size, created_at, modified_at, processing_status, content_hash"


def _locator(metadata: dict) -> str:
    """Where a chunk sits in its file, e.g. "page_index=3"; empty when unknown."""
    return ";".join(f"{key}={metadata[key]}" for key in sorted(metadata) if key != "unit_type")


EMBED_SLICE = 64  # passages of one file embedded between two looks at whether something else comes first: a second or two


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
        # Files submitted for extraction ahead of their turn (`prefetch`): document id -> (path, the file's
        # fingerprint taken before the extraction could start reading it).
        self._ahead: dict[int, tuple[str, tuple[int, int, int, int] | None]] = {}
        self._stopping: Callable[[], bool] = lambda: False
        # Called between two slices of a long file: what must not wait for its end (a new folder's first look).
        self.between: Callable[[], None] | None = None

    def stop_when(self, stopping: Callable[[], bool]) -> None:
        """Once `stopping()` is true (Syami is closing), put the file being prepared down (ProcessingStopped)."""
        self._stopping = stopping
        tell_extractor = getattr(self._isolated_extractor, "stop_when", None)
        if tell_extractor is not None:
            tell_extractor(stopping)

    def _left_out(self, document_id: int) -> bool:
        """Whether the document left the index since it was claimed (an exclusion, a removed folder), also through
        another window: nothing more is read, embedded or written for it."""
        connection = get_connection(self._db_path)
        try:
            return connection.execute("SELECT 1 FROM documents WHERE id = ? AND deleted_at IS NOT NULL",
                                      (document_id,)).fetchone() is not None
        finally:
            connection.close()

    def _check_included(self, document_id: int) -> None:
        if self._left_out(document_id):
            raise AttemptRejected(f"document {document_id}: removed from the index while it was read")

    def _embed(self, texts: list[str], document_id: int) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_SLICE):
            if self._stopping():
                raise ProcessingStopped
            self._check_included(document_id)
            if activity.skipped(document_id):
                raise NoIndexableText("skipped")
            if start and self.between is not None:
                self.between()
            vectors.extend(self._embedder.embed_chunks(texts[start:start + EMBED_SLICE]))
        return vectors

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

    def prefetch(self, document_ids: list[int]) -> int:
        """Start extracting claimed documents ahead of their turn, when the extractor can (isolation.ExtractorPool).

        Each file's fingerprint is taken before its extraction is submitted, so the check after the read (G1.3:
        size, modified time and identity unchanged, content hash as recorded) covers the whole read, as when the
        file is extracted in turn. Files that are unsupported or only in the cloud are left to `prepare`, which
        records them as before. Returns how many were submitted."""
        submit = getattr(self._isolated_extractor, "submit", None)
        if submit is None or not document_ids:
            return 0
        connection = get_connection(self._db_path)
        try:
            marks = ", ".join("?" * len(document_ids))
            rows = connection.execute(f"SELECT id, path FROM documents WHERE id IN ({marks}) AND deleted_at IS NULL",
                                      document_ids).fetchall()
        finally:
            connection.close()
        paths = {row["id"]: row["path"] for row in rows}
        submitted = 0
        for document_id in document_ids:
            path = paths.get(document_id)
            if path is None or Path(path).suffix.lower() not in self._processors:
                continue
            try:
                ensure_local(path)
            except (CloudOnlyFile, OSError):
                continue
            self._ahead[document_id] = (path, _stat_fingerprint(path))
            submit(document_id, path, lambda document_id=document_id: not self._left_out(document_id))
            submitted += 1
        return submitted

    def stopped(self) -> bool:
        return self._stopping()

    def ready(self, document_id: int) -> bool:
        """Whether preparing this file needs no waiting for its text."""
        ready = getattr(self._isolated_extractor, "ready", None)
        return ready is None or document_id not in self._ahead or ready(document_id)

    def reading_for(self, document_id: int) -> float:
        """Seconds this file's text has been read so far (0: its turn has not come)."""
        since = getattr(self._isolated_extractor, "reading_for", None)
        return since(document_id) if since is not None else 0.0

    def text_length(self, document_id: int) -> int:
        """How many characters this file, read ahead, holds (0: not known)."""
        length = getattr(self._isolated_extractor, "text_length", None)
        return length(document_id) if length is not None else 0

    def allow_time(self, document_id: int) -> None:
        """Nothing else waits: this file may take far longer than the others."""
        allow = getattr(self._isolated_extractor, "allow", None)
        if allow is not None:
            allow(document_id, LAST_TRY_SECONDS)

    def discard_prefetched(self, document_ids) -> None:
        """Forget extractions started ahead for documents that will not be prepared (given back, or finished
        without extraction)."""
        ids = [document_id for document_id in document_ids if self._ahead.pop(document_id, None) is not None]
        discard = getattr(self._isolated_extractor, "discard", None)
        if ids and discard is not None:
            discard(ids)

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

    def prepare(self, document, reuse: ReuseSource | None = None, observed: str | None = None) -> PreparedDocument:
        """Extract, check the file is unchanged since the scan, chunk and embed one document.

        `document` is a SQLite row with DOCUMENT_COLUMNS. With `reuse`, chunk texts (and the
        filename text) identical to ones already stored for this document take their stored vector;
        only new or changed texts are embedded, each distinct text once. Writes nothing.

        Metadata-first discovery (S5): a document whose change the scan recorded without reading it has no
        content hash. Its hash is taken here (`observed`, when the caller already took it), before the read, and
        must still match after it; the rows carry it.

        While it runs, `activity` names the file and its step (D-122: /status shows a long one).
        """
        activity.begin(document["path"], document["size"], document["id"])
        try:
            prepared = self._prepare(document, reuse, observed)
            activity.skip(document["id"], False)  # recorded; reading it again later is a new decision
            return prepared
        finally:
            activity.end()

    def _prepare(self, document, reuse: ReuseSource | None, observed: str | None) -> PreparedDocument:
        extension = Path(document["path"]).suffix.lower()
        no_text_reason = None
        ensure_local(document["path"])  # never download a cloud-only file to read it (D-094)
        expected = document["content_hash"]
        if expected is None:
            expected = observed if observed is not None else self._hash_file(document["path"])
        ahead = self._ahead.pop(document["id"], None)
        # Taken before the read started: when the file was submitted ahead (`prefetch`), at submission.
        before = ahead[1] if ahead is not None and ahead[0] == document["path"] else _stat_fingerprint(document["path"])
        activity.step("extracting")
        try:
            if activity.skipped(document["id"]):
                raise NoIndexableText("skipped")
            if self._isolated_extractor is not None:
                processed = self._isolated_extractor(document["id"], document["path"])
            else:
                processed = extract_with(self._processors, document["id"], document["path"])
            activity.step("chunking")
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
        name_text = filename_text(document["filename"])
        name_reused = stored_name is not None and stored_name[0] == name_text
        activity.step("embedding", passages=len(missing))
        # One model call per document: the new chunk texts and, unless its stored vector is reused, the filename
        # text (a separate call cost one more model pass per file, about 6 ms measured).
        texts = missing if name_reused or not name_text else missing + [name_text]
        try:
            vectors = self._embed(texts, document["id"])
        except NoIndexableText as outcome:  # skipped by the user meanwhile: its name stays
            no_text_reason, chunks, missing = outcome.reason, [], []
            vectors = self._embedder.embed_chunks([] if name_reused or not name_text else [name_text])
        fresh = dict(zip(missing, vectors[:len(missing)]))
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
                    "content_hash": expected,
                    "text": chunk.text,
                    "vector": vector,
                    **copied,
                    "unit_type": str(chunk.source_metadata.get("unit_type", "")),
                    "locator": _locator(chunk.source_metadata),
                })
        if name_reused and stored_name is not None:
            name_vector, reused = stored_name[1], reused + 1
        else:
            name_vector, embedded = (vectors[len(missing)] if len(vectors) > len(missing) else []), embedded + 1
        document_record = {"document_id": document["id"], "filename_text": name_text,
                           "filename_vector": name_vector, **copied}

        # The chunks must describe the content SQLite records. If the file changed after the scan
        # hashed it, the extracted text is newer than that hash: write nothing (retried later).
        self._check_included(document["id"])  # the check below opens the file again
        if self._hash_file(document["path"]) != expected:
            raise FileChangedDuringProcessing(
                "the file changed after it was scanned; it will be processed after the next scan")
        test_barrier.barrier(test_barrier.AFTER_REHASH)
        # Same bytes is not enough: a file rewritten during the read (even back to the same bytes, or replaced
        # by another file) may have been read part-old, part-new. Its size, time and identity must not change.
        if before is not None and _stat_fingerprint(document["path"]) != before:
            raise FileChangedDuringProcessing(
                "the file was modified while it was read; it will be processed after the next scan")

        # A document with no extractable text (e.g. a scanned PDF) stays findable by name and
        # metadata, and says why (D-018, NO_TEXT_REASONS).
        if chunk_records:
            state, reason = ContentState.CONTENT_INDEXED.value, None
        else:
            state, reason = ContentState.METADATA_ONLY.value, no_text_reason or "no_text"
        return PreparedDocument(document_record, chunk_records, state, reason, pipeline_version(extension),
                                embedded=embedded, reused=reused, content_hash=expected)

    def _stable_hash(self, path: str) -> str:
        """The file's content hash, taken while its size, date and identity held still (S5)."""
        ensure_local(path)  # never download a cloud-only file to hash it (D-094)
        before = _stat_fingerprint(path)
        digest = self._hash_file(path)
        if before is None or _stat_fingerprint(path) != before:
            raise FileChangedDuringProcessing(
                "the file was modified while it was checked; it will be processed after the next scan")
        return digest

    def process_document(self, document_id: int, claim: Claim | None = None
                         ) -> ProcessedDocument | PreparedDocument | None:
        """Process one claimed document and publish it on its own (the `single` publisher). `claim` is the
        worker's claim; without it (tools, tests) a claim is taken here. Every SQLite write of the attempt is
        guarded by it (G1.3): a superseded attempt raises AttemptRejected and leaves the document's state to
        whoever superseded it."""
        if claim is None:
            connection = get_connection(self._db_path)
            try:
                claim = take_claim(connection, document_id)
            finally:
                connection.close()
            if claim is None:
                raise ValueError(f"Document not found: {document_id}")
        ready = self.prepare_claim(document_id, claim)
        if not isinstance(ready, ReadyDocument):
            return ready
        return self._publish_one(ready)

    def prepare_claim(self, document_id: int, claim: Claim) -> "ReadyDocument | PreparedDocument | None":
        """The first half of an attempt (G1.5): extract, chunk and embed, writing nothing to the index.
        Outcomes that need no new rows are recorded here, under the claim: an unsupported file (returns None),
        or a limit outcome that keeps the earlier extraction (returns the PreparedDocument, `kept_previous`).
        Otherwise returns a ReadyDocument for publication, by `_publish_one` (single) or the batched publisher.
        A failure is recorded under the claim and re-raised, as before."""
        connection = get_connection(self._db_path)
        try:
            document = connection.execute(f"SELECT {DOCUMENT_COLUMNS}, deleted_at FROM documents WHERE id = ?",
                                          (document_id,)).fetchone()
            if document is None:
                raise ValueError(f"Document not found: {document_id}")
            if document["deleted_at"] is not None:  # left out or removed after it was claimed: don't read it
                raise AttemptRejected(f"document {document_id}: removed from the index before it was read")
            # The hash the attempt must describe is the claim's, not a later read (G1.3).
            document: dict[str, Any] = {**dict(document), "content_hash": claim.content_hash}
            guard = {"id": document_id, "claim": claim.claim_seq, "expected": claim.content_hash, "index": None}

            if Path(document["path"]).suffix.lower() not in self._processors:
                updated = connection.execute(
                    f"UPDATE documents SET processing_status = :status, content_state = :state, processed_at = :now "
                    f"WHERE {_ATTEMPT_GUARD}",
                    {**guard, "status": ExtractionStatus.UNSUPPORTED.value, "state": ContentState.UNSUPPORTED.value,
                     "now": time.time()}).rowcount
                connection.commit()
                if not updated:
                    raise AttemptRejected(f"document {document_id}: a newer attempt or scan superseded this one")
                return None

            store = self._store()
            guard["index"] = getattr(store, "index_id", None)
            live = connection.execute(
                "SELECT indexed_chunk_version, indexed_filename_version, indexed_content_hash, content_state, "
                "indexed_pipeline FROM documents WHERE id = ?", (document_id,)).fetchone()
            observed = None
            if claim.content_hash is None:
                # Metadata-first discovery (S5): the scan saw a new size or date without reading the file. Hash it
                # now; bytes that are the ones already indexed need no reading, extraction or embedding.
                observed = self._stable_hash(document["path"])
                unchanged = self._record_unchanged(connection, store, document, live, observed, guard)
                if unchanged is not None:
                    return unchanged
            prepared = self.prepare(document, ReuseSource(store, live["indexed_chunk_version"],
                                                          live["indexed_filename_version"]), observed=observed)

            if self._keeps_previous(prepared, live, prepared.content_hash):
                # The bytes are the ones already indexed; only a resource safeguard stopped this
                # attempt (e.g. a newer extractor now reads more text than the limit). The earlier
                # extraction is still a correct description of the file, so its rows stay live and
                # nothing is written. Recording the attempted pipeline stops queue_outdated from
                # retrying the same deterministic outcome; a content change or the next extractor
                # version tries again (D-054).
                updated = connection.execute(
                    f"""
                    UPDATE documents
                    SET processing_status = :status, processed_at = :now, processing_error = NULL, attempt_count = 0,
                        next_attempt_at = NULL, content_state_reason = :reason, attempted_pipeline = :pipeline
                    WHERE {_ATTEMPT_GUARD} AND {_ACTIVE_INDEX}
                    """,
                    {**guard, "status": ExtractionStatus.COMPLETED.value, "now": time.time(),
                     "reason": prepared.content_state_reason, "pipeline": prepared.pipeline},
                ).rowcount
                connection.commit()
                if not updated:
                    raise AttemptRejected(f"document {document_id}: a newer attempt or scan superseded this one")
                logger.warning("Document %s: reprocessing stopped at a limit (%s); its earlier content stays "
                               "searchable.", document_id, prepared.content_state_reason)
                return replace(prepared, chunk_records=[], content_state=ContentState.CONTENT_INDEXED.value,
                               kept_previous=True)
            return ReadyDocument(claim, document, prepared, store, guard["index"])

        except Exception as error:
            self._attempt_failed(connection, document_id, error, claim)
            raise

        finally:
            connection.close()

    @staticmethod
    def _record_unchanged(connection, store, document, live, observed: str, guard: dict[str, Any]
                          ) -> PreparedDocument | None:
        """A file whose size or date changed but whose bytes are the ones its live rows were built from, by the
        current pipeline (S5): record the hash and keep the rows live, under the claim. None when the rows do not
        cover it (another hash or pipeline, no extracted text, or the rows are not in the index: read normally).
        The copied size and date in the kept rows are repaired by the reconciler (`vector_sync_pending`)."""
        pipeline = pipeline_version(Path(document["path"]).suffix.lower())
        if (live["indexed_content_hash"] != observed or live["indexed_chunk_version"] is None
                or live["indexed_filename_version"] is None or live["indexed_pipeline"] != pipeline):
            return None
        try:  # the live rows must be there, and describe these bytes
            rows = store.chunk_rows(document["id"], live["indexed_chunk_version"])
            name = store.filename_embedding(document["id"], live["indexed_filename_version"])
        except (VectorStoreError, AttributeError):
            return None
        if not rows or name is None or any(row.get("content_hash") != observed for row in rows):
            return None
        updated = connection.execute(
            f"""
            UPDATE documents
            SET processing_status = :status, processed_at = :now, processing_error = NULL, attempt_count = 0,
                next_attempt_at = NULL, content_hash = :observed, content_state = :state,
                content_state_reason = NULL, attempted_pipeline = :pipeline, vector_sync_pending = 1
            WHERE {_ATTEMPT_GUARD} AND {_ACTIVE_INDEX} AND indexed_content_hash IS :observed
              AND indexed_chunk_version IS :chunk AND indexed_filename_version IS :name AND indexed_pipeline IS :pipeline
            """,
            {**guard, "status": ExtractionStatus.COMPLETED.value, "now": time.time(), "observed": observed,
             "state": ContentState.CONTENT_INDEXED.value, "pipeline": pipeline,
             "chunk": live["indexed_chunk_version"], "name": live["indexed_filename_version"]}).rowcount
        connection.commit()
        if not updated:
            raise AttemptRejected(f"document {document['id']}: a newer attempt or scan superseded this one")
        logger.debug("Document %s: new size or date, same bytes; its search data stays as it is.", document["id"])
        return PreparedDocument({}, [], ContentState.CONTENT_INDEXED.value, None, pipeline, kept_previous=True,
                                content_hash=observed)

    def _publish_one(self, ready: "ReadyDocument") -> PreparedDocument:
        """The single publisher: write one document's rows (two commits), admit them under the claim, retire the
        older versions."""
        document, prepared, store, claim = ready.document, ready.prepared, ready.store, ready.claim
        document_id = document["id"]
        guard = {"id": document_id, "claim": claim.claim_seq, "expected": claim.content_hash, "index": ready.index_id}
        connection = get_connection(self._db_path)
        try:
            test_barrier.barrier(test_barrier.PREPARED)
            # 1. Add the new version; the previous version stays live until SQLite says otherwise.
            with index_write(self._db_path, [document_id]) as included:
                if not included:
                    raise AttemptRejected(f"document {document_id}: removed from the index before it was written")
                version = store.write_document(document_id=document["id"], document_record=prepared.document_record,
                                               chunk_records=prepared.chunk_records)
            test_barrier.barrier(test_barrier.WRITTEN)
            chunk_version = version if prepared.chunk_records else None
            # 2. Record the new version as live (search admits only live versions), only if this attempt still
            # holds the document's latest claim and hash and the index it wrote to is active (G1.3).
            published = connection.execute(
                f"""
                UPDATE documents
                SET {_PUBLISH_SET}
                WHERE {_ATTEMPT_GUARD} AND {_ACTIVE_INDEX}
                """,
                {**guard, **publish_values(prepared, version)},
            ).rowcount
            connection.commit()
            if not published:
                # Rejected: remove exactly this attempt's rows (never "all but the live one": the live version may
                # be a newer attempt's). Nothing else changes; a failure leaves leftovers for the reconciler.
                try:
                    store.retire_version(document["id"], version)
                except VectorStoreError as error:
                    logger.warning("Rows of a rejected attempt of document %s were not removed (%s); the "
                                   "reconciler will.", document["id"], type(error).__name__)
                raise AttemptRejected(f"document {document_id}: a newer attempt or scan superseded this one")
            test_barrier.barrier(test_barrier.ADMITTED)

            # 3. Retire older versions. A failure here is harmless: the leftovers are not live,
            # so search ignores them, and the reconciler removes them.
            try:
                store.retire(document["id"], chunk_version, version)
            except VectorStoreError as error:
                logger.warning("Older vector rows of document %s were not removed (%s); the reconciler will.",
                               document["id"], type(error).__name__)
            test_barrier.barrier(test_barrier.RETIRED)
            return prepared

        except Exception as error:
            self._attempt_failed(connection, document_id, error, claim)
            raise

        finally:
            connection.close()

    def _attempt_failed(self, connection, document_id: int, error: Exception, claim: Claim) -> None:
        """Common exception path of an attempt: a rejection passes through; any other failure is recorded under
        the claim, or, when the claim was superseded meanwhile, becomes a rejection itself."""
        connection.rollback()
        if isinstance(error, AttemptRejected):
            logger.info("Document %s: a superseded attempt was discarded.", document_id)
            return
        if not self._record_failure(connection, document_id, error, claim):
            # The attempt was superseded before it failed: its failure says nothing about the current state.
            raise AttemptRejected(f"document {document_id}: a newer attempt or scan superseded this one") from error

    def record_failure(self, document_id: int, error: Exception, claim: Claim) -> bool:
        """Record a failure of a prepared attempt that the batched publisher could not publish (G1.5), as the
        single path would. False when the claim was superseded (nothing recorded)."""
        connection = get_connection(self._db_path)
        try:
            return self._record_failure(connection, document_id, error, claim)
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
    def _record_failure(connection, document_id: int, error: Exception, claim: Claim) -> bool:
        """Record the failure and schedule a retry. Earlier content is never lost:
        - the file changed since it was indexed: the old rows become stale (hidden, D-017);
        - the file is unchanged (a reprocess after a pipeline change failed): the old rows are
          still correct and stay searchable (D-050);
        - never indexed: the file is metadata-only.
        A source that cannot be read (unplugged drive, locked file), or an embedding model that is
        not installed (D-057), uses no attempt and is retried every UNAVAILABLE_RETRY_SECONDS, so it
        recovers when the drive returns or the model is downloaded.

        A write refused for free space (StoragePressure, Group 0) is not a failure of the file: the document
        goes back to pending with its state, attempts and live versions unchanged, and is claimed again once a
        fresh space check passes. So does one put down because Syami is closing (ProcessingStopped).

        Only the attempt holding the document's latest claim records anything (G1.3): a stale failure never
        overwrites a newer success, a newer attempt, or a scan's reset to pending. A file changed during the
        attempt uses no attempt either: it is retried after UNAVAILABLE_RETRY_SECONDS, or sooner when a scan
        records its new content. Returns False when the attempt no longer held the claim (nothing recorded)."""
        attempt = {"claim": claim.claim_seq, "processing": ExtractionStatus.PROCESSING.value}
        current = "claim_seq = :claim AND processing_status = :processing"
        if isinstance(error, (StoragePressure, ProcessingStopped)):
            connection.execute(
                f"UPDATE documents SET processing_status = :pending, processing_started_at = NULL "
                f"WHERE id = :id AND {current}",
                {**attempt, "id": document_id, "pending": ExtractionStatus.PENDING.value})
            connection.commit()
            return True
        row = connection.execute(
            "SELECT attempt_count, content_hash, indexed_content_hash, content_state, content_state_reason, extension "
            "FROM documents WHERE id = ?", (document_id,),
        ).fetchone()
        if row is None:
            return False
        now = time.time()
        unavailable = uses_no_attempt(error)
        if unavailable or isinstance(error, FileChangedDuringProcessing):
            attempts, next_attempt = row["attempt_count"], now + UNAVAILABLE_RETRY_SECONDS
        else:
            attempts = row["attempt_count"] + 1
            next_attempt = now + retry_delay_seconds(attempts)
            if isinstance(error, ExtractionTimeout) and attempts >= TIMEOUT_ATTEMPTS:
                attempts = MAX_ATTEMPTS  # given up; a change of the file starts again
        if row["indexed_content_hash"] is None:
            reason = ("embedding_model_unavailable" if is_embedding_model_missing(error) else
                      "cloud_only" if isinstance(error, CloudOnlyFile) else
                      "source_unavailable" if unavailable else getattr(error, "reason", "extraction_failed"))
            state = ContentState.METADATA_ONLY.value
        elif row["indexed_content_hash"] == row["content_hash"]:
            state, reason = row["content_state"], row["content_state_reason"]
        else:
            state, reason = ContentState.STALE_CONTENT.value, None
        recorded = connection.execute(
            f"""
            UPDATE documents
            SET processing_status = :failed, processing_error = :error, processed_at = :now, attempt_count = :attempts,
                next_attempt_at = :next, content_state = :state, content_state_reason = :reason,
                attempted_pipeline = :pipeline
            WHERE id = :id AND {current}
            """,
            {**attempt, "failed": ExtractionStatus.FAILED.value, "error": f"{type(error).__name__}: {error}",
             "now": now, "attempts": attempts, "next": next_attempt, "state": state, "reason": reason,
             "pipeline": _attempted_pipeline(row["extension"]), "id": document_id},
        ).rowcount
        connection.commit()
        return bool(recorded)


def _attempted_pipeline(extension: str | None) -> str | None:
    extension = (extension or "").lower()
    return pipeline_version(extension) if extension in CONTENT_INDEXED_EXTENSIONS else None


QUEUE_PAGE = 20_000  # rows of the documents table per queue_outdated transaction (S8)


def queue_outdated(db_path=None) -> int:
    """Queue files whose last processing used an older chunker or extractor (D-050):
    - completed files whose rows came from an older pipeline; their content state, hash and live
      versions are left as they are, so the old rows stay searchable until the new ones are recorded.
      Not when the current pipeline was already tried and stopped at a limit (D-054): the same bytes
      give the same outcome, so the earlier rows stay live without a retry loop;
    - failed files whose last attempt used an older pipeline (an extractor fix may now read them);
      their attempts start again. Failures under the current pipeline are left to the retry policy.
    `attempted_pipeline` is the pipeline of the latest attempt, whatever its outcome.

    Paged by id (S8): each page of QUEUE_PAGE rows commits on its own, so the write lock is held for one page at a
    time (one transaction over 1M rows held it for 28-46 s). An interrupted run leaves earlier pages queued; the
    next cycle finishes the rest (the condition is the same).
    """
    by_pipeline: dict[str, list[str]] = {}
    for extension in sorted(CONTENT_INDEXED_EXTENSIONS):
        by_pipeline.setdefault(pipeline_version(extension), []).append(extension)
    connection = get_connection(db_path)
    try:
        queued = 0
        last = connection.execute("SELECT COALESCE(MAX(id), 0) FROM documents").fetchone()[0]
        for low in range(0, last, QUEUE_PAGE):
            for pipeline, extensions in by_pipeline.items():
                placeholders = ",".join("?" for _ in extensions)
                cursor = connection.execute(
                    f"""
                    UPDATE documents
                    SET processing_status = ?, attempt_count = 0, next_attempt_at = NULL
                    WHERE id > ? AND id <= ? AND deleted_at IS NULL AND lower(extension) IN ({placeholders}) AND (
                        (processing_status = ? AND (indexed_pipeline IS NULL OR indexed_pipeline <> ?)
                            AND (attempted_pipeline IS NULL OR attempted_pipeline <> ?))
                        OR (processing_status = ? AND (attempted_pipeline IS NULL OR attempted_pipeline <> ?)))
                    """,
                    (ExtractionStatus.PENDING.value, low, low + QUEUE_PAGE, *extensions,
                     ExtractionStatus.COMPLETED.value, pipeline, pipeline, ExtractionStatus.FAILED.value, pipeline),
                )
                queued += cursor.rowcount
            connection.commit()
        return queued
    finally:
        connection.close()
