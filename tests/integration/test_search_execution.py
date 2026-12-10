"""S6 end to end on a real index: topical retrieval, lanes, admission, quotes, current content, groups,
labels, metadata and recent modes, clarification, broader search and degradation
(QUERY_ARCHITECTURE §11-§19; IMPLEMENTATION_PLAN invariants 5-10)."""
from datetime import datetime

import pytest

from syami.application.search import execution
from syami.application.search.planning import planner as planner_module
from syami.application.search.ranking import ALTERNATIVE_MARGIN
from syami.application.index_registry import active_store
from syami.application.indexing import index_directory
from syami.domain.search import (
    EvidenceType,
    IdentityTier,
    ResponseState,
    ResultGroup,
    RetrievalChannel,
    Satisfaction,
)
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.vector.errors import ChannelUnavailable, VectorStoreUnavailable
from tests.search_env import BagOfWordsEmbedder, SearchEnv


def at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 12, 0).astimezone()


def build(root_dir) -> SearchEnv:
    env = SearchEnv(root_dir / "files", root_dir / "syami.db")
    env.write("Docs/kalman_notes.txt", "kalman filters estimate hidden state with noisy measurements",
              created=at(2026, 11, 25), modified=at(2026, 12, 1))
    env.write("Docs/kalman_slides.md", "kalman filter tutorial slides prediction update",
              created=at(2026, 11, 10), modified=at(2026, 11, 26))
    env.write("Archive/raft.txt", "raft consensus elects a leader among servers", created=at(2026, 10, 1))
    env.write("Docs/zero_shot.txt", "zero-shot learning transfers knowledge to unseen classes", created=at(2026, 9, 1))
    env.write("Docs/shot_words.txt", "learning with zero examples is called shot learning", created=at(2026, 9, 2))
    env.write("Docs/zero_shot_survey.md", "a survey of zero-shot learning methods", created=at(2026, 9, 3))
    env.write("Archive/diagram.svg", b"\x89PNG not really an image", created=at(2026, 8, 1))
    env.write("Big/budget_report.txt", "budget figures for the quarter " * 3000, created=at(2026, 7, 1))
    env.write("Docs/CS601_A1.txt", "assignment one about kalman gains", created=at(2026, 6, 1))
    env.index()
    return env


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    """Read-only tests share one index."""
    return build(tmp_path_factory.mktemp("search"))


@pytest.fixture
def env(tmp_path):
    """Tests that change files or rows get their own index."""
    return build(tmp_path)


def sqlite_rows(env, response):
    connection = get_connection(env.db)
    try:
        return {r.document_id: dict(connection.execute("SELECT * FROM documents WHERE id = ?", (r.document_id,)).fetchone())
                for r in response.results}
    finally:
        connection.close()


# --- topical retrieval and ranking ---------------------------------------------------------------------

def test_topical_search_ranks_word_and_meaning_matches_and_shows_their_evidence(shared):
    response = shared.search("kalman filters")
    assert response.state is ResponseState.RESULTS and response.sort_basis == "relevance"
    top = response.results[0]
    assert shared.names(response)[0] == "Docs/kalman_notes.txt"
    kinds = {e.evidence_type for e in top.evidence}
    assert {EvidenceType.CONTENT_LEXICAL, EvidenceType.CONTENT_SEMANTIC, EvidenceType.TITLE_LEXICAL} <= kinds
    assert top.passages and "kalman" in top.passages[0].text
    assert set(top.channel_ranks) >= {"content_bm25", "content_vector", "title_bm25", "title_vector"}
    assert 0.0 < top.topical_score <= 1.0 and top.document and top.document.content_state == "content_indexed"
    assert response.degraded == () and response.broader_search_available is None


def test_results_are_deterministic(shared):  # invariant 9
    first, second = shared.search("kalman filter prediction"), shared.search("kalman filter prediction")
    assert [(r.document_id, r.final_score, r.group, r.channel_ranks) for r in first.results] == \
           [(r.document_id, r.final_score, r.group, r.channel_ranks) for r in second.results]


def test_an_identifier_in_a_topical_query_puts_its_file_first(shared):
    response = shared.search("CS601_A1 kalman")
    assert shared.names(response)[0] == "Docs/CS601_A1.txt"
    assert response.results[0].identity_tier is IdentityTier.IDENTIFIER
    assert response.results[0].evidence[0].evidence_type is EvidenceType.IDENTITY


