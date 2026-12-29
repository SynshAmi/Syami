"""Extraction in a separate process with a per-file time limit (D-051).

Parsers for untrusted files can hang (a pathological PDF) or crash the interpreter. Extraction runs
in one long-lived child process; the parent waits at most `timeout_seconds` per file. On a timeout
or a crash the child is killed and a fresh one is started for the next file, so one bad file never
stops indexing. Embedding, hashing and all database writes stay in the parent.

Not covered: a memory limit. Bounding the child's memory on Windows needs a job object (pywin32 or
ctypes plumbing); the size and decompression limits (limits.py) bound the inputs instead.
"""
from dataclasses import dataclass
import importlib
import logging
import multiprocessing
import os
from pathlib import Path
import pickle
import sys
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any

from syami.domain.document import ProcessedDocument
from syami.infrastructure.documents.limits import EXTRACTION_TIMEOUT_SECONDS
from syami.infrastructure.runtime import pace, test_barrier

logger = logging.getLogger(__name__)
child_logger = logging.getLogger("syami.extraction.child")  # the child's records, relayed by the parent

DEFAULT_TARGET = "syami.infrastructure.documents.registry:extract"
STOP_CHECK_SECONDS = 0.2  # how often a running extraction looks at whether Syami is closing
STARTUP_TIMEOUT_SECONDS = 120.0  # importing the parsers in a fresh interpreter
MAX_FORWARDED_RECORDS = 50        # per reply: a parser that warns once per page cannot flood the log
MAX_FORWARDED_MESSAGE = 500       # characters per record
CHILD_OUTPUT_FILENAME = "extraction-output.log"
MAX_CHILD_OUTPUT_BYTES = 1024 * 1024  # rotated once, at the child's start


class ExtractionTimeout(RuntimeError):
    """Extraction of one file took longer than the limit. Retried under the normal policy."""
    reason = "timeout"


class ProcessingStopped(RuntimeError):
    """Syami is closing: the file was put down unfinished. Not a failure of the file; it stays due, no attempt used."""


class ExtractorCrashed(RuntimeError):
    """The extraction process died while reading a file. Retried under the normal policy."""
    reason = "extractor_crashed"


@dataclass
class _Child:
    process: Any
    connection: Any
    served: int = 0


def _portable(error: BaseException) -> BaseException:
    """The exception itself if it survives pickling (keeping its type: FileNotFoundError,
    NoIndexableText, ...); otherwise a RuntimeError carrying its description."""
    try:
        restored = pickle.loads(pickle.dumps(error))
        if isinstance(restored, BaseException):
            return restored
    except Exception:
        pass
    return RuntimeError(f"{type(error).__name__}: {error}")


