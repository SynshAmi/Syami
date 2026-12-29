"""What is asked decides where the answer comes, never how many files there are (2026-12-29): a question in the chat, one named
thing (a folder called Pics, too) as a card in the chat, a group in one tab with a tick beside each file."""
import os

import pytest

from syami.application.session.coordinator import SessionCoordinator
from syami.application.tasks.service import TaskService
from syami.interface.desktop.service import DesktopSession
from tests.search_env import SearchEnv
from tests.task_env import make_env

FILES = {"Code/main.py": 1, "Code/App.java": 1, "Pics/cat.png": 5, "Pics/dog.png": 5, "Docs/physics notes 1.txt": 1,
         "Docs/physics notes 2.txt": 1, "Docs/history notes.txt": 1, "Docs/resume.md": 1, "Docs/tax.txt": 1, "Docs/copy of tax.txt": 1,
         "Logs/one.log": 1, "Logs/two.log": 1, "Logs/about the log.txt": 1}


class Launcher:
    def __init__(self):
        self.opened, self.shown = [], []

    def open(self, path):
        self.opened.append(os.path.basename(path))

    def show_in_explorer(self, path):
        self.shown.append(os.path.basename(path))


@pytest.fixture
def desktop(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    for name, size in FILES.items():
        env.write(name, f"physics optics quantum {name} " * 20 if "physics" in name else "income and tax " * 20 if "tax" in name else f"about {name} " * 20 * size)
    (env.root / "Backup").mkdir()
    env.index()
    c = SessionCoordinator(env.db, embedder=env.embedder, background=False, tasks=TaskService(env.db, make_env(tmp_path)), launcher=Launcher())
    session = DesktopSession(c)
    session.start()
    yield session
    c.shutdown()


@pytest.mark.parametrize("text, where", [
    ("show all pictures", "chat"), ("find my resume", "chat"), ("how many pictures do I have", "chat"), ("find the physics notes", "chat"),
    ("move resume.md to Backup", "card"), ("rename resume.md to cv.md", "card"), ("delete resume.md", "card"), ("create folder Taxes", "card"),
    ("move all java files to Backup", "tab"), ("move all pictures to Backup", "tab"), ("delete all java files", "tab"), ("delete the photos", "tab"), ("delete the pics", "card"),
    ("move the physics notes to Backup", "tab"), ("find the physics notes and move them to Backup", "tab"),
    ("search for the physics notes and delete them", "tab"), ("add prefix old- to all java files", "tab"),
    ("find duplicates", "tab"), ("move all java files to New Place", "tab")])
def test_the_kind_of_request_decides_where_its_answer_comes(desktop, text, where):
    reply = desktop.ask(text)
    view = reply.get("open") or {}
    change = view.get("kind") == "preview" or bool(view.get("same"))
    assert ("tab" if change and view.get("group") else "card" if change else "chat") == where, reply["text"]


def test_a_list_shown_before_changes_nothing_about_it(desktop):
    desktop.ask("show all java files")
    view = desktop.ask("move all java files to Backup")["open"]
    assert view["group"] and len([o for o in view["operations"] if o["from"]]) == 1


@pytest.mark.parametrize("text, wanted", [
    ("add prefix old- to all java files", ["old-App.java"]), ("rename all java files with prefix old-", ["old-App.java"]),
    ("add old- before all java files", ["old-App.java"]), ("add old- before every java file", ["old-App.java"]),
    ("add suffix _v2 to the pictures", ["cat_v2.png", "dog_v2.png"]),
    ("add _old at the end of all pictures", ["cat_old.png", "dog_old.png"]), ("replace notes with lecture in all text files",
     ["history lecture.txt", "physics lecture 1.txt", "physics lecture 2.txt"])])
def test_a_kind_of_file_is_renamed_without_a_search_first(desktop, text, wanted):
    view = desktop.ask(text)["open"]
    assert sorted(os.path.basename(o["to"]) for o in view["operations"] if o["from"]) == wanted


@pytest.mark.parametrize("text", ["add salt before all meals", "open source licences", "show history notes", "number of pages in java files",
                                  "put notes in front of all java files", "details of the budget meeting"])
def test_words_that_only_look_like_a_command_are_searched_for(desktop, text):
    reply = desktop.ask(text)
    assert not reply["error"] and "history" not in reply and (reply.get("open") or {}).get("kind") != "preview", reply["text"]


def test_any_ending_that_files_have_is_a_type_in_plain_words(desktop):
    view = desktop.ask("move all log files to Backup")["open"]
    assert view["group"] and sorted(os.path.basename(o["from"]) for o in view["operations"] if o["from"]) == ["one.log", "two.log"]
    assert sorted(r["name"] for r in desktop.ask("show log files")["open"]["rows"]) == ["one.log", "two.log"]
    assert (desktop.ask("move all psd files to Backup").get("open") or {}).get("kind") != "preview"  # there are none


def test_a_file_that_has_left_since_is_not_offered_for_a_change(desktop, tmp_path):
    (tmp_path / "files" / "Docs" / "physics notes 1.txt").unlink()
    reply = desktop.ask("move the physics notes to Backup")
    assert "physics notes 1.txt" not in {os.path.basename(o["from"]) for o in reply["open"]["operations"]} and reply["open"]["approvable"], reply["text"]


def test_one_named_thing_goes_by_its_name(desktop):
    for text, title in (("move resume.md to Backup", "Move resume.md to Backup"), ("delete resume.md", "Move resume.md to the Recycle Bin"),
                        ("delete all pictures", "Move 2 files to the Recycle Bin")):
        assert desktop.ask(text)["open"]["title"] == title


def test_a_file_is_opened_or_described_by_its_name(desktop):
    did = desktop.coordinator._launcher
    assert desktop.ask("open resume.md")["text"] == "Opened resume.md" and desktop.ask("open my resume")["text"] == "Opened resume.md"
    assert desktop.ask("show App.java in explorer")["text"].endswith("App.java")
    assert (did.opened, did.shown) == (["resume.md"] * 2, ["App.java"])
    assert desktop.ask("details of cat.png")["text"].startswith("cat.png")


def test_of_two_files_with_one_name_neither_is_opened(desktop, tmp_path):
    other = tmp_path / "files" / "Backup" / "resume.md"
    other.write_text("another one", encoding="utf-8")
    desktop.coordinator._rescan_scope(desktop.coordinator._scope(False))
    assert "Opened" not in desktop.ask("open resume.md")["text"] and not desktop.coordinator._launcher.opened


def test_the_history_opens_when_asked_for(desktop):
    for text in ("show history", "show me my recent changes", "what did you change"):
        assert "history" in desktop.ask(text), text
