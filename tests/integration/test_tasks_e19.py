"""E19: the task engine's safety suite (ASSISTANT_TASKS_MODELS §7–§11, T1–T10; D-071, D-085, D-087).

Temporary trees only (CODING_RULES §4.5); the Recycle Bin is a double (tests/task_env.py) unless
SYAMI_E19_REAL_BIN=1 (test_real_recycle_bin_round_trip). Cross-volume moves run the staged mechanism on
one volume (forced), as M1 round 1 did; the two-volume run needs SYAMI_E19_SECOND_VOLUME.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from syami.application.tasks import executor as executor_module
from syami.application.tasks.executor import Executor
from syami.application.tasks.journal import DuplicateExecution, Journal
from syami.application.tasks.planning import explicit_selection
from syami.application.tasks.service import StalePreview, TaskService
from syami.application.tasks.undo import UndoUnavailable
from syami.domain.tasks import (
    PARTIAL_SUFFIX,
    IN_FLIGHT,
    OpState,
    TaskReport,
    TaskSpec,
    TaskState,
    TaskType,
    UndoAvailability,
    name_problem,
)
from syami.infrastructure.filesystem import operations as fsops
from tests.task_env import FakeRecycleBin, SimulatedCrash, make_env, snapshot, write


def service(tmp_path: Path, **options) -> TaskService:
    return TaskService(tmp_path / "syami_home" / "syami.sqlite3", make_env(tmp_path, **options))


def fake(svc: TaskService) -> FakeRecycleBin:
    recycler = svc.env.recycler
    assert isinstance(recycler, FakeRecycleBin)
    return recycler


def run(svc: TaskService, spec: TaskSpec) -> TaskReport:
    pending = svc.preview(spec)
    assert pending.preview.approvable, [i.message for i in pending.preview.blocking]
    report = svc.execute(pending)
    assert isinstance(report, TaskReport)
    return report


def undo(svc: TaskService, task_id: int | None = None) -> TaskReport:
    return run(svc, TaskSpec(TaskType.UNDO, undo_task=task_id))


def spec(kind: TaskType, paths=(), destination=None, new_paths=()) -> TaskSpec:
    return TaskSpec(kind, explicit_selection([str(p) for p in paths]) if paths else None,
                    str(destination) if destination else None, new_paths=tuple(str(p) for p in new_paths))


@pytest.fixture
def work(tmp_path):
    root = tmp_path / "work"
    write(root / "a.txt", "alpha")
    write(root / "b.pdf", "bravo")
    write(root / "folder" / "inner.txt", "inner")
    write(root / "folder" / "sub" / "deep.md", "deep")
    (root / "dest").mkdir()
    return root


# --- create folder -----------------------------------------------------------------------------------

def test_create_folder_and_undo(tmp_path, work):
    svc = service(tmp_path)
    report = run(svc, spec(TaskType.CREATE_FOLDER, new_paths=[work / "new" / "deeper"]))
    assert report.state is TaskState.DONE and (work / "new" / "deeper").is_dir()
    assert len(report.results) == 2  # the missing parent is an explicit, previewed operation
    undo(svc)
    assert not (work / "new").exists()


def test_create_folder_refuses_existing_and_bad_names(tmp_path, work):
    svc = service(tmp_path)
    assert {i.code for i in svc.preview(spec(TaskType.CREATE_FOLDER, new_paths=[work / "dest"])).preview.issues} == {"exists"}
    assert "bad_name" in {i.code for i in svc.preview(spec(TaskType.CREATE_FOLDER, new_paths=[work / "CON"])).preview.issues}
    assert "bad_name" in {i.code for i in svc.preview(spec(TaskType.CREATE_FOLDER, new_paths=[work / "x?"])).preview.issues}


def test_undo_of_created_folder_keeps_it_when_not_empty(tmp_path, work):
    svc = service(tmp_path)
    run(svc, spec(TaskType.CREATE_FOLDER, new_paths=[work / "made"]))
    write(work / "made" / "mine.txt", "user data")
    report = undo(svc)
    assert report.results[0].state is OpState.SKIPPED and (work / "made" / "mine.txt").exists()


# --- rename ------------------------------------------------------------------------------------------

def test_rename_round_trip(tmp_path, work):
    svc = service(tmp_path)
    before = snapshot(work)
    run(svc, spec(TaskType.RENAME, [work / "a.txt"], "renamed.txt"))
    assert (work / "renamed.txt").read_text() == "alpha" and not (work / "a.txt").exists()
    undo(svc)
    assert snapshot(work) == before


def test_rename_collision_is_blocking_and_never_overwrites(tmp_path, work):
    svc = service(tmp_path)
    preview = svc.preview(spec(TaskType.RENAME, [work / "a.txt"], "b.pdf")).preview
    assert not preview.approvable and preview.blocking[0].code == "collision"
    assert (work / "b.pdf").read_text() == "bravo"


def test_case_only_rename_is_allowed(tmp_path, work):
    svc = service(tmp_path)
    run(svc, spec(TaskType.RENAME, [work / "a.txt"], "A.txt"))
    assert "A.txt" in os.listdir(work)
    undo(svc)
    assert "a.txt" in os.listdir(work)


def test_rename_extension_change_is_a_warning(tmp_path, work):
    preview = service(tmp_path).preview(spec(TaskType.RENAME, [work / "a.txt"], "a.md")).preview
    assert preview.approvable and preview.warnings[0].code == "extension_change"


def _renamed_to(preview) -> list[str]:
    return [os.path.basename(op.destination) for op in preview.plan.operations if op.destination]


@pytest.mark.parametrize("typed, final", [("notes", "notes.txt"), ("notes.v2", "notes.v2.txt"),
                                          ("draft.final", "draft.final.txt"), ("notes.TXT", "notes.TXT"),
                                          ("notes.md", "notes.md"), ("Offer 2026", "Offer 2026.txt")])
def test_rename_keeps_the_extension_unless_one_is_typed(tmp_path, work, typed, final):
    """D-131: a new name without a known extension keeps the file's own; the preview names the exact result."""
    preview = service(tmp_path).preview(spec(TaskType.RENAME, [work / "a.txt"], typed)).preview
    assert preview.approvable and _renamed_to(preview) == [final]
    assert [w.code for w in preview.warnings] == (["extension_change"] if final == "notes.md" else [])


