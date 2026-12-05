"""The shipped model catalog and its validation (D-065; ASSISTANT_TASKS_MODELS §13.2)."""
import copy

import pytest

from syami.application.models.catalog import load_catalog
from syami.domain.model_catalog import CatalogError, parse_catalog
from syami.infrastructure.vector.schema import EMBEDDING_MODEL_ID

VALID = {"schema": 1, "catalog_version": "t", "models": [{
    "id": "tiny", "capability": "embedding", "name": "Tiny", "model_id": "tiny-model", "revision": "r1",
    "licence": "MIT", "runtime": "x", "source": {}, "files": [
        {"path": "a/b.bin", "size": 3, "sha256": "0" * 64}]}]}


def test_the_shipped_catalog_pins_every_file_and_matches_the_index_model():
    catalog = load_catalog()
    assert {e.id for e in catalog.entries} == {"all-minilm-l6-v2", "qwen3.5-4b-q4km", "llama-cpp-b12774-cpu",
                                               "llama-cpp-b12774-vulkan", "clip-vit-b-32-laion2b"}
    for kind, count in (("cpu", 23), ("vulkan", 24)):  # D-072: the minimal file set plus the OpenMP notice
        runtime = catalog.get(f"llama-cpp-b12774-{kind}")
        assert runtime is not None and runtime.capability == "runtime" and len(runtime.files) == count
        names = {f.path for f in runtime.files}
        assert {"llama-server.exe", "llama-server-impl.dll", "mtmd.dll", "LICENSE-LLVM-OpenMP"} <= names
        assert ("ggml-vulkan.dll" in names) == (kind == "vulkan")
    embedding = catalog.get("all-minilm-l6-v2")
    assert embedding is not None and embedding.model_id == EMBEDDING_MODEL_ID  # no index rebuild (D-050)
    assert len(embedding.files) == 11 and embedding.licence == "Apache-2.0"
    qwen = catalog.get("qwen3.5:4b")  # by the model id the rest of Syami uses
    assert qwen is not None and qwen.single_file and qwen.total_size == 2_648_593_216
    assert qwen.files[0].sha256 == "a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50"
    assert catalog.get("QWEN3.5-4B-Q4KM") is qwen and catalog.get("nope") is None


@pytest.mark.parametrize("change, message", [
    (lambda d: d.update(schema=2), "schema"),
    (lambda d: d["models"][0].update(id="Bad Id"), "model id"),
    (lambda d: d["models"].append(copy.deepcopy(d["models"][0])), "duplicate"),
    (lambda d: d["models"][0].update(capability="magic"), "capability"),
    (lambda d: d["models"][0]["files"][0].update(path="../escape.bin"), "unsafe"),
    (lambda d: d["models"][0]["files"][0].update(path="C:/abs.bin"), "unsafe"),
    (lambda d: d["models"][0]["files"][0].update(path="a\\b.bin"), "unsafe"),
    (lambda d: d["models"][0]["files"][0].update(sha256="xyz"), "SHA-256"),
    (lambda d: d["models"][0]["files"][0].update(size=0), "size"),
    (lambda d: d["models"][0].update(files=[]), "no files"),
])
def test_malformed_catalogs_fail_loudly(change, message):
    data = copy.deepcopy(VALID)
    change(data)
    with pytest.raises(CatalogError, match=message):
        parse_catalog(data)


def test_a_valid_catalog_parses():
    entry = parse_catalog(VALID).entries[0]
    assert entry.total_size == 3 and entry.files[0].path == "a/b.bin"
