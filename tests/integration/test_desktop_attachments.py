"""What an instruction is about when files are attached: those files, unless its own words name others. For every kind
of change, one file and several, with the language model on and off."""
import os

import pytest

from syami.application.session.coordinator import SessionCoordinator
from syami.application.tasks.service import TaskService
from syami.application.tasks.syntax import OtherCount, about_files
from syami.interface.desktop.service import DesktopError, DesktopSession
from tests.integration.test_desktop_service import FakeLauncher, ids
from tests.integration.test_interpreter import ScriptedLLM, out
from tests.search_env import SearchEnv
from tests.task_env import make_env

PDF, RAFT, PAXOS = "DMS unit 2 graphs.pdf", "raft.txt", "paxos.md"


class LLM(ScriptedLLM):
    def low_memory_machine(self):
        return False


@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    env.write(f"Notes/{PDF}", b"%PDF-1.4 graphs")
    env.write(f"Notes/{RAFT}", "raft consensus elects a leader")
    env.write(f"Notes/{PAXOS}", "paxos quorum")
    env.write("Notes/other.txt", "an unrelated page")
    env.write("Archive/old.txt", "old")
    env.write("Archive/budget report.txt", "budget 2024")
    env.index()
    return env


@pytest.fixture(params=["on", "off"], ids=["llm_on", "llm_off"])
def chat(request, env, tmp_path):
    """`say(words, *files)`: the reply to `words` with these files attached. A model that is on is not needed for
    these, so asking it fails the test, unless `may_ask`: it has no answer then, as a model that failed."""
    llm = LLM(usable=request.param == "on")
    coordinator = SessionCoordinator(env.db, embedder=env.embedder, background=False, llm=llm,
                                     tasks=TaskService(env.db, make_env(tmp_path)), launcher=FakeLauncher())
    desktop = DesktopSession(coordinator)
    desktop.start()

    def say(words, *names, **more):
        view = desktop.folder(str(env.root))
        made = desktop.attach(view["id"], ids(view, *names)) if names else None
        return desktop.ask(words, attached=[made["id"]] if made else [], active=view["id"], lists=[view["id"]], **more)
    say.desktop, say.coordinator, say.may_ask = desktop, coordinator, False
    yield say
    assert say.may_ask or llm.calls == []
    coordinator.shutdown()


def steps(reply, env):
    """{file name: where it goes}, in the workspace; the preview is only shown, nothing has moved."""
    assert reply["open"]["kind"] == "preview" and reply["open"]["approvable"], reply
    return {os.path.basename(o["from"]): os.path.relpath(o["to"], env.root) if ":" in o["to"] else o["to"]
            for o in reply["open"]["operations"] if o["from"]}


# --- one file --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("words", [
    "rename to Graphs-DMS", "rename to `Graphs-DMS`", "rename as Graphs-DMS", "rename it to Graphs-DMS", "rename Graphs-DMS",
    "rename the file Graphs-DMS", "rename this pdf to Graphs-DMS", "rename the attached file to Graphs-DMS",
    "please rename the document to Graphs-DMS", "change its name to Graphs-DMS", "change the file name to Graphs-DMS",
    "name it Graphs-DMS", "call it Graphs-DMS"])
def test_one_attached_file_is_what_a_rename_is_about(chat, env, words):
    assert steps(chat(words, PDF), env) == {PDF: os.path.join("Notes", "Graphs-DMS.pdf")}
    assert (env.root / "Notes" / PDF).exists()


@pytest.mark.parametrize("words,to", [
    ("move to Archive", r"Archive\raft.txt"), ("copy the attached file to Archive", r"Archive\raft.txt"),
    ("put this in Archive", r"Archive\raft.txt"), ("make a copy of this in Archive", r"Archive\raft.txt"),
    ("move into a new folder called AP", r"AP\raft.txt"), ("copy this text file to a folder named AP", r"AP\raft.txt"),
    ("delete", "Recycle Bin"), ("delete this file", "Recycle Bin"), ("send it to the recycle bin", "Recycle Bin"),
    ("add prefix old_", r"Notes\old_raft.txt"), ("add suffix _v2", r"Notes\raft_v2.txt"),
    ("replace raft with log", r"Notes\log.txt"), ("sort by type", r"Notes\Documents\raft.txt")])
