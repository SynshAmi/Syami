"""Visual search (M7, D-104): image vectors for indexed images, text-to-image and image-to-image search.

The document index stays as it is; image vectors live in their own table (migration 10), one per document
and model, valid only while the file's size and modified time match what was encoded. The background lane
encodes pending images in small batches; search is a brute-force cosine scan (fine for personal folders).
Visual matches are always a ranked set, labelled as visual: never "every matching image".
"""
from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import dataclass
import os
import time

import numpy as np

from syami.infrastructure.database.db import get_connection
from syami.infrastructure.vision.encoder import NOT_WANTED

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff"})
BATCH = 16
TOP_K = 20
# CLIP text-image cosine for "a photo of ...", measured on 38 labelled pictures and 36 searches (2026-12-29): the best right
# picture of a scene had 0.258 or more, the best picture for something none of them showed at most 0.224.
CLEAR_TEXT_SCORE = 0.23
MIN_TEXT_SCORE = 0.19  # between the two: only "closest", never a match
ICON_PIXELS = 128  # a picture no larger than this is a button or an icon: found by its name, not by what it shows
_ICON_BYTES = 64 * 1024


@dataclass(frozen=True)
class VisualMatch:
    document_id: int
    path: str
    score: float
    clear: bool = True  # False: the closest there is, and probably not what was meant


def _is_icon(path: str) -> bool:
    """By its measurements, read only for small files; a file that can't be looked at is not called an icon."""
    from PIL import Image

    from syami.infrastructure.filesystem.cloud import CLOUD_ONLY_ATTRIBUTES

    try:
        about = os.stat(path)
        if about.st_size > _ICON_BYTES or getattr(about, "st_file_attributes", 0) & CLOUD_ONLY_ATTRIBUTES:
            return False
        with Image.open(path) as image:
            return max(image.size) <= ICON_PIXELS
    except Exception:  # Pillow raises many types for broken files
        return False


def _image_clause() -> str:
    return "(" + " OR ".join(f"lower(d.extension) = '{e}'" for e in sorted(IMAGE_EXTENSIONS)) + ")"


def pending(db_path, model_id: str, limit: int = BATCH) -> list[tuple[int, str, int, float]]:
    """Indexed images with no vector for `model_id`, or one encoded from a different size or modified time."""
    connection = get_connection(db_path)
    try:
        rows = connection.execute(
            f"""SELECT d.id, COALESCE(d.display_path, d.path) AS path, d.size, d.modified_at FROM documents d
                LEFT JOIN image_vectors v ON v.document_id = d.id AND v.model_id = ?
                WHERE d.deleted_at IS NULL AND {_image_clause()}
                  AND (v.document_id IS NULL OR v.size != d.size OR v.modified_at != d.modified_at)
                ORDER BY d.id LIMIT ?""", (model_id, limit)).fetchall()
    finally:
        connection.close()
    return [(r["id"], r["path"], r["size"], r["modified_at"]) for r in rows]


def counts(db_path, model_id: str, within: Collection[int] | None = None) -> tuple[int, int]:
    """(images indexed, images encoded and current), of the documents `within` when given (a workspace's)."""
    connection = get_connection(db_path)
    try:
        images = [row["id"] for row in connection.execute(
            f"SELECT d.id FROM documents d WHERE d.deleted_at IS NULL AND {_image_clause()}")]
        encoded = {row["id"] for row in connection.execute(
            f"""SELECT d.id FROM documents d JOIN image_vectors v ON v.document_id = d.id AND v.model_id = ?
                WHERE d.deleted_at IS NULL AND {_image_clause()} AND v.size = d.size AND v.modified_at = d.modified_at""",
            (model_id,))}
    finally:
        connection.close()
    if within is not None:
        images = [document_id for document_id in images if document_id in within]
    return len(images), sum(document_id in encoded for document_id in images)


# Still included, and still the same file: the row of a file left out is deleted, and SQLite can give its id again.
_SAME_IMAGE = "id = ? AND COALESCE(display_path, path) = ? AND deleted_at IS NULL"


def _is_included(db_path, document_id: int, path: str) -> bool:
    connection = get_connection(db_path)
    try:
        return connection.execute(f"SELECT 1 FROM documents WHERE {_SAME_IMAGE}",
                                  (document_id, path)).fetchone() is not None
    finally:
        connection.close()


