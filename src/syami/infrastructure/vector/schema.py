"""Explicit LanceDB schemas and index configuration (S4 task 1; D-016, D-048, D-049).

LanceDB holds derived data only; SQLite is authoritative. Chunk and filename rows copy the
filterable metadata (type, size, dates) but never folder paths (D-016). `row_version` lets a
write add the new rows before the old ones are retired (S4 task 2).
"""
import re

import pyarrow as pa

EMBEDDING_DIMENSIONS = 384  # all-MiniLM-L6-v2 (P-006)
EMBEDDING_MODEL_ID = "all-MiniLM-L6-v2"  # the model every vector in an index must come from
# The table layout and full-text configuration. A change, like a model change, needs a separate
# index (D-050): old and new rows cannot share a table.
VECTOR_SCHEMA_VERSION = 2

# D-048 as amended in S4 M2: positions for phrase candidates, stop words kept, case and accent
# folding, and no stemming. With stemming on, the index stems accented words before folding them,
# so "resume" never matched "Résumé"; unstemmed lexical quality showed no significant loss.
FTS_CONFIG = {"with_position": True, "stem": False, "remove_stop_words": False, "lower_case": True,
              "ascii_folding": True}

_VECTOR = pa.list_(pa.float32(), EMBEDDING_DIMENSIONS)
_COPIED_METADATA = [
    pa.field("extension", pa.string()),
    pa.field("size", pa.int64()),
    pa.field("created_at", pa.float64()),
    pa.field("modified_at", pa.float64()),
]

CHUNKS_SCHEMA = pa.schema([
    pa.field("document_id", pa.int64(), nullable=False),
    pa.field("chunk_index", pa.int32(), nullable=False),
    pa.field("row_version", pa.int64(), nullable=False),
    pa.field("content_hash", pa.string()),
    pa.field("text", pa.string()),
    pa.field("vector", _VECTOR),
    *_COPIED_METADATA,
    pa.field("unit_type", pa.string()),
    pa.field("locator", pa.string()),
])

FILENAMES_SCHEMA = pa.schema([
    pa.field("document_id", pa.int64(), nullable=False),
    pa.field("row_version", pa.int64(), nullable=False),
    pa.field("filename_text", pa.string()),
    pa.field("filename_vector", _VECTOR),
    *_COPIED_METADATA,
])

# Copied metadata a projection update may change without re-embedding content.
PROJECTION_COLUMNS = frozenset({"extension", "size", "created_at", "modified_at"})


def filename_text(filename: str) -> str:
    """Searchable text for a filename: separators become spaces, the extension stays as a word.

    "Kalman_filters-checklist.pptx" -> "Kalman filters checklist pptx". One function serves
    processing, rename sync and repair, so the filename channel never drifts (D-028).
    """
    return " ".join(re.split(r"[\s_\-.]+", filename.strip())).strip()


def projection(filename: str, extension: str | None, size: int, created_at: float, modified_at: float) -> dict:
    """The LanceDB copy of a file's metadata, from SQLite values (one vocabulary: the SQLite extension)."""
    return {
        "filename_text": filename_text(filename),
        "extension": (extension or "").lower(),
        "size": int(size),
        "created_at": float(created_at),
        "modified_at": float(modified_at),
    }
