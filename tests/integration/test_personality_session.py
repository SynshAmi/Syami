"""Custom personality through the session (D-111), with a scripted model: one model call per description, the
session/saved lifecycle, precedence with M4 preferences, failures keeping the previous personality, and no effect on
tasks, previews or errors."""
from __future__ import annotations

import io

import pytest

from syami.application import preferences
from syami.application.llm.runtime import LLMState, LLMUnavailable
from syami.application.session.coordinator import (
    MemoryOutcome,
    Message,
    PersonalityOutcome,
    TaskPreviewOutcome,
)
from syami.interface.console import make_console
from syami.interface.render import render
from tests.integration.test_interpreter import ScriptedLLM, _task_session, db, folder, turn  # noqa: F401


def profile(**traits):
    base = {"understood": True, "tone": None, "formality": None, "expressiveness": None, "humour": None,
            "reply_length": None, "explanations": None, "challenge": None, "patient": None}
    base.update(traits)
    return base


CHAT = {"kind": "chat", "search_text": None, "task": None, "destination": None, "action": None, "item": None,
        "command": None, "reply": "Sure.", "sort_by": None, "rename": None, "folder": None, "needs_clarification": False}
MENTOR = profile(tone="direct", humour="off", challenge=True)
PLAYFUL = profile(humour="playful", expressiveness="expressive")


def shown(outcome) -> str:
    buffer = io.StringIO()
    render(make_console(file=buffer, width=140, color_system=None), outcome)
    return buffer.getvalue()


@pytest.fixture
def start(db, folder, tmp_path):
    def make(*outputs, usable=True):
        return _task_session(ScriptedLLM(*outputs, usable=usable), db, folder, tmp_path)
    return make


def last_context(session) -> str:
    return session.llm.calls[-1][-1]["content"]


def test_a_description_is_read_once_and_shapes_later_replies(start):
    session = start(MENTOR, CHAT, CHAT)
    set_ = turn(session, "For this chat, act like a strict mentor. Challenge my assumptions and don't sugarcoat things.")
    assert isinstance(set_, PersonalityOutcome) and set_.action == "set"
    assert "direct" in shown(set_) and "challenges your assumptions" in shown(set_)
    assert len(session.llm.calls) == 1
    turn(session, "hey, can you tell me what you do?")
    turn(session, "hey, could you remind me what you do?")
    assert len(session.llm.calls) == 3  # one call per reply; the personality is not read again
    assert "direct, frank tone" in last_context(session) and "question the user's assumptions" in last_context(session)
    assert "no humour" in last_context(session)
    assert preferences.load().personality is None  # never saved by itself


def test_replace_reset_and_restart(start):
    session = start(MENTOR, PLAYFUL, CHAT)
    turn(session, "be a strict mentor")
    replaced = turn(session, "Change your personality to be more playful")
    assert replaced.profile.values() == {"humour": "playful", "expressiveness": "expressive"}
    assert session.style()["humour"] == "playful" and "tone" not in session.style()
    reset = turn(session, "Go back to your normal personality")
    assert reset.action == "reset" and session.style()["humour"] == "light"
    session.shutdown()
    assert start(CHAT).style() == preferences.effective(preferences.Memory())  # a restart has no session personality


def test_saving_needs_a_yes_and_the_saved_default_comes_back(start):
    session = start(MENTOR)
    turn(session, "act like a strict mentor")
    asked = turn(session, "From now on, always behave this way")
    assert asked.asking_to_save and "Type yes" in shown(asked)
    assert turn(session, "no").code == "not_done" and preferences.load().personality is None
    turn(session, "From now on, always behave this way")
    saved = turn(session, "yes")
    assert isinstance(saved, PersonalityOutcome) and preferences.load().personality is not None
    session.shutdown()
    restarted = start(CHAT)
    assert restarted.style()["tone"] == "direct"  # the saved default applies in a new chat
    turn(restarted, "Go back to your normal personality")
    assert "tone" not in restarted.style()  # normal for this chat, saved default kept
    assert preferences.load().personality is not None
    restored = turn(restarted, "Use my usual personality")
    assert restored.action == "restore" and restarted.style()["tone"] == "direct"
    memory = turn(restarted, "/memory")
    assert isinstance(memory, MemoryOutcome) and "Saved personality: direct" in shown(memory)
    turn(restarted, "/memory forget personality")
    assert preferences.load().personality is None and "tone" not in restarted.style()


def test_from_now_on_with_a_description_applies_it_and_asks_to_save(start):
    session = start(profile(tone="warm", patient=True))
    outcome = turn(session, "From now on, be a patient teacher")
    assert outcome.action == "set" and outcome.asking_to_save and session.style()["patient"] is True
    assert preferences.load().personality is None
    turn(session, "yes")
    assert preferences.load().personality.flags == ("patient",)


def test_save_without_a_personality_and_restore_without_a_saved_one(start):
    session = start()
    assert turn(session, "From now on, always behave this way").action == "nothing_to_save"
    assert "haven't saved" in shown(turn(session, "Use my usual personality"))


@pytest.mark.parametrize("bad", [profile(understood=False), profile(tone="angry"), "not json",
                                 LLMUnavailable(LLMState.UNAVAILABLE, "the runtime stopped")])
def test_a_failed_reading_keeps_the_previous_personality(start, bad):
    session = start(MENTOR, bad)
    turn(session, "be a strict mentor")
    failed = turn(session, "act like a pirate captain")
    assert failed.action == "failed" and "kept my current personality" in shown(failed)
    assert session.style()["tone"] == "direct"


def test_without_the_model_nothing_changes(start):
    session = start(usable=False)
    outcome = turn(session, "be a strict mentor")
    assert outcome.action == "needs_model" and "tone" not in session.style()


def test_personality_and_m4_preferences(start):
    session = start(PLAYFUL, CHAT, CHAT)
    turn(session, "/memory set humour off")
    turn(session, "/memory set language Hinglish")
    turn(session, "be witty and playful")
    assert session.style()["humour"] == "playful" and session.style()["language"] == "Hinglish"
    turn(session, "don't joke around")  # a newer one-time instruction wins over the personality
    assert session.style()["humour"] == "off"
    turn(session, "/memory set reply_length detailed")
    turn(session, "briefly, what can you do for me?")  # the message's own length wins
    assert "Length for this reply: short." in last_context(session)


def test_personality_never_reaches_tasks_previews_or_errors(start, folder):
    session = start(PLAYFUL)
    plain_preview = shown(turn(session, f'organise "{folder}" by type'))
    turn(session, "no")
    plain_error = shown(turn(session, "move 9 to D:\\Nowhere"))
    turn(session, "for this chat, be witty, playful and expressive")
    preview = turn(session, f'organise "{folder}" by type')
    assert isinstance(preview, TaskPreviewOutcome) and shown(preview) == plain_preview
    turn(session, "no")
    error = turn(session, "move 9 to D:\\Nowhere")
    assert isinstance(error, Message) and shown(error) == plain_error
    assert len(session.llm.calls) == 1  # the task path made no model call for the personality
