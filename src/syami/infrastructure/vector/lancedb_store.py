import logging
from pathlib import Path
from typing import Any

import lancedb
from lancedb.index import FTS

from syami.infrastructure.runtime.paths import default_lancedb_path
from syami.infrastructure.vector.errors import (
    ChannelUnavailable,
    VectorStoreError,
    VectorStoreUnavailable,
)


logger = logging.getLogger(__name__)


class LanceDBVectorStore:
    """Derived chunk and title representations (SQLite stays authoritative).

    A table that does not exist yet is a healthy empty state. A table that
    exists, or may exist, but cannot be listed or opened raises
    VectorStoreUnavailable; it is never recreated or overwritten (D-020).
    """

    def __init__(
        self,
        db_path: Path | str | None = None,
        chunks_table_name: str = "chunks",
        documents_table_name: str = "documents",
        table_name: str | None = None,
        auto_optimize_threshold: int = 50,
    ):
        # None means the configured data root (D-022).
        self._db_path = Path(db_path) if db_path is not None else default_lancedb_path()
        self._chunks_table_name = table_name or chunks_table_name
        self._documents_table_name = documents_table_name
        self._auto_optimize_threshold = auto_optimize_threshold
        self._db: Any | None = None

    def _maybe_auto_optimize(self, table: Any) -> None:
        if self._auto_optimize_threshold <= 0:
            return

        # Optimisation only refreshes the full-text index; the data is already
        # written. A failure here is logged and left for a later optimisation.
        try:
            for index in table.list_indices():
                if str(getattr(index, "index_type", "")).upper() != "FTS":
                    continue

                unindexed = getattr(index, "num_unindexed_rows", 0)
                if unindexed >= self._auto_optimize_threshold:
                    table.optimize()
                    return
        except (OSError, RuntimeError, ValueError) as error:
            logger.warning(
                "Automatic index optimisation failed (%s); it will be retried on a later write.",
                type(error).__name__,
            )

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
        """Return the table, or None only if it does not exist.

        Raises VectorStoreUnavailable if the table cannot be listed or opened.
        """
        if not self._table_exists(table_name):
            return None

        try:
            return self._get_db().open_table(table_name)
        except Exception as error:
            raise VectorStoreUnavailable(
                f"Could not open LanceDB table '{table_name}' "
                f"({type(error).__name__}: {error})"
            ) from error

    def _get_table_for_search(self, table_name: str) -> Any | None:
        try:
            return self._get_table(table_name)
        except VectorStoreUnavailable as error:
            raise ChannelUnavailable(str(error)) from error

    def _has_fts_index(self, table: Any, column_name: str) -> bool:
        for idx in table.list_indices():
            cols = getattr(idx, "columns", [])
            idx_type = str(getattr(idx, "index_type", "")).upper()
            if column_name in cols and idx_type == "FTS":
                return True
        return False

    def _ensure_fts_index(
        self,
        table_name: str,
        column_name: str,
    ) -> None:
        table = self._get_table(table_name)
        if table is None:
            return

        if self._has_fts_index(table, column_name):
            return

        table.create_index(column_name, config=FTS())

    def _replace_records_in_table(
        self,
        table_name: str,
        document_id: int,
        records: list[dict[str, Any]],
        write_batch_size: int = 100,
    ) -> None:
        db = self._get_db()
        table = self._get_table(table_name)

        if table is not None:
            table.delete(f"document_id = {document_id}")

            if records:
                for i in range(0, len(records), write_batch_size):
                    batch = records[i:i + write_batch_size]
                    table.add(batch)
        else:
            if records:
                # The table was confirmed absent by _get_table. mode="create"
                # raises instead of replacing a table that appeared meanwhile.
                db.create_table(
                    table_name,
                    data=records[:write_batch_size],
                    mode="create",
                )
                table = db.open_table(table_name)

                for i in range(write_batch_size, len(records), write_batch_size):
                    batch = records[i:i + write_batch_size]
                    table.add(batch)

        if table_name == self._chunks_table_name:
            self._ensure_fts_index(table_name, column_name="text")
        elif table_name == self._documents_table_name:
            self._ensure_fts_index(table_name, column_name="title")

        if table is not None:
            self._maybe_auto_optimize(table)

    def _delete_records_from_table(
        self,
        table_name: str,
        document_id: int,
    ) -> None:
        table = self._get_table(table_name)

        if table is not None:
            try:
                table.delete(f"document_id = {int(document_id)}")
            except Exception as error:
                raise VectorStoreUnavailable(
                    f"Could not delete from '{table_name}' ({type(error).__name__}: {error})"
                ) from error

    def list_document_ids(self) -> set[int]:
        """Document ids present in either table (used by the reconciler)."""
        ids: set[int] = set()
        for table_name in (self._documents_table_name, self._chunks_table_name):
            table = self._get_table(table_name)
            if table is None:
                continue
            try:
                column = (
                    table.search()
                    .select(["document_id"])
                    .limit(None)
                    .to_arrow()
                    .column("document_id")
                )
            except Exception as error:
                raise VectorStoreUnavailable(
                    f"Could not read ids from '{table_name}' ({type(error).__name__}: {error})"
                ) from error
            ids.update(int(value) for value in column.to_pylist())
        return ids

    def replace_document(
        self,
        document_id: int,
        document_record: dict[str, Any] | None,
        chunk_records: list[dict[str, Any]],
        write_batch_size: int = 100,
    ) -> None:
        if document_record is not None:
            self._replace_records_in_table(
                self._documents_table_name,
                document_id,
                [document_record],
                write_batch_size=write_batch_size,
            )
        else:
            self._delete_records_from_table(
                self._documents_table_name,
                document_id,
            )

        self._replace_records_in_table(
            self._chunks_table_name,
            document_id,
            chunk_records,
            write_batch_size=write_batch_size,
        )

    def replace_document_chunks(
        self,
        document_id: int,
        records: list[dict[str, Any]],
        write_batch_size: int = 100,
    ) -> None:
        self._replace_records_in_table(
            self._chunks_table_name,
            document_id,
            records,
            write_batch_size=write_batch_size,
        )

    def delete_document(self, document_id: int) -> None:
        self._delete_records_from_table(
            self._documents_table_name,
            document_id,
        )
        self._delete_records_from_table(
            self._chunks_table_name,
            document_id,
        )

    def delete_document_chunks(self, document_id: int) -> None:
        self._delete_records_from_table(
            self._chunks_table_name,
            document_id,
        )

    def update_document_metadata(
        self,
        document_id: int,
        metadata_updates: dict[str, Any],
    ) -> None:
        """
        Updates metadata projections for a document across documents and chunks tables
        without re-embedding.
        """
        if not metadata_updates:
            return

        for table_name in (self._documents_table_name, self._chunks_table_name):
            table = self._get_table(table_name)
            if table is not None:
                schema_fields = set(table.schema.names)
                applicable_updates = {
                    k: v for k, v in metadata_updates.items() if k in schema_fields
                }
                if applicable_updates:
                    try:
                        table.update(
                            where=f"document_id = {int(document_id)}",
                            values=applicable_updates,
                        )
                    except VectorStoreError:
                        raise
                    except Exception as error:
                        raise VectorStoreUnavailable(
                            f"Could not update '{table_name}' ({type(error).__name__}: {error})"
                        ) from error

    def search_titles_lexical(
        self,
        query: str,
        limit: int = 10,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Executes lexical/FTS search over the documents table on the 'title' column.
        """
        if not query or not query.strip():
            return []

        table = self._get_table_for_search(self._documents_table_name)
        if table is None:
            return []

        builder = table.search(query.strip(), query_type="fts")
        if filter_expr:
            builder = builder.where(filter_expr)

        return builder.limit(limit).to_list()

    def search_content_lexical(
        self,
        query: str,
        limit: int = 10,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Executes lexical/FTS search over the chunks table on the 'text' column.
        Preserves document_id and chunk_index.
        """
        if not query or not query.strip():
            return []

        table = self._get_table_for_search(self._chunks_table_name)
        if table is None:
            return []

        builder = table.search(query.strip(), query_type="fts")
        if filter_expr:
            builder = builder.where(filter_expr)

        return builder.limit(limit).to_list()

    def search_titles_vector(
        self,
        vector: list[float],
        limit: int = 10,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Executes vector search over the documents table explicitly using 'title_vector'.
        """
        if not vector:
            return []

        table = self._get_table_for_search(self._documents_table_name)
        if table is None:
            return []

        builder = table.search(vector, vector_column_name="title_vector")
        if filter_expr:
            builder = builder.where(filter_expr)

        return builder.limit(limit).to_list()

    def search_content_vector(
        self,
        vector: list[float],
        limit: int = 10,
        filter_expr: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        Executes vector search over the chunks table using 'vector'.
        Preserves document_id and chunk_index.
        """
        if not vector:
            return []

        table = self._get_table_for_search(self._chunks_table_name)
        if table is None:
            return []

        builder = table.search(vector, vector_column_name="vector")
        if filter_expr:
            builder = builder.where(filter_expr)

        return builder.limit(limit).to_list()

    def _search_table(
        self,
        table_name: str,
        query: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        if not query or not query.strip():
            return []

        table = self._get_table_for_search(table_name)
        if table is None:
            return []

        return (
            table.search(query.strip(), query_type="fts")
            .limit(limit)
            .to_list()
        )

    def search_titles(
        self,
        query: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        return self.search_titles_lexical(
            query,
            limit=limit,
        )

    def search_text(
        self,
        query: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        return self.search_content_lexical(
            query,
            limit=limit,
        )

    def optimize(self, table_name: str | None = None) -> None:
        """
        Optimizes dataset files and indices for LanceDB tables (compaction, pruning, and index update).
        """
        target_tables = (
            [table_name]
            if table_name is not None
            else [self._documents_table_name, self._chunks_table_name]
        )

        for name in target_tables:
            table = self._get_table(name)
            if table is not None:
                table.optimize()
