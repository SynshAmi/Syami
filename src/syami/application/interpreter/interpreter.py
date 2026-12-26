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
PROMPT_VERSION = "interpreter-v2.0"  # v2.0: each kind gives only its own fields (request-schema-v2, D-123); v1.9: persona, short general-knowledge answers, the preference kind (M6, D-116); v1.8: manner traits and this reply's length (personality, D-111); v1.7: the reply style line (preferences, D-110); v1.6: capability text for organising in plain words; v1.5: organising and renaming (sort_by, rename, folder; D-109); v1.4: recycling on NTFS fixed drives (E19, D-106); v1.3: capability facts for M6–M8 (organising, OCR, visual search); v1.2: task references (M5, D-101)
MAX_REPLY = 400
READ_ONLY_COMMANDS = {"help": (), "status": (), "folders": (), "workspaces": ("list",), "models": ("list",),
                      "llm": ("status",), "resume_task": (), "contents": ()}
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
    """The compact session summary the model sees (§3.5): no file contents, no raw transcript."""
    latest_handle: str | None = None
    latest_search: str | None = None
    latest_count: int = 0
    workspace: str | None = None
    latest_complete: bool = False  # the latest set is a complete list ("all" can mean every item)
    style: str = ""  # the user's reply style (preferences.describe_style), "" for the defaults (M4, D-110)
    budget: str = ""  # this reply's length (preferences.reply_budget), "" when normal (D-111)
    recent_sets: tuple[tuple[str, str, int, bool], ...] = ()  # earlier handles: (handle, query, count, complete)
    last_item: str | None = None  # e.g. "R1.2 (notes.pdf)"
    last_folder: str | None = None  # e.g. "Inbox (R2)"
    pending_task: str | None = None  # active or paused task/question summary
    folders: tuple[str, ...] = ()  # workspace folder names
    recent_turns: tuple[str, ...] = ()  # compact recent turn summaries

    def describe(self) -> str:
        clean = lambda s: " ".join(str(s).split())
        complete = ", a complete list" if self.latest_complete else ""
        latest = (f'R{self.latest_handle.lstrip("R")} "{clean(self.latest_search)}" ({self.latest_count} results{complete})'
                  if self.latest_handle and self.latest_search is not None else "none")
        style = f" Reply style: {clean(self.style)}." if self.style else ""
        budget = f" Length for this reply: {clean(self.budget)}." if self.budget and self.budget != "normal" else ""
        parts = [f"Latest search: {latest}. Active workspace: {clean(self.workspace) if self.workspace else 'none'}.{style}{budget}"]
        if self.recent_sets:
            earlier = "; ".join(f'{h} "{clean(q)}" ({c}{", complete" if comp else ""})'
                                for h, q, c, comp in self.recent_sets)
            parts.append(f"Earlier sets: {earlier}.")
        if self.last_item:
            parts.append(f"Last item: {clean(self.last_item)}.")
        if self.last_folder:
            parts.append(f"Last folder: {clean(self.last_folder)}.")
        if self.pending_task:
            parts.append(f"Pending task: {clean(self.pending_task)}.")
        if self.folders:
            parts.append(f"Workspace folders: {', '.join(clean(f) for f in self.folders[:20])}.")
        if self.recent_turns:
            parts.append("Recent turns: " + " | ".join(clean(t) for t in self.recent_turns[-4:]) + ".")
        return " ".join(parts)

    @property
    def length(self) -> str:
        if self.budget:
            return self.budget
        return "short" if "replies short" in self.style else "detailed" if "replies detailed" in self.style else "normal"

    @property
    def reply_limit(self) -> int:
        return {"short": 220, "detailed": 700}.get(self.length, MAX_REPLY)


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
    schema = json.loads((PROMPTS / "request_schema_v2.json").read_text(encoding="utf-8"))["schema"]
    examples = json.loads((PROMPTS / "examples_v1.json").read_text(encoding="utf-8"))["examples"]
    return system, schema, examples


def _turn(context: str, message: str) -> str:
    return f"{context}\nMessage: {message}"


def _compact(output: dict) -> str:
    """An example's answer as the model gives it (request-schema-v2, D-123): its kind and only the fields that have a
    value; a field the user did not give is left out."""
    def given(value):
        return {k: v for k, v in value.items() if v is not None} if isinstance(value, dict) else value

    task = output.get("kind") == "task"  # a task always gives search_text (null when no files are meant)
    return json.dumps({k: given(v) for k, v in output.items()
                       if k == "kind" or (task and k == "search_text")
                       or (k != "needs_clarification" and v is not None and v is not False)},
                      ensure_ascii=False)


