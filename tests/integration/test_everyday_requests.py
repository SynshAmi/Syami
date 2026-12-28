"""Everyday requests in the window's chat, in the words people use (1.0.1, items 30, 37, 38 and 39 of the 1.0.0 feedback). Every question
is asked once, every option leads on, and nothing changes without the yes."""
import os
import time

import pytest

from syami.application.search.planning.vocabulary import SUBJECT_TOO
from syami.interface.desktop.service import TRIES
from tests.integration.test_desktop_service import coordinator, desktop, env, names, sources  # noqa: F401  fixtures


def places(reply):
    return {os.path.basename(os.path.dirname(o["to"])) for o in reply["open"]["operations"] if o["to"]}


def untouched(env):  # noqa: F811
    return sorted(os.path.relpath(os.path.join(d, f), env.root) for d, _, fs in os.walk(env.root) for f in fs)


@pytest.fixture
def one_folder(env):  # noqa: F811
    """Loose files of several types directly in the workspace's folder, as in Downloads."""
    for name in ("cv.pdf.txt", "loose.txt", "readme.md", "notes.md", "script.py", "table.csv"):
        env.write(name, f"what is in {name}")
    env.index()
    return env


# --- everything except ... (39) -------------------------------------------------------------------------------------

@pytest.mark.parametrize("said", ["move everything except md files to Archive", "move all files except the md files to Archive",
                                  "move everything but the markdown files to Archive", "move everything to Archive except md files",
                                  "move everything excluding .md files to Archive"])
def test_everything_except_a_type(desktop, one_folder, said):  # noqa: F811
    reply = desktop.ask(said)
    assert "open" in reply, reply["text"]
    moved = sources(reply)
    assert "loose.txt" in moved and "script.py" in moved and not [n for n in moved if n.endswith(".md")]
    assert "raft.txt" not in moved, "Archive is never emptied into itself"
    assert "stay" in reply["open"]["read_as"]


def test_except_a_folder_and_a_name(desktop, one_folder):  # noqa: F811
    moved = sources(desktop.ask("copy everything except the Notes folder and loose.txt to Archive"))
    assert "script.py" in moved and "loose.txt" not in moved and not [n for n in moved if n.startswith("kalman")]


def test_these_except(desktop, one_folder):  # noqa: F811
    view = desktop.ask("text files in Notes")["open"]
    whole = desktop.attach(view["id"], [r["id"] for r in view["rows"]], True)
    reply = desktop.ask("move these except kalman_2.txt to Archive", attached=[whole["id"]])
    assert sources(reply) == ["kalman_0.txt", "kalman_1.txt", "kalman_3.txt"]


def test_an_exception_not_understood_plans_nothing(desktop, one_folder):  # noqa: F811
    reply = desktop.ask("delete everything except the good ones")
    assert "open" not in reply and "couldn't tell" in reply["text"] and "Form:" not in reply["text"]


def test_a_missing_folder_is_asked_about_once(desktop, one_folder):  # noqa: F811
    asked = desktop.ask("move everything except md files to Old Stuff")
    assert asked["choices"] == ["make a new folder called Old Stuff"]
    plan = desktop.ask(asked["choices"][0])
    assert "open" in plan, plan["text"]
    assert places(plan) >= {"Old Stuff"} and not [n for n in sources(plan) if n.endswith(".md")]


def test_a_plain_name_with_but_in_it_is_left_alone(desktop, one_folder):  # noqa: F811
    one_folder.write("last but one.txt", "a name")
    one_folder.index()
    assert sources(desktop.ask('move "last but one.txt" to Archive')) == ["last but one.txt"]


# --- sorting without an endless question (38) -------------------------------------------------------------------------

@pytest.mark.parametrize("said", ["sort this workspace", "sort my files", "organise this folder", "sort", "arrange my files"])
def test_a_sort_without_its_key_offers_ways_that_all_work(desktop, one_folder, said):  # noqa: F811
    asked = desktop.ask(said)
    assert len(asked["choices"]) == 5 and "Form:" not in asked["text"] and "\\" not in asked["text"]
    for choice in asked["choices"]:
        desktop.ask(said)
        assert "open" in desktop.ask(choice), choice


def test_sort_by_extension_means_the_one_folder(desktop, one_folder):  # noqa: F811
    reply = desktop.ask("sort by extension")
    assert set(sources(reply)) == {"cv.pdf.txt", "loose.txt", "readme.md", "notes.md", "script.py", "table.csv"}, "only what lies directly in it"