def test_rename_with_the_kept_extension_still_checks_collisions(tmp_path, work):
    write(work / "b.txt", "other")
    preview = service(tmp_path).preview(spec(TaskType.RENAME, [work / "a.txt"], "b")).preview
    assert not preview.approvable and preview.blocking[0].code == "collision"
    assert (work / "b.txt").read_text() == "other"


def test_rename_of_a_folder_takes_the_name_as_typed(tmp_path, work):
    (work / "Project.old").mkdir()
    preview = service(tmp_path).preview(spec(TaskType.RENAME, [work / "Project.old"], "Project")).preview
    assert preview.approvable and _renamed_to(preview) == ["Project"]


def test_rename_keeping_the_extension_runs_and_undoes(tmp_path, work):
    svc = service(tmp_path)
    run(svc, spec(TaskType.RENAME, [work / "a.txt"], "renamed"))
    assert (work / "renamed.txt").exists() and not (work / "a.txt").exists()
    undo(svc)
    assert (work / "a.txt").exists() and not (work / "renamed.txt").exists()


def test_rename_to_another_folder_is_refused(tmp_path, work):
    preview = service(tmp_path).preview(spec(TaskType.RENAME, [work / "a.txt"], str(work / "dest" / "a.txt"))).preview
    assert preview.blocking[0].code == "rename_moves"


@pytest.mark.parametrize("name", ["CON", "nul.txt", "a<b", "trail.", "trail ", "COM1.log", ""])
def test_windows_name_rules(name):
    assert name_problem(name) is not None


# --- move and copy (same volume) ---------------------------------------------------------------------------

def test_move_files_and_folder_round_trip(tmp_path, work):
    svc = service(tmp_path)
    before = snapshot(work)
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt", work / "folder"], work / "dest"))
    assert report.state is TaskState.DONE
    assert (work / "dest" / "folder" / "sub" / "deep.md").read_text() == "deep" and not (work / "folder").exists()
    undo(svc)
    assert snapshot(work) == before


def test_move_creates_missing_destination_explicitly_and_undo_removes_it(tmp_path, work):
    svc = service(tmp_path)
    before = snapshot(work)
    pending = svc.preview(spec(TaskType.MOVE, [work / "a.txt"], work / "archive" / "2024"))
    kinds = [op.kind.value for op in pending.preview.plan.operations]
    assert kinds == ["create_folder", "create_folder", "move"]
    svc.execute(pending)
    assert (work / "archive" / "2024" / "a.txt").exists()
    undo(svc)
    assert snapshot(work) == before


def test_existing_destination_folder_is_used_not_recreated(tmp_path, work):
    write(work / "dest" / "keep.txt", "existing")
    svc = service(tmp_path)
    pending = svc.preview(spec(TaskType.COPY, [work / "a.txt"], work / "dest"))
    assert [op.kind.value for op in pending.preview.plan.operations] == ["copy"]
    svc.execute(pending)
    assert (work / "dest" / "keep.txt").read_text() == "existing"


def test_collision_with_existing_file_blocks_and_nothing_changes(tmp_path, work):
    write(work / "dest" / "a.txt", "someone else's")
    svc = service(tmp_path)
    before = snapshot(work)
    preview = svc.preview(spec(TaskType.MOVE, [work / "a.txt", work / "b.pdf"], work / "dest")).preview
    assert not preview.approvable and [i.code for i in preview.blocking] == ["collision"]
    assert snapshot(work) == before


def test_two_items_with_the_same_name_collide_in_the_plan(tmp_path, work):
    write(work / "other" / "a.txt", "second a")
    preview = service(tmp_path).preview(spec(TaskType.COPY, [work / "a.txt", work / "other" / "a.txt"], work / "dest")).preview
    assert "collision_in_plan" in {i.code for i in preview.blocking}


def test_folder_into_itself_is_refused(tmp_path, work):
    preview = service(tmp_path).preview(spec(TaskType.MOVE, [work / "folder"], work / "folder" / "sub")).preview
    assert "cycle" in {i.code for i in preview.blocking}


def test_protected_locations_and_drive_roots_are_refused(tmp_path, work):
    svc = service(tmp_path, protected=(os.path.normcase(str(work / "folder")),))
    assert svc.preview(spec(TaskType.RECYCLE, [work / "folder" / "inner.txt"])).preview.blocking[0].code == "protected"
    assert svc.preview(spec(TaskType.COPY, [work / "a.txt"], work / "folder")).preview.blocking[0].code == "protected"
    assert svc.preview(spec(TaskType.RECYCLE, ["C:\\"])).preview.blocking[0].code in ("drive_root", "protected")


def test_copy_is_verified_and_undo_recycles_the_copy(tmp_path, work):
    svc = service(tmp_path)
    report = run(svc, spec(TaskType.COPY, [work / "folder", work / "a.txt"], work / "dest"))
    assert report.state is TaskState.DONE
    assert fsops.tree_digest(str(work / "folder")) == fsops.tree_digest(str(work / "dest" / "folder"))
    assert not list(work.rglob(f"*{PARTIAL_SUFFIX}"))
    undo(svc)
    assert not (work / "dest" / "folder").exists() and (work / "folder").exists()
    assert any(Path(item).exists() for item in fake(svc).records)  # copies went to the bin, not deleted


