"""The "/" list itself (application/commands.py): what it offers, and that a command does what its sentence does."""
import pytest

from syami.application.commands import COMMANDS, spoken, suggest
from syami.application.session.router import COMMANDS as KNOWN
from tests.integration.test_desktop_service import ask, coordinator, desktop, env, sources  # noqa: F401  fixtures

FOLDERS = [("Archive", r"C:\W\Archive"), ("My Archive", r"C:\W\Old\My Archive"), ("Notes", r"C:\W\A\Notes"), ("Notes", r"C:\W\B\Notes")]


def test_every_command_offered_is_one_syami_knows():
    assert {c.name for c in COMMANDS} <= set(KNOWN) | {"mascot"}


def test_everyday_commands_first_and_the_rest_by_their_letters():
    assert len(suggest("/", ())["rows"]) == 12 and len(suggest("/", (), chat=False)["rows"]) == len(COMMANDS)
    assert [r["name"] for r in suggest("/mo", ())["rows"]] == ["move", "models"]
    assert suggest("/zz", ()) is None and suggest("either / or", ()) is None and suggest("/undo now", ()) is None


def test_folders_that_begin_with_the_letters_come_first_and_two_of_one_name_are_told_apart():
    picks = suggest("/move notes to self.txt to ar", FOLDERS)["picks"]
    assert [p["insert"] for p in picks] == ["/move notes to self.txt to Archive", "/move notes to self.txt to My Archive"]
    assert [p["insert"] for p in suggest("/copy these to notes", FOLDERS)["picks"]] == [r'/copy these to "C:\W\A\Notes"', r'/copy these to "C:\W\B\Notes"']


@pytest.mark.parametrize("line, said", [
    ("/move all Java files to Archive", "move all Java files to Archive"), ("/duplicates Notes", "find duplicates in Notes"),
    ("/duplicates in Notes", "find duplicates in Notes"), ("/leave-out *.iso", "/exclusions add *.iso"),
    ("/undo", "/undo"), ("/list PDFs", "/list PDFs"), ("move it", "move it")])
def test_a_command_is_read_as_its_sentence(line, said):
    assert spoken(line) == said


def test_the_chat_plans_the_same_change_for_the_command_and_the_sentence(desktop):  # noqa: F811
    slashed, said = ask(desktop, "/move all markdown files to Tools"), ask(desktop, "move all markdown files to Tools")
    assert sources(slashed) == sources(said) == ["paxos.md", "summary.md"]


def test_leave_out_takes_a_folder_by_its_name(desktop):  # noqa: F811
    ask(desktop, "/leave-out Tools")
    assert "Tools" in ask(desktop, "/leave-out")["text"]
