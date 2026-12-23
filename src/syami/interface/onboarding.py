"""Onboarding and the interactive workspace menus (D-094).

- **First run** (no workspace yet): choose what to index (specific folders through the Windows folder
  window, common locations, or the whole user folder), leave out any files or folders inside it (asked, "No"
  first), name it, see exactly what is included and left out, and confirm. Nothing is read before the
  confirmation, and what is left out is saved together with the workspace. Syami suggests nothing to leave out.
- **No broad default** (D-121): Enter alone never chooses the whole user folder. The first question
  starts on specific folders, the folder window opens in Documents, common locations have no numbers
  filled in, an empty choice asks again, and a choice that covers the whole user folder (or a whole
  drive) is flagged and its confirmation starts on "No".
- **`/workspaces`** with no arguments: an arrow-key menu to switch, inspect, add folders, remove or
  create. Every action goes through the same commands as typing them (`/workspaces use <name>`, ...).
- **`/folders add`** with no path opens the folder window; **`/exclusions add`** asks whether a new
  exclusion applies everywhere or only to the active workspace.

All input goes through `Prompts`, so tests drive these flows with scripted answers. Ctrl+C or the end
of input at any step leaves without changing anything.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
import os

from rich.console import Console
from rich.text import Text

from syami.infrastructure.filesystem.known_folders import common_locations, other_fixed_drives, user_folder
from syami.interface.folder_picker import PickerUnavailable, pick_file, pick_folder

Options = Sequence[tuple[str, str]]


@dataclass
class Prompts:
    choose: Callable[[str, Options, str | None], str]  # message, (value, label) options, default -> value
    ask: Callable[[str, str], str]  # message, default -> text
    pick: Callable[[], str | None]  # the folder window; None if cancelled; may raise PickerUnavailable
    # An explicit yes or no, typed: "yes" or "no" (D-129). Never answered by Enter alone, so a key pressed for the
    # question before cannot answer it. None: built from `ask`.
    confirm: Callable[[str], str] | None = None
    # The window for something to leave out: "folder" or "file", and the folder it opens in. None: typed paths.
    pick_left_out: Callable[[str, str], str | None] | None = None


YES_WORDS, NO_WORDS = ("yes", "y"), ("no", "n")


def confirm(prompts: Prompts, question: str) -> str:
    """"yes" or "no", typed by the user; anything else (Enter included) asks again."""
    if prompts.confirm is not None:
        return prompts.confirm(question)
    message = f"{question} Type yes or no:"
    while True:
        answer = prompts.ask(message, "").strip().lower()
        if answer in YES_WORDS:
            return "yes"
        if answer in NO_WORDS:
            return "no"
        message = "Please type yes or no:"


def terminal_prompts() -> Prompts:
    """Arrow-key choices and text prompts (prompt_toolkit), and the Windows folder window."""
    from prompt_toolkit import prompt
    from prompt_toolkit.shortcuts import choice

    def choose(message: str, options: Options, default: str | None = None) -> str:
        return choice(message=message, options=list(options), default=default)

    def ask(message: str, default: str = "") -> str:
        return prompt(message + " ", default=default)

    def pick_left_out(kind: str, start: str) -> str | None:
        return (pick_folder if kind == "folder" else pick_file)(f"Choose a {kind} to leave out", start)

    return Prompts(choose, ask, lambda: pick_folder(initial=picker_start()),  # confirm: typed, from ask
                   pick_left_out=pick_left_out)


def picker_start() -> str | None:
    """Where the folder window opens: Documents, not the user folder (Enter in the window chooses the folder it
    shows, D-121). None: the window's own default."""
    return next((location.path for location in common_locations() if location.label == "Documents"), None)


def _whole(root: str) -> str | None:
    """What a chosen folder covers entirely, if that is the whole user folder or a whole drive (D-121)."""
    from syami.application.folders import folder_key
    from syami.application.workspaces import inside

    key = folder_key(root)
    if os.path.splitdrive(key)[1] in ("", "\\", "/"):
        return "a whole drive"
    profile = user_folder()
    return "your whole user folder" if profile is not None and inside(folder_key(profile), key) else None


def _say(console: Console, text: str, style: str = "") -> None:
    console.print(Text(text, style))


def _choose_folders(console: Console, coordinator, prompts: Prompts) -> list[str]:
    """Folders through the Windows folder window, one at a time (a typed path if no window can open)."""
    chosen: list[str] = []
    window = True
    while True:
        path: str | None
        if window:
            try:
                _say(console, "Opening the folder window…", "muted")
                path = prompts.pick()
            except PickerUnavailable:
                window = False
                _say(console, "The folder window can't open here; type or paste the path instead.", "muted")
                continue
        else:
            path = prompts.ask("Folder path (Enter when done):", "").strip().strip('"') or None
        if path:
            shown, problem = coordinator.check_folder(path)
            if problem:
                _say(console, problem, "error")
            elif shown not in chosen:
                chosen.append(shown)
                _say(console, f"  + {shown}")
        elif not window:
            return chosen
        if window:
            more = prompts.choose("Add another folder?", [("more", "Choose another folder"), ("done", "That's all")],
                                  "done" if chosen else "more")
            if more == "done":
                return chosen


