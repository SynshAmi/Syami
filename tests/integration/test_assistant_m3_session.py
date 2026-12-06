"""Assistant plan M3 (D-109) through the session: the model's organising and rename readings become previews,
a partial reading becomes one follow-up question, informal answers are read across turns, and nothing happens
without the explicit yes. A scripted stand-in plays the model."""
from __future__ import annotations

import pytest

from syami.application.session.coordinator import (
    Message,
    SearchOutcome,
    TaskPreviewOutcome,
    TaskQuestionOutcome,
    TaskReportOutcome,
)
from tests.integration.test_interpreter import ScriptedLLM, _task_session, db, folder, turn  # noqa: F401


def out(kind, **fields):
    base = {"kind": kind, "search_text": None, "task": None, "destination": None, "action": None, "item": None,
            "command": None, "reply": None, "sort_by": None, "rename": None, "folder": None,
            "needs_clarification": False}
    base.update(fields)
    return base


def names(folder):
    return sorted(p.name for p in folder.iterdir())


@pytest.fixture
def listed(db, folder, tmp_path):
    """A session with a complete list R1 of the three .txt files, and the model's scripted outputs to fill."""
    def make(*outputs):
        llm = ScriptedLLM(*outputs)
        session = _task_session(llm, db, folder, tmp_path)
        assert turn(session, "/list txt files").result_set.handle == "R1"
        return session, llm
    return make


def test_a_model_sort_reading_previews_then_needs_yes_and_undoes(listed, folder):
    session, llm = listed(out("task", task="sort", search_text="these", sort_by="extension"))
    before = names(folder)
    preview = turn(session, "can you put these into folders by extension please")
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as == "sort these by extension"
    assert preview.preview.approvable and names(folder) == before
    assert isinstance(turn(session, "yes"), TaskReportOutcome) and names(folder) == ["TXT"]
    turn(session, "undo")
    turn(session, "yes")
    assert names(folder) == before


def test_a_partial_reading_asks_only_the_missing_part(listed):
    session, llm = listed(out("task", task="rename", search_text="all of these",
                              rename={"rule": "prefix", "text": None, "with": None}))
    asked = turn(session, "could you stick a prefix on all of these")
    assert isinstance(asked, TaskQuestionOutcome) and asked.question.slot.name == "text"  # the rule is not re-asked
    preview = turn(session, "2024-")
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as == "add prefix 2024- to all of these"


def test_a_sort_reading_without_a_key_asks_it_and_an_informal_answer_is_understood(listed):
    session, llm = listed(out("task", task="sort", search_text="these"))
    asked = turn(session, "could you put these into folders please")
    assert isinstance(asked, TaskQuestionOutcome) and asked.question.slot.name == "key"
    preview = turn(session, "hmm, maybe by date I guess")  # read without the model: one option named
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as == "sort these by year"
    assert len(llm.calls) == 1


def test_an_informal_free_text_answer_is_read_by_the_model_from_the_users_words(listed, folder):
    session, llm = listed({"kind": "answer", "value": "Goa trip", "evidence": "Goa trip"})
    turn(session, "rename R1 consistently")  # M1 question: no model
    assert turn(session, "number them").question.slot.name == "text"
    preview = turn(session, "let's call them Goa trip I think")
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as == 'number R1 as "Goa trip"'
    turn(session, "no")
    assert len(llm.calls) == 1


def test_a_model_answer_that_is_not_in_the_reply_is_refused_and_asked_again(listed):
    session, llm = listed({"kind": "answer", "value": "Beach", "evidence": "Goa trip"})
    turn(session, "rename R1 consistently")
    turn(session, "number them")
    again = turn(session, "let's call them Goa trip I think")
    assert isinstance(again, TaskQuestionOutcome) and again.question.slot.name == "text" and again.question.problem


def test_a_reply_that_is_not_an_answer_becomes_a_new_request(listed):
    session, llm = listed({"kind": "other", "value": None, "evidence": None})
    turn(session, "rename R1 consistently")
    outcome = turn(session, "kalman filter notes from last year")
    assert isinstance(outcome, SearchOutcome)
    assert not isinstance(turn(session, "2"), TaskPreviewOutcome)  # the question was dropped


def test_a_reply_that_does_not_choose_keeps_the_question_and_nothing_is_picked(listed):
    session, llm = listed({"kind": "unclear", "value": None, "evidence": None})
    turn(session, "rename R1 consistently")
    again = turn(session, "whatever looks neat")
    assert isinstance(again, TaskQuestionOutcome) and again.question.slot.name == "rule"
    assert "rather not guess" in (again.question.problem or "")
    assert isinstance(turn(session, "add the date"), TaskPreviewOutcome)  # the question was kept


def test_a_line_without_task_structure_stays_a_search_whatever_the_model_reads(listed):
    session, llm = listed(out("task", task="cleanup"), out("task", task="recycle", search_text="older version"))
    assert isinstance(turn(session, "which ones are larger than 10 mb"), SearchOutcome)
    assert isinstance(turn(session, "the same notes but the older version"), SearchOutcome)


def test_a_model_reading_with_an_invented_rename_text_asks_instead(listed):
    session, llm = listed(out("task", task="rename", search_text="these",
                              rename={"rule": "suffix", "text": "_final", "with": None}))
    asked = turn(session, "could you add something at the end of these names")
    assert isinstance(asked, TaskQuestionOutcome) and asked.question.slot.name == "text"


def test_without_the_model_informal_choices_still_work_and_nothing_is_guessed(db, folder, tmp_path):
    llm = ScriptedLLM(usable=False)
    session = _task_session(llm, db, folder, tmp_path)
    asked = turn(session, f'organise "{folder}"')
    assert isinstance(asked, TaskQuestionOutcome)
    preview = turn(session, "type ke hisaab se")
    assert isinstance(preview, TaskPreviewOutcome) and (preview.read_as or "").endswith("by type") and not llm.calls
    assert isinstance(turn(session, "no"), Message)
