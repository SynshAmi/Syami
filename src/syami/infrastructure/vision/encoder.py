"""The local image-text model for visual search (M7, D-104): CLIP ViT-B/32 (LAION-2B, MIT).

Loading is offline: the verified copy in Syami's model store (`/models import clip-vit-b-32-laion2b`), else the
exact pinned revision in the local Hugging Face cache. Nothing is downloaded here. Images are decoded with
Pillow under explicit limits; a file that cannot be decoded is reported, never retried in a loop.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import threading
from typing import Any

CATALOG_ID = "clip-vit-b-32-laion2b"
MODEL_ID = "laion/CLIP-ViT-B-32-laion2B-s34B-b79K"
MAX_FILE_BYTES = 50 * 1024 * 1024  # larger image files are not decoded
NOT_WANTED = "not wanted"  # the result of a file `wanted` turned down: not opened, nothing to record
MAX_PIXELS = 80_000_000  # Pillow's decompression-bomb guard, tightened


class VisionModelUnavailable(OSError):
    """The vision model is not installed on this computer."""


def model_folder() -> Path | None:
    """The installed copy: Syami's store first, else the pinned revision in the Hugging Face cache."""
    try:
        from syami.infrastructure.models.store import ModelStore

        stored = ModelStore().location_for(MODEL_ID)
        if stored is not None:
            return Path(stored)
    except Exception:
        pass
    try:
        from syami.application.models.catalog import load_catalog
        from syami.application.models.manager import known_local_copy

        entry = load_catalog().get(CATALOG_ID)
        if entry is not None:
            return known_local_copy(entry)
    except Exception:
        return None
    return None


def installed() -> bool:
    return model_folder() is not None


class ClipEncoder:
    """Encodes images and text into one 512-dimensional, L2-normalised space."""

    model_id = MODEL_ID

    def __init__(self, folder: str | Path | None = None):
        self._folder = Path(folder) if folder is not None else None
        self._model: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                folder = self._folder or model_folder()
                if folder is None:
                    raise VisionModelUnavailable("The visual search model is not installed. Install it with: "
                                                 f"/models import {CATALOG_ID}")
                import warnings

                from sentence_transformers import SentenceTransformer, models  # pyrefly: ignore[missing-module-attribute]

                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")  # CLIPModel's deprecation notice; the module works
                    self._model = SentenceTransformer(modules=[models.CLIPModel(str(folder))], device="cpu")
            return self._model

    def encode_text(self, texts: list[str]):
        return self._load().encode(texts, normalize_embeddings=True, convert_to_numpy=True)

    def encode_images(self, paths: list[str], wanted: Callable[[str], bool] = lambda path: True
                      ) -> list[tuple[str, Any | None, str | None]]:
        """(path, vector or None, error or None) per path, in order. Undecodable files get an error. `wanted(path)` is
        asked just before each file is opened: one left out meanwhile is not read (NOT_WANTED)."""
        from PIL import Image

        Image.MAX_IMAGE_PIXELS = MAX_PIXELS
        images, slots, out = [], [], []
        for path in paths:
            if not wanted(path):
                out.append((path, None, NOT_WANTED))
                continue
            try:
                if Path(path).stat().st_size > MAX_FILE_BYTES:
                    out.append((path, None, "larger than 50 MB"))
                    continue
                with Image.open(path) as image:
                    image.draft("RGB", (448, 448))  # JPEG: decode at reduced size (fast); others ignore it
                    images.append(image.convert("RGB"))
                slots.append(len(out))
                out.append((path, None, None))
            except Exception as error:  # Pillow raises many types for broken or unsupported files
                out.append((path, None, f"could not be decoded ({type(error).__name__})"))
        if images:
            vectors = self._load().encode(images, normalize_embeddings=True, convert_to_numpy=True, batch_size=16)
            for slot, vector in zip(slots, vectors):
                out[slot] = (out[slot][0], vector, None)
        return out
