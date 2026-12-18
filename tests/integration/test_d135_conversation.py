"""D-135: everyday requests the walkthrough read as searches. Folder contents, "the 4 one", an empty-out with the
folder removed (and its undo), a folder made for a set of files, bare names, corrections, leave-out and narrowing,
"only MD files" as a complete list, and a plain "can't do that". Everything runs in tmp_path; the Recycle Bin is
replaced by a failure."""
import os

import pytest

from syami.application.session.coordinator import (
    Message, SearchOutcome, TaskPreviewOutcome, TaskQuestionOutcome, TaskReportOutcome)
from syami.application.session.router import route
from syami.domain.request import RequestKind
from syami.infrastructure.filesystem import recycle_bin
from tests.integration.test_conversation_context import make_session, say


@pytest.fixture
def work(tmp_path, syami_home, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "restore", never)
    root = tmp_path / "Work"
    for folder in ("notes", "papers", "temp"):
        (root / folder).mkdir(parents=True)
    (root / "notes" / "java_basics.md").write_text("Java basics: classes and objects.", encoding="utf-8")
    (root / "notes" / "river_notes.md").write_text("Notes from the river walk.", encoding="utf-8")
    (root / "papers" / "java_streams.pdf.txt").write_text("not a pdf", encoding="utf-8")
    (root / "papers" / "kalman.txt").write_text("Kalman filter derivation.", encoding="utf-8")
    (root / "temp" / "draft.txt").write_text("a draft", encoding="utf-8")
    (root / "temp" / "scratch.txt").write_text("scratch", encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        yield session, root
    finally:
        session.shutdown(timeout=30)


def names(outcome):
    return sorted(i.document.filename for i in outcome.result_set.items if i.document)


def moves(preview, root):
    return sorted((os.path.relpath(op.source, root), op.kind.value) for op in preview.preview.plan.operations
                  if op.source)


@pytest.mark.parametrize("text, kind", [
    ("Show me the contents of the notes folder", RequestKind.COMMAND),
    ("yeah, the 2 one", RequestKind.REFERENCE_ACTION),
    ("show more", RequestKind.COMMAND),
    ("bring all files out of temp folder and delete temp folder", RequestKind.TASK),
    ("leave out the pdfs", RequestKind.REFERENCE_ACTION),
    ("now just the ones in notes", RequestKind.REFERENCE_ACTION),
])
def test_everyday_requests_are_not_searches(text, kind):
    request = route(text)
    assert request is not None and request.kind is kind


def test_folder_contents_are_listed_not_searched(work):
    session, root = work
    _, outcome = say(session, "show me the contents of the notes folder")
    assert isinstance(outcome, SearchOutcome) and outcome.folder
    assert names(outcome) == ["java_basics.md", "river_notes.md"]


def test_an_unsupported_request_is_said_plainly(work):
    session, _ = work
    _, outcome = say(session, "send this file to my email")
    assert isinstance(outcome, Message) and outcome.code == "cant_do"


def test_empty_out_moves_everything_up_removes_the_folder_and_undo_restores_it(work):
    session, root = work
    _, preview = say(session, "bring all files out of temp folder and delete temp folder")
    assert isinstance(preview, TaskPreviewOutcome)
    assert moves(preview, root) == [("temp", "remove_empty_folder"), (os.path.join("temp", "draft.txt"), "move"),
                                    (os.path.join("temp", "scratch.txt"), "move")]
    assert (root / "temp").is_dir()  # nothing before the yes
    _, report = say(session, "yes")
    assert isinstance(report, TaskReportOutcome)
    assert not (root / "temp").exists() and (root / "draft.txt").exists() and (root / "scratch.txt").exists()
    say(session, "undo")
    say(session, "yes")
    assert sorted(os.listdir(root / "temp")) == ["draft.txt", "scratch.txt"] and not (root / "draft.txt").exists()


def test_a_folder_containing_files_asks_its_name_and_the_answer_is_only_the_name(work):
    session, root = work
    _, asked = say(session, "Create a folder containing all Markdown files")
    assert isinstance(asked, TaskQuestionOutcome)
    _, preview = say(session, "name the folder MD TEST")
    assert isinstance(preview, TaskPreviewOutcome)
    targets = {os.path.dirname(op.destination) for op in preview.preview.plan.operations if op.source}
    assert targets == {str(root / "MD TEST")}
    assert moves(preview, root) == [(os.path.join("notes", "java_basics.md"), "move"),
                                    (os.path.join("notes", "river_notes.md"), "move")]


def test_a_bare_name_resolves_to_the_folder_and_rename_is_previewed(work):
    session, root = work
    _, preview = say(session, "rename notes to MD_Files")
    assert isinstance(preview, TaskPreviewOutcome)
    assert [op.destination for op in preview.preview.plan.operations] == [str(root / "MD_Files")]


def test_a_correction_replaces_the_destination(work):
    session, root = work
    say(session, "list all md files")
    _, first = say(session, "move them to papers")
    assert isinstance(first, TaskPreviewOutcome)
    _, preview = say(session, "actually put them in temp instead")
    assert isinstance(preview, TaskPreviewOutcome)
    assert {os.path.dirname(op.destination) for op in preview.preview.plan.operations} == {str(root / "temp")}


def test_only_md_files_is_the_complete_list_and_leave_out_and_narrow_derive_from_it(work):
    session, root = work
    _, listed = say(session, "Only MD files.")
    assert isinstance(listed, SearchOutcome) and listed.result_set.kind == "complete"
    assert names(listed) == ["java_basics.md", "river_notes.md"]
    _, narrowed = say(session, "now just the java ones")
    assert names(narrowed) == ["java_basics.md"]
    say(session, "txt and md files")
    _, left = say(session, "leave out the md files")
    assert left.result_set.items and all(not i.document.filename.endswith(".md") for i in left.result_set.items)