def _choose_left_out(console: Console, coordinator, prompts: Prompts, roots: list[str]) -> list[str]:
    """Files and folders inside `roots` to leave out, one at a time. None unless the user asks for it."""
    if prompts.choose("Leave anything out of " + ("this folder?" if len(roots) == 1 else "these folders?"),
                      [("no", "No, include everything in " + ("it" if len(roots) == 1 else "them")),
                       ("yes", "Yes, choose files or folders to leave out")], "no") != "yes":
        return []
    from syami.application.folders import folder_key
    from syami.application.workspaces import inside

    chosen: list[str] = []
    window = prompts.pick_left_out
    while True:
        path: str | None
        if window is not None:
            kind = prompts.choose("Leave out:", [("folder", "A folder, with everything in it"), ("file", "A file"),
                                                 ("done", "That's all")], "done" if chosen else "folder")
            if kind == "done":
                return chosen
            try:
                path = window(kind, roots[0])
            except PickerUnavailable:
                window = None
                _say(console, "The window can't open here; type or paste the path instead.", "muted")
                continue
            if not path:
                continue
        else:
            path = prompts.ask("File or folder to leave out (Enter when done):", "").strip().strip('"')
            if not path:
                return chosen
        shown, problem = coordinator.check_left_out(path, roots)
        if problem:
            _say(console, problem, "error")
        elif any(inside(folder_key(shown), folder_key(kept)) for kept in chosen):
            _say(console, "That is already left out.", "muted")
        else:
            chosen = [kept for kept in chosen if not inside(folder_key(kept), folder_key(shown))] + [shown]
            _say(console, f"  - {shown}")


def _choose_common(console: Console, prompts: Prompts) -> list[str]:
    locations = common_locations()
    if not locations:
        _say(console, "I couldn't find your common folders; choose specific folders instead.", "muted")
        return []
    for number, location in enumerate(locations, 1):
        console.print(Text.assemble((f"  {number}  ", "muted"), (location.label, "bold"), (f"  {location.path}", "muted")))
    answer = prompts.ask("Which ones? Numbers separated by spaces:", "")  # none filled in (D-121)
    picked = []
    for word in answer.replace(",", " ").split():
        if word.isdigit() and 1 <= int(word) <= len(locations):
            path = locations[int(word) - 1].path
            if path not in picked:
                picked.append(path)
    return picked


def _choose_user_files(console: Console, prompts: Prompts) -> list[str]:
    profile = user_folder()
    if profile is None:
        _say(console, "I couldn't find your user folder; choose specific folders instead.", "muted")
        return []
    roots = [profile]
    drives = other_fixed_drives()
    if drives:
        answer = prompts.ask(f"Also include other drives ({', '.join(d.rstrip(chr(92)) for d in drives)})? "
                             "Type their letters, or press Enter for none:", "")
        wanted = {letter.strip(":\\ ").upper() for letter in answer.replace(",", " ").split()}
        roots += [d for d in drives if d[0].upper() in wanted]
    return roots


def create_flow(console: Console, coordinator, prompts: Prompts, first_run: bool) -> bool:
    """Choose folders, name the workspace, confirm, create. True if one was created."""
    profile = user_folder() or "your user folder"
    try:
        while True:  # until folders are chosen, or "Not now"
            kind = prompts.choose(
                "Which files should I get ready for searching?" if first_run else "What should the new workspace cover?",
                [("folders", "Specific folders: choose them in a Windows folder window"),
                 ("common", "Common locations: Documents, Downloads, Desktop, Pictures…"),
                 ("user", f"My whole user folder: everything in {profile} (the largest choice; system and app "
                          "folders always left out)"),
                 ("later", "Not now" if first_run else "Cancel")],
                "folders")  # never the whole user folder by default (D-121)
            if kind == "later":
                if first_run:
                    _say(console, "Okay. Start any time with /workspaces new <name>, or /folders add <path>.", "muted")
                return False
            roots = (_choose_user_files(console, prompts) if kind == "user" else
                     _choose_folders(console, coordinator, prompts) if kind == "folders" else
                     _choose_common(console, prompts))
            checked = []
            for root in roots:
                shown, problem = coordinator.check_folder(root)
                if problem:
                    _say(console, f"{root}: {problem}", "error")
                elif shown not in checked:
                    checked.append(shown)
            if checked:
                break
            _say(console, "No folders chosen yet. Choose again, or "
                          f"{'Not now' if first_run else 'Cancel'} to leave without changing anything.", "muted")
        left_out = _choose_left_out(console, coordinator, prompts, checked)
        default_name = {"user": "My user files", "common": "My folders"}.get(kind, "My folders")
        taken = {s.workspace.name.casefold() for s in coordinator.workspace_summaries()}
        if default_name.casefold() in taken:
            default_name = ""
        name = prompts.ask("Name this workspace:", default_name).strip()
        if not name:
            _say(console, "A workspace needs a name; nothing changed.", "muted")
            return False

        console.print()
        console.print(Text.assemble(("Workspace ", ""), (name, "bold"), (f" · {len(checked)} folder"
                                                                          f"{'s' if len(checked) != 1 else ''}", "muted")))
        for root in checked:
            _say(console, f"  {root}")
        if left_out:
            _say(console, "Left out (they stay on your disk; Syami won't read or search them):")
            for path in left_out:
                _say(console, f"  - {path}")
        _say(console, f"Syami will read the {'other ' if left_out else ''}files in these folders so you can search them. "
                      "System and app folders, "
                      "secrets and developer folders (like node_modules) are left out too. /exclusions shows the details, "
                      "and changes what is left out at any time.",
             "muted")
        broad = next((whole for whole in map(_whole, checked) if whole), None)
        if broad:
            _say(console, f"This includes {broad}: usually many thousands of files, so the first preparation takes a "
                          "long time (you can search meanwhile, and closing Syami is safe).", "warn")
        # Typed, never preselected (D-129): the Enter that answered the name cannot start indexing.
        go = confirm(prompts, "Start preparing these files for search?")
        if go != "yes":
            _say(console, "Okay, nothing changed.", "muted")
            return False
    except (KeyboardInterrupt, EOFError):
        _say(console, "Okay, nothing changed.", "muted")
        return False

    from syami.interface.render import render

    outcome = coordinator.create_workspace(name, checked, left_out)
    if getattr(outcome, "changed", None) != "created":
        render(console, outcome)
        return False
    found = _first_count(coordinator)
    if found is None:
        _say(console, f"Workspace {name} created. Looking through your folders; you can search right away.")
    else:
        _say(console, f"Workspace {name} created. Preparing {found:,} file{'s' if found != 1 else ''} for search; "
                      "you can search right away.")
    return True


