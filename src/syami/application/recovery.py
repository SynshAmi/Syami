"""Start-up recovery of the indexing owner (Group 1, G1.4).

Runs once each time a process becomes the indexing owner (owner_lock, G1.1): at start, or when an observer takes
over. It runs after the index lock is held and the schema is migrated, after file-task recovery (task recovery
first, then this; the index lock is already held, and this takes no task lock), and before the background lane
makes its first claim. Each step is idempotent, so a recovery cut short by a kill is simply run again at the next
start.

1. Orphaned claims: only the owner claims documents, and this process has just become the owner, so every row
   still `processing` belongs to a process that ended without finishing (a kill, a crash, a power cut). It goes
   back to `pending` with no attempt used, and its `claim_seq` is incremented, so anything the dead attempt might
   still publish is rejected (G1.3). The 30-minute lease stays as the last resort for a live but hung process.
2. Interrupted scans: scan sessions still `running` from before this process became the owner are recorded as
   `failed` with outcome `stopped`, as a scan stopped part-way is (the status CHECK allows no new value).
3. Interrupted folder deletions: index folders whose registry state is `abandoned` or `discarded` but which still
   exist (the deletion was cut short) are deleted, after the registry's path checks.
3b. Publication journal (G1.6): each batch the batched publisher journalled but did not close (a kill
   mid-flush) is finished against the index it names, never the active one by assumption:
   - `open` (killed before its admission committed): nothing of it is live; its rows are deleted. Its claims
     were released by step 1.
   - `committed`: for each admitted document whose live pointer in that destination (`documents`, or the
     build's `rebuild_items`) still names the batch version, its older versions are retired; every other row
     of the batch version (rejected, or admitted but superseded since) is deleted.
   - an index that is gone (`abandoned`, `discarded`, unregistered): the journal entry is dropped (step 3
     deletes the folder).
   - an index that cannot be opened: the entry is kept and retried at the next start. Its rows are not live
     (search admits only SQLite's versions), and the reconciler removes leftovers in the active index meanwhile.
4. A reader's request for a missing full-text index (`meta.fts_repair_requested`, G1.2) is served: the index is
   created under the space guard. Refused for space or failing, the request stays and the lane's maintain stage
   tries again every cycle. A missing index without a request is created by that same maintain stage, which
   runs before the first claim of every cycle.

The reconciler stays the safety net for leftover LanceDB rows (a version written but never made live).
A failing step is logged and the next step still runs; recovery never stops Syami from starting.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
import time

from syami.application.index_registry import (
    FTS_REPAIR_KEY,
    active_store,
    finish_folder_deletions,
    take_fts_repair_request,
)
from syami.application.indexing import close_interrupted_scans
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.vector.errors import StoragePressure

logger = logging.getLogger(__name__)

_RELEASE_ORPHANED_CLAIMS = """
    UPDATE documents
    SET processing_status = 'pending', processing_started_at = NULL, claim_seq = claim_seq + 1
    WHERE processing_status = 'processing'
"""


@dataclass
class RecoveryReport:
    claims_released: int = 0
    scans_closed: int = 0
    folders_removed: list[str] = field(default_factory=list)
    folders_left: list[str] = field(default_factory=list)  # could not be deleted now; retried next start
    journal_replayed: int = 0  # publication batches finished (G1.6)
    journal_kept: int = 0      # batches whose index could not be opened: retried next start
    fulltext: str = "none"  # none | repaired | waiting_for_space | waiting (failed; retried by the lane)
    errors: list[str] = field(default_factory=list)  # steps that failed (error type names)
    seconds: float = 0.0

    def changed(self) -> bool:
        return bool(self.claims_released or self.scans_closed or self.folders_removed or self.folders_left
                    or self.journal_replayed or self.journal_kept or self.fulltext != "none" or self.errors)


def recover_index_state(db_path=None, *, owner_since: float | None = None,
                        repair_fulltext: bool = True) -> RecoveryReport:
    """Run the owner's start-up recovery. `owner_since`: when this process took the index lock (scan sessions
    started later are this process's own and are left alone). `repair_fulltext=False` skips step 4 (a session
    given a fixed store instead of the registry's)."""
    started = time.monotonic()
    owner_since = time.time() if owner_since is None else owner_since
    report = RecoveryReport()

    connection = get_connection(db_path)
    try:
        report.claims_released = connection.execute(_RELEASE_ORPHANED_CLAIMS).rowcount
        report.scans_closed = close_interrupted_scans(connection, owner_since)
        connection.commit()
    except Exception as error:
        connection.rollback()
        report.errors.append(f"claims:{type(error).__name__}")
        logger.warning("Recovery could not release interrupted claims (%s); the lease applies.", type(error).__name__)
    finally:
        connection.close()

    test_barrier.barrier(test_barrier.RECOVERING)

    try:
        _replay_journal(db_path, report)
    except Exception as error:
        report.errors.append(f"journal:{type(error).__name__}")
        logger.warning("Recovery could not read the publication journal (%s).", type(error).__name__)

    try:
        report.folders_removed, report.folders_left = finish_folder_deletions(db_path)
    except Exception as error:
        report.errors.append(f"folders:{type(error).__name__}")
        logger.warning("Recovery could not check index folders (%s).", type(error).__name__)

    if repair_fulltext:
        report.fulltext = _serve_fulltext_request(db_path, report)

    report.seconds = time.monotonic() - started
    if report.changed():
        logger.info("Start-up recovery: %d interrupted claim(s) released, %d interrupted scan(s) closed, "
                    "%d publication batch(es) finished, %d kept, "
                    "%d index folder(s) removed, %d left, full-text index %s%s (%.2f s).",
                    report.claims_released, report.scans_closed, report.journal_replayed, report.journal_kept,
                    len(report.folders_removed),
                    len(report.folders_left), report.fulltext,
                    f", failed steps: {', '.join(report.errors)}" if report.errors else "", report.seconds)
    return report


