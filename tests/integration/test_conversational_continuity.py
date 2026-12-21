"""Conversational continuity, topic switching, task pause/resume, and multi-handle refinement tests."""
import os
from pathlib import Path
import time

import pytest

from syami.application.interpreter.interpreter import SessionContext, validate
from syami.application.session.coordinator import (
    Message, SearchOutcome, SessionCoordinator, TaskPreviewOutcome, TaskQuestionOutcome, TaskReportOutcome)
from syami.application.session.router import route
from syami.domain.request import RequestKind, Source
from syami.infrastructure.filesystem import recycle_bin
from tests.search_env import BagOfWordsEmbedder


def _say(session: SessionCoordinator, text: str):
    req = session.route(text)
    assert req is not None
    return req, session.handle(req)


@pytest.fixture
def workspace(tmp_path, syami_home, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "restore", never)
    root = tmp_path / "Space"
    (root / "Inbox").mkdir(parents=True)
    (root / "Archive").mkdir(parents=True)
    (root / "temp").mkdir(parents=True)
    (root / "Inbox" / "a.txt").write_text("alpha text note", encoding="utf-8")
    (root / "Inbox" / "b.pdf").write_bytes(b"%PDF-1.4\nbeta")
    (root / "Archive" / "c.pdf").write_bytes(b"%PDF-1.4\ngamma")
    (root / "temp" / "d.txt").write_text("temp scratch", encoding="utf-8")
    t2025 = time.mktime((2025, 6, 15, 12, 0, 0, 0, 0, -1))
    t2024 = time.mktime((2024, 6, 15, 12, 0, 0, 0, -1, -1)) if False else time.mktime((2024, 6, 15, 12, 0, 0, 0, 0, -1))
    os.utime(root / "Inbox" / "b.pdf", (t2025, t2025))
    os.utime(root / "Archive" / "c.pdf", (t2024, t2024))

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None,
                                 interval_seconds=3600)
    session.start()
    session.create_workspace("TestSpace", [str(root)])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and session.pending_work() != 0:
        time.sleep(0.05)
    try:
        yield session, root
    finally:
        session.shutdown(timeout=30)


def test_topic_switch_and_return_to_earlier_handle(workspace):
    session, _ = workspace
    _, r1 = _say(session, "every single one of my TXT files")
    assert isinstance(r1, SearchOutcome)
    assert r1.result_set.kind == "complete"
    assert r1.result_set.handle == "R1"
    assert len(r1.result_set.items) == 2

    # Switch topic to Archive contents (R2)
    _, r2 = _say(session, "what does Archive have in it?")
    assert isinstance(r2, SearchOutcome)
    assert r2.folder is not None and r2.result_set.handle == "R2"

    # Return to R1 and narrow it to Inbox
    _, r3 = _say(session, "narrow R1 to Inbox")
    assert isinstance(r3, SearchOutcome)
    assert len(r3.result_set.items) == 1
    assert Path(r3.result_set.items[0].document.path).name == "a.txt"


def test_pending_preview_survives_side_question_and_resumes(workspace):
    session, root = workspace
    _, listed = _say(session, "all txt files in Inbox")
    assert isinstance(listed, SearchOutcome) and len(listed.result_set.items) == 1

    _, preview = _say(session, "move 1 to Archive")
    assert isinstance(preview, TaskPreviewOutcome)

    # Interrupt with a side question
    _, side = _say(session, "what does temp have in it?")
    assert isinstance(side, SearchOutcome)

    # "yes" must NOT execute the paused preview before resuming
    _, nope = _say(session, "yes")
    assert isinstance(nope, Message) and nope.code == "nothing_to_confirm"
    assert (root / "Inbox" / "a.txt").exists()

    # Resume restores and re-validates the preview, then yes executes
    _, resumed = _say(session, "resume")
    assert isinstance(resumed, TaskPreviewOutcome)
    _, done = _say(session, "yes")
    assert isinstance(done, TaskReportOutcome)
    assert not (root / "Inbox" / "a.txt").exists()
    assert (root / "Archive" / "a.txt").exists()


def test_pending_clarification_survives_side_question_and_resumes(workspace):
    session, _ = workspace
    _, q = _say(session, "organise temp")
    assert isinstance(q, TaskQuestionOutcome)

    _, side = _say(session, "list folders")
    assert not isinstance(side, TaskQuestionOutcome)

    _, resumed = _say(session, "continue")
    assert isinstance(resumed, TaskQuestionOutcome)

    _, preview = _say(session, "by type")
    assert isinstance(preview, TaskPreviewOutcome)


