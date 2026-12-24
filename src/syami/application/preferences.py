"""The user's preferences (assistant plan M4, D-110), under "preferences" in Syami's settings.json.

Five fixed keys with closed values; nothing else is stored (no free-form memory, no personal details):
    reply_length  short | normal | detailed      how long conversational replies are
    humour        off | light | playful          how much humour they carry
    explanations  brief | detailed               how much Syami explains
    language      English | Hinglish             the conversational language
    organise_by   type | extension | year | month | size   the sort key used when a request names none

Each value keeps where it came from (`stated`: the user said so; `confirmed`: the user accepted a suggestion;
`inferred`: learned, M5), when it was last updated, and an evidence count (for M5's learning). An inferred value
never replaces a stated or confirmed one. `learning_paused` stops future automatic learning (M5); saved values
still apply.

    {"preferences": {"learning_paused": false,
                     "values": {"reply_length": {"value": "short", "source": "stated",
                                                 "updated": "2026-12-07T03:40:00", "evidence": 0}}}}

Saving keeps every other key of settings.json and replaces the file atomically. A settings file that exists but
cannot be read is never overwritten (that would lose the other settings): the change is refused instead.

Preferences shape conversational replies and fill a missing sort key. They never reach approval, execution,
safety messages, previews, reports or errors.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
import functools
import inspect
from pathlib import Path
import re
from typing import Any

from syami.infrastructure.runtime.paths import resolve_home

SECTION = "preferences"
KEYS: dict[str, tuple[str, ...]] = {
    "reply_length": ("short", "normal", "detailed"),
    "humour": ("off", "light", "playful"),
    "explanations": ("brief", "detailed"),
    "language": ("English", "Hinglish"),
    "organise_by": ("type", "extension", "year", "month", "size"),
}
DEFAULTS = {"reply_length": "normal", "humour": "light", "explanations": "brief", "language": "English"}
SOURCES = ("stated", "confirmed", "inferred")
_ALIASES = {"organise_by": {"date": "year", "kind": "type", "ext": "extension"},
            "reply_length": {"long": "detailed", "longer": "detailed", "shorter": "short", "medium": "normal"},
            "humour": {"none": "off", "no": "off", "some": "light", "funny": "playful"},
            "explanations": {"short": "brief", "long": "detailed", "more": "detailed"}}
_KEY_ALIASES = {"humor": "humour", "organize_by": "organise_by", "length": "reply_length", "replies": "reply_length",
                "lang": "language", "sort_by": "organise_by", "explanation": "explanations"}


class PreferenceError(ValueError):
    """An unknown key or value, or a settings file that cannot be written safely."""


@dataclass(frozen=True)
class Preference:
    key: str
    value: str
    source: str
    updated: str
    evidence: int = 0


@dataclass(frozen=True)
class Learning:
    """M5 (D-113, D-114): evidence of habits, as counts only (never message text). `signals`: "key=value" -> the
    number of one-time instructions and the distinct sessions they came from; `recent_sorts`: the last completed sorts
    ({"key", "task", "session"}: a sort undone in full is removed); `offered`: suggestions already shown (not shown
    again on their own); `dismissed`: habits the user turned down (/memory dismiss, or forgetting a learned value):
    neither suggested nor saved until /memory reconsider."""
    signals: dict[str, dict] = field(default_factory=dict)
    recent_sorts: tuple[dict, ...] = ()
    offered: tuple[str, ...] = ()
    dismissed: tuple[str, ...] = ()


@dataclass(frozen=True)
class Memory:
    values: dict[str, Preference] = field(default_factory=dict)
    learning_paused: bool = False
    personality: Any = None  # a saved custom personality (personality.Profile), set only after a yes (D-111)
    learning: Learning = field(default_factory=Learning)


def settings_path() -> Path:
    return resolve_home() / "settings.json"


def normal_key(key: str) -> str:
    text = key.strip().lower().replace("-", "_")
    text = _KEY_ALIASES.get(text, text)
    if text not in KEYS:
        raise PreferenceError(f"There is no preference called \"{key}\". Keys: {', '.join(KEYS)}.")
    return text


def normal_value(key: str, value: str) -> str:
    text = value.strip().strip("\"'")
    for allowed in KEYS[key]:
        if text.lower() == allowed.lower():
            return allowed
    alias = _ALIASES.get(key, {}).get(text.lower())
    if alias:
        return alias
    raise PreferenceError(f"{key} can be {', '.join(KEYS[key])} (not \"{value}\").")


def _one_change(change):
    """Read, change and save as one step, so nothing another Syami window saves meanwhile is lost."""
    signature = inspect.signature(change)

    @functools.wraps(change)
    def alone(*args, **kwargs):
        from syami.infrastructure.runtime.settings_file import changing

        try:
            with changing(signature.bind(*args, **kwargs).arguments.get("path") or settings_path()):
                return change(*args, **kwargs)
        except OSError as error:
            raise PreferenceError(f"Nothing was saved: {error.strerror or 'the settings file cannot be used'}.") from None
    return alone


def load(path: Path | None = None) -> Memory:
    from syami.infrastructure.runtime.settings_file import read

    data = read(path or settings_path()) or {}
    raw = data.get(SECTION)
    if not isinstance(raw, dict):
        return Memory()
    values: dict[str, Preference] = {}
    stored = raw.get("values") if isinstance(raw.get("values"), dict) else {}
    for key, entry in stored.items():
        if key not in KEYS or not isinstance(entry, dict):
            continue  # unknown or damaged entries are ignored, never guessed
        value, source = entry.get("value"), entry.get("source")
        if value not in KEYS[key] or source not in SOURCES:
            continue
        evidence = entry.get("evidence")
        values[key] = Preference(key, value, source, str(entry.get("updated") or ""),
                                 evidence if isinstance(evidence, int) and evidence >= 0 else 0)
    from syami.application.personality import Profile

    personality = Profile.from_stored(raw.get("personality"))  # validated like everything else (D-111)
    return Memory(values, raw.get("learning_paused") is True, personality, _load_learning(raw.get("learning")))


def _signal_key(text: Any) -> bool:
    if not isinstance(text, str) or "=" not in text:
        return False
    key, value = text.split("=", 1)
    return key in KEYS and value in KEYS[key]


def _load_learning(raw: Any) -> Learning:
    """Validated like everything else: unknown keys, values or damaged counts are dropped."""
    if not isinstance(raw, dict):
        return Learning()
    signals = {}
    for name, entry in (raw.get("signals") or {}).items() if isinstance(raw.get("signals"), dict) else ():
        if _signal_key(name) and isinstance(entry, dict) and isinstance(entry.get("count"), int) and entry["count"] > 0:
            sessions = [s for s in entry.get("sessions", []) if isinstance(s, str)][-SESSIONS_KEPT:]
            signals[name] = {"count": entry["count"], "sessions": sessions}
    sorts = []
    for entry in raw.get("recent_sorts", []) if isinstance(raw.get("recent_sorts"), list) else ():
        if isinstance(entry, str):  # the first M5 format: the key alone
            entry = {"key": entry}
        if isinstance(entry, dict) and entry.get("key") in KEYS["organise_by"]:
            task = entry.get("task")
            session = entry.get("session")
            sorts.append({"key": entry["key"], "task": task if isinstance(task, int) else None,
                          "session": session if isinstance(session, str) else ""})
    names = {name: tuple(o for o in raw.get(name, []) if _signal_key(o)) if isinstance(raw.get(name), list) else ()
             for name in ("offered", "dismissed")}
    return Learning(signals, tuple(sorts[-SORT_WINDOW:]), names["offered"], names["dismissed"])


def _save(memory: Memory, path: Path | None = None) -> None:
    from syami.infrastructure.runtime.settings_file import update_section

    section: dict = {"learning_paused": memory.learning_paused,
                     "values": {k: {"value": p.value, "source": p.source, "updated": p.updated, "evidence": p.evidence}
                                for k, p in memory.values.items()}}
    if memory.personality is not None:
        section["personality"] = memory.personality.stored()
    learning = memory.learning
    if learning != Learning():
        section["learning"] = {"signals": learning.signals, "recent_sorts": list(learning.recent_sorts),
                               "offered": list(learning.offered), "dismissed": list(learning.dismissed)}
    problem = update_section(path or settings_path(), SECTION, section)
    if problem is not None:
        raise PreferenceError(f"Nothing was saved: {problem}.")


@_one_change
def remember(key: str, value: str, source: str = "stated", path: Path | None = None,
             evidence: int | None = None) -> tuple[Memory, bool]:
    """Save one preference. (the new memory, whether anything changed). An inferred value never replaces a stated
    or confirmed one."""
    key = normal_key(key)
    value = normal_value(key, value)
    memory = load(path)
    current = memory.values.get(key)
    if source == "inferred" and current is not None and current.source in ("stated", "confirmed"):
        return memory, False
    if current is not None and current.value == value and current.source == source:
        return memory, False
    values = dict(memory.values)
    values[key] = Preference(key, value, source, datetime.now().isoformat(timespec="seconds"),
                             evidence if evidence is not None else (current.evidence if current else 0))
    memory = replace(memory, values=values)
    _save(memory, path)
    return memory, True


@_one_change
def forget(key: str, path: Path | None = None) -> tuple[Memory, bool]:
    key = normal_key(key)
    memory = load(path)
    learning = _without_key(memory.learning, key)  # forgetting a preference also forgets the evidence for it (M5)
    if key not in memory.values and learning == memory.learning:
        return memory, False
    current = memory.values.get(key)
    if current is not None and current.source == "inferred":  # the user rejects what was learned (D-114)
        name = f"{key}={current.value}"
        if name not in learning.dismissed:
            learning = replace(learning, dismissed=learning.dismissed + (name,))
    values = {k: v for k, v in memory.values.items() if k != key}
    memory = replace(memory, values=values, learning=learning)
    _save(memory, path)
    return memory, True


@_one_change
def clear(path: Path | None = None) -> Memory:
    memory = Memory({}, load(path).learning_paused)  # the saved personality and all learning evidence go too
    _save(memory, path)
    return memory


@_one_change
def set_paused(paused: bool, path: Path | None = None) -> Memory:
    memory = replace(load(path), learning_paused=paused)
    _save(memory, path)
    return memory


# --- M5: noticing habits (D-113), with confidence levels (D-114) -----------------------------------------------------
# Evidence is counts only. Three levels:
# - low: keep counting; nothing shown, nothing saved.
# - medium (the approved plan's thresholds, D-107): the same one-time instruction MEDIUM_INSTRUCTIONS times across at
#   least MEDIUM_SESSIONS sessions, or the same sort key in SORT_MEDIUM of the last SORT_WINDOW completed sorts:
#   suggested once, as the /memory set command; saved only when the user runs it.
# - high: strong, independent evidence: HIGH_INSTRUCTIONS instructions across at least HIGH_SESSIONS sessions with no
#   conflicting instruction for that preference, or the same key in SORT_HIGH of the last SORT_WINDOW sorts made in
#   at least HIGH_SESSIONS sessions: saved automatically as a learned value (source "inferred") with a notice.
#   Repetition within one session is never enough on its own. These are deliberately strict working values (no usage
#   data exists yet to tune them).
# Never: a suggestion or automatic save when the preference already has a saved value (stated, accepted or learned),
# when the user dismissed that habit, or while learning is paused; an automatic save of `language` (suggested only).
# A learned value is shown and removed through /memory like any other; forgetting it counts as dismissing it.
MEDIUM_INSTRUCTIONS = 5
MEDIUM_SESSIONS = 2
HIGH_INSTRUCTIONS = 8
HIGH_SESSIONS = 3
SORT_MEDIUM = 3
SORT_HIGH = 4
SORT_WINDOW = 5
SESSIONS_KEPT = 10
AUTOMATIC_KEYS = ("reply_length", "humour", "explanations", "organise_by")  # ordinary, low-risk preferences


@dataclass(frozen=True)
class Suggestion:
    key: str
    value: str
    reason: str  # "instructions" | "sorts"
    count: int
    sessions: int = 0
    saved: bool = False  # True: high confidence, saved automatically (a notice); False: a suggestion

    @property
    def command(self) -> str:
        return f"/memory set {self.key} {self.value}"


def _without_key(learning: Learning, key: str) -> Learning:
    prefix = key + "="
    return Learning({n: e for n, e in learning.signals.items() if not n.startswith(prefix)},
                    () if key == "organise_by" else learning.recent_sorts,
                    tuple(o for o in learning.offered if not o.startswith(prefix)), learning.dismissed)


def _instruction_level(learning: Learning, key: str, value: str) -> str:
    entry = learning.signals.get(f"{key}={value}", {"count": 0, "sessions": []})
    sessions = len(set(entry["sessions"]))
    conflict = any(n.startswith(key + "=") and n != f"{key}={value}" for n in learning.signals)
    if entry["count"] >= HIGH_INSTRUCTIONS and sessions >= HIGH_SESSIONS and not conflict:
        return "high"
    if entry["count"] >= MEDIUM_INSTRUCTIONS and sessions >= MEDIUM_SESSIONS:
        return "medium"
    return "low"


def _sort_level(learning: Learning, key: str) -> str:
    mine = [s for s in learning.recent_sorts if s["key"] == key]
    sessions = len({s["session"] for s in mine if s["session"]})
    if len(mine) >= SORT_HIGH and sessions >= HIGH_SESSIONS:
        return "high"
    return "medium" if len(mine) >= SORT_MEDIUM else "low"


def _evidence(learning: Learning, key: str, value: str) -> tuple[int, int]:
    if key == "organise_by":
        mine = [s for s in learning.recent_sorts if s["key"] == value]
        return len(mine), len({s["session"] for s in mine if s["session"]})
    entry = learning.signals.get(f"{key}={value}", {"count": 0, "sessions": []})
    return entry["count"], len(set(entry["sessions"]))


def _act(memory: Memory, learning: Learning, key: str, value: str, level: str, reason: str,
         path: Path | None) -> Suggestion | None:
    """Save the new evidence, and suggest or save the habit as its level allows."""
    name = f"{key}={value}"
    count, sessions = _evidence(learning, key, value)
    if level == "low" or key in memory.values or name in learning.dismissed:
        _save(replace(memory, learning=learning), path)
        return None
    if level == "high" and key in AUTOMATIC_KEYS:
        values = dict(memory.values)
        values[key] = Preference(key, value, "inferred", datetime.now().isoformat(timespec="seconds"), count)
        _save(replace(memory, values=values, learning=learning), path)
        return Suggestion(key, value, reason, count, sessions, saved=True)
    if name in learning.offered:
        _save(replace(memory, learning=learning), path)
        return None
    _save(replace(memory, learning=replace(learning, offered=learning.offered + (name,))), path)
    return Suggestion(key, value, reason, count, sessions)


@_one_change
def record_instruction(key: str, value: str, session: str, path: Path | None = None) -> Suggestion | None:
    """A one-time style instruction was given (it applied to this session only): counted, then acted on by level."""
    memory = load(path)
    if memory.learning_paused or key not in KEYS or value not in KEYS[key]:
        return None
    name = f"{key}={value}"
    signals = dict(memory.learning.signals)
    entry = dict(signals.get(name, {"count": 0, "sessions": []}))
    entry["count"] = entry["count"] + 1
    entry["sessions"] = ([s for s in entry["sessions"] if s != session] + [session])[-SESSIONS_KEPT:]
    signals[name] = entry
    learning = replace(memory.learning, signals=signals)
    return _act(memory, learning, key, value, _instruction_level(learning, key, value), "instructions", path)


@_one_change
def record_sort(key: str, task: int | None = None, session: str = "", path: Path | None = None) -> Suggestion | None:
    """A sort completed with this key: counted, then acted on by level."""
    memory = load(path)
    if memory.learning_paused or key not in KEYS["organise_by"]:
        return None
    recent = (memory.learning.recent_sorts + ({"key": key, "task": task, "session": session},))[-SORT_WINDOW:]
    learning = replace(memory.learning, recent_sorts=recent)
    return _act(memory, learning, "organise_by", key, _sort_level(learning, key), "sorts", path)


@_one_change
def sort_undone(task: int, path: Path | None = None) -> bool:
    """A completed sort was undone in full: it is no longer evidence of a habit. True if it was counted."""
    memory = load(path)
    recent = tuple(s for s in memory.learning.recent_sorts if s["task"] != task)
    if recent == memory.learning.recent_sorts:
        return False
    _save(replace(memory, learning=replace(memory.learning, recent_sorts=recent)), path)
    return True


def suggested(memory: Memory, key: str, value: str) -> int | None:
    """The evidence behind a suggestion the user is now accepting (/memory set): None if it was not suggested."""
    if f"{key}={value}" not in memory.learning.offered:
        return None
    return _evidence(memory.learning, key, value)[0]


@_one_change
def dismiss(key: str, path: Path | None = None) -> tuple[Memory, list[str]]:
    """The user turns down the habits noticed for `key`: none of them is suggested or saved until reconsidered."""
    key = normal_key(key)
    memory = load(path)
    noticed = {o for o in memory.learning.offered if o.startswith(key + "=")}
    noticed |= {n for n in memory.learning.signals if n.startswith(key + "=")}
    if key == "organise_by":
        noticed |= {f"organise_by={s['key']}" for s in memory.learning.recent_sorts}
    added = sorted(noticed - set(memory.learning.dismissed))
    if added:
        memory = replace(memory, learning=replace(memory.learning, dismissed=memory.learning.dismissed + tuple(added)))
        _save(memory, path)
    return memory, added


@_one_change
def reconsider(key: str | None = None, path: Path | None = None) -> tuple[Memory, list[Suggestion]]:
    """Make dismissed and already-shown habits (for `key`, or all) eligible again, and list those that currently
    qualify as suggestions (nothing is saved here)."""
    memory = load(path)
    prefix = (normal_key(key) + "=") if key else ""
    keep = lambda names: tuple(n for n in names if not n.startswith(prefix)) if prefix else ()  # noqa: E731
    learning = replace(memory.learning, offered=keep(memory.learning.offered), dismissed=keep(memory.learning.dismissed))
    memory = replace(memory, learning=learning)
    _save(memory, path)
    candidates = {n for n in learning.signals} | {f"organise_by={s['key']}" for s in learning.recent_sorts}
    found = []
    for name in sorted(candidates):
        k, v = name.split("=", 1)
        if (prefix and not name.startswith(prefix)) or k in memory.values:
            continue
        level = _sort_level(learning, v) if k == "organise_by" else _instruction_level(learning, k, v)
        if level != "low":
            count, sessions = _evidence(learning, k, v)
            found.append(Suggestion(k, v, "sorts" if k == "organise_by" else "instructions", count, sessions))
    return memory, found


@_one_change
def save_personality(profile: Any, path: Path | None = None) -> Memory:
    """Keep a custom personality as the default (only after the user's explicit yes)."""
    memory = replace(load(path), personality=profile)
    _save(memory, path)
    return memory


@_one_change
def forget_personality(path: Path | None = None) -> tuple[Memory, bool]:
    memory = load(path)
    if memory.personality is None:
        return memory, False
    memory = replace(memory, personality=None)
    _save(memory, path)
    return memory, True


def effective(memory: Memory, session: dict[str, str] | None = None, personality: Any = None) -> dict[str, Any]:
    """The style in force (D-111), lowest layer first: Syami's defaults; the individual saved preferences; the active
    custom personality (this session's, else the saved default: its traits replace the matching preferences, and it
    adds manner traits such as tone); this session's one-time instructions (newer and more specific, so they win).
    An explicit instruction in the current message wins over all of these for that reply (`reply_budget`, and the
    prompt's rule)."""
    values: dict[str, Any] = dict(DEFAULTS)
    values.update({k: p.value for k, p in memory.values.items()})
    if personality is not None:
        values.update(personality.values())
    values.update(session or {})
    return values


_MANNER = (("tone", {"warm": "warm tone", "direct": "direct, frank tone"}),
           ("formality", {"casual": "casual", "formal": "formal"}),
           ("expressiveness", {"restrained": "restrained", "expressive": "expressive"}))


def describe_style(values: dict[str, Any]) -> str:
    """The line the language model sees about the reply style (only what differs from the defaults)."""
    parts = []
    if values.get("reply_length") != DEFAULTS["reply_length"]:
        parts.append(f"replies {values['reply_length']}")
    if values.get("humour") != DEFAULTS["humour"]:
        parts.append({"off": "no humour", "playful": "playful humour"}.get(values["humour"], "light humour"))
    if values.get("explanations") != DEFAULTS["explanations"]:
        parts.append(f"{values['explanations']} explanations")
    if values.get("language") != DEFAULTS["language"]:
        parts.append(f"language {values['language']}")
    for trait, words in _MANNER:
        if values.get(trait) in words:
            parts.append(words[values[trait]])
    if values.get("challenge"):
        parts.append("question the user's assumptions and point out flaws, politely but frankly")
    if values.get("patient"):
        parts.append("patient, step by step")
    return "; ".join(parts)


# --- how long this reply should be (D-111) ------------------------------------------------------------------------

_SHORT_NOW = re.compile(r"\b(?:briefly|in brief|in short|short answer|in one line|one line|quick(?:ly)?|tl;?dr|"
                        r"concisely|in a sentence|keep it short)\b", re.I)
_DETAILED_NOW = re.compile(r"\b(?:in (?:more |full |great )?detail|detailed|thoroughly|step by step|in depth|"
                           r"elaborate|at length)\b", re.I)
_EXPLAIN = re.compile(r"\b(?:explain|explanation|why|how (?:does|do|did|is|are|can|would|should)|walk me through|"
                      r"what(?:'s| is) the difference|tell me (?:how|why)|samjha(?:o|ao|na)?|kaise|kyun|kyon)\b", re.I)


def reply_budget(values: dict[str, Any], message: str) -> str:
    """short | normal | detailed for the reply to `message`: (1) a length the message itself asks for ("briefly",
    "in detail"); (2) for a request to explain something, the `explanations` preference (detailed, or brief: no
    longer than a normal reply); (3) otherwise `reply_length`."""
    if _SHORT_NOW.search(message):
        return "short"
    if _DETAILED_NOW.search(message):
        return "detailed"
    length = values.get("reply_length", "normal")
    if _EXPLAIN.search(message):
        if values.get("explanations") == "detailed" or values.get("patient"):
            return "detailed"
        return "short" if length == "short" else "normal"
    return length


# --- explicit instructions about Syami's style (deterministic; no model) ------------------------------------------

@dataclass(frozen=True)
class Instruction:
    key: str
    value: str
    persistent: bool  # "from now on", "always", "by default": saved
    correction: bool  # "actually, ...": updates an existing saved value


_PERSIST = re.compile(r"\b(?:from now on|from here on|going forward|in future|in the future|by default|always|"
                      r"every time|hamesha|aage se)\b", re.I)
_CORRECTION = re.compile(r"^\s*(?:(?:actually|instead|rather|wait|i meant)\b|no\s*[,.!])", re.I)
_LEADING = re.compile(r"^(?:(?:actually|ok|okay|hey|syami|please|pls|also|and|so|instead|rather|wait|i meant|"
                      r"can you|could you|would you|will you|from now on|from here on|going forward|in future|"
                      r"in the future|by default|always|every time|hamesha|aage se)\s+)+")
_TRAILING = re.compile(r"(?:\s+(?:please|pls|from now on|from here on|going forward|in future|in the future|"
                       r"by default|always|every time|for me|for now|this time|thanks|thank you|hamesha|aage se|"
                       r"around|okay|ok))+$")
_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("reply_length", "short", r"(?:keep|make) (?:your |the )?(?:replies|answers|responses|it|them|things) "
                              r"(?:short|shorter|brief|concise)|(?:be|reply|answer) (?:more )?(?:brief|concise|short)|"
                              r"(?:short|shorter|brief) (?:replies|answers|responses)|less talking"),
    ("reply_length", "detailed", r"(?:keep|make) (?:your |the )?(?:replies|answers|responses) (?:long|longer|detailed)|"
                                 r"(?:longer|more detailed|fuller) (?:replies|answers|responses)"),
    ("reply_length", "normal", r"(?:normal|regular) (?:length )?(?:replies|answers|responses)"),
    ("explanations", "detailed", r"explain (?:things |stuff |everything |it )?(?:in )?(?:more |much more |a lot more |"
                                 r"full )?(?:detail|depth)|explain (?:things |stuff )?(?:more|fully)|"
                                 r"(?:more |more detailed |detailed )explanations"),
    ("explanations", "brief", r"(?:brief|short|shorter) explanations|explain (?:things |stuff )?(?:briefly|less)|"
                              r"less explanation|(?:don't|do not) explain (?:so much|everything)"),
    ("humour", "off", r"(?:don't|do not|stop|no) (?:joke|joking|jokes|being funny)|no (?:more )?(?:jokes|humou?r)|"
                      r"be serious|(?:don't|do not) be funny|(?:stop|enough|cut|drop|skip|quit) (?:with )?"
                      r"(?:the |all the |your |these )?(?:jokes|joking|humou?r)"),
    ("humour", "playful", r"be (?:more )?(?:funny|playful)|more (?:jokes|humou?r)|(?:you can|feel free to) joke"),
    ("humour", "light", r"(?:a little|a bit of|light|less) (?:humou?r|jokes|joking)"),
    ("language", "Hinglish", r"(?:let's |lets )?(?:use|speak|talk|reply|answer|chat|switch to|talk to me) (?:in )?hinglish|"
                             r"hinglish (?:mein|me) (?:baat karo|bolo|reply karo|baat kar)"),
    ("language", "English", r"(?:let's |lets )?(?:use|speak|talk|reply|answer|chat|switch to|talk to me) (?:in )?english|"
                            r"english (?:mein|me) (?:baat karo|bolo|reply karo)"),
)
_ORGANISE = re.compile(r"(?:organi[sz]e|sort|group|arrange)(?: things| files| everything| stuff)? by (?:file )?"
                       r"(type|kind|extension|ext|year|date|month|size)s?")


