"""The models for reading files, in a process of their own.

The model is thousands of small numpy steps on several threads, and each waits for Python's lock: one busy thread in the
same process (the window, a scan) slowed it a hundredfold when measured on 2026-12-28, and it held up the window and every
search in turn. So the background lane computes its vectors here, at the pace of runtime/pace.py, while searches keep the
session's own model. The process starts with the first text and ends when the lane has nothing left to read.
"""
from __future__ import annotations

import logging
import multiprocessing
import threading
from typing import Any

from syami.infrastructure.embedding.embedder import DEFAULT_MODEL, EmbeddingModelUnavailable, SentenceTransformerEmbedder
from syami.infrastructure.runtime import pace

logger = logging.getLogger(__name__)

START_SECONDS = 120.0
ANSWER_SECONDS = 300.0  # for one call of at most a few dozen passages: longer means the process hangs
BATCH = 32              # passages per request: the pace is looked up again for each


def _serve(connection: Any, model_name: str, model_path: str | None, log_dir: str | None) -> None:  # in the child
    from syami.infrastructure.documents.isolation import _quiet_child
    from syami.infrastructure.embedding import transformer

    _quiet_child(log_dir)
    pace.lower_priority()
    try:
        model = SentenceTransformerEmbedder(model_name, model_path=model_path)._get_model()
    except EmbeddingModelUnavailable as error:
        connection.send(("missing", str(error)))
        return
    connection.send(("ready", None))
    images: Any = None
    while True:
        try:
            request = connection.recv()
        except (EOFError, OSError):
            return
        if request is None:
            return
        kind, given, threads = request
        try:
            transformer.use_threads(threads)
            if kind == "texts":
                answer: tuple[str, Any] = ("ok", model.encode(given))
            else:
                if images is None:
                    from syami.infrastructure.vision.encoder import ClipEncoder

                    images = ClipEncoder()
                answer = ("ok", images.encode_images(given))
        except Exception as error:
            answer = ("error", f"{type(error).__name__}: {error}")
        connection.send(answer)


class BackgroundEmbedder:
    """Stands in for `embedder` where files are read. If its process cannot run, the session's own model does the work."""

    def __init__(self, embedder: SentenceTransformerEmbedder):
        self._own = embedder
        self._context = multiprocessing.get_context("spawn")
        self._process: Any = None
        self._connection: Any = None
        self._lock = threading.Lock()
        self._tokenizer: Any = None
        self._broken = 0

    @property
    def model_id(self) -> str:
        return self._own.model_id

    @property
    def source(self) -> str | None:
        return self._own.source

    def count_tokens(self, text: str) -> int:
        """With a tokenizer of its own: chunking a long file never makes a search wait."""
        if self._tokenizer is None:
            self._tokenizer = self._own.own_tokenizer()
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)

    def embed_text(self, text: str) -> list[float]:
        return self.embed_chunks([text])[0] if text else []

    embed_query = embed_text

    def embed_chunks(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH):
            some = texts[start:start + BATCH]
            answer = self._ask("texts", some)
            vectors.extend(answer.tolist() if answer is not None else self._own.embed_chunks(some))
        return vectors

    def _ask(self, kind: str, given: list[str]) -> Any:
        """The answer, or None when the process failed (twice in a row: it is not tried again in this session)."""
        with self._lock:
            while self._broken < 2:
                try:
                    self._start()
                    self._connection.send((kind, given, pace.now().threads))
                    if not self._connection.poll(ANSWER_SECONDS):
                        raise OSError("no answer")
                    status, value = self._connection.recv()
                    if status != "ok":
                        raise OSError(value)
                    self._broken = 0
                    return value
                except (OSError, EOFError) as error:
                    if isinstance(error, EmbeddingModelUnavailable):
                        raise
                    self._broken += 1
                    logger.warning("The background text model failed (%s: %s).", type(error).__name__, error)
                    self._end(kill=True)
        return None

    def images(self, encoder: Any) -> "BackgroundImages":
        return BackgroundImages(self, encoder)

    def _start(self) -> None:
        if self._process is not None and self._process.is_alive():
            return
        self._end(kill=True)
        from syami.infrastructure.runtime.logging_setup import log_directory

        log_dir = log_directory()
        parent, child = self._context.Pipe()
        process = self._context.Process(target=_serve, daemon=True, name="syami-embedder",
                                        args=(child, self._own.model_id or DEFAULT_MODEL, self._own.model_path,
                                              str(log_dir) if log_dir else None))
        process.start()
        child.close()
        self._process, self._connection = process, parent
        pace.helper(process.pid, True)
        if not parent.poll(START_SECONDS):
            raise OSError("it did not start")
        status, value = parent.recv()
        if status == "missing":
            self._end(kill=True)
            raise EmbeddingModelUnavailable(value)

    def _end(self, kill: bool = False) -> None:
        process, connection, self._process, self._connection = self._process, self._connection, None, None
        if process is None:
            return
        pace.helper(process.pid, False)
        try:
            if not kill:
                connection.send(None)
                process.join(5)
            connection.close()
        except (OSError, ValueError):
            pass
        if process.is_alive():
            process.kill()
            process.join(5)

    def close(self) -> None:
        """Give its memory back. The next text starts it again."""
        with self._lock:
            self._end()


class BackgroundImages:
    """Stands in for the session's image encoder while files are read: pictures are opened and computed in the same process."""

    AT_ONCE = 4  # pictures per request: `wanted` is asked just before each few are opened

    def __init__(self, helper: BackgroundEmbedder, encoder: Any):
        self._helper, self._own = helper, encoder
        self.model_id = encoder.model_id

    def encode_images(self, paths: list[str], wanted: Any = lambda path: True) -> list[tuple[str, Any | None, str | None]]:
        from syami.infrastructure.vision.encoder import NOT_WANTED

        out: list[tuple[str, Any | None, str | None]] = []
        for start in range(0, len(paths), self.AT_ONCE):
            some = [(path, wanted(path)) for path in paths[start:start + self.AT_ONCE]]
            chosen = [path for path, ok in some if ok]
            answer = self._helper._ask("images", chosen) if chosen else []
            if answer is None:
                answer = self._own.encode_images(chosen, wanted)
            done = iter(answer)
            out.extend(next(done) if ok else (path, None, NOT_WANTED) for path, ok in some)
        return out
