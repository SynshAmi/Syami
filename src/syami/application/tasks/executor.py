"""Journaled execution of an approved plan (ASSISTANT_TASKS_MODELS §10, §11.1; D-071, D-087).

Order for every operation: recheck its preconditions → commit the next state → do the step → commit the
result. A crash at any point leaves a journal state that start-up recovery can resolve from the disk
(recovery.py). The checkpoints (`env.checkpoint(label, op)`) mark every boundary; tests crash there.

Mechanisms per operation (§10.2):
- create folder: `mkdir` (fails if anything exists);
- same-volume move or rename: one no-replace rename;
- copy: source digest → exclusive temporary copy + fsync → source unchanged? → verify SHA-256 →
  no-replace publish;
- cross-volume move: the copy above → `published` → recheck the source (fingerprint and SHA-256) →
  `recycle_started` → the Recycle Bin pre-check again → recycle the source → post-check (T10);
- recycle: source digest (for a validated undo) → pre-check → `recycle_started` → recycle → post-check;
- restore (undo of a recycle): validated no-replace move out of the bin;
- remove empty folder (undo of a created folder): `rmdir`, which fails unless empty.

Batch rule (§10.2): one operation at a time in plan order; stop at the first failure; skipped operations
(changed, conflict, in use) do not stop it; the rest are reported as not started.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import errno
import logging
import os
import time

from syami.application.tasks.journal import Journal
from syami.application.tasks.planning import TaskEnvironment
from syami.domain.tasks import (
    PARTIAL_SUFFIX,
    OperationKind,
    OperationResult,
    OpState,
    PlannedOperation,
    Preview,
    TaskReport,
    TaskState,
    TaskType,
)
from syami.infrastructure.filesystem import operations as fsops

logger = logging.getLogger(__name__)

_SHARING = {32, 33}  # ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION


@dataclass
class _Step:
    state: OpState
    detail: str | None = None
    bin_item: str | None = None
    stop: bool = False  # stop the batch after this operation


def _os_reason(error: OSError) -> tuple[OpState, str]:
    winerror = getattr(error, "winerror", None)
    if winerror in _SHARING:
        return OpState.SKIPPED, "in use by another program; nothing changed"
    if isinstance(error, fsops.DestinationExists) or isinstance(error, FileExistsError):
        return OpState.SKIPPED, "the destination appeared meanwhile; nothing was replaced"
    if isinstance(error, PermissionError):
        return OpState.FAILED, "Windows denied access"
    if error.errno == errno.ENOSPC or winerror in (39, 112):
        return OpState.FAILED, "the disk is full"
    if isinstance(error, FileNotFoundError):
        return OpState.SKIPPED, "it is no longer there"
    return OpState.FAILED, f"Windows reported an error ({error.strerror or type(error).__name__})"


class Executor:
    def __init__(self, journal: Journal, env: TaskEnvironment, progress: Callable[[int, int], None] = lambda done, total: None):
        self.journal = journal
        self.env = env
        self.progress = progress  # told before each operation: how many are behind it, of how many

    def _cp(self, label: str, op: object) -> None:
        self.env.checkpoint(label, op)

    def run(self, preview: Preview) -> TaskReport:
        """Execute an approved, freshly revalidated preview. Raises DuplicateExecution if it ran before."""
        plan = preview.plan
        task_id = self.journal.begin_task(preview)
        ids = {op.seq: op.id for op in self.journal.operations(task_id)}
        results: list[OperationResult] = []
        stopped = False
        incomplete_inverse: set[int] = set()  # originals whose earlier inverse step did not complete
        for op in plan.operations:
            self.progress(len(results), len(plan.operations))
            if stopped:
                self.journal.set_state(ids[op.seq], OpState.NOT_STARTED, expected=OpState.PLANNED,
                                       detail="not started: the task stopped earlier")
                results.append(OperationResult(op.seq, op.kind, op.source, op.destination, OpState.NOT_STARTED))
                continue
            if op.undo_of is not None and op.undo_of in incomplete_inverse:
                # Undo of a cross-volume move is restore-then-recycle-the-copy: never recycle the copy unless
                # the original came back first, or both would end up in the Recycle Bin.
                detail = "skipped: the original was not restored, so the copy is kept"
                self.journal.set_state(ids[op.seq], OpState.SKIPPED, expected=OpState.PLANNED, detail=detail)
                results.append(OperationResult(op.seq, op.kind, op.source, op.destination, OpState.SKIPPED, detail))
                continue
            step = self._run_one(ids[op.seq], op)
            results.append(OperationResult(op.seq, op.kind, op.source, op.destination, step.state, step.detail,
                                           step.bin_item))
            if op.undo_of is not None and step.state is not OpState.DONE:
                incomplete_inverse.add(op.undo_of)
            if step.stop or step.state in (OpState.FAILED, OpState.PERMANENTLY_DELETED,
                                           OpState.INTERRUPTED_BOTH_EXIST):
                stopped = True
        done = sum(1 for r in results if r.state is OpState.DONE)
        if plan.task_type in (TaskType.UNDO, TaskType.FINISH):
            self._mark_reversed(plan, results)
        state = (TaskState.DONE if done == len(results) else TaskState.FAILED if done == 0
                 else TaskState.PARTIAL)
        if any(r.state is OpState.INTERRUPTED_BOTH_EXIST for r in results):
            state = TaskState.NEEDS_ATTENTION
        self.journal.finish_task(task_id, state)
        return TaskReport(task_id, plan.task_type, state, tuple(results), preview.undo_note)

    def _mark_reversed(self, plan, results: list[OperationResult]) -> None:
        """An original operation is marked `undone` only when every inverse step for it completed. If only part
        did (a cross-volume move: original restored, copy not recycled), the original is marked as leaving both
        copies, which undo and /finish already handle; the original task becomes partly undone."""
        by_seq = {op.seq: op for op in plan.operations}
        steps: dict[int, list[OperationResult]] = {}
        for result in results:
            op = by_seq[result.seq]
            if op.undo_of is not None:
                steps.setdefault(op.undo_of, []).append(result)
        touched: set[int] = set()
        partial_tasks: set[int] = set()
        for original_id, group in steps.items():
            done = [r for r in group if r.state is OpState.DONE]
            if not done:
                continue
            original = self.journal.operation(original_id)
            touched.add(original.task_id)
            if plan.task_type is TaskType.FINISH:
                if original.state is OpState.INTERRUPTED_BOTH_EXIST:  # the move is complete now
                    self.journal.set_state(original.id, OpState.DONE, expected=OpState.INTERRUPTED_BOTH_EXIST,
                                           detail="finished: the original was sent to the Recycle Bin",
                                           bin_item=done[-1].bin_item)
            elif len(done) == len(group):
                if original.state in (OpState.DONE, OpState.INTERRUPTED_BOTH_EXIST):
                    self.journal.mark_undone(original_id)
            elif original.state is OpState.DONE:
                self.journal.set_state(original_id, OpState.INTERRUPTED_BOTH_EXIST, expected=OpState.DONE,
                                       detail="partly undone: the original was restored; the copy at the "
                                              "destination remains", bin_item=None)
                partial_tasks.add(original.task_id)
        for task_id in touched | ({plan.undo_of_task} if plan.undo_of_task else set()):
            states = [o.state for o in self.journal.operations(task_id)]
            if plan.task_type is TaskType.FINISH:
                if OpState.INTERRUPTED_BOTH_EXIST not in states:
                    self.journal.finish_task(task_id, TaskState.DONE)
                continue
            undone = sum(1 for s in states if s is OpState.UNDONE)
            remaining = sum(1 for s in states if s in (OpState.DONE, OpState.INTERRUPTED_BOTH_EXIST))
            if undone and not remaining:
                self.journal.finish_task(task_id, TaskState.UNDONE)
            elif undone or task_id in partial_tasks:
                self.journal.finish_task(task_id, TaskState.PARTLY_UNDONE)

    # --- one operation ----------------------------------------------------------------------------------

    def _run_one(self, op_id: int, op: PlannedOperation) -> _Step:
        problem = self._precondition(op)
        if problem is not None:
            self.journal.set_state(op_id, problem.state, expected=OpState.PLANNED, detail=problem.detail)
            return problem
        try:
            if op.kind is OperationKind.CREATE_FOLDER:
                step = self._create_folder(op_id, op)
            elif op.kind is OperationKind.MOVE and not op.cross_volume:
                step = self._rename(op_id, op)
            elif op.kind in (OperationKind.COPY, OperationKind.MOVE):
                step = self._copy_or_cross_move(op_id, op)
            elif op.kind is OperationKind.RECYCLE:
                step = self._recycle(op_id, op)
            elif op.kind is OperationKind.RESTORE:
                step = self._restore(op_id, op)
            elif op.kind is OperationKind.REMOVE_EMPTY_FOLDER:
                step = self._remove_empty(op_id, op)
            else:  # pragma: no cover
                raise ValueError(op.kind)
        except OSError as error:  # anything not handled inside: typed, journaled, never retried blindly
            state, detail = _os_reason(error)
            current = self.journal.operation(op_id).state
            self.journal.set_state(op_id, state, expected=current, detail=detail)
            return _Step(state, detail)
        return step

    def _precondition(self, op: PlannedOperation) -> _Step | None:
        """Recheck immediately before acting (§10.1): neither end really lies in a protected place now (a folder
        replaced by a junction after the approval, D-114), the source unchanged, the destination free."""
        from syami.application.tasks.planning import in_protected

        # A restore's source is the item in $Recycle.Bin (validated by the Recycle Bin adapter: $I record, original
        # path, digest), so only where it goes is checked.
        ends = (op.destination,) if op.kind is OperationKind.RESTORE else (op.source, op.destination)
        for path in ends:
            if path and in_protected(path, self.env.protected):
                return _Step(OpState.SKIPPED, "it now leads into a protected location (a folder was replaced by a "
                                              "link since the preview); nothing done")
        if op.kind in (OperationKind.COPY, OperationKind.MOVE, OperationKind.RECYCLE, OperationKind.REMOVE_EMPTY_FOLDER):
            current = fsops.try_fingerprint(op.source)
            if current is None:
                return _Step(OpState.SKIPPED, "changed: it is no longer there")
            if op.kind is OperationKind.REMOVE_EMPTY_FOLDER:
                # The folder's own times change as items move in and out; what matters is that it is the
                # same folder, and (checked when acting) that it is empty.
                if op.fingerprint is not None and not op.fingerprint.same_item(current):
                    return _Step(OpState.SKIPPED, "a different folder is there now; nothing done to it")
            elif op.fingerprint is not None and not op.fingerprint.unchanged(current):
                return _Step(OpState.SKIPPED, "changed since the preview; nothing done to it")
        if op.kind is OperationKind.RESTORE and not self.env.recycler.in_bin(op.bin_item):
            return _Step(OpState.SKIPPED, "it is no longer in the Recycle Bin")
        if op.destination is not None:
            case_only = (op.source is not None and os.path.normcase(op.source) == os.path.normcase(op.destination))
            if os.path.lexists(op.destination) and not case_only:
                return _Step(OpState.SKIPPED, "conflict: something now exists at the destination; nothing replaced")
            parent = os.path.dirname(op.destination)
            if op.kind is not OperationKind.CREATE_FOLDER and not os.path.isdir(parent):
                return _Step(OpState.SKIPPED, "the destination folder is no longer there")
        return None

    def _finish(self, op_id: int, expected: OpState, op: PlannedOperation, path: str | None, **fields) -> _Step:
        result = fsops.try_fingerprint(path) if path else None
        self.journal.set_state(op_id, OpState.DONE, expected=expected, result_fingerprint=result, **fields)
        return _Step(OpState.DONE, bin_item=fields.get("bin_item"))

    def _create_folder(self, op_id: int, op: PlannedOperation) -> _Step:
        assert op.destination
        self.journal.set_state(op_id, OpState.STARTED, expected=OpState.PLANNED, started_at=time.time())
        self._cp("after_started", op)
        fsops.create_folder(op.destination)
        self._cp("after_mkdir", op)
        return self._finish(op_id, OpState.STARTED, op, op.destination)

    def _rename(self, op_id: int, op: PlannedOperation) -> _Step:
        assert op.source and op.destination
        self.journal.set_state(op_id, OpState.STARTED, expected=OpState.PLANNED, started_at=time.time())
        self._cp("after_started", op)
        try:
            fsops.move_no_replace(op.source, op.destination)
        except fsops.NotSameVolume:
            self.journal.set_state(op_id, OpState.FAILED, expected=OpState.STARTED,
                                   detail="the destination is on another drive than planned; nothing changed")
            return _Step(OpState.FAILED, "the destination is on another drive than planned; nothing changed")
        except OSError as error:
            state, detail = _os_reason(error)
            self.journal.set_state(op_id, state, expected=OpState.STARTED, detail=detail)
            return _Step(state, detail)
        self._cp("after_move", op)
        return self._finish(op_id, OpState.STARTED, op, op.destination)

    def _now_protected(self, path: str | None) -> bool:
        from syami.application.tasks.planning import in_protected

        return bool(path) and in_protected(path or "", self.env.protected)

    def _copy_or_cross_move(self, op_id: int, op: PlannedOperation) -> _Step:
        assert op.source and op.destination
        partial = op.destination + PARTIAL_SUFFIX
        if os.path.lexists(partial):
            detail = "a leftover temporary copy is in the way; restart Syami so recovery removes it"
            self.journal.set_state(op_id, OpState.SKIPPED, expected=OpState.PLANNED, detail=detail)
            return _Step(OpState.SKIPPED, detail)
        digest = fsops.content_digest(op.source)
        self.journal.set_state(op_id, OpState.STARTED, expected=OpState.PLANNED, source_digest=digest,
                               temp_path=partial, started_at=time.time())
        self._cp("after_started", op)
        if self._now_protected(op.destination):  # hashing can take minutes: checked again right before writing
            detail = "the destination now leads into a protected location; nothing was copied"
            self.journal.set_state(op_id, OpState.SKIPPED, expected=OpState.STARTED, detail=detail)
            return _Step(OpState.SKIPPED, detail)
        try:
            fsops.copy_to_partial(op.source, partial, hook=lambda: self._cp("mid_copy", op))
        except OSError as error:
            fsops.remove_partial(partial)
            state, detail = _os_reason(error)
            if state is OpState.SKIPPED and isinstance(error, FileExistsError):
                state, detail = OpState.FAILED, "a temporary copy could not be created"
            self.journal.set_state(op_id, state, expected=OpState.STARTED, detail=f"{detail}; the source is untouched")
            return _Step(state, f"{detail}; the source is untouched")
        self._cp("after_copy", op)
        if not (op.fingerprint and op.fingerprint.unchanged(fsops.try_fingerprint(op.source))):
            fsops.remove_partial(partial)
            detail = "changed while it was being copied; the copy was removed and the source left as it is"
            self.journal.set_state(op_id, OpState.SKIPPED, expected=OpState.STARTED, detail=detail)
            return _Step(OpState.SKIPPED, detail)
        self.journal.set_state(op_id, OpState.COPIED, expected=OpState.STARTED)
        self._cp("after_copied", op)
        if fsops.content_digest(partial) != digest:
            fsops.remove_partial(partial)
            detail = "the copy did not match the original; it was removed and the source left as it is"
            self.journal.set_state(op_id, OpState.FAILED, expected=OpState.COPIED, detail=detail)
            return _Step(OpState.FAILED, detail)
        self.journal.set_state(op_id, OpState.VERIFIED, expected=OpState.COPIED)
        self._cp("after_verified", op)
        if self._now_protected(op.destination):  # and again right before publishing
            fsops.remove_partial(partial)
            detail = "the destination now leads into a protected location; the copy was removed"
            self.journal.set_state(op_id, OpState.SKIPPED, expected=OpState.VERIFIED, detail=detail)
            return _Step(OpState.SKIPPED, detail)
        try:
            fsops.move_no_replace(partial, op.destination)
        except OSError as error:
            fsops.remove_partial(partial)
            state, detail = _os_reason(error)
            self.journal.set_state(op_id, state, expected=OpState.VERIFIED,
                                   detail=f"{detail}; the copy was removed and the source left as it is")
            return _Step(state, detail)
        self._cp("after_publish", op)
        if op.kind is OperationKind.COPY:
            return self._finish(op_id, OpState.VERIFIED, op, op.destination)
        # Cross-volume move: the destination is complete and verified; now, and only now, the source.
        self.journal.set_state(op_id, OpState.PUBLISHED, expected=OpState.VERIFIED,
                               result_fingerprint=fsops.try_fingerprint(op.destination))
        self._cp("after_published", op)
        if not (op.fingerprint and op.fingerprint.unchanged(fsops.try_fingerprint(op.source))) \
                or fsops.content_digest(op.source) != digest:
            detail = "the original changed after it was copied, so it was kept: the item now exists in both places"
            self.journal.set_state(op_id, OpState.INTERRUPTED_BOTH_EXIST, expected=OpState.PUBLISHED, detail=detail)
            return _Step(OpState.INTERRUPTED_BOTH_EXIST, detail)
        return self._recycle_source(op_id, op, OpState.PUBLISHED, digest, cross=True)

    def _recycle(self, op_id: int, op: PlannedOperation) -> _Step:
        assert op.source
        digest = fsops.content_digest(op.source)
        if op.digest is not None and digest != op.digest:  # undo of a copy: the copy was edited since
            detail = "its content changed since Syami made it, so it was kept"
            self.journal.set_state(op_id, OpState.SKIPPED, expected=OpState.PLANNED, detail=detail)
            return _Step(OpState.SKIPPED, detail)
        self.journal.set_state(op_id, OpState.STARTED, expected=OpState.PLANNED, source_digest=digest,
                               started_at=time.time())
        self._cp("after_started", op)
        return self._recycle_source(op_id, op, OpState.STARTED, digest, cross=False)

    def _recycle_source(self, op_id: int, op: PlannedOperation, expected: OpState, digest: str, cross: bool) -> _Step:
        assert op.source
        if not self.env.allow_recycle:  # backstop: planning already refuses these (RECYCLING_ENABLED)
            state = OpState.INTERRUPTED_BOTH_EXIST if cross else OpState.SKIPPED
            detail = "not sent to the Recycle Bin: recycling is turned off in this build; it is untouched"
            self.journal.set_state(op_id, state, expected=expected, detail=detail)
            return _Step(state, detail, stop=True)
        checks = self.env.recycler.check([(op.source, op.size)])
        refused = next((c for c in checks if not c.ok), None)
        if refused is not None:
            state = OpState.INTERRUPTED_BOTH_EXIST if cross else OpState.SKIPPED
            detail = f"not sent to the Recycle Bin: {refused.reason}; it is untouched"
            if cross:
                detail += ", so the item now exists in both places"
            self.journal.set_state(op_id, state, expected=expected, detail=detail)
            return _Step(state, detail, stop=True)
        self.journal.set_state(op_id, OpState.RECYCLE_STARTED, expected=expected)
        self._cp("after_recycle_started", op)
        outcome = self.env.recycler.recycle(op.source)
        self._cp("after_recycle", op)
        if outcome.gone and outcome.bin_item:
            if cross:
                self.journal.set_state(op_id, OpState.SOURCE_REMOVED, expected=OpState.RECYCLE_STARTED,
                                       bin_item=outcome.bin_item)
                self._cp("after_source_removed", op)
                self.journal.set_state(op_id, OpState.DONE, expected=OpState.SOURCE_REMOVED)
            else:
                self.journal.set_state(op_id, OpState.DONE, expected=OpState.RECYCLE_STARTED, bin_item=outcome.bin_item)
            if outcome.bin_changed_unexpectedly:
                detail = ("the Recycle Bin changed unexpectedly during this step (Windows may have removed older "
                          "items); the task stopped here")
                self.journal.set_state(op_id, OpState.DONE, expected=OpState.DONE, detail=detail)
                return _Step(OpState.DONE, detail, outcome.bin_item, stop=True)
            return _Step(OpState.DONE, None, outcome.bin_item)
        if outcome.gone:  # T10: never reported as "recycled"
            detail = "Windows deleted it permanently instead of moving it to the Recycle Bin"
            self.journal.set_state(op_id, OpState.PERMANENTLY_DELETED, expected=OpState.RECYCLE_STARTED, detail=detail)
            return _Step(OpState.PERMANENTLY_DELETED, detail, stop=True)
        detail = f"Windows did not recycle it ({outcome.detail or 'refused'}); it is untouched"
        state = OpState.INTERRUPTED_BOTH_EXIST if cross else OpState.FAILED
        if cross:
            detail += ", so the item now exists in both places"
        self.journal.set_state(op_id, state, expected=OpState.RECYCLE_STARTED, detail=detail)
        return _Step(state, detail)

    def _restore(self, op_id: int, op: PlannedOperation) -> _Step:
        assert op.bin_item and op.destination
        self.journal.set_state(op_id, OpState.STARTED, expected=OpState.PLANNED, started_at=time.time())
        self._cp("after_started", op)
        reason = self.env.recycler.restore(op.bin_item, op.destination, op.digest)
        self._cp("after_restore", op)
        if reason is not None:
            detail = f"not restored: {reason}. It stays in the Recycle Bin"
            self.journal.set_state(op_id, OpState.SKIPPED, expected=OpState.STARTED, detail=detail)
            return _Step(OpState.SKIPPED, detail)
        return self._finish(op_id, OpState.STARTED, op, op.destination)

    def _remove_empty(self, op_id: int, op: PlannedOperation) -> _Step:
        assert op.source
        try:
            if os.listdir(op.source):
                detail = "the folder is no longer empty, so it was kept"
                self.journal.set_state(op_id, OpState.SKIPPED, expected=OpState.PLANNED, detail=detail)
                return _Step(OpState.SKIPPED, detail)
        except OSError as error:
            state, detail = _os_reason(error)
            self.journal.set_state(op_id, state, expected=OpState.PLANNED, detail=detail)
            return _Step(state, detail)
        self.journal.set_state(op_id, OpState.STARTED, expected=OpState.PLANNED, started_at=time.time())
        self._cp("after_started", op)
        try:
            fsops.remove_empty_folder(op.source)
        except OSError as error:
            state, detail = _os_reason(error)
            if getattr(error, "winerror", None) == 145:  # ERROR_DIR_NOT_EMPTY
                state, detail = OpState.SKIPPED, "the folder is no longer empty, so it was kept"
            self.journal.set_state(op_id, state, expected=OpState.STARTED, detail=detail)
            return _Step(state, detail)
        self._cp("after_rmdir", op)
        self.journal.set_state(op_id, OpState.DONE, expected=OpState.STARTED)
        return _Step(OpState.DONE)
