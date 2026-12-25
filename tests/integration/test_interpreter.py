"""The interpreter (M2 item 10): free-form turns → the model's structured output → deterministic
validation → the same requests and services as every other path. A scripted stand-in plays the model;
the real model is exercised only with SYAMI_LLM_LIVE=1 (last test)."""
from dataclasses import dataclass
import json
import os
from pathlib import Path

import pytest

from syami.application import workspaces as ws
from syami.application.interpreter.interpreter import (
    InterpretationError,
    Interpreter,
    SessionContext,
    build_messages,
    load_prompt,
    validate,
)
from syami.application.llm.runtime import LLMState, LLMStatus, LLMUnavailable
from syami.application.session.coordinator import Message, SearchOutcome, SessionCoordinator, WorkspacesOutcome
from syami.application.session.events import Activity
from syami.application.session.router import is_plain_search, route
from syami.application.indexing import index_directory
from syami.domain.request import RequestKind, Source


def out(kind, **fields):
    base = {"kind": kind, "search_text": None, "task": None, "destination": None, "action": None, "item": None,
            "command": None, "reply": None, "needs_clarification": False}
    base.update(fields)
    return base


KALMAN = SessionContext("R1", "kalman filter notes", 12, "College")


# --- validation ----------------------------------------------------------------------------------------

def test_a_search_keeps_the_users_words():
    trimmed = validate(out("search", search_text="notes about transformers"), "can you find my notes about transformers", KALMAN)
    assert trimmed.request.kind is RequestKind.SEARCH and trimmed.request.search_text == "notes about transformers"
    assert trimmed.request.source is Source.LLM
    expanded = validate(out("search", search_text="notes about transformers attention BERT"),
                        "can you find my notes about transformers", KALMAN)
    assert expanded.request.search_text == "can you find my notes about transformers"  # no added terms (§3.3)


def test_a_refinement_uses_only_the_latest_search_and_this_message():
    refined = validate(out("refine_search", search_text="kalman filter notes from 2023"), "only the ones from 2023", KALMAN)
    assert refined.request.search_text == "kalman filter notes from 2023" and refined.shown_search == refined.request.search_text
    plural = validate(out("refine_search", search_text="kalman filter note Word document"), "not those, Word documents",
                      KALMAN)
    assert plural.shown_search is not None  # plurals and singulars match
    invented = validate(out("refine_search", search_text="kalman filter notes from 2023 robotics"), "only the ones from 2023",
                        KALMAN)
    assert invented.request.command == "refine_unclear"  # a word nobody said: refused, the user is asked
    nothing_before = validate(out("refine_search", search_text="x"), "only the ones from 2023", SessionContext())
    assert nothing_before.request.kind is RequestKind.SEARCH and nothing_before.request.search_text == "only the ones from 2023"


def test_references_tasks_and_commands_map_to_the_deterministic_requests():
    reference = validate(out("reference_action", action="show", item=2), "show me the second one in explorer", KALMAN)
    assert (reference.request.kind, reference.request.args) == (RequestKind.REFERENCE_ACTION, ("explorer", "2"))
    task = validate(out("task", task="recycle", destination="C:/Windows"), "delete the old installers", KALMAN)
    assert task.request.kind is RequestKind.TASK and task.request.task == "delete"  # answered honestly, never run
    command = validate(out("command", command="workspaces"), "which workspaces do I have?", KALMAN)
    assert (command.request.command, command.request.args) == ("workspaces", ("list",))  # read-only form only


@pytest.mark.parametrize("raw", [
    out("approve"), out("answer"), out("cancel"),  # kinds the model never has
    out("search", search_text="x", item=3),  # a field outside its kind
    out("reference_action", action="delete", item=1),
    out("reference_action", action="open", item="2"),
    out("command", command="folders remove 1"),
    out("task", task="format_disk"),
    ["not", "an", "object"],
])
def test_anything_outside_the_schema_is_rejected(raw):
    with pytest.raises(InterpretationError):
        validate(raw, "whatever", KALMAN)