def test_a_file_without_content_is_found_by_name_and_labelled(shared):
    # Unsupported files have no LanceDB filename row (processing writes none), so they are found by
    # exact name and by metadata only; see the S6 limitations in results.md.
    response = shared.search("diagram.svg")
    [result] = response.results
    assert result.document and result.document.content_state == "unsupported" and not result.passages


# --- hard constraints, eligibility and admission (invariants 5, 6) --------------------------------------

@pytest.mark.parametrize("query, check", [
    ("only txt about kalman", lambda row: row["extension"] == ".txt"),
    ("type:md kalman", lambda row: row["extension"] == ".md"),
    ("size:>10KB budget", lambda row: row["size"] > 10 * 1024),
    ("modified:2026-11 kalman", lambda row: at(2026, 11, 1).timestamp() - 43200 <= row["modified_at"]
     < at(2026, 12, 1).timestamp() - 43200),
    ("folder:Archive kalman", lambda row: "/archive/" in row["path_key"]),
    ("name:slides kalman", lambda row: "slides" in row["filename_key"]),
])
def test_hard_constraints_hold_for_every_result_on_sqlite_values(shared, query, check):
    for broader in (False, True):
        response = shared.search(query, broader=broader)
        for row in sqlite_rows(shared, response).values():
            assert check(row), (query, row["path"])
        assert all(label.status is Satisfaction.SATISFIED for r in response.results for label in r.constraints
                   if label.enforcement == "hard")
    assert shared.search(query).results


def test_a_stale_lancedb_copy_can_never_violate_a_hard_constraint(env):
    # SQLite now says the file is a PDF; LanceDB's copied column still says .txt (D-049).
    env.sql("UPDATE documents SET extension = '.pdf' WHERE id = ?", env.ids["Docs/kalman_notes.txt"])
    assert "Docs/kalman_notes.txt" not in env.names(env.search("only txt about kalman"))


def test_metadata_is_hydrated_from_sqlite(shared):
    response = shared.search("kalman filters")
    rows = sqlite_rows(shared, response)
    for result in response.results:
        row = rows[result.document_id]
        assert result.document and (result.document.path, result.document.size, result.document.modified_at) == \
               (row["display_path"], row["size"], row["modified_at"])


# --- strict-preferred constraints: lanes, sections, alternative group (invariant 7) ---------------------

def test_preferred_results_come_first_and_every_other_result_is_labelled(shared):
    response = shared.search("markdown about kalman")
    groups = [r.group for r in response.results]
    preferred = [r for r in response.results if all(l.status is Satisfaction.SATISFIED for l in r.constraints)]
    assert preferred and list(response.results[:len(preferred)]) == preferred
    assert all(r.document and r.document.extension == ".md" for r in preferred)
    alternatives = [r for r in response.results if r.group is ResultGroup.ALTERNATIVE]
    assert len(alternatives) <= 2
    best_preferred = max(r.topical_score for r in preferred)
    for result in alternatives:
        assert result.topical_score > best_preferred + ALTERNATIVE_MARGIN and result.alternative_reason
    for result in response.results[len(preferred):]:
        assert any(l.status is Satisfaction.NOT_SATISFIED and l.enforcement == "strict_preferred" for l in result.constraints)
    # Sections: preferred, then alternatives, then the rest.
    first_other = next((i for i, r in enumerate(response.results[len(preferred):], len(preferred))
                        if r.group is ResultGroup.PRIMARY), len(groups))
    assert all(g is ResultGroup.PRIMARY for g in groups[first_other:])


def test_the_strict_lane_surfaces_preferred_files_the_relaxed_lane_budget_misses(shared, monkeypatch):
    for name in ("CONTENT_BUDGET", "CONTENT_BUDGET_EXPANDED", "FILENAME_BUDGET"):
        monkeypatch.setattr(execution, name, 1)
    query = "kalman filter tutorial slides prediction text file"  # best match is the .md; .txt is preferred
    names = shared.names(shared.search(query))
    assert names[0] == "Docs/kalman_notes.txt" and "Docs/kalman_slides.md" in names


# --- quoted phrases and current content (§14.5, §14.6, invariant 8) --------------------------------------

def test_quoted_phrases_must_occur_in_the_current_text(shared):
    response = shared.search('"zero-shot learning"')
    assert sorted(shared.names(response)) == ["Docs/zero_shot.txt", "Docs/zero_shot_survey.md"]  # never shot_words
    assert all(any(e.evidence_type is EvidenceType.QUOTE_MATCH for e in r.evidence) for r in response.results)
    assert shared.search('"zero-shot learning" "unseen classes"').results[0].document_id == shared.ids["Docs/zero_shot.txt"]
    assert len(shared.search('"zero-shot learning" "unseen classes"').results) == 1


