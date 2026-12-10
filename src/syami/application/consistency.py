"""Consistency between SQLite (authoritative) and LanceDB (derived) (E8 gate 1; S4 M3a).

find_inconsistencies() lists every disagreement. After the reconciler has run against a healthy
store, the list must be empty; the E8 failure-injection tests assert exactly that.
"""
from dataclasses import dataclass
from typing import Any

from syami.domain.document import ContentState
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.vector.schema import PROJECTION_COLUMNS, projection


@dataclass(frozen=True)
class Inconsistency:
    kind: str
    document_id: int
    detail: str = ""


def find_inconsistencies(db_path, vector_store: Any) -> list[Inconsistency]:
    """Every way LanceDB currently disagrees with SQLite. Raises if the store cannot be read."""
    summary = vector_store.version_summary()
    connection = get_connection(db_path)
    try:
        documents = {row["id"]: dict(row) for row in connection.execute(
            """SELECT id, filename, extension, size, created_at, modified_at, deleted_at, content_state,
                      vector_sync_pending, indexed_chunk_version, indexed_filename_version FROM documents""")}
    finally:
        connection.close()

    connection = get_connection(db_path)
    try:  # documents held after an absence keep their rows on purpose (S4, absence.py)
        held = {row[0] for row in connection.execute("SELECT document_id FROM absence_holds")}
    finally:
        connection.close()

    found: list[Inconsistency] = []
    for document_id in sorted(set(summary) - set(documents)):
        found.append(Inconsistency("orphan", document_id, "rows for a document SQLite does not know"))

    for document_id, document in sorted(documents.items()):
        stored = summary.get(document_id, {"chunks": {}, "filenames": {}})
        if document["deleted_at"] is not None:
            if (stored["chunks"] or stored["filenames"]) and document_id not in held:
                found.append(Inconsistency("tombstone_with_rows", document_id))
            continue
        if document["vector_sync_pending"]:
            found.append(Inconsistency("sync_pending", document_id))

        live_chunks, live_name = document["indexed_chunk_version"], document["indexed_filename_version"]
        content_indexed = document["content_state"] == ContentState.CONTENT_INDEXED.value
        if content_indexed and (live_chunks is None or live_chunks not in stored["chunks"]):
            found.append(Inconsistency("missing_live_chunks", document_id))
        if live_name is not None and live_name not in stored["filenames"]:
            found.append(Inconsistency("missing_live_filename", document_id))
        extra = (set(stored["chunks"]) - {live_chunks}) | (set(stored["filenames"]) - {live_name})
        if extra:
            found.append(Inconsistency("leftover_versions", document_id, f"{len(extra)} version(s)"))

        if document["vector_sync_pending"]:
            continue  # its copies are known to be out of date and queued for repair
        expected = projection(document["filename"], document["extension"], document["size"],
                              document["created_at"], document["modified_at"])
        for kind, live in (("chunks", live_chunks), ("filenames", live_name)):
            copy = stored[kind].get(live)
            if copy is None:
                continue
            wrong = [key for key in PROJECTION_COLUMNS if copy[key] != expected[key]]
            if wrong:
                found.append(Inconsistency("stale_copied_metadata", document_id, f"{kind}: {', '.join(sorted(wrong))}"))
            if kind == "filenames" and copy["filename_text"] != expected["filename_text"]:
                found.append(Inconsistency("stale_filename", document_id))
    return found
