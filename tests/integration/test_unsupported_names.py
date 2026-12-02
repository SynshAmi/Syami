"""Finding files by name, including files without an extractor (QUERY_ARCHITECTURE §12, §18.4;
D-036 `name:`; D-056 limitation).

Unsupported files (e.g. `.png`) have a SQLite row but no LanceDB filename row (S4 writes filename
rows only for content-indexed types). Today they are found by exact name and by `name:`; plain
words in a topical query do not reach them. The last test pins that limitation, so a future fix
must update it deliberately.
"""
import pytest

from syami.domain.search import IdentityTier, ResponseState
from tests.search_env import SearchEnv


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("names")
    environment = SearchEnv(root / "files", root / "syami.db")
    environment.write("Archive/network_diagram.png", b"\x89PNG not really an image")
    environment.write("Docs/diagram_notes.txt", "notes about drawing a network diagram")
    environment.write("Docs/budget.txt", "quarterly budget figures")
    environment.index()
    return environment


def test_an_unsupported_file_is_found_by_its_exact_name_and_labelled(env):
    response = env.search("network_diagram.png")
    assert env.names(response) == ["Archive/network_diagram.png"]
    [result] = response.results
    assert result.identity_tier is IdentityTier.EXACT_FILENAME
    assert result.document and result.document.content_state == "unsupported"
    assert env.names(env.search("NETWORK_DIAGRAM.PNG")) == ["Archive/network_diagram.png"]


def test_an_unsupported_file_is_found_by_part_of_its_name_with_name(env):
    assert env.names(env.search("name:network")) == ["Archive/network_diagram.png"]
    assert sorted(env.names(env.search("name:diagram"))) == ["Archive/network_diagram.png", "Docs/diagram_notes.txt"]
    assert env.search("name:nothing").state is ResponseState.NO_RESULTS


def test_a_supported_file_is_found_by_words_of_its_name(env):
    assert env.names(env.search("diagram notes"))[0] == "Docs/diagram_notes.txt"
    assert env.names(env.search("budget"))[0] == "Docs/budget.txt"


def test_plain_words_do_not_yet_reach_unsupported_files(env):
    # D-056 limitation: no LanceDB filename row for unsupported types. Remove when S4 writes them.
    assert "Archive/network_diagram.png" not in env.names(env.search("network diagram"))