def test_quote_verification_checks_candidates_the_phrase_index_did_not_list(shared, monkeypatch):
    monkeypatch.setattr(execution, "PHRASE_BUDGET", 1)
    assert sorted(shared.names(shared.search('"zero-shot learning"'))) == ["Docs/zero_shot.txt", "Docs/zero_shot_survey.md"]


def test_changed_content_is_never_a_normal_result_and_appears_only_in_broader_search(env):
    env.write("Docs/kalman_notes.txt", "entirely different text about gardening")
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))  # changed, not reprocessed
    normal = env.search('"noisy measurements"')
    assert normal.state is ResponseState.NO_RESULTS and normal.broader_search_available == ()
    for result in env.search("noisy measurements").results:
        assert all("noisy" not in p.text for p in result.passages)
    broader = env.search('"noisy measurements"', broader=True)
    [stale] = broader.results
    assert stale.group is ResultGroup.STALE_CONTENT and stale.document_id == env.ids["Docs/kalman_notes.txt"]
    assert stale.document and stale.document.content_state == "stale_content" and "noisy" in stale.passages[0].text


# --- folders, names, metadata-only and recent modes ------------------------------------------------------

def test_a_named_folder_is_preferred_and_an_unknown_folder_is_a_question(shared):
    response = shared.search("kalman in the Docs folder")
    docs = [r for r in response.results if r.document and "/docs/" in r.document.path.replace("\\", "/").lower()]
    assert list(response.results[:len(docs)]) == docs
    unknown = shared.search("kalman in the Missing folder")
    assert unknown.state is ResponseState.CLARIFICATION_REQUIRED and unknown.results == ()
    assert unknown.clarification and unknown.clarification.questions[0].reason == "unknown_folder"


def test_metadata_only_queries_list_matching_files_in_the_stated_order(shared):
    markdown = shared.search("markdown files")
    assert sorted(shared.names(markdown)) == ["Docs/kalman_slides.md", "Docs/zero_shot_survey.md"]
    assert markdown.sort_basis == "created_desc" and shared.names(markdown)[0] == "Docs/kalman_slides.md"  # D-032
    week = shared.search("files modified last week")
    assert shared.names(week) == ["Docs/kalman_slides.md"] and week.sort_basis == "modified_desc"  # D-029
    assert week.results[0].date_basis == "modified"
    largest = shared.search("txt files largest first")
    assert shared.names(largest)[0] == "Big/budget_report.txt" and largest.sort_basis == "size_desc"
    assert all(r.document and r.document.extension == ".txt" for r in largest.results)
    large = shared.search("large files")
    sizes = [r.document.size for r in large.results if r.document]
    assert sizes == sorted(sizes, reverse=True) and len(sizes) == len(shared.ids)
    assert all(l.status is Satisfaction.UNKNOWN for r in large.results for l in r.constraints)


def test_recent_files_always_asks_which_date_and_the_answer_lists_by_that_date(shared):
    question = shared.search("recent files")
    assert question.state is ResponseState.CLARIFICATION_REQUIRED and question.results == ()
    [asked] = question.clarification.questions
    assert asked.reason == "recent_files" and [o.answer for o in asked.options] == [{0: "created"}, {0: "modified"}]
    answered = shared.search("recent files", answers={0: "modified"})
    assert answered.sort_basis == "modified_desc"
    modified = [r.document.modified_at for r in answered.results if r.document]
    assert modified == sorted(modified, reverse=True)


# --- clarification (D-009) -------------------------------------------------------------------------------

def test_an_unfielded_date_is_asked_only_when_the_readings_change_the_top_10(shared):
    response = shared.search("files from last week")  # created: kalman_notes; modified: kalman_slides
    assert response.state is ResponseState.CLARIFICATION_REQUIRED and response.results == ()
    [asked] = response.clarification.questions
    assert asked.reason == "date_field" and {o.label for o in asked.options} >= {"when the file was last modified"}
    answered = shared.search("files from last week", answers=asked.options[1].answer)
    assert answered.state is ResponseState.RESULTS and shared.names(answered) == ["Docs/kalman_slides.md"]


def test_no_question_when_the_readings_give_the_same_top_10(shared):
    response = shared.search("kalman notes from last week")  # both date readings give the same top 10
    assert response.state is ResponseState.RESULTS and response.clarification is None


