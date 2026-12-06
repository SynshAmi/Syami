"""Preferences and /memory through the session (assistant plan M4, D-110): persistence across restarts, the
commands, explicit instructions (saved vs this session only), the organise_by default, and that previews, reports
and errors are unaffected by style."""
from __future__ import annotations

import io

import pytest

from syami.application import preferences
from syami.application.session.coordinator import (
    MemoryOutcome,
    Message,
    PreferenceOutcome,
    TaskPreviewOutcome,
    TaskQuestionOutcome,
)
from syami.interface.console import make_console
from syami.interface.render import render
from tests.integration.test_interpreter import ScriptedLLM, _task_session, db, folder, turn  # noqa: F401


def shown(outcome) -> str:
    buffer = io.StringIO()
    render(make_console(file=buffer, width=120, color_system=None), outcome)
    return buffer.getvalue()


@pytest.fixture
def start(db, folder, tmp_path):
    """Start (or restart) a session on the same data; the model is scripted and off unless outputs are given."""
    def make(*outputs):
        return _task_session(ScriptedLLM(*outputs, usable=bool(outputs)), db, folder, tmp_path)
    return make


def test_memory_commands_persist_across_a_restart(start):
    session = start()
    empty = turn(session, "/memory")
    assert isinstance(empty, MemoryOutcome) and not empty.memory.values and "Nothing saved yet" in shown(empty)
    assert turn(session, "/memory set reply_length short").note == "Memory updated."
    turn(session, "/memory set organise_by date")
    turn(session, "/memory pause")
    session.shutdown()
    restarted = start()
    memory = turn(restarted, "/memory")
    assert memory.memory.values["reply_length"].value == "short" and memory.memory.values["organise_by"].value == "year"
    assert memory.memory.learning_paused and "paused" in shown(memory)
    assert "you said so" in shown(memory)
    turn(restarted, "/memory resume")
    forgotten = turn(restarted, "/memory forget reply_length")
    assert "reply_length" not in forgotten.memory.values and not forgotten.memory.learning_paused


def test_invalid_memory_commands_change_nothing(start):
    session = start()
    for text in ("/memory set mood happy", "/memory set humour sarcastic", "/memory set humour", "/memory frobnicate"):
        outcome = turn(session, text)
        assert isinstance(outcome, Message) and outcome.error, text
    assert preferences.load().values == {}


def test_clear_needs_a_yes(start):
    session = start()
    turn(session, "/memory set humour off")
    assert turn(session, "/memory clear").code == "memory_clear_confirm"
    assert turn(session, "no").code == "not_done" and preferences.load().values
    turn(session, "/memory clear")
    cleared = turn(session, "yes")
    assert isinstance(cleared, MemoryOutcome) and not cleared.memory.values and not preferences.load().values


def test_from_now_on_is_saved_and_a_one_time_instruction_is_not(start):
    session = start()
    saved = turn(session, "Keep your replies short from now on.")
    assert isinstance(saved, PreferenceOutcome) and "Memory updated" in shown(saved)
    once = turn(session, "Don't joke around.")
    assert isinstance(once, PreferenceOutcome) and once.session_only and "for this session" in shown(once)
    assert session.style()["humour"] == "off" and session.style()["reply_length"] == "short"
    assert "humour" not in preferences.load().values
    session.shutdown()
    restarted = start()
    assert restarted.style()["reply_length"] == "short" and restarted.style()["humour"] == "light"


def test_a_correction_updates_the_saved_value_and_forgetting_stops_it(start):
    session = start()
    turn(session, "/memory set humour playful")
    assert "Which file are we hunting" in shown(turn(session, "hi"))
    turn(session, "actually, be serious")
    assert preferences.load().values["humour"].value == "off"  # a correction of a saved value is saved
    assert shown(turn(session, "hi")).strip() == "Hi. What should I find?"
    turn(session, "/memory forget humour")
    assert shown(turn(session, "hi")).strip() == "Hey. What are we looking for?"  # the default again


def test_language_and_length_shape_the_light_replies(start):
    session = start()
    turn(session, "/memory set language Hinglish")
    assert "Haan" in shown(turn(session, "hi")) and "koi baat nahi" in shown(turn(session, "thanks")).lower()
    turn(session, "/memory set language English")
    turn(session, "/memory set reply_length short")
    about = shown(turn(session, "who are you"))
    assert about.strip().startswith("I'm Syami:") and len(about) < 120


def test_pausing_learning_keeps_saved_preferences_in_force(start):
    session = start()
    turn(session, "/memory set reply_length short")
    turn(session, "/memory pause")
    assert session.style()["reply_length"] == "short"


def test_a_saved_organise_by_answers_only_the_missing_key(start, folder):
    session = start()
    asked = turn(session, f'organise "{folder}"')
    assert isinstance(asked, TaskQuestionOutcome)  # nothing saved: asked
    turn(session, "cancel")
    turn(session, "From now on, organise by month.")
    preview = turn(session, f'organise "{folder}"')
    assert isinstance(preview, TaskPreviewOutcome) and (preview.read_as or "").endswith("by month")
    assert "saved default" in (preview.default_note or "") and "saved default" in shown(preview)
    turn(session, "no")
    explicit = turn(session, f'organise "{folder}" by type')  # the request's own key wins
    assert isinstance(explicit, TaskPreviewOutcome) and explicit.default_note is None
    turn(session, "no")
    assert turn(session, "sort R9").code == "reference_problem"  # other missing information is still reported
    turn(session, "/memory forget organise_by")
    assert isinstance(turn(session, f'organise "{folder}"'), TaskQuestionOutcome)


def test_previews_and_errors_do_not_change_with_style(start, folder):
    session = start()
    plain_preview = shown(turn(session, f'organise "{folder}" by type'))
    turn(session, "no")
    plain_error = shown(turn(session, "/memory set mood x"))
    for text in ("/memory set language Hinglish", "/memory set humour playful", "/memory set reply_length short",
                 "/memory set explanations detailed"):
        turn(session, text)
    assert shown(turn(session, f'organise "{folder}" by type')) == plain_preview
    turn(session, "no")
    assert shown(turn(session, "/memory set mood x")) == plain_error


def test_the_model_sees_the_style_line_only_when_it_differs(start):
    chat = {"kind": "chat", "search_text": None, "task": None, "destination": None, "action": None, "item": None,
            "command": None, "reply": "Hi!", "sort_by": None, "rename": None, "folder": None,
            "needs_clarification": False}
    session = start(chat, chat)
    turn(session, "hey, what can you do for me?")
    llm = session.llm
    assert "Reply style" not in llm.calls[-1][-1]["content"]
    turn(session, "/memory set reply_length short")
    turn(session, "Let's use Hinglish.")
    turn(session, "hey, what can you do for me?")
    assert "Reply style: replies short; language Hinglish." in llm.calls[-1][-1]["content"]
