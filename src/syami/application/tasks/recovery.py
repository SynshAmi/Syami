"""Start-up recovery (ASSISTANT_TASKS_MODELS §10.2, §11.3; D-071).

Runs before Syami accepts requests. For every operation the journal left in flight it inspects the disk,
removes Syami's own temporary copy (recorded in the journal before it was created, never visible under a
final name), and resolves the operation to what actually happened:

| Kind | Disk | Resolved |
|---|---|---|
| any | the step had not taken effect, source as planned | `not_done` |
| create folder | the folder exists | `done` |
| move (same volume) | the item is at the destination (same file id), not at the source | `done` |
| copy | the published copy matches the source digest | `done` |
| cross-volume move | the copy is published and the source is still there | `interrupted_both_exist` (the user chooses finish or undo) |
| cross-volume move / recycle after `recycle_started` | the source is gone and its Recycle Bin item is found ($I record, then digest) | `done`, with the bin item for undo |
| anything else | no expected state matches | `anomaly`: reported, nothing touched |

It **never continues a destructive step** and never repeats an operation: nothing resumes without the
user's explicit, previewed approval. Operations a crashed task never started become `not_started`.
"""
from __future__ import annotations

import logging
import os

from syami.application.tasks.journal import Journal, JournalOperation
from syami.application.tasks.planning import TaskEnvironment
from syami.domain.tasks import (
    OperationKind,
    OpState,
    RecoveredOperation,
    RecoveryReport,
    TaskState,
)
from syami.infrastructure.filesystem import operations as fsops

logger = logging.getLogger(__name__)


def _digest(path: str | None) -> str | None:
    try:
        return fsops.content_digest(path) if path and os.path.lexists(path) else None
    except OSError:
        return None


def _source_as_planned(op: JournalOperation) -> bool:
    current = fsops.try_fingerprint(op.source)
    return current is not None and op.source_fingerprint is not None and op.source_fingerprint.unchanged(current)


