"""The coordinator's typed outcomes as plain data for the page. Wording comes from the command line's renderers, so
both interfaces say the same thing; nothing here decides anything."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
import io
import os
from typing import Any

from syami.application.session.coordinator import ResultSet, match_count
from syami.domain.search import SearchResult
from syami.domain.tasks import OperationKind, OpState, TaskReport, TaskState
from syami.interface import copy
from syami.interface.console import make_console, safe_text
from syami.interface.render import _strength_text, folder_label, human_size, incomplete_words, relevance, render

_WIDTH = 400  # no wrapping: the page wraps
_LEVEL = {"high": 3, "medium": 2, "low": 1}


def words(outcome: Any, width: int = _WIDTH) -> str:
    """What the command line prints for this outcome, as plain text."""
    out = io.StringIO()
    render(make_console(file=out, width=width, force_terminal=False, color_system=None), outcome)
    return "\n".join(line.rstrip() for line in out.getvalue().splitlines()).strip()


def row(result: SearchResult, number: int, roots: tuple[str, ...], read: str = "") -> dict[str, Any] | None:
    document = result.document
    if document is None:
        return None
    label = relevance(result)
    return {"id": result.document_id, "n": number, "name": safe_text(document.filename),
            "path": safe_text(document.path), "folder": safe_text(folder_label(document.path, roots)),
            "ext": (document.extension or "").lower(), "modified": document.modified_at,
            "size": human_size(document.size), "bytes": document.size, "level": _LEVEL.get(label, 0),
            "why": safe_text(_strength_text(result)), "read": read}


def rows(result_set: ResultSet, roots: tuple[str, ...], left_out: Iterable[int] = (),
         read: Mapping[int, str] | None = None) -> list[dict[str, Any]]:
    """The set's files under their own numbers ("R2.3"); `left_out` numbers are not shown. `read`: how far Syami got
    with each file (overview.reading_states)."""
    hidden, states = set(left_out), read or {}
    made = (row(result, number, roots, states.get(result.document_id, "")) for number, result in enumerate(result_set.items, 1) if number not in hidden)
    return [item for item in made if item is not None]


def moment(seconds: float | None) -> str:
    if not seconds:
        return ""
    at = datetime.fromtimestamp(seconds)
    return at.strftime("%H:%M") if at.date() == datetime.now().date() else f"{at.day} {at.strftime('%b %Y, %H:%M')}"


def search(outcome: Any) -> dict[str, Any]:
    """What a search tab shows besides its rows."""
    result_set = outcome.result_set
    response = result_set.response
    clarification = response.clarification
    best = response.results[0] if response.results else None
    passage = " ".join(best.passages[0].text.split())[:420] if best is not None and best.passages else ""
    asking = clarification is not None and response.state.value == "clarification_required"
    return {
        "ranked": result_set.kind != "complete", "matches": match_count(response), "total": len(response.results),
        "confident": response.confident_count is None or response.confident_count > 0,
        "passage": safe_text(passage),
        "broader": bool(response.broader_search_available),
        "warnings": [safe_text(w) for w in response.warnings] + [safe_text(d.effect) for d in response.degraded],
        "incomplete": incomplete_words(*outcome.incomplete) if outcome.incomplete else "",
        "checked": copy.list_checked(outcome.checked, moment(outcome.checked.at)) if outcome.checked else "",
        "unfinished": bool(outcome.checked and (outcome.checked.looking or not outcome.checked.at or outcome.checked.problem not in (None, "elsewhere"))),
        "elsewhere": [[safe_text(name), count] for name, count in outcome.elsewhere],
        "offer_all": outcome.offer_all,
        "folders": [safe_text(name) for name in outcome.folders],
        "questions": [{"text": safe_text(q.text), "options": [safe_text(o.label) for o in q.options]}
                      for q in clarification.questions] if asking and clarification is not None else []}


_VERB = {OperationKind.CREATE_FOLDER: "Create folder", OperationKind.COPY: "Copy", OperationKind.MOVE: "Move",
         OperationKind.RECYCLE: "Send to Recycle Bin", OperationKind.RESTORE: "Restore",
         OperationKind.REMOVE_EMPTY_FOLDER: "Remove empty folder"}
_STATE = {OpState.DONE: "Done", OpState.SKIPPED: "Skipped", OpState.FAILED: "Failed", OpState.NOT_STARTED: "Not started",
          OpState.UNDONE: "Undone", OpState.INTERRUPTED_BOTH_EXIST: "In both places",
          OpState.PERMANENTLY_DELETED: "Deleted permanently by Windows"}
_TASK_STATE = {TaskState.DONE: "Done", TaskState.PARTIAL: "Partly done", TaskState.FAILED: "Nothing was changed",
               TaskState.UNDONE: "Undone", TaskState.PARTLY_UNDONE: "Partly undone", TaskState.RUNNING: "Running",
               TaskState.INTERRUPTED: "Interrupted", TaskState.NEEDS_ATTENTION: "Needs your choice"}


def _operation(kind: OperationKind, source: str | None, destination: str | None) -> dict[str, str]:
    verb = _VERB.get(kind, kind.value)
    if kind is OperationKind.MOVE and source and destination \
            and os.path.dirname(source).lower() == os.path.dirname(destination).lower():
        verb = "Rename"
    if kind is OperationKind.RECYCLE:
        destination = "Recycle Bin"
    elif kind is OperationKind.RESTORE:
        source = "Recycle Bin"
    return {"verb": verb, "from": safe_text(source or ""), "to": safe_text(destination or "")}


def _short(text: str, operations: Iterable[Any]) -> str:
    """The plan's description with each folder by its name; the operations below it show every path in full."""
    paths = {path for op in operations for path in (op.source, op.destination) if path}
    folders: set[str] = paths | {os.path.dirname(path) for path in paths}
    for folder in sorted(folders, key=len, reverse=True):
        text = text.replace(folder, os.path.basename(folder.rstrip("\\/")) or folder)
    return text


