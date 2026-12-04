import logging
import threading
from collections.abc import Callable
from typing import Any

from syami.application.documents.worker import DocumentProcessingWorker
from syami.infrastructure.database.db import get_connection, init_db


logger = logging.getLogger(__name__)


class DocumentProcessingScheduler:
    """Runs the indexing cycle on a background thread (IMPLEMENTATION_PLAN S2.9).

    One cycle: scan every enabled scope, process pending documents, then
    reconcile LanceDB with SQLite. A failure in one step is logged and does
    not stop the others.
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
    ):
        self._db_path = db_path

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
            # Extraction of untrusted files runs in a child process with a per-file time limit (D-051).
            from syami.infrastructure.documents.isolation import IsolatedExtractor

            service = DocumentProcessingService(embedder=embedder, vector_store=vector_store, db_path=db_path,
                                                isolated_extractor=IsolatedExtractor())
            worker = DocumentProcessingWorker(processing_service=service, db_path=db_path)
        self._worker = worker

        if index_maintenance is None and vector_store is None:
            from syami.application.index_rebuild import maintain_indexes

            build_service = service or DocumentProcessingService(embedder=embedder, db_path=db_path)
            index_maintenance = lambda db_path: maintain_indexes(db_path, build_service)  # noqa: E731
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

    def _store(self) -> Any:
        if self._fixed_store is not None:
            return self._fixed_store
        from syami.application.index_registry import active_store

        return active_store(self._db_path)

    def run_cycle(self, checkpoint: Callable[[str], bool] | None = None) -> dict[str, Any]:
        """Scan, maintain the index, process, reconcile.

        While a separate index is being built (D-050), normal processing pauses: scans still record
        changes, and the build picks them up before it can be switched to.

        With `checkpoint` (the session's background lane, M2), `checkpoint(stage)` is called before
        each step (`scan` before each folder, `maintain`, `process`, `reconcile`) and between
        processing batches.
        It may block (pause, or yield to an interactive turn); returning False stops the cycle
        there, leaving every completed step in place (`result["stopped"]`).

        Without `checkpoint` the worker drains the queue in one call, as before.
        """
        result: dict[str, Any] = {"scans": 0, "scan_failures": 0, "processing": None, "index": {"state": "current"}}

        def proceed(stage: str) -> bool:
            if checkpoint is None or checkpoint(stage):
                return True
            result["stopped"] = stage
            return False

        store = self._store()

        for path in self._enabled_scope_paths():
            if not proceed("scan"):
                return result
            # Re-check after the checkpoint: a folder removed while the cycle waited there (the lane's
            # exclusive section) must not be scanned, or index_directory would re-create its scope.
            if path not in self._enabled_scope_paths():
                continue
            try:
                if self._scan_takes_checkpoint and checkpoint is not None:
                    report = self._scan(path, db_path=self._db_path, vector_store=store, checkpoint=proceed)
                    if "stopped" in result:
                        return result  # the lane stopped the cycle inside this scan
                    if getattr(report, "outcome", None) == "stopped":
                        continue  # the folder was removed while the scan waited
                else:
                    self._scan(path, db_path=self._db_path, vector_store=store)
                result["scans"] += 1
            except Exception as error:
                # One unreachable scope (e.g. an unplugged drive) must not stop
                # the others. The scan itself records the failure in SQLite.
                result["scan_failures"] += 1
                logger.warning("A scope scan failed (%s); continuing.", type(error).__name__)

        if not proceed("maintain"):
            return result
        if self._index_maintenance is not None:
            try:
                result["index"] = self._index_maintenance(db_path=self._db_path)
            except Exception as error:  # unknown index state: do not process into it this cycle
                result["index"] = {"state": "error", "error": type(error).__name__}
                logger.warning("Index maintenance failed (%s); processing waits for the next cycle.",
                               type(error).__name__)

        if result["index"]["state"] in ("current", "switched"):
            from syami.application.documents.processing import queue_outdated

            result["reprocess_queued"] = queue_outdated(self._db_path)
            if not proceed("process"):
                return result
            result["processing"] = self._process(proceed if checkpoint is not None else None)
            if "stopped" in result:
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

    def _process(self, proceed: Callable[[str], bool] | None) -> dict[str, Any]:
        """The worker drains the queue (`run`). With `proceed`, it goes one batch at a time
        (`run_once`), asking `proceed` before each further batch."""
        if proceed is None:
            return self._worker.run(batch_size=self._batch_size)
        total = {"claimed": 0, "completed": 0, "unsupported": 0, "failed": 0}
        while True:
            batch = self._worker.run_once(batch_size=self._batch_size)
            if not batch.get("claimed"):
                return total
            for key in total:
                total[key] += batch.get(key, 0)
            if not proceed("process"):
                return total

    def trigger_now(self) -> dict[str, Any]:
        try:
            return self.run_cycle()
        except Exception as error:
            logger.exception(
                "Unexpected error during manual scheduler trigger: %s",
                type(error).__name__,
            )
            return {"scans": 0, "scan_failures": 0, "processing": None}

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
