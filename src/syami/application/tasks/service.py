"""The task service: the one entry point the session uses for file tasks (ASSISTANT_TASKS_MODELS §7.1).

`Request → TaskSpec → Selection → plan → validation → Preview → explicit approval → journaled execution →
verification → report`. Structured syntax and natural language reach the same `preview()` and `execute()`.

- `preview(spec)` plans and validates against the disk as it is now. Nothing changes.
- `execute(pending)` runs only an approved preview, and only after re-planning it: if anything differs from
  what was previewed (a source changed, a destination appeared, the Recycle Bin filled), the approval is
  void, nothing runs, and a fresh preview is returned for a fresh approval.
- `recover()` runs at start-up, before any request, under the session lock.

**Session lock.** One Syami session at a time runs file tasks and recovery (a lock file in Syami's data
folder). A second session (or a one-shot command) does not recover another session's in-flight work and
does not run tasks.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path

from syami.application.tasks.executor import Executor
from syami.application.tasks.journal import DuplicateExecution, Journal
from syami.application.tasks.planning import TaskEnvironment, build_preview, default_protected
from syami.application.tasks.recovery import recover
from syami.application.tasks.undo import build_undo_preview
from syami.domain.tasks import HistoryEntry, Preview, RecoveryReport, TaskReport, TaskSpec, TaskType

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
    """Another Syami session is running file tasks."""


class _SessionLock:
    def __init__(self, path: Path):
        self.path = path
        self._handle = None

    def acquire(self) -> bool:
        if self._handle is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(self.path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:  # pragma: no cover
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        self._handle.close()
        self._handle = None


def default_environment(db_path: Path, workspace_roots: tuple[str, ...] = ()) -> TaskEnvironment:
    from syami.infrastructure.filesystem.recycle_bin import WindowsRecycleBin

    return TaskEnvironment(WindowsRecycleBin(), default_protected(str(Path(db_path).parent)), workspace_roots)


class TaskService:
    def __init__(self, db_path: Path | str, env: TaskEnvironment | None = None):
        self.db_path = Path(db_path)
        self.journal = Journal(self.db_path)
        self.env = env or default_environment(self.db_path)
        self._lock = _SessionLock(self.db_path.parent / "tasks.lock")

    def set_workspace_roots(self, roots: tuple[str, ...]) -> None:
        self.env.workspace_roots = roots

    # --- session lifecycle ------------------------------------------------------------------------

    def acquire(self) -> bool:
        return self._lock.acquire()

    def release(self) -> None:
        self._lock.release()

    def recover(self) -> RecoveryReport | None:
        """Start-up recovery (§11.3) and 30-day retention (D-085). None if another session holds the lock."""
        if not self.acquire():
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
        """Run an approved preview after revalidating it. Raises TaskLockHeld, DuplicateExecution."""
        if not self.acquire():
            raise TaskLockHeld("another Syami session is running file tasks")
        spec = pending.spec
        if spec.task_type in (TaskType.UNDO, TaskType.FINISH) and spec.undo_task is None:
            spec = TaskSpec(spec.task_type, undo_task=pending.preview.plan.undo_of_task, text=spec.text)
        fresh = self._plan(spec)
        if fresh.plan.digest() != pending.preview.plan.digest() or not fresh.approvable:
            reason = ("something changed since the preview (a file was changed, moved or added, or the Recycle Bin "
                      "changed), so nothing was done")
            return StalePreview(PendingTask(spec, fresh), reason)
        return Executor(self.journal, self.env).run(pending.preview)

    # --- history -------------------------------------------------------------------------------------

    def history(self, limit: int = 20) -> list[HistoryEntry]:
        return self.journal.history(limit)

    def clear_history(self) -> int:
        return self.journal.clear_history()


__all__ = ["DuplicateExecution", "PendingTask", "StalePreview", "TaskLockHeld", "TaskService", "default_environment"]
