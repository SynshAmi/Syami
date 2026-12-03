"""What `/status` reports (M2): folders, index contents, the processing queue and failures.

Read-only: it counts rows in SQLite and never touches files, LanceDB or the network. The session adds
what only it knows (the background lane, the models) when it renders the report.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from syami.application.folders import Folder, list_folders
from syami.domain.document import ContentState, ExtractionStatus
from syami.infrastructure.database.db import get_connection, init_db


@dataclass(frozen=True)
class IndexStatus:
    folders: tuple[Folder, ...]
    files: int  # live rows (every file in the folders, D-018)
    content: dict[str, int] = field(default_factory=dict)  # content_state -> count; "not_processed" for NULL
    queued: int = 0  # waiting for extraction (pending or in progress)
    failed: int = 0  # extraction failed (retried under P-010)
    awaiting_cleanup: int = 0  # tombstones the reconciler still has to finish
    index_model: str | None = None  # the active vector index's embedding model
    index_building: bool = False  # a separate index is being built (D-050)


def index_status(db_path=None) -> IndexStatus:
    init_db(db_path)
    connection = get_connection(db_path)
    try:
        live = "deleted_at IS NULL"
        files = connection.execute(f"SELECT COUNT(*) FROM documents WHERE {live}").fetchone()[0]
        content = {state.value: 0 for state in ContentState}
        content["not_processed"] = 0
        for row in connection.execute(
                f"SELECT content_state, COUNT(*) AS n FROM documents WHERE {live} GROUP BY content_state"):
            content[row["content_state"] or "not_processed"] = row["n"]
        queued = connection.execute(
            f"SELECT COUNT(*) FROM documents WHERE {live} AND processing_status IN (?, ?)",
            (ExtractionStatus.PENDING.value, ExtractionStatus.PROCESSING.value)).fetchone()[0]
        failed = connection.execute(f"SELECT COUNT(*) FROM documents WHERE {live} AND processing_status = ?",
                                    (ExtractionStatus.FAILED.value,)).fetchone()[0]
        cleanup = connection.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NOT NULL").fetchone()[0]
        active = connection.execute("SELECT model_id FROM vector_indexes WHERE state = 'active'").fetchone()
        building = connection.execute("SELECT 1 FROM vector_indexes WHERE state = 'building'").fetchone() is not None
    finally:
        connection.close()
    return IndexStatus(tuple(list_folders(db_path)), files, content, queued, failed, cleanup,
                       active["model_id"] if active else None, building)