def test_undo_never_recycles_a_copy_edited_since(tmp_path, work):
    svc = service(tmp_path)
    run(svc, spec(TaskType.COPY, [work / "a.txt"], work / "dest"))
    (work / "dest" / "a.txt").write_text("edited by the user")
    pending = svc.preview(TaskSpec(TaskType.UNDO))
    assert pending.preview.availability is UndoAvailability.UNAVAILABLE and not pending.preview.approvable
    assert (work / "dest" / "a.txt").read_text() == "edited by the user"


def test_undo_never_overwrites_a_new_occupant(tmp_path, work):
    svc = service(tmp_path)
    run(svc, spec(TaskType.MOVE, [work / "a.txt", work / "b.pdf"], work / "dest"))
    write(work / "a.txt", "new file the user made")
    pending = svc.preview(TaskSpec(TaskType.UNDO))
    assert pending.preview.availability is UndoAvailability.PARTLY_AVAILABLE
    report = svc.execute(pending)
    assert isinstance(report, TaskReport)
    assert (work / "a.txt").read_text() == "new file the user made" and (work / "b.pdf").exists()
    assert (work / "dest" / "a.txt").read_text() == "alpha"


# --- approval invalidation, duplicates and batches ------------------------------------------------------

def test_source_changed_after_preview_voids_the_approval(tmp_path, work):
    svc = service(tmp_path)
    pending = svc.preview(spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    (work / "a.txt").write_text("changed after the preview")
    outcome = svc.execute(pending)
    assert isinstance(outcome, StalePreview) and (work / "a.txt").exists() and not (work / "dest" / "a.txt").exists()
    assert svc.history() == []  # nothing was journaled: nothing ran


def test_destination_appearing_after_preview_voids_the_approval(tmp_path, work):
    svc = service(tmp_path)
    pending = svc.preview(spec(TaskType.COPY, [work / "a.txt"], work / "dest"))
    write(work / "dest" / "a.txt", "appeared")
    outcome = svc.execute(pending)
    assert isinstance(outcome, StalePreview) and not outcome.fresh.preview.approvable
    assert (work / "dest" / "a.txt").read_text() == "appeared"


def test_same_approval_never_executes_twice(tmp_path, work):
    svc = service(tmp_path)
    pending = svc.preview(spec(TaskType.COPY, [work / "a.txt"], work / "dest"))
    Executor(svc.journal, svc.env).run(pending.preview)
    with pytest.raises(DuplicateExecution):
        Executor(svc.journal, svc.env).run(pending.preview)
    again = svc.execute(pending)  # through the service the destination now exists: stale, never re-run
    assert isinstance(again, StalePreview)


def test_change_between_operations_is_skipped_and_reported(tmp_path, work):
    def change(op):
        if op.source and op.source.endswith("a.txt"):
            (work / "b.pdf").write_text("changed mid-task")

    svc = service(tmp_path, hooks={"after_move": change})
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt", work / "b.pdf"], work / "dest"))
    assert [r.state for r in report.results] == [OpState.DONE, OpState.SKIPPED]
    assert report.state is TaskState.PARTIAL and (work / "b.pdf").exists()


def test_failure_stops_the_batch_and_the_rest_is_not_started(tmp_path, work, monkeypatch):
    calls = []

    def denied(source, destination):
        calls.append(source)
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(executor_module.fsops, "move_no_replace", denied)
    svc = service(tmp_path)
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt", work / "b.pdf"], work / "dest"))
    assert [r.state for r in report.results] == [OpState.FAILED, OpState.NOT_STARTED]
    assert len(calls) == 1 and (work / "a.txt").exists() and (work / "b.pdf").exists()


def test_file_in_use_is_skipped(tmp_path, work):
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    handle = kernel32.CreateFileW(str(work / "a.txt"), 0x80000000, 0, None, 3, 0x80, None)  # no sharing
    try:
        svc = service(tmp_path)
        report = run(svc, spec(TaskType.MOVE, [work / "a.txt", work / "b.pdf"], work / "dest"))
        assert report.results[0].state is OpState.SKIPPED and "in use" in (report.results[0].detail or "")
        assert report.results[1].state is OpState.DONE
    finally:
        kernel32.CloseHandle(handle)
    assert (work / "a.txt").read_text() == "alpha"


# --- recycle ---------------------------------------------------------------------------------------------

def test_recycle_and_restore_round_trip(tmp_path, work):
    svc = service(tmp_path)
    before = snapshot(work)
    report = run(svc, spec(TaskType.RECYCLE, [work / "a.txt", work / "folder"]))
    assert all(r.state is OpState.DONE and r.bin_item for r in report.results)
    assert not (work / "a.txt").exists()
    undo(svc)
    assert snapshot(work) == before


def test_recycle_refused_when_bin_would_purge_older_items(tmp_path, work):
    svc = service(tmp_path, capacity=60 * 1024 * 1024)  # margin is 50 MB: nearly no room
    write(work / "big.bin", "x" * (11 * 1024 * 1024))
    before = snapshot(work)
    preview = svc.preview(spec(TaskType.RECYCLE, [work / "big.bin"])).preview
    assert not preview.approvable and preview.blocking[0].code == "recycle_refused"
    assert "Alternatives" in preview.blocking[0].message
    assert snapshot(work) == before


@pytest.mark.parametrize("option", [{"disabled": True}, {"unreadable": True}])
def test_recycle_refused_when_the_bin_cannot_be_trusted(tmp_path, work, option):
    preview = service(tmp_path, **option).preview(spec(TaskType.RECYCLE, [work / "a.txt"])).preview
    assert not preview.approvable and (work / "a.txt").exists()


def test_permanent_deletion_by_windows_is_reported_never_as_recycled(tmp_path, work):
    svc = service(tmp_path, permanent=True)
    report = run(svc, spec(TaskType.RECYCLE, [work / "a.txt", work / "b.pdf"]))
    assert report.results[0].state is OpState.PERMANENTLY_DELETED
    assert report.results[1].state is OpState.NOT_STARTED and (work / "b.pdf").exists()


def test_shell_refusal_leaves_the_item(tmp_path, work):
    report = run(service(tmp_path, refuse=True), spec(TaskType.RECYCLE, [work / "a.txt"]))
    assert report.results[0].state is OpState.FAILED and (work / "a.txt").read_text() == "alpha"


def test_restore_unavailable_when_the_bin_item_is_gone(tmp_path, work):
    svc = service(tmp_path)
    report = run(svc, spec(TaskType.RECYCLE, [work / "a.txt", work / "b.pdf"]))
    os.remove(str(report.results[0].bin_item))  # Windows or the user emptied it
    pending = svc.preview(TaskSpec(TaskType.UNDO))
    assert pending.preview.availability is UndoAvailability.PARTLY_AVAILABLE
    assert any("no longer in the Recycle Bin" in i.message for i in pending.preview.warnings)


# --- cross-volume move (staged) ---------------------------------------------------------------------------

def test_cross_volume_move_copies_verifies_then_recycles(tmp_path, work):
    svc = service(tmp_path, cross=True)
    before = snapshot(work)
    report = run(svc, spec(TaskType.MOVE, [work / "folder", work / "a.txt"], work / "dest"))
    assert report.state is TaskState.DONE and all(r.bin_item for r in report.results)
    assert not (work / "folder").exists() and (work / "dest" / "folder" / "sub" / "deep.md").read_text() == "deep"
    undo(svc)
    assert snapshot(work) == before


def test_cross_volume_source_changed_after_copy_is_kept(tmp_path, work):
    svc = service(tmp_path, cross=True, hooks={"after_published": lambda op: (work / "a.txt").write_text("edited")})
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    assert report.results[0].state is OpState.INTERRUPTED_BOTH_EXIST
    assert (work / "a.txt").read_text() == "edited" and (work / "dest" / "a.txt").read_text() == "alpha"
    assert report.state is TaskState.NEEDS_ATTENTION


def test_cross_volume_bin_refusal_keeps_both_and_finish_completes(tmp_path, work):
    svc = service(tmp_path, cross=True)
    bin_ = svc.env.recycler
    assert isinstance(bin_, FakeRecycleBin)
    bin_.refuse = True
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    assert report.results[0].state is OpState.INTERRUPTED_BOTH_EXIST
    bin_.refuse = False
    finish = run(svc, TaskSpec(TaskType.FINISH, undo_task=report.task_id))
    assert finish.state is TaskState.DONE and not (work / "a.txt").exists() and (work / "dest" / "a.txt").exists()
    undo(svc, report.task_id)  # the finished move undoes like any completed move
    assert (work / "a.txt").read_text() == "alpha" and not (work / "dest" / "a.txt").exists()


def task_state(svc: TaskService, task_id: int) -> TaskState:
    task = svc.journal.task(task_id)
    assert task is not None
    return task.state


def test_cross_volume_undo_with_copy_kept_is_reported_partly_undone(tmp_path, work):
    """Regression: the original came back but the copy could not be recycled. Never reported as undone."""
    svc = service(tmp_path, cross=True)
    move = run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    fake(svc).refuse = True  # the shell refuses the copy's recycle
    report = undo(svc)
    assert [r.state for r in report.results] == [OpState.DONE, OpState.FAILED]
    assert report.state is TaskState.PARTIAL
    assert (work / "a.txt").read_text() == "alpha" and (work / "dest" / "a.txt").read_text() == "alpha"
    original = svc.journal.operations(move.task_id)[0]
    assert original.state is OpState.INTERRUPTED_BOTH_EXIST and "partly undone" in (original.detail or "")
    assert task_state(svc, move.task_id) is TaskState.PARTLY_UNDONE
    fake(svc).refuse = False  # the remaining step can be undone later
    again = undo(svc, move.task_id)
    assert again.state is TaskState.DONE and not (work / "dest" / "a.txt").exists()
    assert task_state(svc, move.task_id) is TaskState.UNDONE


def test_cross_volume_undo_never_recycles_the_copy_if_the_original_was_not_restored(tmp_path, work):
    svc = service(tmp_path, cross=True)
    move = run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    pending = svc.preview(TaskSpec(TaskType.UNDO))
    assert pending.preview.approvable
    write(work / "a.txt", "occupant")  # the original place is taken between preview and execution
    report = Executor(svc.journal, svc.env).run(pending.preview)
    assert [r.state for r in report.results] == [OpState.SKIPPED, OpState.SKIPPED]
    assert "copy is kept" in (report.results[1].detail or "")
    assert (work / "dest" / "a.txt").read_text() == "alpha" and (work / "a.txt").read_text() == "occupant"
    assert svc.journal.operations(move.task_id)[0].state is OpState.DONE  # nothing reversed, nothing claimed
    assert task_state(svc, move.task_id) is TaskState.DONE


def test_copy_verification_mismatch_removes_the_copy(tmp_path, work):
    def corrupt(op):
        Path(op.destination + PARTIAL_SUFFIX).write_text("corrupted")

    svc = service(tmp_path, cross=True, hooks={"after_copied": corrupt})
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    assert report.results[0].state is OpState.FAILED
    assert (work / "a.txt").read_text() == "alpha" and not list((work / "dest").iterdir())


def test_destination_appearing_before_publish_is_left_untouched(tmp_path, work):
    svc = service(tmp_path, cross=True, hooks={"after_verified": lambda op: write(Path(op.destination), "occupant")})
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    assert report.results[0].state is OpState.SKIPPED
    assert (work / "dest" / "a.txt").read_text() == "occupant" and (work / "a.txt").read_text() == "alpha"
    assert not (work / "dest" / ("a.txt" + PARTIAL_SUFFIX)).exists()


@pytest.mark.skipif(not os.environ.get("SYAMI_E19_SECOND_VOLUME"),
                    reason="needs a second, disposable volume (SYAMI_E19_SECOND_VOLUME=<folder on it>); "
                           "a VHDX needs an elevated setup (spikes/m1/xdrive/vhd_setup.ps1)")
def test_real_two_volume_move(tmp_path, work):  # pragma: no cover - environment-dependent
    target = Path(os.environ["SYAMI_E19_SECOND_VOLUME"]) / f"syami_e19_{os.getpid()}"
    target.mkdir()
    svc = TaskService(tmp_path / "syami_home" / "syami.sqlite3")
    assert not fsops.same_volume(str(work), str(target))
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt"], target))
    assert report.state is TaskState.DONE and (target / "a.txt").read_text() == "alpha"
    undo(svc)
    assert (work / "a.txt").read_text() == "alpha"


# --- crash at every boundary, then recovery ----------------------------------------------------------------

CRASHES = [
    ("create_folder", TaskType.CREATE_FOLDER, ["after_started", "after_mkdir"]),
    ("rename", TaskType.RENAME, ["after_started", "after_move"]),
    ("move", TaskType.MOVE, ["after_started", "after_move"]),
    ("copy", TaskType.COPY, ["after_started", "mid_copy", "after_copy", "after_copied", "after_verified", "after_publish"]),
    ("xmove", TaskType.MOVE, ["after_started", "mid_copy", "after_copy", "after_copied", "after_verified",
                              "after_publish", "after_published", "after_recycle_started", "after_recycle",
                              "after_source_removed"]),
    ("recycle", TaskType.RECYCLE, ["after_started", "after_recycle_started", "after_recycle"]),
]
CRASH_CASES = [(name, kind, label) for name, kind, labels in CRASHES for label in labels]


def _crash_spec(name: str, kind: TaskType, work: Path) -> TaskSpec:
    if name == "create_folder":
        return spec(kind, new_paths=[work / "made"])
    if name == "rename":
        return spec(kind, [work / "a.txt"], "renamed.txt")
    if name == "recycle":
        return spec(kind, [work / "folder"])
    return spec(kind, [work / "folder"], work / "dest")


@pytest.mark.parametrize("name, kind, label", CRASH_CASES, ids=[f"{n}-{l}" for n, _, l in CRASH_CASES])
def test_crash_at_every_boundary_converges(tmp_path, work, name, kind, label):
    original = fsops.tree_digest(str(work / "folder"))
    svc = service(tmp_path, cross=name == "xmove", crash_at=label)
    pending = svc.preview(_crash_spec(name, kind, work))
    assert pending.preview.approvable
    with pytest.raises(SimulatedCrash):
        svc.execute(pending)
    svc.release()  # the process "died": its session lock is gone
    # A new session: the same journal and bin, no crash hook.
    restarted = TaskService(svc.db_path, make_env(tmp_path, cross=name == "xmove"))
    restarted.env.recycler = svc.env.recycler
    report = restarted.recover()
    assert report is not None and report.operations
    assert not restarted.journal.in_flight()
    assert not list(work.rglob(f"*{PARTIAL_SUFFIX}"))  # Syami's temporary output is gone
    assert all(o.resolved is not OpState.ANOMALY for o in report.operations), report.operations
    # No data lost: the content exists at the source, the destination, or (recycled) in the bin.
    places = [work / "folder", work / "dest" / "folder"] + [Path(p) for p in fake(svc).records]
    if name in ("copy", "move", "xmove", "recycle"):
        assert any(p.exists() and fsops.tree_digest(str(p)) == original for p in places)
    if name == "move":
        assert (work / "folder").exists() != (work / "dest" / "folder").exists()  # exactly one of the two
    # Recovery is idempotent and never resumes anything.
    again = restarted.recover()
    assert again is not None and again.operations == ()
    # Undo (or nothing to undo) restores the original tree.
    resolved = report.operations[0].resolved
    if resolved in (OpState.DONE, OpState.INTERRUPTED_BOTH_EXIST) and name != "create_folder":
        undo(restarted)
        assert (work / "folder").exists() and fsops.tree_digest(str(work / "folder")) == original
        assert not (work / "dest" / "folder").exists()


def test_crash_in_a_real_process_kill_is_recovered(tmp_path, work):
    """A real process death (os._exit) between `recycle_started` and the shell call's result."""
    import subprocess
    import sys
    import textwrap

    db = tmp_path / "syami_home" / "syami.sqlite3"
    bin_dir = tmp_path / "_bin"
    script = textwrap.dedent(f"""
        import os, sys
        sys.path.insert(0, {str(Path(__file__).resolve().parents[2])!r})
        from tests.task_env import make_env
        from pathlib import Path
        from syami.application.tasks.service import TaskService
        from syami.application.tasks.planning import explicit_selection
        from syami.domain.tasks import TaskSpec, TaskType
        env = make_env(Path({str(tmp_path)!r}), cross=True)
        def die(label, op):
            if label == "after_recycle":
                os._exit(137)
        env.checkpoint = die
        svc = TaskService(Path({str(db)!r}), env)
        pending = svc.preview(TaskSpec(TaskType.MOVE, explicit_selection([{str(work / 'a.txt')!r}]), {str(work / 'dest')!r}))
        svc.execute(pending)
    """)
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                            env={**os.environ, "SYAMI_HOME": str(tmp_path / "syami_home")})
    assert result.returncode == 137, result.stderr
    env = make_env(tmp_path, cross=True)
    restarted = TaskService(db, env)
    assert isinstance(env.recycler, FakeRecycleBin)
    report = restarted.recover()
    assert report is not None and report.operations[0].resolved is OpState.DONE
    found = [n for n in os.listdir(bin_dir)]  # the child's bin records died with it: found by digest
    assert len(found) == 1 and (work / "dest" / "a.txt").read_text() == "alpha"


