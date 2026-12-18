"""Offline model loading (D-057; invariant 11, D-023 "a no-network test").

Every socket call is blocked and recorded: a network attempt fails the test instead of passing
unnoticed. Tests that need the real model skip when it is not installed locally.
"""
import socket

import pytest
import sentence_transformers

from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.lifecycle import UNAVAILABLE_RETRY_SECONDS
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.application.search.execution import SearchCoordinator
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.embedding import __main__ as setup_cli
from syami.infrastructure.embedding.embedder import (
    DOWNLOAD_COMMAND,
    EmbeddingModelUnavailable,
    SentenceTransformerEmbedder,
    download_model,
)


class NetworkAttempted(BaseException):
    """Raised on any socket use. A BaseException, so no library retry loop (which catches OSError
    and backs off) can swallow it: a network attempt fails the test at once."""


@pytest.fixture
def no_network(monkeypatch):
    attempts: list[str] = []

    def refuse(name):
        def blocked(*args, **kwargs):
            attempts.append(name)
            raise NetworkAttempted(f"network access attempted ({name})")
        return blocked

    monkeypatch.setattr(socket.socket, "connect", refuse("connect"))
    monkeypatch.setattr(socket.socket, "connect_ex", refuse("connect_ex"))
    monkeypatch.setattr(socket, "create_connection", refuse("create_connection"))
    monkeypatch.setattr(socket, "getaddrinfo", refuse("getaddrinfo"))
    return attempts


@pytest.fixture
def installed_model(no_network):
    embedder = SentenceTransformerEmbedder()
    try:
        embedder.embed_text("warm up")
    except EmbeddingModelUnavailable:
        pytest.skip("the embedding model is not installed locally")
    return embedder


def test_loading_is_local_only_by_default_and_download_is_the_verified_install(monkeypatch):
    calls, installs = [], []

    class Recorder:
        def __init__(self, name, **kwargs):
            calls.append((name, kwargs))

    monkeypatch.setattr(sentence_transformers, "SentenceTransformer", Recorder)
    monkeypatch.setattr("syami.infrastructure.embedding.embedder._store_location", lambda _name: None)
    import syami.application.models.installer as installer

    monkeypatch.setattr(installer, "run_install", lambda manager, plan: installs.append(plan.pack))
    SentenceTransformerEmbedder()._get_model()
    download_model()
    assert calls == [("all-MiniLM-L6-v2", {"local_files_only": True})]  # D-134: never the hub's own download
    assert installs == ["search"]


def test_an_installed_model_loads_and_embeds_with_the_network_blocked(installed_model, no_network):
    assert len(installed_model.embed_query("kalman filters")) == 384
    assert no_network == []


def test_a_missing_model_is_a_clear_actionable_error_and_never_a_download(tmp_path, no_network):
    embedder = SentenceTransformerEmbedder(cache_folder=tmp_path / "empty-cache")
    with pytest.raises(EmbeddingModelUnavailable) as raised:
        embedder.embed_text("anything")
    assert isinstance(raised.value, OSError)
    assert DOWNLOAD_COMMAND in str(raised.value) and "all-MiniLM-L6-v2" in str(raised.value)
    assert no_network == []


def test_indexing_with_a_missing_model_records_the_reason_and_uses_no_attempt(tmp_path, no_network):
    root = tmp_path / "files"
    root.mkdir()
    (root / "notes.txt").write_text("kalman filters estimate hidden state", encoding="utf-8")
    db = tmp_path / "syami.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    embedder = SentenceTransformerEmbedder(cache_folder=tmp_path / "empty-cache")
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db)
    stats = DocumentProcessingWorker(processing_service=service, db_path=db).run(batch_size=10)
    connection = get_connection(db)
    try:
        row = connection.execute("SELECT * FROM documents").fetchone()
    finally:
        connection.close()
    assert stats["failed"] == 1 and row["attempt_count"] == 0  # the file is not at fault
    assert row["content_state_reason"] == "embedding_model_unavailable"
    assert DOWNLOAD_COMMAND in row["processing_error"]
    assert row["next_attempt_at"] - row["processed_at"] == pytest.approx(UNAVAILABLE_RETRY_SECONDS)
    assert no_network == []


def test_indexing_and_search_end_to_end_make_no_network_connection(tmp_path, installed_model, no_network):
    root = tmp_path / "files"
    root.mkdir()
    (root / "kalman.txt").write_text("kalman filters estimate hidden state from noisy measurements", encoding="utf-8")
    (root / "raft.md").write_text("raft consensus elects a leader", encoding="utf-8")
    db = tmp_path / "syami.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    DocumentProcessingWorker(processing_service=DocumentProcessingService(db_path=db), db_path=db).run(batch_size=10)
    response = SearchCoordinator(db).search("how do kalman filters work")
    assert response.results and response.results[0].document and response.results[0].document.filename == "kalman.txt"
    assert response.degraded == ()
    assert no_network == []


def test_the_setup_check_reports_a_missing_model_without_network(capsys, no_network):
    assert setup_cli.main(["--check", "--model", "syami-test-model-that-does-not-exist"]) == 1
    assert DOWNLOAD_COMMAND in capsys.readouterr().err
    assert no_network == []
