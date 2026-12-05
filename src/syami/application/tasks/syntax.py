"""Task syntax (M4; ASSISTANT_TASKS_MODELS §4, §7.3). One deterministic parser for both forms:

Structured (slash commands; the exact form fixed here):
    /mkdir <path> [<path> ...]                    create folder(s)
    /copy <items> to <folder>                     copy
    /move <items> to <folder>                     move (another drive: copy, verify, then recycle the original)
    /rename <item> to <new name>                  rename one file or folder
    /recycle <items>        (alias /delete)       send to the Recycle Bin
    /undo [<task number>]                         undo the latest (or a given) task
    /finish <task number>                         finish an interrupted move to another drive
    /history [clear]                              recent tasks; clear removes the history

Plain language on the fast path, with the same parts: "move 1-3 to D:\\Archive", "copy R2.4 to Desktop",
"delete the second one", "rename 3 to notes-2024.pdf", "create a folder D:\\Projects\\Thesis",
"create folders Maths, Physics and Chemistry in D:\\College", "move the first three from R1 to Documents".

<items> are result references (application/session/references.py) or full paths (quoted when they contain
spaces). <folder> is a full path, a quoted path, or a known folder (Desktop, Documents, Downloads,
Pictures, Music, Videos), optionally followed by a subfolder ("Documents\\Archive").

The parser never executes, approves or guesses: a request it cannot read exactly gets an explanation with
the form to use.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
import re

from syami.application.session.references import SelectionPhrase, parse_selection
from syami.domain.tasks import TaskType

_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+syami[,!]?\s+|syami[,!]?\s+)?"
                     r"(?:please\s+|pls\s+|kindly\s+|can you\s+|could you\s+|would you\s+|will you\s+|just\s+)*", re.I)
_VERBS = {"move": TaskType.MOVE, "copy": TaskType.COPY, "rename": TaskType.RENAME, "delete": TaskType.RECYCLE,
          "remove": TaskType.RECYCLE, "recycle": TaskType.RECYCLE, "trash": TaskType.RECYCLE,
          "erase": TaskType.RECYCLE, "bin": TaskType.RECYCLE}
_CREATE = re.compile(r"^(?:create|make|mkdir|new)\s+(?:an?\s+|new\s+|the\s+)*(?:(?P<plural>folders|directories)|folder|directory)?"
                     r"\s*(?:called|named)?\s*(?P<rest>.*)$", re.I)
_DEST = re.compile(r"\s+(?:to|into|in|inside|under)\s+(?P<dest>\"[^\"]+\"|'[^']+'|[A-Za-z]:[\\/].*|\\\\.*|~[\\/].*|"
                   r"(?:my\s+|the\s+)?(?:desktop|documents|downloads|pictures|music|videos)(?:\s+folder)?(?:[\\/].*)?)\s*$", re.I)
_RENAME_TO = re.compile(r"\s+(?:to|as)\s+(?P<name>\"[^\"]+\"|'[^']+'|\S.*?)\s*$", re.I)
_QUOTED = re.compile(r"\"([^\"]+)\"|'([^']+)'")
_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\|~[\\/])")
_FROM_RESULTS = re.compile(r"\bfrom\s+(?:the\s+|my\s+|these\s+|this\s+)?(?:results?|list|search(?:es)?)\b", re.I)
_RECYCLE_TAIL = re.compile(r"\s+(?:to|into|in)\s+(?:the\s+)?(?:recycle\s*bin|trash|bin)\s*$", re.I)
_UNDO = re.compile(r"^undo(?:\s+(?:task\s+|#)?(?P<id>\d+)|\s+(?:that|it|this|the\s+last\s+(?:task|one|change|thing)|last|"
                   r"what you (?:just )?did))?[\s.!]*$", re.I)
KNOWN = ("desktop", "documents", "downloads", "pictures", "music", "videos")


@dataclass(frozen=True)
class ParsedTask:
    task_type: TaskType
    reference: SelectionPhrase | None = None  # result references
    paths: tuple[str, ...] = ()  # explicit full paths
    destination: str | None = None  # folder (copy/move), new name (rename)
    new_paths: tuple[str, ...] = ()  # create folder
    task_number: int | None = None  # undo / finish


@dataclass(frozen=True)
class TaskParseError:
    message: str


USAGE = {
    TaskType.MOVE: "move <items> to <folder>, e.g. move 1-3 to D:\\Archive",
    TaskType.COPY: "copy <items> to <folder>, e.g. copy R2.4 to Desktop",
    TaskType.RENAME: "rename <item> to <new name>, e.g. rename 3 to notes-2024.pdf",
    TaskType.RECYCLE: "delete <items>, e.g. delete 2 (it goes to the Recycle Bin)",
    TaskType.CREATE_FOLDER: "create folder <full path>, e.g. create folder D:\\Projects\\Thesis",
}


def _unquote(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return text


def resolve_known(path: str) -> str | None:
    """A full path for a destination: absolute paths as given, known folders through Windows."""
    text = _unquote(path).strip()
    text = re.sub(r"^(?:my|the)\s+", "", text, flags=re.I)
    text = re.sub(r"\s+folder(?=$|[\\/])", "", text, flags=re.I)
    if text.startswith("~"):
        text = os.path.expanduser(text)
    if os.path.isabs(text) and re.match(r"^(?:[A-Za-z]:[\\/]|\\\\)", text):
        return os.path.normpath(text)
    head = re.split(r"[\\/]", text, maxsplit=1)[0]
    tail = text[len(head):]
    if head.lower() in KNOWN:
        from syami.infrastructure.filesystem.known_folders import common_locations

        for location in common_locations():
            if location.label.lower() == head.lower():
                return os.path.normpath(location.path + tail)
    return None


def _items(text: str) -> tuple[SelectionPhrase | None, tuple[str, ...]] | TaskParseError:
    text = text.strip()
    quoted = [a or b for a, b in _QUOTED.findall(text)]
    if quoted:
        if _QUOTED.sub(" ", text).replace(",", " ").replace(" and ", " ").strip():
            return TaskParseError("Mix of paths and other words; put each full path in quotes, or use result numbers.")
        return None, tuple(os.path.normpath(os.path.expanduser(q)) for q in quoted)
    if _ABSOLUTE.match(text):
        return None, (os.path.normpath(os.path.expanduser(text)),)
    phrase = parse_selection(text)
    if phrase is None:
        return TaskParseError(f"I couldn't tell which files \"{text}\" means. Use result numbers (2, 1-3, R2.4) "
                              "or full paths in quotes.")
    return phrase, ()


def parse_task(text: str) -> ParsedTask | TaskParseError | None:
    """The task in `text`, an explanation of what is missing, or None when `text` is not a task."""
    body = _POLITE.sub("", text.strip()).strip().rstrip(".!? ")
    if not body:
        return None
    if match := _UNDO.match(body):
        return ParsedTask(TaskType.UNDO, task_number=int(match.group("id")) if match.group("id") else None)
    if match := re.match(r"^finish(?:\s+(?:task\s+|#)?(\d+))?$", body, re.I):
        return ParsedTask(TaskType.FINISH, task_number=int(match.group(1)) if match.group(1) else None)
    if (match := _CREATE.match(body)) and (match.group("plural") or re.search(r"\bfolder|director", body, re.I)
                                           or body.lower().startswith("mkdir")):
        return _parse_create(match.group("rest").strip(), bool(match.group("plural")))
    verb_match = re.match(r"^(?:send\s+)?(\w+)\s+(.*)$", body, re.I | re.S)
    if verb_match is None:
        return None
    verb, rest = verb_match.group(1).lower(), verb_match.group(2).strip()
    if body.lower().startswith("send ") and _RECYCLE_TAIL.search(body):
        verb = "recycle"
        rest = body[5:]
    task_type = _VERBS.get(verb)
    if task_type is None:
        return None
    if task_type is TaskType.RECYCLE:
        rest = _RECYCLE_TAIL.sub("", rest)
        if _FROM_RESULTS.search(rest):
            return TaskParseError("Do you want to send those files to the Recycle Bin, or only leave them out of the "
                                  "results? To recycle: delete 3 (Syami shows a preview first). To leave out of the "
                                  "results: exclude 3.")
        items = _items(rest)
        if isinstance(items, TaskParseError):
            return TaskParseError(f"{items.message} Form: {USAGE[task_type]}.")
        return ParsedTask(task_type, items[0], items[1])
    if task_type is TaskType.RENAME:
        match = _RENAME_TO.search(rest)
        if match is None:
            return TaskParseError(f"Say the new name. Form: {USAGE[task_type]}.")
        items = _items(rest[:match.start()])
        if isinstance(items, TaskParseError):
            return TaskParseError(f"{items.message} Form: {USAGE[task_type]}.")
        return ParsedTask(task_type, items[0], items[1], _unquote(match.group("name")))
    match = _DEST.search(" " + rest)
    if match is None:
        return TaskParseError(f"Say where to, as a full path or a known folder. Form: {USAGE[task_type]}.")
    destination = resolve_known(match.group("dest"))
    if destination is None:
        return TaskParseError(f"I couldn't find the folder \"{_unquote(match.group('dest'))}\". Use a full path, "
                              "e.g. D:\\Archive.")
    items = _items((" " + rest)[:match.start()])
    if isinstance(items, TaskParseError):
        return TaskParseError(f"{items.message} Form: {USAGE[task_type]}.")
    return ParsedTask(task_type, items[0], items[1], destination)


def _parse_create(rest: str, plural: bool) -> ParsedTask | TaskParseError:
    if not rest:
        return TaskParseError(f"Name the folder. Form: {USAGE[TaskType.CREATE_FOLDER]}.")
    quoted = [a or b for a, b in _QUOTED.findall(rest)]
    if quoted and not _QUOTED.sub(" ", rest).strip() and all(_ABSOLUTE.match(q) for q in quoted):
        return ParsedTask(TaskType.CREATE_FOLDER, new_paths=tuple(os.path.normpath(os.path.expanduser(q)) for q in quoted))
    if _ABSOLUTE.match(rest) and not re.search(r"\s(?:in|inside|under)\s", rest, re.I):
        return ParsedTask(TaskType.CREATE_FOLDER, new_paths=(os.path.normpath(os.path.expanduser(_unquote(rest))),))
    match = re.match(r"^(?P<names>.+?)\s+(?:in|inside|under|at)\s+(?P<parent>.+)$", rest, re.I)
    if match is None:
        return TaskParseError("Where should the folder go? Give its full path (create folder D:\\Projects\\Thesis) or "
                              "a parent folder (create folder Thesis in D:\\Projects).")
    parent = resolve_known(match.group("parent"))
    if parent is None:
        return TaskParseError(f"I couldn't find the folder \"{_unquote(match.group('parent'))}\". Use a full path.")
    names = [n.strip() for n in re.split(r",|\band\b", _unquote(match.group("names"))) if n.strip()]
    names = [_unquote(n) for n in names]
    if not names:
        return TaskParseError(f"Name the folder. Form: {USAGE[TaskType.CREATE_FOLDER]}.")
    return ParsedTask(TaskType.CREATE_FOLDER, new_paths=tuple(os.path.join(parent, n) for n in names))


SLASH_TASKS = {"mkdir": "create folder", "copy": "copy", "move": "move", "rename": "rename", "recycle": "recycle",
               "delete": "recycle", "undo": "undo", "finish": "finish"}


def from_slash(command: str, args: tuple[str, ...], raw: str) -> ParsedTask | TaskParseError | None:
    """`/move ...` and friends: the same parser, on the words after the command (quotes preserved)."""
    verb = SLASH_TASKS.get(command)
    if verb is None:
        return None
    rest = raw.strip()[1:].split(None, 1)
    tail = rest[1] if len(rest) > 1 else ""
    if command == "mkdir":
        return parse_task(f"create folder {tail}") if tail else TaskParseError(f"Form: {USAGE[TaskType.CREATE_FOLDER]}.")
    return parse_task(f"{verb} {tail}".strip())
