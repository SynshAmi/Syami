"""Rendering file-task previews, reports, history and result actions (M3, M4; D-060, D-077, D-083).

Previews, warnings, reports and confirmations are plain and factual: no personality (D-060). Every path
is a `Text` object (never markup). A preview says exactly which items are affected, what happens to each,
where it goes, every collision or risk, and whether and how it can be undone.
"""
from __future__ import annotations

from datetime import datetime
import os

from rich.console import Console
from rich.table import Table
from rich.text import Text

from syami.domain.tasks import OperationKind, OpState, TaskState, TaskType

_VERBS = {OperationKind.CREATE_FOLDER: "create folder", OperationKind.COPY: "copy", OperationKind.MOVE: "move",
          OperationKind.RECYCLE: "to Recycle Bin", OperationKind.RESTORE: "restore",
          OperationKind.REMOVE_EMPTY_FOLDER: "remove empty folder"}
_STATE_WORDS = {OpState.DONE: ("done", "ok"), OpState.SKIPPED: ("skipped", "warn"), OpState.FAILED: ("failed", "error"),
                OpState.NOT_STARTED: ("not started", "muted"), OpState.UNDONE: ("undone", "muted"),
                OpState.INTERRUPTED_BOTH_EXIST: ("both copies kept", "warn"),
                OpState.PERMANENTLY_DELETED: ("DELETED PERMANENTLY BY WINDOWS", "error"),
                OpState.ANOMALY: ("needs checking", "error"), OpState.NOT_DONE: ("not done", "muted")}
_TASK_STATE_WORDS = {TaskState.DONE: "done", TaskState.PARTIAL: "partly done", TaskState.FAILED: "nothing done",
                     TaskState.INTERRUPTED: "interrupted", TaskState.NEEDS_ATTENTION: "needs your choice",
                     TaskState.UNDONE: "undone", TaskState.PARTLY_UNDONE: "partly undone", TaskState.RUNNING: "running"}


def _size(size: int) -> str:
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{int(value)} bytes" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} bytes"


def _name(path: str | None) -> str:
    return os.path.basename((path or "").rstrip("\\/")) or (path or "")


def _subject(op) -> str:
    """What an operation is about: a restored file by its own name, not the Recycle Bin's ("$RAMQ84X.txt")."""
    return _name(op.destination if op.kind is OperationKind.RESTORE and op.destination else op.source or op.destination)


def _operation_row(op) -> tuple[Text, Text, Text]:
    verb = _VERBS.get(op.kind, op.kind.value)
    if op.kind is OperationKind.MOVE and op.cross_volume:
        verb = "move (other drive)"
    if op.kind is OperationKind.MOVE and op.source and op.destination \
            and os.path.dirname(op.source).lower() == os.path.dirname(op.destination).lower():
        verb = "rename"
    what = Text(_subject(op))
    if op.is_dir and op.kind is not OperationKind.CREATE_FOLDER:
        what.append("\\", "muted")
    if op.reference:
        what.append(f"  {op.reference}", "muted")
    if op.kind is OperationKind.CREATE_FOLDER:
        where = Text(op.destination or "")
    elif op.kind is OperationKind.RESTORE:
        where = Text.assemble(("Recycle Bin", "muted"), (" → ", "brand.soft"), (os.path.dirname(op.destination or ""), ""))
    elif op.kind in (OperationKind.RECYCLE, OperationKind.REMOVE_EMPTY_FOLDER):
        where = Text(op.source or "", "muted")
    else:
        # D-134: the name is in its own column, so the folders show where it goes; a new name is shown in full
        source, destination = op.source or "", op.destination or ""
        if source and destination and _name(source) == _name(destination):
            source, destination = os.path.dirname(source), os.path.dirname(destination)
        where = Text.assemble((source, "muted"), (" → ", "brand.soft"), (destination, ""))
    return Text(verb, "brand.soft"), what, where


