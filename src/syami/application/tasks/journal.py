"""The operation journal (ASSISTANT_TASKS_MODELS §11.1, §11.4; D-071, D-085).

Authoritative for task history and recovery; nothing about an operation lives only in memory.

- Every state change is committed with `synchronous = FULL` **before** the filesystem step it describes
  (the caller calls `set_state` and only then acts).
- State changes are compare-and-set: an operation moves only from the state the caller expects, so a
  retry or a second executor can never repeat a step (duplicate execution).
- A task is created with the token of the preview it was approved under; the token is UNIQUE, so the
  same approval can never start a second execution.
- Retention (D-085): finished tasks older than 30 days, and `clear_history`, remove history entries; an
  operation that recovery still needs (in flight, or awaiting the user's choice) is never removed.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import os
import sqlite3
import time
from pathlib import Path

from syami.application.workspaces import inside
from syami.domain.tasks import (
    IN_FLIGHT,
    NEEDS_USER,
    RETENTION_DAYS,
    Fingerprint,
    HistoryEntry,
    OperationKind,
    OpState,
    Preview,
    TaskState,
    TaskType,
)
from syami.infrastructure.database.db import init_db
from syami.infrastructure.runtime.paths import default_sqlite_path


class DuplicateExecution(RuntimeError):
    """This approval has already started a task; it is never executed twice."""


class StateConflict(RuntimeError):
    """An operation was not in the state the caller expected (another executor, or a repeated step)."""


@dataclass(frozen=True)
class JournalOperation:
    id: int
    task_id: int
    seq: int
    kind: OperationKind
    cross_volume: bool
    source: str | None
    destination: str | None
    is_dir: bool
    size: int
    source_fingerprint: Fingerprint | None
    source_digest: str | None
    result_fingerprint: Fingerprint | None
    temp_path: str | None
    bin_item: str | None
    undo_of: int | None
    state: OpState
    detail: str | None
    started_at: float | None
    updated_at: float


@dataclass(frozen=True)
class JournalTask:
    id: int
    task_type: TaskType
    description: str
    plan_hash: str
    state: TaskState
    undo_of: int | None
    created_at: float
    finished_at: float | None
    detail: str | None


_IN_FLIGHT_SQL = ", ".join(f"'{s.value}'" for s in IN_FLIGHT)
_KEEP_SQL = ", ".join(f"'{s.value}'" for s in IN_FLIGHT | NEEDS_USER)

_UNDOABLE = f"undo_of IS NULL AND state NOT IN ('{TaskState.UNDONE.value}', '{TaskState.RUNNING.value}') AND task_type != '{TaskType.UNDO.value}'"


class Journal:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path is not None else default_sqlite_path()
        init_db(self.db_path)

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, isolation_level=None, timeout=10.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        connection.execute("PRAGMA synchronous = FULL")  # a state is durable before the step it describes
        return connection

    # --- writing ------------------------------------------------------------------------------------

    def begin_task(self, preview: Preview) -> int:
        """Record an approved plan and its operations (`planned`) in one transaction."""
        plan = preview.plan
        now = time.time()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            try:
                task_id = connection.execute(
                    "INSERT INTO tasks (task_type, description, plan_hash, approval_token, state, undo_of, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (plan.task_type.value, plan.description, plan.digest(), preview.token, TaskState.RUNNING.value,
                     plan.undo_of_task, now)).lastrowid
            except sqlite3.IntegrityError as error:
                connection.execute("ROLLBACK")
                raise DuplicateExecution(preview.token) from error
            for op in plan.operations:
                op_id = connection.execute(
                    "INSERT INTO task_operations (task_id, seq, kind, cross_volume, source, destination, is_dir, size, "
                    "source_fingerprint, source_digest, bin_item, undo_of, state, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (task_id, op.seq, op.kind.value, int(op.cross_volume), op.source, op.destination, int(op.is_dir),
                     op.size, op.fingerprint.to_json() if op.fingerprint else None, op.digest, op.bin_item,
                     op.undo_of, OpState.PLANNED.value, now)).lastrowid
                connection.execute("INSERT INTO task_events VALUES (?, ?, ?, NULL)", (op_id, OpState.PLANNED.value, now))
            connection.execute("COMMIT")
            assert task_id is not None
            return int(task_id)
        finally:
            connection.close()

    def set_state(self, op_id: int, state: OpState, *, expected: OpState | tuple[OpState, ...] | None = None,
                  detail: str | None = None, **fields) -> None:
        """Commit `state` (and fields) durably. With `expected`, only from that state (compare-and-set)."""
        allowed = {"source_digest", "result_fingerprint", "temp_path", "bin_item", "started_at", "destination"}
        if set(fields) - allowed:
            raise ValueError(f"unknown journal fields: {set(fields) - allowed}")
        values = {k: (v.to_json() if isinstance(v, Fingerprint) else v) for k, v in fields.items()}
        now = time.time()
        sets = ", ".join(["state = ?", "updated_at = ?", "detail = COALESCE(?, detail)"] + [f"{k} = ?" for k in values])
        params: list = [state.value, now, detail, *values.values(), op_id]
        sql = f"UPDATE task_operations SET {sets} WHERE id = ?"
        if expected is not None:
            expected_states = expected if isinstance(expected, tuple) else (expected,)
            sql += f" AND state IN ({', '.join('?' for _ in expected_states)})"
            params += [s.value for s in expected_states]
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            changed = connection.execute(sql, params).rowcount
            if changed != 1:
                connection.execute("ROLLBACK")
                raise StateConflict(f"operation {op_id} is not in the expected state")
            connection.execute("INSERT INTO task_events VALUES (?, ?, ?, ?)", (op_id, state.value, now, detail))
            connection.execute("COMMIT")
        finally:
            connection.close()

    def finish_task(self, task_id: int, state: TaskState, detail: str | None = None) -> None:
        connection = self._connect()
        try:
            connection.execute("UPDATE tasks SET state = ?, finished_at = ?, detail = COALESCE(?, detail) WHERE id = ?",
                               (state.value, time.time(), detail, task_id))
        finally:
            connection.close()

    def mark_undone(self, op_id: int) -> None:
        self.set_state(op_id, OpState.UNDONE, expected=(OpState.DONE, OpState.INTERRUPTED_BOTH_EXIST))

    # --- reading ------------------------------------------------------------------------------------

    @staticmethod
    def _operation(row: sqlite3.Row) -> JournalOperation:
        return JournalOperation(row["id"], row["task_id"], row["seq"], OperationKind(row["kind"]),
                                bool(row["cross_volume"]), row["source"], row["destination"], bool(row["is_dir"]),
                                row["size"], Fingerprint.from_json(row["source_fingerprint"]), row["source_digest"],
                                Fingerprint.from_json(row["result_fingerprint"]), row["temp_path"], row["bin_item"],
                                row["undo_of"], OpState(row["state"]), row["detail"], row["started_at"],
                                row["updated_at"])

    @staticmethod
    def _task(row: sqlite3.Row) -> JournalTask:
        return JournalTask(row["id"], TaskType(row["task_type"]), row["description"], row["plan_hash"],
                           TaskState(row["state"]), row["undo_of"], row["created_at"], row["finished_at"], row["detail"])

    def operation(self, op_id: int) -> JournalOperation:
        connection = self._connect()
        try:
            return self._operation(connection.execute("SELECT * FROM task_operations WHERE id = ?", (op_id,)).fetchone())
        finally:
            connection.close()

    def operations(self, task_id: int) -> list[JournalOperation]:
        connection = self._connect()
        try:
            rows = connection.execute("SELECT * FROM task_operations WHERE task_id = ? ORDER BY seq", (task_id,)).fetchall()
            return [self._operation(r) for r in rows]
        finally:
            connection.close()

    def task(self, task_id: int) -> JournalTask | None:
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            return self._task(row) if row else None
        finally:
            connection.close()

    def in_flight(self) -> list[JournalOperation]:
        connection = self._connect()
        try:
            rows = connection.execute(f"SELECT * FROM task_operations WHERE state IN ({_IN_FLIGHT_SQL}) "
                                      "ORDER BY task_id, seq").fetchall()
            return [self._operation(r) for r in rows]
        finally:
            connection.close()

    def running_tasks(self) -> list[JournalTask]:
        connection = self._connect()
        try:
            rows = connection.execute("SELECT * FROM tasks WHERE state = ? ORDER BY id", (TaskState.RUNNING.value,)).fetchall()
            return [self._task(r) for r in rows]
        finally:
            connection.close()

    def latest_task_of(self, here: Sequence[str], elsewhere: Sequence[str]) -> int | None:
        """The most recent task the user can undo that belongs to the workspace with these folders: it changed something in
        them, or in no workspace at all. `elsewhere`: the folders of the other workspaces."""
        here, elsewhere = ([os.path.normcase(r) for r in roots] for roots in (here, elsewhere))
        connection = self._connect()
        try:
            for row in connection.execute(f"SELECT id FROM tasks WHERE {_UNDOABLE} ORDER BY id DESC"):
                paths = [os.path.normcase(p) for op in connection.execute("SELECT source, destination FROM task_operations WHERE task_id = ?", (row["id"],)) for p in op if p]
                if any(inside(p, r) for p in paths for r in here) or not any(inside(p, r) for p in paths for r in elsewhere):
                    return int(row["id"])
            return None
        finally:
            connection.close()

    def latest_task_id(self, *, undoable_only: bool = True) -> int | None:
        """The most recent task the user can undo (not itself an undo, not already undone)."""
        connection = self._connect()
        try:
            sql = "SELECT id FROM tasks"
            if undoable_only:
                sql += f" WHERE {_UNDOABLE}"
            row = connection.execute(sql + " ORDER BY id DESC LIMIT 1").fetchone()
            return int(row[0]) if row else None
        finally:
            connection.close()

    def ever_issued(self, task_id: int) -> bool:
        """True if a task with this id existed at some point (AUTOINCREMENT never reuses ids): a missing
        one was expired or cleared (D-085), without keeping any of its paths."""
        connection = self._connect()
        try:
            row = connection.execute("SELECT seq FROM sqlite_sequence WHERE name = 'tasks'").fetchone()
            return bool(row) and 1 <= task_id <= int(row[0])
        finally:
            connection.close()

    def history(self, limit: int = 20) -> list[HistoryEntry]:
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT t.*, COUNT(o.id) AS operations, "
                f"SUM(CASE WHEN o.state IN ('{OpState.DONE.value}', '{OpState.UNDONE.value}') THEN 1 ELSE 0 END) AS done "
                "FROM tasks t LEFT JOIN task_operations o ON o.task_id = t.id GROUP BY t.id ORDER BY t.id DESC LIMIT ?",
                (limit,)).fetchall()
            return [HistoryEntry(r["id"], TaskType(r["task_type"]), TaskState(r["state"]), r["description"],
                                 r["created_at"], r["finished_at"], r["operations"], r["done"] or 0, r["undo_of"])
                    for r in rows]
        finally:
            connection.close()

    def recent_folders(self, limit: int) -> list[str]:
        """Where moves and copies went, newest first, each folder once. Sorting is left out: its folders are its own."""
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT o.source, o.destination FROM task_operations o JOIN tasks t ON t.id = o.task_id WHERE t.task_type IN "
                f"('{TaskType.MOVE.value}', '{TaskType.COPY.value}') AND o.state = '{OpState.DONE.value}' AND o.source IS NOT NULL "
                "AND o.destination IS NOT NULL ORDER BY o.task_id DESC, o.id LIMIT 500").fetchall()
        finally:
            connection.close()
        return list(dict.fromkeys(os.path.dirname(row["destination"]) for row in rows))[:limit]

    # --- retention (D-085) --------------------------------------------------------------------------

    def _removable_tasks(self, connection: sqlite3.Connection, older_than: float | None) -> list[int]:
        sql = ("SELECT t.id FROM tasks t WHERE t.state != ? AND NOT EXISTS (SELECT 1 FROM task_operations o "
               f"WHERE o.task_id = t.id AND o.state IN ({_KEEP_SQL}))")
        params: list = [TaskState.RUNNING.value]
        if older_than is not None:
            sql += " AND COALESCE(t.finished_at, t.created_at) < ?"
            params.append(older_than)
        return [int(r[0]) for r in connection.execute(sql, params).fetchall()]

    def purge_expired(self, now: float | None = None) -> int:
        cutoff = (now or time.time()) - RETENTION_DAYS * 86400
        return self._delete(cutoff)

    def clear_history(self) -> int:
        """Remove every history entry except what an unresolved recovery still needs (§11.4)."""
        return self._delete(None)

    def _delete(self, older_than: float | None) -> int:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            ids = self._removable_tasks(connection, older_than)
            for task_id in ids:
                connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            connection.execute("COMMIT")
            return len(ids)
        finally:
            connection.close()
