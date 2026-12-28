r"""The local embedding model (P-006; D-057).

Loading is offline: the model is read from the local model cache and nothing here contacts a model hub, so
indexing and search make no network connection (invariant 11). Setup installs the
copy shipped in the release ZIP (D-134); the only code here that downloads is `download_model()`, an explicit
action (`/models install search`, or `python -m syami.infrastructure.embedding --download`).
"""
from pathlib import Path
import threading
from typing import Any

DEFAULT_MODEL = "all-MiniLM-L6-v2"
DOWNLOAD_COMMAND = "/models install search"


class EmbeddingModelUnavailable(OSError):
    """The embedding model is not in the local model cache. Nothing downloads it implicitly."""


def _missing(model_name: str) -> EmbeddingModelUnavailable:
    return EmbeddingModelUnavailable(
        f"The embedding model '{model_name}' is not installed on this computer. Syami does not download "
        f"it during indexing or search. Run setup.cmd again, or install it once with: {DOWNLOAD_COMMAND}")


def download_model() -> None:
    """Explicit action: download, verify and install the search model into Syami's model store (D-134): the pinned
    files of the catalog, through the same resumable downloader and SHA-256 checks as `/models install`."""
    from syami.application.models.installer import plan_install, run_install
    from syami.application.models.manager import ModelManager

    manager = ModelManager()
    run_install(manager, plan_install(manager, "search"))


def _store_location(model_name: str) -> Path | None:
    """The verified copy in Syami's model store, if installed (cheap check; never raises)."""
    try:
        from syami.infrastructure.models.store import ModelStore

        return ModelStore().location_for(model_name)
    except Exception:
        return None


def _cached_copy(model_name: str) -> Path:
    """The pinned files in the Hugging Face cache, where another program or an earlier Syami put them. For a model of
    the catalog only its pinned revision counts, complete: another revision or a part of one is what `/models` calls
    missing, so it is not used either."""
    from syami.application.models.catalog import load_catalog
    from syami.application.models.manager import known_local_copy

    entry = next((e for e in load_catalog().entries if e.model_id == model_name), None)
    if entry is None:
        return Path(model_name)  # not ours to pin: found by its name
    copy = known_local_copy(entry)
    if copy is None:
        raise _missing(model_name)
    return copy


class SentenceTransformerEmbedder:

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        model: Any | None = None,
        model_path: str | Path | None = None,
    ):
        """`model_path` loads from that folder; by default the verified copy in Syami's model store
        (M2 model manager) is used when one is installed, otherwise the Hugging Face cache. The model
        id stays `model_name` either way, so the index never sees a different model (D-050)."""
        self._model_name = model_name
        self._model_path = str(model_path) if model_path is not None else None
        self._source: str | None = None
        self._model = model
        self.is_installed_model = model is None  # not one given by a test or a tool
        # One embedder is shared by the session's search and its background lane (M2), so the
        # first load is serialised: the model is never loaded twice.
        self._load_lock = threading.Lock()
        # Every use of the loaded model and its tokenizer is serialised (D-095): search and background
        # processing never embed at once. A search waits for at most one batch.
        self._use_lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        """True once the model is in memory."""
        return self._model is not None

    @property
    def source(self) -> str | None:
        """Where the loaded model came from: "store" (verified by Syami), "cache" (the Hugging Face
        cache, not verified by Syami), "path", or None before loading."""
        return self._source

    @property
    def model_id(self) -> str:
        """The model every embedding comes from; an index never mixes models (D-050)."""
        return self._model_name

    @property
    def model_path(self) -> str | None:
        return self._model_path

    def _location(self) -> tuple[Path, str]:
        if self._model_path is not None:
            return Path(self._model_path), "path"
        if (stored := _store_location(self._model_name)) is not None:
            return stored, "store"
        return _cached_copy(self._model_name), "cache"

    def own_tokenizer(self) -> Any:
        """A tokenizer apart from the loaded model's, for measuring passages while the model is in use."""
        from syami.infrastructure.embedding.transformer import read_tokenizer

        try:
            return read_tokenizer(self._location()[0])
        except OSError as error:
            raise _missing(self._model_name) from error

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._load_lock:
            return self._load()

    def _load(self) -> Any:
        if self._model is None:
            from syami.infrastructure.embedding.transformer import TextModel

            location, source = self._location()
            try:
                self._model = TextModel(location)
                self._source = source
            except OSError as error:
                raise _missing(self._model_name) from error

        return self._model

    def embed_chunks(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        if not texts:
            return []

        model = self._get_model()

        with self._use_lock:
            embeddings = model.encode(texts)

        return [vector.tolist() for vector in embeddings]

    def embed_text(
        self,
        text: str,
    ) -> list[float]:
        if not text:
            return []

        embeddings = self.embed_chunks([text])
        return embeddings[0] if embeddings else []

    def embed_query(
        self,
        text: str,
    ) -> list[float]:
        """
        Embed a query string for vector retrieval using the query embedding boundary.
        Produces a normalized 384-dimensional embedding vector.
        """
        return self.embed_text(text)

    def count_tokens(self, text: str) -> int:
        """Model tokens (word pieces) in `text`, without the model's start and end markers.

        The chunker uses this to keep every chunk within what the model reads (S4 task 7).
        """
        model = self._get_model()
        with self._use_lock:
            return model.count_tokens(text)