def test_one_attached_file_is_what_every_other_change_is_about(chat, env, words, to):
    assert steps(chat(words, RAFT), env) == {RAFT: to}


@pytest.mark.parametrize("words,question,answer,to", [
    ("rename", "What should the new name be?", "Leader", r"Notes\Leader.txt"),
    ("rename this file", "What should the new name be?", "Leader", r"Notes\Leader.txt"),
    ("move", "Which folder should they go to?", "Archive", r"Archive\raft.txt"),
    ("copy it", "Which folder should they go to?", "Archive", r"Archive\raft.txt"),
    ("add a prefix", "What text should go at the start", "old_", r"Notes\old_raft.txt")])
def test_only_what_is_missing_is_asked_and_the_answer_is_about_the_same_file(chat, env, words, question, answer, to):
    assert question in chat(words, RAFT)["text"]
    assert steps(chat(answer), env) == {RAFT: to}


def test_the_attached_file_is_opened(chat):
    assert chat("open it", RAFT)["text"].startswith("Opened") and chat("open the attached file", RAFT)["text"].endswith(RAFT)


# --- several files ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("words", [
    "move to Archive", "move them to Archive", "move both files to Archive", "move these 2 files to Archive",
    "move the two files to Archive", "move the attached files to Archive", "move all of them to Archive",
    "move everything to Archive"])
def test_several_attached_files_are_meant_together(chat, env, words):
    assert steps(chat(words, RAFT, PAXOS), env) == {RAFT: r"Archive\raft.txt", PAXOS: r"Archive\paxos.md"}


@pytest.mark.parametrize("words,to", [
    ("delete the attachments", {RAFT: "Recycle Bin", PAXOS: "Recycle Bin"}),
    ("add prefix old_", {RAFT: r"Notes\old_raft.txt", PAXOS: r"Notes\old_paxos.md"}),
    ("number them as Trip", {PAXOS: r"Notes\Trip 01.md", RAFT: r"Notes\Trip 02.txt"}),
    ("copy the files to a new folder called AP", {RAFT: r"AP\raft.txt", PAXOS: r"AP\paxos.md"}),
    ("sort by type", {RAFT: r"Notes\Documents\raft.txt", PAXOS: r"Notes\Documents\paxos.md"})])
def test_every_change_takes_all_of_them(chat, env, words, to):
    assert steps(chat(words, RAFT, PAXOS), env) == to


def test_a_rename_of_several_asks_how(chat):
    assert chat("rename", RAFT, PAXOS)["text"] == "How should I rename them?"


@pytest.mark.parametrize("words", ["move the text file to Archive", "move raft.txt to Archive", "move 2 to Archive"])
def test_one_of_them_can_be_picked_out(chat, env, words):
    assert steps(chat(words, RAFT, PAXOS), env) == {RAFT: r"Archive\raft.txt"}


def test_a_number_of_files_that_is_not_the_attached_number_is_not_guessed(chat):
    with pytest.raises(DesktopError, match="You attached 2 files, not 3"):
        chat("move these 3 files to Archive", RAFT, PAXOS)


# --- the user's own words win ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("words,to", [
    ("move other.txt to Archive", {"other.txt": r"Archive\other.txt"}),
    ("rename other.txt to page.txt", {"other.txt": r"Notes\page.txt"}),
    ("move all text files in Archive to Notes", {"old.txt": r"Notes\old.txt", "budget report.txt": r"Notes\budget report.txt"})])
def test_files_named_in_the_words_win_and_the_reply_says_so(chat, env, words, to):
    reply = chat(words, PDF)
    assert steps(reply, env) == to and reply["text"].startswith("You named other files")
    assert "used" not in reply


def test_a_full_path_wins(chat, env):
    path = env.root / "Archive" / "old.txt"
    assert steps(chat(f'move "{path}" to Notes', RAFT), env) == {"old.txt": r"Notes\old.txt"}