def render_task_preview(console: Console, outcome) -> None:
    preview = outcome.preview
    plan = preview.plan
    if outcome.stale_reason:
        console.print(Text(f"Not done: {outcome.stale_reason}. Here is the plan as things are now.", "warn"))
    if getattr(outcome, "read_as", None):
        console.print(Text.assemble(("Read as: ", "muted"), (outcome.read_as, "brand.soft")))
    if getattr(outcome, "default_note", None):
        console.print(Text(outcome.default_note, "muted"))
    if left := getattr(outcome, "left_in_programs", ()):
        folders = list(dict.fromkeys(folder for _, folder in left))
        console.print(Text(f"{len(left)} file{'s' if len(left) != 1 else ''} inside program folders left out, because programs can stop "
                           f"working without them: {', '.join(folders[:3])}{f' and {len(folders) - 3} more' if len(folders) > 3 else ''}. "
                           f"To include them, say: {outcome.with_programs}", "muted"))
    title = Text.assemble(("Preview", "bold"), (" · ", "muted"), (plan.description, ""))
    if plan.selection is not None and plan.selection.handle:
        title.append(f"  ({plan.selection.description})", "muted")
    console.print(title)
    if plan.operations:
        table = Table(box=None, show_header=False, pad_edge=False, expand=False, padding=(0, 1))
        table.add_column(justify="right", style="muted", no_wrap=True)
        table.add_column(no_wrap=True)
        table.add_column(overflow="fold", max_width=40)
        table.add_column(overflow="fold")
        for op in plan.operations:
            verb, what, where = _operation_row(op)
            table.add_row(Text(str(op.seq + 1)), verb, what, where)
        console.print(table)
        moved = [op for op in plan.operations if op.kind is not OperationKind.CREATE_FOLDER]
        if moved:
            console.print(Text(f"{len(moved)} item{'s' if len(moved) != 1 else ''}, {_size(plan.total_bytes)}.", "muted"))
    # D-134: compact by default: the routine explanations are left out; limits, warnings and blocks stay
    if plan.selection is not None and plan.selection.handle_kind == "ranked":
        console.print(Text("Only the results you picked, not every matching file.", "muted"))
    elif plan.selection is not None and plan.selection.handle_kind == "complete":
        console.print(Text("From a complete list of files, not a ranked search.", "muted"))
    for check in preview.recycle_checks:
        if check.ok and check.capacity and (check.current or 0) + check.batch >= 0.8 * check.capacity:
            console.print(Text(f"Recycle Bin on {check.drive}: {_size(check.current or 0)} used of {_size(check.capacity)}; "
                               f"this adds {_size(check.batch)} (kept {_size(check.margin)} below the limit so Windows "
                               "does not remove older items).", "muted"))
    for issue in preview.warnings:
        line = Text.assemble(("Note: ", "warn"), (issue.message, ""))
        if issue.path:
            line.append(f"  {issue.path}", "muted")
        console.print(line)
    for issue in preview.blocking:
        line = Text.assemble(("Cannot do: ", "error"), (issue.message, ""))
        if issue.path:
            line.append(f"  {issue.path}", "muted")
        console.print(line)
    if preview.availability is not None and preview.availability.value != "available":
        console.print(Text(f"Undo availability: {preview.availability.value.replace('_', ' ')}.", "warn"))
    # the undo note only where it limits undo: recycling, a move between drives, copies that can't be removed
    if preview.undo_note and preview.approvable and (plan.task_type is TaskType.RECYCLE or "can't" in preview.undo_note
                                                     or any(op.cross_volume for op in plan.operations)):
        console.print(Text(preview.undo_note, "muted"))
    if preview.approvable:
        console.print(Text("Type yes to do exactly this, or no. Anything else cancels it.", "brand.soft"))
    else:
        console.print(Text("Nothing was changed. Fix the items above (or leave them out) and ask again.", "muted"))


