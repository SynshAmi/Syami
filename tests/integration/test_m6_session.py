"""M6 (D-116): the persona's light turns: short cautious general-knowledge answers with a redirect, a gentle tease after
several off-topic turns, and style instructions read by the model (saved only with "from now on"). A scripted
stand-in plays the model. Files, previews and errors are never affected."""
from __future__ import annotations

import io

import pytest

from syami.application import preferences
from syami.application.interpreter.interpreter import InterpretationError, SessionContext, general_answer, validate
from syami.application.session.coordinator import Message, PreferenceOutcome, SearchOutcome, TaskPreviewOutcome
from syami.interface.console import make_console
from syami.interface.render import render
from tests.integration.test_interpreter import ScriptedLLM, _task_session, db, folder, turn  # noqa: F401


def out(kind, **fields):
    base = {"kind": kind, "search_text": None, "task": None, "destination": None, "action": None, "item": None,
            "command": None, "reply": None, "sort_by": None, "rename": None, "folder": None, "pref_key": None,
            "pref_value": None, "needs_clarification": False}
    base.update(fields)
    return base


def shown(outcome) -> str:
    buffer = io.StringIO()
    render(make_console(file=buffer, width=200, color_system=None), outcome)
    return " ".join(buffer.getvalue().split())


@pytest.fixture
def start(db, folder, tmp_path):
    def make(*outputs):
        return _task_session(ScriptedLLM(*outputs), db, folder, tmp_path)
    return make


GK = out("out_of_scope", reply="A haiku has three lines. They have five, seven and five syllables. It comes from Japan.")


# --- unit: the deterministic checks -------------------------------------------------------------------------------

def test_general_answers_are_short_and_never_for_code_current_events_or_advice():
    context = SessionContext()
    assert general_answer("One. Two. Three.", "what is a haiku?", context) == "One. Two."
    for message in ("can you write a python script to rename files", "what's the weather today in Pune",
                    "who won the election", "what dose of ibuprofen should I take", "should I invest in crypto"):
        assert general_answer("Some answer.", message, context) is None, message
    assert general_answer("", "what is a haiku", context) is None


def test_a_preference_reading_is_checked():
    request = validate(out("preference", pref_key="humour", pref_value="OFF"), "can you stop joking around", SessionContext())
    assert request.request.command == "prefer_llm" and request.request.args == ("humour", "off")
    for raw, message in ((out("preference", pref_key="humour", pref_value="sarcastic"), "be sarcastic please"),
                         (out("preference", pref_key="mood", pref_value="happy"), "be happy"),
                         (out("preference", pref_key="reply_length", pref_value="short"), "budget spreadsheets for march")):
        with pytest.raises(InterpretationError):  # not one of the values, not a key, or not about Syami's style
            validate(raw, message, SessionContext())


# --- through the session -------------------------------------------------------------------------------------------

def test_a_general_question_gets_a_short_answer_with_a_caution_and_a_redirect(start):
    session = start(GK)
    outcome = turn(session, "hey, what is a haiku?")
    assert isinstance(outcome, Message) and outcome.code == "out_of_scope"
    text = shown(outcome)
    assert text.startswith("A haiku has three lines. They have five, seven and five syllables.")
    assert "It comes from Japan" not in text  # two sentences at most
    assert "can be wrong or out of date" in text and "Anything on this computer I can find" in text


def test_no_answer_for_code_even_if_the_model_gives_one(start):
    session = start(out("out_of_scope", reply="def rename(): pass"))
    text = shown(turn(session, "can you write me a python function to rename things?"))
    assert "def rename" not in text and "outside what I can answer reliably" in text


def test_a_tease_after_three_off_topic_turns_and_a_reset_after_files(start):
    session = start(*([GK] * 6))
    texts = [shown(turn(session, "hey, what is a haiku?")) for _ in range(3)]
    assert "in a row" not in texts[0] and "in a row" not in texts[1] and "3 in a row" in texts[2]
    assert isinstance(turn(session, "kalman filter notes"), SearchOutcome)  # a file request ends the run
    assert "in a row" not in shown(turn(session, "hey, what is a haiku?"))


def test_no_tease_with_humour_off_or_while_something_was_waiting(start, folder):
    not_an_answer = {"kind": "other", "value": None, "evidence": None}  # the answer reader, then the reading
    session = start(GK, GK, GK, not_an_answer, GK)
    turn(session, "/memory set humour off")
    texts = [shown(turn(session, "hey, what is a haiku?")) for _ in range(3)]
    assert all("in a row" not in t and "quiz" not in t for t in texts)
    turn(session, "/memory set humour light")
    turn(session, f'organise "{folder}"')  # a question is waiting
    outcome = turn(session, "hey, what is a haiku?")
    # the file request that left the question waiting already restarted the run, so there is no tease here
    assert "in a row" not in shown(outcome) and outcome.data["streak"] == 1 and outcome.data["tease"] is False
    assert not isinstance(turn(session, "by type"), TaskPreviewOutcome)  # the off-topic turn dropped the question


def test_a_style_instruction_read_by_the_model_is_saved_only_with_from_now_on(start):
    session = start(out("preference", pref_key="reply_length", pref_value="short"),
                    out("preference", pref_key="reply_length", pref_value="short"))
    once = turn(session, "could you be a bit more concise with me?")
    assert isinstance(once, PreferenceOutcome) and once.session_only and "reply_length" not in preferences.load().values
    assert session.style()["reply_length"] == "short"
    saved = turn(session, "could you be a bit more concise with me from now on?")
    assert isinstance(saved, PreferenceOutcome) and saved.saved
    assert preferences.load().values["reply_length"].source == "stated" and "Memory updated" in shown(saved)


def test_a_search_misread_as_a_preference_stays_a_search(start):
    session = start(out("preference", pref_key="reply_length", pref_value="short"))
    assert isinstance(turn(session, "the budget spreadsheets from march, can you find them"), SearchOutcome)
    assert "reply_length" not in preferences.load().values and session.style()["reply_length"] == "normal"


def test_previews_are_unchanged_by_m6_turns(start, folder):
    session = start(GK, GK, GK, out("preference", pref_key="humour", pref_value="playful"))
    plain = shown(turn(session, f'sort "{folder}" by type'))
    turn(session, "no")
    for _ in range(3):
        turn(session, "hey, what is a haiku?")
    turn(session, "could you be more playful with me from now on?")
    assert shown(turn(session, f'sort "{folder}" by type')) == plain


def test_the_interpreter_prompt_fits_the_models_context():
    """M6 made the prompt outgrow the 4096-token context (every model call failed with HTTP 400; the scripted model
    has no limit, so only the real run showed it). The worst case here: the longest style line and a detailed reply,
    at a conservative 3.3 characters per token, plus the largest reply budget."""
    from syami.infrastructure.llm.llama_server import CONTEXT

    style = ("replies detailed; playful humour; detailed explanations; language Hinglish; direct, frank tone; formal; "
             "expressive; question the user's assumptions and point out flaws, politely but frankly; patient, step by step")
    context = SessionContext("R12", "all pdf files in the Downloads folder from 2023", 140, "College", True, style,
                             "detailed")
    from syami.application.interpreter.interpreter import build_messages

    messages = build_messages("could you put the first two into my Documents folder please, and quickly", context)
    estimated = sum(len(m["content"]) for m in messages) / 3.3
    assert estimated + 320 < CONTEXT, f"about {estimated:.0f} prompt tokens: the prompt no longer fits"
