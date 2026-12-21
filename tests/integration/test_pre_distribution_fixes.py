"""Regression tests for the pre-distribution engineering pass (storage, workspace awareness, compound tasks, LLM warm-up, CLI clarity)."""
import io
from datetime import timedelta
from pathlib import Path
import time

import pyarrow as pa
import pytest

from syami.application.llm.runtime import LLMRuntime
from syami.application.reconciliation import SNAPSHOT_RETENTION
from syami.application.session.coordinator import (
    FolderTreeOutcome,
    Message,
    SearchOutcome,
    SessionCoordinator,
    TaskPreviewOutcome,
    TaskQuestionOutcome,
    TaskReportOutcome,
    WorkspaceInfo,
)
from syami.application.session.router import route
from syami.domain.request import RequestKind
from syami.domain.tasks import OperationResult, OpState, OperationKind, TaskReport, TaskState, TaskType
from syami.infrastructure.filesystem import recycle_bin
from syami.infrastructure.vector.schema import CHUNKS_SCHEMA, FILENAMES_SCHEMA, VECTOR_SCHEMA_VERSION
from syami.interface.console import make_console
from syami.interface.render import render
from syami.interface.render_tasks import render_task_report
from syami.interface.repl import execute
from tests.search_env import BagOfWordsEmbedder


