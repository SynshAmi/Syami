"""D-129: follow-up questions about a result, and file tasks that say "here", "my workspace", "a folder called X",
"the archive" or "it". Everything runs in tmp_path; the Recycle Bin is replaced by a failure."""
import io
import os
import subprocess
import time

import pytest

from syami.application.session.coordinator import (
    Message, PassageOutcome, SearchOutcome, SessionCoordinator, TaskPreviewOutcome, TaskQuestionOutcome,
    TaskReportOutcome)
from syami.application.session.references import parse_selection
from syami.domain.request import RequestKind
from syami.infrastructure.filesystem import recycle_bin
from syami.interface.console import make_console
from syami.interface.render import render
from tests.search_env import BagOfWordsEmbedder

SURVEY = ("Field notes for the river project.\n"
          "We walked the north bank and counted birds.\n"
          "The survey used two drones over the river to map the flood plain.\n"
          "Budget figures are in the other file.\n")


def make_session(home, roots):
    session = SessionCoordinator(home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Work", [str(r) for r in roots])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and session.pending_work() != 0:
        time.sleep(0.05)
    return session


@pytest.fixture
def work(tmp_path, syami_home, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "restore", never)
    root = tmp_path / "Work"
    (root / "Projects" / "Archive").mkdir(parents=True)
    (root / "river_survey.txt").write_text(SURVEY, encoding="utf-8")
    (root / "budget_plan.txt").write_text("Quarterly budget plan for the river project and its costs.", encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        yield session, root
    finally:
        session.shutdown(timeout=30)


def say(session, text):
    request = session.route(text)
    assert request is not None
    return request, session.handle(request)


def destinations(preview):
    return [op.destination for op in preview.preview.plan.operations if op.destination]


# --- follow-up questions about one result -------------------------------------------------------------------------

def test_a_question_about_a_result_answers_with_its_passage_not_the_list(work):
    session, _ = work
    _, results = say(session, "river survey drones")
    assert isinstance(results, SearchOutcome)
    document = results.result_set.items[0].document
    assert document is not None
    first = document.filename
    request, outcome = say(session, "Where is drones mentioned in file one?")
    assert request.kind is RequestKind.REFERENCE_ACTION and request.args[0] == "passage"
    assert isinstance(outcome, PassageOutcome) and outcome.number == 1
    if first == "river_survey.txt":
        assert outcome.excerpts and "drones" in outcome.excerpts[0][1]
    buffer = io.StringIO()
    render(make_console(file=buffer, width=120, color_system=None), outcome)
    text = buffer.getvalue()
    assert "#   Name" not in text and "results" not in text.split("\n")[0]  # the list is not repeated


def test_the_answer_names_the_place_and_says_plainly_when_it_is_not_there(work):
    session, _ = work
    say(session, "river survey drones")
    number = next(i for i, item in enumerate(session.latest().items, 1) if item.document.filename == "river_survey.txt")
    _, found = say(session, f"what does {number} say about drones?")
    assert isinstance(found, PassageOutcome) and found.excerpts and "drones" in found.excerpts[0][1]
    _, missing = say(session, f"does {number} mention submarines?")
    assert isinstance(missing, PassageOutcome) and missing.excerpts == () and missing.readable
    buffer = io.StringIO()
    render(make_console(file=buffer, width=120, color_system=None), missing)
    assert "isn't mentioned in river_survey.txt" in buffer.getvalue()


def test_a_search_that_happens_to_say_in_stays_a_search(work):
    session, _ = work
    request, _ = say(session, "find notes in the Downloads folder")
    assert request.kind is not RequestKind.REFERENCE_ACTION


def test_number_words_name_results_but_the_first_one_still_means_first():
    for text, number in (("file one", 1), ("item two", 2), ("one", 1)):
        phrase = parse_selection(text)
        assert phrase is not None and phrase.numbers == (number,)
    first_one = parse_selection("the first one")
    assert first_one is not None and first_one.first == 1 and first_one.numbers == ()


# --- "here", "my workspace", "a folder called X", folder names ---------------------------------------------------

def test_a_folder_inside_the_current_workspace_folder_is_understood(work):
    session, root = work
    _, preview = say(session, "Create a folder named Temporary inside the current workspace folder")
    assert isinstance(preview, TaskPreviewOutcome)
    assert destinations(preview) == [str(root / "Temporary")]
    _, report = say(session, "yes")
    assert isinstance(report, TaskReportOutcome) and (root / "Temporary").is_dir()
    _, preview = say(session, "create a scratch folder here")
    assert isinstance(preview, TaskPreviewOutcome) and destinations(preview) == [str(root / "scratch")]


def test_move_to_an_existing_folder_name_or_a_folder_called_x_stays_in_the_workspace(work):
    session, root = work
    say(session, "budget plan")
    _, preview = say(session, "move 1 to the archive")
    assert isinstance(preview, TaskPreviewOutcome)
    assert str(root / "Projects" / "Archive") in [os.path.dirname(d) for d in destinations(preview)]
    say(session, "no")
    _, preview = say(session, "move 1 into a folder called Documents")  # never the real Documents
    assert isinstance(preview, TaskPreviewOutcome)
    assert all(d.startswith(str(root)) for d in destinations(preview))
    say(session, "no")
    _, asked = say(session, "move 1 to Nowhere")  # D-136: asked whether to make it, never made unasked
    assert isinstance(asked, TaskQuestionOutcome) and not (root / "Nowhere").exists()


def test_it_means_the_file_just_looked_at_and_otherwise_syami_asks(work):
    session, root = work
    _, asked = say(session, "move it to the archive")  # nothing looked at yet
    assert isinstance(asked, Message) and asked.code == "which_file"
    say(session, "budget plan")
    number = next(i for i, item in enumerate(session.latest().items, 1) if item.document.filename == "budget_plan.txt")
    say(session, f"details {number}")
    _, preview = say(session, "move it to the archive")
    assert isinstance(preview, TaskPreviewOutcome)
    moved = [op for op in preview.preview.plan.operations if op.source]
    assert [os.path.basename(op.source) for op in moved] == ["budget_plan.txt"]


def test_a_bare_folder_name_goes_in_the_workspace_after_a_yes(work):
    """D-134: "create a folder called Moved" names no place; the workspace's one folder is it, shown before a yes."""
    session, root = work
    _, preview = say(session, "create a folder called Moved")
    assert isinstance(preview, TaskPreviewOutcome) and not (root / "Moved").exists()
    assert [op.destination for op in preview.preview.plan.operations] == [str(root / "Moved")]
    say(session, "yes")
    assert (root / "Moved").is_dir()


def test_where_am_i_names_the_workspace_and_its_folder(work):
    """D-134: "what is the current directory we are in" shows the active workspace, not search results."""
    session, root = work
    _, outcome = say(session, "what is the current directory we are in")
    assert type(outcome).__name__ == "WorkspaceInfo" and outcome.summary.active
    assert [os.path.normcase(f.path) for f in outcome.folders] == [os.path.normcase(str(root))]
    buffer = io.StringIO()
    render(make_console(file=buffer, width=120, color_system=None), outcome)
    assert "Work  (active)" in buffer.getvalue()


def test_a_move_preview_is_short(work):
    """D-134: action, source, destination, the count and the question; no routine undo or Recycle Bin notes."""
    session, root = work
    say(session, "budget plan")
    number = next(i for i, item in enumerate(session.latest().items, 1) if item.document.filename == "budget_plan.txt")
    _, preview = say(session, f"move {number} to Projects")
    assert isinstance(preview, TaskPreviewOutcome)
    buffer = io.StringIO()
    render(make_console(file=buffer, width=250, color_system=None), preview)  # wide: the temporary paths are long
    shown = buffer.getvalue()
    assert "budget_plan.txt" in shown and "1 item" in shown and "Type yes" in shown
    assert "Undo moves" not in shown and "Recycle Bin on" not in shown and len(shown.splitlines()) <= 6


def test_a_workspace_with_two_folders_asks_which_one_is_here(tmp_path, syami_home):
    one, two = tmp_path / "One", tmp_path / "Two"
    for folder in (one, two):
        folder.mkdir()
        (folder / "note.txt").write_text("a note about the harbour", encoding="utf-8")
    session = make_session(syami_home, [one, two])
    try:
        _, asked = say(session, "create folder Temporary here")
        assert isinstance(asked, TaskQuestionOutcome) and not (one / "Temporary").exists() and not (two / "Temporary").exists()
        assert [label for _, label, _ in asked.question.slot.options] == ["One", "Two"]
        _, plan = say(session, "Two")  # the answer completes the words; it still needs its yes
        assert [op.destination for op in plan.pending.preview.plan.operations] == [str(two / "Temporary")] and not (two / "Temporary").exists()
    finally:
        session.shutdown(timeout=30)


def test_a_folder_name_never_follows_a_junction_out_of_the_workspace(work, tmp_path):
    session, root = work
    outside = tmp_path / "Outside"
    outside.mkdir()
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "Exit"), str(outside)], capture_output=True)
    if made.returncode != 0:
        pytest.skip("could not create a junction here")
    (outside / "Hidden").mkdir()
    say(session, "budget plan")
    _, asked = say(session, "move 1 to Hidden")  # only reachable through the junction
    assert isinstance(asked, TaskQuestionOutcome)  # D-136: "make a new one?", a folder in the workspace
    _, preview = say(session, "yes")
    assert isinstance(preview, TaskPreviewOutcome)
    assert all(d.startswith(str(root)) and "Exit" not in d for d in destinations(preview))
