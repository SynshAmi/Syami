"""Results that can be narrowed, sorted and searched again without one limit, and plans that can be looked over and thinned out by folder
(1.0.1, items 10, 12, 17, 18, 19 and 38 of the 1.0.0 feedback)."""
import os
import re

import pytest

from syami.interface.desktop.service import DesktopError
from tests.integration.test_desktop_service import coordinator, desktop, env, names, sources  # noqa: F401  fixtures


def places(view, root):
    """{file: the folder it goes to} of a preview."""
    return {os.path.basename(o["from"]): os.path.relpath(os.path.dirname(o["to"]), root) for o in view["operations"] if o["from"]}


@pytest.fixture
def mixed(env):  # noqa: F811
    """A folder as downloads look: many of one type, one of others, a saved web page with its folder."""
    for name in [f"n{i}.md" for i in range(4)] + ["a.csv", "b.json", "c.xml", "d.yaml"]:
        env.write(f"Mixed/{name}", f"what is in {name}")
    env.write("Mixed/Trip.html", "<p>a trip</p>")
    env.write("Mixed/Trip_files/style.css", "p{}")
    env.write("Mixed/Trip_files/photo.js", "1")
    env.index()
    return env


def test_a_limit_is_a_chip_and_taking_it_out_searches_without_it(desktop):  # noqa: F811
    view = desktop.search("kalman python files")
    assert [c["text"] for c in view["chips"]] == ["Python files"] and [r["name"] for r in view["rows"]][0] == "tool.py"
    wider = desktop.drop(view["id"], 0)
    assert wider["id"] == view["id"] and wider["title"] == "kalman" and len(names(wider)) > 1 and not wider["chips"]
    with pytest.raises(DesktopError):
        desktop.drop(view["id"], 0)


def test_a_list_that_is_only_its_limit_has_no_chip_to_take_out(desktop):  # noqa: F811
    assert desktop.search("python files")["chips"] == []


def test_a_list_says_what_it_is_sorted_by(desktop, env):  # noqa: F811
    env.write("big.txt", "x" * 9000)
    env.write("bigger.txt", "x" * 20000)
    env.index()
    view = desktop.search("files above 5 kb")
    assert [r["name"] for r in view["rows"]] == ["bigger.txt", "big.txt"] and view["order"] == ["size", "desc"]


def test_sorting_keeps_a_saved_web_page_whole_and_single_types_together(desktop, mixed):  # noqa: F811
    open_ = desktop.ask(f'sort "{mixed.root / "Mixed"}" by extension')["open"]
    at = places(open_, mixed.root / "Mixed")
    assert at["n0.md"] == "MD" and at["a.csv"] == at["d.yaml"] == "Other" and at["Trip.html"] == at["Trip_files"]
    assert "style.css" not in at and any("saved web page" in w["text"] for w in open_["warnings"])
    done = desktop.approve(open_["id"], open_["token"])
    folder = mixed.root / "Mixed" / at["Trip.html"]
    assert done["open"]["ok"] and (folder / "Trip.html").is_file() and (folder / "Trip_files" / "style.css").is_file()
    desktop.undo(done["open"]["task"])


def test_a_page_moved_by_its_type_takes_its_folder_along_and_parts_stay(desktop, mixed):  # noqa: F811
    moved = places(desktop.ask(f'move all html files to "{mixed.root / "Pages"}"')["open"], mixed.root)
    assert moved["Trip.html"] == moved["Trip_files"] == "Pages"
    parts = desktop.ask(f'move all css files to "{mixed.root / "Styles"}"')
    assert places(parts["open"], mixed.root) == {"style.css": "Styles"}, "nothing else was picked, so it is meant"


