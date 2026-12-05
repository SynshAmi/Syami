"""Visual search (M7, D-104): image vectors for indexed images, text-to-image and image-to-image search.

The document index stays as it is; image vectors live in their own table (migration 10), one per document
and model, valid only while the file's size and modified time match what was encoded. The background lane
encodes pending images in small batches; search is a brute-force cosine scan (fine for personal folders).
Visual matches are always a ranked set, labelled as visual: never "every matching image".
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import os
import time

import numpy as np

from syami.infrastructure.database.db import get_connection

IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff"})
BATCH = 16
TOP_K = 20
MIN_TEXT_SCORE = 0.15  # CLIP text-image cosine below this is noise; results are still ranked, never "all"


@dataclass(frozen=True)
class VisualMatch:
    document_id: int
    path: str
    score: float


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


def counts(db_path, model_id: str) -> tuple[int, int]:
    """(images indexed, images encoded and current) for the status line."""
    connection = get_connection(db_path)
    try:
        total = connection.execute(f"SELECT COUNT(*) FROM documents d WHERE d.deleted_at IS NULL AND {_image_clause()}").fetchone()[0]
        done = connection.execute(
            f"""SELECT COUNT(*) FROM documents d JOIN image_vectors v ON v.document_id = d.id AND v.model_id = ?
                WHERE d.deleted_at IS NULL AND {_image_clause()} AND v.size = d.size AND v.modified_at = d.modified_at""",
            (model_id,)).fetchone()[0]
    finally:
        connection.close()
    return total, done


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
        results = encoder.encode_images([path for _, path, _, _ in batch])
        connection = get_connection(db_path)
        try:
            with connection:
                for (document_id, _path, size, modified_at), (_, vector, error) in zip(batch, results):
                    blob = np.asarray(vector, dtype=np.float32).tobytes() if vector is not None else None
                    connection.execute(
                        "INSERT OR REPLACE INTO image_vectors (document_id, model_id, size, modified_at, vector, error, "
                        "encoded_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (document_id, encoder.model_id, size, modified_at, blob, error, time.time()))
        finally:
            connection.close()
        recorded += len(batch)
    return recorded


def _vectors(db_path, model_id: str, roots: Iterable[str] | None) -> tuple[list[tuple[int, str]], np.ndarray]:
    connection = get_connection(db_path)
    try:
        rows = connection.execute(
            """SELECT d.id, COALESCE(d.display_path, d.path) AS path, v.vector FROM documents d
               JOIN image_vectors v ON v.document_id = d.id AND v.model_id = ?
               WHERE d.deleted_at IS NULL AND v.vector IS NOT NULL AND v.size = d.size AND v.modified_at = d.modified_at""",
            (model_id,)).fetchall()
    finally:
        connection.close()
    keys = [os.path.normcase(os.path.abspath(r)).rstrip("\\/") for r in roots] if roots is not None else None
    meta, vectors = [], []
    for row in rows:
        if keys is not None:
            key = os.path.normcase(os.path.abspath(row["path"]))
            if not any(key == k or key.startswith(k + os.sep) for k in keys):
                continue
        meta.append((row["id"], row["path"]))
        vectors.append(np.frombuffer(row["vector"], dtype=np.float32))
    return meta, (np.vstack(vectors) if vectors else np.zeros((0, 0), dtype=np.float32))


def search_text(db_path, encoder, text: str, roots: Iterable[str] | None = None, k: int = TOP_K) -> list[VisualMatch]:
    meta, matrix = _vectors(db_path, encoder.model_id, roots)
    if not meta:
        return []
    query = np.asarray(encoder.encode_text([text])[0], dtype=np.float32)
    scores = matrix @ query
    order = np.argsort(-scores)[:k]
    return [VisualMatch(meta[i][0], meta[i][1], float(scores[i])) for i in order if scores[i] >= MIN_TEXT_SCORE]


def search_similar(db_path, model_id: str, document_id: int, roots: Iterable[str] | None = None,
                   k: int = TOP_K) -> list[VisualMatch] | None:
    """Images most like the encoded image `document_id` (itself excluded); None if it has no current vector."""
    meta, matrix = _vectors(db_path, model_id, roots)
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