def _resolve(op: JournalOperation, env: TaskEnvironment) -> tuple[OpState, str, dict]:
    kind, state = op.kind, op.state
    if kind is OperationKind.CREATE_FOLDER:
        if op.destination and os.path.isdir(op.destination):
            return OpState.DONE, "the folder had been created", {"result_fingerprint": fsops.try_fingerprint(op.destination)}
        if op.destination and not os.path.lexists(op.destination):
            return OpState.NOT_DONE, "the folder had not been created", {}
        return OpState.ANOMALY, "something other than a folder is at that path", {}

    if kind is OperationKind.REMOVE_EMPTY_FOLDER:
        if op.source and not os.path.lexists(op.source):
            return OpState.DONE, "the empty folder had been removed", {}
        return OpState.NOT_DONE, "the folder is still there", {}

    if kind is OperationKind.RESTORE:
        at_original = op.destination and os.path.lexists(op.destination)
        in_bin = env.recycler.in_bin(op.bin_item)
        if at_original and not in_bin and (op.source_digest is None or _digest(op.destination) == op.source_digest):
            return OpState.DONE, "the item had been restored", {"result_fingerprint": fsops.try_fingerprint(op.destination)}
        if in_bin and not at_original:
            return OpState.NOT_DONE, "the item is still in the Recycle Bin", {}
        return OpState.ANOMALY, "the item is neither clearly restored nor in the Recycle Bin", {}

    if kind is OperationKind.MOVE and not op.cross_volume:
        moved = fsops.try_fingerprint(op.destination)
        case_only = op.source and op.destination and os.path.normcase(op.source) == os.path.normcase(op.destination)
        if case_only:
            names = os.listdir(os.path.dirname(op.destination or "")) if op.destination else []
            if os.path.basename(op.destination or "") in names:
                return OpState.DONE, "the rename had happened", {"result_fingerprint": moved}
            return OpState.NOT_DONE, "the rename had not happened", {}
        if moved is not None and op.source_fingerprint and op.source_fingerprint.same_item(moved) \
                and not os.path.lexists(op.source or ""):
            return OpState.DONE, "the move had happened", {"result_fingerprint": moved}
        if _source_as_planned(op) and not os.path.lexists(op.destination or ""):
            return OpState.NOT_DONE, "the move had not happened", {}
        return OpState.ANOMALY, "the item is not where either the plan or the original says", {}

    if kind is OperationKind.COPY:
        published = op.destination and os.path.lexists(op.destination)
        if published and state is OpState.VERIFIED and op.source_digest and _digest(op.destination) == op.source_digest:
            return OpState.DONE, "the verified copy had been published", {"result_fingerprint": fsops.try_fingerprint(op.destination)}
        if published:
            return OpState.NOT_DONE, "the copy had not been published; what is at the destination is not Syami's", {}
        return OpState.NOT_DONE, "the copy had not been published", {}

    if kind is OperationKind.RECYCLE:
        if os.path.lexists(op.source or ""):
            if _source_as_planned(op):
                return OpState.NOT_DONE, "the item had not been recycled", {}
            return OpState.NOT_DONE, "the item had not been recycled (it has changed since)", {}
        if state is OpState.RECYCLE_STARTED:
            found = env.recycler.locate(op.source or "", op.source_digest, op.started_at or op.updated_at)
            if found:
                return OpState.DONE, "the item had been recycled; found in the Recycle Bin", {"bin_item": found}
        return OpState.ANOMALY, "the item is gone, but it was not found in the Recycle Bin", {}

    # Cross-volume move.
    dst_ok = bool(op.destination and op.source_digest and _digest(op.destination) == op.source_digest)
    src_here = bool(op.source and os.path.lexists(op.source))
    if state is OpState.SOURCE_REMOVED and dst_ok:
        return OpState.DONE, "the move had finished", {}
    if state in (OpState.STARTED, OpState.COPIED):
        if src_here:
            return OpState.NOT_DONE, "the copy had not been published; the original is untouched", {}
        return OpState.ANOMALY, "the original is gone although the copy was never published", {}
    if dst_ok and src_here:
        return (OpState.INTERRUPTED_BOTH_EXIST, "the verified copy is at the destination and the original was kept",
                {"result_fingerprint": fsops.try_fingerprint(op.destination)})
    if not dst_ok and src_here and state is OpState.VERIFIED and not os.path.lexists(op.destination or ""):
        return OpState.NOT_DONE, "the copy had not been published; the original is untouched", {}
    if dst_ok and not src_here and state is OpState.RECYCLE_STARTED:
        found = env.recycler.locate(op.source or "", op.source_digest, op.started_at or op.updated_at)
        if found:
            return OpState.DONE, "the move had finished; the original was found in the Recycle Bin", {"bin_item": found}
        return (OpState.DONE, "the move had finished, but the original was not found in the Recycle Bin, so undo "
                "cannot restore it", {})
    return OpState.ANOMALY, "the copy and the original are not in any expected state", {}


def recover(journal: Journal, env: TaskEnvironment) -> RecoveryReport:
    """Resolve every interrupted operation. Safe to run repeatedly: resolved operations are final."""
    recovered: list[RecoveredOperation] = []
    removed: list[str] = []
    for op in journal.in_flight():
        if op.temp_path:
            try:
                if fsops.remove_partial(op.temp_path):
                    removed.append(op.temp_path)
            except OSError as error:
                logger.warning("A temporary copy could not be removed during recovery (%s).", type(error).__name__)
        try:
            resolved, detail, fields = _resolve(op, env)
        except OSError as error:
            resolved, detail, fields = OpState.ANOMALY, f"the disk could not be checked ({type(error).__name__})", {}
        journal.set_state(op.id, resolved, expected=op.state, detail=f"interrupted ({op.state.value}): {detail}", **fields)
        recovered.append(RecoveredOperation(op.task_id, op.seq, op.kind, op.source, op.destination, op.state,
                                            resolved, detail))
    for task in journal.running_tasks():
        operations = journal.operations(task.id)
        for op in operations:
            if op.state is OpState.PLANNED:
                journal.set_state(op.id, OpState.NOT_STARTED, expected=OpState.PLANNED,
                                  detail="not started: Syami stopped before reaching it")
        states = [o.state for o in journal.operations(task.id)]
        attention = any(s in (OpState.INTERRUPTED_BOTH_EXIST, OpState.ANOMALY) for s in states)
        journal.finish_task(task.id, TaskState.NEEDS_ATTENTION if attention else TaskState.INTERRUPTED,
                            detail="interrupted; resolved at start-up")
    return RecoveryReport(tuple(recovered), tuple(removed))