def preview(outcome: Any) -> dict[str, Any]:
    """Every operation of the plan with its exact source and destination, and everything that limits it."""
    made = outcome.preview
    plan = made.plan
    kind = plan.selection.handle_kind if plan.selection is not None else None
    return {
        "token": made.token, "title": safe_text(_short(plan.description, plan.operations)), "task": plan.task_type.value,
        "approvable": made.approvable, "stale": safe_text(outcome.stale_reason or ""),
        "read_as": safe_text(outcome.read_as or ""), "default_note": safe_text(outcome.default_note or ""),
        "operations": [_operation(op.kind, op.source, op.destination) for op in plan.operations],
        "size": human_size(plan.total_bytes), "picked": kind == "ranked",
        "warnings": [{"text": safe_text(i.message), "path": safe_text(i.path or "")} for i in made.warnings],
        "blocking": [{"text": safe_text(i.message), "path": safe_text(i.path or "")} for i in made.blocking],
        "undo_note": safe_text(made.undo_note)}


def report(done: TaskReport) -> dict[str, Any]:
    """What actually happened, operation by operation."""
    undone = done.task_type.value in ("undo", "finish")
    count = done.count(OpState.UNDONE if done.state is TaskState.UNDONE else OpState.DONE)
    return {"task": done.task_id, "state": done.state.value, "heading": _TASK_STATE.get(done.state, done.state.value),
            "ok": done.state in (TaskState.DONE, TaskState.UNDONE), "undoable": not undone and done.count(OpState.DONE) > 0,
            "done": count, "undo_note": safe_text(done.undo_note),
            "both_exist": any(r.state is OpState.INTERRUPTED_BOTH_EXIST for r in done.results),
            "operations": [{**_operation(r.kind, r.source, r.destination),
                            "state": _STATE.get(r.state, r.state.value.replace("_", " ")),
                            "ok": r.state in (OpState.DONE, OpState.UNDONE), "detail": safe_text(r.detail or "")}
                           for r in done.results]}


def history(entries: Iterable[Any]) -> list[dict[str, Any]]:
    return [{"task": e.task_id, "text": safe_text(e.description), "at": e.created_at,
             "state": _TASK_STATE.get(e.state, e.state.value), "done": e.done, "total": e.operations,
             "undo": e.task_type.value not in ("undo", "finish") and e.done > 0
             and e.state not in (TaskState.UNDONE, TaskState.RUNNING),
             "finish": e.state is TaskState.NEEDS_ATTENTION} for e in entries]
