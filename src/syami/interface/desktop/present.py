"""The coordinator's typed outcomes as plain data for the page. Wording comes from the command line's renderers, so
both interfaces say the same thing; nothing here decides anything."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
import io
import os
import re
from typing import Any

from syami.application.overview import group_of, group_title
from syami.application.session.coordinator import ResultSet, match_count
from syami.domain.search import SearchResult
from syami.domain.tasks import OperationKind, OpState, TaskReport, TaskState, TaskType
from syami.interface import copy
from syami.interface.console import make_console, safe_text
from syami.interface.render import _strength_text, folder_label, human_size, incomplete_words, relevance, render

_WIDTH = 400  # no wrapping: the page wraps
_LEVEL = {"high": 3, "medium": 2, "low": 1}


# What only the command line can use, and what the window says instead
_TYPED = ((re.compile(r"\s*\bForms?: [^\n]*"), ""), (re.compile(r"\s*/folders tree lists them\."), ""), (re.compile(r"Use result numbers \([^)]*\) or full paths in quotes\."), "Say it by type, folder or name, or attach the files."), (re.compile(r"\bAdd it with /folders add(?: first)?"), "Add its folder first"),
          (re.compile(r"Pick the files from /list, or rename"), "Open the folder and select the files, or rename"),
          (re.compile(r",? or /memory forget organise_by to be asked"), ""), (re.compile(r"\s*\(see /history\)"), ""), (re.compile(r"\s*/history lists them\."), " History lists them."))


_NUMBERS = ((re.compile(r"^details R\d+\.\d+ shows the file; open \d+ opens it\.$", re.M), ""), (re.compile(r"\bWhy R\d+ matched\b"), "Why these matched"),
            (re.compile(r'(stored from each file is shown); "details N" shows a file\.'), r"\1."), (re.compile(r"^(\s*)R\d+\.\d+ {2,}", re.M), r"\1"))


def plainly(text: str) -> str:
    """`text` without the forms and commands of the command line."""
    for pattern, said in (*_TYPED, *_NUMBERS):
        text = pattern.sub(said, text)
    return text.strip()


def language_words(now: Any, room: tuple[float, float] | None) -> str:
    """What the language model's switch means at the moment. `room`: the gigabytes it needs and those free."""
    state = now.state.value
    if state == "not_installed":
        return "Not installed. Syami works without it; it helps with requests in everyday words."
    if not now.enabled:
        return "Off. Search and all commands work without it." + (" It is off by default on computers with 8 GB of memory or less." if now.low_memory_machine else "")
    if state == "ready":
        return f"On and loaded. It frees its memory after {now.idle_minutes:g} minutes unused."
    if state == "loading":
        return "On, loading now."
    if room is not None and room[1] < room[0]:
        return f"On, but there isn’t enough free memory for it right now: it needs about {room[0]:.1f} GB, {room[1]:.1f} GB is free. Until then Syami works without it."
    if state == "unavailable" and now.reason:
        return f"On, but it could not start: {now.reason}. Syami works without it."
    return "On. It loads when a request needs it."


def words(outcome: Any, width: int = _WIDTH) -> str:
    """What the command line prints for this outcome, as plain text."""
    out = io.StringIO()
    render(make_console(file=out, width=width, force_terminal=False, color_system=None), outcome)
    return plainly("\n".join(line.rstrip() for line in out.getvalue().splitlines()))


def row(result: SearchResult, number: int, roots: tuple[str, ...], read: str = "") -> dict[str, Any] | None:
    document = result.document
    if document is None:
        return None
    label = relevance(result)
    return {"id": result.document_id, "n": number, "name": safe_text(document.filename),
            "path": safe_text(document.path), "folder": safe_text(folder_label(document.path, roots)),
            "ext": (document.extension or "").lower(), "type": group_title(group_of(document.extension)), "modified": document.modified_at,
            "size": human_size(document.size), "bytes": document.size, "level": _LEVEL.get(label, 0),
            "why": safe_text(_strength_text(result)), "read": read}


def rows(result_set: ResultSet, roots: tuple[str, ...], left_out: Iterable[int] = (),
         read: Mapping[int, str] | None = None) -> list[dict[str, Any]]:
    """The set's files under their own numbers ("R2.3"); `left_out` numbers are not shown. `read`: how far Syami got
    with each file (overview.reading_states)."""
    hidden, states = set(left_out), read or {}
    made = (row(result, number, roots, states.get(result.document_id, "")) for number, result in enumerate(result_set.items, 1) if number not in hidden)
    return [item for item in made if item is not None]


