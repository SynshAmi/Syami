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

from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re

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
class Memory:
    values: dict[str, Preference] = field(default_factory=dict)
    learning_paused: bool = False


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


def _read(path: Path) -> dict | None:
    """The settings as a dict; {} when there is no file; None when the file exists but cannot be read."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load(path: Path | None = None) -> Memory:
    data = _read(path or settings_path()) or {}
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
    return Memory(values, raw.get("learning_paused") is True)


def _save(memory: Memory, path: Path | None = None) -> None:
    target = path or settings_path()
    data = _read(target)
    if data is None:
        raise PreferenceError("Syami's settings file can't be read, so nothing was saved (it was left as it is).")
    data[SECTION] = {"learning_paused": memory.learning_paused,
                     "values": {k: {"value": p.value, "source": p.source, "updated": p.updated, "evidence": p.evidence}
                                for k, p in memory.values.items()}}
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temporary, target)
    except OSError as error:
        raise PreferenceError(f"Syami's settings file couldn't be written ({error.strerror or error}).") from error


def remember(key: str, value: str, source: str = "stated", path: Path | None = None) -> tuple[Memory, bool]:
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
                             current.evidence if current else 0)
    memory = Memory(values, memory.learning_paused)
    _save(memory, path)
    return memory, True


def forget(key: str, path: Path | None = None) -> tuple[Memory, bool]:
    key = normal_key(key)
    memory = load(path)
    if key not in memory.values:
        return memory, False
    values = {k: v for k, v in memory.values.items() if k != key}
    memory = Memory(values, memory.learning_paused)
    _save(memory, path)
    return memory, True


def clear(path: Path | None = None) -> Memory:
    memory = Memory({}, load(path).learning_paused)
    _save(memory, path)
    return memory


def set_paused(paused: bool, path: Path | None = None) -> Memory:
    memory = Memory(load(path).values, paused)
    _save(memory, path)
    return memory


def effective(memory: Memory, session: dict[str, str] | None = None) -> dict[str, str]:
    """The values in force: this session's one-time instructions, then saved values, then the defaults."""
    values = dict(DEFAULTS)
    values.update({k: p.value for k, p in memory.values.items()})
    values.update(session or {})
    return values


def describe_style(values: dict[str, str]) -> str:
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
    return "; ".join(parts)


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
