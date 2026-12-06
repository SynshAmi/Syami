"""Assistant plan M3 (D-109): organising and renaming through the model, references with a type word, the
structural guard, and informal answers to a pending question. No model runs here; its outputs are given."""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from syami.application.interpreter.interpreter import (InterpretationError, SessionContext, canonical_task,
                                                       consults_model, read_answer, validate)
from syami.application.session.references import ReferenceProblem, parse_selection, resolve
from syami.application.session.router import has_task_structure, route, task_word
from syami.application.tasks.clarify import TaskQuestion, answer, choose, clarify
from syami.application.tasks.syntax import ParsedTask, parse_task
from syami.domain.request import RequestKind

COMPLETE = SessionContext("R1", "all pdf files in Downloads", 7, "My folders", latest_complete=True)


def out(kind, **fields):
    base = {"kind": kind, "search_text": None, "task": None, "destination": None, "action": None, "item": None,
            "command": None, "reply": None, "sort_by": None, "rename": None, "folder": None,
            "needs_clarification": False}
    base.update(fields)
    return base


# --- references ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, all_items, kind", [
    ("these documents", True, None),
    ("all these PDFs", True, "PDFs"),
    ("the first three photos", False, "photos"),
    ("everything in R2", True, None),
])
def test_references_with_nouns(text, all_items, kind):
    phrase = parse_selection(text)
    assert phrase is not None and phrase.all_items is all_items and phrase.kind == kind


def test_a_type_word_is_never_a_silent_filter():
    assert parse_selection("the pdf ones about tax") is None  # other words: not a reference


@dataclass
class Doc:
    path: str


@dataclass
class Item:
    document: Doc


@dataclass
class Set:
    handle: str
    items: list
    kind: str = "complete"
    search_text: str = "x"


def test_a_type_word_must_be_true_of_every_item():
    pdfs = Set("R1", [Item(Doc("a.pdf")), Item(Doc("b.PDF"))])
    mixed = Set("R1", [Item(Doc("a.pdf")), Item(Doc("b.jpg"))])
    all_pdfs, first_pdf = parse_selection("all these PDFs"), parse_selection("the first pdf")
    assert all_pdfs is not None and first_pdf is not None
    assert resolve(all_pdfs, [pdfs], 1) == (pdfs, (1, 2))
    problem = resolve(all_pdfs, [mixed], 1)
    assert isinstance(problem, ReferenceProblem) and problem.code == "kind_mismatch"
    assert resolve(first_pdf, [mixed], 1) == (mixed, (1,))


# --- structure (router and guard) ---------------------------------------------------------------------------------

@pytest.mark.parametrize("text, task", [
    ("move out checklist for the flat", None),
    ("can you sort of find the hostel form", None),
    ("copy karne se pehle mujhe dikhana", None),
    ("delete wali files kahan hain, recycle bin mein dikhao", None),
    ("sort out my tax documents", "sort"),
    ("Sort these documents by type", "sort"),
    ("move it to my project folder", "move"),
    ("move the third one", "move"),
    ("copy the good ones to D:\\Keep", "copy"),
    ("can you delete the old installers in Downloads", "delete"),
    ("delete 3", "delete"),
])
def test_file_operations_need_a_target(text, task):
    assert task_word(text) == task


@pytest.mark.parametrize("text, structured", [
    ("can you put these into folders by kind please", True),
    ("these should live in Documents, can you shift them there", True),
    ("all of them put inside Pictures folder", True),
    ("bro shift 2 and 5 to downloads only", True),
    ("in sab files ke naam ke aage 2023- laga do", True),
    ("Downloads ko type ke hisaab se sort kar do", True),
    ("I don't need the last one anymore, get rid of it", True),
    ("which ones are larger than 10 mb", False),
    ("the same report but the older version", False),
    ("how do I sort files by date in windows", False),
    ("sorted invoices from 2023", False),
    ("can you find the ones from last week", False),
    ("do you have my driving licence scan", False),
    ("kindly do one thing, copy the 1st file to D:\\Submissions", True),  # "do one thing" is not a question
    ("is there a copy of my passport", False),
    ("notes about sorting algorithms", False),
])
def test_task_structure(text, structured):
    assert has_task_structure(text) is structured


def routed(text):
    request = route(text)
    assert request is not None
    return request


def test_the_gate_reads_unparsed_organising_lines_but_asks_deterministic_questions_itself():
    assert consults_model(routed("sort the Desktop by year na"))
    assert consults_model(routed("kindly rename these files with numbers like Trip 01, Trip 02"))
    assert not consults_model(routed("organise my Downloads folder"))  # M1 asks the key without the model
    assert not consults_model(routed("sort my Downloads folder by type"))  # the parser reads it
    assert consults_model(routed("in sab files ke naam ke aage 2023- laga do"))  # a Hinglish cue word


# --- follow-up forms and informal answers -------------------------------------------------------------------------

def test_rename_forms_with_a_known_rule():
    by_date = clarify("rename R2 by date")
    assert by_date == "add date to R2" and isinstance(parse_task(by_date), ParsedTask)
    prefix = clarify("add prefix to R2")
    assert isinstance(prefix, TaskQuestion) and prefix.slot.name == "text"
    assert answer(prefix, "2024-") == "add prefix 2024- to R2"
    numbering = clarify("rename these by numbering")
    assert isinstance(numbering, TaskQuestion) and answer(numbering, "Goa trip") == 'number these as "Goa trip"'
    replacing = clarify("rename 1-3 by replacing")
    assert isinstance(replacing, TaskQuestion) and replacing.slot.name == "old"