def found(made: ResultSet, count: int, weaker: int = 0) -> str:
    """A search's answer in one line: where it looked, how many, and the one file at the top when that was asked.
    `weaker`: how many files after the matches might be meant as well."""
    from syami.application.session.titles import kind_words
    from syami.domain.query_plan import Field

    plan, best = made.response.plan, made.items[0].document if made.items else None
    where = "" if made.within is None else f"In {safe_text(made.within_label)} ({len(made.within):,} file{'' if len(made.within) == 1 else 's'}): "
    if not count or best is None:
        if made.within is None:
            exact = made.kind == "complete" or plan.constraints and not plan.topic.lexical_text
            return "No files match that." if exact else "I found nothing that backs that up."
        kinds = [c for c in plan.constraints if c.field is Field.TYPE]
        these = "The file you mean isn’t" if len(made.within) == 1 else f"None of these {len(made.within):,} files is"
        if len(plan.constraints) == 1 and kinds and not plan.topic.lexical_text:
            return f"{these} one of the {kind_words(kinds[0].value)}." if len(made.within) == 1 else \
                f"There are no {kind_words(kinds[0].value)} among these {len(made.within):,} files."
        return "This file doesn’t match that." if len(made.within) == 1 else f"None of these {len(made.within):,} files matches that."
    if plan.sort is not None and plan.sort.said:
        fact = f"from {day(best.created_at)}" if plan.sort.field == "created" else human_size(best.size)
        said = {"longest": "largest", "shortest": "smallest"}.get(plan.sort.said, plan.sort.said)
        lead = "I can’t see how long a file plays or reads, so by size: " if said != plan.sort.said else ""
        if plan.sort.count == 1 or count == 1:
            return f"{where}{lead}the {said} is {safe_text(best.filename)}, {fact}." if where or lead else \
                f"The {said} is {safe_text(best.filename)}, {fact}."
        return f"{where}{lead}{count:,} files, {said} first. The {said} is {safe_text(best.filename)}, {fact}."
    noun = ("file" if count == 1 else "files") if made.kind == "complete" else "match" if count == 1 else "matches"
    others = " Weaker matches are in its tab." if weaker else ""
    if count == 1 and noun == "match":
        return f"{where}The best match is {safe_text(best.filename)}.{others}"
    return f"{where}{count:,} {noun}.{others}"


def nothing(made: ResultSet) -> str:
    """What an empty page says was looked for, when that was a kind of file and nothing else."""
    from syami.application.session.titles import kind_words
    from syami.domain.query_plan import Field

    plan = made.response.plan
    if made.derivation and made.derivation.startswith("pictures of "):
        return f"No picture that clearly shows {safe_text(made.derivation[len('pictures of '):])}"
    if plan.topic.lexical_text or plan.quoted_phrases or plan.identity_probes or [c.field for c in plan.constraints] != [Field.TYPE]:
        return ""
    return f"There are no {kind_words(plan.constraints[0].value)} here."


def same_files(group: Any) -> dict[str, Any]:
    """Identical files, the one Syami would keep first."""
    return {"bytes": group.size, "size": human_size(group.size), "files": [
        {"id": c.document_id, "name": os.path.basename(c.path), "path": c.path, "modified": c.modified_at,
         "ext": os.path.splitext(c.path)[1].lower()} for c in (group.kept, *group.copies)]}


def duplicates_line(report: Any, left_out: str) -> str:
    sets, copies = len(report.groups), len(report.copies)
    line = f"I found {sets:,} set{'' if sets == 1 else 's'} of identical files. The {f'{copies:,} extra copies take' if copies > 1 else 'extra copy takes'} up " \
           f"{human_size(report.reclaimable)}."
    return " ".join(p for p in (line, left_out) if p)


def programs_left_out(count: int) -> str:
    return "" if not count else f"{count:,} file{'' if count == 1 else 's'} inside program folders {'was' if count == 1 else 'were'} left out."


def left_in_programs(left: Iterable[tuple[str, str]]) -> list[dict[str, Any]]:
    """Those files by the program they belong to. A program can hold thousands: the count is whole, the names are the first ones."""
    programs: dict[str, list[str]] = {}
    for path, folder in left:
        programs.setdefault(folder, []).append(path)
    return [{"folder": safe_text(folder), "count": len(paths), "files": [safe_text(p) for p in sorted(paths, key=str.lower)[:200]]}
            for folder, paths in sorted(programs.items(), key=lambda item: item[0].lower())]


def day(seconds: float | None) -> str:
    if not seconds:
        return "an unknown date"
    at = datetime.fromtimestamp(seconds)
    return f"{at.day} {at.strftime('%b %Y')}"


def moment(seconds: float | None) -> str:
    if not seconds:
        return ""
    at = datetime.fromtimestamp(seconds)
    return at.strftime("%H:%M") if at.date() == datetime.now().date() else f"{at.day} {at.strftime('%b %Y, %H:%M')}"