def test_rich_session_context_and_target_handle_validation():
    ctx = SessionContext(
        latest_handle="R2",
        latest_search='files in:"temp"',
        latest_count=1,
        workspace="TestSpace",
        latest_complete=True,
        recent_sets=(("R1", "all pdf files", 5, True),),
        last_item="R1.2 (b.pdf)",
        last_folder="temp (R2)",
        pending_task="paused: move to Archive (awaiting yes/no)",
        folders=("Archive", "Inbox", "temp"),
        recent_turns=("all pdf files -> R1(5)", "what is in temp -> R2(1)"),
    )
    desc = ctx.describe()
    assert "Earlier sets: R1 \"all pdf files\" (5, complete)." in desc
    assert "Last item: R1.2 (b.pdf)." in desc
    assert "Pending task: paused: move to Archive (awaiting yes/no)." in desc
    assert "Workspace folders: Archive, Inbox, temp." in desc

    refined = validate({"kind": "refine_search", "search_text": "all pdf files in Inbox", "target_handle": "R1"},
                       "back to R1, only Inbox", ctx)
    assert refined.request.kind is RequestKind.SEARCH
    assert refined.request.args == ("R1",)

    resumed = validate({"kind": "command", "command": "resume_task"}, "resume what we were doing", ctx)
    assert resumed.request.kind is RequestKind.COMMAND and resumed.request.command == "resume_task"

    contents = validate({"kind": "command", "command": "contents", "folder": "Inbox"},
                        "show me what Inbox has", ctx)
    assert contents.request.command == "contents" and contents.request.args == ("Inbox",)


def test_routing_and_grammar_improvements(workspace):
    session, root = workspace
    # Unsupported file ops stay deterministic (not sent to LLM)
    req = route("zip a.txt")
    assert req is not None and not req.free_form
    _, cant = _say(session, "zip a.txt")
    assert isinstance(cant, Message) and cant.code == "cant_do"

    # Page turn phrasing
    req_prev = route("show the previous page")
    assert req_prev is not None and req_prev.kind is RequestKind.COMMAND and req_prev.command == "previous"

    # "located in" as metadata-only complete list
    _, loc = _say(session, "PDF files located in Inbox")
    assert isinstance(loc, SearchOutcome) and loc.result_set.kind == "complete"
    assert [Path(r.document.path).name for r in loc.result_set.items] == ["b.pdf"]

    # Compound "gather ... from ... into a new folder ..." and "move the ... that are in ..."
    _, g1 = _say(session, "gather all pdfs from Inbox into a new folder Out1")
    assert isinstance(g1, TaskPreviewOutcome)
    _, g2 = _say(session, "move the pdfs that are in Inbox into a new folder called Out2")
    assert isinstance(g2, TaskPreviewOutcome)


def test_f1_off_topic_interruption_preserves_pending_preview(workspace):
    session, root = workspace
    _, listed = _say(session, "all txt files in Inbox")
    assert isinstance(listed, SearchOutcome) and len(listed.result_set.items) == 1

    _, preview = _say(session, "move 1 to Archive")
    assert isinstance(preview, TaskPreviewOutcome)

    _, oot = _say(session, "what is the weather in Tokyo?")
    assert isinstance(oot, Message) and oot.code == "out_of_scope"

    _, nope = _say(session, "yes")
    assert isinstance(nope, Message) and nope.code == "nothing_to_confirm"
    assert (root / "Inbox" / "a.txt").exists()

    _, resumed = _say(session, "resume")
    assert isinstance(resumed, TaskPreviewOutcome)
    _, done = _say(session, "yes")
    assert isinstance(done, TaskReportOutcome)
    assert (root / "Archive" / "a.txt").exists()


def test_f2_deterministic_command_during_clarification_with_llm_on(workspace):
    class FakeLLM:
        def usable(self):
            return True

        def chat(self, *_a, **_k):
            raise AssertionError("deterministic command should not call LLM")

        def shutdown(self):
            pass

    session, _ = workspace
    session._llm = FakeLLM()
    _, q = _say(session, "organise temp")
    assert isinstance(q, TaskQuestionOutcome)

    _, folders = _say(session, "list all folders")
    assert type(folders).__name__ == "FolderTreeOutcome"

    _, resumed = _say(session, "continue")
    assert isinstance(resumed, TaskQuestionOutcome)


