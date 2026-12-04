"""Onboarding and the interactive workspace menus (D-094), driven by scripted answers: first-run choices
(my user files, specific folders through the folder window or typed paths, common locations), the
summary shown before anything is indexed, refusals, cancelling, and the `/workspaces` menu."""
import io
from typing import Any

import pytest

from syami.application import workspaces as ws
from syami.application.session.coordinator import SessionCoordinator
from syami.infrastructure.filesystem.known_folders import Location
from syami.interface import onboarding
from syami.interface.console import make_console
from syami.interface.folder_picker import PickerUnavailable
from syami.interface.onboarding import Prompts, create_flow, exclusion_scope, workspace_menu


class Script:
    """Answers in order: each is the value to return, or an exception to raise."""

    def __init__(self, choices=(), texts=(), picks=()):
        self.choices, self.texts, self.picks = list(choices), list(texts), list(picks)
        self.asked: list[str] = []

    def _next(self, queue, message) -> Any:
        self.asked.append(message)
        answer = queue.pop(0)
        if isinstance(answer, BaseException) or (isinstance(answer, type) and issubclass(answer, BaseException)):
            raise answer
        return answer

    def prompts(self) -> Prompts:
        return Prompts(choose=lambda message, options, default=None: self._next(self.choices, message),
                       ask=lambda message, default="": (lambda a: default if a is None else a)(
                           self._next(self.texts, message)),
                       pick=lambda: self._next(self.picks, "pick"))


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
    assert str(home) in text and "Always left out" in text and ".env files" in text and "never downloaded" in text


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
    assert "Welcome to Syami" in output and "Always left out" in output
    assert "Workspace: College" in output
    assert "No folders yet" not in output  # onboarding replaced the hint
