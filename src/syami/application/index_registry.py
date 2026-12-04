"""Which LanceDB index is active (S4 M3b; D-050).

SQLite's `vector_indexes` table lists every index Syami has created: its folder (next to the
SQLite file), layout version, embedding model and state:
- `active`: the index searches and normal processing use (at most one);
- `building`: a separate index being built after a model or layout change (at most one);
- `previous`: an index that was active before a switch, kept until the owner discards it;
- `abandoned` / `discarded`: build given up / previous index deleted by the owner.

On first use the existing `lancedb` folder is registered: as `active` when its layout is current
(or it does not exist yet), otherwise as `previous`, so it is kept and a new index gets built.
"""
from dataclasses import dataclass
from pathlib import Path
import shutil
import time

from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.runtime.paths import LANCEDB_DIRNAME, default_sqlite_path
from syami.infrastructure.vector.errors import VectorSchemaMismatch
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
from syami.infrastructure.vector.schema import EMBEDDING_MODEL_ID, VECTOR_SCHEMA_VERSION

CURRENT_SPEC = (VECTOR_SCHEMA_VERSION, EMBEDDING_MODEL_ID)


@dataclass(frozen=True)
class IndexRecord:
    id: int
    directory: Path
    schema_version: int | None
    model_id: str | None
    state: str

    @property
    def spec(self) -> tuple[int | None, str | None]:
        return (self.schema_version, self.model_id)

    @property
    def is_current(self) -> bool:
        return self.spec == CURRENT_SPEC


class IndexRegistryError(RuntimeError):
    """An index operation was refused (wrong state, or a folder outside the data root)."""


def base_dir(db_path=None) -> Path:
    """Index folders live next to the SQLite file."""
    return Path(db_path if db_path is not None else default_sqlite_path()).resolve().parent


def _record(row, db_path) -> IndexRecord:
    return IndexRecord(row["id"], base_dir(db_path) / row["directory"], row["schema_version"], row["model_id"],
                       row["state"])


def _layout_is_current(directory: Path) -> bool:
    """True when the folder's tables (if any) have the current layout. Raises if unreadable."""
    store = LanceDBVectorStore(db_path=directory)
    try:
        for table in ("chunks", "documents"):
            store._get_table(table)
    except VectorSchemaMismatch:
        return False
    return True


def ensure_registry(db_path=None) -> None:
    """Register the existing index folder on first use (never deletes or rewrites it)."""
    init_db(db_path=db_path)
    connection = get_connection(db_path)
    try:
        if connection.execute("SELECT 1 FROM vector_indexes LIMIT 1").fetchone():
            return
        directory = base_dir(db_path) / LANCEDB_DIRNAME
        if not directory.exists() or _layout_is_current(directory):
            values = (LANCEDB_DIRNAME, VECTOR_SCHEMA_VERSION, EMBEDDING_MODEL_ID, "active", time.time(), time.time())
        else:  # an older layout: kept as previous; search falls back to name and metadata until rebuilt
            values = (LANCEDB_DIRNAME, None, None, "previous", time.time(), None)
        # OR IGNORE: the model warm-up and the background lane may register it at the same moment.
        connection.execute(
            "INSERT OR IGNORE INTO vector_indexes (directory, schema_version, model_id, state, created_at, activated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)", values)
        connection.commit()
    finally:
        connection.close()


def index_in_state(db_path, state: str) -> IndexRecord | None:
    connection = get_connection(db_path)
    try:
        row = connection.execute("SELECT * FROM vector_indexes WHERE state = ? ORDER BY id DESC LIMIT 1",
                                 (state,)).fetchone()
        return _record(row, db_path) if row else None
    finally:
        connection.close()


def list_indexes(db_path=None) -> list[IndexRecord]:
    connection = get_connection(db_path)
    try:
        return [_record(row, db_path) for row in connection.execute("SELECT * FROM vector_indexes ORDER BY id")]
    finally:
        connection.close()


def open_store(record: IndexRecord, **options) -> LanceDBVectorStore:
    return LanceDBVectorStore(db_path=record.directory, model_id=record.model_id, **options)


def active_store(db_path=None, **options) -> LanceDBVectorStore | None:
    """The active index's store, or None while no index is active (e.g. during a first rebuild)."""
    ensure_registry(db_path)
    record = index_in_state(db_path, "active")
    return open_store(record, **options) if record else None


def discard_previous(db_path, index_id: int) -> None:
    """Delete a previous index's folder. Only on the owner's explicit request (D-050)."""
    connection = get_connection(db_path)
    try:
        row = connection.execute("SELECT * FROM vector_indexes WHERE id = ?", (index_id,)).fetchone()
        if row is None or row["state"] != "previous":
            raise IndexRegistryError(f"index {index_id} is not a previous index; nothing was deleted")
        record = _record(row, db_path)
        base = base_dir(db_path)
        if record.directory.resolve().parent != base or not record.directory.name.startswith(LANCEDB_DIRNAME):
            raise IndexRegistryError(f"refusing to delete {record.directory}: not an index folder of this data root")
        if record.directory.exists():
            shutil.rmtree(record.directory)
        connection.execute("UPDATE vector_indexes SET state = 'discarded', retired_at = ? WHERE id = ?",
                           (time.time(), index_id))
        connection.commit()
    finally:
        connection.close()