# --- journal, history and retention (D-085) ------------------------------------------------------------------

def test_journal_records_every_state_before_the_step(tmp_path, work):
    svc = service(tmp_path, cross=True)
    report = run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))
    import sqlite3

    with sqlite3.connect(svc.db_path) as connection:
        states = [r[0] for r in connection.execute(
            "SELECT e.state FROM task_events e JOIN task_operations o ON o.id = e.operation_id "
            "WHERE o.task_id = ? ORDER BY e.rowid", (report.task_id,))]
    assert states == ["planned", "started", "copied", "verified", "published", "recycle_started", "source_removed", "done"]


def test_history_retention_and_expired_undo(tmp_path, work):
    import time

    svc = service(tmp_path)
    report = run(svc, spec(TaskType.COPY, [work / "a.txt"], work / "dest"))
    assert [h.task_id for h in svc.history()] == [report.task_id]
    assert svc.journal.purge_expired(time.time() + 31 * 86400) == 1
    with pytest.raises(UndoUnavailable) as raised:
        svc.preview(TaskSpec(TaskType.UNDO, undo_task=report.task_id))
    assert raised.value.availability is UndoAvailability.EXPIRED


def test_clear_history_keeps_what_recovery_needs(tmp_path, work):
    svc = service(tmp_path, cross=True, hooks={"after_published": lambda op: (work / "a.txt").write_text("edited")})
    run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest"))  # leaves interrupted_both_exist
    run(svc, spec(TaskType.CREATE_FOLDER, new_paths=[work / "x"]))
    assert svc.clear_history() == 1
    assert len(svc.history()) == 1 and svc.history()[0].state is TaskState.NEEDS_ATTENTION


