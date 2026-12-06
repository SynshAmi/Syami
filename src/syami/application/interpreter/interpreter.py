"""The interpreter (M2 item 10; ASSISTANT_TASKS_MODELS §2–§5; D-061, D-062, D-089).

Natural language → the model's structured output → **deterministic validation** → the same `Request`
every other path produces, executed by the same services.

What the model may do, and how each field is checked:
- `search`: the search text must come from the user's words (a subset of them, so it can drop "can you
  find my", never add); otherwise the user's own text is searched. The deterministic planner plans it.
- `refine_search`: new search text built **only** from the latest search and this message, shown to
  the user (§5.4). Anything else is refused, and the user is asked to type the full search.
- `reference_action`: an item number of the latest results, checked against them (§5.2).
- `task`: recognised only. The session then reads the user's own words with the deterministic task parser
  (application/tasks/syntax.py) and shows a preview; the model never selects files, and nothing runs
  without the user's explicit yes (M4). A destination must appear in the user's words.
- `command`: read-only listings only (help, status, folders, workspaces, models, llm status).
- `chat` / `out_of_scope` / `undo`: chat may use the model's short reply (§3.4); out-of-scope replies are
  deterministic; undo becomes an undo *preview* of the latest task (approval still needed).
It can never approve, answer a pending question, cancel or select files: those kinds are not in its
schema, and validation rejects anything outside it (§3.3). If the model fails or its output is
invalid, the turn falls back to the deterministic path (a plain search).
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import json
import logging
from pathlib import Path
import re
from typing import Any

from syami.domain.request import Request, RequestKind, Source

logger = logging.getLogger(__name__)

PROMPTS = Path(__file__).with_name("prompts")
PROMPT_VERSION = "interpreter-v1.4"  # v1.4: recycling on NTFS fixed drives (E19, D-106); v1.3: capability facts for M6–M8 (organising, OCR, visual search); v1.2: task references (M5, D-101)
MAX_REPLY = 400
READ_ONLY_COMMANDS = {"help": (), "status": (), "folders": (), "workspaces": ("list",), "models": ("list",),
                      "llm": ("status",)}
TASKS = {"create_folder": "create", "copy": "copy", "move": "move", "rename": "rename", "recycle": "delete",
         "gather": "gather", "sort": "sort", "find_duplicates": "find duplicates", "cleanup": "clean up"}
# Words a search or refinement may add although the user did not type them (joining words only).
_JOINING = {"a", "an", "and", "or", "the", "of", "in", "on", "from", "about", "with", "for", "to", "by", "not",
            "files", "file"}
_WORD = re.compile(r"[\w][\w.'+-]*", re.UNICODE)


class InterpretationError(ValueError):
    """The model's output is not a valid request; the turn falls back to the deterministic path."""


@dataclass(frozen=True)
class SessionContext:
    """The compact session summary the model sees (§3.5): no file contents, no transcript."""
    latest_handle: str | None = None
    latest_search: str | None = None
    latest_count: int = 0
    workspace: str | None = None

    def describe(self) -> str:
        latest = (f'R{self.latest_handle.lstrip("R")} "{self.latest_search}" ({self.latest_count} results)'
                  if self.latest_handle and self.latest_search is not None else "none")
        return f"Latest search: {latest}. Active workspace: {self.workspace or 'none'}."


@dataclass(frozen=True)
class Interpretation:
    """A validated interpretation: the request to run, and what to show about it."""
    request: Request
    shown_search: str | None = None  # "Searching: ..." for a refinement (§5.4)
    reply: str | None = None  # the model's chat reply, already checked
    fallback_reason: str | None = None  # set when the model's output could not be used as given


def load_prompt() -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    # The capability list is the only source of facts about Syami the model may state (§3.4, D-089).
    system = "\n".join((PROMPTS / name).read_text(encoding="utf-8")
                       for name in ("interpreter_v1.md", "capabilities_v1.md"))
    schema = json.loads((PROMPTS / "request_schema_v1.json").read_text(encoding="utf-8"))["schema"]
    examples = json.loads((PROMPTS / "examples_v1.json").read_text(encoding="utf-8"))["examples"]
    return system, schema, examples


def _turn(context: str, message: str) -> str:
    return f"{context}\nMessage: {message}"


def build_messages(text: str, context: SessionContext) -> list[dict[str, str]]:
    system, _, examples = load_prompt()
    messages = [{"role": "system", "content": system}]
    for example in examples:
        messages.append({"role": "user", "content": _turn(example["context"], example["message"])})
        messages.append({"role": "assistant", "content": json.dumps(example["output"], ensure_ascii=False)})
    messages.append({"role": "user", "content": _turn(context.describe(), text)})
    return messages