def test_at_most_two_alternative_readings_are_run(shared, monkeypatch):
    calls = []
    original = execution.SearchCoordinator._run

    def counting(self, plan, connection, relaxed=frozenset(), broader=False):
        calls.append(plan)
        return original(self, plan, connection, relaxed, broader)

    monkeypatch.setattr(execution.SearchCoordinator, "_run", counting)
    plan = shared.search("latest kalman 2024 notes from last week").plan
    assert len(plan.ambiguities) == 3 and len(calls) == 3  # the default and two alternatives
    calls.clear()
    plan = shared.search("pdf word text 2024 survey").plan  # format words in the topic are not compared
    assert len(plan.ambiguities) == 4 and len(calls) == 2  # the default and the year reading


# --- no results and broader search (§16.3) ---------------------------------------------------------------

def test_no_results_offers_a_broader_search_listing_soft_then_preferred_constraints(shared):
    response = shared.search("pdf files in the Archive folder modified:2001")
    assert response.state is ResponseState.NO_RESULTS
    assert [(c.field, c.enforcement) for c in response.broader_search_available] == \
           [("type", "strict_preferred"), ("folder", "strict_preferred")]
    soft_first = shared.search("maybe a pdf in the Docs folder, modified:2001")
    assert [c.enforcement for c in soft_first.broader_search_available][0] == "soft"
    assert shared.search("pdf files in the Archive folder modified:2001", broader=True).results == ()  # hard stays


def test_broader_search_relaxes_preferences_in_order_and_labels_each_result(shared):
    query = "pdf files modified in 2001"  # no PDF, nothing from 2001: no normal results
    assert shared.search(query).state is ResponseState.NO_RESULTS
    response = shared.search(query, broader=True)
    assert len(response.results) == len(shared.ids) and response.broader_search_available is None
    for result in response.results:
        assert result.group is ResultGroup.BROADER
        assert {l.field for l in result.relaxed} == {"type", "modified"}
        assert all(l.status is Satisfaction.NOT_SATISFIED for l in result.relaxed)


# --- degradation (§19, invariant 10) ---------------------------------------------------------------------

def test_an_embedding_failure_skips_only_the_vector_channels(shared):
    response = shared.coordinator(embedder=BagOfWordsEmbedder(fail=RuntimeError("model missing"))).search("kalman filters")
    assert [d.component for d in response.degraded] == ["embedding"]
    assert shared.names(response)[0] == "Docs/kalman_notes.txt"
    assert all(not ({"content_vector", "title_vector"} & set(r.channel_ranks)) for r in response.results)


class FailingStore:
    def __init__(self, store, failing):
        self._store, self._failing = store, failing
        self.model_id = store.model_id

    def __getattr__(self, name):
        if name in self._failing:
            def fail(*args, **kwargs):
                raise ChannelUnavailable("injected")
            return fail
        return getattr(self._store, name)


def test_a_failed_channel_is_labelled_and_leaves_the_fusion_denominator(shared):
    store = FailingStore(active_store(shared.db), {"search_chunks_vector"})
    response = shared.coordinator(store=store).search("kalman filters")
    assert [d.component for d in response.degraded] == ["content_vector"]
    assert response.results and all("content_vector" not in r.channel_ranks for r in response.results)
    top = response.results[0]
    if all(rank == 1 for rank in top.channel_ranks.values()) and len(top.channel_ranks) == 3:
        assert top.topical_score == pytest.approx(1.0)


def test_every_lancedb_channel_failing_is_degraded_not_empty(shared):
    failing = {"search_chunks_vector", "search_chunks_lexical", "search_filenames_vector", "search_filenames_lexical"}
    response = shared.coordinator(store=FailingStore(active_store(shared.db), failing)).search("CS601_A1 kalman")
    assert len(response.degraded) == 4
    assert shared.names(response) == ["Docs/CS601_A1.txt"]  # the SQLite identity channel still ran


def test_without_lancedb_only_sqlite_retrieval_runs_and_quotes_cannot_be_shown(shared):
    response = shared.coordinator(store=None).search("CS601_A1 kalman")
    assert [d.component for d in response.degraded] == ["lancedb"] and shared.names(response) == ["Docs/CS601_A1.txt"]
    quoted = shared.coordinator(store=None).search('CS601_A1 "kalman gains"')
    assert quoted.results == () and [d.component for d in quoted.degraded] == ["lancedb", "quote_verification"]
    assert shared.coordinator(store=None).search("markdown files").results  # metadata-only needs no LanceDB