def details(outcome: Any, roots: tuple[str, ...]) -> str:
    """One file, as a person would describe it: where it is, what it is, whether its contents were read and why it matched."""
    from syami.interface.render import content_words

    result, file = outcome.result, outcome.result.document
    if file is None:
        return "Syami no longer has this file."
    kind = (file.extension or "").lstrip(".").upper()
    lines = [safe_text(file.filename), f"In {safe_text(folder_label(file.path, roots))}.",
             f"{kind + ' file' if kind else 'File'}, {human_size(file.size)}, modified {day(file.modified_at)}" + (f", created {day(file.created_at)}." if file.created_at else "."),
             "Syami has read its contents." if file.content_state == "content_indexed" and not file.content_state_reason else
             f"Contents: {content_words(file.content_state, file.content_state_reason)}."]
    if result.evidence:
        lines.append("Why it matched: " + safe_text("; ".join(item.description for item in result.evidence)) + ".")
    if result.passages:
        lines.append(f"“{safe_text(' '.join(result.passages[0].text.split())[:400])}”")
    if not outcome.exists:
        lines.append("It is no longer in that place: it was moved or deleted since Syami last looked.")
    return "\n".join(lines)


def cleanup(outcome: Any) -> str:
    found = [s for s in outcome.sections if s.result_set is not None]
    if not found:
        return f"Nothing stands out in {safe_text(outcome.where)}: " + ", ".join(f"no {s.title}" for s in outcome.sections) + "."
    title = {"extra copies of duplicate files": ("extra copy of another file", "extra copies of other files")}
    said = []
    for section in found:
        one, many = title.get(section.title, (section.title.replace("files", "file", 1), section.title))
        said.append(f"- {section.count:,} {one if section.count == 1 else many}, {human_size(section.total)}")
    return f"This could free space in {safe_text(outcome.where)}:\n" + "\n".join(said)


def _limit(constraint: Any) -> str:
    """One limit of a search as a person says it: "PDFs", "larger than 100 MB", "modified 14 Dec 2026 to 20 Dec 2026"."""
    from syami.application.session.titles import kind_words
    from syami.domain.query_plan import DateRange, Field, SizeBound

    value, words = constraint.value, constraint.evidence.span.text
    if constraint.field is Field.TYPE:
        return kind_words(value)
    if isinstance(value, SizeBound):
        return "empty files" if value.op == "<" and value.bytes <= 1 else f"{'larger' if value.op == '>' else 'smaller'} than {human_size(value.bytes).replace('.0 ', ' ')}"
    if isinstance(value, DateRange):
        first, last = (f"{d.day} {d:%b %Y}" for d in (value.start, value.end))
        when = f"before {last}" if value.start.year <= 1601 else first if first == last else f"{first} to {last}"
        return f"{constraint.field.value} {when}"
    return words


def limits(plan: Any) -> list[dict[str, str]]:
    """What a search was limited to, and the same words without each limit: "" when nothing would be left to look for."""
    made, about = [], bool(plan.topic.lexical_text or plan.quoted_phrases or plan.identity_probes)
    for constraint in plan.constraints:
        span = constraint.evidence.span
        others = any(c.evidence.span != span for c in plan.constraints)
        if constraint.value is None or not (about or others):
            continue
        rest = " ".join((plan.normalised[:span.start] + " " + plan.normalised[span.end:]).split())
        if not any(chip["said"] == span.text for chip in made):
            made.append({"text": safe_text(_limit(constraint)), "said": safe_text(span.text), "rest": re.sub(r"(?:\s+(?:and|from|in|of|with|the|modified|created))+$", "", rest, flags=re.I)})
    return made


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
        "nothing": "" if match_count(response) else nothing(result_set),
        "broader": bool(response.broader_search_available), "chips": limits(response.plan) if not asking else [],
        "order": (response.sort_basis or "").split("_") if result_set.kind == "complete" else [],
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


def _short(text: str, operations: Iterable[Any], to: str | None = None) -> str:
    """The plan's description with each folder by its name; the operations below it show every path in full."""
    paths = {path for op in operations for path in (op.source, op.destination) if path}
    folders: set[str] = paths | ({to} if to else set()) | {os.path.dirname(path) for path in paths}
    for folder in sorted(folders, key=len, reverse=True):
        text = text.replace(folder, os.path.basename(folder.rstrip("\\/")) or folder)
    return text


# The command line refers to a list by its number (R1); here the list is a tab, and the number says nothing.
_HANDLE = re.compile(r" \(complete list R\d+(?:(; )|\))")


