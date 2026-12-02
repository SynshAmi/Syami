"""Search over the S7b formats (D-058): content, filenames, `type:` and the unchanged type vocabulary.

Newly content-indexed files also gain a LanceDB filename row, so plain words of their names now
reach them (the D-056 limitation remains only for types that are still unsupported)."""
import pytest

from syami.domain.search import IdentityTier, ResponseState
from tests import format_fixtures as F
from tests.integration.test_offline_model import no_network  # noqa: F401  (fixture)
from tests.search_env import SearchEnv


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("s7b_search")
    environment = SearchEnv(root / "files", root / "syami.db")
    files = environment.root
    files.mkdir(parents=True)
    F.write_xlsx(files / "household_budget.xlsx", {"Costs": [["Item", "Amount"], ["kangaroo rent", 900]]})
    F.retype(F.write_xlsx(root / "base.xlsx", {"S": [["Item"], ["kangaroo macro sheet"]]}), files / "macro.xlsm")
    F.write_xls(files / "old_budget.xls", {"S": [["Item"], ["kangaroo legacy"]]})
    F.write_csv(files / "exports.csv", [["name", "value"], ["kangaroo export", "3"]])
    F.write_ods(files / "quarterly_ledger.ods", {"S": [["unrelated words only"]]})
    F.write_odt(files / "kalman_notes.odt")
    F.write_epub(files / "owl_guide.epub")
    F.retype(F.write_pptx(root / "base.pptx", "consensus slideshow"), files / "deck.ppsx")
    (files / "photo.png").write_bytes(b"\x89PNG not an image")
    environment.index()
    return environment


def test_content_of_new_formats_is_found(env):
    assert env.names(env.search("narwhalgain measurements"))[0] == "kalman_notes.odt"
    assert env.names(env.search("tawnyquill barn owl"))[0] == "owl_guide.epub"
    kangaroo = env.names(env.search("kangaroo"))
    assert {"household_budget.xlsx", "macro.xlsm", "old_budget.xls", "exports.csv"} <= set(kangaroo)


def test_spreadsheet_results_show_sheet_rows_as_evidence(env):
    response = env.search("kangaroo rent")
    top = response.results[0]
    assert env.names(response)[0] == "household_budget.xlsx"
    assert top.passages and top.passages[0].text.splitlines()[:2] == ["Costs", "Item | Amount"]
    assert top.passages[0].unit_type == "rows"


def test_type_operator_reaches_every_new_extension(env):
    assert env.names(env.search("kangaroo type:xlsm")) == ["macro.xlsm"]
    # `type:xls` names the Excel family (.xlsx and .xls), an existing planner convention.
    assert sorted(env.names(env.search("kangaroo type:xls"))) == ["household_budget.xlsx", "old_budget.xls"]
    assert env.names(env.search("type:ppsx")) == ["deck.ppsx"]
    assert env.names(env.search("type:ods")) == ["quarterly_ledger.ods"]


def test_spreadsheet_vocabulary_is_unchanged(env):
    # "spreadsheet" means .xlsx, .xls and .csv (D-055 working decision 3); .xlsm and .ods are found
    # with type:, and a preferred-type miss may still appear in the labelled alternative group.
    response = env.search("kangaroo spreadsheets")
    [constraint] = response.plan.constraints
    assert constraint.value == (".xlsx", ".xls", ".csv")
    preferred = [r for r in response.results if r.group.value == "primary" and r.constraints
                 and r.constraints[0].status.value == "satisfied"]
    assert {r.document.extension for r in preferred if r.document} <= {".xlsx", ".xls", ".csv"}


def test_file_names_of_new_formats_are_searchable(env):
    exact = env.search("household_budget.xlsx")
    assert env.names(exact) == ["household_budget.xlsx"] and exact.results[0].identity_tier is IdentityTier.EXACT_FILENAME
    assert env.names(env.search("quarterly ledger"))[0] == "quarterly_ledger.ods"  # by its filename row
    assert "deck.ppsx" in env.names(env.search("deck.ppsx"))[:3]  # not an identity query (planner unchanged)
    assert env.names(env.search("name:ledger")) == ["quarterly_ledger.ods"]
    assert env.search("name:photo").state is ResponseState.RESULTS  # unsupported types: name and metadata only


def test_search_over_new_formats_makes_no_network_connection(env, no_network):  # noqa: F811
    assert env.names(env.search("kangaroo legacy"))[0] == "old_budget.xls"
    assert no_network == []