def words(text: str) -> list[str]:
    return [w.lower().strip(".'+-") for w in _WORD.findall(text or "") if w.strip(".'+-")]


def _grounded(candidate: str, *sources: str) -> bool:
    """Every word of `candidate` appears in the sources (or is a joining word). Plurals and simple word
    forms match by a shared stem of four letters or more ("documents" and "document")."""
    available = set().union(*(words(s) for s in sources))
    for word in words(candidate):
        if word in available or word in _JOINING:
            continue
        if len(word) >= 4 and any(len(a) >= 4 and (a.startswith(word[:-1]) or word.startswith(a[:-1]))
                                  and abs(len(a) - len(word)) <= 2 for a in available):
            continue
        return False
    return True


# --- M5: task requests over result references (D-101) ------------------------------------------------------
# The model may name *which shown results* (search_text, a reference phrase) and *where* (destination). Both
# are checked against the user's own words, then rebuilt as the canonical command ("move 1-3 to D:\Archive")
# and read by the same deterministic parser as a typed command. The model never selects files itself: the
# phrase is resolved against the session's result sets, and the preview and explicit yes still follow.
_CANONICAL_VERBS = {"move": "move", "copy": "copy", "recycle": "delete"}
_NUMBER_WORDS = {1: ("one", "first", "1st", "ek", "pehla", "pehli", "pehle"), 2: ("two", "second", "2nd", "do", "doosra", "dusra", "dusri"),
                 3: ("three", "third", "3rd", "teen", "teesra", "tisra"), 4: ("four", "fourth", "4th", "char", "chaar", "chautha"),
                 5: ("five", "fifth", "5th", "paanch", "panch"), 6: ("six", "sixth", "6th", "chhe", "che"),
                 7: ("seven", "seventh", "7th", "saat"), 8: ("eight", "eighth", "8th", "aath"),
                 9: ("nine", "ninth", "9th", "nau"), 10: ("ten", "tenth", "10th", "das")}
_ALL_CUES = {"all", "them", "these", "those", "everything", "both", "sab", "saare", "sare", "sabhi", "inko", "inhe",
             "unko", "unhe", "each"}
_FIRST_CUES = {"first", "top", "pehle", "pehli", "pehla", "starting", "shuru"}
_LAST_CUES = {"last", "aakhri", "akhri", "final", "end"}
_REFERENCE_FILLER = {"the", "one", "ones", "item", "items", "file", "files", "result", "results", "number", "and",
                     "of", "from", "in", "to", "through", "no", "it", "this", "that"}


def _reference_grounded(phrase: str, text: str) -> bool:
    """Every part of the model's reference phrase is backed by the user's message: numbers by the digit or
    its (English or Hindi) word, "all" by an all-word, first/last by a matching cue, a handle literally."""
    from syami.application.session.references import parse_selection

    selection = parse_selection(phrase)
    if selection is None:
        return False
    said = set(words(text))
    # Every number the phrase *states* (a range "2 to 5" states 2 and 5, not 3 and 4) must be in the message.
    for token in words(phrase):
        if token == "one" or re.fullmatch(r"r\d+(?:\.\d+)?", token):
            continue  # "the last one" is a filler; a handle is checked literally below
        value = int(token) if token.isdigit() else next((n for n, forms in _NUMBER_WORDS.items() if token in forms), None)
        if value is None:
            continue
        if not re.search(rf"(?<!\d){value}(?!\d)", text) and not said & set(_NUMBER_WORDS.get(value, ())):
            return False
    for literal in re.findall(r"\br\d+\.\d+\b", phrase, re.I):
        if literal.lower() not in text.lower():
            return False
    if selection.first and not said & _FIRST_CUES:
        return False
    if selection.last and not said & _LAST_CUES:
        return False
    if selection.all_items and not said & _ALL_CUES:
        return False
    if selection.handle and selection.handle.startswith("R") and selection.handle.lower() not in text.lower():
        return False
    leftovers = {w for w in words(phrase) if not w.isdigit()} - _REFERENCE_FILLER - _ALL_CUES - _FIRST_CUES - _LAST_CUES
    leftovers -= {w for values in _NUMBER_WORDS.values() for w in values}
    return all(w in said or re.fullmatch(r"r\d+(?:\.\d+)?", w) for w in leftovers)


def canonical_task(task: str, items: Any, destination: str | None, text: str, context: SessionContext) -> str | None:
    """The command a typed request would have been, or None when the model's fields cannot be checked."""
    verb = _CANONICAL_VERBS.get(task)
    if verb is None or context.latest_handle is None or not isinstance(items, str) or not items.strip():
        return None
    phrase = " ".join(items.split())
    if not _reference_grounded(phrase, text):
        return None
    if verb == "delete":
        return f"delete {phrase}"
    if not destination or not destination.strip():
        return None
    where = destination.strip().strip("\"'")
    return f'{verb} {phrase} to "{where}"' if re.match(r"^(?:[A-Za-z]:[\\/]|\\\\)", where) else f"{verb} {phrase} to {where}"


