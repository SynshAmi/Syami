"""Reversible absence (S4, SYAMI_INDEXING_PLAN_REVIEW.md §2.3–2.5, §5.4).

A file that a completed scan no longer finds, and whose path is confirmed absent (not merely unreadable), is
hidden from search at once (its document gets `deleted_at`, as every reader already understands), but nothing of
it is destroyed yet: its row, versions and search data stay under an **absence hold**. Then:

- **Moved into another scanned folder** (another scope, or a folder visited earlier): when a scan meets a new
  file whose volume-qualified file identity matches exactly one held document, whose old path is still
  absent, and which no live document already carries, the held document moves there: same document id, same
  content and search data (reused when the bytes are the same, re-read when they changed). No hash-based
  matching across scans: identical bytes do not prove a move (a copy then a delete looks the same).
- **Back at the same path:** restored without re-reading when its bytes are unchanged (hashed again, never
  trusted from size and date).
- **Gone for good:** a hold is finalised (handed to the ordinary tombstone clean-up, which deletes its search
  data) only when at least `HOLD_MIN_SECONDS` have passed **and** every enabled scanned folder on the same
  volume completed a scan that started after the absence **and read everything** (outcome `completed`: a
  post-absence round in which a move into any of them would have been found). A scan that could not read some
  folder (outcome `unreadable`), was stopped, failed, or never ran because the folder is unreachable does not
  count: the hold stays, with its data, until a full round succeeds or the folder is removed or disabled.

Not held: removals by an exclusion rule or a folder removal (deliberate), and an absent row whose file identity a
live document already carries (the move was already recorded as a new file). Holds survive restarts (SQLite).
"""
from __future__ import annotations

import logging
import os
import time
from typing import Any

from syami.infrastructure.vector.errors import VectorStoreError

logger = logging.getLogger(__name__)

HOLD_MIN_SECONDS = 24 * 3600.0
_AT_ONCE = 500  # tombstones finished together


def finish_tombstones(connection, vector_store: Any | None, document_ids) -> tuple[int, int]:
    """Delete the search data of these removed documents, then their rows. Returns (finished, kept): rows whose search
    data could not be deleted stay tombstones for a later run. Commits as it goes. Hundreds at once: one by one, the
    lists and scans that wait for the index stood still for half a minute after 600 files were left out."""
    ids, finished, kept = list(document_ids), 0, 0
    for at in range(0, len(ids), _AT_ONCE):
        batch = ids[at:at + _AT_ONCE]
        if vector_store is not None:
            try:
                vector_store.delete_documents(batch)
            except VectorStoreError as error:
                kept += len(batch)
                logger.warning("Search data of %d removed documents not deleted (%s); tombstones kept.", len(batch),
                               type(error).__name__)
                continue
        connection.executemany("DELETE FROM documents WHERE id = ? AND deleted_at IS NOT NULL", [(i,) for i in batch])
        connection.commit()
        finished += len(batch)
    return finished, kept


def volume_of(path: str) -> str:
    """The drive or network share a normalised path is on (`c:`, `\\\\server\\share`)."""
    return os.path.splitdrive(os.path.normcase(path))[0]


def hold(connection, rows: list[Any], scan_id: int, now: float | None = None) -> tuple[list[int], list[int]]:
    """Hide confirmed-absent rows. Returns (held ids, ids to tombstone as usual: their identity lives on in a
    live document). `rows` carry id, path, file_id, content_hash. The caller commits."""
    now = time.time() if now is None else now
    held, plain = [], []
    for row in rows:
        if row.file_id and connection.execute(
                "SELECT 1 FROM documents WHERE file_id = ? AND deleted_at IS NULL AND id != ? LIMIT 1",
                (row.file_id, row.id)).fetchone():
            plain.append(row.id)
            continue
        scope = connection.execute("SELECT scope_id FROM documents WHERE id = ?", (row.id,)).fetchone()
        connection.execute("UPDATE documents SET deleted_at = ? WHERE id = ?", (now, row.id))
        connection.execute(
            "INSERT OR REPLACE INTO absence_holds (document_id, file_id, volume, path, scope_id, content_hash, "
            "absent_at, scan_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (row.id, row.file_id, volume_of(row.path), row.path, scope["scope_id"] if scope else None,
             row.content_hash, now, scan_id))
        held.append(row.id)
    return held, plain


def held_match(connection, file_id: str | None, presence) -> Any | None:
    """The held document a newly seen file is the same object as, or None. Conservative: identity only, exactly
    one held candidate, no live document with that identity (an alias or a copy recorded already), and the old
    path still confirmed absent (`presence(path)` is the scanner's check)."""
    if not file_id:
        return None
    candidates = connection.execute(
        """SELECT h.document_id, h.path, d.file_id, d.content_hash, d.indexed_content_hash, d.size, d.modified_at
           FROM absence_holds h JOIN documents d ON d.id = h.document_id
           WHERE h.file_id = ? AND d.deleted_at IS NOT NULL""", (file_id,)).fetchall()
    if len(candidates) != 1:
        return None
    if connection.execute("SELECT 1 FROM documents WHERE file_id = ? AND deleted_at IS NULL LIMIT 1",
                          (file_id,)).fetchone():
        return None
    candidate = candidates[0]
    if presence(candidate["path"]) != "absent":
        return None
    return candidate


def release(connection, document_id: int) -> None:
    """The document is back (moved or reappeared): drop its hold. The caller clears `deleted_at` and commits."""
    connection.execute("DELETE FROM absence_holds WHERE document_id = ?", (document_id,))


def is_held(connection, document_id: int) -> bool:
    return connection.execute("SELECT 1 FROM absence_holds WHERE document_id = ?", (document_id,)).fetchone() is not None


def finalize_due(connection, now: float | None = None, min_seconds: float = HOLD_MIN_SECONDS) -> int:
    """End the holds whose post-absence round is complete (see the module): their documents become ordinary
    tombstones, finished by the reconciler. Returns the count. The caller commits."""
    now = time.time() if now is None else now
    holds = connection.execute("SELECT document_id, volume, absent_at FROM absence_holds WHERE absent_at <= ?",
                               (now - min_seconds,)).fetchall()
    if not holds:
        return 0
    scopes = connection.execute("SELECT id, path FROM scan_scopes WHERE enabled = 1").fetchall()
    finalised = 0
    for row in holds:
        same_volume = [s["id"] for s in scopes if volume_of(s["path"]) == row["volume"]]
        checked = all(connection.execute(
            "SELECT 1 FROM scan_sessions WHERE scope_id = ? AND status = 'completed' AND outcome = 'completed' "
            "AND started_at > ? LIMIT 1",
            (scope_id, row["absent_at"])).fetchone() for scope_id in same_volume)
        if checked:
            connection.execute("DELETE FROM absence_holds WHERE document_id = ?", (row["document_id"],))
            finalised += 1
    if finalised:
        logger.info("%d file(s) missing since an earlier scan were not found elsewhere; their search data is "
                    "removed.", finalised)
    return finalised