def test_undo_of_an_undo_is_not_offered(tmp_path, work):
    svc = service(tmp_path)
    run(svc, spec(TaskType.CREATE_FOLDER, new_paths=[work / "x"]))
    report = undo(svc)
    with pytest.raises(UndoUnavailable):
        svc.preview(TaskSpec(TaskType.UNDO, undo_task=report.task_id))


def test_second_session_does_not_recover_or_run_tasks_while_one_runs(tmp_path, work):
    """The lock covers a running task, not the whole session: the second window works as soon as the first is done."""
    from syami.application.tasks.service import TaskLockHeld

    tried = []

    def meanwhile(op):
        tried.append(second.recover())
        with pytest.raises(TaskLockHeld):
            second.execute(waiting)

    first = service(tmp_path, hooks={"after_started": meanwhile})
    assert first.recover() is not None  # start-up recovery keeps nothing locked
    second = TaskService(first.db_path, make_env(tmp_path))
    waiting = second.preview(spec(TaskType.COPY, [work / "a.txt"], work / "copies"))
    run(first, spec(TaskType.RENAME, [work / "folder"], "renamed"))
    assert tried and set(tried) == {None}
    assert not (work / "copies").exists()
    second.execute(waiting)
    assert (work / "copies" / "a.txt").exists()