def encode_pending(db_path, encoder, proceed: Callable[[], bool] = lambda: True, max_batches: int = 1000) -> int:
    """Encode pending images in batches while `proceed()` allows; returns how many were recorded. An image that
    cannot be decoded is recorded with its error (no vector), so it is not retried until the file changes."""
    recorded = 0
    for _ in range(max_batches):
        if not proceed():
            break
        batch = pending(db_path, encoder.model_id)
        if not batch:
            break
        ids = {path: document_id for document_id, path, _, _ in batch}
        results = encoder.encode_images(list(ids), wanted=lambda path: _is_included(db_path, ids[path], path))
        connection = get_connection(db_path)
        try:
            with connection:
                for (document_id, path, size, modified_at), (_, vector, error) in zip(batch, results):
                    if error == NOT_WANTED:
                        continue
                    blob = np.asarray(vector, dtype=np.float32).tobytes() if vector is not None else None
                    connection.execute(  # not for an image removed or left out while it was being encoded
                        "INSERT OR REPLACE INTO image_vectors (document_id, model_id, size, modified_at, vector, error, "
                        f"encoded_at) SELECT id, ?, ?, ?, ?, ?, ? FROM documents WHERE {_SAME_IMAGE}",
                        (encoder.model_id, size, modified_at, blob, error, time.time(), document_id, path))
        finally:
            connection.close()
        recorded += len(batch)
    return recorded


def _vectors(db_path, model_id: str, within: Collection[int] | None) -> tuple[list[tuple[int, str]], np.ndarray]:
    connection = get_connection(db_path)
    try:
        rows = connection.execute(
            """SELECT d.id, COALESCE(d.display_path, d.path) AS path, v.vector FROM documents d
               JOIN image_vectors v ON v.document_id = d.id AND v.model_id = ?
               WHERE d.deleted_at IS NULL AND v.vector IS NOT NULL AND v.size = d.size AND v.modified_at = d.modified_at""",
            (model_id,)).fetchall()
    finally:
        connection.close()
    meta, vectors = [], []
    for row in rows:
        if within is not None and row["id"] not in within:
            continue
        meta.append((row["id"], row["path"]))
        vectors.append(np.frombuffer(row["vector"], dtype=np.float32))
    return meta, (np.vstack(vectors) if vectors else np.zeros((0, 0), dtype=np.float32))


def search_text(db_path, encoder, text: str, within: Collection[int] | None = None,
                k: int = TOP_K) -> list[VisualMatch]:
    """Images matching the description, of the documents `within` when given (the workspace's files)."""
    meta, matrix = _vectors(db_path, encoder.model_id, within)
    if not meta:
        return []
    query = np.asarray(encoder.encode_text([f"a photo of {text}"])[0], dtype=np.float32)
    scores = matrix @ query
    found: list[VisualMatch] = []
    for i in np.argsort(-scores):
        if len(found) == k or scores[i] < MIN_TEXT_SCORE:
            break
        if not _is_icon(meta[i][1]):
            found.append(VisualMatch(meta[i][0], meta[i][1], float(scores[i]), bool(scores[i] >= CLEAR_TEXT_SCORE)))
    return found


def search_similar(db_path, model_id: str, document_id: int, within: Collection[int] | None = None,
                   k: int = TOP_K) -> list[VisualMatch] | None:
    """Images most like the encoded image `document_id` (itself excluded); None if it has no current vector."""
    meta, matrix = _vectors(db_path, model_id, within)
    position = next((i for i, (doc, _) in enumerate(meta) if doc == document_id), None)
    if position is None:
        return None
    scores = matrix @ matrix[position]
    order = [i for i in np.argsort(-scores) if i != position][:k]
    return [VisualMatch(meta[i][0], meta[i][1], float(scores[i])) for i in order]


_IMAGE_WORDS = r"(?:photos?|pictures?|pics?|images?|screenshots?|selfies?|wallpapers?)"


def visual_query(text: str) -> str | None:
    """The description in an image-content request ("photos of a beach at sunset" -> "a beach at sunset"),
    or None. Only these explicit forms route to visual search; anything else stays a document search."""
    import re

    match = re.match(rf"^\s*(?:(?:find|show|search(?:\s+for)?|get|look\s+for)\s+(?:me\s+)?)?(?:(?:all|my|the|some)\s+)*"
                     rf"{_IMAGE_WORDS}\s+(?:of|with|showing|containing|where|that\s+show)\s+(?P<what>.+?)\s*[.?!]*$", text, re.I)
    return match.group("what") if match else None
