"""The "/" list: every command with a few words on what it does, and what to write next. One table for the window's chat and the
command line. Pure, but for the names of the workspace's folders."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import os
import re
import time
from typing import Any

from syami.application.tasks.syntax import Places

FILES, FOLDER, KEY = "which files", "which folder", "by what"


@dataclass(frozen=True)
class Command:
    name: str
    does: str
    group: str
    form: tuple[str, ...] = ()  # words and, with a leading "?", what the user fills in: ("Move", "?which files", "to", "?which folder")
    said: str = ""  # the same thing as a sentence; "" for what is only a command
    hint: str = ""  # for what comes first; examples between ** and **
    everyday: bool = True  # in the chat's list before a letter is typed
    chat: bool = True
    bare: bool = False  # also a command with nothing after it


_CHANGE, _FIND, _SYAMI = "Change files", "Find", "Syami"
_OWN_WORDS = "Say which ones in your own words, for example **all Java files** or **these**."
COMMANDS: tuple[Command, ...] = (
    Command("plan", "Choose files and what to do, step by step", _CHANGE),
    Command("move", "Move files to a folder", _CHANGE, ("Move", f"?{FILES}", "to", f"?{FOLDER}"), "move", _OWN_WORDS),
    Command("copy", "Copy files to a folder", _CHANGE, ("Copy", f"?{FILES}", "to", f"?{FOLDER}"), "copy", _OWN_WORDS),
    Command("rename", "Give a file or folder a new name", _CHANGE, ("Rename", "?which one", "to", "?new name"), "rename", "Its name as it is now, for example **notes.txt**."),
    Command("delete", "Send files to the Recycle Bin", _CHANGE, ("Delete", f"?{FILES}"), "delete", _OWN_WORDS),
    Command("sort", "Sort a folder by type, date or size", _CHANGE, ("Sort", f"?{FOLDER}", "by", f"?{KEY}"), "sort"),
    Command("duplicates", "Find files you have twice", _CHANGE, ("Find duplicates in", f"?{FOLDER}"), "find duplicates", "Leave it empty for the whole workspace.", bare=True),
    Command("mkdir", "Make a new folder", _CHANGE, ("Make a folder called", "?its name"), "create folder", everyday=False),
    Command("cleanup", "Large, old and identical files", _CHANGE, ("Clean up", f"?{FOLDER}"), "clean up", "Leave it empty for the whole workspace.", everyday=False, bare=True),
    Command("list", "Every file of a kind, not only the best", _FIND, ("List", f"?{FILES}"), hint="A type, folder, date or size, for example **PDFs from 2024**."),
    Command("photos", "Find pictures by what they show", _FIND, ("Photos of", "?what they show"), hint="For example **mountains and snow**."),
    Command("search", "Search; with “all”, in every workspace", _FIND, ("Search", "?what you remember"), hint="For example **all tax papers**.", everyday=False),
    Command("broader", "The last search again, less strict", _FIND, everyday=False),
    Command("undo", "Take back the last change in this workspace", _SYAMI, said="undo"),
    Command("history", "The changes of the last 30 days", _SYAMI),
    Command("leave-out", "Folders or files Syami should ignore", _SYAMI, ("Leave out", "?which folder or files"), hint="A folder, or an ending such as ***.iso**. Leave it empty to see the list.", bare=True),
    Command("scan", "Look for new files now", _SYAMI),
    Command("help", "What you can ask Syami", _SYAMI, everyday=False),
    Command("status", "What is ready, and what Syami is doing", _SYAMI, everyday=False),
    Command("folders", "The folders of this workspace", _SYAMI, everyday=False),
    Command("workspaces", "Your workspaces", _SYAMI, everyday=False),
    Command("pause", "Stop reading files for now", _SYAMI, everyday=False),
    Command("resume", "Go on reading files", _SYAMI, everyday=False),
    Command("memory", "What Syami remembers about how you like it", _SYAMI, everyday=False),
    Command("models", "What search can use", _SYAMI, everyday=False),
    Command("llm", "The optional language model", _SYAMI, everyday=False),
    Command("mascot", "Show or hide Syami", _SYAMI, everyday=False, chat=False),
    Command("clear", "Clear the screen", _SYAMI, everyday=False, chat=False),
    Command("quit", "Leave Syami", _SYAMI, everyday=False, chat=False))
_NAMED = {c.name: c for c in COMMANDS}
_KEYS = (("type", "pictures, documents, code"), ("extension", "pdf, docx, java"), ("year", "2024, 2025"), ("month", "2025-01, 2025-02"), ("size", "small to very large"))
PICKS = 4


def rest_of(text: str) -> str:
    """What Tab adds to the first word of a sentence: "ve " after "mo". "" when no change, or more than one, begins like that."""
    if len(text) < 2 or not text.isalpha():
        return ""
    fits = [c.said for c in COMMANDS if c.said.isalpha() and c.said.startswith(text.lower()) and c.said != text.lower()]
    return fits[0][len(text):] + (" " if fits[0] != "undo" else "") if len(fits) == 1 else ""


def spoken(text: str) -> str:
    """"/move all Java files to Archive" as the sentence it stands for, so both are read the same way. Else `text`."""
    match = re.match(r"^/(?P<name>[a-z-]+)\s+(?P<rest>\S.*)$", text.strip(), re.S | re.I)
    command = _NAMED.get(match["name"].lower()) if match else None
    if match is not None and command is not None and command.name == "leave-out":
        return f"/exclusions add {match['rest'].strip()}"
    if match is None or command is None or not command.said:
        return text
    return f"{command.said} {'in ' if command.name == 'duplicates' and not re.match(r'(?:in|from|inside)\s', match['rest'], re.I) else ''}{match['rest'].strip()}"


def suggest(text: str, folders: Sequence[tuple[str, str]], chat: bool = True) -> dict[str, Any] | None:
    """What to show for a line that begins with "/": the commands (`rows`), or the sentence to complete (`form`) with the
    folders or words to choose from (`picks`). None when there is nothing to say. `folders`: (name, full path)."""
    if not text.startswith("/") or "\n" in text:
        return None
    name, space, rest = text[1:].partition(" ")
    if not space:
        fits = [c for c in COMMANDS if (c.chat or not chat) and c.name.startswith(name.lower()) and (name or c.everyday or not chat)]
        return {"rows": [{"name": c.name, "does": c.does, "group": c.group if not name else "", "hit": len(name), "insert": f"/{c.name}{' ' if c.form else ''}"}
                         for c in fits]} if fits else None
    command = _NAMED.get(name.lower())
    if command is None or not command.form or not (command.chat or not chat):
        return None
    slots = [part[1:] for part in command.form if part.startswith("?")]
    joiner = command.form[2] if len(slots) == 2 else ""
    cut = None
    if joiner:  # the last one: "notes to self.txt to Archive"
        cut = next(reversed(list(re.finditer(rf"\s+{'(?:to|into)' if joiner == 'to' else joiner}(?:\s+|$)", rest, re.I))), None)
        if cut is not None and not rest[:cut.start()].strip():
            cut = None
    now = 0 if cut is None else 1
    first, typed = (rest.strip(), rest) if cut is None else (rest[:cut.start()].strip(), rest[cut.end():])
    form, seen = [], -1
    for part in command.form:
        if part.startswith("?"):
            seen += 1
            form.append({"text": first if seen < now else part[1:], "state": "done" if seen < now else "now" if seen == now else "later"})
        else:
            form.append({"text": part, "state": "word"})
    asked, start = slots[now], text[:len(text) - len(typed)]
    picks, hint = [], command.hint if now == 0 else ""
    if asked == FOLDER:
        picks = [{"name": n, "where": where, "insert": f"{start}{quoted}{' by ' if command.name == 'sort' else ''}"} for n, where, quoted in _fitting(typed.strip(), folders)]
        if now:
            hint = "Pick a folder or type a name. A new name makes a new folder."
    elif asked == KEY:
        picks = [{"name": key, "where": words, "insert": start + key} for key, words in _KEYS if key.startswith(typed.strip().lower())]
    if len(picks) == 1 and picks[0]["insert"].strip().casefold() == text.strip().casefold():
        picks = []  # it is written already
    return {"form": form, "hint": hint, "picks": picks, "empty": not typed.strip(), "wait": not typed.strip() and not command.bare, "browse": asked == FOLDER,
            "start": start, "next": f"{text.rstrip()} {joiner} " if joiner and not now and typed.strip() else ""}


def _fitting(typed: str, folders: Sequence[tuple[str, str]]) -> list[tuple[str, str, str]]:
    """(name, the folder it is in, how it is written): those that begin with what is typed first, then those with it inside."""
    said = typed.strip("\"'").casefold()
    if os.path.isabs(said):
        return []
    fits = [f for f in folders if said in f[0].casefold()]
    fits.sort(key=lambda f: not f[0].casefold().startswith(said))
    names = [f[0].casefold() for f in folders]
    return [(name, f"in {os.path.basename(os.path.dirname(path)) or os.path.dirname(path)}", name if names.count(name.casefold()) == 1 else f'"{path}"')
            for name, path in fits[:PICKS]]


class Folders:
    """The folders of the workspace, as a list to choose from. Looked up again after a few seconds, not with every letter."""

    def __init__(self) -> None:
        self._for: tuple[str, ...] | None = None
        self._until = 0.0
        self._found: list[tuple[str, str]] = []

    def of(self, places: Places, skip: Any = None) -> list[tuple[str, str]]:
        """`skip()`: the rules on what is left out, read only when the folders are looked up."""
        if self._for != places.roots or time.monotonic() > self._until:
            policy = skip() if skip is not None else None
            self._found = _walk(places.roots, (lambda path: policy.should_exclude(path, is_directory=True)) if policy is not None else None)
            self._for, self._until = places.roots, time.monotonic() + 5
        return self._found


def _walk(roots: Sequence[str], skip: Any = None, depth: int = 3, most: int = 1500) -> list[tuple[str, str]]:
    """Folders nearest to the top first; no more than a moment's work, however large the workspace is."""
    found: list[tuple[str, str]] = []
    level, end = list(roots), time.monotonic() + 0.3
    for _ in range(depth):
        below = []
        for folder in level:
            if len(found) >= most or time.monotonic() > end:
                return found
            try:
                entries = sorted((e for e in os.scandir(folder) if e.is_dir(follow_symlinks=False) and not e.is_junction()), key=lambda e: e.name.casefold())
            except OSError:
                continue
            for entry in entries:
                if entry.name.startswith((".", "$", "__")) or skip is not None and skip(entry.path):
                    continue
                found.append((entry.name, entry.path))
                below.append(entry.path)
        level = below
    return found
