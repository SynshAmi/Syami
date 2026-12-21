"""Chunk-level embedding reuse (S4 M3c): only new or changed chunk texts are embedded; identical
texts take their stored vector from the live rows of the same document in the same index."""
import numpy as np
import pytest

from syami.application import index_rebuild, index_registry
from syami.application.documents import processing
from syami.application.documents.processing import ReuseSource, queue_outdated
from syami.application.index_rebuild import build_step, start_rebuild, switch_to_build
from syami.application.index_registry import ensure_registry, open_store
from syami.application.consistency import find_inconsistencies
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.vector.errors import VectorStoreUnavailable
from tests.integration.test_index_versions import Env, FakeEmbedder, active

WORDS = "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa".split()


def paragraph(seed: int, words: int = 150) -> str:
    """A line long enough (FakeEmbedder counts words as tokens) to be its own chunk."""
    rng = np.random.default_rng(seed)
    return f"marker{seed} " + " ".join(rng.choice(WORDS, size=words - 1))


class CountingEmbedder(FakeEmbedder):
    def __init__(self, model_id="all-MiniLM-L6-v2"):
        super().__init__(model_id)
        self.embedded: list[str] = []

    def embed_text(self, text):
        self.embedded.append(text)
        return super().embed_text(text)

    def embed_chunks(self, texts):
        return [self.embed_text(t) for t in texts]


class CountingEnv(Env):
    def __init__(self, root, db):
        super().__init__(root, db)
        self.embedder = CountingEmbedder()

    def service(self, model="all-MiniLM-L6-v2"):
        from syami.application.documents.chunker import DocumentChunker

        if model != self.embedder.model_id:
            self.embedder = CountingEmbedder(model)
        return processing.DocumentProcessingService(
            chunker=DocumentChunker(count_tokens=self.embedder.count_tokens),
            embedder=self.embedder,  # type: ignore[arg-type]
            db_path=self.db)

    def rows(self, document_id, store=None):
        store = store or active(self.db)
        table = store._get_table("chunks")
        assert table is not None
        live = self.documents_by_id()[document_id]["indexed_chunk_version"]
        return sorted(table.search().where(f"document_id = {document_id} AND row_version = {live}")
                      .select(["chunk_index", "text", "vector", "locator"]).limit(None).to_arrow().to_pylist(),
                      key=lambda r: r["chunk_index"])

    def documents_by_id(self):
        return {row["id"]: row for row in self.documents().values()}


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    environment = CountingEnv(root, tmp_path / "syami.db")
    ensure_registry(environment.db)
    return environment


def write_lines(env, name, lines):
    (env.root / name).write_text("\n".join(lines), encoding="utf-8")


def process_changed(env):
    env.scan()
    env.embedder.embedded.clear()
    env.process()
    return list(env.embedder.embedded)


def assert_vectors_match_their_text(env, document_id):
    """Every stored vector is exactly what the model gives for that row's text."""
    reference = FakeEmbedder(env.embedder.model_id)
    for row in env.rows(document_id):
        assert np.allclose(row["vector"], np.asarray(reference.embed_text(row["text"]), dtype=np.float16), atol=1e-6), row["chunk_index"]


def test_editing_one_paragraph_embeds_only_that_chunk(env):
    lines = [paragraph(i) for i in range(6)]
    write_lines(env, "long.txt", lines)
    first = process_changed(env)
    assert len(first) == 6 + 1  # every chunk and the filename, the first time
    document_id = env.documents()["long.txt"]["id"]

    lines[3] = paragraph(99)
    write_lines(env, "long.txt", lines)
    assert process_changed(env) == [lines[3]]  # one chunk; the filename text is unchanged
    rows = env.rows(document_id)
    assert [r["text"] for r in rows] == lines and [r["chunk_index"] for r in rows] == list(range(1, 7))
    assert_vectors_match_their_text(env, document_id)
    assert env.admitted("marker99") and env.admitted("marker3") == []
    assert find_inconsistencies(env.db, active(env.db)) == []


def test_identical_chunks_share_a_vector_but_keep_their_own_positions(env):
    repeated = paragraph(1)
    lines = [repeated, paragraph(2), repeated, paragraph(3)]
    write_lines(env, "dup.txt", lines)
    first = process_changed(env)
    assert first.count(repeated) == 1  # a text is embedded once, however often it occurs
    document_id = env.documents()["dup.txt"]["id"]

    lines[1] = paragraph(50)
    lines.insert(0, paragraph(51))  # every later chunk moves one position down
    write_lines(env, "dup.txt", lines)
    assert sorted(process_changed(env)) == sorted([lines[0], lines[2]])
    rows = env.rows(document_id)
    assert [r["text"] for r in rows] == lines
    assert [r["locator"] for r in rows] == [f"line_index={i}" for i in range(1, 6)]  # new positions
    assert rows[1]["vector"] == rows[3]["vector"]  # the two copies of the repeated text
    assert_vectors_match_their_text(env, document_id)