def test_a_task_another_window_left_unfinished_is_settled_before_the_next_one(tmp_path, work):
    from syami.application.tasks.service import TaskReport

    crashed = service(tmp_path, crash_at="after_started")
    with pytest.raises(SimulatedCrash):
        crashed.execute(crashed.preview(spec(TaskType.RENAME, [work / "folder"], "renamed")))
    other = TaskService(crashed.db_path, make_env(tmp_path))  # open all along: it had no start-up to recover in
    report = other.execute(other.preview(spec(TaskType.COPY, [work / "a.txt"], work / "copies")))
    assert isinstance(report, TaskReport) and report.state is TaskState.DONE
    assert other.recovered is not None and other.recovered.operations
    assert [t.state for t in other.history()] == [TaskState.DONE, TaskState.INTERRUPTED]
    assert not other.journal.in_flight()


# --- no permanent deletion, no forbidden mechanisms (T1, T2; CODING_RULES §4.6) ---------------------------

def test_task_engine_uses_no_forbidden_mechanisms():
    """Code, not docstrings: no shutil.move, os.replace, shutil.copy*, SHFileOperation, replace/copy-allowed
    move flags, or emptying the bin; the only rmtree is the partial-suffix-guarded one."""
    import ast

    root = Path(__file__).resolve().parents[2] / "src" / "syami"
    files = list((root / "application" / "tasks").glob("*.py")) + [
        root / "infrastructure" / "filesystem" / "operations.py", root / "infrastructure" / "filesystem" / "recycle_bin.py"]
    forbidden_attributes = {("shutil", "move"), ("os", "replace"), ("shutil", "copy"), ("shutil", "copy2"),
                            ("shutil", "copyfile"), ("shutil", "copytree"), ("os", "unlink")}
    forbidden_names = {"SHFileOperationW", "MOVEFILE_REPLACE_EXISTING", "MOVEFILE_COPY_ALLOWED", "SHEmptyRecycleBinW",
                       "send2trash"}
    rmtree = 0
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                assert (node.value.id, node.attr) not in forbidden_attributes, (path.name, node.attr)
                assert node.attr not in forbidden_names, (path.name, node.attr)
                rmtree += node.attr == "rmtree"
            if isinstance(node, ast.Name):
                assert node.id not in forbidden_names, (path.name, node.id)
    assert rmtree == 1
    ops = (root / "infrastructure" / "filesystem" / "operations.py").read_text(encoding="utf-8")
    assert "if not partial.endswith(PARTIAL_SUFFIX)" in ops


