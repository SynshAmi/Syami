"""Undo, and finishing an interrupted cross-volume move (ASSISTANT_TASKS_MODELS §11.2, §11.3; D-071, D-085).

Undo is itself a task: previewed, approved, journaled, executed by the same executor. It applies the
inverse of each completed operation in reverse order, each with its own preconditions, and never
overwrites:

| Original | Inverse | Precondition |
|---|---|---|
| create folder | remove it while empty | the same folder (file id); empty when acting |
| move / rename (same volume) | move back | the item unchanged where the task put it; the old place free |
| copy | recycle the copy | the copy unchanged (fingerprint and SHA-256); the Recycle Bin pre-check |
| recycle | restore from the Recycle Bin | the `$I` record names the original path; the item matches its digest; the place free |
| cross-volume move | restore the original from its bin, then recycle the copy | both of the above |
| cross-volume move left with both copies | recycle the copy (undo) / recycle the original (finish) | unchanged; pre-check |

Availability is computed when undo is requested (D-085): available, partly available (the missing items
are named), unavailable, or expired (the task's history was removed after 30 days or cleared).
"""
from __future__ import annotations

import os
import uuid

from syami.application.tasks.journal import Journal, JournalOperation
from syami.application.tasks.planning import TaskEnvironment, _Builder, _key, _recycle_checks
from syami.domain.tasks import (
    Issue,
    OperationKind,
    OpState,
    PlannedOperation,
    Preview,
    Severity,
    TaskPlan,
    TaskSpec,
    TaskType,
    UndoAvailability,
)
from syami.infrastructure.filesystem import operations as fsops


class UndoUnavailable(LookupError):
    def __init__(self, availability: UndoAvailability, reason: str):
        super().__init__(reason)
        self.availability = availability
        self.reason = reason


def _unchanged_at(path: str | None, recorded) -> tuple[object | None, str | None]:
    current = fsops.try_fingerprint(path)
    if current is None:
        return None, "it is no longer where the task put it"
    if recorded is not None and not recorded.unchanged(current):
        return None, "it has changed since the task (Syami does not undo over newer changes)"
    return current, None


def build_undo_preview(task_id: int | None, journal: Journal, env: TaskEnvironment, *, finish: bool = False) -> Preview:
    """The preview of undoing (or, with `finish`, completing) a task. Raises UndoUnavailable."""
    if task_id is None:
        task_id = journal.latest_task_id()
        if task_id is None:
            raise UndoUnavailable(UndoAvailability.UNAVAILABLE, "There is nothing to undo: no file task in the history.")
    task = journal.task(task_id)
    if task is None:
        if journal.ever_issued(task_id):
            raise UndoUnavailable(UndoAvailability.EXPIRED, f"Task {task_id} is no longer in the history (history is "
                                  "kept for 30 days, or it was cleared), so it cannot be undone.")
        raise UndoUnavailable(UndoAvailability.UNAVAILABLE, f"There is no task {task_id}. /history lists them.")
    if task.task_type in (TaskType.UNDO, TaskType.FINISH):
        raise UndoUnavailable(UndoAvailability.UNAVAILABLE, "That task was itself an undo; Syami does not undo an "
                              "undo. Ask for the change again instead.")
    originals = [o for o in journal.operations(task_id) if o.state in (OpState.DONE, OpState.INTERRUPTED_BOTH_EXIST)]
    if finish:
        originals = [o for o in originals if o.state is OpState.INTERRUPTED_BOTH_EXIST]
        if not originals:
            raise UndoUnavailable(UndoAvailability.UNAVAILABLE, f"Task {task_id} has nothing waiting to be finished.")
    elif not originals:
        what = "was already undone" if task.state.value in ("undone",) else "changed nothing that can be undone"
        raise UndoUnavailable(UndoAvailability.UNAVAILABLE, f"Task {task_id} {what}.")

    builder = _Builder(TaskSpec(TaskType.FINISH if finish else TaskType.UNDO), env)
    recycle_items: list[tuple[str, int]] = []
    reversible = 0
    for original in sorted(originals, key=lambda o: o.seq, reverse=True):
        added = (_finish_one(builder, original, recycle_items) if finish
                 else _invert(builder, original, recycle_items))
        reversible += bool(added)
    if recycle_items:
        builder.recycle_checks = _recycle_checks(builder, recycle_items, cross_move=False)
    total = len(originals)
    availability = (UndoAvailability.AVAILABLE if reversible == total else
                    UndoAvailability.PARTLY_AVAILABLE if reversible else UndoAvailability.UNAVAILABLE)
    verb = "Finish" if finish else "Undo"
    plan = TaskPlan(TaskType.FINISH if finish else TaskType.UNDO, tuple(builder.operations), None,
                    description=f"{verb} task {task_id}: {task.description}", undo_of_task=task_id)
    recycles = any(op.kind is OperationKind.RECYCLE for op in builder.operations)
    note = ("The original goes to the Recycle Bin; the verified copy stays." if finish else
            "Items go back to their original places" + ("; copies Syami made go to the Recycle Bin." if recycles else "."))
    return Preview(uuid.uuid4().hex, plan, tuple(builder.issues), tuple(builder.recycle_checks),
                   note + " This undo itself cannot be undone.", availability)


def _skip(builder: _Builder, original: JournalOperation, reason: str) -> bool:
    name = os.path.basename(original.destination or original.source or "")
    builder.issues.append(Issue("cannot_undo", f"{name}: cannot be undone: {reason}.",
                                original.destination or original.source, Severity.WARNING))
    return False


