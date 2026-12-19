"""D-136: conversation failures found by the synthetic evaluation (eval/conversation, corpus2). Plain file details
make complete lists, refinements of the latest results, the folder just listed as "that folder", a pending plan's new
name corrected, a missing destination or a same-named file asked about, a vanished file left out of a re-preview, and
an inquiry about a shown item. Everything runs in tmp_path; the Recycle Bin is replaced by a failure."""
import os

import pytest

from syami.application.session.coordinator import (
    DetailsOutcome, Message, SearchOutcome, TaskPreviewOutcome, TaskQuestionOutcome, TaskReportOutcome)
from syami.infrastructure.filesystem import recycle_bin
from tests.integration.test_conversation_context import make_session, say


@pytest.fixture
def work(tmp_path, syami_home, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "restore", never)
    root = tmp_path / "Work"
    for folder in ("notes", "papers", "scraps"):
        (root / folder).mkdir(parents=True)
    files = {"notes/java_basics.md": "Java basics: classes and objects.", "notes/river_notes.md": "The river walk.",
             "notes/same.txt": "one of two", "papers/same.txt": "the other one", "papers/kalman.md": "Kalman filter.",
             "scraps/draft.txt": "a draft", "scraps/scratch.txt": "scratch"}
    for name, text in files.items():
        (root / name).write_text(text, encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        yield session, root
    finally:
        session.shutdown(timeout=30)


def names(outcome):
    return sorted(i.document.filename for i in outcome.result_set.items if i.document)


def sources(preview, root):
    return sorted(os.path.relpath(op.source, root) for op in preview.preview.plan.operations
                  if op.source and op.kind.value in ("move", "copy", "rename", "recycle"))


def test_plain_file_details_are_a_complete_list_and_a_new_name_can_be_corrected(work):
    session, root = work
    _, listed = say(session, "txt files in scraps")
    assert isinstance(listed, SearchOutcome) and listed.result_set.kind == "complete"
    assert names(listed) == ["draft.txt", "scratch.txt"]
    _, preview = say(session, "move those into a new folder called Box")
    assert isinstance(preview, TaskPreviewOutcome)
    _, corrected = say(session, "no wait, name it Pile")
    assert isinstance(corrected, TaskPreviewOutcome) and corrected.preview.approvable
    assert not (root / "Pile").exists()  # nothing before the yes
    _, done = say(session, "yes")
    assert isinstance(done, TaskReportOutcome)
    assert sorted(os.listdir(root / "Pile")) == ["draft.txt", "scratch.txt"] and not (root / "Box").exists()


def test_refinements_filter_a_complete_list_and_only_md_files_still_lists(work):
    session, _ = work
    _, listed = say(session, "Only MD files")
    assert isinstance(listed, SearchOutcome) and names(listed) == ["java_basics.md", "kalman.md", "river_notes.md"]
    _, kept = say(session, "just the ones in notes")
    assert isinstance(kept, SearchOutcome) and names(kept) == ["java_basics.md", "river_notes.md"]
    _, listed = say(session, "md files")
    _, dropped = say(session, "exclude notes")
    assert isinstance(dropped, SearchOutcome) and names(dropped) == ["kalman.md"]


def test_the_folder_just_listed_is_that_folder(work):
    session, root = work
    _, contents = say(session, "what's in the scraps folder")
    assert isinstance(contents, SearchOutcome) and contents.folder
    _, preview = say(session, "rename that folder to Scratchpad")
    assert isinstance(preview, TaskPreviewOutcome)
    assert sources(preview, root) == ["scraps"]


def test_a_missing_destination_is_asked_and_made_only_after_the_yes(work):
    session, root = work
    _, question = say(session, "move the markdown files in notes to Group_7")
    assert isinstance(question, TaskQuestionOutcome)
    _, preview = say(session, "make a new one")
    assert isinstance(preview, TaskPreviewOutcome) and not (root / "Group_7").exists()
    assert sources(preview, root) == [os.path.join("notes", "java_basics.md"), os.path.join("notes", "river_notes.md")]


def test_a_same_named_file_is_asked_about_and_answered_by_its_folder(work):
    session, root = work
    _, question = say(session, "rename same.txt to other.txt")
    assert isinstance(question, TaskQuestionOutcome)
    _, preview = say(session, "the one in papers")
    assert isinstance(preview, TaskPreviewOutcome) and sources(preview, root) == [os.path.join("papers", "same.txt")]


def test_sorting_a_named_folder_asks_how(work):
    session, _ = work
    _, question = say(session, "organise the scraps folder")
    assert isinstance(question, TaskQuestionOutcome) and question.question.slot.name == "key"


def test_deleting_the_files_in_a_folder_is_a_preview(work):
    session, root = work
    _, preview = say(session, "delete the files in scraps")
    assert isinstance(preview, TaskPreviewOutcome)
    assert sources(preview, root) == [os.path.join("scraps", "draft.txt"), os.path.join("scraps", "scratch.txt")]


def test_a_vanished_file_is_left_out_of_the_re_preview(work):
    session, root = work
    _, preview = say(session, "move all txt files in scraps to a new folder called Kept")
    assert isinstance(preview, TaskPreviewOutcome)
    (root / "scraps" / "draft.txt").unlink()
    _, again = say(session, "yes")
    assert isinstance(again, TaskPreviewOutcome) and again.stale_reason and "left out" in again.stale_reason
    _, done = say(session, "yes")
    assert isinstance(done, TaskReportOutcome) and os.listdir(root / "Kept") == ["scratch.txt"]


def test_an_inquiry_about_a_shown_item_gives_its_details(work):
    session, _ = work
    say(session, "show me all markdown files")
    _, details = say(session, "tell me about the second one")
    assert isinstance(details, DetailsOutcome)


def test_tell_me_about_a_topic_is_still_a_search(work):
    session, _ = work
    _, outcome = say(session, "tell me about kalman")
    assert not isinstance(outcome, (DetailsOutcome, Message))


def test_a_task_naming_a_file_by_description_finds_it_or_asks_which(work):
    session, root = work
    _, preview = say(session, "copy the kalman filter notes to scraps")  # one confident match: its preview
    assert isinstance(preview, TaskPreviewOutcome) and sources(preview, root) == [os.path.join("papers", "kalman.md")]
    say(session, "no")
    _, asked = say(session, "move the same file to scraps")  # two matches: which one, never a guess
    assert isinstance(asked, TaskQuestionOutcome)
    _, preview = say(session, "the one in papers")
    assert isinstance(preview, TaskPreviewOutcome) and sources(preview, root) == [os.path.join("papers", "same.txt")]
    assert not (root / "scraps" / "same.txt").exists()


def test_other_wordings_reach_the_same_plans(work):
    """"call this folder X" renames the folder just listed; "the file <name>" names a file, not the last item;
    "make that folder X instead" renames the folder a pending plan would create; "create the folder" answers the
    question about a missing destination; "revert" is undo."""
    session, root = work
    say(session, "what's in the papers folder")
    _, renamed = say(session, "call this folder Clinic")
    assert isinstance(renamed, TaskPreviewOutcome) and renamed.preview.approvable
    say(session, "no")
    (root / "scraps" / "trip_plan.xlsx").write_text("x", encoding="utf-8")
    _, rename = say(session, "rename the file trip_plan.xlsx as trip_renamed.xlsx")
    assert isinstance(rename, TaskPreviewOutcome) and sources(rename, root) == [os.path.join("scraps", "trip_plan.xlsx")]
    say(session, "no")
    _, asked = say(session, "put the txt files from scraps into Pick_Box")
    assert isinstance(asked, TaskQuestionOutcome)
    _, made = say(session, "create the folder")
    assert isinstance(made, TaskPreviewOutcome) and made.preview.approvable
    say(session, "no")
    say(session, "move txt files in scraps into a new folder called Box")
    _, corrected = say(session, "make that folder Set_Aside instead")
    assert isinstance(corrected, TaskPreviewOutcome)
    say(session, "yes")
    assert sorted(os.listdir(root / "Set_Aside")) == ["draft.txt", "scratch.txt"]
    _, undo = say(session, "revert the last change")
    assert isinstance(undo, TaskPreviewOutcome)
    say(session, "yes")
    assert sorted(os.listdir(root / "scraps")) == ["draft.txt", "scratch.txt", "trip_plan.xlsx"]


def test_call_it_answers_the_name_question(work):
    session, root = work
    _, asked = say(session, "make a new folder with all the txt files in scraps")
    assert isinstance(asked, TaskQuestionOutcome)
    _, preview = say(session, "call it Pile")
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
