r"""The local embedding model (P-006; D-057).

Loading is offline by default: the model is read from the local model cache and the model hub is
never contacted, so indexing and search make no network connection (invariant 11). The only code
that downloads is `download_model()`, an explicit setup action:

    .venv\Scripts\python -m syami.infrastructure.embedding --download
"""
from pathlib import Path
import threading
from typing import Any

DEFAULT_MODEL = "all-MiniLM-L6-v2"
DOWNLOAD_COMMAND = r".venv\Scripts\python -m syami.infrastructure.embedding --download"


class EmbeddingModelUnavailable(OSError):
    """The embedding model is not in the local model cache. Nothing downloads it implicitly."""


def _missing(model_name: str) -> EmbeddingModelUnavailable:
    return EmbeddingModelUnavailable(
        f"The embedding model '{model_name}' is not installed on this computer. Syami does not download "
        f"it during indexing or search. Download it once with: {DOWNLOAD_COMMAND}")


def download_model(model_name: str = DEFAULT_MODEL, cache_folder: str | Path | None = None) -> None:
    """Setup action: fetch the model into the local cache. The only network use in Syami (D-057)."""
    from sentence_transformers import SentenceTransformer

    options = {"cache_folder": str(cache_folder)} if cache_folder is not None else {}
    SentenceTransformer(model_name, local_files_only=False, **options)


class SentenceTransformerEmbedder:

    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        model: Any | None = None,
        local_files_only: bool = True,
        cache_folder: str | Path | None = None,
    ):
        self._model_name = model_name
        self._model = model
        # True (the default): load only the locally cached model and never contact the model hub
        # (invariant 11); a missing model raises EmbeddingModelUnavailable. False is for the
        # explicit download path only.
        self._local_files_only = local_files_only
        self._cache_folder = str(cache_folder) if cache_folder is not None else None
        # One embedder is shared by the session's search and its background lane (M2), so the
        # first load is serialised: the model is never loaded twice.
        self._load_lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        """True once the model is in memory."""
        return self._model is not None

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
            try:
                self._model = SentenceTransformer(self._model_name, **options)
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
        return len(tokenizer(text, add_special_tokens=False, verbose=False)["input_ids"])
