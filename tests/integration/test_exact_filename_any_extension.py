"""Exact filenames with any extension (D-122): a query that is an indexed file's exact name finds it first, even when
the extension is outside the planner's vocabulary (`.psd`, `.dmg`, ...). Exactness comes from the index, never from a
dot alone; known extensions, file-type words and `name:` behave as before; no file is listed twice."""
import pytest

from syami.application.search.planning import QueryPlanner
from syami.domain.query_plan import IdentityKind
from syami.domain.search import IdentityTier, ResponseState
from tests.search_env import REFERENCE, SearchEnv

EXTENSIONS = ["psd", "ai", "dmg", "sketch", "fig", "blend", "dwg", "apk", "db", "bak"]


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("anyext")
    environment = SearchEnv(root / "files", root / "syami.db")
    for extension in EXTENSIONS:
        environment.write(f"Assets/quarterly review deck v2.{extension}", b"\x00\x01 opaque " + extension.encode())
    environment.write("Assets/logo.psd", b"\x00 opaque")
    environment.write("Assets/brand logo final.psd", b"\x00 opaque")
    environment.write("Notes/brand logo final.txt", "notes on the brand logo final colours and typography choices")
    environment.write("Notes/release notes.txt", "version 2.5 release notes: the node.js tutorial was rewritten")
    environment.write("Notes/budget.xlsx.txt", "a text file whose name contains a known extension")
    environment.index()
    return environment


def _filename_probes(env, query):
    lookup = env.coordinator()._indexed_filename
    plan = QueryPlanner(REFERENCE).plan(query, indexed_filename=lookup)
    return [p.raw for p in plan.identity_probes if p.kind is IdentityKind.FILENAME]


@pytest.mark.parametrize("extension", EXTENSIONS)
def test_an_exact_filename_with_any_extension_is_found_first_and_once(env, extension):
    name = f"quarterly review deck v2.{extension}"
    for query in (name, name.upper(), f'"{name}"'):
        response = env.search(query)
        names = env.names(response)
        assert names[0] == f"Assets/{name}", query
        assert response.results[0].identity_tier is IdentityTier.EXACT_FILENAME, query
        assert len(names) == len(set(names)), query  # every route that found it, one result


@pytest.mark.parametrize("extension", EXTENSIONS)
def test_name_operator_still_finds_them(env, extension):
    assert f"Assets/quarterly review deck v2.{extension}" in env.names(env.search("name:review"))


def test_a_filename_word_inside_a_longer_query_counts_only_when_indexed(env):
    assert _filename_probes(env, "logo.psd mockup for the client") == ["logo.psd"]
    assert env.names(env.search("logo.psd mockup for the client"))[0] == "Assets/logo.psd"
    assert _filename_probes(env, "missing.psd mockup for the client") == []


@pytest.mark.parametrize("query", ["version 2.5 release notes", "node.js tutorial", "e.g. the release notes",
                                   "notes v1.2.3", "budget review deck"])
def test_dots_that_are_not_indexed_filenames_change_nothing(env, query):
    lookup = env.coordinator()._indexed_filename
    with_lookup = QueryPlanner(REFERENCE).plan(query, indexed_filename=lookup)
    without = QueryPlanner(REFERENCE).plan(query)
    assert with_lookup == without  # ("node.js" was already a known-extension filename probe; it stays one)


def test_no_matching_indexed_filename_is_read_as_before(env):
    for query in ("quarterly review deck v3.psd", "holiday photos.dmg", "unknown thing.xyz"):
        lookup = env.coordinator()._indexed_filename
        assert QueryPlanner(REFERENCE).plan(query, indexed_filename=lookup) == QueryPlanner(REFERENCE).plan(query)
    assert env.search("quarterly review deck v3.psd").results[0].identity_tier is not IdentityTier.EXACT_FILENAME


@pytest.mark.parametrize("query", ["budget.xlsx", "report.pdf", "pdf files", "type:pdf report", "xlsx from 2024",
                                   "name:review", '"budget.xlsx"'])
def test_known_extensions_and_file_type_queries_are_unchanged(env, query):
    lookup = env.coordinator()._indexed_filename
    assert QueryPlanner(REFERENCE).plan(query, indexed_filename=lookup) == QueryPlanner(REFERENCE).plan(query)


def test_exact_name_prefers_the_named_file_and_content_queries_prefer_the_read_one(env):
    # Same name, different extensions: the exact filename names one; a content query prefers the read file.
    assert env.names(env.search("brand logo final.psd"))[0] == "Assets/brand logo final.psd"
    assert env.names(env.search("brand logo final.txt"))[0] == "Notes/brand logo final.txt"
    names = env.names(env.search("logo colours and typography"))
    assert names[0] == "Notes/brand logo final.txt"
    if "Assets/brand logo final.psd" in names:
        assert names.index("Notes/brand logo final.txt") < names.index("Assets/brand logo final.psd")


def test_a_failed_lookup_never_makes_a_filename():
    def broken(_text):
        raise OSError("database unavailable")

    plan = QueryPlanner(REFERENCE).plan("quarterly review deck v2.psd", indexed_filename=broken)
    assert plan == QueryPlanner(REFERENCE).plan("quarterly review deck v2.psd")
    assert not plan.degraded


def test_the_response_is_results_not_a_question(env):
    assert env.search("quarterly review deck v2.dmg").state is ResponseState.RESULTS