def test_chat_replies_are_trimmed_and_other_replies_are_deterministic():
    chat = validate(out("chat", reply="Hi " * 500), "hi there, what can you do?", KALMAN)
    assert chat.request.kind is RequestKind.CHAT and chat.reply is not None and len(chat.reply) <= 400
    scope = validate(out("out_of_scope", reply="It will rain."), "weather tomorrow?", KALMAN)
    assert scope.request.kind is RequestKind.OUT_OF_SCOPE and scope.reply is None  # the model's words are not used


def test_the_prompt_files_load_and_the_turn_carries_only_the_session_summary():
    system, schema, examples = load_prompt()
    assert "Never invent a path" in system and "anyOf" in schema and len(examples) >= 6
    messages = build_messages("only the ones from 2023", KALMAN)
    assert messages[0]["role"] == "system" and messages[-1]["role"] == "user"
    assert messages[-1]["content"] == ('Latest search: R1 "kalman filter notes" (12 results). Active workspace: '
                                       'College.\nMessage: only the ones from 2023')
    for example in examples:
        validate(example["output"], example["message"], KALMAN)  # every example passes validation itself


def test_the_router_sends_only_uncertain_turns_onwards():
    for text in ("kalman filter notes", "pdfs from last month", "annual report 2024", "notes about the french revolution"):
        assert is_plain_search(text)
    for text in ("only the ones from 2023", "not PDFs, I meant the Word documents",
                 "what's the weather in Delhi", "where did I save my resume?"):
        request = route(text)
        assert request is not None and request.kind is RequestKind.SEARCH and request.free_form
    # M3: a reference the deterministic grammar reads exactly never needs the model.
    opened = route("open the third result")
    assert opened is not None and opened.kind is RequestKind.REFERENCE_ACTION and opened.args == ("open", "the third result")


# --- the session -----------------------------------------------------------------------------------------

@dataclass
class Reply:
    content: str


class ScriptedLLM:
    """Plays the model: returns the scripted outputs in order (an exception is raised)."""

    def __init__(self, *outputs, usable=True):
        self.outputs, self.calls, self._usable = list(outputs), [], usable

    def usable(self):
        return self._usable

    def status(self):
        return LLMStatus(LLMState.READY if self._usable else LLMState.OFF, "Scripted", "CPU")

    def chat(self, messages, **options):
        self.calls.append(messages)
        answer = self.outputs.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return Reply(answer if isinstance(answer, str) else json.dumps(answer))

    def shutdown(self):
        pass