def test_f3_complete_enumeration_in_temp_under_temp_parent(tmp_path, syami_home, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    root = tmp_path / "Temp" / "Space"
    (root / "temp").mkdir(parents=True)
    (root / "Inbox").mkdir(parents=True)
    (root / "temp" / "draft.md").write_text("# Draft", encoding="utf-8")
    (root / "temp" / "note.txt").write_text("note", encoding="utf-8")
    (root / "Inbox" / "other.md").write_text("# Other", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None,
                                 interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and session.pending_work() != 0:
        time.sleep(0.05)
    try:
        _, md = _say(session, "all markdown files in temp")
        assert isinstance(md, SearchOutcome) and md.result_set.kind == "complete"
        assert [Path(r.document.path).name for r in md.result_set.items] == ["draft.md"]

        _, txt = _say(session, "all txt files in temp")
        assert isinstance(txt, SearchOutcome) and txt.result_set.kind == "complete"
        assert [Path(r.document.path).name for r in txt.result_set.items] == ["note.txt"]
    finally:
        session.shutdown(timeout=30)


def test_f4_incomplete_imperative_task_routes_to_task_not_search(workspace):
    session, _ = workspace
    req, out = _say(session, "Move the project files")
    assert req.kind is RequestKind.TASK
    assert not isinstance(out, SearchOutcome)
    assert route("move out checklist for the flat").kind is RequestKind.SEARCH
    assert route("delete wali files kahan hain").kind is RequestKind.SEARCH


def test_f5_duplicate_name_clarification_when_new_name_shares_stem(tmp_path, syami_home, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    root = tmp_path / "Space"
    (root / "Archive" / "2024_Old_Notes").mkdir(parents=True)
    (root / "Research" / "Distributed Systems").mkdir(parents=True)
    (root / "Archive" / "2024_Old_Notes" / "report.pdf").write_bytes(b"%PDF-1.4\na")
    (root / "Research" / "Distributed Systems" / "report.pdf").write_bytes(b"%PDF-1.4\nb")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None,
                                 interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and session.pending_work() != 0:
        time.sleep(0.05)
    try:
        _, q = _say(session, "rename report.pdf to old_report.pdf")
        assert isinstance(q, TaskQuestionOutcome)
        _, preview = _say(session, "the one in Archive")
        assert isinstance(preview, TaskPreviewOutcome)
        assert "Archive" in preview.preview.plan.operations[0].source
    finally:
        session.shutdown(timeout=30)


def test_f6_workspace_overview_and_projects_routing():
    r1 = route("Which workspace am I currently working in?")
    assert r1 is not None and r1.kind is RequestKind.COMMAND and r1.command == "workspaces"
    r2 = route("Give me an overview of this workspace")
    assert r2 is not None and r2.kind is RequestKind.COMMAND and r2.command == "workspaces"
    r3 = route("What projects do I have here?")
    assert r3 is not None and r3.kind is RequestKind.COMMAND and r3.command == "folders"


def test_how_to_topic_query_searches_instead_of_out_of_scope(tmp_path, syami_home, monkeypatch):
    from syami.application.session.router import needs_model

    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)

    assert needs_model("how to track a robot position with noisy sensors") is False
    assert route("how to track a robot position with noisy sensors").free_form is False
    assert needs_model("how are you?") is True
    assert route("how are you?").free_form is True
    assert needs_model("how do I sort these?") is True

    root = tmp_path / "Space"
    root.mkdir()
    (root / "Target").mkdir()
    (root / "robotics_notes.txt").write_text(
        "Kalman filters estimate the hidden state of a noisy system from measurements over time.", encoding="utf-8"
    )

    class _RejectIfCalledLLM:
        def usable(self) -> bool:
            return True

        def chat(self, *_a, **_k):
            raise AssertionError("how-to topic search should not invoke the LLM")

        def shutdown(self) -> None:
            pass

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None,
                                 llm=_RejectIfCalledLLM(), interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and session.pending_work() != 0:
        time.sleep(0.05)
    try:
        req, out = _say(session, "how to track a robot position with noisy sensors")
        assert req.kind is RequestKind.SEARCH and not req.free_form
        assert isinstance(out, SearchOutcome) and len(out.result_set.items) >= 1
        assert Path(out.result_set.items[0].document.path).name == "robotics_notes.txt"

        target = root / "Target"
        kinds = [type(_say(session, line)[1]).__name__ for line in (f"move 1 to {target}", "yes", "/undo", "yes")]
        assert kinds == ["TaskPreviewOutcome", "TaskReportOutcome", "TaskPreviewOutcome", "TaskReportOutcome"]
        assert (root / "robotics_notes.txt").exists()
    finally:
        session.shutdown(timeout=30)
