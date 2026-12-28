"""The task service: the one entry point the session uses for file tasks (ASSISTANT_TASKS_MODELS §7.1).

`Request → TaskSpec → Selection → plan → validation → Preview → explicit approval → journaled execution →
verification → report`. Structured syntax and natural language reach the same `preview()` and `execute()`.

- `preview(spec)` plans and validates against the disk as it is now. Nothing changes.
- `execute(pending)` runs only an approved preview, and only after re-planning it: if anything differs from
  what was previewed (a source changed, a destination appeared, the Recycle Bin filled), the approval is
  void, nothing runs, and a fresh preview is returned for a fresh approval.
- `recover()` runs at start-up, before any request, under the task lock.

**Task lock.** One Syami window at a time runs a file task or recovery (`tasks.lock` in Syami's data folder). It is
held from the re-planning of an approved preview to the end of its last step, not for the whole session, so every
open window can change files, one change after the other. While it is held, others neither run tasks nor "recover"
the one running. Because a window can end in the middle of a task while others stay open, `execute` first settles
whatever a task that no longer runs left behind; only then is the approved plan compared with the disk.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import threading

from syami.application.tasks.executor import Executor
from syami.application.tasks.journal import DuplicateExecution, Journal
from syami.application.tasks.planning import TaskEnvironment, build_preview, default_protected
from syami.application.tasks.recovery import recover
from syami.application.tasks.undo import build_undo_preview
from syami.infrastructure.runtime.owner_lock import FileLock
from syami.domain.tasks import HistoryEntry, OperationResult, Preview, RecoveryReport, TaskReport, TaskSpec, TaskType

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PendingTask:
    """A preview waiting for the user's yes. Approval applies to this preview alone."""
    spec: TaskSpec
    preview: Preview


@dataclass(frozen=True)
class StalePreview:
    """The plan changed between the preview and the approval: nothing ran; here is the new preview."""
    fresh: PendingTask
    reason: str


class TaskLockHeld(RuntimeError):
    """Another Syami window is running a file task now."""


# The task lock is the shared byte-range file lock (owner_lock.FileLock). Lock order (G1.1): the index lock
# (index.lock) is taken before this one, never after; both are only tried, never waited for.



def default_environment(db_path: Path, workspace_roots: tuple[str, ...] = ()) -> TaskEnvironment:
    from syami.infrastructure.filesystem.recycle_bin import WindowsRecycleBin

    return TaskEnvironment(WindowsRecycleBin(), default_protected(str(Path(db_path).parent)), workspace_roots)


class TaskService:
    def __init__(self, db_path: Path | str, env: TaskEnvironment | None = None):
        self.db_path = Path(db_path)
        self.journal = Journal(self.db_path)
        self.env = env or default_environment(self.db_path)
        self._lock = FileLock(self.db_path.parent / "tasks.lock")
        self._running = threading.Lock()  # the file lock does not tell this process's threads apart
        self.progress: tuple[int, int] | None = None  # the change running now: (operations behind it, all of them)
        self.recovered: RecoveryReport | None = None  # what the last execute() settled first, if anything

    def set_workspace_roots(self, roots: tuple[str, ...]) -> None:
        self.env.workspace_roots = roots

    # --- the task lock ----------------------------------------------------------------------------

    def acquire(self) -> bool:
        """Keep the task lock beyond one task, until `release`."""
        return self._lock.acquire()

    def release(self) -> None:
        self._lock.release()

    @contextmanager
    def _alone(self) -> Iterator[bool]:
        """Hold the task lock for one job. False, without waiting, when another window or thread has it."""
        if not self._running.acquire(blocking=False):
            yield False
            return
        try:
            kept = self._lock.held
            if not self._lock.acquire():
                yield False
                return
            try:
                yield True
            finally:
                if not kept:
                    self._lock.release()
        finally:
            self._running.release()

    def recover(self) -> RecoveryReport | None:
        """Start-up recovery (§11.3) and 30-day retention (D-085). None while a task is running somewhere."""
        with self._alone() as alone:
            if not alone:
                return None
            report = recover(self.journal, self.env)
            try:
                removed = self.journal.purge_expired()
                if removed:
                    logger.info("Removed %d task history entries older than 30 days.", removed)
            except Exception as error:  # retention must never block start-up
                logger.warning("Task history retention failed (%s).", type(error).__name__)
            return report

    # --- the pipeline -------------------------------------------------------------------------------

    def _plan(self, spec: TaskSpec) -> Preview:
        if spec.task_type in (TaskType.UNDO, TaskType.FINISH):
            return build_undo_preview(spec.undo_task, self.journal, self.env, finish=spec.task_type is TaskType.FINISH)
        return build_preview(spec, self.env)

    def preview(self, spec: TaskSpec) -> PendingTask:
        """Raises UndoUnavailable for an undo that cannot be offered."""
        return PendingTask(spec, self._plan(spec))

    def execute(self, pending: PendingTask) -> TaskReport | StalePreview:
        """Run an approved preview after revalidating it. Raises TaskLockHeld, DuplicateExecution, and UndoUnavailable
        when another window undid the task, or cleared the history, since the preview."""
        self.recovered = None
        with self._alone() as alone:
            if not alone:
                raise TaskLockHeld("another Syami window is running a file task")
            if self.journal.running_tasks():  # nobody runs them: this process has the lock
                self.recovered = recover(self.journal, self.env)
            return self._execute(pending)

    def _execute(self, pending: PendingTask) -> TaskReport | StalePreview:
        spec = pending.spec
        if spec.task_type in (TaskType.UNDO, TaskType.FINISH) and spec.undo_task is None:
            spec = TaskSpec(spec.task_type, undo_task=pending.preview.plan.undo_of_task, text=spec.text)
        fresh = self._plan(spec)
        if fresh.plan.digest() != pending.preview.plan.digest() or not fresh.approvable:
            reason = ("something changed since the preview (a file was changed, moved or added, or the Recycle Bin "
                      "changed), so nothing was done")
            return StalePreview(PendingTask(spec, fresh), reason)
        try:
            return Executor(self.journal, self.env, self._say_progress).run(pending.preview)
        finally:
            self.progress = None

    def _say_progress(self, done: int, total: int) -> None:
        self.progress = (done, total)

    # --- history -------------------------------------------------------------------------------------

    def report(self, task_id: int) -> TaskReport | None:
        """How an earlier task stands now, from the journal: a later undo changes it. None when it is not kept."""
        task = self.journal.task(task_id)
        if task is None:
            return None
        return TaskReport(task_id, task.task_type, task.state, tuple(
            OperationResult(op.seq, op.kind, op.source, op.destination, op.state, op.detail)
            for op in self.journal.operations(task_id)))

    def history(self, limit: int = 20) -> list[HistoryEntry]:
        return self.journal.history(limit)

    def recent_folders(self, limit: int = 6) -> list[str]:
        """The folders files were moved or copied to last, newest first, that are still there."""
        return [folder for folder in self.journal.recent_folders(limit) if os.path.isdir(folder)]

    def clear_history(self) -> int:
        return self.journal.clear_history()


__all__ = ["DuplicateExecution", "PendingTask", "StalePreview", "TaskLockHeld", "TaskService", "default_environment"]