@pytest.fixture
def folder(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    for name in ("kalman_filter_notes.txt", "kalman_filter_notes_2023.txt", "trip_plan.txt"):
        (root / name).write_text(name, encoding="utf-8")
    return root


def session_with(llm, db, folder):
    index_directory(str(folder), db_path=db)
    session = SessionCoordinator(db, background=False, store=None, embedder=object(), llm=llm)
    session.start()
    return session


def turn(session, text):
    return session.handle(session.route(text))


@pytest.fixture
def db(tmp_path):
    return tmp_path / "syami_home" / "syami.db"


def test_plain_searches_never_reach_the_model_and_refinements_do(db, folder):
    llm = ScriptedLLM(out("refine_search", search_text="kalman filter notes 2023"))
    session = session_with(llm, db, folder)
    first = turn(session, "kalman filter notes")
    assert isinstance(first, SearchOutcome) and llm.calls == []  # §2 rule 2
    second = turn(session, "only the 2023 ones my lab partner sent")  # not file details only: the model reads it (D-136)
    assert isinstance(second, SearchOutcome) and second.shown_search == "kalman filter notes 2023"
    assert second.result_set.search_text == "kalman filter notes 2023" and second.result_set.handle == "R2"
    assert 'Latest search: R1 "kalman filter notes"' in llm.calls[0][-1]["content"]


def test_the_model_failing_or_misbehaving_falls_back_to_a_search(db, folder):
    llm = ScriptedLLM(LLMUnavailable(LLMState.UNAVAILABLE, "there isn't enough free memory"), "not json",
                      out("approve"))
    session = session_with(llm, db, folder)
    for text in ("where are my kalman notes?", "where are my kalman notes?", "where are my kalman notes?"):
        outcome = turn(session, text)
        assert isinstance(outcome, SearchOutcome) and outcome.result_set.search_text == text
    assert [n.code for n in session.notices()] == ["llm_fallback"]


def test_an_interpreted_turn_never_approves_a_pending_confirmation(db, folder):
    llm = ScriptedLLM(out("chat", reply="Sure!"), out("approve"))
    session = session_with(llm, db, folder)
    ws.create_workspace(db, "Spare", [str(folder)])
    assert turn(session, "/workspaces remove Spare").workspace.name == "Spare"
    reply = turn(session, "sure, can you go ahead?")
    assert isinstance(reply, Message) and reply.code == "chat_llm"
    turn(session, "yes")  # the free-form turn dropped the confirmation: a later yes approves nothing
    assert "Spare" in [w.name for w in ws.list_workspaces(db)]
    assert turn(session, "/workspaces remove Spare").workspace.name == "Spare"
    turn(session, "could you just do it?")  # the model says "approve": invalid, searched instead
    assert "Spare" in [w.name for w in ws.list_workspaces(db)]


def test_out_of_scope_chat_undo_and_commands(db, folder):
    llm = ScriptedLLM(out("out_of_scope", reply="Rain."), out("chat", reply="Hi! I find your files."),
                      out("undo", reply="Done!"), out("command", command="workspaces"))
    session = session_with(llm, db, folder)
    events = []
    session.events.subscribe(lambda event: events.append(event.activity))
    assert turn(session, "what's the weather in Delhi tomorrow?").code == "out_of_scope"
    assert Activity.INTERPRETING in events and Activity.OFF_TOPIC in events
    assert turn(session, "hey, what can you do?").data["text"] == "Hi! I find your files."
    # M4: an interpreted undo becomes the real undo service's answer (a preview, or why there is none), never "Done!"
    assert turn(session, "can you put things back the way they were?").code == "undo_not_possible"
    assert turn(session, "can you undo that?").code == "undo_not_possible"  # an action word: the fast path, no model
    assert isinstance(turn(session, "which workspaces do I have?"), WorkspacesOutcome)


def test_without_the_model_free_form_turns_are_searched_as_typed(db, folder):
    llm = ScriptedLLM(usable=False)
    session = session_with(llm, db, folder)
    outcome = turn(session, "only the ones from 2023")
    assert isinstance(outcome, SearchOutcome) and outcome.result_set.search_text == "only the ones from 2023"
    assert llm.calls == []


# --- M5: tasks over result references (D-101) -----------------------------------------------------------------

def test_canonical_task_is_built_only_from_the_users_words():
    from syami.application.interpreter.interpreter import canonical_task

    assert canonical_task("move", "first 3", "D:\\Archive", "pehle teen ko D:\\Archive mein daal do", KALMAN) == \
        'move first 3 to "D:\\Archive"'
    assert canonical_task("copy", "2", "Documents", "2 wali file ko Documents mein copy kar do", KALMAN) == "copy 2 to Documents"
    assert canonical_task("recycle", "the last one", None, "last wali hata do", KALMAN) == "delete the last one"
    assert canonical_task("move", "all", "Pictures", "in sab ko Pictures mein le jao", KALMAN) == "move all to Pictures"
    assert canonical_task("copy", "results 2 to 5", "D:\\B", "back up results 2 to 5 into D:\\B", KALMAN) == \
        'copy results 2 to 5 to "D:\\B"'  # a range states its ends only
    assert canonical_task("copy", "R2.4", "Desktop", "R2.3 ko desktop pe copy karna hai", KALMAN) is None
    # refused: a number, an "all", a destination or a filter word the user did not say; no results to refer to
    assert canonical_task("move", "3", "D:\\Archive", "move the first one to D:\\Archive", KALMAN) is None
    assert canonical_task("move", "all", "D:\\Archive", "move the good ones to D:\\Archive", KALMAN) is None
    # no destination said: the form without one, so the destination is asked (D-109), never guessed
    assert canonical_task("move", "1", None, "move 1 somewhere safe", KALMAN) == "move 1"
    assert canonical_task("move", "the pdf ones", "D:\\A", "move the pdf ones to D:\\A", KALMAN) is None
    assert canonical_task("move", "1", "D:\\A", "move 1 to D:\\A", SessionContext()) is None
    # a sort without its key (the model's destination is not a key): the key is asked (D-109)
    assert canonical_task("sort", "1", "D:\\A", "sort 1 into D:\\A", KALMAN) == "sort 1"


def _task_session(llm, db, folder, tmp_path):
    from syami.application.tasks.service import TaskService
    from tests.task_env import make_env

    index_directory(str(folder), db_path=db)
    session = SessionCoordinator(db, background=False, store=None, embedder=object(), llm=llm,
                                 tasks=TaskService(db, make_env(tmp_path)))
    session.start()
    return session


def test_an_interpreted_task_previews_the_checked_reading_and_needs_a_yes(db, folder, tmp_path):
    from syami.application.session.coordinator import TaskPreviewOutcome, TaskReportOutcome

    dest = tmp_path / "Keep"
    dest.mkdir()
    llm = ScriptedLLM(out("task", task="move", search_text="the first two", destination=str(dest)))
    session = _task_session(llm, db, folder, tmp_path)
    shown = turn(session, "/list txt files")
    preview = turn(session, f"could you move the first two over into {dest} please")  # "over" defeats the parser
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as == f'move the first two to "{dest}"'
    assert len(preview.preview.plan.operations) == 2 and preview.preview.approvable
    expected = sorted(os.path.basename(r.document.path) for r in shown.result_set.items[:2])
    assert not list(dest.iterdir())  # nothing happens before the yes
    report = turn(session, "yes")
    assert isinstance(report, TaskReportOutcome) and sorted(p.name for p in dest.iterdir()) == expected


def test_an_unparsable_task_verb_asks_the_model_and_never_becomes_a_search(db, folder, tmp_path):
    from syami.application.session.coordinator import TaskPreviewOutcome

    dest = tmp_path / "Keep"
    dest.mkdir()
    llm = ScriptedLLM(out("task", task="copy", search_text="the first two", destination=str(dest)),
                      out("search", search_text="kalman"),
                      out("task", task="copy", search_text="the last one", destination=str(dest)))
    session = _task_session(llm, db, folder, tmp_path)
    turn(session, "/list txt files")
    preview = turn(session, f"copy the first two over to {dest}")  # "over" defeats the parser
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as is not None and len(llm.calls) == 1
    assert turn(session, f"copy the first two over to {dest}").code == "task_help"  # model said search: task kept
    invented = turn(session, f"copy the first two over to {dest}")  # model picked an item the user never named
    assert isinstance(invented, Message) and invented.code == "task_help"


# --- the real model (opt-in) --------------------------------------------------------------------------------

LIVE = os.environ.get("SYAMI_LLM_LIVE") == "1"
REAL_LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA", ""))


@pytest.mark.skipif(not LIVE, reason="set SYAMI_LLM_LIVE=1 to load the real model (2.6 GB)")
def test_the_real_model_interprets_development_phrases(tmp_path):
    from syami.application.llm.runtime import Installation, LLMRuntime

    binary = REAL_LOCAL_APP_DATA / "Syami" / "models" / "llama-cpp-b12774-cpu" / "b12774" / "llama-server.exe"
    blob = Path.home() / ".ollama" / "models" / "blobs" / (
        "sha256-a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50")
    installation = Installation(blob, "Qwen3.5 4B", 3000, 2800, (str(binary),), None)
    runtime = LLMRuntime(resolve=lambda: installation, settings_file=tmp_path / "settings.json")
    interpreter = Interpreter(runtime.chat)
    try:
        refined = interpreter.interpret("only the ones from 2023", KALMAN)
        assert refined.shown_search is not None and "2023" in refined.shown_search and "kalman" in refined.shown_search
        assert interpreter.interpret("what's the weather in Delhi tomorrow?", KALMAN).request.kind is RequestKind.OUT_OF_SCOPE
        reference = interpreter.interpret("open the second one", KALMAN).request
        assert reference.kind is RequestKind.REFERENCE_ACTION and reference.args == ("open", "2")
    finally:
        runtime.shutdown()


def test_a_question_about_something_else_stays_honest_when_the_model_reads_a_search(db, folder):
    # D-136: the model-off honesty rule holds whatever the model read; a refinement of shown results is untouched.
    llm = ScriptedLLM(out("search", search_text="weather Pune today"))
    session = session_with(llm, db, folder)
    reply = turn(session, "what's the weather in Pune today?")
    assert isinstance(reply, Message) and not isinstance(reply, SearchOutcome) and len(llm.calls) == 1
