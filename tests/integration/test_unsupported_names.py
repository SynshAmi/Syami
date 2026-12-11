"""Finding files by name, including files without an extractor (QUERY_ARCHITECTURE §12, §18.4;
D-036 `name:`; the D-006 follow-up, D-122).

Unsupported files (e.g. `.svg`) have a SQLite row and, since D-122, a filename row in the index (names.py): their
name, embedded, and no content. They are found by exact name, by `name:`, and by plain words of their name.
"""
import pytest

from syami.domain.search import IdentityTier, ResponseState
from tests.search_env import SearchEnv


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("names")
    environment = SearchEnv(root / "files", root / "syami.db")
    environment.write("Archive/network_diagram.svg", b"\x89PNG not really an image")
    environment.write("Docs/diagram_notes.txt", "notes about drawing a network diagram")
    environment.write("Docs/budget.txt", "quarterly budget figures")
    environment.index()
    return environment


def test_an_unsupported_file_is_found_by_its_exact_name_and_labelled(env):
    response = env.search("network_diagram.svg")
    assert env.names(response) == ["Archive/network_diagram.svg"]
    [result] = response.results
    assert result.identity_tier is IdentityTier.EXACT_FILENAME
    assert result.document and result.document.content_state == "unsupported"
    assert env.names(env.search("NETWORK_DIAGRAM.SVG")) == ["Archive/network_diagram.svg"]


def test_an_unsupported_file_is_found_by_part_of_its_name_with_name(env):
    assert env.names(env.search("name:network")) == ["Archive/network_diagram.svg"]
    assert sorted(env.names(env.search("name:diagram"))) == ["Archive/network_diagram.svg", "Docs/diagram_notes.txt"]
    assert env.search("name:nothing").state is ResponseState.NO_RESULTS


def test_a_supported_file_is_found_by_words_of_its_name(env):
    assert env.names(env.search("diagram notes"))[0] == "Docs/diagram_notes.txt"
    assert env.names(env.search("budget"))[0] == "Docs/budget.txt"


def test_plain_words_reach_unsupported_files_through_their_name(env):
    # D-122 (was the D-056 limitation): the name step gives unsupported files a filename row.
    assert "Archive/network_diagram.svg" in env.names(env.search("network diagram"))


def test_an_unsupported_file_appears_once_when_its_name_matches_several_ways(env):
    for query in ("network_diagram.svg", "network diagram svg", "name:network_diagram"):
        names = env.names(env.search(query))
        assert names.count("Archive/network_diagram.svg") == 1, query