def test_pipeline_reprocess_of_an_unchanged_file_embeds_nothing(env, monkeypatch):
    write_lines(env, "a.txt", [paragraph(i) for i in range(4)])
    process_changed(env)
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", processing.EXTRACTOR_VERSIONS["text"] + 1)
    assert queue_outdated(env.db) == 1
    env.embedder.embedded.clear()
    env.process()
    assert env.embedder.embedded == []
    row = env.documents()["a.txt"]
    assert row["indexed_pipeline"] == processing.pipeline_version(".txt")
    assert_vectors_match_their_text(env, row["id"])


def test_a_renamed_file_reuses_its_chunks_and_embeds_the_new_name(env, monkeypatch):
    write_lines(env, "old name.txt", [paragraph(1), paragraph(2)])
    process_changed(env)
    (env.root / "old name.txt").rename(env.root / "new name.txt")
    env.scan()  # a move: same document, its filename row is now stale
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", processing.EXTRACTOR_VERSIONS["text"] + 1)
    queue_outdated(env.db)
    env.embedder.embedded.clear()
    env.process()
    assert env.embedder.embedded == ["new name txt"]  # the filename text (schema.filename_text)


def test_no_reuse_across_models_or_when_the_model_is_unknown(env):
    write_lines(env, "a.txt", [paragraph(1)])
    process_changed(env)
    document = env.documents()["a.txt"]
    store = active(env.db)
    source = ReuseSource(store, document["indexed_chunk_version"], document["indexed_filename_version"])
    assert env.service()._reusable(source, document["id"])[0]  # same model: reusable

    other = env.service("model-B")
    assert other._reusable(source, document["id"]) == ({}, None)  # index model differs
    unknown = env.service()
    unknown._embedder = type("NoModel", (), {"embed_chunks": None})()
    assert unknown._reusable(source, document["id"]) == ({}, None)  # embedder model unknown
    store_without_model = open_store(index_registry.index_in_state(env.db, "active"))  # type: ignore[arg-type]
    store_without_model.model_id = None  # type: ignore[misc]
    assert env.service()._reusable(ReuseSource(store_without_model, document["indexed_chunk_version"],
                                               document["indexed_filename_version"]), document["id"]) == ({}, None)


def test_invalid_or_unreadable_stored_vectors_are_never_reused(env, monkeypatch):
    lines = [paragraph(1), paragraph(2)]
    write_lines(env, "a.txt", lines)
    process_changed(env)
    store = active(env.db)
    monkeypatch.setattr(type(store), "chunk_embeddings", lambda self, d, v: {lines[0]: [0.0] * 5,
                                                                             lines[1]: [float("nan")] * 384})
    lines.append(paragraph(3))
    write_lines(env, "a.txt", lines)
    assert sorted(process_changed(env)) == sorted(lines)  # wrong length and NaN: embedded again

    def unreadable(self, document_id, version):
        raise VectorStoreUnavailable("disk error")

    monkeypatch.setattr(type(store), "chunk_embeddings", unreadable)
    lines.append(paragraph(4))
    write_lines(env, "a.txt", lines)
    assert sorted(process_changed(env)) == sorted(lines + ["a txt"])  # goes on, embedding everything
    assert env.documents()["a.txt"]["content_state"] == "content_indexed"


def test_a_rebuild_never_reuses_vectors_from_the_old_index_only_from_its_own_earlier_build(env, monkeypatch):
    lines = [paragraph(i) for i in range(4)]
    write_lines(env, "a.txt", lines)
    process_changed(env)
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    service = env.service("model-B")
    start_rebuild(env.db)
    build_step(env.db, service)
    assert len(env.embedder.embedded) == 4 + 1  # the old index holds model A vectors: nothing reused

    lines[2] = paragraph(77)
    write_lines(env, "a.txt", lines)
    env.scan()  # changed during the build: rebuilt before the switch
    env.embedder.embedded.clear()
    build_step(env.db, service)
    assert env.embedder.embedded == [lines[2]]  # the rest comes from its earlier build in the new index
    switch_to_build(env.db)
    assert active(env.db).model_id == "model-B"
    assert_vectors_match_their_text(env, env.documents()["a.txt"]["id"])
