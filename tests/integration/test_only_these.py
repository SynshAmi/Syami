"""A message about given files stays inside them: attached, selected, or the list on screen. Nothing widens it silently,
and the answer says where it looked."""
import os

import pytest

from syami.application.session.coordinator import DetailsOutcome, SearchOutcome
from tests.integration.test_desktop_service import ask, coordinator, desktop, env, ids, names  # noqa: F401  fixtures


@pytest.fixture
def notes(desktop, env):  # noqa: F811
    """The Notes folder's files attached: four kalman text files and a summary.md."""
    env.write("Notes/big.pdf", b"%PDF-1.4 " + b"x" * 5000)
    env.write("Archive/huge.pdf", b"%PDF-1.4 " + b"y" * 9000)
    env.index()
    view = desktop.folder(str(env.root))
    inside = [r["id"] for r in view["rows"] if "Notes" in r["path"]]
    return desktop.attach(view["id"], inside)


@pytest.mark.parametrize("text", ["show only pdfs", "show all pdfs", "only the pdfs", "just the pdfs", "keep only pdfs", "filter pdfs", "pdfs only",
                                  "which of these are pdfs", "only the pdfs from these", "pdfs"])
def test_every_wording_of_a_filter_stays_inside_the_attached_files(desktop, notes, text):  # noqa: F811
    reply = desktop.ask(text, attached=[notes["id"]])
    assert names(reply["open"]) == ["big.pdf"] and reply["open"]["title"].startswith("PDFs in ")
    assert reply["text"].startswith("In ") and "(6 files): 1 file." in reply["text"] and reply["whole"]


@pytest.mark.parametrize("text, first", [("largest file here", "big.pdf"), ("largest", "big.pdf"), ("what takes the most space", "big.pdf")])
def test_an_order_over_the_attached_files_names_the_file(desktop, notes, text, first):  # noqa: F811
    reply = desktop.ask(text, attached=[notes["id"]])
    assert reply["open"]["rows"][0]["name"] == first and len(reply["open"]["rows"]) == 6 and first in reply["text"]


def test_top_three_is_three(desktop, notes):  # noqa: F811
    assert len(desktop.ask("top 3 largest files", attached=[notes["id"]])["open"]["rows"]) == 3


def test_a_subject_is_searched_only_in_the_attached_files(desktop, notes):  # noqa: F811
    reply = desktop.ask("which of these mention consensus", attached=[notes["id"]])
    assert "raft.txt" not in str(reply)
    found = desktop.ask("which mention kalman", attached=[notes["id"]])
    assert "kalman_0.txt" in names(found["open"]) and "tool.py" not in names(found["open"])


def test_nothing_among_them_says_so_and_never_widens(desktop, notes):  # noqa: F811
    reply = desktop.ask("show only images", attached=[notes["id"]])
    assert "no Images among these 6 files" in reply["text"] and "open" not in reply and reply["whole"]


def test_the_whole_workspace_is_searched_when_the_words_say_so(desktop, notes):  # noqa: F811
    assert names(desktop.ask("find the pdfs in the whole workspace", attached=[notes["id"]])["open"]) == ["big.pdf", "huge.pdf"]


def test_here_is_the_open_list_and_on_the_overview_the_workspace(desktop, env, notes):  # noqa: F811
    view = desktop.search("txt files")
    assert desktop.ask("largest file here", active=view["id"], lists=[view["id"]])["open"]["rows"][0]["name"].endswith(".txt")
    assert "huge.pdf" in desktop.ask("largest file here")["text"]


def test_a_new_search_does_not_stay_inside_the_open_list(desktop, env, notes):  # noqa: F811
    view = desktop.search("txt files")
    reply = desktop.ask("show only pdfs", active=view["id"], lists=[view["id"]])
    assert names(reply["open"]) == ["big.pdf", "huge.pdf"] and "whole" not in reply


def test_a_widened_search_stays_inside_the_files(coordinator, desktop, env, notes):  # noqa: F811
    made = coordinator.fixed_set("two", notes["ids"][:2])
    with coordinator.only(made):
        found = coordinator.handle(coordinator.route("consensus modified in 1999"))
    assert isinstance(found, SearchOutcome) and found.result_set.within == tuple(notes["ids"][:2])
    with coordinator._again(found.result_set):
        assert coordinator._only[0] == tuple(notes["ids"][:2])
    assert coordinator._only is None


def test_details_of_an_attached_file_are_its_record_now(coordinator, desktop, env):  # noqa: F811
    first = next(iter(coordinator.handle(coordinator.route("kalman")).result_set.items))
    made = coordinator.fixed_set("picked", [first.document_id])
    shown = coordinator.handle(coordinator.route(f"details {made.handle}.1"))
    assert isinstance(shown, DetailsOutcome)
    document = shown.result.document
    assert document.created_at > 0 and document.content_state == "content_indexed"


@pytest.mark.parametrize("text", ["what matches in 2", "why is 2 here", "why does the second match"])
def test_why_a_file_is_listed_needs_no_model(coordinator, text):  # noqa: F811
    coordinator.handle(coordinator.route("kalman"))
    shown = coordinator.handle(coordinator.route(text))
    assert isinstance(shown, DetailsOutcome) and shown.number == 2 and shown.result.evidence


def test_taking_files_off_a_list_touches_no_file(coordinator, env):  # noqa: F811
    listed = coordinator.handle(coordinator.route("txt files")).result_set
    fewer = coordinator.handle(coordinator.route("remove 1 from the list")).result_set
    assert len(fewer.items) == len(listed.items) - 1
    assert not coordinator.handle(coordinator.route("remove the txt files from the list")).result_set.items
    assert (env.root / "Notes" / "kalman_0.txt").exists()


def test_these_are_only_the_files_a_filter_leaves_on_screen(desktop, env):  # noqa: F811
    view = desktop.group("text")
    assert len(view["rows"]) > 2 and all(r["type"] == "Text" for r in view["rows"])
    some = [r for r in view["rows"] if r["name"].startswith("kalman")][-2:]
    left, kept = [r["id"] for r in some], sorted(r["name"] for r in some)
    for text in ("delete these", "move them to Archive"):
        plan = desktop.ask(text, active=view["id"], lists=[view["id"]], showing=left)["open"]
        assert sorted(os.path.basename(o["from"]) for o in plan["operations"] if o["from"]) == kept, text
    everything = desktop.ask("delete these", active=view["id"], lists=[view["id"]])["open"]
    assert len(everything["operations"]) == len(view["rows"]), "without a filter it is the whole list, as before"


def test_a_filter_does_not_limit_a_request_about_something_else(desktop, env):  # noqa: F811
    view = desktop.group("text")
    reply = desktop.ask("find kalman", active=view["id"], lists=[view["id"]], showing=[view["rows"][0]["id"]])
    assert "whole" not in reply and len(reply["open"]["rows"]) > 1
