import inspect
import logging
import time
from typing import Any

from syami.application.documents import activity
from syami.application.documents.lifecycle import LEASE_SECONDS, MAX_ATTEMPTS
from syami.application.documents.processing import AttemptRejected, Claim, DocumentProcessingService, ReadyDocument
from syami.domain.document import ExtractionStatus
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.database.migrations import CLAIM_TIER, CLAIM_TIERS
from syami.infrastructure.documents.isolation import SLOW_FILE_SECONDS, ProcessingStopped
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.runtime.disk_space import PUBLISH_PEAK_BYTES, StorageGuard, guard_for_database
from syami.infrastructure.vector.errors import StoragePressure


logger = logging.getLogger(__name__)

MAX_ASIDE = 4  # slow files read alongside at most; a further one is waited for
LONG_TEXT_CHARS = 300_000  # about 100 dense pages: preparing more than this holds the other files up, so it is done last
WAIT_SECONDS = 2.0  # when only slow files are left: how long to wait before looking for new ones again

# Claimable (S2.6): pending; abandoned by a crashed worker (lease expired); or failed with a retry due and attempts
# remaining. The leading terms match the claimable-rows indexes' condition (migration 14), so SQLite can use them.
_CLAIMABLE = ("deleted_at IS NULL AND processing_status IN ('pending', 'processing', 'failed') AND ("
              "processing_status = 'pending' "
              "OR (processing_status = 'processing' AND processing_started_at < :lease_cutoff) "
              "OR (processing_status = 'failed' AND attempt_count < :max_attempts AND next_attempt_at IS NOT NULL "
              "AND next_attempt_at <= :now))")
_CLAIMABLE_POSITIONAL = (_CLAIMABLE.replace(":lease_cutoff", "?").replace(":max_attempts", "?").replace(":now", "?"))


def _active_ranges(connection) -> list[tuple[str, str]]:
    """The active workspace's folders as path ranges for the claim indexes: from the folder followed by a
    backslash up to (not including) the folder followed by ']', the character after the backslash."""
    ranges = []
    for row in connection.execute(
            "SELECT r.path FROM workspace_roots r JOIN meta m ON m.key = 'active_workspace' "
            "AND r.workspace_id = CAST(m.value AS INTEGER)"):
        folder = row["path"].rstrip("\\")
        ranges.append((folder + "\\", folder + "]"))
    return ranges


# The first claimable rows (in claim order) a claim looks through first for the active workspace's files (S8).
CLAIM_WINDOW = 2000


def _inside_claimable(connection, ranges, parameters: dict, batch_size: int, but: str = "") -> list[int]:
    """The ids of the first `batch_size` claimable files in the active workspace, in claim order: cost tier
    (migrations.CLAIM_TIER), then oldest first. First among the CLAIM_WINDOW first claimable rows (exact when they
    hold enough: no earlier workspace file can lie outside them); otherwise from each tier's range of each folder in
    the tier-and-path index. Both read only the covering indexes."""
    within = " OR ".join("(path >= ? AND path < ?)" for _ in ranges)
    bounds = [bound for pair in ranges for bound in pair]
    window = [row["id"] for row in connection.execute(
        f"SELECT id FROM (SELECT id, path, {CLAIM_TIER} AS tier FROM documents INDEXED BY idx_documents_claim_tier "
        f"WHERE {_CLAIMABLE_POSITIONAL}{but} ORDER BY {CLAIM_TIER}, id LIMIT ?) WHERE {within} ORDER BY tier, id LIMIT ?",
        (parameters["lease_cutoff"], parameters["max_attempts"], parameters["now"], CLAIM_WINDOW, *bounds,
         batch_size))]
    if len(window) == batch_size:
        return window
    chosen: list[int] = []
    for tier in CLAIM_TIERS:
        found: set[int] = set()
        for low, high in ranges:
            found.update(row["id"] for row in connection.execute(
                f"SELECT id FROM documents INDEXED BY idx_documents_claim_tier_path WHERE {_CLAIMABLE} "
                f"{but} AND {CLAIM_TIER} = :tier AND path >= :low AND path < :high ORDER BY id LIMIT :batch_size",
                {**parameters, "tier": tier, "low": low, "high": high}))
        chosen.extend(sorted(found)[:batch_size - len(chosen)])
        if len(chosen) >= batch_size:
            break
    return chosen


