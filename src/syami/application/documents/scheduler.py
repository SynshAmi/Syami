import functools
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from syami.application.documents.upkeep import upkeep_for
from syami.application.documents.worker import DocumentProcessingWorker
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.runtime.disk_space import (
    PUBLISH_PEAK_BYTES,
    SCAN_PEAK_BYTES,
    StorageGuard,
    guard_for_database,
)


logger = logging.getLogger(__name__)


def _sum_counts(total: dict[str, Any] | None, batch: dict[str, Any]) -> dict[str, Any]:
    """Processing counts of the cycle's slices, added up (a refusal for space is kept as it is)."""
    if total is None:
        return dict(batch)
    for key, value in batch.items():
        if isinstance(value, int) and isinstance(total.get(key, 0), int):
            total[key] = total.get(key, 0) + value
        else:
            total[key] = value
    return total


class DocumentProcessingScheduler:
    """Runs the indexing cycle on a background thread (IMPLEMENTATION_PLAN S2.9).

    One cycle: sweep every enabled scope, process pending documents, then
    reconcile LanceDB with SQLite (interleaved in the session's lane, S6: see
    `run_cycle`). A failure in one step is logged and does not stop the others.

    Free space (Group 0): before each folder scan, each scan commit and each processing batch, the data
    folder's StorageGuard is asked whether the step may write. A refusal ends the cycle there
    (`result["stopped"] = "storage"`, `result["storage"]` = the refusal): committed work stays, nothing is
    retried until the next cycle (the lane's interval, or `/scan`), which checks free space again. The index
    stores check every write themselves as well, so a step that does not pass through here (the reconciler,
    a rebuild) is still refused before it writes.
    """

    def __init__(
        self,
        worker: DocumentProcessingWorker | None = None,
        interval_seconds: float = 1800.0,
        batch_size: int = 10,
        db_path=None,
        vector_store: Any | None = None,
        scan_function: Callable[..., Any] | None = None,
        reconcile_function: Callable[..., Any] | None = None,
        embedder: Any | None = None,
        index_maintenance: Callable[..., dict[str, Any]] | None = None,
        space_guard: StorageGuard | None = None,
        process_slice_seconds: float = 20.0,
        scan_slice_seconds: float = 20.0,
        interim_work: Callable[[Callable[[], bool]], Any] | None = None,
        interim_share: float = 0.25,
        stopping: Callable[[], bool] | None = None,
    ):
        self._db_path = db_path
        self._space_guard = space_guard
        # The lane's fair loop (S6): processing and folder sweeping take turns in slices of at most this long.
        self._process_slice_seconds = process_slice_seconds
        self._scan_slice_seconds = scan_slice_seconds
        # Work that should not wait for the whole queue (the session's image encoding for visual search): after each
        # processing slice of the lane's cycle it runs while its `proceed()` allows, at most `interim_share` of a
        # slice. Before, images were encoded only once every waiting document had been read (2026-12-22).
        self._interim_work = interim_work
        self._interim_seconds = process_slice_seconds * interim_share

        # One embedding model serves processing and the reconciler's filename re-embedding.
        # It loads lazily, on first use.
        if embedder is None and worker is None:
            from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

            embedder = SentenceTransformerEmbedder()
        self._embedder = embedder

        # A fixed store (tests, tools) is used as given. Otherwise the active index is looked up in
        # the registry every cycle, because a rebuild can switch it (D-050).
        self._fixed_store = vector_store

        from syami.application.documents.processing import DocumentProcessingService

        service = None
        if worker is None:
            # Extraction of untrusted files runs in child processes with a per-file time limit (D-051); a pool of
            # them extracts each claimed batch ahead, in parallel, while this process embeds (2026-12-22).
            from syami.infrastructure.documents.isolation import ExtractorPool, extraction_workers

            service = DocumentProcessingService(embedder=embedder, vector_store=vector_store, db_path=db_path,
                                                isolated_extractor=ExtractorPool(extraction_workers()))
            if stopping is not None:  # closing Syami doesn't wait for a long file
                service.stop_when(stopping)
            if scan_function is None:
                service.between = self._first_looks
            worker = DocumentProcessingWorker(processing_service=service, db_path=db_path)
        self._worker = worker

        if index_maintenance is None and vector_store is None:
            from syami.application.index_rebuild import maintain_indexes

            build_service = service or DocumentProcessingService(embedder=embedder, db_path=db_path)
            if stopping is not None:
                build_service.stop_when(stopping)
            index_maintenance = functools.partial(maintain_indexes, service=build_service)
            self._maintenance_takes_checkpoint = True  # a replacement (tests, tools) is called with db_path only
        else:
            self._maintenance_takes_checkpoint = False
        self._index_maintenance = index_maintenance

        # The real scan takes the lane's checkpoint and yields between batches (D-094); a replacement
        # scan function (tests, tools) is called as before, without it.
        self._scan_takes_checkpoint = scan_function is None
        if scan_function is None:
            from syami.application.indexing import index_directory

            scan_function = index_directory
        self._scan = scan_function

        if reconcile_function is None:
            from syami.application.reconciliation import reconcile

            reconcile_function = reconcile
        self._reconcile = reconcile_function

        self._stopping = stopping or (lambda: False)
        self._next_look = 0.0
        self._interval_seconds = interval_seconds
        self._batch_size = batch_size
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def interval_seconds(self) -> float:
        return self._interval_seconds

    @property
    def batch_size(self) -> int:
        return self._batch_size

    @property
    def is_running(self) -> bool:
        with self._lock:
            return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return

            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="SyamiDocumentProcessingScheduler",
                daemon=True,
            )
            self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        with self._lock:
            if not self._thread or not self._thread.is_alive():
                return

            self._stop_event.set()
            thread = self._thread

        thread.join(timeout=timeout)

        with self._lock:
            self._thread = None

    def _enabled_scope_paths(self) -> list[str]:
        init_db(db_path=self._db_path)
        connection = get_connection(self._db_path)
        try:
            return [
                row["path"]
                for row in connection.execute(
                    "SELECT path FROM scan_scopes WHERE enabled = 1 ORDER BY id"
                )
            ]
        finally:
            connection.close()

    def _workspace_first(self, paths: list[str]) -> list[str]:
        """The folders holding the active workspace's roots first (S7), the rest after them in order. Only the
        first turn changes: suspended sweeps then take turns as usual, so the others still advance each cycle."""
        from syami.application import workspaces as ws

        try:
            active = ws.active_workspace(self._db_path)
        except Exception:  # no workspace tables yet (tools on an old database): keep the order
            return paths
        if active is None:
            return paths
        keys = [root.key for root in active.roots]
        focus = [path for path in paths if any(ws.inside(key, path) or ws.inside(path, key) for key in keys)]
        return focus + [path for path in paths if path not in focus]

    @property
    def space_guard(self) -> StorageGuard:
        return self._space_guard if self._space_guard is not None else guard_for_database(self._db_path)

    def _store(self) -> Any:
        if self._fixed_store is not None:
            return self._fixed_store
        from syami.application.index_registry import active_store

        return active_store(self._db_path)

    def run_cycle(self, checkpoint: Callable[[str], bool] | None = None,
                  will_yield: Callable[[], bool] | None = None) -> dict[str, Any]:
        """One indexing cycle: sweep every enabled folder, maintain the index, process, reconcile.

        While a separate index is being built (D-050), normal processing pauses: scans still record
        changes, and the build picks them up before it can be switched to.

        With `checkpoint` (the session's background lane, M2), `checkpoint(stage)` is called before
        each step (`scan` before each sweep slice, `maintain`, `process`, `names`, `reconcile`) and between
        processing batches and scan commits. It may block (pause, or yield to an interactive turn); returning False
        stops the cycle there, leaving every completed step in place (`result["stopped"]`).

        The lane's cycle is a bounded, fair loop (S6, replacing the pending-first bridge): before each slice of
        folder sweeping, documents waiting to be read get a processing slice (at most `process_slice_seconds`), so
        a long sweep never holds back what is already found, and the sweep gets its slice (at most
        `scan_slice_seconds`) however much is waiting, so discovery always advances. A sweep that does not finish
        in its slice is suspended and resumed in the next one (indexing.py: durable traversal); folders take turns.
        A sweep that resumed one an earlier session or cycle left unfinished is followed by a fresh one in the same
        cycle: the folders its earlier runs listed are revalidated. Then the queue is drained, batch by batch.

        Without `checkpoint` (tools, the scheduler's own thread) each folder is swept in one call and the worker
        drains the queue in one call, as before.

        `will_yield` (the lane's): true while the lane has been asked to yield (a user turn, a pause, an exclusive
        section, a stop). The batched publisher (G1.5) flushes then, so nothing prepared waits through a turn.
        """
        result: dict[str, Any] = {"scans": 0, "scan_failures": 0, "processing": None, "index": {"state": "current"}}

        def proceed(stage: str) -> bool:
            if checkpoint is not None and not checkpoint(stage):
                result["stopped"] = stage
                return False
            # Steps that grow storage start only with enough free space (checked fresh, after any wait).
            estimate = {"scan": SCAN_PEAK_BYTES, "process": PUBLISH_PEAK_BYTES}.get(stage)
            if estimate is not None:
                verdict = self.space_guard.check("scan" if stage == "scan" else "publish", estimate)
                if not verdict.ok:
                    result["stopped"], result["storage"] = "storage", verdict
                    return False
            return True

        maintained = [False]

        def maintain() -> bool:
            """Index maintenance, once per cycle, before the first processing. False when the cycle stopped."""
            if maintained[0]:
                return True
            if not proceed("maintain"):
                return False
            maintained[0] = True
            self._repair_fulltext(self._store())
            if self._index_maintenance is not None:
                stops: dict[str, Any] = ({"proceed": lambda: checkpoint("maintain"), "will_yield": will_yield}
                         if checkpoint is not None and self._maintenance_takes_checkpoint else {})
                try:
                    result["index"] = self._index_maintenance(db_path=self._db_path, **stops)
                except Exception as error:  # unknown index state: do not process into it this cycle
                    result["index"] = {"state": "error", "error": type(error).__name__}
                    logger.warning("Index maintenance failed (%s); processing waits for the next cycle.",
                                   type(error).__name__)
                index: dict[str, Any] = result["index"]
                if index.get("built", {}).get("stopped"):  # Syami is closing: the build continues later
                    result["stopped"] = "maintain"
                    return False
            if self._index_ready(result):
                from syami.application.documents.processing import queue_outdated

                result["reprocess_queued"] = queue_outdated(self._db_path)
            return True

        def process(deadline: float | None) -> bool:
            """A processing step (a slice with `deadline`). False when the cycle stopped."""
            if not proceed("process"):
                return False
            batch = self._process(proceed if checkpoint is not None else None, will_yield, deadline=deadline)
            result["processing"] = _sum_counts(result["processing"], batch)
            if "storage" in batch:
                result["stopped"], result["storage"] = "storage", batch["storage"]
            if "stopped" not in result:
                interim()
            return "stopped" not in result

        def interim() -> None:
            """The interim work's share after a processing slice (lane only); it asks the checkpoint itself."""
            if self._interim_work is None or checkpoint is None:
                return
            until = time.monotonic() + self._interim_seconds
            try:
                self._interim_work(lambda: time.monotonic() < until and checkpoint("images"))
            except Exception as error:  # an addition: never stops the cycle
                logger.warning("Interim work failed (%s); retried after the next slice.", type(error).__name__)

        store = self._store()
        interleaved = checkpoint is not None and self._scan_takes_checkpoint
        queue = self._workspace_first(self._enabled_scope_paths())
        revalidate: set[str] = set()  # resumed sweeps: one fresh sweep follows in this cycle
        first_run: set[str] = set()
        while queue:
            path = queue.pop(0)
            if interleaved and self._claimable_work():
                if not maintain():
                    return result
                if self._index_ready(result):
                    if not process(time.monotonic() + self._process_slice_seconds):
                        return result
            if not proceed("scan"):
                return result
            # Re-check after the checkpoint: a folder removed while the cycle waited there (the lane's
            # exclusive section) must not be scanned, or index_directory would re-create its scope.
            if path not in self._enabled_scope_paths():
                continue
            try:
                if interleaved:
                    report = self._scan(path, db_path=self._db_path, vector_store=store, checkpoint=proceed,
                                        deadline=time.monotonic() + self._scan_slice_seconds)
                    if "stopped" in result:
                        return result  # the lane stopped the cycle inside this scan
                    outcome = getattr(report, "outcome", None)
                    if path not in first_run:
                        first_run.add(path)
                        if getattr(report, "resumed", False):
                            revalidate.add(path)
                    if outcome == "suspended":
                        queue.append(path)  # its slice is over: the other folders take their turn first
                        continue
                    if outcome == "stopped":
                        continue  # the folder was removed while the scan waited
                    if path in revalidate:
                        revalidate.discard(path)
                        queue.append(path)  # a fresh sweep over the folders listed before the interruption
                else:
                    self._scan(path, db_path=self._db_path, vector_store=store)
                result["scans"] += 1
            except Exception as error:
                # One unreachable scope (e.g. an unplugged drive) must not stop
                # the others. The scan itself records the failure in SQLite.
                result["scan_failures"] += 1
                logger.warning("A scope scan failed (%s); continuing.", type(error).__name__)

        if not maintain():
            return result
        if self._index_ready(result):
            if checkpoint is not None and self._interim_work is not None:
                # The drain in slices, so the interim work keeps its share while a long queue is read.
                while True:
                    claimed = (result["processing"] or {}).get("claimed", 0)
                    if not process(time.monotonic() + self._process_slice_seconds):
                        return result
                    # Ends like the unsliced drain: nothing left, or a slice that claimed nothing (no spin).
                    if (result["processing"] or {}).get("claimed", 0) == claimed or not self._claimable_work():
                        break
            elif not process(None):
                return result
            if not self._publish_names(proceed if checkpoint is not None else None, result):
                return result

        if not proceed("reconcile"):
            return result
        store = self._store()  # the active index may have changed at a switch
        if store is not None:
            try:
                self._reconcile(db_path=self._db_path, vector_store=store, embedder=self._embedder)
            except Exception as error:
                logger.warning("Reconciliation failed (%s); it will run again next cycle.", type(error).__name__)

        return result

    def _publish_names(self, proceed: Callable[[str], bool] | None, result: dict[str, Any]) -> bool:
        """Filename rows for unsupported and unread files (D-122, names.py), after the queue is drained, in groups
        with the lane's checkpoint before each. False when the cycle stopped."""
        store = self._store()
        if store is None or self._embedder is None:
            return True
        from syami.application.documents.names import publish_name_rows

        try:
            result["names"] = publish_name_rows(self._db_path, store, self._embedder, proceed=proceed,
                                                published_group=lambda n: upkeep_for(store).published(store, n))
        except Exception as error:  # never let this step stop the cycle; it runs again next cycle
            logger.warning("Filename rows for unread files failed (%s); retried next cycle.", type(error).__name__)
        return "stopped" not in result

    @staticmethod
    def _index_ready(result: dict[str, Any]) -> bool:
        return result["index"].get("state") in ("current", "switched")

    def _first_looks(self) -> None:
        """Between two parts of a long file: list the files of a folder nobody has looked through yet. It takes seconds,
        and without it a new workspace showed "0 files" until the file was done (12 minutes, 2026-12-28)."""
        if time.monotonic() < self._next_look or self._stopping():
            return
        self._next_look = time.monotonic() + 2.0
        try:
            connection = get_connection(self._db_path)
            try:
                paths = [row["path"] for row in connection.execute(
                    "SELECT s.path FROM scan_scopes s WHERE s.enabled = 1 AND NOT EXISTS (SELECT 1 FROM scan_sessions x "
                    "WHERE x.scope_id = s.id AND x.status IN ('completed', 'failed')) ORDER BY s.id")]
            finally:
                connection.close()
            for path in paths[:1]:
                self._scan(path, db_path=self._db_path, vector_store=self._store(),
                           checkpoint=lambda stage: not self._stopping(), deadline=time.monotonic() + 5.0)
        except Exception as error:  # the cycle's own scan reports it
            logger.warning("A new folder's first look failed (%s); the next cycle repeats it.", type(error).__name__)

    def _claimable_work(self) -> bool:
        """Documents the worker would claim now: pending, or failed with a retry due."""
        try:
            connection = get_connection(self._db_path)
            try:
                return connection.execute(
                    "SELECT 1 FROM documents WHERE deleted_at IS NULL AND (processing_status = 'pending' OR "
                    "(processing_status = 'failed' AND next_attempt_at IS NOT NULL AND next_attempt_at <= ?)) LIMIT 1",
                    (time.time(),)).fetchone() is not None
            finally:
                connection.close()
        except Exception as error:  # never let this check stop the cycle
            logger.warning("Could not check pending work (%s).", type(error).__name__)
            return False

    def _repair_fulltext(self, store: Any) -> None:
        """Create a missing full-text index of the active store (G1.2: readers only report it). Every cycle opens
        the tables on a writable store, which creates it; a reader's request is then cleared. A failure is
        logged and retried next cycle: word-match searches stay degraded meanwhile, nothing else waits."""
        if store is None or getattr(store, "read_only", True) or not callable(getattr(store, "repair_fts", None)):
            return
        try:
            store.repair_fts()
        except Exception as error:
            logger.warning("Full-text index repair failed (%s); it is retried next cycle.", type(error).__name__)
            return
        if self._fixed_store is None:
            from syami.application.index_registry import take_fts_repair_request

            try:
                take_fts_repair_request(self._db_path)
            except Exception:
                pass

    def _process(self, proceed: Callable[[str], bool] | None,
                 will_yield: Callable[[], bool] | None = None, deadline: float | None = None) -> dict[str, Any]:
        """The worker drains the queue (`run`). With `proceed` (the session's lane), it goes one batch at a
        time (`run_once`), asking `proceed` before each further batch.

        After each batch (after the drain, without `proceed`), the active store gets its interim upkeep
        (upkeep.py): compaction and a full-text update once enough documents were published since the last
        one. A batch refused for free space ends processing for this cycle (`storage` in the result).

        With the batched publisher (G1.5), the worker's buffer outlives each `run_once`; it is flushed when the lane
        will yield (before the checkpoint), when processing ends for this cycle, and when the cycle stops."""
        store = self._store()
        if proceed is None:
            drained = self._worker.run(batch_size=self._batch_size)
            if drained.get("completed") and store is not None:
                upkeep_for(store).published(store, drained["completed"])
            return drained
        total: dict[str, Any] = {"claimed": 0, "completed": 0, "unsupported": 0, "failed": 0}
        batched = getattr(self._worker, "publisher", None) is not None

        def add(batch: dict[str, Any]) -> None:
            for key in ("claimed", "completed", "unsupported", "failed"):
                total[key] += batch.get(key, 0)
            for key in ("rejected", "flushes"):
                if batch.get(key):
                    total[key] = total.get(key, 0) + batch[key]
            if batch.get("completed") and store is not None:
                upkeep_for(store).published(store, batch["completed"])
            if "storage" in batch:
                total["storage"] = batch["storage"]

        def flush(reason: str) -> dict[str, Any]:
            flushed = self._worker.flush(reason) if batched else {}
            if flushed:
                add(flushed)
            return flushed

        while True:
            if batched:
                batch = self._worker.run_once(batch_size=self._batch_size, will_yield=will_yield, keep_buffer=True)
            else:  # the single publisher stops between documents when the lane must yield (S8)
                batch = (self._worker.run_once(batch_size=self._batch_size, will_yield=will_yield)
                         if will_yield is not None else self._worker.run_once(batch_size=self._batch_size))
            add(batch)
            if "storage" in batch:
                flush("storage")
                return total
            if not batch.get("claimed"):
                final = flush("cycle_end")
                # A failed batch went back to pending to be retried one at a time: go round again.
                if not (final.get("released") and "storage" not in final
                        and getattr(self._worker.publisher, "isolating", False)):
                    return total
                if not proceed("process"):
                    return total
                continue
            if will_yield is not None and will_yield():
                flush("yield")
            if deadline is not None and time.monotonic() >= deadline:
                flush("budget")
                return total
            if not proceed("process"):
                flush("stop")
                return total

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_cycle()
            except Exception as error:
                logger.exception(
                    "Unexpected error in the indexing cycle: %s",
                    type(error).__name__,
                )

            if self._stop_event.wait(timeout=self._interval_seconds):
                break
