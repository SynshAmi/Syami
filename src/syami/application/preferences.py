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
    """M5 (D-113): evidence of habits, as counts only (never message text). `signals`: "key=value" -> the number of
    one-time instructions and the distinct sessions they came from; `recent_sorts`: the keys of the last completed
    sorts; `offered`: the suggestions already shown (each is shown once)."""
    signals: dict[str, dict] = field(default_factory=dict)
    recent_sorts: tuple[str, ...] = ()
    offered: tuple[str, ...] = ()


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
    sorts = tuple(s for s in raw.get("recent_sorts", []) if s in KEYS["organise_by"])[-SORT_WINDOW:]         if isinstance(raw.get("recent_sorts"), list) else ()
    offered = tuple(o for o in raw.get("offered", []) if _signal_key(o)) if isinstance(raw.get("offered"), list) else ()
    return Learning(signals, sorts, offered)


def _save(memory: Memory, path: Path | None = None) -> None:
    from syami.infrastructure.runtime.settings_file import update_section

    section: dict = {"learning_paused": memory.learning_paused,
                     "values": {k: {"value": p.value, "source": p.source, "updated": p.updated, "evidence": p.evidence}
                                for k, p in memory.values.items()}}
    if memory.personality is not None:
        section["personality"] = memory.personality.stored()
    learning = memory.learning
    if learning.signals or learning.recent_sorts or learning.offered:
        section["learning"] = {"signals": learning.signals, "recent_sorts": list(learning.recent_sorts),
                               "offered": list(learning.offered)}
    problem = update_section(path or settings_path(), SECTION, section)
    if problem is not None:
        raise PreferenceError(f"Nothing was saved: {problem}.")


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


def forget(key: str, path: Path | None = None) -> tuple[Memory, bool]:
    key = normal_key(key)
    memory = load(path)
    learning = _without_key(memory.learning, key)  # forgetting a preference also forgets the evidence for it (M5)
    if key not in memory.values and learning == memory.learning:
        return memory, False
    values = {k: v for k, v in memory.values.items() if k != key}
    memory = replace(memory, values=values, learning=learning)
    _save(memory, path)
    return memory, True


def clear(path: Path | None = None) -> Memory:
    memory = Memory({}, load(path).learning_paused)  # the saved personality and all learning evidence go too
    _save(memory, path)
    return memory


def set_paused(paused: bool, path: Path | None = None) -> Memory:
    memory = replace(load(path), learning_paused=paused)
    _save(memory, path)
    return memory


# --- M5: noticing habits and suggesting them (D-113) --------------------------------------------------------------
# Thresholds from the approved plan (D-107): a communication habit is the same one-time instruction at least
# INSTRUCTION_THRESHOLD times across at least INSTRUCTION_SESSIONS sessions; an organising habit is the same sort key
# in at least SORT_THRESHOLD of the last SORT_WINDOW completed sorts. A habit is only ever SUGGESTED, once, as the
# /memory set command; nothing is saved until the user runs it. No suggestion when the key already has a saved value
# (a saved value is never overwritten or contradicted), and nothing is recorded while learning is paused.
INSTRUCTION_THRESHOLD = 5
INSTRUCTION_SESSIONS = 2
SORT_THRESHOLD = 3
SORT_WINDOW = 5
SESSIONS_KEPT = 10


@dataclass(frozen=True)
class Suggestion:
    key: str
    value: str
    reason: str  # "instructions" | "sorts"
    count: int

    @property
    def command(self) -> str:
        return f"/memory set {self.key} {self.value}"


def _without_key(learning: Learning, key: str) -> Learning:
    keep = {name: entry for name, entry in learning.signals.items() if not name.startswith(key + "=")}
    return Learning(keep, () if key == "organise_by" else learning.recent_sorts,
                    tuple(o for o in learning.offered if not o.startswith(key + "=")))


def _suggest(memory: Memory, learning: Learning, key: str, value: str, reason: str, count: int) -> Suggestion | None:
    name = f"{key}={value}"
    if key in memory.values or name in learning.offered:
        return None
    return Suggestion(key, value, reason, count)


def record_instruction(key: str, value: str, session: str, path: Path | None = None) -> Suggestion | None:
    """A one-time style instruction was given (it applied to this session only). Counted; a suggestion when the
    habit is clear. Nothing is saved as a preference here."""
    memory = load(path)
    if memory.learning_paused or key not in KEYS or value not in KEYS[key]:
        return None
    name = f"{key}={value}"
    signals = dict(memory.learning.signals)
    entry = dict(signals.get(name, {"count": 0, "sessions": []}))
    entry["count"] = entry["count"] + 1
    sessions = [s for s in entry["sessions"] if s != session] + [session]
    entry["sessions"] = sessions[-SESSIONS_KEPT:]
    signals[name] = entry
    learning = replace(memory.learning, signals=signals)
    suggestion = None
    if entry["count"] >= INSTRUCTION_THRESHOLD and len(set(entry["sessions"])) >= INSTRUCTION_SESSIONS:
        suggestion = _suggest(memory, learning, key, value, "instructions", entry["count"])
    if suggestion is not None:
        learning = replace(learning, offered=learning.offered + (name,))
    _save(replace(memory, learning=learning), path)
    return suggestion


def record_sort(key: str, path: Path | None = None) -> Suggestion | None:
    """A sort completed with this key. A suggestion when the same key is a clear habit."""
    memory = load(path)
    if memory.learning_paused or key not in KEYS["organise_by"]:
        return None
    recent = (memory.learning.recent_sorts + (key,))[-SORT_WINDOW:]
    learning = replace(memory.learning, recent_sorts=recent)
    count = recent.count(key)
    suggestion = _suggest(memory, learning, "organise_by", key, "sorts", count) if count >= SORT_THRESHOLD else None
    if suggestion is not None:
        learning = replace(learning, offered=learning.offered + (f"organise_by={key}",))
    _save(replace(memory, learning=learning), path)
    return suggestion


def suggested(memory: Memory, key: str, value: str) -> int | None:
    """The evidence behind a suggestion the user is now accepting (/memory set): None if it was not suggested."""
    if f"{key}={value}" not in memory.learning.offered:
        return None
    if key == "organise_by":
        return memory.learning.recent_sorts.count(value)
    return int(memory.learning.signals.get(f"{key}={value}", {}).get("count", 0))


def save_personality(profile: Any, path: Path | None = None) -> Memory:
    """Keep a custom personality as the default (only after the user's explicit yes)."""
    memory = replace(load(path), personality=profile)
    _save(memory, path)
    return memory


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
                      r"be serious|(?:don't|do not) be funny"),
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
