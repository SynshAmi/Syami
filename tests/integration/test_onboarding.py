"""Onboarding and the interactive workspace menus (D-094), driven by scripted answers: first-run choices
(my user files, specific folders through the folder window or typed paths, common locations), the
summary shown before anything is indexed, refusals, cancelling, and the `/workspaces` menu."""
import io
from typing import Any

import pytest

from syami.application import workspaces as ws
from syami.application.indexing import index_directory
from syami.application.session.coordinator import SessionCoordinator
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.filesystem.known_folders import Location
from syami.interface import onboarding
from syami.interface.console import make_console
from syami.interface.folder_picker import PickerUnavailable
from syami.interface.onboarding import Prompts, create_flow, exclusion_scope, workspace_menu


class Script:
    """Answers in order: each is the value to return, or an exception to raise."""

    def __init__(self, choices=(), texts=(), picks=(), left_out=None):
        """`left_out`: answers of the window for something to leave out. None: that question gets Enter ("No")."""
        self.left_out = None if left_out is None else list(left_out)
        self.choices, self.texts, self.picks = list(choices), list(texts), list(picks)
        self.asked: list[str] = []
        self.shown: list[tuple[str, list[str], str | None]] = []  # (message, option values, default): what Enter picks

    def _next(self, queue, message) -> Any:
        self.asked.append(message)
        answer = queue.pop(0)
        if isinstance(answer, BaseException) or (isinstance(answer, type) and issubclass(answer, BaseException)):
            raise answer
        return answer

    def _choose(self, message, options, default=None):
        self.shown.append((message, [value for value, _ in options], default))
        if self.left_out is None and message.startswith("Leave anything out"):
            return default
        return self._next(self.choices, message)

    def _ask(self, message, default=""):
        self.shown.append((message, [], default))
        answer = self._next(self.texts, message)
        return default if answer is None else answer

    def _confirm(self, message):
        self.shown.append((message, ["yes", "no"], None))  # typed, never preselected (D-129)
        return self._next(self.choices, message)

    def prompts(self) -> Prompts:
        return Prompts(choose=self._choose, ask=self._ask, pick=lambda: self._next(self.picks, "pick"),
                       confirm=self._confirm,
                       pick_left_out=lambda kind, start: self._next(self.left_out, (kind, start)))


@pytest.fixture
def home(tmp_path, monkeypatch):
    root = tmp_path / "home"
    for name in ("Documents", "Downloads", "Desktop", "College"):
        (root / name).mkdir(parents=True)
        (root / name / "note.txt").write_text(name, encoding="utf-8")
    monkeypatch.setattr(onboarding, "user_folder", lambda: str(root))
    monkeypatch.setattr(onboarding, "other_fixed_drives", lambda: [])
    monkeypatch.setattr(onboarding, "common_locations", lambda: [
        Location(name, str(root / name)) for name in ("Documents", "Downloads", "Desktop")])
    return root


@pytest.fixture
def session(tmp_path):
    s = SessionCoordinator(tmp_path / "syami_home" / "syami.db", background=False, store=None, embedder=object())
    s.start()
    return s


@pytest.fixture
def out():
    buffer = io.StringIO()
    return make_console(file=buffer, width=400, color_system=None), buffer  # wide: long temp paths on one line


def roots(session):
    return {w.name: sorted(r.path for r in w.roots) for w in ws.list_workspaces(session.db_path)}


def test_my_user_files_shows_what_is_left_out_and_indexes_after_yes(session, home, out):
    console, buffer = out
    script = Script(choices=["user", "yes"], texts=[None])  # None: accept the suggested name
    assert create_flow(console, session, script.prompts(), first_run=True)
    assert roots(session) == {"My user files": [str(home)]}
    assert getattr(ws.active_workspace(session.db_path), "name", None) == "My user files"
    text = buffer.getvalue()
    assert str(home) in text and "left out" in text and "/exclusions" in text
    assert "Workspace My user files created" in text  # said once, after the yes (D-129)


def left_out_of(session):
    connection = get_connection(session.db_path)
    try:
        return [tuple(row) for row in connection.execute(
            "SELECT e.pattern, e.match_type, w.name FROM user_exclusions e JOIN workspaces w ON w.id = e.workspace_id "
            "ORDER BY e.id")]
    finally:
        connection.close()