def test_several_folders_are_asked_about_and_stay_apart(desktop, one_folder, tmp_path):  # noqa: F811
    other = tmp_path / "second"
    other.mkdir()
    (other / "a.txt").write_text("in the second folder")
    desktop.coordinator.handle(desktop.coordinator.route(f'/folders add "{other}"'))
    one_folder.index()
    asked = desktop.ask("sort by extension")
    assert asked["choices"][0].startswith("The whole workspace") and set(asked["choices"][1:]) == {"files", "second"}
    whole = desktop.ask(asked["choices"][0])
    for operation in whole["open"]["operations"]:
        if operation["from"]:
            assert operation["to"].startswith(str(other)) == operation["from"].startswith(str(other))
    desktop.ask("sort by extension")
    assert sources(desktop.ask("second")) == ["a.txt"]


# --- where to (38) ------------------------------------------------------------------------------------------------------

def test_a_move_without_a_place_offers_the_folders_used_lately(desktop, one_folder):  # noqa: F811
    done = desktop.ask("move loose.txt to Archive")
    desktop.approve(done["open"]["id"], done["open"]["token"])
    asked = desktop.ask("move script.py")
    assert asked["where"] and asked["choices"] == ["Archive"], asked["text"]
    plan = desktop.ask("Archive")
    assert sources(plan) == ["script.py"] and places(plan) == {"Archive"}
    desktop.ask("move table.csv")
    assert places(desktop.ask("a new folder called Tables")) >= {"Tables"}


# --- a change that names a subject (30) ---------------------------------------------------------------------------------

def test_a_subject_is_chosen_from_and_then_moved(desktop, one_folder):  # noqa: F811
    reply = desktop.ask("move all kalman related files to Archive")
    view = reply["open"]
    assert view["then"]["label"] == "Move to Archive" and "Nothing has changed" in reply["text"]
    assert "kalman_0.txt" in names(view) and set(view["then"]["ticked"]) == {r["id"] for r in view["rows"][:view["matches"]] if r["level"] == 3} != set()
    chosen = [r["id"] for r in view["rows"] if r["name"].startswith("kalman_")][:2]
    plan = desktop.ask(view["then"]["text"], selected=chosen, active=view["id"], lists=[view["id"]])
    assert len(sources(plan)) == 2 and places(plan) == {"Archive"}


def test_a_programming_language_is_a_subject_with_its_type_beside_it(desktop, one_folder):  # noqa: F811
    assert "python" in SUBJECT_TOO
    one_folder.write("interview.txt", "python interview questions about lists and generators")
    one_folder.index()
    reply = desktop.ask("move all python related files to Archive")
    assert "interview.txt" in names(reply["open"]) and reply["again"]["text"].startswith("move all python files")
    assert sources(desktop.ask(reply["again"]["text"])) == ["script.py", "tool.py"]


# --- what it can't do, and what works (37) ------------------------------------------------------------------------------

@pytest.mark.parametrize("said", ["compress these", "zip the pdfs", "convert these to pdf", "email this to Bob", "translate this", "merge these pdfs",
                                  "print this", "summarise this folder", "empty the recycle bin", "rotate these images"])
def test_what_syami_cannot_do_is_said_with_what_works(desktop, one_folder, said):  # noqa: F811
    reply = desktop.ask(said)
    assert "can't do that" in reply["text"] and reply["tries"] == list(TRIES) and "open" not in reply


@pytest.mark.parametrize("said", TRIES)
def test_every_offered_example_works(desktop, one_folder, said):  # noqa: F811
    one_folder.write("copy of loose.txt", "what is in loose.txt")
    one_folder.index()
    reply = desktop.ask(said)
    assert not reply.get("error") and ("open" in reply or reply.get("tabs")), reply["text"]