def _wait_idle(session: SessionCoordinator, timeout: float = 60.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and session.pending_work() != 0:
        time.sleep(0.05)


def _turn(session: SessionCoordinator, text: str):
    req = session.route(text)
    con = make_console(file=io.StringIO(), width=120, color_system=None)
    out = execute(con, session, req)
    if out is not None:
        render(con, out)
    return req, out, con.file.getvalue()


def test_storage_schema_uses_float16_and_short_retention():
    assert VECTOR_SCHEMA_VERSION == 3
    assert CHUNKS_SCHEMA.field("vector").type == pa.list_(pa.float16(), 384)
    assert FILENAMES_SCHEMA.field("filename_vector").type == pa.list_(pa.float16(), 384)
    assert SNAPSHOT_RETENTION <= timedelta(seconds=5)


def test_workspace_awareness_overview_and_exploration(tmp_path, syami_home, monkeypatch):
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    root = tmp_path / "Space"
    (root / "University" / "DBMS").mkdir(parents=True)
    (root / "Research").mkdir(parents=True)
    (root / "University" / "DBMS" / "btree.md").write_text("# B-Trees\nB-tree indexing.", encoding="utf-8")
    (root / "Research" / "notes.txt").write_text("Social media campaign analysis.", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    _wait_idle(session)
    try:
        for q in (
            "tell me about my workspace",
            "summarize what is in this workspace",
            "how many files and folders do I have?",
            "what file types do I have in my workspace?",
        ):
            _, out, rendered = _turn(session, q)
            assert isinstance(out, WorkspaceInfo), f"{q!r} returned {type(out).__name__}"
            assert ".md (1)" in rendered and ".txt (1)" in rendered
            assert "Research" in rendered and "University" in rendered

        _, out_folders, _ = _turn(session, "what subdirectories exist here?")
        assert isinstance(out_folders, FolderTreeOutcome)

        _, out_all, _ = _turn(session, "can you list every file in the workspace?")
        assert isinstance(out_all, SearchOutcome) and len(out_all.result_set.items) == 2

        _, out_explore, _ = _turn(session, "explore the Research folder")
        assert isinstance(out_explore, SearchOutcome) and len(out_explore.result_set.items) == 1
        assert Path(out_explore.result_set.items[0].document.path).name == "notes.txt"

        _, out_show, _ = _turn(session, "show me what's in DBMS")
        assert isinstance(out_show, SearchOutcome) and len(out_show.result_set.items) == 1
        assert Path(out_show.result_set.items[0].document.path).name == "btree.md"
    finally:
        session.shutdown(timeout=30)


def test_compound_tasks_and_corrections_execute_on_disk(tmp_path, syami_home, monkeypatch):
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    root = tmp_path / "Space"
    (root / "University").mkdir(parents=True)
    (root / "Archive").mkdir(parents=True)
    (root / "a.md").write_text("# Doc A\nalpha notes.", encoding="utf-8")
    (root / "b.md").write_text("# Doc B\nbeta notes.", encoding="utf-8")
    (root / "app.py").write_text("def main(): pass", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    _wait_idle(session)
    try:
        # 1. Multi-turn: create folder then move result into "that folder"
        _, p1, _ = _turn(session, "create a folder called Staging")
        assert isinstance(p1, TaskPreviewOutcome)
        _, r1, txt1 = _turn(session, "yes")
        assert isinstance(r1, TaskReportOutcome) and (root / "Staging").is_dir()
        assert "Task 1 · create folder Staging" in txt1 and txt1.lower().count("done") == 0

        _, s1, _ = _turn(session, "find all markdown files")
        assert isinstance(s1, SearchOutcome) and len(s1.result_set.items) == 2
        _, p2, _ = _turn(session, "move 1 to that folder")
        assert isinstance(p2, TaskPreviewOutcome)
        _, r2, _ = _turn(session, "yes")
        assert isinstance(r2, TaskReportOutcome)
        assert len(list((root / "Staging").glob("*.md"))) == 1

        # 2. Compound with nested parent: create folder inside University and move markdown
        _turn(session, "find all python files")  # clear the stale complete markdown list before scoped move
        _, p3, _ = _turn(session, "create a folder called Notes inside University and move all markdown files there")
        assert isinstance(p3, TaskPreviewOutcome)
        _, r3, _ = _turn(session, "yes")
        assert isinstance(r3, TaskReportOutcome) and (root / "University" / "Notes").is_dir()

        # 3. Temporal prefix: first make a folder, then move python files
        _, p4, _ = _turn(session, "first make a folder called Pack, then move all python files into it")
        assert isinstance(p4, TaskPreviewOutcome)
        _, r4, _ = _turn(session, "yes")
        assert isinstance(r4, TaskReportOutcome) and (root / "Pack" / "app.py").exists()

        # 4. Operation correction on pending preview: copy -> actually move it instead
        _turn(session, "find all python files")
        _, p5, _ = _turn(session, "copy 1 to Archive")
        assert isinstance(p5, TaskPreviewOutcome) and p5.preview.plan.task_type is TaskType.COPY
        _, p6, _ = _turn(session, "actually move it instead")
        assert isinstance(p6, TaskPreviewOutcome) and p6.preview.plan.task_type is TaskType.MOVE
        _, r6, _ = _turn(session, "yes")
        assert isinstance(r6, TaskReportOutcome) and (root / "Archive" / "app.py").exists()
        assert not (root / "Pack" / "app.py").exists()
    finally:
        session.shutdown(timeout=30)


def test_new_folder_clarification_preserves_new_folder_intent(tmp_path, syami_home, monkeypatch):
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    root = tmp_path / "Space"
    root.mkdir()
    (root / "notes.md").write_text("# Notes\nhello", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    _wait_idle(session)
    try:
        _turn(session, "find all markdown files")
        _, q, txt = _turn(session, "move them into a new folder")
        assert isinstance(q, TaskQuestionOutcome)
        assert "new folder" in txt.lower()
        _, p, _ = _turn(session, "MD_Clarified")
        assert isinstance(p, TaskPreviewOutcome)
        _, r, _ = _turn(session, "yes")
        assert isinstance(r, TaskReportOutcome) and (root / "MD_Clarified" / "notes.md").exists()
    finally:
        session.shutdown(timeout=30)


def test_llm_background_warmup_prewarms_prefix_and_respects_indexing(tmp_path):
    calls = []

    class _FakeServer:
        alive = True
        def start(self): calls.append("start"); return 0.1
        def warm_up(self): calls.append("warm_up"); return 0.1
        def chat(self, messages, **kw):
            calls.append(("chat", len(messages), bool(kw.get("schema"))))
            return type("R", (), {"content": '{"kind":"command","command":"status"}', "seconds": 0.1,
                                   "prompt_tokens": 10, "completion_tokens": 5})()
        def stop(self): pass

    from syami.application.llm.runtime import Installation
    inst = Installation(tmp_path / "m.gguf", "Qwen3.5 4B", 3000, 0, ("llama-server.exe",), None)
    (tmp_path / "m.gguf").write_bytes(b"gguf")

    # Skipped while indexing is active
    rt_busy = LLMRuntime(resolve=lambda: inst, settings_file=tmp_path / "s.json", indexing=lambda: True,
                         server_factory=lambda _s: _FakeServer(),
                         memory=lambda: type("M", (), {"total_bytes": 16 * 2**30, "available_bytes": 10 * 2**30})())
    assert rt_busy.warm_up_background() is False
    assert calls == []

    # Runs when idle and enough memory
    rt_idle = LLMRuntime(resolve=lambda: inst, settings_file=tmp_path / "s.json", indexing=lambda: False,
                         server_factory=lambda _s: _FakeServer(),
                         memory=lambda: type("M", (), {"total_bytes": 16 * 2**30, "available_bytes": 10 * 2**30})())
    assert rt_idle.warm_up_background() is True
    assert calls[0] == "start" and calls[1] == "warm_up" and calls[2][0] == "chat" and calls[2][2] is True


def test_cli_task_report_is_concise_for_routine_completion():
    report = TaskReport(
        task_id=42,
        task_type=TaskType.MOVE,
        state=TaskState.DONE,
        results=(OperationResult(0, OperationKind.MOVE, r"C:\a\x.txt", r"C:\b\x.txt", OpState.DONE),),
        undo_note="Undo moves the items back.",
    )
    con = make_console(file=io.StringIO(), width=120, color_system=None)
    render_task_report(con, TaskReportOutcome(report))
    out = con.file.getvalue()
    assert "Task 42 · move x.txt" in out
    assert out.lower().count("done") == 0


def test_multi_root_enumeration_and_bare_folder_exploration(tmp_path, syami_home, monkeypatch):
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    r1 = tmp_path / "RootAlpha"
    r2 = tmp_path / "RootBeta"
    (r1 / "Docs").mkdir(parents=True)
    (r2 / "Code").mkdir(parents=True)
    (r1 / "alpha.txt").write_text("Alpha root file.", encoding="utf-8")
    (r1 / "Docs" / "plan.md").write_text("# Plan\nAlpha plan.", encoding="utf-8")
    (r2 / "beta.txt").write_text("Beta root file.", encoding="utf-8")
    (r2 / "Code" / "app.py").write_text("print('beta')", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Multi", [str(r1), str(r2)])
    _wait_idle(session)
    try:
        # Overview across both roots
        _, info, rendered = _turn(session, "describe this workspace")
        assert isinstance(info, WorkspaceInfo) and "4 files" in rendered

        # All-files enumeration across both roots
        _, all_out, _ = _turn(session, "show me every file in the workspace")
        assert isinstance(all_out, SearchOutcome) and len(all_out.result_set.items) == 4

        # Workspace-level contents across both roots
        _, ws_out, ws_txt = _turn(session, "show me what's in this workspace")
        assert isinstance(ws_out, SearchOutcome) and "RootAlpha" in ws_txt and "RootBeta" in ws_txt

        # Bare folder exploration without saying "folder" in LLM-off mode
        _, a_out, a_txt = _turn(session, "what is inside RootAlpha?")
        assert isinstance(a_out, SearchOutcome) and "alpha.txt" in a_txt
        _, b_out, b_txt = _turn(session, "what's in Code?")
        assert isinstance(b_out, SearchOutcome) and "app.py" in b_txt

        # Non-folder "what is inside ..." still falls back safely instead of reporting missing folder
        _, non_out, _ = _turn(session, "what is inside a volcano?")
        assert isinstance(non_out, Message) and non_out.code == "out_of_scope"
    finally:
        session.shutdown(timeout=30)


def test_missing_folder_contents_does_not_loop_with_llm(tmp_path, syami_home, monkeypatch):
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    root = tmp_path / "Space"
    (root / "Docs").mkdir(parents=True)
    (root / "Docs" / "notes.txt").write_text("hello notes", encoding="utf-8")

    # 1. Model-off mode: existing folder works, missing folder terminates cleanly
    s_off = SessionCoordinator(syami_home / "off.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    s_off.start()
    s_off.create_workspace("Space", [str(root)])
    _wait_idle(s_off)
    try:
        _, ok_off, ok_txt = _turn(s_off, "What's in Docs?")
        assert isinstance(ok_off, SearchOutcome) and "notes.txt" in ok_txt
        _, miss_off, _ = _turn(s_off, "What's in Downloads?")
        assert isinstance(miss_off, (Message, SearchOutcome))
    finally:
        s_off.shutdown(timeout=30)

    # 2. Stub LLM always returning contents("Downloads"): must be called at most once and never recurse
    calls = []

    class _LoopingContentsStubLLM:
        def usable(self) -> bool:
            return True

        def chat(self, *_a, **_k):
            calls.append(1)
            if len(calls) > 2:
                raise AssertionError("Interpreter was invoked repeatedly for the same missing-folder request")
            return type("R", (), {
                "content": '{"kind":"command","command":"contents","folder":"Downloads"}',
                "seconds": 0.01, "prompt_tokens": 10, "completion_tokens": 10,
            })()

        def shutdown(self) -> None:
            pass

    s_on = SessionCoordinator(syami_home / "on.db", embedder=BagOfWordsEmbedder(), vision=None,
                              llm=_LoopingContentsStubLLM(), interval_seconds=3600)
    s_on.start()
    s_on.create_workspace("Space", [str(root)])
    _wait_idle(s_on)
    try:
        _, ok_on, ok_txt = _turn(s_on, "What's in Docs?")
        assert isinstance(ok_on, SearchOutcome) and "notes.txt" in ok_txt
        _, miss_on, miss_txt = _turn(s_on, "What's in Downloads?")
        assert isinstance(miss_on, Message) and "no folder" in miss_txt.lower()
        assert len(calls) == 1
    finally:
        s_on.shutdown(timeout=30)


def test_recycle_bin_parity_llm_off(tmp_path, syami_home, monkeypatch):
    from syami.application.session.coordinator import TaskPreviewOutcome
    from syami.domain.tasks import OperationKind

    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError()))
    root = tmp_path / "Space"
    (root / "Trash_Backup").mkdir(parents=True)
    (root / "bin").mkdir(parents=True)
    (root / "doc.txt").write_text("important document", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    _wait_idle(session)
    try:
        for phrase in (
            "Move 1 to the Recycle Bin.",
            "Send 1 to Recycle Bin.",
            "Put 1 in the trash.",
            "Delete 1.",
        ):
            _turn(session, "/list txt files")
            _, out, _ = _turn(session, phrase)
            assert isinstance(out, TaskPreviewOutcome), f"{phrase!r} gave {out!r}"
            assert out.preview.plan.operations[0].kind is OperationKind.RECYCLE, f"{phrase!r} gave {out.preview.plan.operations[0].kind}"
            _turn(session, "no")

        # Ordinary folders with similar words must NOT be treated as Recycle Bin
        for folder_name in ("Trash_Backup", "bin"):
            _turn(session, "/list txt files")
            _, out, _ = _turn(session, f"Move 1 to {folder_name}")
            assert isinstance(out, TaskPreviewOutcome)
            assert out.preview.plan.operations[0].kind is OperationKind.MOVE
            assert folder_name in str(out.preview.plan.operations[0].destination)
            _turn(session, "no")
    finally:
        session.shutdown(timeout=30)


def test_unsupported_operations_return_cant_do_and_preserve_searches(tmp_path, syami_home):
    root = tmp_path / "Space"
    root.mkdir(parents=True)
    (root / "archive_notes.txt").write_text("archive 2024 notes and merge sort and extract text from pdf", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    _wait_idle(session)
    try:
        for unsupported in (
            "Create a file called notes.txt.",
            "make a new file named report.txt",
            "create an empty text file",
            "Compress 1 and 2.",
            "Archive 1 and 2 into backup.zip.",
            "Extract backup.zip to Documents.",
            "Merge FolderA into FolderB.",
        ):
            _, out, _ = _turn(session, unsupported)
            assert isinstance(out, Message) and out.code == "cant_do", f"{unsupported!r} gave {out!r}"

        for search_query in (
            "new files from last week",
            "new file format spec",
            "create files list",
            "archive notes",
            "archive 2024",
            "extract text from pdf",
            "merge sort notes",
        ):
            _, out, _ = _turn(session, search_query)
            assert isinstance(out, SearchOutcome), f"{search_query!r} gave {out!r}"
    finally:
        session.shutdown(timeout=30)


def test_trailing_preservation_qualifiers_keep_destination_and_operation(tmp_path, syami_home):
    from syami.application.session.coordinator import TaskPreviewOutcome
    from syami.domain.tasks import OperationKind

    root = tmp_path / "Space"
    (root / "FolderA").mkdir(parents=True)
    (root / "DestCopy").mkdir(parents=True)
    (root / "DestMove").mkdir(parents=True)
    (root / "FolderA" / "a.txt").write_text("file inside FolderA", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    _wait_idle(session)
    try:
        _, out_copy, _ = _turn(session, "Copy FolderA to DestCopy but leave the original intact.")
        assert isinstance(out_copy, TaskPreviewOutcome)
        assert out_copy.preview.plan.operations[0].kind is OperationKind.COPY
        assert Path(out_copy.preview.plan.operations[0].destination).parent == root / "DestCopy"
        _turn(session, "no")

        _, out_move, _ = _turn(session, "Move FolderA to DestMove and preserve its contents.")
        assert isinstance(out_move, TaskPreviewOutcome)
        assert out_move.preview.plan.operations[0].kind is OperationKind.MOVE
        assert Path(out_move.preview.plan.operations[0].destination).parent == root / "DestMove"
        _turn(session, "no")

        _turn(session, "/list txt files")
        _, out_copy_files, _ = _turn(session, "Copy 1 into DestCopy without deleting the originals.")
        assert isinstance(out_copy_files, TaskPreviewOutcome)
        assert out_copy_files.preview.plan.operations[0].kind is OperationKind.COPY
        assert Path(out_copy_files.preview.plan.operations[0].destination).parent == root / "DestCopy"
        _turn(session, "no")
    finally:
        session.shutdown(timeout=30)


def test_contrasting_move_vs_copy_disk_and_undo_pipeline(tmp_path, syami_home):
    from syami.application.session.coordinator import TaskPreviewOutcome, TaskReportOutcome
    from syami.domain.tasks import OperationKind

    root = tmp_path / "Space"
    src = root / "Src"
    dest = root / "Dest"
    src.mkdir(parents=True)
    dest.mkdir(parents=True)
    a_src = src / "alpha.txt"
    b_src = src / "beta.txt"
    a_src.write_text("alpha content v1", encoding="utf-8")
    b_src.write_text("beta content v1", encoding="utf-8")

    # 1. LLM-off full Move -> Undo -> Copy -> Undo sequence with real disk verification
    s_off = SessionCoordinator(syami_home / "off.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    s_off.start()
    s_off.create_workspace("Space", [str(root)])
    _wait_idle(s_off)
    try:
        _turn(s_off, "/list txt files")
        _, mv_prev, _ = _turn(s_off, "move 1 and 2 to Dest")
        assert isinstance(mv_prev, TaskPreviewOutcome) and mv_prev.preview.plan.operations[0].kind is OperationKind.MOVE
        assert not (dest / "alpha.txt").exists() and not (dest / "beta.txt").exists()

        _, mv_done, _ = _turn(s_off, "yes")
        assert isinstance(mv_done, TaskReportOutcome)
        assert not a_src.exists() and not b_src.exists()
        assert (dest / "alpha.txt").read_text(encoding="utf-8") == "alpha content v1"
        assert (dest / "beta.txt").read_text(encoding="utf-8") == "beta content v1"

        _, undo_mv_prev, _ = _turn(s_off, "/undo")
        assert isinstance(undo_mv_prev, TaskPreviewOutcome)
        _, undo_mv_done, _ = _turn(s_off, "yes")
        assert isinstance(undo_mv_done, TaskReportOutcome)
        assert a_src.read_text(encoding="utf-8") == "alpha content v1"
        assert b_src.read_text(encoding="utf-8") == "beta content v1"
        assert not (dest / "alpha.txt").exists() and not (dest / "beta.txt").exists()

        _turn(s_off, "/list txt files")
        _, cp_prev, _ = _turn(s_off, "copy 1 and 2 to Dest")
        assert isinstance(cp_prev, TaskPreviewOutcome) and cp_prev.preview.plan.operations[0].kind is OperationKind.COPY
        _, cp_done, _ = _turn(s_off, "yes")
        assert isinstance(cp_done, TaskReportOutcome)
        assert a_src.read_text(encoding="utf-8") == "alpha content v1"
        assert b_src.read_text(encoding="utf-8") == "beta content v1"
        assert (dest / "alpha.txt").read_text(encoding="utf-8") == "alpha content v1"
        assert (dest / "beta.txt").read_text(encoding="utf-8") == "beta content v1"

        _, undo_cp_prev, _ = _turn(s_off, "/undo")
        assert isinstance(undo_cp_prev, TaskPreviewOutcome)
        _, undo_cp_done, _ = _turn(s_off, "yes")
        assert isinstance(undo_cp_done, TaskReportOutcome)
        assert a_src.read_text(encoding="utf-8") == "alpha content v1"
        assert b_src.read_text(encoding="utf-8") == "beta content v1"
        assert not (dest / "alpha.txt").exists() and not (dest / "beta.txt").exists()
    finally:
        s_off.shutdown(timeout=30)

    # 2. Stub LLM-on: contrasting move vs copy via interpreter -> preview -> yes -> disk -> undo -> yes -> disk
    from syami.application.llm.runtime import LLMState

    replies = iter([
        '{"kind":"task","task":"move","search_text":"the first two","destination":"Dest"}',
        '{"kind":"task","task":"copy","search_text":"the first two","destination":"Dest"}',
    ])

    class _TaskStubLLM:
        def usable(self) -> bool:
            return True

        def status(self):
            return type("S", (), {"state": LLMState.READY})()

        def chat(self, *_a, **_k):
            return type("R", (), {
                "content": next(replies),
                "seconds": 0.01, "prompt_tokens": 10, "completion_tokens": 10,
            })()

        def shutdown(self) -> None:
            pass

    s_on = SessionCoordinator(syami_home / "on.db", embedder=BagOfWordsEmbedder(), vision=None,
                              llm=_TaskStubLLM(), interval_seconds=3600)
    s_on.start()
    s_on.create_workspace("Space", [str(root)])
    _wait_idle(s_on)
    try:
        _turn(s_on, "/list txt files")
        _, mv_prev, _ = _turn(s_on, "move the first two over to Dest")
        assert isinstance(mv_prev, TaskPreviewOutcome) and mv_prev.preview.plan.operations[0].kind is OperationKind.MOVE
        _turn(s_on, "yes")
        assert not a_src.exists() and (dest / "alpha.txt").exists()
        _turn(s_on, "/undo")
        _turn(s_on, "yes")
        assert a_src.exists() and not (dest / "alpha.txt").exists()

        _turn(s_on, "/list txt files")
        _, cp_prev, _ = _turn(s_on, "copy the first two over to Dest")
        assert isinstance(cp_prev, TaskPreviewOutcome) and cp_prev.preview.plan.operations[0].kind is OperationKind.COPY
        _turn(s_on, "yes")
        assert a_src.exists() and (dest / "alpha.txt").exists()
        _turn(s_on, "/undo")
        _turn(s_on, "yes")
        assert a_src.exists() and not (dest / "alpha.txt").exists()
    finally:
        s_on.shutdown(timeout=30)


def test_contradictory_move_with_keep_originals_asks_clarification(tmp_path, syami_home):
    from syami.application.session.coordinator import TaskPreviewOutcome, TaskQuestionOutcome, TaskReportOutcome
    from syami.domain.tasks import OperationKind

    root = tmp_path / "Space"
    (root / "FolderA").mkdir(parents=True)
    (root / "DestMove").mkdir(parents=True)
    src_file = root / "FolderA" / "a.txt"
    src_file.write_text("original content", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600)
    session.start()
    session.create_workspace("Space", [str(root)])
    _wait_idle(session)
    try:
        # 1. "Move FolderA to DestMove without deleting the originals." -> clarification, no preview, no execution
        _, q1, _ = _turn(session, "Move FolderA to DestMove without deleting the originals.")
        assert isinstance(q1, TaskQuestionOutcome)
        assert not (root / "DestMove" / "FolderA").exists()
        assert src_file.exists()

        # Answering "yes" must NOT execute or generate a preview for an unresolved conflict
        _, after_yes, _ = _turn(session, "yes")
        assert not isinstance(after_yes, (TaskPreviewOutcome, TaskReportOutcome))
        assert not (root / "DestMove" / "FolderA").exists()
        assert src_file.exists()

        # Re-ask and answer "copy" -> COPY preview (and executing keeps original)
        _, q1_copy, _ = _turn(session, "Move FolderA to DestMove without deleting the originals.")
        assert isinstance(q1_copy, TaskQuestionOutcome)
        _, prev_copy, _ = _turn(session, "copy")
        assert isinstance(prev_copy, TaskPreviewOutcome)
        assert prev_copy.preview.plan.operations[0].kind is OperationKind.COPY
        _turn(session, "no")

        # 2. "Move these files to DestMove but keep the originals intact." -> clarification, then MOVE when answered "move"
        _turn(session, "/list txt files")
        _, q2, _ = _turn(session, "Move these files to DestMove but keep the originals intact.")
        assert isinstance(q2, TaskQuestionOutcome)
        assert not (root / "DestMove" / "a.txt").exists()
        assert src_file.exists()

        _, prev_move, _ = _turn(session, "move")
        assert isinstance(prev_move, TaskPreviewOutcome)
        assert prev_move.preview.plan.operations[0].kind is OperationKind.MOVE
        _turn(session, "no")
    finally:
        session.shutdown(timeout=30)
