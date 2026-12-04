"""The deterministic router: the fast path and slash commands (D-061; ASSISTANT_TASKS_MODELS §2).

It recognises only what is certain: commands, answers to a pending question, references to the
latest results, a few conversational forms, and file-operation requests by their leading action
word. Everything else is a plain search. It is deliberately small (working default, §2 rule 2): it
must never grow into a second natural-language interpreter. From M2's interpreter step onwards,
`is_plain_search` decides what goes to the local LLM instead.
"""
from __future__ import annotations

import re

from syami.domain.request import Request, RequestKind, Source

COMMANDS = {
    "help": "help", "h": "help", "?": "help",
    "status": "status",
    "folders": "folders", "folder": "folders",
    "workspaces": "workspaces", "workspace": "workspaces", "ws": "workspaces",
    "search": "search", "find": "search",
    "exclude": "exclude", "exclusions": "exclude",
    "scan": "scan",
    "pause": "pause", "resume": "resume",
    "broader": "broader",
    "more": "more", "next": "more",
    "details": "details",
    "clear": "clear", "cls": "clear",
    "models": "models", "model": "models",
    "llm": "llm", "assistant": "llm",
    "quit": "quit", "exit": "quit", "q": "quit",
}

# Leading words that make a request a file operation (working default; measured for misroutes in E18).
ACTION_WORDS = {
    "move": "move", "copy": "copy", "delete": "delete", "remove": "delete", "erase": "delete",
    "recycle": "delete", "trash": "delete", "rename": "rename", "organise": "organise", "organize": "organise",
    "sort": "sort", "tidy": "clean up", "clean": "clean up", "declutter": "clean up", "undo": "undo",
    "gather": "gather", "create": "create", "make": "create", "mkdir": "create",
}
_POLITE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+syami[,!]?\s+|syami[,!]?\s+)?"
                     r"(?:please\s+|pls\s+|kindly\s+|can you\s+|could you\s+|would you\s+|will you\s+)*", re.I)
# Searching every workspace is only ever explicit (D-094): "/search all ...", or these plain forms.
_EVERY = r"(?:all|every)\s+(?:(?:my|the)\s+)?(?:workspaces?|index(?:es)?|indices)"
_SEARCH_ALL = re.compile(rf"^(?:search|find|look)\s+(?:in\s+|across\s+|through\s+)?{_EVERY}\s+(?:for\s+)?(?P<q>.+)$", re.I)
_SEARCH_ALL_SUFFIX = re.compile(rf"^(?P<q>.+?)\s+(?:in|across|from)\s+{_EVERY}[\s.?!]*$", re.I)
# Cue words: a turn with one of them is not certainly a plain search (§2 rule 2: a small fixed word
# list, measured for misroutes in E18). With the language model available, the interpreter reads it;
# without it, it is searched as typed.
_CUES = re.compile(
    r"\b(?:only|just|instead|except|without|rather|actually|meant|those|these|them|that one|the ones?|"
    r"previous|earlier|last (?:search|results?)|same|more like|first|second|third|fourth|fifth|last one|"
    r"what|why|how|who|whom|when|where|which|can you|could you|would you|will you|do you|are you|is it|"
    r"tell me|explain|help me|you)\b|\?\s*$|^(?:no|not|but|also|and)\b", re.I)
_DUPLICATES = re.compile(r"\b(?:find|show|list)\s+(?:all\s+|my\s+|the\s+)*duplicates?\b|\bduplicate files\b", re.I)
_GREETING = re.compile(r"^(?:hi|hello|hey|yo|hola|namaste|good (?:morning|afternoon|evening))\b[\s!.,]*(?:syami)?[\s!.]*$", re.I)
_THANKS = re.compile(r"^(?:thanks|thank you|thx|ty|shukriya|dhanyavaad)\b[\s!.,a-z]*$", re.I)
_ABOUT = re.compile(r"^(?:who are you|what are you|what is syami|who is syami|tell me about yourself)\b[\s?!.]*$", re.I)
_HELP = re.compile(r"^(?:help|what can you do|what do you do|how do (?:i|you) use (?:this|you|syami))\b[\s?!.]*$", re.I)
_BROADER = re.compile(r"^(?:broader|broader search|search (?:more )?broadly|widen (?:the )?search)[\s.!]*$", re.I)
_OPEN = re.compile(r"^(?:open|launch|run)\s+(?:#|no\.?\s*|number\s+)?(\d+)\s*$", re.I)
_SHOW_IN_EXPLORER = re.compile(r"^(?:show|reveal)\s+(\d+)\s+in\s+(?:file\s+)?explorer\s*$", re.I)
_DETAILS = re.compile(r"^(?:show\s+)?details?\s+(?:of\s+|for\s+)?(?:#|no\.?\s*|number\s+)?(\d+)\s*$", re.I)
_ANSWER = re.compile(r"^\s*\d+(?:\s*[, ]\s*\d+)*\s*$")
_CANCEL = re.compile(r"^(?:cancel|never ?mind|nevermind|forget it|stop)[\s.!]*$", re.I)