def read_instructions(text: str) -> list[Instruction]:
    """Explicit instructions about Syami's own style in `text`, when the whole message is such an instruction
    ("keep your replies short from now on", "actually, explain things in more detail", "don't joke around",
    "from now on, organise by date"). A search or task that merely contains such words is not one."""
    raw = text.strip()
    persistent = _PERSIST.search(raw) is not None
    correction = _CORRECTION.match(raw) is not None
    body = re.sub(r"^\s*no\s*[,.!]\s*", "", raw.lower())  # "no, keep it short": a correction, not "no jokes"
    body = re.sub(r"[.!?,;:]+", " ", body)
    body = re.sub(r"\s+", " ", body).strip()
    body = _TRAILING.sub("", _LEADING.sub("", body)).strip()
    if not body:
        return []
    found: list[Instruction] = []
    for clause in re.split(r"\s+(?:and|aur)\s+", body):
        clause = _TRAILING.sub("", _LEADING.sub("", clause.strip())).strip()
        if match := _ORGANISE.fullmatch(clause):
            if not persistent:
                return []  # "organise by date" alone is a request about files, not a default
            found.append(Instruction("organise_by", normal_value("organise_by", match.group(1)), True, correction))
            continue
        for key, value, pattern in _PATTERNS:
            if re.fullmatch(pattern, clause):
                found.append(Instruction(key, value, persistent, correction))
                break
        else:
            return []  # a clause that is not a style instruction: the message is something else
    return found