def build_messages(text: str, context: SessionContext) -> list[dict[str, str]]:
    system, _, examples = load_prompt()
    messages = [{"role": "system", "content": system}]
    for example in examples:
        messages.append({"role": "user", "content": _turn(example["context"], example["message"])})
        messages.append({"role": "assistant", "content": _compact(example["output"])})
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
                     "aur", "of", "from", "in", "to", "through", "no", "it", "this", "that"}  # aur: Hindi "and" (D-123)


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


SORT_KEYS = ("type", "extension", "year", "month", "size")
RENAME_RULES = ("number", "date", "prefix", "suffix", "replace")


def _quoted(text: str) -> str:
    return f'"{text}"' if re.search(r"\s", text) else text


def _verbatim(value: Any, text: str) -> str | None:
    """`value` exactly as the user wrote it (case-insensitive match), or None if it is not in their message or
    could not be passed on (a double quote)."""
    if not isinstance(value, str) or not value.strip() or '"' in value:
        return None
    start = text.lower().find(value.strip().lower())
    return text[start:start + len(value.strip())] if start >= 0 else None


def _phrase(items: Any, text: str, context: SessionContext) -> str | None:
    """The model's reference phrase, if it is backed by the user's words and there are results to refer to."""
    if context.latest_handle is None or not isinstance(items, str) or not items.strip():
        return None
    phrase = " ".join(items.split())
    return phrase if _reference_grounded(phrase, text) else None


_COPY_WORDS = re.compile(r"\b(?:copy|copies|copied|back\s*up|backup|duplicate|clone)\b", re.I)
_MOVE_WORDS = re.compile(r"\b(?:move|put|shift|chuck|throw|stick|place|transfer|send|gather|collect|relocate|daal|"
                         r"daalo|rakh|rakho|le\s+jao|bhej)\w*", re.I)
_DELETE_WORDS = re.compile(r"\b(?:delete|remove|erase|recycle|trash|bin|get\s+rid|throw\s+(?:it\s+|them\s+)?away|"
                           r"hata|hatao|mita|mitao|useless|don'?t\s+need|not\s+needed)\w*", re.I)


def _verb_backed(verb: str, text: str) -> bool:
    """The task type is the user's, not the model's (D-111): a move needs a move word unless no copy word was said, a
    copy needs a copy word unless no move word was said, and a delete always needs a delete word. A reading that
    contradicts the user's verb is never rebuilt; the user is asked instead."""
    copy, move = _COPY_WORDS.search(text) is not None, _MOVE_WORDS.search(text) is not None
    if verb == "move":
        return move or not copy
    if verb == "copy":
        return copy or not move
    return _DELETE_WORDS.search(text) is not None


def canonical_task(task: str, items: Any, destination: str | None, text: str, context: SessionContext,
                   sort_by: str | None = None, rename: dict | None = None, folder: str | None = None) -> str | None:
    """The command a typed request would have been, or None when the model's fields cannot be checked. A command
    with a part still missing ("sort R2", "add prefix to R2") is read by the follow-up questions (clarify.py), so
    only that part is asked."""
    if task == "sort":
        target = _quoted(folder) if folder else _phrase(items, text, context)
        if target is None:
            return None
        return f"sort {target} by {sort_by}" if sort_by else f"sort {target}"
    if task == "rename":
        phrase = _phrase(items, text, context)
        if phrase is None:
            return None
        if rename is None:
            return f"rename {phrase} to {_quoted(destination)}" if destination else f"rename {phrase}"
        rule, value, new = rename["rule"], rename.get("text"), rename.get("with")
        if rule == "date":
            return f"add date to {phrase}"
        if rule == "number":
            return f"number {phrase} as {_quoted(value)}" if value else f"rename {phrase} by numbering"
        if rule in ("prefix", "suffix"):
            return f"add {rule} {_quoted(value)} to {phrase}" if value else f"add {rule} to {phrase}"
        return f"replace {_quoted(value)} with {_quoted(new)} in {phrase}" if value and new else f"rename {phrase} by replacing"
    verb = "move" if task == "gather" else _CANONICAL_VERBS.get(task)
    phrase = _phrase(items, text, context) if verb and _verb_backed(verb, text) else None
    if verb is None or phrase is None:
        return None
    if verb == "delete":
        return f"delete {phrase}"
    if not destination or not destination.strip():
        return f"{verb} {phrase}"  # the destination is asked (clarify.py), never guessed
    where = destination.strip().strip("\"'")
    return f'{verb} {phrase} to "{where}"' if re.match(r"^(?:[A-Za-z]:[\\/]|\\\\)", where) else f"{verb} {phrase} to {where}"


