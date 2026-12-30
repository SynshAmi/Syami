"""`/plan` in the command line: the files, the filters and what should happen, asked one after the other. The same finding and planning
as the page in the window; at the end the usual preview is shown, and only a typed yes runs it."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import ntpath
import os
from typing import Any

from rich.console import Console
from rich.text import Text

from syami.application.tasks.syntax import usable_name
from syami.domain.tasks import Step, name_problem, steps_fit
from syami.interface.console import safe_text
from syami.interface.onboarding import Prompts
from syami.interface.render import folder_label
from syami.interface.folder_picker import PickerUnavailable

SHOWN = 12
_ACTIONS = (("move", "Move to a folder"), ("copy", "Copy to a folder"), ("rename", "Rename"), ("sort", "Sort into folders"), ("delete", "Delete (Recycle Bin)"))
_SORTS = (("type", "By type"), ("name", "By name, A to Z"), ("year", "By year"), ("size", "By size"))


@dataclass
class _Form:
    clue: str = ""
    filters: list[dict[str, Any]] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    said: list[str] = field(default_factory=list)


def plan_form(console: Console, coordinator: Any, prompts: Prompts, show: Callable[[Any], None]) -> None:
    """`show` prints the preview that ends the form. Ctrl+C at any question leaves without changing anything."""
    def say(text: str, style: str = "") -> None:
        console.print(Text(safe_text(text), style))

    try:
        active = coordinator.active_summary()
        if active is None:
            return say("Choose a folder for Syami first: /workspaces", "error")
        form, roots = _Form(), tuple(r.path for r in active.workspace.roots)
        ids = _files(form, coordinator, prompts, say, active.workspace.id, roots)
        if not ids:
            return say("Plan cancelled. Nothing was changed.", "muted")
        while True:
            step = _action(form, coordinator, prompts, say, ids, roots)
            if step is None:
                return say("Plan cancelled. Nothing was changed.", "muted")
            if step != "delete":
                form.steps.append(step)
            made = coordinator.plan_steps(ids, step if step == "delete" else form.steps)
            if not made.preview.approvable:
                say(next((i.message for i in made.preview.blocking), "There is nothing to do."), "error")
                if step != "delete":
                    form.steps.pop()
                continue
            left = () if step == "delete" else tuple(a for a, _ in _ACTIONS if steps_fit((*(s.action for s in form.steps), a)))
            if left and prompts.choose("What next?", [("review", "Review the plan"), ("more", "Add another action")], "review") == "more":
                continue
            return show(coordinator.plan_steps(ids, step if step == "delete" else form.steps, ask=True))
    except (KeyboardInterrupt, EOFError):
        say("Plan cancelled. Nothing was changed.", "muted")


def _files(form: _Form, coordinator: Any, prompts: Prompts, say: Callable[..., None], workspace: int, roots: tuple[str, ...]) -> list[int]:
    form.clue = prompts.ask("Which files is it about? (for example: java files)", "").strip()
    if not form.clue:
        return []
    while True:
        found = coordinator.plan_files(form.clue, form.filters, workspace)
        rows = [*found.sure, *found.less]
        if found.read_as:
            say(f"Showing what fits “{found.read_as}”.", "muted")
        say("Nothing found." if not rows else f"Found {_count(len(found.sure))}." if found.sure else "Nothing fits for certain. These come closest:")
        for n, one in enumerate(rows[:SHOWN], 1):
            if found.sure and n == len(found.sure) + 1:
                say("  Less certain (not included):", "muted")
            say(f"  {n}. {os.path.basename(one.path)}   {folder_label(one.path, roots)}")
        if len(rows) > SHOWN:
            say(f"  … and {len(rows) - SHOWN:,} more", "muted")
        options = [("use", f"Go on with {'this file' if len(found.sure) == 1 else f'these {len(found.sure):,} files'}")] if found.sure else []
        options += [("pick", "Choose some of them by number")] if rows else []
        options += [("filter", "Add a filter")] + ([("less", "Remove the last filter")] if form.filters else []) + [("again", "Look for something else"), ("cancel", "Cancel")]
        what = prompts.choose("Are these the files?", options, options[0][0])
        if what == "cancel":
            return []
        if what == "use":
            return [f.id for f in found.sure]
        if what == "pick":
            if picked := _numbers(prompts.ask(f"Which numbers? (1 to {len(rows)}, for example 1, 3-5)", ""), len(rows)):
                return [rows[n - 1].id for n in picked]
            say("Those are not numbers from the list.", "error")
        elif what == "less":
            form.filters.pop()
        elif what == "again":
            form.clue, form.filters = prompts.ask("Which files is it about?", "").strip() or form.clue, []
        elif added := _filter(prompts):
            form.filters.append(added)


def _filter(prompts: Prompts) -> dict[str, Any] | None:
    kind = prompts.choose("Which filter?", [("last", "Changed in the last … days"), ("older", "Not changed for … days"), ("over", "Larger than … KB"), ("under", "Smaller than … KB"),
                                            ("name", "Leave out a word in the name"), ("back", "Back")], "last")
    if kind == "back":
        return None
    if kind == "name":
        word = prompts.ask("Which word?", "").strip()
        return {"t": "name", "v": word} if word else None
    days = kind in ("last", "older")
    try:
        number = float(prompts.ask("How many days?" if days else "How many KB?", "7" if days else "100").replace(",", "."))
    except ValueError:
        return None
    return {"t": "date" if days else "size", "op": kind, "k": number, "u": "day" if days else "KB"}


def _action(form: _Form, coordinator: Any, prompts: Prompts, say: Callable[..., None], ids: list[int], roots: tuple[str, ...]) -> Step | str | None:
    """A step, "delete", or None for cancel."""
    options = [(a, label) for a, label in _ACTIONS if steps_fit((*(s.action for s in form.steps), a))]
    act = prompts.choose(f"What should happen to {'it' if len(ids) == 1 else f'the {len(ids):,} files'}{' next' if form.steps else ''}?", [*options, ("cancel", "Cancel")], options[0][0])
    if act == "cancel":
        return None
    if act == "delete":
        return "delete"
    if act == "sort":
        return Step("sort", by=prompts.choose("Sort how?", _SORTS, "type"))
    while True:
        if act == "rename":
            name = prompts.ask("New name:" if len(ids) == 1 else "One new name for all of them (they are numbered):", "").strip()
            if name and not (problem := name_problem(name)):
                return Step("rename", name)
            say(problem if name else "Type a name, or press Ctrl+C to cancel.", "error")
            continue
        folder = _folder(coordinator, prompts, say, roots)
        if folder is not None:
            return Step(act, folder)


def _folder(coordinator: Any, prompts: Prompts, say: Callable[..., None], roots: tuple[str, ...]) -> str | None:
    typed = prompts.ask("Which folder? (its name or full path; Enter opens the folder window)", "").strip().strip('"')
    if not typed:
        try:
            return prompts.pick()
        except PickerUnavailable:
            return None
    if ntpath.isabs(typed):
        return typed
    known = [path for name, path in coordinator.plan_folders() if name.casefold() == typed.casefold()] or \
            [path for _, path in coordinator.plan_folders() if any(os.path.normcase(os.path.join(r, typed)) == os.path.normcase(path) for r in roots)]
    if len(known) > 1:
        return prompts.choose(f"Which {typed}?", [(p, p) for p in known], known[0])
    if known:
        return known[0]
    if not usable_name(typed) or name_problem(typed):
        say(f"“{typed}” can’t be a folder name.", "error")
        return None
    root = roots[0] if len(roots) == 1 else prompts.choose(f"Where should the new folder {typed} be?", [(r, r) for r in roots], roots[0])
    say(f"{typed} will be a new folder.", "muted")
    return os.path.join(root, typed)


def _numbers(text: str, last: int) -> list[int]:
    out: list[int] = []
    for part in text.replace(",", " ").split():
        first, dash, end = part.partition("-")
        if not first.isdigit() or dash and not end.isdigit():
            return []
        out += range(int(first), min(int(end) if dash else int(first), last) + 1)
        if int(first) < 1 or int(first) > last or dash and int(end) > last:
            return []
    return list(dict.fromkeys(out))


def _count(n: int) -> str:
    return "1 file" if n == 1 else f"{n:,} files"