def _free(builder: _Builder, path: str | None, original: JournalOperation) -> bool:
    if path and os.path.lexists(path):
        return _skip(builder, original, f"something now occupies its original place ({path}); nothing is replaced")
    if path and not os.path.isdir(os.path.dirname(path)) and _key(os.path.dirname(path)) not in builder.created:
        return _skip(builder, original, "its original folder no longer exists")
    return True


def _add(builder: _Builder, **kwargs) -> PlannedOperation:
    return builder.add(**kwargs)


def _invert(builder: _Builder, op: JournalOperation, recycle_items: list) -> bool:
    if op.kind is OperationKind.REMOVE_EMPTY_FOLDER:  # a folder emptied and removed (D-135): made again first
        if not _free(builder, op.source, op):
            return False
        builder.created.add(_key(op.source or ""))
        _add(builder, kind=OperationKind.CREATE_FOLDER, source=None, destination=op.source, is_dir=True, undo_of=op.id)
        return True
    if op.kind is OperationKind.CREATE_FOLDER:
        current = fsops.try_fingerprint(op.destination)
        if current is None:
            return _skip(builder, op, "the folder is no longer there")
        if op.result_fingerprint is not None and not op.result_fingerprint.same_item(current):
            return _skip(builder, op, "a different folder is there now")
        _add(builder, kind=OperationKind.REMOVE_EMPTY_FOLDER, source=op.destination, destination=None, is_dir=True,
             fingerprint=current, undo_of=op.id)
        return True

    if op.kind is OperationKind.MOVE and not op.cross_volume:
        current, reason = _unchanged_at(op.destination, op.result_fingerprint)
        if reason:
            return _skip(builder, op, reason)
        case_only = os.path.normcase(op.source or "") == os.path.normcase(op.destination or "")
        if not case_only and not _free(builder, op.source, op):
            return False
        _add(builder, kind=OperationKind.MOVE, source=op.destination, destination=op.source, is_dir=op.is_dir,
             size=op.size, fingerprint=current, undo_of=op.id)
        return True

    if op.kind is OperationKind.COPY or (op.kind is OperationKind.MOVE and op.state is OpState.INTERRUPTED_BOTH_EXIST):
        if not builder.env.allow_recycle:
            return _skip(builder, op, "removing the copy needs the Recycle Bin, which is turned off in this build; "
                                      "delete it yourself if you don't need it")
        current, reason = _unchanged_at(op.destination, op.result_fingerprint)
        if reason:
            return _skip(builder, op, reason)
        _add(builder, kind=OperationKind.RECYCLE, source=op.destination, destination=None, is_dir=op.is_dir,
             size=op.size, fingerprint=current, digest=op.source_digest, undo_of=op.id)
        recycle_items.append((op.destination, op.size))
        return True

    if op.kind is OperationKind.RECYCLE:
        if not builder.env.recycler.in_bin(op.bin_item):
            return _skip(builder, op, "it is no longer in the Recycle Bin (Windows or someone removed it)"
                         if op.bin_item else "Syami does not know where it went in the Recycle Bin")
        if not _free(builder, op.source, op):
            return False
        _add(builder, kind=OperationKind.RESTORE, source=op.bin_item, destination=op.source, is_dir=op.is_dir,
             size=op.size, digest=op.source_digest, bin_item=op.bin_item, undo_of=op.id)
        return True

    if op.kind is OperationKind.MOVE and op.cross_volume:  # done: restore the original, then recycle the copy
        if not builder.env.allow_recycle:
            return _skip(builder, op, "undoing a move to another drive needs the Recycle Bin, which is turned off in "
                                      "this build")
        if not builder.env.recycler.in_bin(op.bin_item):
            return _skip(builder, op, "the original is no longer in the Recycle Bin, so it cannot be restored")
        current, reason = _unchanged_at(op.destination, op.result_fingerprint)
        if reason:
            return _skip(builder, op, reason)
        if not _free(builder, op.source, op):
            return False
        _add(builder, kind=OperationKind.RESTORE, source=op.bin_item, destination=op.source, is_dir=op.is_dir,
             size=op.size, digest=op.source_digest, bin_item=op.bin_item, undo_of=op.id)
        _add(builder, kind=OperationKind.RECYCLE, source=op.destination, destination=None, is_dir=op.is_dir,
             size=op.size, fingerprint=current, digest=op.source_digest, undo_of=op.id)
        recycle_items.append((op.destination, op.size))
        return True
    return _skip(builder, op, "this kind of step has no safe inverse")


def _finish_one(builder: _Builder, op: JournalOperation, recycle_items: list) -> bool:
    """Complete an interrupted cross-volume move: recycle the original, if the verified copy is still intact
    and the original is unchanged."""
    if not builder.env.allow_recycle:
        return _skip(builder, op, "finishing needs the Recycle Bin, which is turned off in this build; both copies "
                                  "stay")
    if not (op.destination and op.source_digest and os.path.lexists(op.destination)
            and fsops.content_digest(op.destination) == op.source_digest):
        return _skip(builder, op, "the copy at the destination is missing or has changed, so the original is kept")
    current = fsops.try_fingerprint(op.source)
    if current is None:
        return _skip(builder, op, "the original is no longer there")
    if op.source_fingerprint is not None and not op.source_fingerprint.unchanged(current):
        return _skip(builder, op, "the original has changed since it was copied, so it is kept")
    _add(builder, kind=OperationKind.RECYCLE, source=op.source, destination=None, is_dir=op.is_dir, size=op.size,
         fingerprint=current, digest=op.source_digest, undo_of=op.id)
    recycle_items.append((op.source, op.size))
    return True