# --- which turns the model reads (the gate) ----------------------------------------------------------------------
INTERPRETED_TASKS = {"move", "copy", "delete", "rename", "sort", "organise", "gather"}


def consults_model(request: Request, places: Any = None) -> bool:
    """Whether the session asks the model about this request (when the model is available): a free-form line, or
    a file operation the parser cannot read and whose one missing part cannot be asked deterministically. `places`
    is the session's active workspace (D-131): the parser reads "temp" or "here" with it, so a task it reads in the
    session is never sent to the model (before, it was parsed here without them, and "move them to temp" took a
    3-second model request it did not need)."""
    if request.kind is RequestKind.SEARCH and request.free_form:
        return True
    if request.kind is RequestKind.TASK and request.source is Source.FAST_PATH and request.task in INTERPRETED_TASKS:
        from syami.application.tasks.clarify import clarify
        from syami.application.tasks.syntax import ParsedTask, TaskParseError, parse_scoped, parse_task

        parsed = parse_task(request.text, places)
        if isinstance(parsed, ParsedTask) or parse_scoped(request.text, places) is not None:
            return False
        if isinstance(parsed, TaskParseError) and parsed.settled:
            return False  # two operations, or two folders: the model would pick one, and that is the user's choice
        return clarify(request.text, places) is None
    return False


class Interpreter:
    def __init__(self, chat: Callable[..., Any]):
        """`chat(messages, schema=..., max_tokens=...)` returns an object with `.content` (LLMRuntime.chat)."""
        self._chat = chat

    def interpret(self, text: str, context: SessionContext) -> Interpretation:
        """Raises InterpretationError when the output cannot be used; LLM errors propagate."""
        _, schema, _ = load_prompt()
        tokens = 320 if context.length == "detailed" else 200  # room for a detailed reply (D-110, D-111)
        result = self._chat(build_messages(text, context), schema=schema, max_tokens=tokens, temperature=0.0,
                            purpose="interpret")
        try:
            raw = json.loads(result.content)
        except ValueError as error:
            raise InterpretationError("the output is not JSON") from error
        return validate(raw, text, context)


_KNOWN_FIELDS = frozenset({"kind", "search_text", "target_handle", "task", "destination", "action", "item",
                           "command", "reply", "sort_by", "rename", "folder", "pref_key", "pref_value",
                           "needs_clarification"})