class Interpreter:
    def __init__(self, chat: Callable[..., Any]):
        """`chat(messages, schema=..., max_tokens=...)` returns an object with `.content` (LLMRuntime.chat)."""
        self._chat = chat

    def interpret(self, text: str, context: SessionContext) -> Interpretation:
        """Raises InterpretationError when the output cannot be used; LLM errors propagate."""
        _, schema, _ = load_prompt()
        result = self._chat(build_messages(text, context), schema=schema, max_tokens=200, temperature=0.0)
        try:
            raw = json.loads(result.content)
        except ValueError as error:
            raise InterpretationError("the output is not JSON") from error
        return validate(raw, text, context)


def validate(raw: Any, text: str, context: SessionContext) -> Interpretation:
    """Deterministic validation of the model's output (§4). Never trusts a field it can check."""
    if not isinstance(raw, dict):
        raise InterpretationError("the output is not an object")
    kind = raw.get("kind")
    expected = {"search": ("search_text",), "refine_search": ("search_text",),
                "task": ("task", "destination", "search_text"), "reference_action": ("action", "item"),
                "command": ("command",), "chat": ("reply",), "out_of_scope": ("reply",), "undo": ("reply",)}
    if kind not in expected:
        raise InterpretationError(f"kind {kind!r} is not allowed")
    for name in ("search_text", "task", "destination", "action", "item", "command", "reply"):
        if name not in expected[kind] and raw.get(name) is not None:
            raise InterpretationError(f"{name} is not allowed for {kind}")

    if kind == "search":
        candidate = raw.get("search_text")
        search = candidate.strip() if isinstance(candidate, str) and candidate.strip() and _grounded(candidate, text) \
            else text
        return Interpretation(Request(RequestKind.SEARCH, Source.LLM, text, search_text=search))

    if kind == "refine_search":
        candidate = raw.get("search_text")
        if context.latest_search is None:
            return Interpretation(Request(RequestKind.SEARCH, Source.LLM, text, search_text=text),
                                  fallback_reason="no_previous_search")
        if not isinstance(candidate, str) or not candidate.strip() or not _grounded(candidate, context.latest_search, text):
            return Interpretation(Request(RequestKind.COMMAND, Source.LLM, text, command="refine_unclear",
                                          args=(context.latest_search,)), fallback_reason="ungrounded_refinement")
        search = " ".join(candidate.split())
        return Interpretation(Request(RequestKind.SEARCH, Source.LLM, text, search_text=search), shown_search=search)

    if kind == "reference_action":
        item, action = raw.get("item"), raw.get("action")
        if action not in ("open", "show", "details") or not isinstance(item, int) or isinstance(item, bool):
            raise InterpretationError("a reference needs an action and an item number")
        mapped = {"open": "open", "show": "explorer", "details": "details"}[action]
        return Interpretation(Request(RequestKind.REFERENCE_ACTION, Source.LLM, text, args=(mapped, str(item))))

    if kind == "task":
        task = raw.get("task")
        if task not in TASKS:
            raise InterpretationError(f"task {task!r} is not allowed")
        destination = raw.get("destination")
        if destination is not None and not (isinstance(destination, str) and _grounded(destination, text)):
            destination = None  # a path the user did not say is never kept (§3.3)
        canonical = canonical_task(task, raw.get("search_text"), destination, text, context)
        return Interpretation(Request(RequestKind.TASK, Source.LLM, text, task=TASKS[task],
                                      args=(canonical,) if canonical else ()))

    if kind == "command":
        command = raw.get("command")
        if command not in READ_ONLY_COMMANDS:
            raise InterpretationError(f"command {command!r} is not allowed")
        return Interpretation(Request(RequestKind.COMMAND, Source.LLM, text, command=command,
                                      args=READ_ONLY_COMMANDS[command]))

    if kind == "out_of_scope":
        return Interpretation(Request(RequestKind.OUT_OF_SCOPE, Source.LLM, text))
    if kind == "undo":
        return Interpretation(Request(RequestKind.COMMAND, Source.LLM, text, command="undo_unavailable"))
    reply = raw.get("reply")
    reply = " ".join(reply.split())[:MAX_REPLY] if isinstance(reply, str) and reply.strip() else None
    return Interpretation(Request(RequestKind.CHAT, Source.LLM, text), reply=reply)

