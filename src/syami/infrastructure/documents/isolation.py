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
import pickle
import threading
from typing import Any

from syami.domain.document import ProcessedDocument
from syami.infrastructure.documents.limits import EXTRACTION_TIMEOUT_SECONDS
from syami.infrastructure.runtime import test_barrier

logger = logging.getLogger(__name__)

DEFAULT_TARGET = "syami.infrastructure.documents.registry:extract"
STARTUP_TIMEOUT_SECONDS = 120.0  # importing the parsers in a fresh interpreter


class ExtractionTimeout(RuntimeError):
    """Extraction of one file took longer than the limit. Retried under the normal policy."""
    reason = "timeout"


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


def _serve(connection, target: str) -> None:  # runs in the child process
    module_name, function_name = target.split(":")
    function = getattr(importlib.import_module(module_name), function_name)
    connection.send(("ready", None))
    while True:
        try:
            request = connection.recv()
        except (EOFError, OSError):
            return
        if request is None:
            return
        test_barrier.barrier(test_barrier.EXTRACTING)  # inert unless a crash test set it (G1.4)
        try:
            reply = ("ok", function(*request))
        except Exception as error:
            reply = ("error", _portable(error))
        connection.send(reply)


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

    def __call__(self, document_id: int, source_path: str) -> ProcessedDocument:
        with self._lock:
            child = self._ensure_child()
            child.connection.send((document_id, source_path))
            if not child.connection.poll(self._timeout):
                self._kill()
                raise ExtractionTimeout(f"extraction took longer than {self._timeout:g} s")
            try:
                status, payload = child.connection.recv()
            except (EOFError, OSError):
                self._kill()
                raise ExtractorCrashed("the extraction process stopped while reading the file") from None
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
        process = self._context.Process(target=_serve, args=(child_end, self._target), daemon=True,
                                        name="syami-extractor")
        process.start()
        child_end.close()
        if not parent_end.poll(STARTUP_TIMEOUT_SECONDS):
            process.kill()
            raise ExtractorCrashed("the extraction process did not start")
        try:
            parent_end.recv()
        except (EOFError, OSError):
            process.join(5)
            raise ExtractorCrashed("the extraction process failed to start") from None
        self._child = _Child(process, parent_end)
        return self._child

    def _kill(self) -> None:
        child, self._child = self._child, None
        if child is None:
            return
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