EVERYDAY = [  # words, what must come back: a plan, a list, tabs, a question to answer
    ("move all pdfs to Archive", "none"), ("move all text files to Archive", "plan"), ("move the md files to Archive", "plan"), ("copy all python files to Archive", "plan"),
    ("delete all csv files", "plan"), ("delete loose.txt", "plan"), ("rename loose.txt to tight.txt", "plan"), ("move loose.txt to Archive", "plan"),
    ("move loose.txt and script.py to Archive", "plan"), ("move all files in Notes to Archive", "plan"), ("move everything in Notes to Archive", "plan"),
    ("move everything to Archive", "plan"), ("move all text files to a new folder called Texts", "plan"), ("create a folder called Taxes", "plan"),
    ("make a new folder", "ask"), ("sort this workspace by type", "plan"), ("organise my files by type", "plan"), ("group by type", "plan"),
    ("sort Notes by extension", "plan"), ("sort everything in this folder by year", "plan"), ("clean up", "tabs"), ("clean up this workspace", "tabs"),
    ("tidy up Notes", "tabs"), ("free up space", "tabs"), ("what takes the most space", "tabs"), ("find duplicates", "list"), ("show me duplicate files", "list"),
    ("find duplicates in Notes", "list"), ("largest files", "list"), ("largest file here", "list"), ("show all text files", "list"), ("all markdown files", "list"),
    ("files modified this week", "list"), ("files in Notes", "list"), ("text files in Archive", "list"), ("find raft", "list"),
    ("where is my file about paxos", "list"), ("show me notes about the kalman filter", "list"), ("rename loose.txt", "ask"), ("move loose.txt", "ask"),
    ("sort", "ask"), ("back up my files", "ask"), ("move all text files", "ask"), ("undo", "none"), ("what can you do", "help"), ("help", "help"), ("move these to Archive", "none"), ("delete these", "none"),
    ("move all files except the csv files to Archive", "plan"), ("delete all text files except loose.txt", "plan"), ("copy everything to Archive", "plan"),
    ("move all kalman related files to Archive", "list"), ("move files about paxos to Notes", "plan"),
]


@pytest.mark.parametrize("said, wanted", EVERYDAY)
def test_everyday_requests(desktop, one_folder, said, wanted):  # noqa: F811
    one_folder.write("copy of loose.txt", "what is in loose.txt")
    one_folder.write("Notes/copy.txt", "kalman filter notes part 1 prediction update")
    one_folder.index()
    before = untouched(one_folder)
    reply = desktop.ask(said)
    kind = "help" if reply.get("tries") else "tabs" if reply.get("tabs") else "ask" if reply.get("choices") or reply.get("where") or "called?" in reply["text"] or "name be?" in reply["text"] \
        else "none" if "open" not in reply else "plan" if "operations" in reply["open"] else "list"
    assert kind == wanted, reply["text"]
    assert "Form:" not in reply["text"] and "/list" not in reply["text"] and "/folders" not in reply["text"]
    if kind == "list":
        assert reply["open"]["rows"] or reply["open"].get("same")
    if kind == "plan":
        assert reply["open"]["approvable"], reply["open"]["blocking"]
    assert untouched(one_folder) == before


@pytest.mark.parametrize("text, answer", [("sort this workspace except md files", "by extension"), ("sort Archive except md files", "by extension"), ("copy everything but the Notes folder", "Archive"),
                                          ("move all files except md files", "Archive")])
def test_an_exception_survives_the_question_in_between(desktop, one_folder, text, answer):  # noqa: F811
    asked = desktop.ask(text)
    assert asked.get("choices") is not None, asked["text"]
    moved = [os.path.relpath(o["from"], one_folder.root) for o in desktop.ask(answer)["open"]["operations"] if o["from"]]
    assert moved and not any(path.startswith("Notes") if "Notes" in text else path.endswith(".md") for path in moved)


def test_a_deletion_that_names_no_files_is_not_searched_for(desktop, one_folder):  # noqa: F811
    for text in ("delete old files", "delete big files", "empty the Notes folder"):
        reply = desktop.ask(text)
        assert "nothing is planned" in reply["text"] and "open" not in reply, text


def test_files_are_deleted_by_age_only_with_a_plan_of_exactly_those(desktop, one_folder):  # noqa: F811
    old = one_folder.write("Notes/ancient.txt", "written long ago")
    os.utime(old, (time.time() - 3 * 365 * 86400,) * 2)
    one_folder.index()
    assert names(desktop.ask("files older than a year")["open"]) == ["ancient.txt"]
    plan = desktop.ask("delete files older than a year")["open"]
    assert plan["kind"] == "preview" and [os.path.basename(o["from"]) for o in plan["operations"]] == ["ancient.txt"]
    assert desktop.ask("files older than 30 years")["text"] == "No files match that."


def test_deleting_the_duplicates_opens_them_side_by_side(desktop, one_folder):  # noqa: F811
    one_folder.write("Notes/a copy.txt", "the very same words")
    one_folder.write("Notes/the other.txt", "the very same words")
    one_folder.index()
    for text in ("delete the duplicates", "remove duplicates", "get rid of the extra copies"):
        reply = desktop.ask(text)
        assert len(reply["open"]["same"][0]["files"]) == 2 and "identical" in reply["text"], text


@pytest.mark.parametrize("text", ["can you tidy up this mess", "could you clean up my files", "tidy up here for me"])
def test_tidying_up_politely_is_not_a_folder_name(desktop, one_folder, text):  # noqa: F811
    assert "find the folder" not in desktop.ask(text)["text"]