def test_remove_partial_refuses_anything_but_syamis_own_output(tmp_path, work):
    assert fsops.remove_partial(str(work / "folder")) is False and (work / "folder").exists()


@pytest.mark.skipif(os.environ.get("SYAMI_E19_REAL_BIN") != "1",
                    reason="touches the real Recycle Bin of this drive (opt in with SYAMI_E19_REAL_BIN=1)")
def test_real_recycle_bin_round_trip(tmp_path):  # pragma: no cover - environment-dependent
    """The real IFileOperation path with a disposable file, restored and removed afterwards."""
    folder = Path(os.environ.get("SYAMI_E19_REAL_BIN_DIR", str(Path.home() / "syami_e19_bin_check"))) / str(os.getpid())
    folder.mkdir(parents=True)
    try:
        target = write(folder / "disposable.txt", "disposable e19 content")
        svc = TaskService(tmp_path / "syami_home" / "syami.sqlite3")
        assert svc.env.allow_recycle  # the opt-in check of the real adapter (it touches this drive's real bin)
        report = run(svc, spec(TaskType.RECYCLE, [target]))
        assert report.results[0].state is OpState.DONE and "$Recycle.Bin" in (report.results[0].bin_item or "")
        assert not target.exists()
        restored = undo(svc)
        assert restored.state is TaskState.DONE and target.read_text() == "disposable e19 content"
    finally:
        import shutil

        shutil.rmtree(folder.parent, ignore_errors=True)


# --- the real adapter's pre-check logic (Windows calls stubbed; D-087, §10.4) ----------------------------------

@pytest.mark.parametrize("drive, settings, used, items, ok, reason", [
    (3, (1000 * 2**20, False), 0, [10 * 2**20], True, None),
    (2, (1000 * 2**20, False), 0, [10 * 2**20], False, "removable"),
    (4, (1000 * 2**20, False), 0, [10 * 2**20], False, "network"),
    (3, (1000 * 2**20, True), 0, [10 * 2**20], False, "turned off"),
    (3, (None, False), 0, [10 * 2**20], False, "cannot be read"),
    (3, (100 * 2**20, False), 0, [60 * 2**20], False, "too large"),  # margin 50 MB: 60 > 100 - 50
    (3, (1000 * 2**20, False), 900 * 2**20, [30 * 2**20, 30 * 2**20], False, "nearly full"),  # cumulative batch
    (3, (1000 * 2**20, False), 800 * 2**20, [30 * 2**20, 30 * 2**20], True, None),
])
def test_windows_bin_precheck_refuses_every_unsafe_case(monkeypatch, drive, settings, used, items, ok, reason):
    from syami.infrastructure.filesystem import recycle_bin

    monkeypatch.setattr(recycle_bin.fsops, "volume_root", lambda path: "C:\\")
    monkeypatch.setattr(recycle_bin.fsops, "drive_type", lambda path: drive)
    monkeypatch.setattr(recycle_bin.fsops, "file_system", lambda path: "NTFS")
    monkeypatch.setattr(recycle_bin, "bin_settings", lambda path: recycle_bin.BinSettings(settings[0], settings[1], "test"))
    monkeypatch.setattr(recycle_bin, "query_bin", lambda path: (used, 3))
    [check] = recycle_bin.WindowsRecycleBin().check([(f"C:\\x\\{i}", size) for i, size in enumerate(items)])
    assert check.ok is ok
    assert reason is None or reason in (check.reason or "")


@pytest.mark.parametrize("system", ["ReFS", "exFAT", "FAT32", None])
def test_windows_bin_precheck_refuses_every_file_system_but_ntfs(monkeypatch, system):
    """E19 validated P-013 on NTFS only (D-106): other file systems on fixed drives are refused, unread ones too."""
    from syami.infrastructure.filesystem import recycle_bin

    monkeypatch.setattr(recycle_bin.fsops, "volume_root", lambda path: "D:\\")
    monkeypatch.setattr(recycle_bin.fsops, "drive_type", lambda path: 3)
    monkeypatch.setattr(recycle_bin.fsops, "file_system", lambda path: system)
    monkeypatch.setattr(recycle_bin, "bin_settings", lambda path: recycle_bin.BinSettings(10**9, False, "test"))
    monkeypatch.setattr(recycle_bin, "query_bin", lambda path: (0, 0))
    [check] = recycle_bin.WindowsRecycleBin().check([("D:\\x", 10)])
    assert not check.ok and "only on NTFS" in (check.reason or "")


def test_windows_bin_precheck_uses_p013_at_the_e19_capacity(monkeypatch):
    """The tested volume: capacity 160,432,128 bytes, P-013 = 50 MiB. Up to capacity - P-013 is allowed."""
    from syami.infrastructure.filesystem import recycle_bin

    capacity, used = 160_432_128, 10 * 2**20
    assert recycle_bin.margin_for(capacity) == 50 * 2**20
    monkeypatch.setattr(recycle_bin.fsops, "volume_root", lambda path: "C:\\")
    monkeypatch.setattr(recycle_bin.fsops, "drive_type", lambda path: 3)
    monkeypatch.setattr(recycle_bin.fsops, "file_system", lambda path: "NTFS")
    monkeypatch.setattr(recycle_bin, "bin_settings", lambda path: recycle_bin.BinSettings(capacity, False, "test"))
    monkeypatch.setattr(recycle_bin, "query_bin", lambda path: (used, 2))
    room = capacity - 50 * 2**20 - used
    [fits] = recycle_bin.WindowsRecycleBin().check([("C:\\x", room)])
    [over] = recycle_bin.WindowsRecycleBin().check([("C:\\x", room + 1)])
    assert fits.ok and not over.ok and "nearly full" in (over.reason or "")