def _first_count(coordinator, wait: float = 3.0) -> int | None:
    """How many files the new workspace's first look found, if it finishes within `wait` seconds (a small folder
    does); None when it is still looking (a large one)."""
    import time

    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        start = coordinator.workspace_start(restored=False)
        progress = getattr(start, "progress", None)
        if progress is not None and progress.stage not in ("not_started", "first_look", "looking", "no_folders"):
            return progress.files
        time.sleep(0.2)
    return None


def workspace_menu(console: Console, coordinator, prompts: Prompts, run: Callable[[str], None]) -> None:
    """The arrow-key `/workspaces` menu. `run` executes a typed command (route, handle, render)."""
    try:
        summaries = coordinator.workspace_summaries()
        if not summaries:
            create_flow(console, coordinator, prompts, first_run=False)
            return
        options = [(str(s.workspace.id),
                    f"{s.workspace.name}{'  (active)' if s.active else ''}  ·  {len(s.workspace.roots)} folder"
                    f"{'s' if len(s.workspace.roots) != 1 else ''}  ·  {s.documents} file{'s' if s.documents != 1 else ''}")
                   for s in summaries]
        active = next((str(s.workspace.id) for s in summaries if s.active), None)
        picked = prompts.choose("Workspaces", options + [("new", "+ New workspace"), ("close", "Close")], active)
        if picked == "close":
            return
        if picked == "new":
            create_flow(console, coordinator, prompts, first_run=False)
            return
        summary = next(s for s in summaries if str(s.workspace.id) == picked)
        name = summary.workspace.name
        action = prompts.choose(name, [("use", "Switch to it"), ("info", "Show its folders and status"),
                                       ("add", "Add a folder (Windows folder window)"), ("remove", "Remove it"),
                                       ("back", "Back")], "info" if summary.active else "use")
        if action == "back":
            return
        if action == "add":
            if not summary.active:
                run(f"/workspaces use {name}")
            folder_flow(console, coordinator, prompts, run)
            return
        if action == "remove":
            run(f"/workspaces remove {name}")
            confirm = prompts.choose(f"Remove {name}?", [("no", "No, keep it"), ("yes", "Yes, remove the workspace")], "no")
            run(confirm)
            return
        run(f"/workspaces {action} {name}")
    except (KeyboardInterrupt, EOFError):
        _say(console, "Okay, nothing changed.", "muted")


def folder_flow(console: Console, coordinator, prompts: Prompts, run: Callable[[str], None]) -> None:
    """`/folders add` without a path: choose folders in the Windows folder window."""
    try:
        for path in _choose_folders(console, coordinator, prompts):
            run(f'/folders add {path}')
    except (KeyboardInterrupt, EOFError):
        _say(console, "Okay, nothing changed.", "muted")


def exclusion_scope(coordinator, prompts: Prompts, rest: str) -> str | None:
    """`/exclusions add <pattern>`: every workspace, or only the active one? The command to run, or None."""
    active = coordinator.active_summary()
    if active is None or len(coordinator.workspace_summaries()) < 2:
        return f"/exclusions add {rest}"
    try:
        where = prompts.choose(f"Leave {rest} out of:", [("all", "Every workspace"),
                                                         ("here", f"Only {active.workspace.name}")], "all")
    except (KeyboardInterrupt, EOFError):
        return None
    return f"/exclusions add {'-w ' if where == 'here' else ''}{rest}"