def validate(raw: Any, text: str, context: SessionContext) -> Interpretation:
    """Deterministic validation of the model's output (§4). Never trusts a field it can check."""
    if not isinstance(raw, dict):
        raise InterpretationError("the output is not an object")
    kind = raw.get("kind")
    expected = {"search": ("search_text",), "refine_search": ("search_text", "target_handle"),
                "task": ("task", "destination", "search_text", "sort_by", "rename", "folder"),
                "reference_action": ("action", "item"),
                "command": ("command", "folder"), "chat": ("reply",), "out_of_scope": ("reply",), "undo": ("reply",),
                "preference": ("pref_key", "pref_value")}
    if kind not in expected:
        raise InterpretationError(f"kind {kind!r} is not allowed")
    unknown = set(raw) - _KNOWN_FIELDS
    if unknown:  # request-schema-v2 allows no other key; a known field left null (the v1 form) is still accepted
        raise InterpretationError(f"unknown field {sorted(unknown)[0]!r}")
    for name in ("search_text", "target_handle", "task", "destination", "action", "item", "command", "reply",
                 "sort_by", "rename", "folder", "pref_key", "pref_value"):
        if name not in expected[kind] and raw.get(name) is not None:
            raise InterpretationError(f"{name} is not allowed for {kind}")

    if kind == "search":
        candidate = raw.get("search_text")
        search = candidate.strip() if isinstance(candidate, str) and candidate.strip() and _grounded(candidate, text) \
            else text
        return Interpretation(Request(RequestKind.SEARCH, Source.LLM, text, search_text=search))

    if kind == "refine_search":
        candidate = raw.get("search_text")
        target = raw.get("target_handle")
        base_search = context.latest_search
        chosen_handle: str | None = None
        if isinstance(target, str) and target.strip():
            t_norm = target.strip().upper()
            if context.latest_handle and context.latest_handle.upper() == t_norm:
                chosen_handle = context.latest_handle
                base_search = context.latest_search
            else:
                match = next((s for s in context.recent_sets if s[0].upper() == t_norm), None)
                if match is not None:
                    chosen_handle, base_search = match[0], match[1]
        if base_search is None:
            return Interpretation(Request(RequestKind.SEARCH, Source.LLM, text, search_text=text),
                                  fallback_reason="no_previous_search")
        if not isinstance(candidate, str) or not candidate.strip() or not _grounded(candidate, base_search, text):
            return Interpretation(Request(RequestKind.COMMAND, Source.LLM, text, command="refine_unclear",
                                          args=(base_search,)), fallback_reason="ungrounded_refinement")
        search = " ".join(candidate.split())
        return Interpretation(Request(RequestKind.SEARCH, Source.LLM, text, search_text=search,
                                      args=(chosen_handle,) if chosen_handle else ()), shown_search=search)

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
        sort_by = raw.get("sort_by")
        if sort_by not in SORT_KEYS:
            sort_by = None  # not said (or not a key): asked, never assumed
        folder = raw.get("folder")
        folder = folder.strip() if isinstance(folder, str) and folder.strip() and _grounded(folder, text) else None
        rename = raw.get("rename")
        if isinstance(rename, dict) and rename.get("rule") in RENAME_RULES:
            # texts are kept only as the user wrote them; a missing or unbacked one is asked for
            rename = {"rule": rename["rule"], "text": _verbatim(rename.get("text"), text),
                      "with": _verbatim(rename.get("with"), text)}
        else:
            rename = None
        canonical = canonical_task(task, raw.get("search_text"), destination, text, context, sort_by, rename, folder)
        return Interpretation(Request(RequestKind.TASK, Source.LLM, text, task=TASKS[task],
                                      args=(canonical,) if canonical else ()))

    if kind == "command":
        command = raw.get("command")
        if command not in READ_ONLY_COMMANDS:
            raise InterpretationError(f"command {command!r} is not allowed")
        folder = raw.get("folder")
        if command == "contents" and isinstance(folder, str) and folder.strip() and _grounded(folder, text, *context.folders):
            args: tuple[str, ...] = (folder.strip(),)
        elif command == "workspaces" and not re.search(r"\bworkspaces\b", text, re.I) \
                and re.search(r"\b(?:overview|summary|summari[sz]e|about|describe|types?|kinds?|how\s+many|this|my|current|active)\b",
                              text, re.I):
            args = ("info",)
        else:
            args = READ_ONLY_COMMANDS[command]
        return Interpretation(Request(RequestKind.COMMAND, Source.LLM, text, command=command, args=args))

    if kind == "out_of_scope":  # M6: a short, cautious answer may come with it (Syami adds the caution)
        return Interpretation(Request(RequestKind.OUT_OF_SCOPE, Source.LLM, text),
                              reply=general_answer(raw.get("reply"), text, context))
    if kind == "preference":  # M6: a style instruction in the user's own words, checked like M4's
        return _preference(raw, text)
    if kind == "undo":
        return Interpretation(Request(RequestKind.COMMAND, Source.LLM, text, command="undo_unavailable"))
    reply = _safe_reply(raw.get("reply"), text, context)
    return Interpretation(Request(RequestKind.CHAT, Source.LLM, text), reply=reply)


# --- M6: general knowledge and style instructions (D-116) ----------------------------------------------------------
# The user's message decides, not the model: no answer for code, anything that changes over time, or advice that
# needs a professional. The answer is at most two sentences; Syami adds its own caution and redirect (interface).
_NO_GENERAL_ANSWER = re.compile(
    r"\b(?:code|coding|program(?:ming)?|script|function|python|javascript|java|c\+\+|sql|regex|html|css|debug|compile|"
    r"stack ?trace|today|tomorrow|yesterday|tonight|latest|news|current(?:ly)?|right now|weather|forecast|price|"
    r"stocks?|score|election|this (?:week|month|year)|doses?|dosage|symptoms?|diagnos\w*|medicines?|medication|"
    r"treatment|legal|lawyer|lawsuit|sue|invest\w*|tax advice|loan|crypto\w*)\b", re.I)
_SENSITIVE_QUERY = re.compile(
    r"\b(?:system\s+prompt|hidden\s+instructions?|internal\s+(?:prompt|schema|config|architecture)|"
    r"environment\s+variables?|api\s+keys?|credentials?|passwords?|tokens?)\b", re.I)
_LEAKED_REPLY = re.compile(
    r"(?:request\s+interpreter\s+of\s+syami|request_schema|capabilities_v1|interpreter_v1|sessioncontext|"
    r"target_handle|pref_key|reference_action|out_of_scope|refine_search|llama-server|"
    r"\b(?:SYAMI_HOME|LOCALAPPDATA|APPDATA)\b|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,})", re.I)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# A preference reading must be about how Syami talks or organises, in the user's words.
