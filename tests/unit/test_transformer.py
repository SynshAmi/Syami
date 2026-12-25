"""The search models computed with numpy give the vectors the libraries they were published for give (transformer_cases.py),
so an index made with either is the same index."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

import numpy as np
import pytest

from syami.application.models.catalog import load_catalog
from syami.application.models.manager import known_local_copy
from syami.infrastructure.embedding import transformer
from syami.infrastructure.embedding.transformer import ImageTextModel, TextModel, read_tensors

sys.path.insert(0, str(Path(__file__).parent))
from transformer_cases import QUERIES, TEXTS, images  # noqa: E402

REFERENCE = np.load(Path(__file__).resolve().parents[1] / "data" / "transformer_reference.npz")


def model(catalog_id: str) -> Path:
    entry = load_catalog().get(catalog_id)
    folder = known_local_copy(entry) if entry else None
    if folder is None:
        pytest.skip(f"{catalog_id} is not in this computer's model cache")
    return folder


def same(vectors: np.ndarray, reference: np.ndarray) -> None:
    assert vectors.shape == reference.shape and vectors.dtype == np.float32
    assert np.abs(vectors - reference).max() < 1e-5


def test_text_vectors_and_token_counts_are_those_of_the_published_model():
    minilm = TextModel(model("all-minilm-l6-v2"))
    same(minilm.encode(TEXTS), REFERENCE["texts"])
    assert [minilm.count_tokens(text) for text in TEXTS] == REFERENCE["tokens"].tolist()
    same(np.concatenate([minilm.encode([text]) for text in TEXTS]), REFERENCE["texts"])  # alone as in a batch


def test_photo_vectors_and_their_queries_are_those_of_the_published_model():
    clip = ImageTextModel(model("clip-vit-b-32-laion2b"))
    same(clip.encode_text(QUERIES), REFERENCE["queries"])
    same(clip.encode_images(images()), REFERENCE["images"])


def test_a_damaged_model_file_is_an_error_and_not_a_wrong_vector(tmp_path):
    whole = b'{"a":{"dtype":"F32","shape":[2],"data_offsets":[0,8]}}'
    file = tmp_path / "model.safetensors"
    file.write_bytes(len(whole).to_bytes(8, "little") + whole + np.array([1, 2], np.float32).tobytes())
    assert read_tensors(file)["a"].tolist() == [1, 2]
    for damaged in (file.read_bytes()[:-3], b"", b"\0" * 200):
        file.write_bytes(damaged)
        with pytest.raises(OSError):
            read_tensors(file)


def test_the_work_is_shared_out_completely_and_an_error_in_it_is_not_lost(monkeypatch):
    for threads in (1, 2, 10):
        monkeypatch.setattr(transformer, "_THREADS", threads)
        for rows in (1, 63, 64, 65, 700, 4096, 5000):
            assert [i for block in transformer._blocks(rows) for i in range(block.start, block.stop)] == list(range(rows))
        done = []
        transformer._each(done.append, range(50))
        assert sorted(done) == list(range(50))
        with pytest.raises(ZeroDivisionError):
            transformer._each(lambda i: 1 // (i - 40), range(50))
    for lengths in ([], [5], [256] * 40, [2, 4096, 2], [1] * 5000):
        assert [i for table in transformer._tables(lengths) for i in table] == list(range(len(lengths)))
        assert all(len(table) == 1 or sum(lengths[i] for i in table) <= transformer._TABLE for table in transformer._tables(lengths))


def test_searching_while_files_are_read_gives_each_its_own_vectors():
    minilm = TextModel(model("all-minilm-l6-v2"))
    alone = minilm.encode(TEXTS)
    with ThreadPoolExecutor(4) as pool:
        together = list(pool.map(lambda _: minilm.encode(TEXTS), range(8)))
    assert all(np.abs(vectors - alone).max() < 1e-6 for vectors in together)


def test_a_text_being_read_while_syami_closes_is_finished(monkeypatch):
    minilm = TextModel(model("all-minilm-l6-v2"))
    before = minilm.encode(TEXTS)
    closed = ThreadPoolExecutor(1)
    closed.shutdown()
    monkeypatch.setattr(transformer, "_pool", closed)
    assert np.abs(minilm.encode(TEXTS) - before).max() < 1e-6
