"""D-136 parsing pieces: refinements of the latest results, inquiries about a shown item, "change the name of",
"a new folder X", a year after a date verb, and the question for a place the parser could not settle."""
from __future__ import annotations

import pytest

from syami.application.session.router import refinement, route, task_word
from syami.application.tasks import syntax
from syami.application.tasks.clarify import answer, unsettled
from syami.domain.request import RequestKind


@pytest.mark.parametrize("text, expected", [
    ("just the ones in notes", ("keep", "the ones in notes")),
    ("only the ones from 2023", ("keep", "the ones from 2023")),
    ("exclude notes", ("drop", "notes")),
])
def test_refinements_of_the_latest_results(text, expected):
    assert refinement(text) == expected


@pytest.mark.parametrize("text, kind", [
    ("tell me about the second one", RequestKind.REFERENCE_ACTION),
    ("describe 3", RequestKind.REFERENCE_ACTION),
    ("details of R1.2", RequestKind.REFERENCE_ACTION),
    ("tell me about taxes", RequestKind.SEARCH),  # a topic, not a shown item
])
def test_an_inquiry_names_a_shown_item_or_is_a_search(text, kind):
    request = route(text)
    assert request is not None and request.kind is kind


def test_change_the_name_of_is_a_rename_and_files_in_a_folder_are_a_target():
    assert task_word("change the name of report.pdf to x.pdf") == "rename"
    assert task_word("change my plans") is None
    assert syntax._CHANGE_NAME.sub("rename ", "change the name of a.txt to b.txt") == "rename a.txt to b.txt"
    request = route("delete the files in temp")
    assert request is not None and request.kind is RequestKind.TASK


@pytest.mark.parametrize("text, name", [("a new folder Box", "Box"), ('new folder "My Box"', '"My Box"'),
                                        ("a folder called Box", "Box"), ("a fresh folder Box", "Box"),
                                        ("a brand new folder Box", "Box")])
def test_a_new_folder_by_name(text, name):
    match = syntax._FOLDER_CALLED.match(text)
    assert match is not None and (match.group("name") or match.group("name2")) == name


def test_a_missing_destination_asks_to_make_it():
    question = unsettled("move R1 to Box", syntax.TaskParseError("no such folder", phrase="Box"), ("C:\\W",))
    assert question is not None and "Make a new one?" in question.slot.prompt
    assert answer(question, "yes") == 'move R1 to a new folder called "Box"'


def test_a_name_with_two_matches_asks_which_by_folder():
    error = syntax.TaskParseError("two", phrase="same.txt",
                                  candidates=("C:\\W\\notes\\same.txt", "C:\\W\\papers\\same.txt"))
    question = unsettled("rename same.txt to x.txt", error, ("C:\\W",))
    assert question is not None and question.slot.prompt.startswith("There are 2")
    assert answer(question, "the one in papers") == 'rename "C:\\W\\papers\\same.txt" to x.txt'


def test_no_phrase_no_question():
    assert unsettled("move R1 to Box", syntax.TaskParseError("bad"), ("C:\\W",)) is None


@pytest.mark.parametrize("text, expected", [
    ("make a folder Batch_Z and move them there", "move them to a new folder called Batch_Z"),
    ("create a folder Basket and put the txt files from Semester_2 in it",
     "move the txt files from Semester_2 to a new folder called Basket"),
    ("make a folder X, then copy 1-3 into it", "copy 1-3 to a new folder called X"),
    ("make a folder X move them there", "move them to a new folder called X"),
])
def test_make_a_folder_then_act_on_files_there(text, expected):
    assert syntax.task_body(text) == expected


@pytest.mark.parametrize("text, body", [
    ("duplicate #1 into Reports", "copy #1 into Reports"),
    ("make a copy of the top one in Acme", "copy the top one in Acme"),
    ("back up the pdfs from 2024 into a new folder X", "copy the pdfs from 2024 into a new folder X"),
    ("call a.docx b.docx instead", "rename a.docx to b.docx"),
    # a chosen same-name item comes back as a quoted path, which may hold spaces
    ('call "C:\\My Space\\Inbox\\report.pdf" audit.pdf', 'rename "C:\\My Space\\Inbox\\report.pdf" to audit.pdf'),
    ("call this folder Clinic", "rename this folder to Clinic"), ("revert the last change", "undo the last change"),
    ("call it Pile", "call it Pile"),
    ("clear out temp", "delete the files in temp"),
    ("tidy up temp, grouping by type", "organise temp, grouping by type"),
    ("take the pdfs in Inbox and move them into a new X folder", "move the pdfs in Inbox into a new X folder"),
    ("the first 3 should go into a folder named X", "move the first 3 into a folder named X"),
    # left alone: the clean-up report, chat, and a question
    ("clean up temp", "clean up temp"), ("call me Sam", "call me Sam"),
    ("which file should go into Archive", "which file should go into Archive"),
])
def test_other_words_for_an_operation_use_its_verb(text, body):
    assert syntax.task_body(text) == body


def test_put_the_named_files_somewhere_is_a_move_but_put_the_kettle_on_is_not():
    assert task_word("put the pdfs from Inbox into Archive") == "move"
    assert task_word("put the kettle on the stove") is None


@pytest.mark.parametrize("text, search", [("count the pdfs", "all pdfs"), ("number of slide decks?", "all slide decks"),
                                          ("number of pages in the thesis", "number of pages in the thesis")])
def test_counting_forms(text, search):
    request = route(text)
    assert request is not None and request.search_text == search


def test_contents_folders_and_details_forms():
    from syami.application.session.router import contents_listing, folder_listing

    assert contents_listing("contents of Meetings please") == "Meetings"
    assert contents_listing("list what Acme contains") == "Acme"
    assert contents_listing("contents of a good essay") is None
    assert folder_listing("which folders exist here?") == ("",)
    request = route("what's the third file?")
    assert request is not None and request.args == ("details", "the third file")
    assert refinement("keep only what's in Reports") == ("keep", "in Reports")


@pytest.mark.parametrize("text, extensions", [("Markdown notes, all of them please", (".md",)),
                                              ("plain text files", (".txt",)),
                                              ("pdfs last changed in 2025", (".pdf",))])
def test_file_details_only_with_ordinary_filler(text, extensions):
    from syami.application.search.planning.planner import plan_query
    from syami.domain.query_plan import QueryMode

    plan = plan_query(text)
    assert plan.mode is QueryMode.METADATA_ONLY and plan.constraints[0].value == extensions
    assert plan_query("python notes").mode is not QueryMode.METADATA_ONLY


def test_setting_up_a_workspace_is_help_not_a_search():
    def routed(line):
        request = route(line)
        assert request is not None, line
        return request
    for line in ("how do I add a workspace?", "add a workspace", "please create a new workspace called Uni",
                 "switch workspace", "can you make another workspace?"):
        assert routed(line).command == "help", line
    for line in ("workspace notes about java", "find my workspace setup notes"):
        assert routed(line).kind is RequestKind.SEARCH, line
    assert routed("create a folder called Workspace").task is not None
