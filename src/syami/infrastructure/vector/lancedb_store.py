import logging
from collections.abc import Sequence
from pathlib import Path
import time
from typing import Any

import lancedb
import pyarrow as pa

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
    ):
        # None means the configured data root (D-022).
        self._db_path = Path(db_path) if db_path is not None else default_lancedb_path()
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

    @staticmethod
    def _create_fts(table: Any, column: str) -> None:
        table.create_fts_index(column, replace=False, **FTS_CONFIG)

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

    def _replace(self, table_name: str, document_id: int, records: list[dict[str, Any]]) -> None:
        document_id = int(document_id)
        if any(int(record["document_id"]) != document_id for record in records):
            raise ValueError("every record must belong to the document being replaced")
        version = time.time_ns()
        rows = self._rows(table_name, records, version) if records else None
        table = self._get_table(table_name)
        try:
            if rows is not None:
                if table is None:
                    table = self._create_table(table_name)
                table.add(rows)  # 1. the new version
            if table is not None:  # 2. only then retire every older version
                table.delete(f"document_id = {document_id} AND row_version <> {version}")
        except VectorStoreError:
            raise
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not write '{table_name}' ({type(error).__name__}: {error})"
            ) from error
        if table is not None:
            self._maybe_auto_optimize(table)

    def replace_document(
        self,
        document_id: int,
        document_record: dict[str, Any] | None,
        chunk_records: list[dict[str, Any]],
    ) -> None:
        """Replace a document's chunk rows and filename row (None removes the filename row)."""
        self._replace(self._chunks_table_name, document_id, chunk_records)
        self._replace(self._documents_table_name, document_id,
                      [document_record] if document_record is not None else [])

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

    def update_document_metadata(self, document_id: int, metadata_updates: dict[str, Any]) -> None:
        """Update copied metadata (and the filename text) without re-embedding content.

        Accepted keys: extension, size, created_at, modified_at, filename_text.
        """
        if not metadata_updates:
            return
        unknown = set(metadata_updates) - PROJECTION_COLUMNS - {"filename_text"}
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
            return builder.select([n for n in schema.names if n not in _VECTOR_COLUMNS]).limit(limit).to_list()
        except Exception as error:
            raise ChannelUnavailable(
                f"Search on '{table_name}' failed ({type(error).__name__}: {error})"
            ) from error

    def search_chunks_lexical(self, query: str, limit: int = 10,
                              conditions: Sequence[Condition] = ()) -> list[dict[str, Any]]:
        if not query or not query.strip():
            return []
        return self._search(self._chunks_table_name, query.strip(), limit, conditions, query_type="fts")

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
