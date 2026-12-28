"""Admission of LanceDB rows against SQLite, the authority (S4 task 8; D-016, D-017; invariants 5, 6, 8).

LanceDB returns candidates; only rows SQLite confirms become results. A row is admitted when:
- its document exists in SQLite and is not deleted;
- its version is the document's live version (a crash between writing a new version and retiring
  the old one never leaves two versions valid);
- for chunk rows: the content hash equals the file's current hash and the content state is
  `content_indexed`, so stale content never reaches normal results (D-017);
- every hard condition holds on SQLite's values, not on LanceDB's copies, so a stale copy can
  never return a file that violates a hard constraint.

S6 calls this on every candidate. Opt-in broader search may pass allow_stale=True (D-014).
"""
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from syami.domain.document import ContentState, says_something
from syami.infrastructure.vector.filters import Condition, holds

_COLUMNS = ("id", "deleted_at", "extension", "size", "created_at", "modified_at", "content_hash",
            "content_state", "indexed_chunk_version", "indexed_filename_version")


@dataclass
class Admission:
    rows: list[dict[str, Any]]
    rejected: Counter = field(default_factory=Counter)  # reason -> count, for diagnostics


def _documents(connection, ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    ids = sorted({int(i) for i in ids})
    found: dict[int, dict[str, Any]] = {}
    for start in range(0, len(ids), 500):
        batch = ids[start:start + 500]
        placeholders = ",".join("?" for _ in batch)
        for row in connection.execute(
            f"SELECT {', '.join(_COLUMNS)} FROM documents WHERE id IN ({placeholders})", batch
        ):
            found[row["id"]] = dict(row)
    return found


def _admit(rows: list[dict[str, Any]], connection, conditions: Sequence[Condition], chunks: bool,
           allow_stale: bool) -> Admission:
    documents = _documents(connection, (r["document_id"] for r in rows))
    admission = Admission(rows=[])
    for row in rows:
        document = documents.get(int(row["document_id"]))
        if document is None or document["deleted_at"] is not None:
            admission.rejected["unknown_or_deleted"] += 1
            continue
        if chunks and not says_something(row.get("text") or "x x"):  # an older index holds ".", "}" and unreadable pages,
            admission.rejected["no_words"] += 1  # which the model puts close to any short or odd search
            continue
        live = document["indexed_chunk_version"] if chunks else document["indexed_filename_version"]
        if live is None or int(row["row_version"]) != int(live):
            admission.rejected["not_live_version"] += 1
            continue
        if chunks and not allow_stale and (
            row.get("content_hash") != document["content_hash"]
            or document["content_state"] != ContentState.CONTENT_INDEXED.value
        ):
            admission.rejected["stale_content"] += 1
            continue
        values = {"document_id": document["id"], **{k: document[k] for k in
                                                    ("extension", "size", "created_at", "modified_at")}}
        if not holds(conditions, values):
            admission.rejected["violates_hard_constraint"] += 1
            continue
        admission.rows.append(row)
    return admission


def admit_chunks(rows: list[dict[str, Any]], connection, conditions: Sequence[Condition] = (),
                 allow_stale: bool = False) -> Admission:
    """Chunk rows SQLite confirms (live version, current content, hard conditions on SQLite values)."""
    return _admit(rows, connection, conditions, chunks=True, allow_stale=allow_stale)


def admit_filenames(rows: list[dict[str, Any]], connection, conditions: Sequence[Condition] = ()) -> Admission:
    """Filename rows SQLite confirms (live version, hard conditions on SQLite values)."""
    return _admit(rows, connection, conditions, chunks=False, allow_stale=False)