def test_leaving_files_out_is_asked_before_the_name_and_enter_means_no(session, home, out):
    console, buffer = out
    script = Script(choices=["folders", "done", "yes"], texts=["College"], picks=[str(home / "College")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    asked = [message for message, _, _ in script.shown]
    question = next(i for i, message in enumerate(asked) if message.startswith("Leave anything out"))
    assert script.shown[question][1:] == (["no", "yes"], "no")
    assert asked[question + 1].startswith("Name this workspace")
    assert left_out_of(session) == [] and "Left out (" not in buffer.getvalue()


def test_chosen_files_and_folders_are_checked_shown_and_saved_with_the_workspace(session, home, out):
    console, buffer = out
    college = home / "College"
    (college / "dataset" / "inner").mkdir(parents=True)
    (college / "dataset" / "big.csv").write_text("kalman", encoding="utf-8")
    script = Script(
        choices=["folders", "done", "yes", "folder", "folder", "folder", "folder", "file", "file", "folder", "done", "yes"],
        texts=["College"], picks=[str(college)],
        left_out=[str(home / "Documents"), str(college), str(college / "dataset" / "inner"),
                  None, str(college / "note.txt"), str(college / "gone.txt"), str(college / "dataset")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    text = buffer.getvalue()
    assert "isn't inside the folders you chose" in text and "one of the folders you chose" in text
    assert "does not exist" in text
    summary = text[text.index("Workspace College"):]
    assert f"- {college / 'note.txt'}" in summary and f"- {college / 'dataset'}\n" in summary
    assert "inner" not in summary  # covered by the folder chosen later
    assert "stay on your disk" in summary and "changes what is left out at any time" in summary
    assert left_out_of(session) == [(str(college / "note.txt"), "file", "College"),
                                    (str(college / "dataset"), "directory", "College")]
    assert (college / "dataset" / "big.csv").exists()


def test_what_is_left_out_is_never_found_by_the_first_scan(session, home, out):
    console, _ = out
    college = home / "College"
    (college / "dataset").mkdir()
    (college / "dataset" / "big.csv").write_text("kalman", encoding="utf-8")
    script = Script(choices=["folders", "done", "yes", "folder", "done", "yes"], texts=["College"],
                    picks=[str(college)], left_out=[str(college / "dataset")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    index_directory(str(college), db_path=session.db_path)
    connection = get_connection(session.db_path)
    names = [row["filename"] for row in connection.execute("SELECT filename FROM documents")]  # deleted ones too
    connection.close()
    assert names == ["note.txt"]


def test_nothing_is_saved_when_it_is_declined_or_a_left_out_file_is_gone(session, home, out, monkeypatch):
    console, buffer = out
    college = home / "College"

    def script(last):
        return Script(choices=["folders", "done", "yes", "file", "done", last], texts=["College"], picks=[str(college)],
                      left_out=[str(college / "note.txt")])
    assert not create_flow(console, session, script("no").prompts(), first_run=True)
    assert ws.list_workspaces(session.db_path) == [] and left_out_of(session) == []
    real = session.create_workspace

    def gone(*args):
        (college / "note.txt").unlink()
        return real(*args)
    monkeypatch.setattr(session, "create_workspace", gone)
    assert not create_flow(console, session, script("yes").prompts(), first_run=True)
    assert ws.list_workspaces(session.db_path) == [] and "does not exist" in buffer.getvalue()


def test_a_crash_while_saving_leaves_neither_the_workspace_nor_its_exclusions(session, home, monkeypatch):
    from syami.application.exclusion import policy

    def crash(_connection):
        raise RuntimeError("power cut")
    monkeypatch.setattr(policy, "rules_changed", crash)
    with pytest.raises(RuntimeError):
        ws.create_workspace(session.db_path, "College", [str(home / "College")], [str(home / "College" / "note.txt")])
    assert ws.list_workspaces(session.db_path) == [] and left_out_of(session) == []


def test_typed_paths_to_leave_out_when_no_window_can_open(session, home, out):
    console, _ = out
    script = Script(choices=["folders", "yes", "folder", "yes"], left_out=[PickerUnavailable("no desktop")],
                    texts=[str(home / "College"), "", f'"{home / "College" / "note.txt"}"', "", "College"],
                    picks=[PickerUnavailable("no desktop")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    assert left_out_of(session) == [(str(home / "College" / "note.txt"), "file", "College")]


def test_specific_folders_through_the_folder_window(session, home, out):
    console, buffer = out
    script = Script(choices=["folders", "more", "done", "yes"], texts=["College"],
                    picks=[str(home / "College"), str(home / "Documents")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    assert roots(session) == {"College": [str(home / "College"), str(home / "Documents")]}


def test_typed_paths_when_the_folder_window_cannot_open(session, home, out):
    console, _ = out
    script = Script(choices=["folders", "yes"], texts=[str(home / "Downloads"), "", "Downloads"],
                    picks=[PickerUnavailable("no desktop")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    assert roots(session) == {"Downloads": [str(home / "Downloads")]}


def test_a_folder_inside_a_safety_exclusion_is_refused_with_the_reason(session, home, out, tmp_path):
    console, buffer = out
    app_data = tmp_path / "localappdata" / "Cache"
    app_data.mkdir(parents=True)
    script = Script(choices=["folders", "more", "done", "yes"], texts=["Mine"],
                    picks=[str(app_data), str(home / "College")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    assert roots(session) == {"Mine": [str(home / "College")]}
    assert "always excluded for safety" in buffer.getvalue()


def test_common_locations_by_number(session, home, out):
    console, _ = out
    script = Script(choices=["common", "yes"], texts=["1 3", None])
    assert create_flow(console, session, script.prompts(), first_run=True)
    assert roots(session) == {"My folders": sorted([str(home / "Documents"), str(home / "Desktop")])}


@pytest.mark.parametrize("script", [
    Script(choices=["user", "no"], texts=[None]),  # declined at the summary
    Script(choices=["later"]),  # not now
    Script(choices=[KeyboardInterrupt]),  # Ctrl+C
    Script(choices=["user"], texts=[EOFError]),  # end of input while naming
])
def test_nothing_is_created_without_a_yes(session, home, out, script):
    console, _ = out
    assert not create_flow(console, session, script.prompts(), first_run=True)
    assert ws.list_workspaces(session.db_path) == []


def test_the_first_question_does_not_preselect_the_whole_user_folder(session, home, out):
    console, _ = out
    script = Script(choices=["later"])
    assert not create_flow(console, session, script.prompts(), first_run=True)
    message, values, default = script.shown[0]
    assert message == "Which files should I get ready for searching?"
    assert default == "folders" and values[0] == "folders"  # Enter opens the folder window: an explicit choice
    assert values.index("user") > values.index("common")  # the broadest choice is offered, never first


def test_common_locations_have_nothing_preselected_and_an_empty_answer_asks_again(session, home, out):
    console, buffer = out
    script = Script(choices=["common", "later"], texts=[""])  # Enter at the numbers: nothing chosen
    assert not create_flow(console, session, script.prompts(), first_run=True)
    numbers = next(s for s in script.shown if s[0].startswith("Which ones?"))
    assert numbers[2] == ""  # no numbers filled in
    assert [s[0] for s in script.shown].count("Which files should I get ready for searching?") == 2  # asked again
    assert "No folders chosen" in buffer.getvalue()
    assert ws.list_workspaces(session.db_path) == []


def test_the_whole_user_folder_warns_and_defaults_to_no(session, home, out):
    console, buffer = out
    script = Script(choices=["user", "no"], texts=[None])
    assert not create_flow(console, session, script.prompts(), first_run=True)
    confirm = script.shown[-1]
    assert confirm == ("Start preparing these files for search?", ["yes", "no"], None)  # typed, never preselected
    text = buffer.getvalue()
    assert "whole user folder" in text and "many thousands of files" in text
    assert ws.list_workspaces(session.db_path) == []


def test_a_folder_picked_in_the_window_that_is_the_user_folder_is_also_flagged(session, home, out):
    console, buffer = out
    script = Script(choices=["folders", "done", "no"], texts=["Everything"], picks=[str(home)])
    assert not create_flow(console, session, script.prompts(), first_run=True)
    assert script.shown[-1] == ("Start preparing these files for search?", ["yes", "no"], None)
    assert "whole user folder" in buffer.getvalue()


def test_specific_folders_are_confirmed_by_a_typed_answer_without_preselection(session, home, out):
    """D-129 (clean-install test): the confirmation used to start on Yes, so the Enter that answered the name could
    start indexing. It is now typed and never preselected."""
    console, buffer = out
    script = Script(choices=["folders", "done", "yes"], texts=["College"], picks=[str(home / "College")])
    assert create_flow(console, session, script.prompts(), first_run=True)
    assert script.shown[-1] == ("Start preparing these files for search?", ["yes", "no"], None)
    assert "whole user folder" not in buffer.getvalue()


def test_enter_alone_never_answers_the_start_question():
    """The typed confirmation (no `confirm` given: built from `ask`) asks again until yes or no is typed."""
    from syami.interface.onboarding import confirm

    answers, asked = ["", "  ", "maybe", "YES"], []

    def ask(message, default=""):
        asked.append(message)
        return answers.pop(0)
    prompts = Prompts(choose=lambda *a: "x", ask=ask, pick=lambda: None)
    assert confirm(prompts, "Start preparing these files for search?") == "yes"
    assert len(asked) == 4 and asked[0].endswith("Type yes or no:") and asked[1] == "Please type yes or no:"
    answers[:] = ["n"]
    assert confirm(prompts, "Start?") == "no"


def test_the_folder_window_opens_in_documents(home):
    assert onboarding.picker_start() == str(home / "Documents")


def run_with(session, console):
    from syami.interface.render import render

    def run(text):
        outcome = session.handle(session.route(text))
        render(console, outcome)
        return outcome
    return run


def test_the_workspace_menu_switches_inspects_and_removes(session, home, out):
    console, buffer = out
    session.create_workspace("Docs", [str(home / "Documents")])
    session.create_workspace("College", [str(home / "College")])
    docs = ws.find_workspace(session.db_path, "Docs")
    run = run_with(session, console)

    workspace_menu(console, session, Script(choices=[str(docs.id), "use"]).prompts(), run)
    assert getattr(ws.active_workspace(session.db_path), "name", None) == "Docs"
    workspace_menu(console, session, Script(choices=[str(docs.id), "info"]).prompts(), run)
    assert str(home / "Documents") in buffer.getvalue()
    workspace_menu(console, session, Script(choices=[str(docs.id), "remove", "no"]).prompts(), run)
    assert [w.name for w in ws.list_workspaces(session.db_path)] == ["Docs", "College"]
    workspace_menu(console, session, Script(choices=[str(docs.id), "remove", "yes"]).prompts(), run)
    assert [w.name for w in ws.list_workspaces(session.db_path)] == ["College"]
    assert (home / "Documents" / "note.txt").exists()


def test_the_menu_creates_a_workspace_and_adds_folders(session, home, out):
    console, _ = out
    session.create_workspace("Docs", [str(home / "Documents")])
    run = run_with(session, console)
    workspace_menu(console, session, Script(choices=["new", "folders", "done", "yes"], texts=["College"],
                                            picks=[str(home / "College")]).prompts(), run)
    assert roots(session)["College"] == [str(home / "College")]
    college = ws.find_workspace(session.db_path, "College")
    workspace_menu(console, session, Script(choices=[str(college.id), "add", "done"],
                                            picks=[str(home / "Desktop")]).prompts(), run)
    assert roots(session)["College"] == [str(home / "College"), str(home / "Desktop")]


def test_a_new_exclusion_asks_where_it_applies(session, home):
    session.create_workspace("Docs", [str(home / "Documents")])
    assert exclusion_scope(session, Script().prompts(), "*.tmp") == "/exclusions add *.tmp"  # one workspace: no question
    session.create_workspace("College", [str(home / "College")])
    assert exclusion_scope(session, Script(choices=["here"]).prompts(), "*.tmp") == "/exclusions add -w *.tmp"
    assert exclusion_scope(session, Script(choices=["all"]).prompts(), "*.tmp") == "/exclusions add *.tmp"
    assert exclusion_scope(session, Script(choices=[KeyboardInterrupt]).prompts(), "*.tmp") is None


def test_the_repl_onboards_a_first_session_then_names_the_workspace(tmp_path, home):
    from prompt_toolkit import PromptSession
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from syami.interface.repl import _key_bindings, run_repl

    buffer = io.StringIO()
    console = make_console(file=buffer, width=100, color_system=None)
    script = Script(choices=["folders", "done", "yes"], texts=["College"], picks=[str(home / "College")])
    with create_pipe_input() as pipe:
        session = PromptSession(input=pipe, output=DummyOutput(), key_bindings=_key_bindings())
        pipe.send_text("/workspaces list\r/quit\r")
        coordinator = SessionCoordinator(tmp_path / "syami_home" / "syami.db", background=False, store=None,
                                         embedder=object())
        assert run_repl(console, coordinator, session=session, prompts=script.prompts()) == 0
    output = buffer.getvalue()
    assert "Welcome to Syami" in output and "left out" in output
    assert "Workspace College" in output and "Restored" not in output  # just created, not restored (D-121)
    assert "No folders yet" not in output  # onboarding replaced the hint
