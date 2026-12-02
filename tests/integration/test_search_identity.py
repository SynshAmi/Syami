"""S6 slice 1: raw query -> planner -> eligibility -> SQLite identity lookup -> hydrated, ordered results
(QUERY_ARCHITECTURE §12, §14.1, §14.2, §15.4, §18.1; invariants 5, 6, 7, 9, 10)."""
from dataclasses import replace
from datetime import datetime
import os
from pathlib import Path
import sqlite3

import pytest

from syami.application.indexing import index_directory
from syami.application.search.execution import IDENTITY_BUDGET, SearchCoordinator
from syami.application.search.planning import QueryPlanner
from syami.domain.query_plan import IdentityKind, IdentityProbe, Span
from syami.domain.search import IdentityTier, ResponseState, normalize_filename_key
from syami.infrastructure.database.db import get_connection

REFERENCE = datetime(2026, 12, 2, 12, 0).astimezone()
OLD = datetime(2020, 1, 15, 12, 0).astimezone().timestamp()


@pytest.fixture
def corpus(tmp_path):
    root = tmp_path / "files"
    files = {
        "archive": root / "archive" / "Budget.xlsx",
        "reports": root / "reports" / "Budget.xlsx",
        "old_reports": root / "old_reports" / "Budget.xlsx",
        "draft": root / "Annual Budget 2024 Draft.xlsx",
        "endsem_pdf": root / "IAI Endsem.pdf",
        "endsem_txt": root / "iai-endsem.txt",
        "makefile": root / "Makefile.v2",
    }
    for path in files.values():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * 100)
    os.utime(files["archive"], (OLD, OLD))
    db_path = tmp_path / "syami.db"
    index_directory(str(root), db_path=db_path)
    connection = get_connection(db_path)
    try:
        ids = {name: connection.execute("SELECT id FROM documents WHERE display_path = ?", (str(path),)).fetchone()["id"]
               for name, path in files.items()}
    finally:
        connection.close()
    return db_path, files, ids


def search(db_path, query, **kwargs):
    return SearchCoordinator(db_path, QueryPlanner(REFERENCE), **kwargs).search(query)


def found(response):
    return [r.document_id for r in response.results]


def test_a_filename_query_returns_every_file_with_that_name_in_document_id_order(corpus):
    db_path, _, ids = corpus
    response = search(db_path, "Budget.xlsx")
    assert response.state is ResponseState.RESULTS
    assert found(response) == sorted([ids["archive"], ids["reports"], ids["old_reports"]])
    assert {r.identity_tier for r in response.results} == {IdentityTier.EXACT_FILENAME}
    assert [r.channel_ranks["identity"] for r in response.results] == [1, 2, 3]


@pytest.mark.parametrize("query", ['"Annual Budget 2024 Draft.xlsx"', "Annual Budget 2024 Draft.xlsx",
                                   "annual budget 2024 draft.XLSX", "“Annual Budget 2024 Draft.xlsx”"])
def test_quoted_and_unquoted_filenames_match_by_normalised_key(corpus, query):
    db_path, _, ids = corpus
    assert found(search(db_path, query)) == [ids["draft"]]  # H11: the quoted form is identity (D-007)


def test_absolute_paths_match_exactly_whatever_their_case_or_separators(corpus):
    db_path, files, ids = corpus
    for query in (str(files["reports"]), str(files["reports"]).upper(), str(files["reports"]).replace("\\", "/"),
                  f'"{files["reports"]}"'):
        response = search(db_path, query)
        assert found(response) == [ids["reports"]], query
        assert response.results[0].identity_tier is IdentityTier.EXACT_PATH


def test_a_relative_path_matches_whole_trailing_segments_only(corpus):
    db_path, _, ids = corpus
    response = search(db_path, "reports/Budget.xlsx")
    assert found(response) == [ids["reports"]]  # never .../old_reports/Budget.xlsx
    assert response.results[0].identity_tier is IdentityTier.EXACT_PATH
    assert found(search(db_path, "files/reports/Budget.xlsx")) == [ids["reports"]]
    assert search(db_path, "other/Budget.xlsx").state is ResponseState.NO_RESULTS


def test_identifiers_match_a_whole_filename_or_a_stem(corpus):
    db_path, _, ids = corpus
    makefile = search(db_path, "Makefile.v2")
    assert found(makefile) == [ids["makefile"]] and makefile.results[0].identity_tier is IdentityTier.EXACT_FILENAME
    endsem = search(db_path, "IAI_Endsem")
    assert found(endsem) == sorted([ids["endsem_pdf"], ids["endsem_txt"]])
    assert {r.identity_tier for r in endsem.results} == {IdentityTier.IDENTIFIER}


def test_identity_never_matches_a_substring(corpus):
    db_path, _, _ = corpus
    for query in ("Budget.xls", "udget.xlsx", "Annual Budget.xlsx", "IAI.pdf"):
        assert search(db_path, query).state is ResponseState.NO_RESULTS, query


def test_metadata_is_hydrated_from_sqlite_with_the_display_path(corpus):
    db_path, files, ids = corpus
    [result] = search(db_path, "reports/Budget.xlsx").results
    connection = get_connection(db_path)
    try:
        row = connection.execute("SELECT * FROM documents WHERE id = ?", (ids["reports"],)).fetchone()
    finally:
        connection.close()
    document = result.document
    assert document is not None
    assert document.path == str(files["reports"]) == row["display_path"]  # original casing (§18.1)
    assert (document.filename, document.extension, document.size, document.created_at, document.modified_at,
            document.content_hash, document.processing_status, document.content_state,
            document.content_state_reason) == (
        row["filename"], row["extension"], row["size"], row["created_at"], row["modified_at"], row["content_hash"],
        row["processing_status"], row["content_state"], row["content_state_reason"])


