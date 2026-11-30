"""Record builders for the S4 LanceDB layout (schema.py), shared by tests."""
import numpy as np

from syami.infrastructure.vector.schema import EMBEDDING_DIMENSIONS, filename_text

_RNG = np.random.default_rng(7)


def random_vector() -> list[float]:
    v = _RNG.standard_normal(EMBEDDING_DIMENSIONS).astype("float32")
    return (v / np.linalg.norm(v)).tolist()


def copied(extension=".txt", size=1, created_at=1.0, modified_at=1.0) -> dict:
    return {"extension": extension, "size": size, "created_at": created_at, "modified_at": modified_at}


def chunk_record(document_id, chunk_index, text, vector=None, content_hash="h", **metadata) -> dict:
    return {"document_id": document_id, "chunk_index": chunk_index, "content_hash": content_hash, "text": text,
            "vector": vector or random_vector(), **copied(**metadata), "unit_type": "section", "locator": ""}


def filename_record(document_id, filename, vector=None, **metadata) -> dict:
    return {"document_id": document_id, "filename_text": filename_text(filename),
            "filename_vector": vector or random_vector(), **copied(**metadata)}
