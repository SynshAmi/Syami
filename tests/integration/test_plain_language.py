"""What ordinary users read says what Syami does for them, not how it works inside.

Checks the screens a user meets in normal use (/status, search warnings, file details) for implementation terms.
The technical detail stays in Syami's log and in `syami search --json`.
"""
import io

import pytest

from syami.application.session.coordinator import SessionCoordinator, StatusOutcome
from syami.domain.document import NO_TEXT_REASONS
from syami.interface.console import make_console
from syami.interface.render import content_words, degradation_words, render
from tests.search_env import BagOfWordsEmbedder, SearchEnv

TECHNICAL = ("lancedb", "sqlite", "embedding", "vector", "minilm", "qwen", "llama", "write-ahead", "full-text",
             "schema", "hugging face", "sha-256", "worker", "reconcil", "exception", "traceback", "bm25", "fts",
             "table data", "metadata", "lane", "index folder", "database engine", "content_indexed")


def _plain(text: str) -> None:
    lowered = text.lower()
    leaked = [term for term in TECHNICAL if term in lowered]
    assert not leaked, f"technical terms {leaked} in: {text}"


def _rendered(outcome) -> str:
    buffer = io.StringIO()
    render(make_console(file=buffer, width=140, color_system=None), outcome)
    return buffer.getvalue()


@pytest.fixture
def env(tmp_path):
    env = SearchEnv(tmp_path / "files", tmp_path / "data" / "syami.db")
    env.write("notes/kalman.txt", "kalman filters estimate hidden state")
    env.index()
    return env


def test_status_speaks_plainly(env):
    session = SessionCoordinator(env.db, embedder=BagOfWordsEmbedder(), background=False)
    session.start()
    outcome = session.handle(session.route("/status"))
    assert isinstance(outcome, StatusOutcome)
    text = _rendered(outcome)
    _plain(text)
    for label in ("Files", "Searchable", "Progress", "Search by meaning", "Storage", "Free space"):
        assert label in text  # nothing meaningful is hidden: progress, storage and space are all there
    assert "1 by their contents" in text and "all files are ready" in text


@pytest.mark.parametrize("operation", ["publish", "scan", "maintenance", "repair", "index_setup", "images", "backup"])
@pytest.mark.parametrize("reason", ["insufficient_free_space", "operation_exceeds_reserve", "free_space_unknown",
                                    "disk_full"])
def test_pauses_for_space_speak_plainly(operation, reason):
    import time

    from syami.infrastructure.runtime.disk_space import SpaceVerdict
    from syami.interface.render import _pause_text

    text = _pause_text(SpaceVerdict(False, operation, reason, 10**8, 10**10, 64 * 2**20, "C:", time.time()), "C:")
    _plain(text)
    assert "is paused" in text


@pytest.mark.parametrize("component", ["planning", "lancedb", "embedding", "title_vector", "content_vector",
                                       "title_bm25", "content_bm25", "quote_verification", "something_new"])
def test_search_warnings_speak_plainly(component):
    _plain(degradation_words(component))


@pytest.mark.parametrize("state", [None, "content_indexed", "metadata_only", "unsupported", "stale_content"])
@pytest.mark.parametrize("reason", [None, *NO_TEXT_REASONS, "extraction_failed", "source_unavailable", "cloud_only",
                                    "embedding_model_unavailable"])
def test_file_details_speak_plainly(state, reason):
    _plain(content_words(state, reason))


def test_help_keeps_advanced_commands_apart_but_listed():
    import io

    from syami.interface import copy
    from syami.interface.render import render_help

    buffer = io.StringIO()
    render_help(make_console(file=buffer, width=200, color_system=None))
    text = buffer.getvalue()
    everyday, _, advanced = text.partition(copy.HELP_ADVANCED_INTRO)
    assert advanced, "the advanced group is labelled"
    for command in ("/exclusions", "/models", "/llm", "/pause"):
        assert command in advanced and command not in everyday  # still available, shown apart
    for command in ("/status", "/scan", "/undo", "/workspaces", "/folders"):
        assert command in everyday