# Fair claims (S7): the active workspace's files go first, but every BACKGROUND_TURN-th claim takes the other files
# first (oldest first), so a workspace that keeps changing cannot hold the rest back indefinitely.
BACKGROUND_TURN = 4


class DocumentProcessingWorker:
    """Claims pending documents and processes them.

    Free space (Group 0): nothing is claimed while the data folder's guard refuses publication, and each
    document is checked again before it is prepared (its extraction may already have started ahead, in a child
    process that writes nothing to the data folder). When space runs out mid-batch, the document
    being processed and the rest of the batch go back to pending unchanged: no attempt is used, nothing new is
    live, and the earlier version of each stays searchable. The result then carries `storage` (the refusal).

    Attempts (G1.3): each claim increments the document's `claim_seq`; the claim (sequence and content hash) is
    carried to the processing service, which records a result only while the document still holds it. An attempt
    superseded meanwhile (a scan, a removal, a newer claim) is counted as `rejected`, not as a failure.

    Publisher (G1.5; default `batched` since D-122): `batched` (`indexing.publisher`, publisher.py) hands prepared
    documents to a Publisher that outlives `run_once` and publishes them in batches; `single` (selected
    explicitly, or with a replacement service without `prepare_claim`) publishes each document as it is processed.
    With `batched`, a document counts as completed when its batch admits it. Callers flush it when
    they stop (`flush`; `run` does at its end). With `will_yield` (the lane's), the worker flushes and gives back
    the claims it has not prepared yet as soon as the lane is asked to yield, so a user turn waits for at most
    one document's preparation and one flush.

    Claim order (D-094, S7): the active workspace's files first; every BACKGROUND_TURN-th claim takes the files
    outside it first (a guaranteed share for the others; the workspace's own fill any room left). Within each, by
    cost tier (migrations.CLAIM_TIER: documents and notes, then images, then larger code and documents, then bulk data), oldest first.

    Files kept for last: a file's size says little about its text (600 pages fit in 2 MB). One that turns out to hold more
    than LONG_TEXT_CHARS goes back to the queue and is read once the others are done, and so is one that ran out of time
    before, then with far more time. The active workspace's come before other workspaces' files. Which ones is only
    remembered here: after a restart they are pending like any other.
    """

    def __init__(
        self,
        processing_service: DocumentProcessingService | None = None,
        db_path=None,
        space_guard: StorageGuard | None = None,
        publisher: str | None = None,
        bounds: Any = None,
    ):
        # None means the configured data root (D-022).
        self._db_path = db_path
        self._processing_service = (
            processing_service or DocumentProcessingService(db_path=db_path)
        )
        self._space_guard = space_guard
        self._claims: dict[int, Claim] = {}
        self._claim_turns = 0
        self._later: dict[int, str] = {}  # files kept for last: document id -> path
        self._due: set[int] = set()  # those of them whose turn has come
        self._timed_out: set[int] = set()  # claimed files that ran out of time before
        self._more_here = False  # whether the active workspace had files to claim the last time
        self._aside: list[int] = []  # claimed files whose text takes long: read alongside, prepared when ready
        try:  # replacement services (tests, tools) may take only the document id
            self._passes_claim = "claim" in inspect.signature(self._processing_service.process_document).parameters
        except (TypeError, ValueError):
            self._passes_claim = False
        from syami.application.documents.publisher import Publisher, publisher_mode

        mode = publisher if publisher is not None else publisher_mode(db_path)
        # Batching needs the two-stage service (replacement services publish themselves, one at a time).
        batched = (mode == "batched" and self._passes_claim
                   and callable(getattr(self._processing_service, "prepare_claim", None)))
        self.publisher_mode = "batched" if batched else "single"
        self._publisher = (Publisher(db_path, "active", bounds=bounds, space_guard=space_guard,
                                     record_failure=self._processing_service.record_failure) if batched else None)

    @property
    def publisher(self):
        """The batched Publisher, or None with the single publisher."""
        return self._publisher

    def flush(self, reason: str = "requested") -> dict[str, Any]:
        """Publish whatever the batched publisher holds (nothing to do with `single`). Returns the counts."""
        stats: dict[str, Any] = {"claimed": 0, "completed": 0, "unsupported": 0, "failed": 0}
        if self._publisher is not None:
            _merge_flush(stats, self._publisher.flush(reason))
        if self._aside and reason in ("stop", "storage", "drained"):
            aside, self._aside = self._aside, []
            activity.end()  # one of them may be the file waited for
            self._give_back(aside, stats)
        return stats

    def _give_back(self, rest: list[int], stats: dict[str, Any]) -> None:
        discard = getattr(self._processing_service, "discard_prefetched", None)
        for document_id in rest:
            activity.back(document_id)
            self._due.discard(document_id)
        if discard is not None:
            discard(rest)
        stats["released"] = stats.get("released", 0) + self.release_claimed(rest)

    def _keep_for_last(self, document_ids: list[int]) -> None:
        """These go back to the queue unchanged and are read once nothing else waits."""
        connection = get_connection(self._db_path)
        try:
            for row in connection.execute("SELECT id, path, COALESCE(display_path, path) AS shown FROM documents "
                                          f"WHERE id IN ({', '.join(map(str, document_ids))})"):
                self._later[row["id"]] = row["path"]
                activity.keep_for_last(row["id"], row["shown"])
        finally:
            connection.close()
        self._give_back(document_ids, {})

    def _is_long(self, document_id: int) -> bool:
        length = getattr(self._processing_service, "text_length", None)
        return length is not None and length(document_id) > LONG_TEXT_CHARS

    def _others_wait(self) -> bool:
        """Whether files wait that a long one would hold up; not bulk data, which is as slow itself."""
        connection = get_connection(self._db_path)
        now = time.time()
        try:
            return any(connection.execute(
                f"SELECT 1 FROM documents INDEXED BY idx_documents_claim_tier WHERE {_CLAIMABLE_POSITIONAL}{self._but()} "
                f"AND {CLAIM_TIER} = ? LIMIT 1", (now - LEASE_SECONDS, MAX_ATTEMPTS, now, tier)).fetchone()
                for tier in CLAIM_TIERS[:-1])
        finally:
            connection.close()

    def _but(self) -> str:
        return f" AND id NOT IN ({', '.join(str(int(i)) for i in self._later)})" if self._later else ""

    def _claim_one_kept(self, here_only: bool) -> list[int]:
        """The next file kept for last, the active workspace's first; with `here_only`, no other's."""
        if self._later:
            connection = get_connection(self._db_path)
            try:
                ranges = _active_ranges(connection)
            finally:
                connection.close()
            here = [i for i, path in self._later.items() if any(low <= path < high for low, high in ranges)]
            for document_id in here + ([] if here_only else [i for i in self._later if i not in here]):
                del self._later[document_id]
                activity.its_turn(document_id)
                if claimed := self.claim_documents(1, only=document_id):  # not when it was removed or read meanwhile
                    self._due.add(document_id)
                    allow = getattr(self._processing_service, "allow_time", None)
                    if allow is not None:
                        allow(document_id)
                    return [claimed[0].document_id]
        return []

    def _next(self, waiting: list[int], patient: bool, until: float | None = None) -> int | None:
        """The next file to prepare: the first whose text is ready. A file still being read after SLOW_FILE_SECONDS is
        set aside, so the others don't wait for it (`patient`: there is nothing else to do). One with a long text comes
        after the others, also those not claimed yet. None: only slow ones are left, or it is `until`.
        ProcessingStopped: closing, or a change the user approved comes first; `waiting` still holds every file."""
        service = self._processing_service
        ready = getattr(service, "ready", None)
        if ready is None:
            return waiting.pop(0)
        between, stopped = getattr(service, "between", None), getattr(service, "stopped", lambda: False)
        named: int | None = None  # the file the status says is being read
        slow: set[int] = set()
        while waiting:
            long = []
            for position, document_id in enumerate(waiting):
                if ready(document_id) or activity.skipped(document_id):
                    if not patient and not activity.skipped(document_id) and document_id not in self._due and self._is_long(document_id):
                        long.append(document_id)
                        continue
                    activity.back(document_id)
                    return waiting.pop(position)
            if long and len(long) == len(waiting):
                if self._others_wait():
                    waiting.clear()
                    self._keep_for_last(long)
                    break
                activity.back(long[0])
                return waiting.pop(0)
            for document_id in list(waiting):
                took = service.reading_for(document_id)
                if took >= SLOW_FILE_SECONDS:
                    if document_id not in slow:
                        slow.add(document_id)
                        activity.set_aside(document_id, *self._path_of(document_id), time.time() - took)
                    if not patient and len(self._aside) < MAX_ASIDE:
                        waiting.remove(document_id)
                        self._aside.append(document_id)
            if waiting:
                if stopped():
                    activity.end()
                    raise ProcessingStopped
                if until is not None and time.monotonic() >= until:
                    return None
                first = next(i for i in waiting if i not in long) if len(long) < len(waiting) else waiting[0]
                if first != named:
                    named = first
                    activity.waiting_for(named, *self._path_of(named), time.time() - service.reading_for(named))
                if between is not None:
                    between()
                time.sleep(0.05)
        activity.end()
        return None

    def _path_of(self, document_id: int) -> tuple[str, int]:
        connection = get_connection(self._db_path)
        try:
            row = connection.execute("SELECT COALESCE(display_path, path) AS path, size FROM documents WHERE id = ?",
                                     (document_id,)).fetchone()
            return (row["path"], row["size"]) if row else ("", 0)
        finally:
            connection.close()

    @property
    def space_guard(self) -> StorageGuard:
        return self._space_guard if self._space_guard is not None else guard_for_database(self._db_path)

    def release_claimed(self, document_ids: list[int]) -> int:
        """Put claimed documents back to pending without using an attempt (nothing was written for them)."""
        if not document_ids:
            return 0
        connection = get_connection(self._db_path)
        try:
            released = 0
            for document_id in document_ids:
                claim = self._claims.pop(document_id, None)
                # Only this worker's own claim is released: a newer claim or a scan's state is left alone (G1.3).
                seq = None if claim is None else claim.claim_seq
                released += connection.execute(
                    "UPDATE documents SET processing_status = ?, processing_started_at = NULL "
                    "WHERE id = ? AND processing_status = ? AND (? IS NULL OR claim_seq = ?)",
                    (ExtractionStatus.PENDING.value, document_id, ExtractionStatus.PROCESSING.value, seq, seq)).rowcount
            connection.commit()
            return released
        finally:
            connection.close()

    def claim_pending_documents(
        self,
        batch_size: int = 10,
    ) -> list[int]:
        """Claim up to `batch_size` documents and return their ids; their claims are kept for processing."""
        return [claim.document_id for claim in self.claim_documents(batch_size)]

    def claim_documents(self, batch_size: int = 10, only: int | None = None) -> list[Claim]:
        """`only`: this file and no other. Files kept for last are claimed in no other way."""
        if batch_size <= 0:
            return []
        if not self.space_guard.check("publish", PUBLISH_PEAK_BYTES).ok:
            return []  # nothing claimed: the guard recorded why (shown by /status)

        connection = get_connection(self._db_path)
        now = time.time()
        self._claim_turns += 1
        background_turn = self._claim_turns % BACKGROUND_TURN == 0
        parameters = {"lease_cutoff": now - LEASE_SECONDS, "max_attempts": MAX_ATTEMPTS, "now": now,
                      "batch_size": batch_size}

        try:
            # One write transaction: the choice and the claim are atomic against other claimers (other processes).
            connection.execute("BEGIN IMMEDIATE")
            ranges = _active_ranges(connection)
            # The active workspace's files (D-094), and the rest, each oldest first, from the claimable-rows
            # indexes (S8): a claim reads a few index entries, not the whole table.
            but = self._but() if only is None else f" AND id = {int(only)}"
            inside = _inside_claimable(connection, ranges, parameters, batch_size, but) if ranges else []
            self._more_here = bool(inside) or not ranges
            elsewhere = " AND ".join("NOT (path >= ? AND path < ?)" for _ in ranges) or "1"
            outside = [row["id"] for row in connection.execute(
                f"SELECT id FROM documents INDEXED BY idx_documents_claim_tier WHERE {_CLAIMABLE_POSITIONAL} "
                f"{but} AND {elsewhere} ORDER BY {CLAIM_TIER}, id LIMIT ?",
                (now - LEASE_SECONDS, MAX_ATTEMPTS, now, *[bound for pair in ranges for bound in pair], batch_size))]
            # The workspace first; the other way round on a background turn (S7).
            first, second = (outside, inside) if background_turn else (inside, outside)
            chosen = (first + second)[:batch_size]
            rows = []
            if chosen:
                marks = ", ".join("?" * len(chosen))
                rows = connection.execute(
                    f"UPDATE documents SET processing_status = 'processing', processing_started_at = ?, "
                    f"claim_seq = claim_seq + 1 WHERE id IN ({marks}) RETURNING id, claim_seq, content_hash, "
                    "attempt_count > 0 AND processing_error LIKE 'ExtractionTimeout%' AS timed_out",
                    (now, *chosen)).fetchall()
                order = {document_id: position for position, document_id in enumerate(chosen)}
                rows.sort(key=lambda row: order[row["id"]])
            connection.commit()

        finally:
            connection.close()

        claims = [Claim(row["id"], row["claim_seq"], row["content_hash"]) for row in rows]
        for claim in claims:
            self._claims[claim.document_id] = claim
        self._timed_out = {row["id"] for row in rows if row["timed_out"]}
        if rows:
            test_barrier.barrier(test_barrier.CLAIMED)
        return claims

    def process_claimed_documents(
        self,
        document_ids: list[int],
        will_yield=None,
        keep_buffer: bool = False,
    ) -> dict[str, Any]:
        """Process claimed documents. With the batched publisher, `keep_buffer=True` leaves prepared documents in
        the publisher; by default they are published before this returns."""
        if self._publisher is not None:
            stats = self._process_batched(document_ids, will_yield, patient=not keep_buffer)
            if not keep_buffer:
                _add_counts(stats, self.flush("processed"))
            return stats

        stats: dict[str, Any] = {
            "claimed": len(document_ids),
            "completed": 0,
            "unsupported": 0,
            "failed": 0,
        }

        for position, document_id in enumerate(document_ids):
            verdict = self.space_guard.check("publish", PUBLISH_PEAK_BYTES)
            if not verdict.ok:
                stats["released"] = self.release_claimed(document_ids[position:])
                stats["storage"] = verdict
                return stats
            claim = self._claims.pop(document_id, None)
            try:
                if self._passes_claim and claim is not None:
                    result = self._processing_service.process_document(document_id=document_id, claim=claim)
                else:
                    result = self._processing_service.process_document(document_id=document_id)

                if result is None:
                    stats["unsupported"] += 1
                else:
                    stats["completed"] += 1

            except AttemptRejected:
                # Superseded (G1.3): the newer state stands; nothing to count as a failure.
                stats["rejected"] = stats.get("rejected", 0) + 1

            except ProcessingStopped:  # closing, or a change is waiting: this document is due again, and so is the rest
                stats["released"] = self.release_claimed(document_ids[position + 1:])
                return stats

            except StoragePressure as error:
                # The write was refused (or the disk filled): the service put this document back to pending.
                stats["released"] = self.release_claimed(document_ids[position + 1:])
                stats["storage"] = error.verdict
                return stats

            except Exception as error:
                # One document's failure must not stop the batch. The service has
                # already recorded the failure and its message in SQLite.
                stats["failed"] += 1
                logger.warning(
                    "Processing failed for document %s (%s).",
                    document_id,
                    type(error).__name__,
                )

            if will_yield is not None and position + 1 < len(document_ids) and will_yield():
                # A pause or a user turn waits for at most this document (S8: the whole batch made pauses take
                # up to 4 s): the rest of the batch goes back to the queue unchanged, as the batched path does.
                stats["released"] = self.release_claimed(document_ids[position + 1:])
                return stats

        return stats

    def _process_batched(self, document_ids: list[int], will_yield, patient: bool = False, until: float | None = None) -> dict[str, Any]:
        """Prepare each claimed document and hand it to the publisher (G1.5). Failures, rejections and outcomes
        without new rows are recorded per document, as with `single`; publication outcomes come from flushes."""
        publisher = self._publisher
        assert publisher is not None
        stats: dict[str, Any] = {"claimed": len(document_ids), "completed": 0, "unsupported": 0, "failed": 0}

        service = self._processing_service
        # Slow files of earlier batches first, once their text is there.
        back = [i for i in self._aside if patient or service.ready(i) or activity.skipped(i)]
        self._aside = [i for i in self._aside if i not in back]
        prefetch = getattr(service, "prefetch", None)
        discard = getattr(service, "discard_prefetched", None)

        def give_back(rest: list[int]) -> None:
            self._give_back(rest, stats)

        if prefetch is not None:
            # Extraction of the whole claimed batch starts now, in parallel where the extractor allows; each
            # document is still prepared and published in claim order below.
            prefetch([document_id for document_id in document_ids if document_id in self._claims])
        waiting = back + [i for i in document_ids if i not in back]
        while waiting:
            try:
                document_id = self._next(waiting, patient, until)
            except ProcessingStopped:
                give_back(waiting + self._aside)
                self._aside = []
                _merge_flush(stats, publisher.flush("stop"))
                return stats
            if document_id is None:
                self._aside += waiting  # still being read
                break
            verdict = self.space_guard.check("publish", PUBLISH_PEAK_BYTES)
            if not verdict.ok:
                give_back([document_id, *waiting])
                _merge_flush(stats, publisher.flush("storage"))  # refused too: its claims go back as well
                stats["storage"] = verdict
                return stats
            if self._is_long(document_id):  # what is ready can be searched now, not only after this one
                _merge_flush(stats, publisher.flush("long_file"))
                if "storage" in stats:
                    give_back([document_id, *waiting])
                    return stats
            claim = self._claims.pop(document_id, None)
            try:
                if claim is None:  # not claimed through this worker: published on its own, as before
                    result = self._processing_service.process_document(document_id=document_id)
                else:
                    result = self._processing_service.prepare_claim(document_id, claim)
                if result is None:
                    stats["unsupported"] += 1
                elif isinstance(result, ReadyDocument):
                    for report in publisher.add_ready(result):
                        _merge_flush(stats, report)
                else:
                    stats["completed"] += 1
            except AttemptRejected:
                stats["rejected"] = stats.get("rejected", 0) + 1
            except ProcessingStopped:  # closing, or a change is waiting: what is prepared is published, the rest goes back
                give_back(waiting + self._aside)
                self._aside = []
                _merge_flush(stats, publisher.flush("stop"))
                return stats
            except StoragePressure as error:
                give_back(waiting)
                _merge_flush(stats, publisher.flush("storage"))
                stats["storage"] = error.verdict
                return stats
            except Exception as error:
                stats["failed"] += 1
                logger.warning("Processing failed for document %s (%s).", document_id, type(error).__name__)
            finally:
                if discard is not None:
                    discard([document_id])  # finished without using its extraction (unchanged, unsupported, failed)
                self._due.discard(document_id)
            _merge_flush(stats, publisher.flush_if_due())
            if "storage" in stats:  # a flush was refused for space: its claims went back; so do the rest
                give_back(waiting)
                return stats
            if will_yield is not None and waiting and will_yield():
                _merge_flush(stats, publisher.flush("yield"))
                self._aside += [i for i in waiting if i in back]  # they go on being read
                give_back([i for i in waiting if i not in back])
                return stats
        return stats

    def run_once(
        self,
        batch_size: int = 10,
        will_yield=None,
        keep_buffer: bool = False,
    ) -> dict[str, Any]:
        """Claim one batch and process it. With the batched publisher, `keep_buffer=True` (the scheduler's loop,
        `run`) leaves prepared documents in the publisher for the next batch; by default everything this call
        claimed is published before it returns, as with `single`."""
        if self._publisher is not None and not keep_buffer:
            stats = self.run_once(batch_size, will_yield, keep_buffer=True)
            _add_counts(stats, self.flush("run_once"))
            return stats

        if self._publisher is not None:
            # A claim never waits in the buffer longer than one batch (G1.5): claim only what fits.
            batch_size = max(1, min(batch_size, self._publisher.bounds.documents - self._publisher.buffered))
        claimed_ids = self.claim_pending_documents(batch_size=batch_size)
        if self._publisher is not None:
            if timed_out := [i for i in claimed_ids if i in self._timed_out]:
                self._keep_for_last(timed_out)
                claimed_ids = [i for i in claimed_ids if i not in timed_out]
            if not self._aside and not (claimed_ids and self._more_here):  # one at a time: a new file never waits for several
                claimed_ids += self._claim_one_kept(here_only=bool(claimed_ids))

        if not claimed_ids and self._aside:  # nothing else to do: now the slow ones are waited for
            stats = self._process_batched([], will_yield, patient=True, until=time.monotonic() + WAIT_SECONDS)
            stats["claimed"] = 1  # still busy: the caller comes back
            return stats
        if not claimed_ids:
            empty: dict[str, Any] = {
                "claimed": 0,
                "completed": 0,
                "unsupported": 0,
                "failed": 0,
            }
            refused = self.space_guard.blocked().get("publish")
            if refused is not None:
                empty["storage"] = refused
            return empty

        return self.process_claimed_documents(claimed_ids, will_yield, keep_buffer=keep_buffer)

    def _drain(self, total_stats: dict[str, Any], batch_size: int) -> bool:
        """Claim and process batches until none is left. True if it stopped for free space."""
        while True:
            batch_stats = self.run_once(batch_size=batch_size, keep_buffer=True)

            total_stats["claimed"] += batch_stats["claimed"]
            total_stats["completed"] += batch_stats["completed"]
            total_stats["unsupported"] += batch_stats["unsupported"]
            total_stats["failed"] += batch_stats["failed"]
            if batch_stats.get("rejected"):
                total_stats["rejected"] = total_stats.get("rejected", 0) + batch_stats["rejected"]

            if "storage" in batch_stats:  # paused for free space, possibly part-way through a batch
                total_stats["storage"] = batch_stats["storage"]
                return True
            if batch_stats["claimed"] == 0:
                return False

    def run(
        self,
        batch_size: int = 10,
    ) -> dict[str, Any]:

        total_stats: dict[str, Any] = {
            "claimed": 0,
            "completed": 0,
            "unsupported": 0,
            "failed": 0,
        }

        while True:
            stopped = self._drain(total_stats, batch_size)
            if self._publisher is None:
                break
            final = self.flush("drained")
            _add_counts(total_stats, final)
            # A failed batch went back to pending to be retried one at a time: go round again.
            if stopped or "storage" in final or not (final.get("released") and self._publisher.isolating):
                break
        return total_stats


def _add_counts(stats: dict[str, Any], more: dict[str, Any]) -> None:
    for key in ("completed", "failed"):
        stats[key] = stats.get(key, 0) + more.get(key, 0)
    for key in ("rejected", "released", "flushes"):
        if more.get(key):
            stats[key] = stats.get(key, 0) + more[key]
    if "storage" in more:
        stats["storage"] = more["storage"]


def _merge_flush(stats: dict[str, Any], report) -> None:
    """Add a publisher FlushReport's outcomes to a worker's counts."""
    if report is None:
        return
    stats["completed"] += len(report.admitted)
    stats["failed"] += len(report.failed)
    if report.rejected:
        stats["rejected"] = stats.get("rejected", 0) + len(report.rejected)
    if report.released:
        stats["released"] = stats.get("released", 0) + len(report.released)
    if report.storage is not None:
        stats["storage"] = report.storage
    stats["flushes"] = stats.get("flushes", 0) + 1
