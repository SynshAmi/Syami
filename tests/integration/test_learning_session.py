"""M5 (D-113) through the session: habits noticed across sessions, suggested once as a command, saved only when
the user runs it, and never touching previews, execution or undo. The model is off (learning is deterministic)."""
from __future__ import annotations

import io

import pytest

from syami.application import preferences
from syami.application.session.coordinator import Message, TaskPreviewOutcome, TaskQuestionOutcome, TaskReportOutcome
from syami.domain.tasks import TaskState
from syami.interface.console import make_console
from syami.interface.render import render
from tests.integration.test_interpreter import ScriptedLLM, _task_session, db, folder, turn  # noqa: F401


def shown(outcome) -> str:
    buffer = io.StringIO()
    render(make_console(file=buffer, width=160, color_system=None), outcome)
    return buffer.getvalue()


@pytest.fixture
def start(db, folder, tmp_path):
    def make():
        return _task_session(ScriptedLLM(usable=False), db, folder, tmp_path)
    return make


def offers(session) -> list[Message]:
    return [n for n in session.notices() if n.code == "habit_offer"]


def test_a_repeated_one_time_instruction_is_suggested_once_and_saved_only_when_run(start):
    session = start()
    for _ in range(3):
        turn(session, "keep it short")
        assert not offers(session)
    session.shutdown()
    session = start()  # a second session
    turn(session, "keep it short")
    assert not offers(session)
    turn(session, "keep it short")
    [offer] = offers(session)
    assert offer.data["command"] == "/memory set reply_length short" and "nothing is saved" in shown(offer)
    assert "reply_length" not in preferences.load().values  # a suggestion, not a change
    turn(session, "keep it short")
    assert not offers(session)  # once
    assert "Suggested from your habits" in shown(turn(session, "/memory"))
    accepted = turn(session, "/memory set reply_length short")
    entry = accepted.memory.values["reply_length"]
    assert entry.source == "confirmed" and entry.evidence == 6 and "you accepted a suggestion" in shown(accepted)


def test_ignoring_a_suggestion_saves_nothing_and_it_is_not_repeated(start):
    session = start()
    for _ in range(3):
        turn(session, "don't joke around")
    session.shutdown()
    session = start()
    turn(session, "don't joke around")
    turn(session, "don't joke around")
    assert offers(session)
    for _ in range(4):
        turn(session, "don't joke around")
    assert not offers(session) and "humour" not in preferences.load().values


def test_a_saved_preference_is_never_contradicted(start):
    session = start()
    turn(session, "/memory set reply_length detailed")
    for _ in range(3):
        turn(session, "keep it short")
    session.shutdown()
    session = start()
    for _ in range(3):
        turn(session, "keep it short")
    assert not offers(session) and preferences.load().values["reply_length"].value == "detailed"


def test_paused_learning_and_forget(start):
    session = start()
    turn(session, "/memory pause")
    for _ in range(3):
        turn(session, "keep it short")
    assert preferences.load().learning == preferences.Learning()
    turn(session, "/memory resume")
    turn(session, "keep it short")
    assert preferences.load().learning.signals["reply_length=short"]["count"] == 1
    turn(session, "/memory forget reply_length")
    assert preferences.load().learning.signals == {}


def test_a_learning_failure_never_breaks_the_turn(start, monkeypatch):
    session = start()

    def broken(*args, **kwargs):
        raise RuntimeError("learning store unavailable")

    monkeypatch.setattr(preferences, "record_instruction", broken)
    monkeypatch.setattr(preferences, "record_sort", broken)
    assert "for this session" in shown(turn(session, "keep it short"))
    assert session.style()["reply_length"] == "short"


def sort_and_undo(session, folder, key):
    preview = turn(session, f'sort "{folder}" by {key}')
    assert isinstance(preview, TaskPreviewOutcome)
    report = turn(session, "yes")
    assert isinstance(report, TaskReportOutcome) and report.report.state is TaskState.DONE
    found = offers(session)
    turn(session, "undo")
    assert turn(session, "yes").report.state is TaskState.DONE
    return found


def test_a_sorting_habit_is_suggested_and_tasks_are_untouched(start, folder):
    session = start()
    before = sorted(p.name for p in folder.iterdir())
    plain_preview = shown(turn(session, f'sort "{folder}" by type'))
    turn(session, "no")
    assert not sort_and_undo(session, folder, "type")
    assert not sort_and_undo(session, folder, "year")
    [offer] = sort_and_undo(session, folder, "type") + sort_and_undo(session, folder, "type")
    assert offer.data["command"] == "/memory set organise_by type" and "sorted by type" in shown(offer)
    assert sorted(p.name for p in folder.iterdir()) == before  # every sort was undone normally
    assert shown(turn(session, f'sort "{folder}" by type')) == plain_preview  # the preview is unchanged
    turn(session, "no")
    assert "organise_by" not in preferences.load().values
    assert isinstance(turn(session, f'organise "{folder}"'), TaskQuestionOutcome)  # still asked: nothing saved


def test_an_accepted_sort_habit_becomes_the_default_and_an_explicit_key_still_wins(start, folder):
    session = start()
    for key in ("type", "type", "type"):
        sort_and_undo(session, folder, key)
    turn(session, "/memory set organise_by type")
    assert preferences.load().values["organise_by"].source == "confirmed"
    default = turn(session, f'organise "{folder}"')
    assert isinstance(default, TaskPreviewOutcome) and "saved default" in (default.default_note or "")
    turn(session, "no")
    explicit = turn(session, f'organise "{folder}" by year')
    assert isinstance(explicit, TaskPreviewOutcome) and explicit.default_note is None