def preview(outcome: Any) -> dict[str, Any]:
    """Every operation of the plan with its exact source and destination, and everything that limits it."""
    made = outcome.preview
    plan = made.plan
    kind = plan.selection.handle_kind if plan.selection is not None else None
    return {
        "token": made.token, "title": safe_text(_short(plan.description, plan.operations, outcome.pending.spec.destination)), "task": plan.task_type.value,
        "approvable": made.approvable, "stale": safe_text(outcome.stale_reason or ""),
        "read_as": safe_text(_HANDLE.sub(lambda m: " (" if m[1] else "", outcome.read_as or "")), "default_note": safe_text(outcome.default_note or ""),
        "programs": programs_left_out(outcome.in_programs), "with_programs": safe_text(outcome.with_programs),
        "left_in": left_in_programs(outcome.left_in_programs),
        "operations": [{**_operation(op.kind, op.source, op.destination), **({"folder": True} if op.is_dir and op.source else {})} for op in plan.operations],
        "to": _goes_to(outcome.pending.spec),
        "size": human_size(plan.total_bytes), "picked": kind == "ranked",
        "warnings": [{"text": safe_text(i.message), "path": safe_text(i.path or "")} for i in made.warnings],
        "blocking": [{"text": safe_text(i.message), "path": safe_text(i.path or "")} for i in made.blocking if i.code != "all_left_out"],
        "none": [i.code for i in made.blocking] == ["all_left_out"],  # nothing is ticked: not a fault
        "stuck": list(dict.fromkeys(i.item for i in made.blocking if i.item)) if all(i.item for i in made.blocking) else [],
        "without": list(outcome.pending.spec.without),
        "undo_note": safe_text(made.undo_note)}


def plan_place(folder: str, roots: Iterable[str]) -> str:
    """A folder as a plan names it: "Study / Physics" inside the workspace, its full path elsewhere."""
    listed = [root.rstrip("\\/") for root in roots]
    for root in sorted(listed, key=len, reverse=True):
        if os.path.normcase(folder.rstrip("\\/")) == os.path.normcase(root):
            return safe_text(os.path.basename(root) or root)
        if os.path.normcase(folder).startswith(os.path.normcase(root) + os.sep):
            inside = folder[len(root) + 1:].rstrip("\\/").replace(os.sep, " / ")
            return safe_text(f"{os.path.basename(root)} / {inside}" if len(listed) > 1 else inside)
    return safe_text(folder)


def plan_ends(made: Any, roots: Iterable[str], most: int) -> list[dict[str, Any]]:
    """Each file of a plan (/plan) with where it is now and what becomes of it, in the order of the plan's files."""
    roots, moves, copies, items = tuple(roots), {}, {}, made.selection.items if made.selection is not None else ()
    for op in made.operations:
        if op.source and not op.is_dir:
            (copies if op.kind is OperationKind.COPY else moves)[op.source] = op

    def to(op: Any) -> str:
        folder, name = os.path.split(op.destination)
        was, called = os.path.split(op.source)
        parts = [plan_place(folder, roots)] if os.path.normcase(folder) != os.path.normcase(was) or op.kind is OperationKind.COPY else []
        return " / ".join([*parts, *([safe_text(name)] if name != called else [])])
    out = []
    for item in items:
        path = os.path.abspath(item.path)
        own, copy_ = moves.get(path), copies.get(path)
        if own is None and copy_ is None:
            continue
        end = "→ Recycle Bin" if own is not None and own.kind is OperationKind.RECYCLE else \
            f"→ {to(own)}, and a copy in {to(copy_)}" if own is not None and copy_ is not None else f"copy → {to(copy_)}" if own is None else f"→ {to(own)}"
        out.append({"id": item.document_id, "name": safe_text(os.path.basename(path)), "folder": plan_place(os.path.dirname(path), roots), "end": end})
        if len(out) >= most:
            break
    return out


def _goes_to(spec: Any) -> dict[str, Any] | None:
    """The folder files are moved or copied to. A new one can still be given another name on the plan."""
    if spec.task_type not in (TaskType.MOVE, TaskType.COPY) or not spec.destination:
        return None
    return {"path": safe_text(spec.destination), "name": safe_text(os.path.basename(spec.destination) or spec.destination), "new": not os.path.isdir(spec.destination)}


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
    """Changes, newest first. An undo that went through is not one of its own: the change it took back says "Undone"."""
    entries = list(entries)
    undone = {e.task_id for e in entries if e.state is TaskState.UNDONE}
    entries = [e for e in entries if not (e.undo_of in undone and e.state is TaskState.DONE)]
    return [{"task": e.task_id, "text": safe_text(e.description), "at": e.created_at,
             "state": _TASK_STATE.get(e.state, e.state.value), "done": e.done, "total": e.operations,
             "undo": e.task_type.value not in ("undo", "finish") and e.done > 0
             and e.state not in (TaskState.UNDONE, TaskState.RUNNING),
             "finish": e.state is TaskState.NEEDS_ATTENTION} for e in entries]
