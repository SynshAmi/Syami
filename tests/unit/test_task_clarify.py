"""Follow-up questions for incomplete tasks (application/tasks/clarify.py) and the router forms around them."""
from __future__ import annotations

import pytest

from syami.application.session.router import route, task_word
from syami.application.tasks.clarify import TaskQuestion, accepts, answer, clarify
from syami.application.tasks.syntax import ParsedTask, parse_task
from syami.domain.request import RequestKind


def complete(text: str, *replies: str) -> str:
    question = clarify(text)
    assert isinstance(question, TaskQuestion), text
    for reply in replies:
        result = answer(question, reply)
        if isinstance(result, str):
            return result
        assert result.problem is None, result.problem
        question = result
    raise AssertionError(f"still asking: {question.slot.prompt}")


@pytest.mark.parametrize("text, replies, command", [
    ("organise my Downloads folder", ("by type",), "sort my Downloads folder by type"),
    ("Organise my Downloads folder.", ("2",), "sort my Downloads folder by year"),
    ("can you sort R2", ("month",), "sort R2 by month"),
    ("sort out D:\\Inbox", ("by file type",), "sort D:\\Inbox by type"),
    ("rename these consistently", ("number", "Goa"), "number these as Goa"),
    ("Rename these files using a consistent naming convention", ("prefix", "2024-"), "add prefix 2024- to these files"),
    ("rename R3 neatly", ("suffix", "final v2"), 'add suffix "final v2" to R3'),
    ("rename all of R1", ("date",), "add date to all of R1"),
    ("rename 1-3", ("replace", "IMG", "Photo"), "replace IMG with Photo in 1-3"),
    ("rename 3", ("notes-2024.pdf",), "rename 3 to notes-2024.pdf"),
    ("move 1-3", ("D:\\Archive",), 'move 1-3 to "D:\\Archive"'),
    ("Move all of R2 into a separate folder", ("Documents",), 'move all of R2 to "Documents"'),
    ("gather these", ("Pictures\\Trips",), 'move these to "Pictures\\Trips"'),
    ("copy the first two", ("D:\\My Backup",), 'copy the first two to "D:\\My Backup"'),
])
def test_questions_complete_into_commands_the_parser_reads(text, replies, command):
    result = complete(text, *replies)
    assert result == command
    parsed = parse_task(result)
    assert isinstance(parsed, ParsedTask) or "couldn't find the folder" in getattr(parsed, "message", ""), parsed


@pytest.mark.parametrize("text", [
    "sort my downloads by type",  # complete: no question
    "move 1-3 to D:\\Archive",
    "rename 3 to notes.pdf",
    "sort out my tax documents",  # the files can't be read: the parser's explanation stands
    "move these to the Archive folder",  # a destination was named but not found: explained, not asked
    "rename policy pdf",
    "organise",
])
def test_no_question_when_nothing_or_too_much_is_missing(text):
    assert clarify(text) is None


def test_choices_by_number_or_words_and_bad_answers_ask_again():
    question = clarify("organise Downloads")
    assert isinstance(question, TaskQuestion) and question.slot.name == "key"
    for reply in ("type", "by type", "Type.", "1", "just sort them by type", "file types"):
        assert answer(question, reply) == "sort Downloads by type", reply
    for reply in ("0", "6", "by colour", "whatever"):
        again = answer(question, reply)
        assert isinstance(again, TaskQuestion) and again.problem and again.slot.name == "key", reply


def test_a_question_accepts_only_answers():
    choice = clarify("organise Downloads")
    assert isinstance(choice, TaskQuestion)
    assert accepts(choice, "by type") and accepts(choice, "3") and accepts(choice, "9")  # 9: asked again
    assert accepts(choice, "by colour") and accepts(choice, "just by name")  # answer attempts: asked again
    assert not accepts(choice, "kalman notes") and not accepts(choice, "/status") and not accepts(choice, "")
    text = clarify("move 1-3")
    assert isinstance(text, TaskQuestion)
    assert accepts(text, "D:\\Archive") and accepts(text, "Documents")
    for reply in ("yes", "no", "cancel", "never mind", "/help", "move 2 to D:\\Other", "delete 3"):
        assert not accepts(text, reply), reply


def test_text_answers_with_quotes_are_refused():
    question = clarify("rename these consistently")
    assert isinstance(question, TaskQuestion)
    question = answer(question, "prefix")
    assert isinstance(question, TaskQuestion)
    again = answer(question, 'a "quoted" word')
    assert isinstance(again, TaskQuestion) and again.problem


@pytest.mark.parametrize("text, task", [
    ("group R2 by type", "sort"),
    ("arrange these by year", "sort"),
    ("please group the photos in R1 by month", "sort"),
    ("group project report", None),
    ("arrange my thoughts notes", None),
    ("group assignment physics", None),
])
def test_group_and_arrange_are_tasks_only_in_the_sort_form(text, task):
    assert task_word(text) == task
    request = route(text)
    assert request is not None and request.kind is (RequestKind.TASK if task else RequestKind.SEARCH)
