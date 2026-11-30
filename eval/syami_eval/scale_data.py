"""Synthetic scale data for performance experiments (S3a task 8; E6, E7, E13).

Writes a LanceDB chunk table with N rows: deterministic text drawn from the
corpus sentence banks, unit-normalised random 384-d vectors (latency only; not
meaningful for recall), 20 chunks per document, and the filter columns E7
compares (extension, created_at, modified_at, size, folder_id).
"""
from pathlib import Path
import random

from syami_eval.corpus import TOPICS

DIMENSIONS = 384
CHUNKS_PER_DOCUMENT = 20
EXTENSIONS = [".pdf", ".docx", ".pptx", ".txt", ".md"]
SENTENCES = [s for _, _, _, sentences in TOPICS for s in sentences]


def _rows(start: int, count: int, seed: int):
    import numpy as np
    import pyarrow as pa

    rng = np.random.default_rng(seed + start)
    picker = random.Random(seed + start)
    vectors = rng.standard_normal((count, DIMENSIONS)).astype("float32")
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    ids = [(start + i) // CHUNKS_PER_DOCUMENT for i in range(count)]
    return pa.table({
        "document_id": pa.array(ids, pa.int64()),
        "chunk_index": pa.array([(start + i) % CHUNKS_PER_DOCUMENT for i in range(count)], pa.int32()),
        "text": [" ".join(picker.sample(SENTENCES, 3)) + f" token{(start + i) % 5000}" for i in range(count)],
        "vector": pa.FixedSizeListArray.from_arrays(pa.array(vectors.reshape(-1)), DIMENSIONS),
        "extension": [EXTENSIONS[doc % len(EXTENSIONS)] for doc in ids],
        "created_at": pa.array([1.60e9 + (doc * 7919 % 190_000_000) for doc in ids], pa.float64()),
        "modified_at": pa.array([1.65e9 + (doc * 104729 % 140_000_000) for doc in ids], pa.float64()),
        "size": pa.array([1_000 + doc * 37 % 5_000_000 for doc in ids], pa.int64()),
        "folder_id": pa.array([doc % 200 for doc in ids], pa.int32()),
    })


def generate_chunks_table(out_dir: Path, n_chunks: int, seed: int = 7, batch: int = 10_000):
    """Create table 'chunks' with n_chunks rows in a new LanceDB directory; returns the table."""
    import lancedb

    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"{out_dir} is not empty; choose a new directory.")
    db = lancedb.connect(str(out_dir))
    table = None
    for start in range(0, n_chunks, batch):
        data = _rows(start, min(batch, n_chunks - start), seed)
        table = db.create_table("chunks", data=data, mode="create") if table is None else table
        if start:
            table.add(data)
    return table
