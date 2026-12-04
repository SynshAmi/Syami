import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
import time
from typing import Any

import lancedb
from lancedb.index import FTS
from lancedb.query import FullTextOperator, MatchQuery, PhraseQuery
import pyarrow as pa

from syami.domain.phrases import contains_phrase, fold

from syami.infrastructure.runtime.paths import default_lancedb_path
from syami.infrastructure.vector.errors import (
    ChannelUnavailable,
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

_VECTOR_COLUMNS = {"vector", "filename_vector"}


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
    """

    def __init__(
        self,
        db_path: Path | str | None = None,
        chunks_table_name: str = "chunks",
        documents_table_name: str = "documents",
        auto_optimize_threshold: int = 50,
        model_id: str | None = None,
    ):
        # None means the configured data root (D-022).
        self._db_path = Path(db_path) if db_path is not None else default_lancedb_path()
        # The embedding model of every vector in this index, when known (from the index registry).
        # Processing refuses to write vectors from a different model (D-050).
        self.model_id = model_id
        self._chunks_table_name = chunks_table_name
        self._documents_table_name = documents_table_name
        self._auto_optimize_threshold = auto_optimize_threshold
        self._db: Any | None = None
        self._verified: set[str] = set()
        self._layout = {
            chunks_table_name: (CHUNKS_SCHEMA, "text"),
            documents_table_name: (FILENAMES_SCHEMA, "filename_text"),
        }

    # --- tables -----------------------------------------------------------------------------

    def _get_db(self) -> Any:
        if self._db is None:
            self._db_path.mkdir(parents=True, exist_ok=True)
            self._db = lancedb.connect(str(self._db_path))
        return self._db

    def _table_exists(self, table_name: str) -> bool:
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
        if fts is None:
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

    @classmethod
    def _create_fts(cls, table: Any, column: str) -> None:
        try:
            table.create_index(column, config=FTS(**FTS_CONFIG), replace=False)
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
            if cls._fts_details(table, column) is not None:
                return
            raise VectorStoreUnavailable(
                f"Could not create the full-text index ({type(error).__name__}: {error})") from error

    def _create_table(self, table_name: str) -> Any:
        schema, fts_column = self._layout[table_name]
        # mode="create" raises instead of replacing a table that appeared meanwhile (D-020).
        table = self._get_db().create_table(table_name, schema=schema, mode="create")
        self._create_fts(table, fts_column)
        self._verified.add(table_name)
        return table

    def _get_table_for_search(self, table_name: str) -> Any | None:
        try:
            return self._get_table(table_name)
        except VectorStoreUnavailable as error:
            raise ChannelUnavailable(str(error)) from error

    def _maybe_auto_optimize(self, table: Any) -> None:
        if self._auto_optimize_threshold <= 0:
            return
        # Rows written after the last re-index are still searched (D-048), so re-indexing is
        # batched. A failure is logged and left for a later optimisation.
        try:
            for index in table.list_indices():
                if str(getattr(index, "index_type", "")).upper() != "FTS":
                    continue
                if getattr(index, "num_unindexed_rows", 0) >= self._auto_optimize_threshold:
                    table.optimize()
                    return
        except (OSError, RuntimeError, ValueError) as error:
            logger.warning(
                "Automatic index optimisation failed (%s); it will be retried on a later write.",
                type(error).__name__,
            )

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

    def _add(self, table_name: str, document_id: int, records: list[dict[str, Any]], version: int) -> None:
        """Add rows under `version`. Nothing is removed: older versions stay until retired."""
        if not records:
            return
        document_id = int(document_id)
        if any(int(record["document_id"]) != document_id for record in records):
            raise ValueError("every record must belong to the document being written")
        rows = self._rows(table_name, records, version)
        table = self._get_table(table_name)
        try:
            if table is None:
                table = self._create_table(table_name)
            table.add(rows)
        except VectorStoreError:
            raise
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not write '{table_name}' ({type(error).__name__}: {error})"
            ) from error
        self._maybe_auto_optimize(table)

    def _retire(self, table_name: str, document_id: int, keep_version: int | None) -> None:
        """Delete a document's rows except those of `keep_version` (None keeps nothing)."""
        table = self._get_table(table_name)
        if table is None:
            return
        condition = f"document_id = {int(document_id)}"
        if keep_version is not None:
            condition += f" AND row_version <> {int(keep_version)}"
        try:
            table.delete(condition)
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
        version = time.time_ns()
        self._add(self._chunks_table_name, document_id, chunk_records, version)
        self._add(self._documents_table_name, document_id,
                  [document_record] if document_record is not None else [], version)
        return version

    def write_filename(self, document_id: int, record: dict[str, Any]) -> int:
        """Add a new version of a document's filename row (text and vector together)."""
        version = time.time_ns()
        self._add(self._documents_table_name, document_id, [record], version)
        return version

    def retire(self, document_id: int, chunk_version: int | None, filename_version: int | None) -> None:
        """Remove every row of the document except the given live versions."""
        self._retire(self._chunks_table_name, document_id, chunk_version)
        self._retire(self._documents_table_name, document_id, filename_version)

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
        table = self._get_table(table_name)
        if table is None:
            return
        try:
            table.delete(f"document_id = {int(document_id)}")
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not delete from '{table_name}' ({type(error).__name__}: {error})"
            ) from error

    def delete_document(self, document_id: int) -> None:
        self._delete(self._documents_table_name, document_id)
        self._delete(self._chunks_table_name, document_id)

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
                                  ["document_id", "chunk_index", "row_version", "content_hash", "text"])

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
        for table_name in (self._documents_table_name, self._chunks_table_name):
            table = self._get_table(table_name)
            if table is None:
                continue
            values = {k: v for k, v in metadata_updates.items() if k in set(table.schema.names)}
            if not values:
                continue
            try:
                table.update(where=f"document_id = {int(document_id)}", values=values)
            except Exception as error:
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
        for name in (self._documents_table_name, self._chunks_table_name):
            table = self._get_table(name)
            if table is None:
                continue
            try:
                table.optimize(cleanup_older_than=retention)
            except Exception as error:
                raise VectorStoreUnavailable(
                    f"Could not maintain '{name}' ({type(error).__name__}: {error})"
                ) from error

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
        names = [table_name] if table_name is not None else [self._documents_table_name, self._chunks_table_name]
        for name in names:
            table = self._get_table(name)
            if table is not None:
                table.optimize()
