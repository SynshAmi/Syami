"""The deterministic router (D-061; ASSISTANT_TASKS_MODELS §2): certain things only, everything else is a
plain search."""
import pytest

from syami.application.session.router import is_plain_search, route, task_word
from syami.domain.request import Request, RequestKind, Source


def r(text: str, **kwargs) -> Request:
    request = route(text, **kwargs)
    assert request is not None
    return request


@pytest.mark.parametrize("text", ["", "   ", "\t"])
def test_empty_input_is_no_request(text):
    assert route(text) is None


@pytest.mark.parametrize("text, command, args", [
    ("/help", "help", ()),
    ("/STATUS", "status", ()),
    ("/folders add C:\\Users\\me\\Notes", "folders", ("add", "C:\\Users\\me\\Notes")),
    ("/exclude remove user:3", "exclude", ("remove", "user:3")),
    ("/q", "quit", ()),
    ("/next", "next", ()),
    ("/prev", "previous", ()),
    ("/frobnicate x", "frobnicate", ("x",)),
])
def test_slash_commands(text, command, args):
    request = r(text)
    assert request.kind is RequestKind.COMMAND and request.source is Source.COMMAND
    assert request.command == command and request.args == args


@pytest.mark.parametrize("text", ["pdfs about transformers", "notes from last week", "budget.xlsx",
                                  "copy of my resume", "open source licence notes", "sorting algorithms",
                                  "make up exam schedule", "cleaner production report", "\"raft consensus\""])
def test_plain_searches_stay_searches(text):
    request = r(text)
    assert request.kind is RequestKind.SEARCH and request.search_text == text.strip()
    assert is_plain_search(text)


@pytest.mark.parametrize("text, task", [
    ("move these to the Archive folder", "move"),
    ("please copy the report to my desktop", "copy"),
    ("can you delete the old installers in Downloads", "delete"),
    ("Syami, rename report_final.docx to Annual Report.docx", "rename"),
    ("organise my downloads", "organise"),
    ("sort the files in Downloads by type", "sort"),
    ("clean up my desktop", "clean up"),
    ("make a folder called Physics", "create"),
    ("create folders for my subjects", "create"),
    ("find duplicates in my Pictures folder", "find duplicates"),
    ("undo that", "undo"),
])
def test_file_operations_are_recognised_by_their_action_word(text, task):
    request = r(text)
    assert request.kind is RequestKind.TASK and request.task == task
    assert task_word(text) == task and not is_plain_search(text)


def test_answers_and_cancel_only_when_a_question_is_pending():
    assert r("2").kind is RequestKind.SEARCH  # a number on its own is a search without a question
    answer = r("2", pending_questions=1)
    assert answer.kind is RequestKind.ANSWER and answer.answers == (2,)
    assert r("1 2", pending_questions=2).answers == (1, 2)
    assert r("1, 2", pending_questions=2).answers == (1, 2)
    assert r("never mind", pending_questions=1).kind is RequestKind.CANCEL
    assert r("never mind").kind is RequestKind.SEARCH


@pytest.mark.parametrize("text, args", [("details 3", ("details", "3")), ("show details of #2", ("details", "#2")),
                                        ("open 2", ("open", "2")), ("show 4 in explorer", ("explorer", "4")),
                                        ("open the second result", ("open", "the second result")),
                                        ("show R2.3 in File Explorer", ("explorer", "R2.3")),
                                        ("details of the first one from R1", ("details", "the first one from R1")),
                                        ("exclude 3", ("exclude", "3")),
                                        ("only the pdfs in R2", ("filter", "pdfs", "R2")),
                                        ("images from the last search", ("filter", "images", ""))])
def test_references_to_results(text, args):
    request = r(text)
    assert request.kind is RequestKind.REFERENCE_ACTION and request.args == args


@pytest.mark.parametrize("text, kind, command", [
    ("hi", RequestKind.CHAT, None), ("Hello Syami!", RequestKind.CHAT, None), ("thanks!", RequestKind.CHAT, None),
    ("who are you?", RequestKind.CHAT, None), ("what can you do", RequestKind.COMMAND, "help"),
    ("more", RequestKind.COMMAND, "more"), ("Next", RequestKind.COMMAND, "next"),
    ("previous page", RequestKind.COMMAND, "previous"), ("previous report", RequestKind.SEARCH, None),
    ("broader search", RequestKind.COMMAND, "broader"),
    ("exit", RequestKind.COMMAND, "quit"),
])
def test_conversational_forms_and_shortcuts(text, kind, command):
    request = r(text)
    assert request.kind is kind and request.command == command


@pytest.mark.parametrize("text", ["open source licences", "details about kalman filters", "exclude node_modules",
                                  "notes in R2 robots"])
def test_words_that_are_not_references_stay_searches(text):
    assert r(text).kind is RequestKind.SEARCH


@pytest.mark.parametrize("text, command", [("/move 1-3 to D:\\x", "move"), ("/mkdir D:\\x", "mkdir"),
                                           ("/undo", "undo"), ("/history clear", "history"), ("/list pdf", "list"),
                                           ("/filter R2 pdf", "filter"), ("/open R1.2", "open")])
def test_task_and_handle_commands(text, command):
    request = r(text)
    assert request.kind is RequestKind.COMMAND and request.command == command
