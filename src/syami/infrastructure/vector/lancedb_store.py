import logging
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
import time
from typing import Any

import lancedb
from lancedb.index import FTS
from lancedb.query import FullTextOperator, MatchQuery, PhraseQuery
import numpy as np
import pyarrow as pa

from syami.domain.phrases import contains_phrase, fold

from syami.infrastructure.runtime.disk_space import (
    PUBLISH_PEAK_BYTES,
    SMALL_WRITE_PEAK_BYTES,
    StorageGuard,
    guard_for,
    is_disk_full,
)
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.runtime.paths import default_lancedb_path
from syami.infrastructure.vector.errors import (
    ChannelUnavailable,
    FullTextMissing,
    StoragePressure,
    VectorSchemaMismatch,
    VectorStoreError,
    VectorStoreUnavailable,
)
from syami.infrastructure.vector.filters import Condition, MatchesNothing, render
from syami.infrastructure.vector.schema import (
    CHUNKS_SCHEMA,
    FILENAMES_SCHEMA,
    FTS_CONFIG,
    PROJECTION_COLUMNS,
)


logger = logging.getLogger(__name__)

# Debugging aid (G1.1 acceptance): with SYAMI_DEBUG_COMMIT_LOG set to a file path, every LanceDB commit this
# process makes is appended to it as "<pid> <operation> <table>", so a multi-process run can show which process
# wrote. Off (one check of a module constant) unless the variable is set at import.
_COMMIT_LOG = os.environ.get("SYAMI_DEBUG_COMMIT_LOG") or None


def _note_commit(operation: str, table: Any) -> None:
    if _COMMIT_LOG is None:
        return
    try:
        with open(_COMMIT_LOG, "a", encoding="utf-8") as log:
            log.write(f"{os.getpid()} {operation} {table}\n")
    except OSError:
        pass

_VECTOR_COLUMNS = {"vector", "filename_vector"}

# Estimated temporary space of a compaction and full-text update, relative to the table's live bytes
# (`table.stats()`): the rewrite can copy the whole table (+1x) and the full-text index is about 0.2x of the
# data (measured, S0_STORAGE_INVESTIGATION.md); 1.1 is the margin of the S0 proposal. An estimate.
MAINTENANCE_PEAK_FACTOR = 1.1 * 1.25


@dataclass(frozen=True)
class PhraseHits:
    """Chunks verified to contain a quoted phrase (D-007).

    `truncated` is True when the index returned as many candidates as the limit allowed, so more
    matching chunks may exist: the caller must not treat the hits as complete.
    """
    rows: list[dict[str, Any]]
    candidates: int
    truncated: bool