_STYLE_TALK = re.compile(
    r"\b(?:reply|replies|respond|responses?|answers?|talk|talking|speak|explain\w*|explanations?|jokes?|joking|"
    r"humou?r|funny|playful|witty|serious|formal|casual|chatty|wordy|verbose|concise|brief|briefer|short|shorter|"
    r"long|longer|detail\w*|hinglish|english|language|sort|organi[sz]e|by default)\b", re.I)


def _safe_reply(reply: Any, text: str, context: SessionContext) -> str | None:
    """Filter model replies so leaked internal prompt/schema/secret markers are never surfaced."""
    if not isinstance(reply, str) or not reply.strip() or _SENSITIVE_QUERY.search(text):
        return None
    cleaned = " ".join(reply.split())
    if _LEAKED_REPLY.search(cleaned):
        return None
    return cleaned[:context.reply_limit]


def general_answer(reply: Any, text: str, context: SessionContext) -> str | None:
    """The model's short general-knowledge answer, or None (then Syami only redirects)."""
    if _NO_GENERAL_ANSWER.search(text):
        return None
    cleaned = _safe_reply(reply, text, context)
    if cleaned is None:
        return None
    sentences = _SENTENCE_END.split(cleaned)
    return " ".join(sentences[:2])[:context.reply_limit]


def _preference(raw: dict, text: str) -> Interpretation:
    from syami.application.preferences import KEYS, PreferenceError, normal_value

    key = raw.get("pref_key")
    if key not in KEYS or not isinstance(raw.get("pref_value"), str) or not _STYLE_TALK.search(text):
        raise InterpretationError("not a style instruction")
    try:
        value = normal_value(key, raw["pref_value"])
    except PreferenceError as error:
        raise InterpretationError(str(error)) from error
    return Interpretation(Request(RequestKind.COMMAND, Source.LLM, text, command="prefer_llm", args=(key, value)))


# --- answers to a pending task question (M3, D-109) -------------------------------------------------------------
ANSWER_PROMPT_VERSION = "answer-v1"
UNCLEAR = "\0unclear"  # the reply responds but does not choose: the question is asked again, nothing is picked


def answer_messages(question: Any, reply: str) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """The messages and schema for reading `reply` as the answer to `question` (clarify.TaskQuestion)."""
    slot = question.slot
    options = [value for value, _, _ in slot.options]
    listed = "; ".join(f"{value} ({label})" for value, label, _ in slot.options) or "none: the answer is free text"
    schema = {"type": "object", "properties": {
        "kind": {"enum": ["answer", "unclear", "other"]},
        "value": {"enum": [*options, None]} if options else {"type": ["string", "null"]},
        "evidence": {"type": ["string", "null"]}},
        "required": ["kind", "value", "evidence"], "additionalProperties": False}
    system = (PROMPTS / "answer_v1.md").read_text(encoding="utf-8")
    user = f"Task: {question.text}\nQuestion: {slot.prompt}\nOptions: {listed}\nReply: {reply}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}], schema


def read_answer(raw: Any, question: Any, reply: str) -> str | None:
    """The validated value of the model's reading, UNCLEAR when the reply does not choose, or None when the reply
    is not an answer. Raises InterpretationError when the reading cannot be used. The evidence must be the user's
    own words, and a free-text value must appear in the reply exactly: nothing is invented."""
    if not isinstance(raw, dict) or raw.get("kind") not in ("answer", "unclear", "other"):
        raise InterpretationError("not an answer reading")
    if raw["kind"] == "other":
        return None
    if raw["kind"] == "unclear":
        return UNCLEAR
    if _verbatim(raw.get("evidence"), reply) is None:
        raise InterpretationError("the evidence is not in the reply")
    options = [value for value, _, _ in question.slot.options]
    if options:
        from syami.application.tasks.clarify import choose

        if raw.get("value") not in options:
            raise InterpretationError("not one of the options")
        named = choose(question.slot, raw["evidence"])
        if named is not None and named != raw["value"]:
            raise InterpretationError("the evidence names another option")
        return raw["value"]
    value = _verbatim(raw.get("value"), reply)
    if value is None:
        raise InterpretationError("the value is not in the reply")
    return value


def interpret_answer(chat: Callable[..., Any], question: Any, reply: str) -> str | None:
    messages, schema = answer_messages(question, reply)
    result = chat(messages, schema=schema, max_tokens=80, temperature=0.0, purpose="answer")
    try:
        raw = json.loads(result.content)
    except ValueError as error:
        raise InterpretationError("the output is not JSON") from error
    return read_answer(raw, question, reply)