def render_task_report(console: Console, outcome) -> None:
    report = outcome.report
    state = _TASK_STATE_WORDS.get(report.state, report.state.value)
    kind = {TaskType.UNDO: "Undo", TaskType.FINISH: "Finish"}.get(report.task_type, "Task")
    style = "ok" if report.state in (TaskState.DONE, TaskState.UNDONE) else "warn"
    routine_ok = report.state in (TaskState.DONE, TaskState.UNDONE)
    if routine_ok and len(report.results) == 1 and report.results[0].state is OpState.DONE:
        r = report.results[0]
        verb = _VERBS.get(r.kind, r.kind.value)
        if r.kind is OperationKind.MOVE and r.source and r.destination \
                and os.path.dirname(r.source).lower() == os.path.dirname(r.destination).lower():
            verb = "rename"
        line = Text.assemble((f"{kind} {report.task_id}", "bold"), (" · ", "muted"),
                             (verb + " ", "ok"), (_subject(r), ""))
        if r.destination and r.kind not in (OperationKind.CREATE_FOLDER,):
            line.append(f" → {r.destination}", "muted")
        if r.detail:
            line.append(f"  ({r.detail})", "muted")
        console.print(line)
    else:
        console.print(Text.assemble((f"{kind} {report.task_id}", "bold"), (" · ", "muted"), (state, style)))
        for result in report.results:
            word, word_style = _STATE_WORDS.get(result.state, (result.state.value, ""))
            verb = _VERBS.get(result.kind, result.kind.value)
            if result.kind is OperationKind.MOVE and result.source and result.destination \
                    and os.path.dirname(result.source).lower() == os.path.dirname(result.destination).lower():
                verb = "rename"
            prefix = ("  " if (routine_ok and result.state is OpState.DONE) else f"  {word:<12}")
            prefix_style = "" if (routine_ok and result.state is OpState.DONE) else word_style
            line = Text.assemble((prefix, prefix_style), (verb + " ", "muted"),
                                 (_subject(result), ""))
            if result.destination and result.kind not in (OperationKind.CREATE_FOLDER,):
                line.append(f" → {result.destination}", "muted")
            if result.detail:
                line.append(f"  ({result.detail})", "muted")
            console.print(line)
    if any(r.state is OpState.PERMANENTLY_DELETED for r in report.results):
        console.print(Text("Windows deleted an item permanently instead of recycling it. Syami stopped the task there; "
                           "the item cannot be restored by Syami.", "error"))
    if any(r.state is OpState.INTERRUPTED_BOTH_EXIST for r in report.results):
        console.print(Text(f"The item exists in both places. /finish {report.task_id} recycles the original (after "
                           f"checking the copy); /undo {report.task_id} recycles the copy.", "warn"))
    if report.task_type is TaskType.UNDO and report.state is TaskState.PARTIAL:
        console.print(Text("The undo is not complete: the steps above that are not marked done were not reversed. "
                           "/undo can be asked again for what remains.", "warn"))
    elif report.task_type is TaskType.UNDO and report.state is TaskState.FAILED:
        console.print(Text("Nothing was undone.", "warn"))
    if report.task_type not in (TaskType.UNDO, TaskType.FINISH) and report.count(OpState.DONE):
        console.print(Text(f"/undo reverses it. {report.undo_note}".strip(), "muted"))


def render_history(console: Console, outcome) -> None:
    if outcome.cleared is not None:
        console.print(Text(f"Cleared {outcome.cleared} task{'s' if outcome.cleared != 1 else ''} from the history. "
                           "Records an interrupted task still needs are kept until it is resolved.", "muted"))
    if not outcome.entries:
        console.print(Text("No file tasks in the history (kept for 30 days)."))
        return
    table = Table(box=None, show_header=True, header_style="muted", pad_edge=False, expand=False, padding=(0, 1))
    for name in ("#", "when", "task", "result"):
        table.add_column(name, overflow="fold", no_wrap=name in ("#", "when"))
    for entry in outcome.entries:
        when = datetime.fromtimestamp(entry.created_at).strftime("%Y-%m-%d %H:%M")
        result = f"{_TASK_STATE_WORDS.get(entry.state, entry.state.value)} ({entry.done}/{entry.operations})"
        table.add_row(Text(str(entry.task_id)), Text(when), Text(entry.description), Text(result))
    console.print(table)
    console.print(Text("/undo <#> reverses a task while its undo information is kept (30 days).", "muted"))


def render_open(console: Console, outcome) -> None:
    name = _name(outcome.path)
    if outcome.done:
        verb = "Opened" if outcome.action == "open" else "Showing in File Explorer:"
        console.print(Text.assemble((verb + " ", "ok"), (outcome.reference + " ", "handle"), (name, "")))
        if outcome.category == "risky":
            console.print(Text("Opened at your request. That does not make the file safe.", "muted"))
        return
    if outcome.confirm:
        console.print(Text.assemble(("Warning: ", "warn"), (outcome.reference + " ", "handle"), (name, "bold"),
                                    (f" is a {outcome.extension or 'risky'} file: {outcome.reason}.", "")))
        console.print(Text(f"Open it anyway? yes opens it; anything else does not. Safer: show {outcome.reference} in "
                           "Explorer.", "brand.soft"))
        return
    if outcome.category == "blocked":
        console.print(Text.assemble(("Not opening ", "error"), (outcome.reference + " ", "handle"), (name, ""),
                                    (f": {outcome.reason}.", "")))
        if "no longer" not in (outcome.reason or ""):
            console.print(Text(f"show {outcome.reference} in Explorer shows where it is.", "muted"))
        return
    console.print(Text.assemble(("Could not do that for ", "error"), (outcome.reference + " ", "handle"), (name, ""),
                                (f": {outcome.reason}.", "")))


def render_elsewhere(console: Console, outcome) -> None:
    counts = ", ".join(f"{name} ({count})" for name, count in outcome.elsewhere)
    total = sum(count for _, count in outcome.elsewhere)
    console.print(Text.assemble((f"Not in {outcome.result_set.workspace}. ", "muted"),
                                (f"{total} possible match{'es' if total != 1 else ''} in other workspaces: ", ""),
                                (counts, "brand.soft"), (". Show them? (yes/no)", "")))