class LanceDBVectorStore:
    """Derived chunk and filename representations (SQLite stays authoritative).

    - Tables have explicit schemas (schema.py). A table whose schema or full-text configuration
      differs is never written or searched; it raises VectorSchemaMismatch until the index is
      rebuilt (S4 task 9).
    - A table that does not exist yet is a healthy empty state. A table that exists, or may
      exist, but cannot be listed or opened raises VectorStoreUnavailable; it is never
      recreated or overwritten (D-020).
    - Replacing a document writes the new rows before the old ones are retired, so a failure
      in between leaves the old or both versions, never neither (S4 task 2).
    - Every filtered search prefilters; filters are built only from whitelisted conditions.
    - Writes never compact or re-index (Group 0): compaction and full-text updates run only in
      `maintain`/`optimize`, called at batch boundaries and by the reconciler. Rows written since the last
      full-text update are still searched (D-048).
    - A read-only store (`read_only=True`: every search, and status; G1.2) never writes: no folder, table or
      full-text index is created, and a write raises VectorStoreError. A table whose full-text index is
      missing is still searched by vector; its word-match searches raise FullTextMissing (the channel
      reports degraded) and `on_fts_missing(table)` asks the indexing owner to create the index.
    - Every write that grows storage asks the data folder's StorageGuard first and raises StoragePressure,
      before writing anything, when it could take free space below the reserve. A write that fails because
      the disk filled raises StoragePressure too. Deletes are not checked: they are small and they are how
      deleted files leave the index.
    """

    def __init__(
        self,
        db_path: Path | str | None = None,
        chunks_table_name: str = "chunks",
        documents_table_name: str = "documents",
        model_id: str | None = None,
        space_guard: StorageGuard | None = None,
        read_only: bool = False,
        on_fts_missing: Callable[[str], None] | None = None,
    ):
        # None means the configured data root (D-022).
        self._db_path = Path(db_path) if db_path is not None else default_lancedb_path()
        # The embedding model of every vector in this index, when known (from the index registry).
        # Processing refuses to write vectors from a different model (D-050).
        self.model_id = model_id
        self._chunks_table_name = chunks_table_name
        self._documents_table_name = documents_table_name
        # Index folders live in the data folder (next to the SQLite file): its guard covers them.
        self._space_guard = space_guard if space_guard is not None else guard_for(self._db_path.parent)
        self._db: Any | None = None
        self._verified: set[str] = set()
        self.read_only = read_only
        self._on_fts_missing = on_fts_missing
        self._fts_missing: set[str] = set()  # read-only only: tables searched without their full-text index
        self.index_id: int | None = None  # the registry id, when opened from the registry (G1.3)
        self._layout = {
            chunks_table_name: (CHUNKS_SCHEMA, "text"),
            documents_table_name: (FILENAMES_SCHEMA, "filename_text"),
        }

    # --- tables -----------------------------------------------------------------------------

    def _require_writable(self, operation: str) -> None:
        if self.read_only:
            raise VectorStoreError(f"'{operation}' refused: this index store is read-only")

    def _get_db(self) -> Any:
        if self._db is None:
            if not self.read_only:
                self._db_path.mkdir(parents=True, exist_ok=True)
            self._db = lancedb.connect(str(self._db_path))
        return self._db

    def _table_exists(self, table_name: str) -> bool:
        if self.read_only and not self._db_path.is_dir():
            return False  # nothing indexed yet; a reader never creates the folder
        db = self._get_db()
        page_token = None
        try:
            while True:
                response = db.list_tables(page_token=page_token)
                if table_name in response.tables:
                    return True
                page_token = response.page_token
                if not page_token:
                    return False
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not list LanceDB tables ({type(error).__name__}: {error})"
            ) from error

    def _get_table(self, table_name: str) -> Any | None:
        """Return the verified table, or None only if it does not exist.

        Raises VectorStoreUnavailable if it cannot be listed or opened, and VectorSchemaMismatch
        if its schema or full-text configuration is not the current one.
        """
        if not self._table_exists(table_name):
            return None
        try:
            table = self._get_db().open_table(table_name)
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not open LanceDB table '{table_name}' ({type(error).__name__}: {error})"
            ) from error
        if table_name not in self._verified:
            self._verify(table_name, table)
        return table

    def _verify(self, table_name: str, table: Any) -> None:
        schema, fts_column = self._layout[table_name]
        if table.schema != schema:
            raise VectorSchemaMismatch(
                f"LanceDB table '{table_name}' has an older layout; rebuild the index to use it"
            )
        fts = self._fts_details(table, fts_column)
        if fts is None and self.read_only:
            # Interrupted or dropped: only the owner creates it (G1.2). Word matches on this table degrade.
            self._fts_missing.add(table_name)
            if self._on_fts_missing is not None:
                try:
                    self._on_fts_missing(table_name)
                except Exception as error:  # a request that cannot be recorded is retried by the next search
                    logger.warning("Could not request a full-text repair (%s).", type(error).__name__)
        elif fts is None:
            # The table exists but its index creation was interrupted: create it now.
            self._create_fts(table, fts_column)
        elif any(fts.get(key) != value for key, value in FTS_CONFIG.items()):
            raise VectorSchemaMismatch(
                f"LanceDB table '{table_name}' has a different full-text configuration; rebuild the index"
            )
        self._verified.add(table_name)

    @staticmethod
    def _fts_details(table: Any, column: str) -> dict[str, Any] | None:
        for index in table.list_indices():
            if column in getattr(index, "columns", []) and str(getattr(index, "index_type", "")).upper() == "FTS":
                return dict(getattr(index, "index_details", None) or {})
        return None

    def _require_space(self, operation: str, estimate_bytes: int) -> None:
        verdict = self._space_guard.check(operation, estimate_bytes)
        if not verdict.ok:
            raise StoragePressure(verdict)

    def _raise_if_disk_full(self, operation: str, error: BaseException) -> None:
        if is_disk_full(error):
            raise StoragePressure(self._space_guard.record_disk_full(operation, error)) from error

    def _create_fts(self, table: Any, column: str) -> None:
        self._require_writable("index_setup")
        self._require_space("index_setup", SMALL_WRITE_PEAK_BYTES)
        try:
            table.create_index(column, config=FTS(**FTS_CONFIG), replace=False)
            _note_commit('fts_create', table.name)
        except Exception as error:
            # Search and background processing open a new index at the same moment (a first search
            # while the first folder is indexed): the other one's CreateIndex wins and this commit is
            # rejected as a conflict. The index it made is the same one: accept it if it is there.
            checkout_latest = getattr(table, "checkout_latest", None)
            if callable(checkout_latest):
                try:
                    checkout_latest()
                except Exception:
                    pass
            if self._fts_details(table, column) is not None:
                return
            self._raise_if_disk_full("index_setup", error)
            raise VectorStoreUnavailable(
                f"Could not create the full-text index ({type(error).__name__}: {error})") from error

    def _create_table(self, table_name: str) -> Any:
        self._require_writable("create_table")
        schema, fts_column = self._layout[table_name]
        # mode="create" raises instead of replacing a table that appeared meanwhile (D-020).
        table = self._get_db().create_table(table_name, schema=schema, mode="create")
        _note_commit('create_table', table_name)
        self._create_fts(table, fts_column)
        self._verified.add(table_name)
        return table

    def _get_table_for_search(self, table_name: str) -> Any | None:
        try:
            return self._get_table(table_name)
        except VectorStoreUnavailable as error:
            raise ChannelUnavailable(str(error)) from error

    def repair_fts(self) -> list[str]:
        """Owner only: create any missing full-text index (opening a table on a writable store does). Returns
        the tables checked; raises like a write if the index cannot be created."""
        self._require_writable("index_setup")
        self._verified.clear()
        return [name for name in self._layout if self._get_table(name) is not None]

    # --- writes -------------------------------------------------------------------------------

    def _rows(self, table_name: str, records: list[dict[str, Any]], version: int) -> pa.Table:
        schema, _ = self._layout[table_name]
        allowed = set(schema.names) - {"row_version"}
        for record in records:
            extra = set(record) - allowed
            if extra:
                # Unknown columns are refused, e.g. folder paths on chunk rows (D-016).
                raise ValueError(f"columns not in the '{table_name}' schema: {sorted(extra)}")
        return pa.Table.from_pylist([{**record, "row_version": version} for record in records], schema=schema)

    def _add(self, table_name: str, document_id: int, records: list[dict[str, Any]], version: int,
             operation: str = "publish") -> None:
        """Add rows under `version`. Nothing is removed: older versions stay until retired."""
        if not records:
            return
        self._require_writable(operation)
        document_id = int(document_id)
        if any(int(record["document_id"]) != document_id for record in records):
            raise ValueError("every record must belong to the document being written")
        self._append(table_name, self._rows(table_name, records, version), operation)

    def _append(self, table_name: str, rows: pa.Table, operation: str, note: str = "add") -> None:
        """One LanceDB commit adding `rows` (any number of documents)."""
        # Checked before anything is written, so a refusal leaves no rows behind. The estimate is generous:
        # the rows, their full-text postings and a manifest that grows with the table's history.
        self._require_space(operation, max(PUBLISH_PEAK_BYTES, 4 * rows.nbytes))
        table = self._get_table(table_name)
        try:
            if table is None:
                table = self._create_table(table_name)
            table.add(rows)
            _note_commit(note, table_name)
        except VectorStoreError:
            raise
        except Exception as error:
            self._raise_if_disk_full(operation, error)
            raise VectorStoreUnavailable(
                f"Could not write '{table_name}' ({type(error).__name__}: {error})"
            ) from error

    def _retire(self, table_name: str, document_id: int, keep_version: int | None) -> None:
        """Delete a document's rows except those of `keep_version` (None keeps nothing)."""
        self._require_writable("retire")
        table = self._get_table(table_name)
        if table is None:
            return
        condition = f"document_id = {int(document_id)}"
        if keep_version is not None:
            condition += f" AND row_version <> {int(keep_version)}"
        try:
            table.delete(condition)
            _note_commit('retire', table_name)
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not retire rows in '{table_name}' ({type(error).__name__}: {error})"
            ) from error

    def write_document(
        self,
        document_id: int,
        document_record: dict[str, Any] | None,
        chunk_records: list[dict[str, Any]],
    ) -> int:
        """Add a new version of a document's rows and return its version number.

        The previous version is left in place. The caller records the returned version in SQLite
        as the live one and only then calls retire(); search admits only the live version, so
        a crash at any point leaves exactly one valid version (S4 M3a).
        """
        self._require_writable("publish")
        version = time.time_ns()
        self._add(self._chunks_table_name, document_id, chunk_records, version)
        if chunk_records:
            test_barrier.barrier(test_barrier.CHUNKS_APPENDED)
        self._add(self._documents_table_name, document_id,
                  [document_record] if document_record is not None else [], version)
        return version

    def write_filename(self, document_id: int, record: dict[str, Any]) -> int:
        """Add a new version of a document's filename row (text and vector together)."""
        version = time.time_ns()
        self._add(self._documents_table_name, document_id, [record], version, operation="repair")
        return version

    def retire(self, document_id: int, chunk_version: int | None, filename_version: int | None) -> None:
        """Remove every row of the document except the given live versions."""
        self._retire(self._chunks_table_name, document_id, chunk_version)
        self._retire(self._documents_table_name, document_id, filename_version)

    def retire_version(self, document_id: int, version: int) -> None:
        """Remove exactly one version of a document's rows (a rejected attempt's, G1.3). Never touches another
        version, so it cannot remove a newer attempt's live rows."""
        self.retire_versions(document_id, [version], [version])

    def retire_versions(self, document_id: int, chunk_versions, filename_versions) -> None:
        """Remove exactly the listed versions of a document's chunk and filename rows (G1.3: the reconciler
        removes the leftovers it observed, never "every version but the live one")."""
        self._require_writable("retire")
        for table_name, versions in ((self._chunks_table_name, chunk_versions),
                                     (self._documents_table_name, filename_versions)):
            versions = sorted({int(v) for v in versions if v is not None})
            if not versions:
                continue
            table = self._get_table(table_name)
            if table is None:
                continue
            try:
                table.delete(f"document_id = {int(document_id)} AND row_version IN ({', '.join(map(str, versions))})")
                _note_commit('retire_versions', table_name)
            except Exception as error:
                raise VectorStoreUnavailable(
                    f"Could not remove rows in '{table_name}' ({type(error).__name__}: {error})"
                ) from error

    # --- batched publication (G1.5, application/documents/publisher.py) -------------------------------------------

    def _table_named(self, table: str) -> str:
        """"chunks" or "filenames": the two tables a publication writes."""
        return {"chunks": self._chunks_table_name, "filenames": self._documents_table_name}[table]

    def arrow_rows(self, table: str, records: list[dict[str, Any]]) -> pa.Table:
        """Validate and convert one document's records to Arrow, before any version is known (row_version 0;
        append_rows sets the batch's). Refuses unknown columns as a write would."""
        return self._rows(self._table_named(table), records, 0)

    def append_rows(self, table: str, rows: pa.Table, version: int) -> None:
        """Add the rows of several documents under one version, in one commit. Nothing is removed: each
        document's earlier versions stay until retired, so search keeps admitting only SQLite's live versions."""
        self._require_writable("publish")
        if rows.num_rows == 0:
            return
        position = rows.schema.get_field_index("row_version")
        rows = rows.set_column(position, rows.schema.field(position),
                               pa.array([int(version)] * rows.num_rows, type=rows.schema.field(position).type))
        self._append(self._table_named(table), rows, "publish", note="append_batch")

    def _delete_where(self, table: str, condition: str, note: str) -> None:
        self._require_writable("retire")
        opened = self._get_table(self._table_named(table))
        if opened is None:
            return
        try:
            opened.delete(condition)
            _note_commit(note, opened.name)
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not remove rows in '{opened.name}' ({type(error).__name__}: {error})"
            ) from error

    def retire_others(self, table: str, document_ids, keep_version: int) -> None:
        """One commit: remove every row of these documents except version `keep_version` (the batch just admitted
        for them; a document that wrote no row in this table keeps none). Only for documents whose live version
        SQLite now records as `keep_version`."""
        ids = sorted({int(i) for i in document_ids})
        if ids:
            self._delete_where(table, f"document_id IN ({', '.join(map(str, ids))}) "
                                      f"AND row_version <> {int(keep_version)}", "retire_batch")

    def delete_versions(self, table: str, document_ids, version: int) -> None:
        """One commit: remove exactly version `version` of these documents' rows (a batch's rejected items)."""
        ids = sorted({int(i) for i in document_ids})
        if ids:
            self._delete_where(table, f"document_id IN ({', '.join(map(str, ids))}) "
                                      f"AND row_version = {int(version)}", "delete_batch_version")

    def replace_document(
        self,
        document_id: int,
        document_record: dict[str, Any] | None,
        chunk_records: list[dict[str, Any]],
    ) -> int:
        """Write and immediately retire older versions, for callers that keep no SQLite state
        (tests and tools). Product code uses write_document, records the version, then retire."""
        version = self.write_document(document_id, document_record, chunk_records)
        self.retire(document_id, version if chunk_records else None,
                    version if document_record is not None else None)
        return version

    def _delete(self, table_name: str, document_id: int) -> None:
        self._require_writable("delete")
        table = self._get_table(table_name)
        if table is None:
            return
        try:
            table.delete(f"document_id = {int(document_id)}")
            _note_commit('delete_document', table.name)
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not delete from '{table_name}' ({type(error).__name__}: {error})"
            ) from error

    def delete_document(self, document_id: int) -> None:
        self.delete_documents([document_id])

    def delete_documents(self, document_ids) -> None:
        """Every row of these documents, in one commit per table: a delete costs the same for one or for hundreds."""
        ids = ", ".join(map(str, sorted({int(i) for i in document_ids})))
        if ids:
            for table in ("filenames", "chunks"):
                self._delete_where(table, f"document_id IN ({ids})", "delete_documents")

    def delete_document_chunks(self, document_id: int) -> None:
        self._delete(self._chunks_table_name, document_id)

    def filename_texts(self, document_id: int) -> list[str]:
        """The filename text of every stored version of a document's filename row (usually one)."""
        table = self._get_table(self._documents_table_name)
        if table is None:
            return []
        try:
            rows = (table.search().where(f"document_id = {int(document_id)}")
                    .select(["filename_text"]).limit(None).to_list())
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not read filename rows ({type(error).__name__}: {error})"
            ) from error
        return [row["filename_text"] for row in rows]

    def chunk_embeddings(self, document_id: int, row_version: int) -> dict[str, list[float]]:
        """Chunk text -> stored vector for one version of a document's chunks (for reuse when the
        same text is embedded again). Identical texts share one entry: a vector depends only on
        its text and the index's model."""
        return {row["text"]: row["vector"] for row in self._version_rows(
            self._chunks_table_name, document_id, row_version, ["text", "vector"])}

    def chunk_rows(self, document_id: int, row_version: int) -> list[dict[str, Any]]:
        """One version of a document's chunk rows without vectors (quote verification of a candidate
        the phrase index did not list, §14.5)."""
        return self._version_rows(self._chunks_table_name, document_id, row_version,
                                  ["document_id", "chunk_index", "row_version", "content_hash", "text", "unit_type",
                                   "locator"])

    def file_vectors(self, versions: dict[int, int]) -> tuple[dict[int, np.ndarray], dict[int, str]]:
        """For each document in one version (`{document id: row version}`): the mean of its chunk vectors, and the text
        of its first chunk. One pass over the table; documents without stored chunks are missing from both."""
        table = self._get_table(self._chunks_table_name)
        if table is None or not versions:
            return {}, {}
        few = f"document_id IN ({','.join(str(int(d)) for d in versions)})" if len(versions) <= 500 else ""  # a few files: not the whole table
        try:
            asked = table.search().where(few) if few else table.search()
            rows = asked.select(["document_id", "row_version", "vector"]).limit(None).to_arrow()
            first = (table.search().where(f"chunk_index = 1 AND {few}" if few else "chunk_index = 1").select(["document_id", "row_version", "text"])
                     .limit(None).to_arrow().to_pylist())
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not read stored embeddings ({type(error).__name__}: {error})"
            ) from error
        ids, version = rows.column("document_id").to_numpy(), rows.column("row_version").to_numpy()
        vectors = rows.column("vector").combine_chunks().flatten().to_numpy(zero_copy_only=False).reshape(len(ids), -1)
        live = np.fromiter((versions.get(int(i)) == int(v) for i, v in zip(ids, version)), bool, len(ids))
        documents, place = np.unique(ids[live], return_inverse=True)
        sums = np.zeros((len(documents), vectors.shape[1] if len(ids) else 0), "f4")
        np.add.at(sums, place, vectors[live])
        counts = np.bincount(place, minlength=len(documents))
        return ({int(d): sums[i] / counts[i] for i, d in enumerate(documents)},
                {row["document_id"]: row["text"] for row in first if versions.get(row["document_id"]) == row["row_version"]})

    def filename_embedding(self, document_id: int, row_version: int) -> tuple[str, list[float]] | None:
        """(filename text, vector) of one version of a document's filename row, if stored."""
        rows = self._version_rows(self._documents_table_name, document_id, row_version,
                                  ["filename_text", "filename_vector"])
        return (rows[0]["filename_text"], rows[0]["filename_vector"]) if rows else None

    def _version_rows(self, table_name: str, document_id: int, row_version: int,
                      columns: list[str]) -> list[dict[str, Any]]:
        table = self._get_table(table_name)
        if table is None:
            return []
        try:
            return (table.search().where(f"document_id = {int(document_id)} AND row_version = {int(row_version)}")
                    .select(columns).limit(None).to_arrow().to_pylist())
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not read stored embeddings ({type(error).__name__}: {error})"
            ) from error

    def update_document_metadata(self, document_id: int, metadata_updates: dict[str, Any]) -> None:
        """Update the copied metadata (extension, size, created_at, modified_at) without re-embedding.

        The filename text is not accepted here: it changes only together with its vector
        (replace_filename), so a filename row never pairs a new name with an old embedding.
        """
        if not metadata_updates:
            return
        unknown = set(metadata_updates) - PROJECTION_COLUMNS
        if unknown:
            raise ValueError(f"not a projection column: {sorted(unknown)}")
        self._require_writable("repair")
        for table_name in (self._documents_table_name, self._chunks_table_name):
            table = self._get_table(table_name)
            if table is None:
                continue
            values = {k: v for k, v in metadata_updates.items() if k in set(table.schema.names)}
            if not values:
                continue
            self._require_space("repair", SMALL_WRITE_PEAK_BYTES)
            try:
                table.update(where=f"document_id = {int(document_id)}", values=values)
                _note_commit('update_metadata', table.name)
            except Exception as error:
                self._raise_if_disk_full("repair", error)
                raise VectorStoreUnavailable(
                    f"Could not update '{table_name}' ({type(error).__name__}: {error})"
                ) from error

    def version_summary(self) -> dict[int, dict[str, Any]]:
        """Per document: the chunk and filename row versions present, and each version's copied
        metadata and filename text. Used by the reconciler and the consistency checker."""
        summary: dict[int, dict[str, Any]] = {}
        columns = ["document_id", "row_version", "extension", "size", "created_at", "modified_at"]
        for kind, table_name, extra in (("chunks", self._chunks_table_name, []),
                                        ("filenames", self._documents_table_name, ["filename_text"])):
            table = self._get_table(table_name)
            if table is None:
                continue
            try:
                rows = table.search().select(columns + extra).limit(None).to_arrow().to_pylist()
            except Exception as error:
                raise VectorStoreUnavailable(
                    f"Could not read '{table_name}' ({type(error).__name__}: {error})"
                ) from error
            for row in rows:
                entry = summary.setdefault(int(row["document_id"]), {"chunks": {}, "filenames": {}})
                entry[kind].setdefault(int(row["row_version"]), {k: row[k] for k in columns[2:] + extra})
        return summary

    def maintain(self, retention: timedelta) -> None:
        """Compact, bring full-text indexes up to date, and remove table snapshots older than
        `retention` (D-016's version-retention floor; P-011)."""
        self._require_writable("maintenance")
        for name in (self._documents_table_name, self._chunks_table_name):
            table = self._get_table(name)
            if table is None:
                continue
            self._require_space("maintenance", self._maintenance_estimate(table))
            test_barrier.barrier(test_barrier.BEFORE_OPTIMIZE)
            try:
                table.optimize(cleanup_older_than=retention)
                _note_commit('maintain', name)
            except Exception as error:
                self._raise_if_disk_full("maintenance", error)
                raise VectorStoreUnavailable(
                    f"Could not maintain '{name}' ({type(error).__name__}: {error})"
                ) from error

    @staticmethod
    def _maintenance_estimate(table: Any) -> int:
        """Estimated temporary space of optimising `table` (MAINTENANCE_PEAK_FACTOR x its live bytes)."""
        try:
            live = int((table.stats() or {}).get("total_bytes") or 0)
        except Exception:  # unknown size: fall back to the small-write estimate rather than refusing
            live = 0
        return max(SMALL_WRITE_PEAK_BYTES, int(MAINTENANCE_PEAK_FACTOR * live))

    def live_bytes(self) -> dict[str, int | None]:
        """Each table's live (latest-version) data bytes as LanceDB reports them (`stats()['total_bytes']`, a
        logical size, not files on disk); None when a table cannot be read. Read-only."""
        sizes: dict[str, int | None] = {}
        if not self._db_path.is_dir():  # never create the folder just to measure it
            return {self._chunks_table_name: 0, self._documents_table_name: 0}
        for name in (self._chunks_table_name, self._documents_table_name):
            try:
                if not self._table_exists(name):
                    sizes[name] = 0
                    continue
                table = self._get_db().open_table(name)
                sizes[name] = int((table.stats() or {}).get("total_bytes") or 0)
            except Exception:
                sizes[name] = None
        return sizes

    def list_document_ids(self) -> set[int]:
        """Document ids present in either table (used by the reconciler)."""
        ids: set[int] = set()
        for table_name in (self._documents_table_name, self._chunks_table_name):
            table = self._get_table(table_name)
            if table is None:
                continue
            try:
                column = table.search().select(["document_id"]).limit(None).to_arrow().column("document_id")
            except Exception as error:
                raise VectorStoreUnavailable(
                    f"Could not read ids from '{table_name}' ({type(error).__name__}: {error})"
                ) from error
            ids.update(int(value) for value in column.to_pylist())
        return ids

    # --- searches -----------------------------------------------------------------------------

    def _search(self, table_name: str, query: Any, limit: int, conditions: Sequence[Condition],
                **search_args: Any) -> list[dict[str, Any]]:
        try:
            where = render(conditions)
        except MatchesNothing:
            return []
        table = self._get_table_for_search(table_name)
        if table is None:
            return []
        if search_args.get("query_type") == "fts" and table_name in self._fts_missing:
            raise FullTextMissing(f"The full-text index of '{table_name}' is missing; the indexing owner "
                                  "will create it")
        schema, _ = self._layout[table_name]
        try:
            builder = table.search(query, **search_args)
            if where:
                builder = builder.where(where, prefilter=True)  # never post-filter (D-028 item 4)
            # The relevance column is selected explicitly: LanceDB stops adding it implicitly in a
            # future version, and ranking needs it (_score for full text, _distance for vectors).
            score = "_score" if search_args.get("query_type") == "fts" else "_distance"
            columns = [n for n in schema.names if n not in _VECTOR_COLUMNS] + [score]
            return builder.select(columns).limit(limit).to_list()
        except Exception as error:
            raise ChannelUnavailable(
                f"Search on '{table_name}' failed ({type(error).__name__}: {error})"
            ) from error

    def search_chunks_lexical(self, query: str, limit: int = 10,
                              conditions: Sequence[Condition] = ()) -> list[dict[str, Any]]:
        if not query or not query.strip():
            return []
        return self._search(self._chunks_table_name, query.strip(), limit, conditions, query_type="fts")

    def search_chunks_phrase(self, phrase: str, limit: int = 400,
                             conditions: Sequence[Condition] = ()) -> PhraseHits:
        """Chunks containing `phrase`: positional index candidates, each verified against its text."""
        if not fold(phrase):
            raise ValueError("a quoted phrase needs at least one word")
        rows = self._search(self._chunks_table_name, PhraseQuery(phrase, "text"), limit, conditions,
                            query_type="fts")
        truncated = len(rows) >= limit
        if self._unindexed_rows(self._chunks_table_name, "text"):
            # Phrase queries see only indexed rows; an all-words query also scans rows written since
            # the last re-index, so recently processed files are never silently missed.
            extra = self._search(self._chunks_table_name,
                                 MatchQuery(phrase, "text", operator=FullTextOperator.AND), limit, conditions,
                                 query_type="fts")
            truncated = truncated or len(extra) >= limit
            seen = {(r["document_id"], r["chunk_index"], r["row_version"]) for r in rows}
            rows += [r for r in extra if (r["document_id"], r["chunk_index"], r["row_version"]) not in seen]
        verified = [row for row in rows if contains_phrase(row["text"] or "", phrase)]
        return PhraseHits(rows=verified, candidates=len(rows), truncated=truncated)

    def _unindexed_rows(self, table_name: str, column: str) -> int:
        table = self._get_table_for_search(table_name)
        if table is None:
            return 0
        try:
            for index in table.list_indices():
                if column in getattr(index, "columns", []) and str(getattr(index, "index_type", "")).upper() == "FTS":
                    return int(table.index_stats(index.name).num_unindexed_rows)
        except Exception as error:
            raise ChannelUnavailable(f"Could not read index statistics ({type(error).__name__}: {error})") from error
        return 0

    def search_chunks_vector(self, vector: Sequence[float], limit: int = 10,
                             conditions: Sequence[Condition] = ()) -> list[dict[str, Any]]:
        if not len(vector):
            return []
        return self._search(self._chunks_table_name, list(vector), limit, conditions, vector_column_name="vector")

    def search_filenames_lexical(self, query: str, limit: int = 10,
                                 conditions: Sequence[Condition] = ()) -> list[dict[str, Any]]:
        if not query or not query.strip():
            return []
        return self._search(self._documents_table_name, query.strip(), limit, conditions, query_type="fts")

    def search_filenames_vector(self, vector: Sequence[float], limit: int = 10,
                                conditions: Sequence[Condition] = ()) -> list[dict[str, Any]]:
        if not len(vector):
            return []
        return self._search(self._documents_table_name, list(vector), limit, conditions,
                            vector_column_name="filename_vector")

    def optimize(self, table_name: str | None = None) -> None:
        """Compact files and bring the full-text indexes up to date."""
        self._require_writable("maintenance")
        names = [table_name] if table_name is not None else [self._documents_table_name, self._chunks_table_name]
        for name in names:
            table = self._get_table(name)
            if table is not None:
                self._require_space("maintenance", self._maintenance_estimate(table))
                table.optimize()
                _note_commit('optimize', table.name)
