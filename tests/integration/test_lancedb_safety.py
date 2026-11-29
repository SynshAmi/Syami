"""Regression tests for IMPLEMENTATION_PLAN §2.3 defects 4 and 5 (D-020,
invariants 3 and 10): a failed table open must never recreate or overwrite a
table, and a failed search must not look like an empty result."""
import numpy as np
import pytest

from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

RNG = np.random.default_rng(7)


def _vector():
    v = RNG.standard_normal(384).astype("float32")
    return (v / np.linalg.norm(v)).tolist()


def _write(store, document_id, chunks=5):
    store.replace_document(
        document_id,
        {
            "document_id": document_id,
            "title": f"doc{document_id}",
            "title_vector": _vector(),
            "source_path": f"c:/d{document_id}.txt",
            "document_type": "text",
        },
        [
            {
                "document_id": document_id,
                "chunk_index": i,
                "text": f"document {document_id} chunk {i} kalman",
                "vector": _vector(),
                "title": f"doc{document_id}",
                "source_path": f"c:/d{document_id}.txt",
                "document_type": "text",
                "unit_type": "section",
            }
            for i in range(chunks)
        ],
    )


def _chunk_document_ids(store):
    table = store._get_table("chunks")
    return sorted(set(table.to_arrow().column("document_id").to_pylist()))


@pytest.fixture
def store(tmp_path):
    vector_store = LanceDBVectorStore(db_path=tmp_path / "lancedb", auto_optimize_threshold=0)
    for document_id in (1, 2, 3):
        _write(vector_store, document_id)
    return vector_store


def _fail_next_open(monkeypatch, store, table_name):
    connection = store._get_db()
    real_open = connection.open_table
    state = {"armed": True}

    def flaky_open(name, *args, **kwargs):
        if name == table_name and state["armed"]:
            state["armed"] = False
            raise OSError("simulated transient lock")
        return real_open(name, *args, **kwargs)

    monkeypatch.setattr(connection, "open_table", flaky_open)


def test_failed_open_during_write_never_recreates_the_table(store, monkeypatch):
    from syami.infrastructure.vector.errors import VectorStoreUnavailable

    _fail_next_open(monkeypatch, store, "chunks")
    with pytest.raises(VectorStoreUnavailable):
        _write(store, 4)
    monkeypatch.undo()

    # The three existing documents' chunks are untouched.
    assert _chunk_document_ids(store) == [1, 2, 3]
    assert store._get_table("chunks").count_rows() == 15


def test_failed_open_during_search_is_reported_not_empty(store, monkeypatch):
    from syami.infrastructure.vector.errors import ChannelUnavailable

    _fail_next_open(monkeypatch, store, "chunks")
    with pytest.raises(ChannelUnavailable):
        store.search_content_lexical("kalman", limit=5)


def test_missing_table_is_a_healthy_empty_result(tmp_path):
    empty_store = LanceDBVectorStore(db_path=tmp_path / "empty")
    assert empty_store.search_content_lexical("kalman", limit=5) == []
    assert empty_store.search_titles_vector(_vector(), limit=5) == []


def test_first_write_creates_missing_tables(tmp_path):
    new_store = LanceDBVectorStore(db_path=tmp_path / "new", auto_optimize_threshold=0)
    _write(new_store, 1)
    assert _chunk_document_ids(new_store) == [1]
    assert new_store.search_content_lexical("kalman", limit=5)