# --- organising (M6): duplicates and cleanup --------------------------------------------------------------

_SHOWN_GROUPS = 10


def render_task_question(console: Console, outcome) -> None:
    """The one thing an incomplete task still needs (application/tasks/clarify.py)."""
    question = outcome.question
    if question.problem:
        console.print(Text(question.problem, "warn"))
    slot = question.slot
    console.print(Text(slot.prompt, "bold"))
    for number, (_, label, _) in enumerate(slot.options, 1):
        console.print(Text.assemble((f"  {number}  ", "handle"), (label, "")))
    how = "Answer with a number or in words" if slot.options else "Type it"
    console.print(Text(f"{how}, or say cancel. Nothing changes until you see the preview and say yes.", "muted"))


def render_duplicates(console: Console, outcome) -> None:
    report, result_set = outcome.report, outcome.result_set
    if not report.groups:
        console.print(Text(f"No duplicate files in {outcome.where} (checked {report.checked} same-size files by content)."))
    else:
        copies = len(report.copies)
        console.print(Text.assemble(("Duplicates", "bold"), (" · ", "muted"), (outcome.where, ""), (" · ", "muted"),
                                    (f"{len(report.groups)} group{'s' if len(report.groups) != 1 else ''}, "
                                     f"{copies} extra cop{'ies' if copies != 1 else 'y'}, {_size(report.reclaimable)} "
                                     "could be freed", "")))
        numbers = {id(c): n for n, c in enumerate(report.copies, 1)}
        for group in report.groups[:_SHOWN_GROUPS]:
            console.print(Text.assemble((f"{_size(group.size)} each", "muted"), ("  keep ", "muted"),
                                        (group.kept.path, "ok"), ("  (oldest)", "muted")))
            for copy in group.copies:
                console.print(Text.assemble((f"   {result_set.handle}.{numbers[id(copy)]}  ", "handle"), (copy.path, "")))
        if len(report.groups) > _SHOWN_GROUPS:
            console.print(Text(f"... and {len(report.groups) - _SHOWN_GROUPS} more groups (all their copies are in "
                               f"{result_set.handle}).", "muted"))
    notes = []
    if report.hard_links:
        notes.append(f"{report.hard_links} hard link{'s' if report.hard_links != 1 else ''} (another name for the same "
                     "file, not a copy) left out")
    if report.placeholders:
        notes.append(f"{report.placeholders} online-only file{'s' if report.placeholders != 1 else ''} not read "
                     "(that would download them)")
    if outcome.in_programs:
        notes.append(f"{outcome.in_programs} file{'s' if outcome.in_programs != 1 else ''} inside program folders left out, because "
                     "programs need their copies (to include them, say: find duplicates including program folders)")
    if report.unreadable:
        notes.append(f"{report.unreadable} file{'s' if report.unreadable != 1 else ''} could not be read")
    if notes:
        console.print(Text("Note: " + "; ".join(notes) + ".", "muted"))
    if result_set is not None:
        console.print(Text(f"{result_set.handle} is a complete list of the extra copies. move all of {result_set.handle} "
                           f"to <folder> sets them aside, delete all of {result_set.handle} sends them to the Recycle "
                           "Bin (each previewed first); exclude <n> keeps one out.", "brand.soft"))


def render_cleanup(console: Console, outcome) -> None:
    console.print(Text.assemble(("Clean-up", "bold"), (" · ", "muted"), (outcome.where, "")))
    any_found = False
    for section in outcome.sections:
        if section.result_set is None:
            console.print(Text.assemble(("  none  ", "muted"), (section.title, "")))
            continue
        any_found = True
        console.print(Text.assemble((f"  {section.result_set.handle:<5} ", "handle"),
                                    (f"{section.count} {section.title}", ""), (f"  ({_size(section.total)})", "muted")))
        for result in section.result_set.items[:3]:
            document = result.document
            if document is not None:
                console.print(Text.assemble(("        ", ""), (document.path, "muted"),
                                            (f"  {_size(document.size)}", "muted")))
        if section.count > 3:
            console.print(Text(f"        ... and {section.count - 3} more in {section.result_set.handle}", "muted"))
    if any_found:
        console.print(Text("Nothing changes unless you ask: e.g. move all of <R#> to D:\\Archive or delete all of <R#> "
                           "(to the Recycle Bin), after exclude <n> for any to keep. "
                           "Each step is previewed and needs your yes. Other thresholds: /list files larger than "
                           "500 MB, /list files modified:<2020.", "brand.soft"))
    else:
        console.print(Text("Nothing to clean up here by these rules.", "ok"))