class _Collected(logging.Handler):
    """The child's log records (and `warnings.warn` messages), kept to be sent to the parent with the next reply."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.records: list[tuple[int, str, str]] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.records.append((record.levelno, record.name, record.getMessage()[:MAX_FORWARDED_MESSAGE]))
        except Exception:  # a record that cannot be formatted is dropped, never raised into the extraction
            pass

    def take(self) -> list[tuple[int, str, str]]:
        records, self.records = self.records[:MAX_FORWARDED_RECORDS], []
        return records


def _quiet_child(log_dir: str | None) -> _Collected:
    """Keep the child's output out of the conversation: the console is shared with the parent.

    Log records (a PDF parser's warnings) are collected and sent to the parent, which writes them to Syami's log.
    When the parent's log folder is known, anything written straight to stdout or stderr (a native library, a
    fatal-error trace) goes to `extraction-output.log` there; otherwise (tests, tools) the streams are left alone.
    """
    collected = _Collected()
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    root.addHandler(collected)
    logging.captureWarnings(True)
    if log_dir:
        try:
            path = Path(log_dir) / CHILD_OUTPUT_FILENAME
            if path.exists() and path.stat().st_size > MAX_CHILD_OUTPUT_BYTES:
                path.replace(path.with_suffix(".log.1"))
            output = open(path, "a", encoding="utf-8", errors="replace", buffering=1)
            for stream, fd in ((sys.stdout, 1), (sys.stderr, 2)):
                if stream is not None:
                    stream.flush()
                os.dup2(output.fileno(), fd)
            sys.stdout = sys.stderr = output
        except OSError:
            pass  # the streams stay as they were; log records are still collected
    return collected


def _serve(connection, target: str, log_dir: str | None = None) -> None:  # runs in the child process
    collected = _quiet_child(log_dir)
    pace.lower_priority()
    module_name, function_name = target.split(":")
    function = getattr(importlib.import_module(module_name), function_name)
    connection.send(("ready", None, collected.take()))
    while True:
        try:
            request = connection.recv()
        except (EOFError, OSError):
            return
        if request is None:
            return
        test_barrier.barrier(test_barrier.EXTRACTING)  # inert unless a crash test set it (G1.4)
        try:
            status, payload = "ok", function(*request)
        except Exception as error:
            status, payload = "error", _portable(error)
        connection.send((status, payload, collected.take()))


def _relay(records) -> None:
    """Write the child's log records to the parent's log (Syami's file when logging is configured)."""
    for level, name, message in records or ():
        child_logger.log(level, "%s: %s", name, message)


class IsolatedExtractor:
    """Callable `(document_id, source_path) -> ProcessedDocument`, run in a child process."""

    def __init__(self, timeout_seconds: float = EXTRACTION_TIMEOUT_SECONDS, target: str = DEFAULT_TARGET,
                 recycle_after: int = 500):
        self._timeout = timeout_seconds
        self._target = target
        self._recycle_after = recycle_after  # bound slow memory growth in long runs
        self._context = multiprocessing.get_context("spawn")
        self._child: _Child | None = None
        self._lock = threading.Lock()
        self.stopping: Callable[[], bool] = lambda: False  # Syami is closing: end the child, don't wait for it
        self.limit_for: Callable[[int], float | None] = lambda document_id: None  # a file's own time limit

    def __call__(self, document_id: int, source_path: str) -> ProcessedDocument:
        with self._lock:
            if self.stopping():
                raise ProcessingStopped
            child = self._ensure_child()
            child.connection.send((document_id, source_path))
            limit = self.limit_for(document_id) or self._timeout
            deadline = time.monotonic() + limit
            while not child.connection.poll(max(0.0, min(STOP_CHECK_SECONDS, deadline - time.monotonic()))):
                if self.stopping():
                    self._kill()  # it only reads the file, so nothing is left half-done
                    raise ProcessingStopped
                if time.monotonic() >= deadline:
                    self._kill()
                    raise ExtractionTimeout(f"extraction took longer than {limit:g} s")
            try:
                status, payload, records = child.connection.recv()
            except (EOFError, OSError):
                self._kill()
                raise ExtractorCrashed("the extraction process stopped while reading the file") from None
            _relay(records)
            child.served += 1
            if status == "error":
                raise payload
            return payload

    def _ensure_child(self) -> _Child:
        child = self._child
        if child is not None and child.process.is_alive() and child.served < self._recycle_after:
            return child
        self._kill()
        parent_end, child_end = self._context.Pipe()
        from syami.infrastructure.runtime.logging_setup import log_directory

        log_dir = log_directory()
        process = self._context.Process(target=_serve, args=(child_end, self._target, str(log_dir) if log_dir else None),
                                        daemon=True, name="syami-extractor")
        process.start()
        child_end.close()
        pace.helper(process.pid, True)
        deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
        while not parent_end.poll(STOP_CHECK_SECONDS):
            if self.stopping():
                process.kill()
                raise ProcessingStopped
            if time.monotonic() >= deadline:
                process.kill()
                raise ExtractorCrashed("the extraction process did not start")
        try:
            _relay(parent_end.recv()[2])
        except (EOFError, OSError):
            process.join(5)
            raise ExtractorCrashed("the extraction process failed to start") from None
        self._child = _Child(process, parent_end)
        return self._child

    def _kill(self) -> None:
        child, self._child = self._child, None
        if child is None:
            return
        pace.helper(child.process.pid, False)
        try:
            child.connection.close()
        except OSError:
            pass
        if child.process.is_alive():
            child.process.kill()
        child.process.join(10)

    def close(self) -> None:
        with self._lock:
            child, self._child = self._child, None
            if child is None:
                return
            try:
                child.connection.send(None)
                child.process.join(5)
            except (OSError, ValueError):
                pass
            if child.process.is_alive():
                child.process.kill()
                child.process.join(5)
            child.connection.close()


# Parallel extraction (indexing performance pass, 2026-12-22). Measured on an i5-13450HX: Windows OCR reads
# 4.9 images/s in one process and 16.4 in four, and text extraction is idle time for the parent while it embeds.
MAX_EXTRACTION_WORKERS = 4
SLOW_FILE_SECONDS = 8.0  # a file whose text takes longer is read alongside the others, not before them
WORKERS_ENVIRONMENT = "SYAMI_EXTRACTION_WORKERS"


def extraction_workers(cpu_count: int | None = None, total_memory_bytes: int | None = None,
                       environ: Mapping[str, str] | None = None) -> int:
    """How many extraction processes to run: one per four logical processors, at most MAX_EXTRACTION_WORKERS,
    at most two below 8 GB of memory and one below 6 GB (each process holds the parsers, roughly 100 MB). The
    embedding model keeps the remaining processors. `SYAMI_EXTRACTION_WORKERS` (1-8) overrides it."""
    override = (os.environ if environ is None else environ).get(WORKERS_ENVIRONMENT, "").strip()
    if override.isdigit() and 1 <= int(override) <= 8:
        return int(override)
    cpus = cpu_count if cpu_count is not None else (os.cpu_count() or 2)
    workers = max(1, min(MAX_EXTRACTION_WORKERS, cpus // 4))
    if total_memory_bytes is None:
        from syami.infrastructure.llm.system import memory_status

        status = memory_status()
        total_memory_bytes = status.total_bytes if status is not None else None
    if total_memory_bytes is not None:
        gib = total_memory_bytes / 1024 ** 3
        workers = 1 if gib < 6 else min(workers, 2) if gib < 8 else workers
    return workers


class ExtractorPool:
    """Callable like IsolatedExtractor, backed by `workers` of them, that can also extract ahead (`submit`).

    The worker submits the files it has claimed; they are extracted in parallel, each in its own child process with
    the same per-file time limit, kill and restart semantics as IsolatedExtractor, while the parent chunks, embeds
    and publishes the ones before. Calling it for a submitted file returns that file's result (or raises its error);
    for any other file it extracts on the next free child. Submitted files that will not be processed are
    `discard`ed: their results are dropped (an extraction already running finishes in its child, nothing else).
    Children start on first use."""

    def __init__(self, workers: int = 1, factory=IsolatedExtractor):
        from concurrent.futures import ThreadPoolExecutor
        import queue

        self.workers = max(1, int(workers))
        self._free: Any = queue.LifoQueue()  # the one used last first, so the spare process starts only when it is needed
        # One more than may read at once: a file that takes long keeps its process and no longer counts.
        self._extractors = [factory() for _ in range(self.workers + 1)]
        for extractor in reversed(self._extractors):
            self._free.put(extractor)
        self._executor = ThreadPoolExecutor(self.workers + 1, thread_name_prefix="syami-extract")
        self._futures: dict[tuple[int, str], Any] = {}
        self._lock = threading.Lock()
        self._since: dict[int, float] = {}  # document id -> when its reading began
        self._stopping: Callable[[], bool] = lambda: False
        self._limits: dict[int, float] = {}  # files allowed more time than the others
        for extractor in self._extractors:
            extractor.limit_for = self._limits.get

    def allow(self, document_id: int, seconds: float) -> None:
        """This file, read when nothing else waits, may take this long the next time."""
        self._limits[document_id] = seconds

    def text_length(self, document_id: int) -> int:
        """How many characters were read from this file; 0 while it is being read, or when it has no text."""
        with self._lock:
            future = next((f for key, f in self._futures.items() if key[0] == document_id), None)
        if future is None or not future.done() or future.cancelled() or future.exception() is not None or future.result() is None:
            return 0
        return sum(len(unit.text) for unit in getattr(future.result(), "units", ()))

    def stop_when(self, stopping: Callable[[], bool]) -> None:
        """Once `stopping()` is true, running extractions are ended and no new one starts (ProcessingStopped)."""
        self._stopping = stopping
        for extractor in self._extractors:
            extractor.stopping = stopping

    def _run(self, document_id: int, source_path: str, wanted: Callable[[], bool] | None = None) -> Any:
        self._wait_for_room(document_id)
        extractor = self._free.get()
        try:
            if wanted is not None and not wanted():
                return None
            return extractor(document_id, source_path)
        finally:
            self._free.put(extractor)  # before its place is free, so the next file finds this process
            with self._lock:
                self._since.pop(document_id, None)
                self._limits.pop(document_id, None)

    def _wait_for_room(self, document_id: int) -> None:
        """While the computer is in use, fewer of the processes read at once (runtime/pace.py)."""
        while True:
            room = max(1, int(self.workers * pace.now().readers))
            with self._lock:
                now = time.monotonic()
                if self._stopping() or sum(now - since < SLOW_FILE_SECONDS for since in self._since.values()) < room:
                    self._since[document_id] = now
                    return
            time.sleep(0.05)

    def reading_for(self, document_id: int) -> float:
        """Seconds this file has been read so far; 0 while it waits for its turn, or once it is done."""
        with self._lock:
            since = self._since.get(document_id)
        return time.monotonic() - since if since is not None else 0.0

    def submit(self, document_id: int, source_path: str, wanted: Callable[[], bool] | None = None) -> None:
        """Extract ahead. `wanted()` is asked when the file's turn comes, just before it is opened: a file left out
        while it waited is not read."""
        key = (document_id, source_path)
        with self._lock:
            if key not in self._futures:
                self._futures[key] = self._executor.submit(self._run, document_id, source_path, wanted)

    def discard(self, document_ids) -> None:
        wanted = set(document_ids)
        with self._lock:
            for key in [key for key in self._futures if key[0] in wanted]:
                self._futures.pop(key).cancel()

    def ready(self, document_id: int) -> bool:
        """Whether this file can be had without waiting: its extraction ended, or none was started ahead."""
        with self._lock:
            future = next((f for key, f in self._futures.items() if key[0] == document_id), None)
        return future is None or future.done()

    @property
    def pending(self) -> int:
        with self._lock:
            return len(self._futures)

    def __call__(self, document_id: int, source_path: str) -> ProcessedDocument:
        with self._lock:
            future = self._futures.pop((document_id, source_path), None)
        if future is None or future.cancelled():
            return self._run(document_id, source_path)
        result = future.result()
        return result if result is not None else self._run(document_id, source_path)  # wanted again since

    def close(self) -> None:
        with self._lock:
            for future in self._futures.values():
                future.cancel()
            self._futures.clear()
        self._executor.shutdown(wait=True, cancel_futures=True)
        for extractor in self._extractors:
            extractor.close()