def test_a_tombstoned_document_is_never_eligible(corpus):
    db_path, _, ids = corpus
    connection = get_connection(db_path)
    try:
        connection.execute("UPDATE documents SET deleted_at = 1 WHERE id = ?", (ids["reports"],))
        connection.commit()
    finally:
        connection.close()
    assert ids["reports"] not in found(search(db_path, "Budget.xlsx"))
    assert search(db_path, "reports/Budget.xlsx").state is ResponseState.NO_RESULTS


def test_hard_constraints_hold_on_sqlite_values(corpus):  # invariant 6
    db_path, _, ids = corpus
    assert len(found(search(db_path, "type:xlsx Budget.xlsx"))) == 3
    assert search(db_path, "type:pdf Budget.xlsx").state is ResponseState.NO_RESULTS
    assert search(db_path, "size:>1MB Budget.xlsx").state is ResponseState.NO_RESULTS
    assert len(found(search(db_path, "size:<1KB Budget.xlsx"))) == 3
    assert found(search(db_path, "modified:2020-01 Budget.xlsx")) == [ids["archive"]]
    # Inclusive calendar days in the reference zone: the last day counts until its midnight.
    assert found(search(db_path, "modified:2020-01-15 Budget.xlsx")) == [ids["archive"]]
    assert search(db_path, "modified:2020-01-14 Budget.xlsx").state is ResponseState.NO_RESULTS
    assert search(db_path, "modified:2020-01-16 Budget.xlsx").state is ResponseState.NO_RESULTS
    assert ids["archive"] not in found(search(db_path, "modified:2026 Budget.xlsx"))


def test_hard_constraints_apply_before_the_budget(corpus):
    db_path, _, ids = corpus
    # The only matching file has the highest id of the three, so a cap applied first would lose it.
    newest = max(ids["archive"], ids["reports"], ids["old_reports"])
    connection = get_connection(db_path)
    try:
        connection.execute("UPDATE documents SET size = 5000000 WHERE id = ?", (newest,))
        connection.commit()
    finally:
        connection.close()
    assert found(search(db_path, "size:>1MB Budget.xlsx", identity_budget=1)) == [newest]


def test_the_budget_keeps_the_first_results_in_order(corpus):
    db_path, _, ids = corpus
    expected = sorted([ids["archive"], ids["reports"], ids["old_reports"]])
    assert found(search(db_path, "Budget.xlsx", identity_budget=2)) == expected[:2]
    assert IDENTITY_BUDGET == 25


def test_a_document_keeps_its_best_tier_and_tiers_order_results(corpus):
    db_path, _, ids = corpus
    planner = QueryPlanner(REFERENCE)
    plan = planner.plan("Budget.xlsx")
    path_probe = IdentityProbe(IdentityKind.PATH, "reports/Budget.xlsx", "reports/budget.xlsx", Span(0, 1, "B"))
    filename_probe = IdentityProbe(IdentityKind.FILENAME, "Budget.xlsx", normalize_filename_key("Budget.xlsx"),
                                   Span(0, 1, "B"))
    response = SearchCoordinator(db_path, planner).execute(replace(plan, identity_probes=(filename_probe, path_probe)))
    assert found(response)[0] == ids["reports"]  # path tier first, whatever its id
    assert [r.identity_tier for r in response.results] == [IdentityTier.EXACT_PATH, IdentityTier.EXACT_FILENAME,
                                                          IdentityTier.EXACT_FILENAME]
    assert found(response)[1:] == sorted([ids["archive"], ids["old_reports"]])


def test_results_are_deterministic(corpus):  # invariant 9
    db_path, _, _ = corpus
    first, second = search(db_path, "Budget.xlsx"), search(db_path, "Budget.xlsx")
    assert first.results == second.results


def test_no_match_is_a_truthful_no_results_response(corpus):
    db_path, _, _ = corpus
    response = search(db_path, "missing.pdf")
    assert response.state is ResponseState.NO_RESULTS and response.results == ()
    assert response.plan.identity_probes[0].raw == "missing.pdf"


def test_identity_plans_with_folder_name_and_preferences_now_run(corpus):
    """S6.1 refused these plans; later slices run them (folder and name: as SQLite id sets, preferences
    as ordered sections)."""
    db_path, _, ids = corpus
    assert found(search(db_path, "folder:reports Budget.xlsx")) == [ids["reports"]]
    assert search(db_path, "folder:missing Budget.xlsx").state is ResponseState.CLARIFICATION_REQUIRED  # §11
    assert found(search(db_path, "name:budget Budget.xlsx")) == sorted([ids["archive"], ids["reports"], ids["old_reports"]])
    assert search(db_path, "name:nothing Budget.xlsx").state is ResponseState.NO_RESULTS


def test_an_unavailable_sqlite_database_is_an_error_not_an_empty_result(tmp_path):  # §19, invariant 10
    empty = tmp_path / "uninitialised.db"
    with pytest.raises(sqlite3.Error):
        search(empty, "Budget.xlsx")
