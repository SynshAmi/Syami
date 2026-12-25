r"""The local embedding model (P-006; D-057).

Loading is offline by default: the model is read from the local model cache and the model hub is
never contacted, so indexing and search make no network connection (invariant 11). Setup installs the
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
        local_files_only: bool = True,
        cache_folder: str | Path | None = None,
        model_path: str | Path | None = None,
    ):
        """`model_path` loads from that folder; by default the verified copy in Syami's model store
        (M2 model manager) is used when one is installed, otherwise the Hugging Face cache. The model
        id stays `model_name` either way, so the index never sees a different model (D-050)."""
        self._model_name = model_name
        self._model_path = str(model_path) if model_path is not None else None
        self._source: str | None = None
        self._model = model
        # True (the default): load only the locally cached model and never contact the model hub
        # (invariant 11); a missing model raises EmbeddingModelUnavailable. False is for the
        # explicit download path only.
        self._local_files_only = local_files_only
        self._cache_folder = str(cache_folder) if cache_folder is not None else None
        # One embedder is shared by the session's search and its background lane (M2), so the
        # first load is serialised: the model is never loaded twice.
        self._load_lock = threading.Lock()
        # Hugging Face's fast tokenizer is not safe for concurrent use ("RuntimeError: Already borrowed"
        # when search and background processing embed at once, seen in the D-095 live check): every use
        # of the loaded model and its tokenizer is serialised. A search waits for at most one batch.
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

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._load_lock:
            return self._load()

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            options: dict[str, Any] = {"local_files_only": self._local_files_only}
            if self._cache_folder is not None:
                options["cache_folder"] = self._cache_folder
            location, source = self._model_name, "cache"
            if self._model_path is not None:
                location, source = self._model_path, "path"
            elif self._local_files_only and self._cache_folder is None:
                stored = _store_location(self._model_name)
                if stored is not None:
                    location, source = str(stored), "store"
                else:
                    location = str(_cached_copy(self._model_name))
            try:
                self._model = SentenceTransformer(location, **options)
                self._source = source
            except OSError as error:
                if self._local_files_only:
                    raise _missing(self._model_name) from error
                raise

        return self._model

    def embed_chunks(
        self,
        texts: list[str],
        batch_size: int = 32,
    ) -> list[list[float]]:
        if not texts:
            return []

        model = self._get_model()

        with self._use_lock:
            embeddings = model.encode(
                texts,
                batch_size=batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=True,
            )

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
        tokenizer = self._get_model().tokenizer
        with self._use_lock:
            return len(tokenizer(text, add_special_tokens=False, verbose=False)["input_ids"])
