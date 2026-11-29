"""Shared test fixtures.

Every test runs with SYAMI_HOME pointing at its own temporary directory, so no
test can read or write the real data root (%LOCALAPPDATA%\\Syami) or the
repository's data/ directory (docs/CODING_RULES.md §4.5).
"""
import pytest


@pytest.fixture(autouse=True)
def syami_home(tmp_path, monkeypatch):
    home = tmp_path / "syami_home"
    monkeypatch.setenv("SYAMI_HOME", str(home))
    return home


@pytest.fixture(scope="session")
def embedder():
    """One embedding model per test session (loading it takes several seconds)."""
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

    shared = SentenceTransformerEmbedder()
    shared.embed_text("warm up")
    return shared