def _serve_fulltext_request(db_path, report: RecoveryReport) -> str:
    connection = get_connection(db_path)
    try:
        requested = connection.execute("SELECT 1 FROM meta WHERE key = ?", (FTS_REPAIR_KEY,)).fetchone() is not None
    finally:
        connection.close()
    if not requested:
        return "none"
    try:
        store = active_store(db_path)
        if store is None:  # no active index (a first rebuild): the request waits for one
            return "waiting"
        store.repair_fts()
    except StoragePressure:
        logger.warning("The missing full-text index waits for free space; word matches stay limited meanwhile.")
        return "waiting_for_space"
    except Exception as error:
        report.errors.append(f"fulltext:{type(error).__name__}")
        logger.warning("Full-text index repair failed (%s); the lane retries it.", type(error).__name__)
        return "waiting"
    take_fts_repair_request(db_path)
    return "repaired"


def _replay_journal(db_path, report: RecoveryReport) -> None:
    from syami.application.index_registry import _record, open_store

    connection = get_connection(db_path)
    try:
        batches = [dict(row) for row in connection.execute("SELECT * FROM publication_batches ORDER BY id")]
    finally:
        connection.close()
    for batch in batches:
        connection = get_connection(db_path)
        try:
            row = connection.execute("SELECT * FROM vector_indexes WHERE id = ?", (batch["index_id"],)).fetchone()
            items = [dict(item) for item in connection.execute(
                "SELECT document_id, outcome FROM publication_items WHERE batch_id = ?", (batch["id"],))]
            version = int(batch["batch_version"])
            ids = [item["document_id"] for item in items]
            live: list[int] = []
            if row is not None and row["state"] not in ("abandoned", "discarded") and batch["state"] == "committed":
                admitted = [item["document_id"] for item in items if item["outcome"] == "admitted"]
                if admitted:
                    marks = ",".join("?" * len(admitted))
                    if batch["mode"] == "active":
                        live = [r[0] for r in connection.execute(
                            f"SELECT id FROM documents WHERE id IN ({marks}) AND indexed_filename_version = ?",
                            (*admitted, version))]
                    else:
                        live = [r[0] for r in connection.execute(
                            f"SELECT document_id FROM rebuild_items WHERE index_id = ? AND document_id IN ({marks}) "
                            f"AND filename_version = ?", (batch["index_id"], *admitted, version))]
        finally:
            connection.close()

        if row is not None and row["state"] not in ("abandoned", "discarded"):
            try:
                store = open_store(_record(row, db_path))
                for table in ("chunks", "filenames"):
                    if live:
                        store.retire_others(table, live, version)
                    dead = [i for i in ids if i not in live]
                    if dead:
                        store.delete_versions(table, dead, version)
            except Exception as error:  # an index that cannot be opened: keep the entry (D-020)
                report.journal_kept += 1
                report.errors.append(f"journal:{type(error).__name__}")
                logger.warning("Publication batch %s could not be finished (%s); retried at the next start.",
                               batch["id"], type(error).__name__)
                continue

        connection = get_connection(db_path)
        try:
            connection.execute("DELETE FROM publication_items WHERE batch_id = ?", (batch["id"],))
            connection.execute("DELETE FROM publication_batches WHERE id = ?", (batch["id"],))
            connection.commit()
        finally:
            connection.close()
        report.journal_replayed += 1