@pytest.mark.parametrize("reply, key", [
    ("hmm, maybe by date I guess", "year"),
    ("I think type is best", "type"),
    ("saal ke hisaab se", "year"),
    ("mahine wise", "month"),
    ("whichever, by type or size", None),  # two options named: asked again
    ("no idea", None),
])
def test_informal_choices(reply, key):
    question = clarify("organise Downloads")
    assert isinstance(question, TaskQuestion)
    assert choose(question.slot, reply) == key


# --- validation and rebuilding of the model's organising readings -------------------------------------------------

@pytest.mark.parametrize("raw, message, command", [
    (out("task", task="sort", folder="Desktop", sort_by="year"), "sort the Desktop by year na", "sort Desktop by year"),
    (out("task", task="sort", search_text="these", sort_by="type"), "put these into folders by type", "sort these by type"),
    (out("task", task="sort", folder="Downloads"), "Downloads ko arrange kar do", "sort Downloads"),
    (out("task", task="rename", search_text="these", rename={"rule": "number", "text": "Trip", "with": None}),
     "rename these files with numbers like Trip 01", "number these as Trip"),
    (out("task", task="rename", search_text="all", rename={"rule": "prefix", "text": "2023-", "with": None}),
     "in sab files ke naam ke aage 2023- laga do", "add prefix 2023- to all"),
    (out("task", task="rename", search_text="1 and 2", rename={"rule": "suffix", "text": "_final", "with": None}),
     "put _final at the end of 1 and 2", "add suffix _final to 1 and 2"),
    (out("task", task="rename", search_text="the first three", rename={"rule": "date", "text": None, "with": None}),
     "stamp the modified date on the first three", "add date to the first three"),
    (out("task", task="rename", search_text="these", rename={"rule": "replace", "text": "IMG", "with": "Trip"}),
     "swap IMG for Trip in these", "replace IMG with Trip in these"),
    (out("task", task="gather", search_text="2 and 4", destination="Documents"), "gather 2 and 4 in my Documents",
     "move 2 and 4 to Documents"),
])
def test_organising_readings_rebuild_as_typed_commands(raw, message, command):
    request = validate(raw, message, COMPLETE).request
    assert request.kind is RequestKind.TASK and request.args == (command,)


@pytest.mark.parametrize("raw, message, command", [
    # a text the user did not write is dropped, so it is asked for
    (out("task", task="rename", search_text="these", rename={"rule": "prefix", "text": "2025-", "with": None}),
     "add 2024- to these", "add prefix to these"),
    # a folder the user did not name is dropped; nothing else to act on
    (out("task", task="sort", folder="D:\\Secret", sort_by="type"), "sort my stuff by type", None),
    # a sort key that is not one of the five is not kept: asked
    (out("task", task="sort", search_text="these", sort_by="colour"), "sort these by colour", "sort these"),
    # references must be the user's words
    (out("task", task="sort", search_text="all", sort_by="size"), "sort the good ones by size", None),
])
def test_unbacked_parts_are_dropped_and_asked(raw, message, command):
    request = validate(raw, message, COMPLETE).request
    assert request.args == ((command,) if command else ())


def test_sort_by_rename_and_folder_are_refused_outside_a_task():
    with pytest.raises(InterpretationError):
        validate(out("search", search_text="x", sort_by="type"), "x", COMPLETE)


def test_canonical_rename_without_a_rule_asks_for_one():
    assert canonical_task("rename", "these", None, "rename these properly", COMPLETE) == "rename these"


# --- informal answers read by the model ---------------------------------------------------------------------------

def test_an_answer_reading_needs_the_users_words_as_evidence():
    choice = clarify("organise Downloads")
    assert isinstance(choice, TaskQuestion)
    reply = "umm the newest stuff together by when it was made"
    assert read_answer({"kind": "answer", "value": "year", "evidence": "by when it was made"}, choice, reply) == "year"
    with pytest.raises(InterpretationError):
        read_answer({"kind": "answer", "value": "year", "evidence": "by modification time"}, choice, reply)
    with pytest.raises(InterpretationError):
        read_answer({"kind": "answer", "value": "colour", "evidence": "by when"}, choice, reply)
    with pytest.raises(InterpretationError):  # the evidence names another option
        read_answer({"kind": "answer", "value": "size", "evidence": "by type"}, choice, "by type I think")
    assert read_answer({"kind": "other", "value": None, "evidence": None}, choice, "kalman notes") is None
    text = clarify("add prefix to R2")
    assert isinstance(text, TaskQuestion)
    said = "let's say Goa trip I think"
    assert read_answer({"kind": "answer", "value": "Goa trip", "evidence": "Goa trip"}, text, said) == "Goa trip"
    with pytest.raises(InterpretationError):
        read_answer({"kind": "answer", "value": "Beach", "evidence": "Goa trip"}, text, said)


@pytest.mark.parametrize("task, message, rebuilt", [
    ("move", "back up results 2 to 5 into D:\Backup", False),  # the user said back up: never a move
    ("copy", "back up results 2 to 5 into D:\Backup", True),
    ("copy", "shift 2 and 5 to Downloads", False),  # the user said shift: never a copy
    ("move", "stick a copy of the top three in Documents", True),  # both words: the reading may stand
    ("recycle", "copy 2 to Documents", False),  # a delete always needs a delete word
    ("recycle", "I don't need the last one anymore, get rid of it", True),
])
def test_the_task_type_must_be_backed_by_the_users_verb(task, message, rebuilt):
    destination = None if task == "recycle" else ("D:\Backup" if "Backup" in message else "Documents")
    raw = out("task", task=task, search_text="the last one" if "last one" in message else (
        "results 2 to 5" if "results" in message else "2" if message.startswith("copy 2") else
        "2 and 5" if "2 and 5" in message else "the top three"), destination=destination)
    request = validate(raw, message, COMPLETE).request
    assert bool(request.args) is rebuilt