@pytest.mark.parametrize("before, after, size, unexpected", [
    ((100, 2), (100 + 5000, 3), 5000, False),  # one more item, exactly its size (what E19 measured)
    ((100, 2), (100 + 5000 + 2**20, 3), 5000, False),  # within the tolerance
    ((100, 2), (100 + 5000, 2), 5000, True),  # same count: an older item went while this one arrived
    ((100, 2), (100 + 5000, 4), 5000, True),  # two more items: something else changed the bin
    ((100 * 2**20, 4), (100 * 2**20 + 40 * 2**20 - 30 * 2**20, 5), 40 * 2**20, True),  # count +1 but bytes short
    ((100, 2), (100 + 5000, 3), None, True),  # the item's size could not be read: cannot verify
])
def test_post_check_compares_item_count_and_size(before, after, size, unexpected):
    from syami.infrastructure.filesystem import recycle_bin

    assert recycle_bin.bin_changed_unexpectedly(before, after, size) is unexpected


def test_logical_size_of_a_file_and_a_folder(tmp_path):
    from syami.infrastructure.filesystem import recycle_bin

    write(tmp_path / "f" / "a.txt", "12345")
    write(tmp_path / "f" / "sub" / "b.txt", "123")
    assert recycle_bin._logical_size(str(tmp_path / "f" / "a.txt")) == 5
    assert recycle_bin._logical_size(str(tmp_path / "f")) == 8
    assert recycle_bin._logical_size(str(tmp_path / "missing")) is None


def test_windows_bin_precheck_refuses_when_reading_fails(monkeypatch):
    from syami.infrastructure.filesystem import recycle_bin

    monkeypatch.setattr(recycle_bin.fsops, "volume_root", lambda path: "C:\\")
    monkeypatch.setattr(recycle_bin.fsops, "drive_type", lambda path: 3)
    monkeypatch.setattr(recycle_bin.fsops, "file_system", lambda path: "NTFS")
    monkeypatch.setattr(recycle_bin, "bin_settings", lambda path: recycle_bin.BinSettings(10**9, False, "test"))

    def broken(path):
        raise recycle_bin.RecycleBinError("SHQueryRecycleBinW failed")

    monkeypatch.setattr(recycle_bin, "query_bin", broken)
    [check] = recycle_bin.WindowsRecycleBin().check([("C:\\x", 10)])
    assert not check.ok and "could not be checked" in (check.reason or "")


# --- the recycling switch: on since E19 validated P-013 (D-106); the off path stays tested -----------------------

def test_this_build_enables_recycling():
    from syami.application.tasks.planning import RECYCLING_ENABLED, TaskEnvironment

    assert RECYCLING_ENABLED is True
    assert TaskEnvironment(recycler=FakeRecycleBin(Path("unused"))).allow_recycle is True


def test_the_file_system_of_this_repository_drive_is_read():
    system = fsops.file_system(str(Path(__file__)))
    assert system is None or system.isalnum()  # e.g. "NTFS"; None only off Windows


def test_recycle_is_refused_and_nothing_changes(tmp_path, work):
    svc = service(tmp_path, allow_recycle=False)
    before = snapshot(work)
    preview = svc.preview(spec(TaskType.RECYCLE, [work / "a.txt"])).preview
    assert not preview.approvable and [i.code for i in preview.blocking] == ["recycling_disabled"]
    assert snapshot(work) == before and not fake(svc).records


def test_cross_volume_move_is_refused_never_turned_into_a_copy(tmp_path, work):
    svc = service(tmp_path, cross=True, allow_recycle=False)
    preview = svc.preview(spec(TaskType.MOVE, [work / "a.txt"], work / "dest")).preview
    assert not preview.approvable and preview.blocking[0].code == "cross_volume_disabled"
    assert not [op for op in preview.plan.operations if op.kind.value in ("copy", "move")]
    assert not (work / "dest" / "a.txt").exists() and (work / "a.txt").exists()


def test_same_volume_moves_renames_and_copies_still_work(tmp_path, work):
    svc = service(tmp_path, allow_recycle=False)
    assert run(svc, spec(TaskType.MOVE, [work / "a.txt"], work / "dest")).state is TaskState.DONE
    assert run(svc, spec(TaskType.RENAME, [work / "b.pdf"], "b2.pdf")).state is TaskState.DONE
    copied = run(svc, spec(TaskType.COPY, [work / "folder"], work / "dest"))
    assert copied.state is TaskState.DONE and "can't remove copies" in copied.undo_note
    pending = svc.preview(TaskSpec(TaskType.UNDO, undo_task=copied.task_id))  # removing a copy would recycle it
    assert pending.preview.availability is UndoAvailability.UNAVAILABLE
    assert "turned off" in pending.preview.warnings[0].message and (work / "dest" / "folder").exists()
    assert undo(svc, 1).state is TaskState.DONE and (work / "a.txt").exists()  # a same-volume move still undoes


def test_executor_refuses_to_recycle_even_if_a_plan_slips_through(tmp_path, work):
    allowed = service(tmp_path)
    pending = allowed.preview(spec(TaskType.RECYCLE, [work / "a.txt"]))
    allowed.env.allow_recycle = False
    report = Executor(allowed.journal, allowed.env).run(pending.preview)
    assert report.results[0].state is OpState.SKIPPED and (work / "a.txt").exists() and not fake(allowed).records
