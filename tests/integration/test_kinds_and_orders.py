"""Everyday words for sets of files, read the same in a list, a count and a change (2026-12-29): several kinds in one request,
"every" and "each", screenshots, the N largest, and a new request typed while a question waits for its answer."""
import os

import pytest

from syami.application.search.planning.vocabulary import several_kinds, spelled_out
from syami.application.session.coordinator import SessionCoordinator
from syami.application.session.router import task_word
from syami.application.tasks.service import TaskService
from syami.interface.desktop.service import DesktopSession
from tests.search_env import SearchEnv
from tests.task_env import make_env

FILES = {"Code/main.py": 1, "Code/App.java": 1, "Code/query.sql": 1, "Pics/cat.png": 5, "Pics/Screenshot 1.png": 1, "Pics/Screenshot 2.png": 1,
         "Music/song.mp3": 9, "Docs/physics notes 1.txt": 1, "Docs/physics notes 2.txt": 1, "Docs/tax.txt": 1}


@pytest.fixture
def desktop(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    for name, size in FILES.items():
        env.write(name, f"physics optics quantum {name} " * 20 * size if "physics" in name else f"income {name} " * 20 * size)
    (env.root / "Backup").mkdir()
    env.index()
    c = SessionCoordinator(env.db, embedder=env.embedder, background=False, tasks=TaskService(env.db, make_env(tmp_path)))
    session = DesktopSession(c)
    session.start()
    yield session
    c.shutdown()


def files_of(reply):
    view = reply.get("open") or {}
    return sorted(os.path.basename(op["from"]) for op in view["operations"] if op.get("from")) if view.get("kind") == "preview" else \
        sorted(row["name"] for row in view.get("rows", []))


PICTURES, CODE = ["Screenshot 1.png", "Screenshot 2.png", "cat.png"], ["App.java", "main.py"]


@pytest.mark.parametrize("text, wanted", [
    ("move all python and java files to Backup", CODE), ("move .py and .java files to Backup", CODE),
    ("show all python and java files", CODE), ("copy each java file to Backup", ["App.java"]),
    ("put every sql file in Backup", ["query.sql"]), ("put pictures and music in Backup", sorted([*PICTURES, "song.mp3"])),
    ("copy the pictures and the music to Backup", sorted([*PICTURES, "song.mp3"])), ("move images to Backup", PICTURES),
    ("move screenshots to Backup", PICTURES[:2]), ("delete the screenshots", PICTURES[:2]), ("show me all screenshots", PICTURES[:2]),
    ("how many screenshots do I have", PICTURES[:2]), ("move the 2 largest files to Backup", ["cat.png", "song.mp3"])])
def test_a_set_of_files_is_exactly_what_its_words_say(desktop, text, wanted):
    reply = desktop.ask(text)
    assert files_of(reply) == wanted, reply["text"]


def test_everything_about_a_subject_is_for_the_user_to_tick(desktop):
    view = desktop.ask("move everything about physics to Backup")["open"]
    ticked = {row["name"] for row in view["rows"] if row["id"] in view["then"]["ticked"]}
    assert ticked == {"physics notes 1.txt", "physics notes 2.txt"}


def test_a_new_request_is_never_taken_for_the_answer_to_a_question(desktop):
    assert "older" in desktop.ask("move all java files into java dump")["text"]  # which folder: it isn't there yet
    reply = desktop.ask("delete the screenshots")
    assert files_of(reply) == PICTURES[:2] and "folder called" not in reply["text"]


@pytest.mark.parametrize("text", ["remove the noise", "delete me", "copy of my resume", "move on", "delete python", "place value chart", "remove css"])
def test_words_that_name_no_files_ask_for_no_change(text):
    assert task_word(text) is None


def test_a_phrase_with_where_to_in_it_is_no_set_of_files():
    from syami.application.tasks.syntax import describes_several

    assert describes_several("java notes") and describes_several("files related to birds")
    assert not describes_several("the same file to scraps") and not describes_several("the draft into papers")


def test_only_kinds_are_joined():
    assert several_kinds("python and java") is None  # a subject
    assert several_kinds("physics and history files") is None and several_kinds("word documents") is None
    assert several_kinds("txt, .md and pdf files") == (".md", ".pdf", ".txt")
    for text in ('files about java and python', 'notes in:"pictures and music"', "find my files and folders", "word documents"):
        assert spelled_out(text) == text
