"""Shared test fixtures.

Every test runs with SYAMI_HOME pointing at its own temporary directory, so no
test can read or write the real data root (%LOCALAPPDATA%\\Syami) or the
repository's data/ directory (docs/CODING_RULES.md §4.5).
"""
import syami  # noqa: F401  before numpy: it keeps numpy from starting threads of its own (syami/__init__.py)

import pytest


@pytest.fixture(autouse=True)
def syami_home(tmp_path, monkeypatch):
    home = tmp_path / "syami_home"
    monkeypatch.setenv("SYAMI_HOME", str(home))
    # pytest's temporary folders live under %LOCALAPPDATA%\Temp, a mandatory safety exclusion (D-094):
    # point the application-data variables at this test's own folders, so test folders can be indexed.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "localappdata"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    return home


@pytest.fixture(autouse=True)
def full_speed(monkeypatch):
    """Reading files never waits for whoever uses this computer while the tests run (runtime/pace.py)."""
    from syami.infrastructure.runtime import pace

    monkeypatch.setattr(pace, "now", lambda: pace.Pace("full", "fast", 4, 1.0))


@pytest.fixture(scope="session")
def embedder():
    """One embedding model per test session (loading it takes several seconds)."""
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

    shared = SentenceTransformerEmbedder()
    shared.embed_text("warm up")
    return shared
