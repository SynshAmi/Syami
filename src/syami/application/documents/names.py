"""Filename rows for files Syami cannot read (D-122, the D-006 follow-up in results.md "Unsupported files and name
search").

Every read file has a filename row in the index: its name as words (`filename_text`) and an embedding of those
words. Files of an unsupported type (recorded at the scan, never queued, D-051) and files whose reading failed had
none, so plain words in a search never reached them; only the exact name and `name:` did. This step gives them the
same filename row. It embeds the **name only**: no content is read, invented or claimed. Their content state stays
`unsupported` or `metadata_only`, and they never get chunk rows, so content search is unchanged; D-006 still holds
(a name is title evidence).

A row is published the way every row is (S4 M3a, G1.3):
1. the rows of a group of documents are appended in one commit under one version; nothing is visible yet, because
   search admits only the version SQLite records as live;
2. one SQLite transaction records that version for each document that still qualifies (not removed, not renamed,
   not claimed for reading, still without a filename row);
3. the rows of documents that no longer qualify are deleted (one commit). A crash at any point leaves rows that are
   not live, which the reconciler removes.

Later, everything follows the existing mechanisms: a rename or a metadata change flags the document for the
reconciler (`vector_sync_pending`), which re-embeds the name; a read that succeeds publishes a new filename row and
retires this one; a removal tombstones it; a rebuild (D-050) leaves these documents out and the switch clears their
version, so this step writes them into the new index.

Names are embedded one at a time, as processing does; batching embeddings across documents is deferred (D-122).
"""
from __future__ import annotations

import logging
import time
from typing import Any, Callable

from syami.domain.document import ExtractionStatus
from syami.infrastructure.database.db import get_connection, index_write
from syami.infrastructure.vector.schema import PROJECTION_COLUMNS, projection

logger = logging.getLogger(__name__)

NAME_ONLY_STATUSES = (ExtractionStatus.UNSUPPORTED.value, ExtractionStatus.FAILED.value)
GROUP_SIZE = 128  # documents per commit (about 1.5 s of name embedding between two lane checkpoints)

_CANDIDATES = f"""
    SELECT id, filename, extension, size, created_at, modified_at, processing_status, claim_seq
    FROM documents
    WHERE deleted_at IS NULL AND indexed_filename_version IS NULL
      AND processing_status IN ({", ".join("?" for _ in NAME_ONLY_STATUSES)})
"""


def waiting_name_rows(db_path=None) -> int:
    """Files that can be found only by their exact name until this step gives them a filename row."""
    connection = get_connection(db_path)
    try:
        return connection.execute(f"SELECT COUNT(*) FROM ({_CANDIDATES})", NAME_ONLY_STATUSES).fetchone()[0]
    finally:
        connection.close()


def publish_name_rows(db_path, store: Any, embedder: Any, proceed: Callable[[str], bool] | None = None,
                      group_size: int = GROUP_SIZE, limit: int | None = None,
                      published_group: Callable[[int], object] | None = None) -> int:
    """Write filename rows for unsupported and unread files that have none, `group_size` documents per commit.
    `proceed("names")` is asked before each group (the lane's checkpoint); False stops here. `published_group(n)` is
    told each group's count (the scheduler's index upkeep). Returns the number of documents whose row became live."""
    if store is None or embedder is None or getattr(store, "read_only", False):
        return 0
    published, skipped = 0, set()
    while limit is None or published < limit:
        if proceed is not None and not proceed("names"):
            break
        connection = get_connection(db_path)
        try:
            rows = [dict(r) for r in connection.execute(
                _CANDIDATES + " ORDER BY id LIMIT ?", (*NAME_ONLY_STATUSES, group_size + len(skipped)))]
        finally:
            connection.close()
        rows = [r for r in rows if r["id"] not in skipped][:group_size]
        if not rows:
            break
        count = _publish_group(db_path, store, embedder, rows, skipped)
        published += count
        if count and published_group is not None:
            published_group(count)
    if published:
        logger.info("Filename rows written for %d file(s) that are found by name only.", published)
    return published


def _publish_group(db_path, store: Any, embedder: Any, rows: list[dict[str, Any]], skipped: set[int]) -> int:
    records = []
    for row in rows:
        expected = projection(row["filename"], row["extension"], row["size"], row["created_at"], row["modified_at"])
        records.append({"document_id": row["id"], "filename_text": expected["filename_text"],
                        "filename_vector": embedder.embed_text(expected["filename_text"]),
                        **{key: expected[key] for key in PROJECTION_COLUMNS}})
    import pyarrow as pa

    version = time.time_ns()
    try:
        with index_write(db_path, [r["id"] for r in rows]) as included:  # without those left out meanwhile
            rows = [r for r in rows if r["id"] in included]
            records = [r for r in records if r["document_id"] in included]
            if not rows:
                return 0
            store.append_rows("filenames", pa.concat_tables([store.arrow_rows("filenames", [r]) for r in records]),
                              version)
    except Exception as error:  # storage refused or unreachable: nothing is live; the next cycle tries again
        logger.warning("Filename rows not written (%s); retried next cycle.", type(error).__name__)
        skipped.update(r["id"] for r in rows)
        return 0
    admitted, rejected = [], []
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        for row in rows:
            recorded = connection.execute(
                f"""UPDATE documents SET indexed_filename_version = ?
                    WHERE id = ? AND deleted_at IS NULL AND indexed_filename_version IS NULL AND filename = ?
                      AND processing_status = ? AND claim_seq IS ?
                      AND processing_status IN ({", ".join("?" for _ in NAME_ONLY_STATUSES)})""",
                (version, row["id"], row["filename"], row["processing_status"], row["claim_seq"],
                 *NAME_ONLY_STATUSES)).rowcount
            (admitted if recorded else rejected).append(row["id"])
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()
    if rejected:  # renamed, claimed, removed or published meanwhile: drop only the rows written here
        skipped.update(rejected)
        try:
            store.delete_versions("filenames", rejected, version)
        except Exception as error:  # not live; the reconciler removes them
            logger.warning("Rejected filename rows left for the reconciler (%s).", type(error).__name__)
    return len(admitted)