@pytest.mark.parametrize("words", ["delete all text files", "move all markdown files to Archive", "move this docx to Archive"])
def test_words_for_other_files_without_a_place_change_nothing(chat, words):
    chat.may_ask = "docx" in words
    reply = chat(words, PDF)
    assert "open" not in reply and chat.coordinator.pending_confirmation() is None


def test_another_file_described_by_its_name_is_never_the_attached_one(chat, env):
    chat.may_ask = True
    assert steps(chat("rename the budget report to X", PDF), env) == {"budget report.txt": r"Archive\X.txt"}


def test_an_attachment_is_used_once(chat):
    chat("move to Archive", RAFT)
    assert chat("delete").get("open", {}).get("kind") != "preview"


def test_nothing_is_changed_before_the_yes_and_only_the_attached_file_then(chat, env):
    view = chat("rename to Graphs-DMS", PDF)["open"]
    assert (env.root / "Notes" / PDF).exists()
    assert chat.desktop.approve(view["id"], view["token"])["open"]["ok"]
    assert sorted(p.name for p in (env.root / "Notes").iterdir()) == ["Graphs-DMS.pdf", "other.txt", PAXOS, RAFT]


@pytest.mark.parametrize("names", [(RAFT,), (RAFT, PAXOS)])
def test_a_reading_by_the_language_model_is_about_the_attached_files_too(env, tmp_path, names):
    llm = LLM(out("task", task="move", search_text="these", destination=str(env.root / "Archive")))
    coordinator = SessionCoordinator(env.db, embedder=env.embedder, background=False, llm=llm,
                                     tasks=TaskService(env.db, make_env(tmp_path)))
    desktop = DesktopSession(coordinator)
    desktop.start()
    view = desktop.folder(str(env.root))
    made = desktop.attach(view["id"], ids(view, *names))
    reply = desktop.ask(f"chuck these into {env.root / 'Archive'} would you", attached=[made["id"]], active=view["id"])
    assert len(llm.calls) == 1 and steps(reply, env) == {name: os.path.join("Archive", name) for name in names}
    coordinator.shutdown()


# --- the words alone ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("words", [
    "move this folder to Archive", "name the files that mention raft", "what is this about?", "which of these mention raft?",
    "move out checklist for the flat", "open source licences", "delete notes about paxos", "find my resume",
    "move R2.1 to Archive", "group theory notes", "move the pdf in Inbox to Archive"])
def test_words_that_do_not_point_at_the_files_are_left_alone(words):
    assert about_files(words, "R5", ("a.txt", "b.md")) == words


def test_the_words_become_the_same_reference_a_user_could_type():
    assert about_files("rename to X", "R5", ("a.txt",)) == "rename R5.1 to X"
    assert about_files("move to Archive", "R5", ("a.txt", "b.md")) == "move these to Archive"
    assert about_files("delete the text files", "R5", ("a.txt", "b.md", "c.txt")) == "delete 1, 3 from R5"
    with pytest.raises(OtherCount):
        about_files("delete the 2 files", "R5", ("a.txt",))


# --- the name of a folder ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("place", ["folder AP", "a folder AP", 'the folder "AP"', "folder called AP", "a new folder AP"])
def test_the_word_folder_is_not_part_of_the_name(chat, env, place):
    chat.may_ask = True  # a folder that is not there: the model may know better
    reply = chat(f"copy to {place}", RAFT)
    if "open" not in reply:  # there is none yet: it offers to make it
        assert reply["choices"] == ["make a new folder called AP"]
        reply = chat("yes")
    assert steps(reply, env) == {RAFT: r"AP\raft.txt"}


def test_an_existing_folder_is_found_and_one_really_called_folder_wins(chat, env):
    assert steps(chat("copy to folder Archive", RAFT), env) == {RAFT: r"Archive\raft.txt"}
    env.write("folder AP/kept.txt", "kept")
    env.index()
    assert steps(chat("copy to folder AP", RAFT), env) == {RAFT: r"folder AP\raft.txt"}