def test_files_are_left_out_of_a_plan_and_put_back(desktop, mixed):  # noqa: F811
    first = desktop.ask(f'sort "{mixed.root / "Mixed"}" by extension')["open"]
    notes = [o["from"] for o in first["operations"] if o["from"] and o["from"].endswith(".md")]
    less = desktop.leave_out(first["id"], first["token"], notes)
    assert less["id"] == first["id"] and less["token"] != first["token"] and sorted(less["without"]) == sorted(notes)
    at = places(less, mixed.root / "Mixed")
    assert "n0.md" not in at and at["a.csv"] == "Other" and not any(o["to"].endswith("\\MD") for o in less["operations"]), "nor is its folder made"
    with pytest.raises(DesktopError):
        desktop.approve(first["id"], first["token"])  # the yes belongs to the plan shown
    page = desktop.leave_out(less["id"], less["token"], [*notes, str(mixed.root / "Mixed" / "Trip_files")])
    assert not {"Trip.html", "Trip_files"} & set(places(page, mixed.root / "Mixed")), "a page and its folder: both or neither"
    done = desktop.approve(page["id"], page["token"])["open"]
    assert done["ok"] and all(os.path.isfile(p) for p in notes) and (mixed.root / "Mixed" / "Trip.html").is_file()
    desktop.undo(done["task"])
    again = desktop.ask(f'sort "{mixed.root / "Mixed"}" by extension')["open"]
    out = desktop.leave_out(again["id"], again["token"], notes)
    assert places(desktop.leave_out(out["id"], out["token"], []), mixed.root) == places(again, mixed.root)


def test_a_plan_with_everything_left_out_cannot_be_approved(desktop, mixed):  # noqa: F811
    open_ = desktop.ask(f'move all md files to "{mixed.root / "Archive"}"')["open"]
    none = desktop.leave_out(open_["id"], open_["token"], [o["from"] for o in open_["operations"] if o["from"]])
    assert not none["approvable"] and any("Everything is left out" in b["text"] for b in none["blocking"])
    back = desktop.leave_out(none["id"], none["token"], [])
    assert back["approvable"] and len(back["operations"]) == len(open_["operations"])


def test_only_files_of_the_plan_can_be_left_out(desktop, mixed):  # noqa: F811
    open_ = desktop.ask(f'move all md files to "{mixed.root / "Archive"}"')["open"]
    with pytest.raises(DesktopError):
        desktop.leave_out(open_["id"], open_["token"], [str(mixed.root / "Mixed" / "a.csv")])


def test_what_cannot_be_done_can_be_left_out(desktop, mixed):  # noqa: F811
    mixed.write("Taken/n0.md", "another n0")
    mixed.index()
    open_ = desktop.ask(f'move all files in "{mixed.root / "Mixed"}" to "{mixed.root / "Taken"}"')["open"]
    assert not open_["approvable"] and open_["stuck"] == [str(mixed.root / "Mixed" / "n0.md")]
    rest = desktop.leave_out(open_["id"], open_["token"], open_["stuck"])
    assert rest["approvable"] and "n1.md" in places(rest, mixed.root) and sources({"open": rest})


@pytest.mark.parametrize("text", ["details 1", "what matches", "what matches in 2", "does 1 mention prediction", "clean up"])
def test_answers_in_the_window_carry_no_numbers_or_commands_of_the_command_line(desktop, env, text):  # noqa: F811
    env.write("Archive/raft copy.txt", "raft consensus elects a leader")
    env.index()
    found = desktop.ask("kalman")["open"]
    said = desktop.ask(text, active=found["id"], lists=[found["id"]])["text"]
    assert said and not re.search(r"\bR\d+\b|<|details [N\d]|/\w+ ", said), said


def test_the_details_of_an_attached_file_are_its_own(desktop):  # noqa: F811
    found = desktop.search("kalman")
    whole = desktop.attach(found["id"], [found["rows"][0]["id"]])
    said = desktop.ask("details 1", attached=[whole["id"]])["text"]
    assert found["rows"][0]["name"] in said and "Syami has read its contents." in said and "never" not in said and "not read yet" not in said