_YES = {"yes", "y", "yeah", "yep", "ok", "okay", "confirm", "go ahead", "do it", "haan", "han", "ha"}
_NO = {"no", "n", "nope", "cancel", "nahi", "na", "don't", "dont", "stop"}


def route(text: str, *, pending_questions: int = 0, pending_confirmation: bool = False) -> Request | None:
    """The request for one line of input, or None for an empty line. While a confirmation is pending,
    only an explicit yes approves it; anything else that is not a no is routed normally (and drops it)."""
    stripped = text.strip()
    if not stripped:
        return None
    if stripped.startswith("/"):
        name, _, rest = stripped[1:].partition(" ")
        command = COMMANDS.get(name.lower(), name.lower())
        return Request(RequestKind.COMMAND, Source.COMMAND, stripped, command=command, args=tuple(rest.split()))
    if pending_confirmation:
        word = stripped.lower().rstrip(".!")
        if word in _YES:
            return Request(RequestKind.APPROVE, Source.FAST_PATH, stripped)
        if word in _NO:
            return Request(RequestKind.REJECT, Source.FAST_PATH, stripped)
    if pending_questions and _ANSWER.match(stripped):
        numbers = tuple(int(n) for n in re.findall(r"\d+", stripped))
        return Request(RequestKind.ANSWER, Source.FAST_PATH, stripped, answers=numbers)
    if pending_questions and _CANCEL.match(stripped):
        return Request(RequestKind.CANCEL, Source.FAST_PATH, stripped)
    if stripped.lower() in ("quit", "exit"):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="quit")
    if stripped.lower().rstrip(".!") in ("more", "show more", "next", "next page", "more results"):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="more")
    if _BROADER.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="broader")
    if match := _DETAILS.match(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=("details", match.group(1)))
    if match := _OPEN.match(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=("open", match.group(1)))
    if match := _SHOW_IN_EXPLORER.match(stripped):
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, stripped, args=("explorer", match.group(1)))
    if _HELP.match(stripped):
        return Request(RequestKind.COMMAND, Source.FAST_PATH, stripped, command="help")
    if _GREETING.match(stripped) or _THANKS.match(stripped) or _ABOUT.match(stripped):
        return Request(RequestKind.CHAT, Source.FAST_PATH, stripped)
    if match := (_SEARCH_ALL.match(stripped) or _SEARCH_ALL_SUFFIX.match(stripped)):
        return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped, search_text=match.group("q").strip(),
                       everywhere=True)
    if (task := task_word(stripped)) is not None:
        return Request(RequestKind.TASK, Source.FAST_PATH, stripped, task=task)
    return Request(RequestKind.SEARCH, Source.FAST_PATH, stripped, search_text=stripped,
                   free_form=bool(_CUES.search(stripped)))


def task_word(text: str) -> str | None:
    """The file operation a request starts with ("move these to Archive" -> "move"), or None."""
    if _DUPLICATES.search(text):
        return "find duplicates"
    body = _POLITE.sub("", text.strip())
    first = re.match(r"[a-z]+", body.lower())
    if first is None:
        return None
    word = first.group(0)
    if word in ("copy", "move") and re.match(r"[a-z]+\s+of\b", body, re.I):
        return None  # "copy of my resume" is a search
    if word == "clean" and not re.match(r"clean\s*(?:up|out)?\b", body, re.I):
        return None
    if word == "make" and not re.search(r"\bfolders?\b", body, re.I):
        return None  # "make" is an action here only for folders
    if word == "create" and not re.search(r"\bfolders?\b", body, re.I):
        return None
    return ACTION_WORDS.get(word)


def is_plain_search(text: str) -> bool:
    """§2 rule 2: no command, action word, reference or conversational form."""
    request = route(text)
    return request is not None and request.kind is RequestKind.SEARCH and not request.free_form