def test_an_unreadable_index_during_quote_verification_shows_nothing_unverified(shared):
    store = FailingStore(active_store(shared.db), {"search_chunks_phrase"})
    response = shared.coordinator(store=store).search('"zero-shot learning"')
    assert response.results == () and "quote_verification" in [d.component for d in response.degraded]


def test_a_vector_model_mismatch_is_labelled(shared):
    other = BagOfWordsEmbedder()
    other.model_id = "another-model"  # type: ignore[misc]
    response = shared.coordinator(embedder=other).search("kalman filters")
    assert [d.component for d in response.degraded] == ["embedding"] and response.results


def test_a_planning_failure_is_labelled_and_searches_the_whole_query(shared, monkeypatch):
    def broken(self):
        raise RuntimeError("bug")

    monkeypatch.setattr(planner_module._Planning, "types", broken)
    response = shared.search("only txt about kalman")
    assert response.plan.degraded and [d.component for d in response.degraded] == ["planning"]
    assert response.results and response.interpretation == ()


def test_store_errors_other_than_failures_propagate(shared):
    class Broken(FailingStore):
        def search_chunks_lexical(self, *args, **kwargs):
            raise KeyError("a bug, not a channel failure")

    with pytest.raises(KeyError):
        shared.coordinator(store=Broken(active_store(shared.db), set())).search("kalman filters")


def test_a_rebuild_without_an_active_index_is_labelled(shared, monkeypatch):
    # No active index (a first rebuild in progress): searches read through reader_store (G1.2), which finds none.
    shared.sql("UPDATE vector_indexes SET state = 'building' WHERE state = 'active'")
    try:
        response = shared.search("kalman filters")
    finally:
        shared.sql("UPDATE vector_indexes SET state = 'active' WHERE state = 'building'")
    assert [d.component for d in response.degraded] == ["lancedb"]


def test_labels_and_warnings(shared):
    response = shared.search("only txt about kalman size:huge")
    assert [(c.field, c.enforcement, c.span) for c in response.interpretation] == [("type", "hard", "txt")]
    assert any("malformed operator" in w for w in response.warnings)
    assert shared.search("...").state is ResponseState.NO_RESULTS


def test_lancedb_unavailable_store_errors_are_isolated_per_channel(shared):
    class Unavailable(FailingStore):
        def search_filenames_lexical(self, *args, **kwargs):
            raise VectorStoreUnavailable("table cannot be opened")

    response = shared.coordinator(store=Unavailable(active_store(shared.db), set())).search("kalman filters")
    assert [d.component for d in response.degraded] == [RetrievalChannel.TITLE_BM25.value] and response.results


# --- the acceptance checker (eval/syami_eval/s6_acceptance.py) on this corpus ---------------------------

ACCEPTANCE_QUERIES = [
    "kalman filters", "markdown about kalman", "only txt about kalman", "kalman in the Docs folder",
    "folder:Archive kalman", "name:slides kalman", '"zero-shot learning"', "size:>10KB budget",
    "markdown files", "files modified last week", "txt files largest first", "large files",
    "kalman filter tutorial slides prediction text file", "CS601_A1 kalman", "pdf files modified in 2001",
    "maybe a markdown file about zero-shot learning", "modified:2026-11 kalman", "diagram.svg",
]


def test_invariants_5_to_9_hold_on_every_response(env):
    from syami_eval.s6_acceptance import same_results, violations

    env.write("Docs/kalman_notes.txt", "entirely different text about gardening")
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))  # one stale file
    store = active_store(env.db)
    connection = get_connection(env.db)
    try:
        for query in ACCEPTANCE_QUERIES + ['"noisy measurements"', "noisy measurements"]:
            for broader in (False, True):
                response = env.search(query, broader=broader)
                assert violations(response, connection, store) == [], (query, broader)
                assert same_results(response, env.search(query, broader=broader)), query
    finally:
        connection.close()


def test_the_acceptance_checker_detects_violations(shared):
    from dataclasses import replace

    from syami_eval.s6_acceptance import violations

    response = shared.search("only txt about kalman")
    connection = get_connection(shared.db)
    try:
        store = active_store(shared.db)
        md = shared.search("type:md kalman").results[0]
        broken = replace(response, results=(md, *response.results))  # a .md result under "only txt"
        assert any("violates hard type" in p for p in violations(broken, connection, store))
        wrong = response.results[0]
        moved = replace(response, results=(replace(wrong, document=replace(wrong.document, size=1)),))
        assert any("differs from SQLite" in p for p in violations(moved, connection, store))
    finally:
        connection.close()
