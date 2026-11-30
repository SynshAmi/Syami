import numpy as np
import pytest

from syami_eval.scale_data import CHUNKS_PER_DOCUMENT, generate_chunks_table


def test_generates_requested_rows_deterministically(tmp_path):
    first = generate_chunks_table(tmp_path / "a", 2_500, batch=1_000)
    second = generate_chunks_table(tmp_path / "b", 2_500, batch=1_000)
    assert first.count_rows() == 2_500
    a, b = first.to_arrow(), second.to_arrow()
    assert a.column("text").to_pylist() == b.column("text").to_pylist()
    vectors = np.array(a.column("vector").to_pylist()[:10])
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-5)
    ids = a.column("document_id").to_pylist()
    assert ids[CHUNKS_PER_DOCUMENT - 1] == 0 and ids[CHUNKS_PER_DOCUMENT] == 1
    assert set(a.column_names) >= {"extension", "created_at", "modified_at", "size", "folder_id"}


def test_refuses_non_empty_directory(tmp_path):
    (tmp_path / "x").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        generate_chunks_table(tmp_path, 10)
