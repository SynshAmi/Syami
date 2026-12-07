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


def fresh(folder, name):
    """A new subfolder with a document and an image, so each sort has something to sort."""
    target = folder / name
    target.mkdir()
    (target / "notes.txt").write_text(name)
    (target / "photo.jpg").write_bytes(b"\xff\xd8 x")
    return target


def sort_once(session, target, key):
    preview = turn(session, f'sort "{target}" by {key}')
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    report = turn(session, "yes")
    assert isinstance(report, TaskReportOutcome) and report.report.state is TaskState.DONE
    return report


def notices(session, code) -> list[Message]:
    return [n for n in session.notices() if n.code == code]


def test_sorts_become_a_suggestion_then_a_learned_default_across_sessions(start, folder):
    session = start()
    plain = shown(turn(session, f'sort "{fresh(folder, "p")}" by type'))
    turn(session, "no")
    sort_once(session, fresh(folder, "a"), "type")
    sort_once(session, fresh(folder, "b"), "type")
    assert not notices(session, "habit_offer")
    session.shutdown()
    session = start()
    sort_once(session, fresh(folder, "c"), "type")  # 3 of the last 5: medium
    [offer] = notices(session, "habit_offer")
    assert offer.data["command"] == "/memory set organise_by type" and "organise_by" not in preferences.load().values
    session.shutdown()
    session = start()
    sort_once(session, fresh(folder, "d"), "type")  # 4 of the last 5 over 3 sessions: high
    [learned] = notices(session, "habit_learned")
    text = " ".join(shown(learned).split())  # ignore line wrapping
    assert "Personalization updated" in text and "/memory forget organise_by undoes it" in text
    assert preferences.load().values["organise_by"].source == "inferred"
    memory = shown(turn(session, "/memory"))
    assert "learned from use" in memory
    default = turn(session, f'organise "{fresh(folder, "e")}"')
    assert isinstance(default, TaskPreviewOutcome) and "learned default" in (default.default_note or "")
    assert default.preview.approvable and session.pending_confirmation() == "task"  # still needs the yes
    turn(session, "no")
    explicit = turn(session, f'organise "{fresh(folder, "f")}" by year')
    assert isinstance(explicit, TaskPreviewOutcome) and explicit.default_note is None  # the request wins
    turn(session, "no")
    assert shown(turn(session, f'sort "{folder / "p"}" by type')) == plain  # previews are unchanged


def test_a_fully_undone_sort_is_not_evidence_but_partial_and_unrelated_undos_change_nothing(start, folder):
    session = start()
    first = sort_once(session, fresh(folder, "a"), "type")
    turn(session, "undo")
    assert turn(session, "yes").report.state is TaskState.DONE
    assert preferences.load().learning.recent_sorts == ()  # undone in full: removed
    target = fresh(folder, "b")
    report = sort_once(session, target, "type")
    (target / "Documents" / "notes.txt").write_text("edited after the sort")  # this one can't be undone
    turn(session, "undo")
    turn(session, "yes")
    assert [s["task"] for s in preferences.load().learning.recent_sorts] == [report.report.task_id]  # partial: kept
    (folder / "move_me.txt").write_text("x")
    (folder / "Elsewhere").mkdir()
    turn(session, f'move "{folder / "move_me.txt"}" to "{folder / "Elsewhere"}"')
    turn(session, "yes")
    turn(session, "undo")
    turn(session, "yes")
    assert [s["task"] for s in preferences.load().learning.recent_sorts] == [report.report.task_id]  # unrelated undo
    assert first.report.task_id != report.report.task_id


def test_dismiss_reconsider_and_pause(start, folder):
    session = start()
    turn(session, "/memory pause")
    for name in ("a", "b", "c", "d"):
        sort_once(session, fresh(folder, name), "type")
    assert preferences.load().learning.recent_sorts == () and "organise_by" not in preferences.load().values
    turn(session, "/memory resume")
    for name in ("e", "f", "g"):
        sort_once(session, fresh(folder, name), "type")
    assert notices(session, "habit_offer")
    dismissed = turn(session, "/memory dismiss organise_by")
    assert "Dismissed" in shown(dismissed) and "/memory reconsider" in shown(dismissed)
    session.shutdown()
    for round_ in ("h", "i"):
        session = start()
        sort_once(session, fresh(folder, round_), "type")
        assert not notices(session, "habit_offer") and not notices(session, "habit_learned")
        session.shutdown()
    session = start()
    again = turn(session, "/memory reconsider organise_by")
    assert "/memory set organise_by type" in shown(again) and "organise_by" not in preferences.load().values
