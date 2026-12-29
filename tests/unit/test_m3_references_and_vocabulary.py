"""M3 (D-098, D-099): image vocabulary, "not modified since", reference parsing and resolution, result
filters, and the proposed open policy."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

import pytest

from syami.application.open_policy import classify
from syami.application.search.labels import describe_value
from syami.application.search.planning import QueryPlanner
from syami.application.search.planning.vocabulary import type_family
from syami.application.session.references import ReferenceProblem, SelectionPhrase, parse_selection, resolve
from syami.application.tasks.syntax import ParsedTask, TaskParseError, parse_task
from syami.domain.query_plan import DateRange
from syami.domain.tasks import TaskType
from tests.search_env import REFERENCE


def plan(text: str):
    return QueryPlanner(reference_time=REFERENCE).plan(text)


def constraints(text: str) -> list[tuple[str, object, str]]:
    return [(c.field.value, c.value, c.enforcement.value) for c in plan(text).constraints]


# --- image vocabulary -------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["photos from last week", "screenshots in Downloads", "my images", "only images",
                                  "type:image", "all pictures", "my pics", "pictures from last week", "pictures in Downloads"])
def test_image_words_in_a_file_frame_name_the_image_family(text):
    types = [value for name, value, _ in constraints(text) if name == "type"]
    assert types and isinstance(types[0], tuple) and ".png" in types[0] and ".jpg" in types[0]


@pytest.mark.parametrize("text", ["image processing notes", "PDF parsing scanned images and font encoding problems",
                                  "pictures of the eiffel tower"])
def test_image_words_as_topics_stay_topics(text):
    assert not [c for c in constraints(text) if c[0] == "type"]


# --- "not modified since" (D-098) ----------------------------------------------------------------------

@pytest.mark.parametrize("text", ["notes not modified since 2023", "files I haven't changed since 2023",
                                  "reports that haven't been edited since 2023", "not touched since 2023"])
def test_not_modified_since_means_modified_before_the_period(text):
    found = [(name, value) for name, value, _ in constraints(text) if name in ("modified", "created")]
    assert found == [("modified", DateRange(date(1601, 1, 1), date(2022, 12, 31)))]


@pytest.mark.parametrize("text", ["files I haven't opened since 2023", "photos I haven't viewed since 2022",
                                  "apps not used since 2021"])
def test_access_history_is_never_turned_into_a_date_condition(text):
    planned = plan(text)
    assert not [c for c in planned.constraints if c.field.value in ("modified", "created")]
    assert any("does not reliably record" in w for w in planned.warnings)


def test_not_modified_since_label_reads_as_before():
    assert describe_value("modified", DateRange(date(1601, 1, 1), date(2022, 12, 31))) == "before 2023-01-01"


# --- type filters ---------------------------------------------------------------------------------------

def test_type_family_is_a_closed_lookup():
    assert type_family("pdfs") == {".pdf"} and ".pptx" in (type_family("slides") or ())
    assert ".heic" in (type_family("photos") or ()) and type_family("cats") is None


# --- reference parsing ------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("3", SelectionPhrase(None, (3,))),
    ("R2.3", SelectionPhrase("R2", (3,))),
    ("R2.1-4", SelectionPhrase("R2", (1, 2, 3, 4))),
    ("1, 4 and 7", SelectionPhrase(None, (1, 4, 7))),
    ("the second one", SelectionPhrase(None, (2,))),
    ("the first three from R1", SelectionPhrase("R1", (), first=3)),
    ("the last two in the previous search", SelectionPhrase("previous", (), last=2)),
    ("2 from the last search", SelectionPhrase("latest", (2,))),
    ("all of them", SelectionPhrase(None, (), all_items=True)),
])
def test_reference_phrases(text, expected):
    assert parse_selection(text) == expected


@pytest.mark.parametrize("text", ["open", "pdf about cats", "my resume", "R1 and R2 items", "3 apples"])
def test_non_references_are_not_guessed(text):
    assert parse_selection(text) is None


@dataclass
class _Set:
    handle: str
    search_text: str
    count: int
    kind: str = "ranked"
    items: tuple = field(default=())

    def __post_init__(self):
        self.items = tuple(range(self.count))


def code(outcome) -> str:
    assert isinstance(outcome, ReferenceProblem), outcome
    return outcome.code


def parsed(text: str) -> ParsedTask:
    outcome = parse_task(text)
    assert isinstance(outcome, ParsedTask), outcome
    return outcome


def test_resolution_rules():
    sets = [_Set("R1", "kalman", 5), _Set("R2", "raft", 3, kind="complete")]
    assert resolve(SelectionPhrase(None, (2,)), sets, 2) == (sets[1], (2,))
    assert resolve(SelectionPhrase("R1", (), first=3), sets, 2) == (sets[0], (1, 2, 3))
    assert resolve(SelectionPhrase("R1", (), last=2), sets, 2) == (sets[0], (4, 5))
    assert resolve(SelectionPhrase(None, (), all_items=True), sets, 2) == (sets[1], (1, 2, 3))  # complete
    ranked_all = resolve(SelectionPhrase("R1", (), all_items=True), sets, 2)
    assert isinstance(ranked_all, ReferenceProblem) and ranked_all.code == "ranked_all"
    assert code(resolve(SelectionPhrase("previous", (1,)), sets, 2)) == "ambiguous_set"
    assert resolve(SelectionPhrase("previous", (1,)), sets[:1], 1) == (sets[0], (1,))
    assert code(resolve(SelectionPhrase(None, (4,)), sets, 2)) == "out_of_range"
    assert code(resolve(SelectionPhrase("R7", (1,)), sets, 30)) == "stale_handle"
    assert code(resolve(SelectionPhrase("R7", (1,)), sets, 2)) == "no_handle"
    assert code(resolve(SelectionPhrase(None, (1,)), [], 0)) == "no_results"


# --- task syntax --------------------------------------------------------------------------------------------

def test_task_syntax_forms():
    move = parsed("move the first three from R1 to D:\\Archive")
    assert move.task_type is TaskType.MOVE and move.destination == "D:\\Archive"
    assert move.reference == SelectionPhrase("R1", (), first=3)
    quoted = parsed('copy "C:\\a b\\x.txt" to "D:\\new place"')
    assert quoted.paths == ("C:\\a b\\x.txt",) and quoted.destination == "D:\\new place"
    assert parsed("create folders A, B and C in D:\\College").new_paths == (
        "D:\\College\\A", "D:\\College\\B", "D:\\College\\C")
    assert parsed("undo task 4").task_number == 4 and parsed("send 2 to the recycle bin").task_type is TaskType.RECYCLE
    assert isinstance(parse_task("remove 3 from the results"), TaskParseError)  # recycle or exclude? asked
    assert isinstance(parse_task("move my resume to D:\\x"), TaskParseError)  # not a reference: never guessed
    assert isinstance(parse_task("sort my downloads"), TaskParseError)  # M6: sort by what? asked, never guessed


# --- the proposed open policy (D-099) -----------------------------------------------------------------------

@pytest.mark.parametrize("name, category", [("report.pdf", "normal"), ("photo.JPG", "normal"), ("notes", "normal"),
                                            ("setup.exe", "risky"), ("run.ps1", "risky"), ("link.lnk", "risky"),
                                            ("budget.xlsm", "risky"), ("disk.iso", "risky"),
                                            ("invoice.pdf.exe", "blocked"), ("cv\u202efdp.exe", "blocked")])
def test_open_categories(tmp_path, name, category):
    path = tmp_path / name
    path.write_bytes(b"x")
    assert classify(str(path)).category == category


def test_downloaded_risky_files_are_blocked(tmp_path):
    path = tmp_path / "tool.exe"
    path.write_bytes(b"MZ")
    with open(str(path) + ":Zone.Identifier", "w", encoding="utf-8") as stream:
        stream.write("[ZoneTransfer]\nZoneId=3\n")
    assert classify(str(path)).category == "blocked"
    assert classify(str(tmp_path)).category == "blocked"  # a folder
    assert classify(str(path), is_indexed_document=False).category == "blocked"
