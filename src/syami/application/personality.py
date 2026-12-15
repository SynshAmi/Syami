"""A custom personality for the chat (M4 extension, D-111).

The user describes how Syami should talk ("for this chat, act like a strict mentor, don't sugarcoat things"). The
local model reads the description ONCE into a small profile of fixed traits with closed values; the profile, not the
description, is what shapes later replies. Nothing else is stored: no free prompt text, nothing executable.

    tone            warm | neutral | direct
    formality       casual | neutral | formal
    expressiveness  restrained | balanced | expressive
    humour          off | light | playful            (the same values as the M4 preference)
    reply_length    short | normal | detailed        (the same values as the M4 preference)
    explanations    brief | detailed                 (the same values as the M4 preference)
    challenge       true: question the user's assumptions and point out flaws
    patient         true: explain step by step, without rushing

Every trait is optional (unset = the layer below decides). The profile shapes conversational replies only: it never
reaches search, task interpretation, selection, previews, approval, execution, undo, reports or errors.

Lifecycle: a profile applies to the current session; saving it as the default needs an explicit yes, and it is then
kept in the preferences section of settings.json (application/preferences.py).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any, Callable

TRAITS: dict[str, tuple[str, ...]] = {
    "tone": ("warm", "neutral", "direct"),
    "formality": ("casual", "neutral", "formal"),
    "expressiveness": ("restrained", "balanced", "expressive"),
    "humour": ("off", "light", "playful"),
    "reply_length": ("short", "normal", "detailed"),
    "explanations": ("brief", "detailed"),
}
FLAGS = ("challenge", "patient")
SHARED = ("humour", "reply_length", "explanations")  # the traits that are also M4 preferences
_NEUTRAL = ("neutral", "balanced", "normal")
_NO_HUMOUR = re.compile(r"\b(?:no|without(?:\s+(?:any|unnecessary))?|zero)\s+(?:jokes|humou?r|banter)\b|\b(?:don'?t|do not)"
                        r"\s+joke\b|\bno\s+jokes\b", re.I)
_PLAYFUL = re.compile(r"\b(?:witty|playful|funny|jokey)\b", re.I)
PROMPT = Path(__file__).with_name("interpreter") / "prompts" / "personality_v1.md"
PROMPT_VERSION = "personality-v1"
MAX_DESCRIPTION = 160  # the user's words, kept for display only (never given to the model again)


class PersonalityError(ValueError):
    """The description could not be turned into a profile; the previous personality stays."""


@dataclass(frozen=True)
class Profile:
    traits: tuple[tuple[str, str], ...]  # (trait, value), sorted
    flags: tuple[str, ...] = ()  # "challenge", "patient"
    description: str = ""
    updated: str = ""

    @classmethod
    def from_raw(cls, raw: Any, description: str) -> "Profile":
        """A validated profile from the model's output: unknown fields and values are dropped. Raises
        PersonalityError when nothing usable is left."""
        if not isinstance(raw, dict):
            raise PersonalityError("that didn't read as a description of how I should talk")
        # the middle values say nothing about a style; kept, they would override the user's saved preferences
        found = {k: raw[k] for k in TRAITS if raw.get(k) in TRAITS[k] and raw[k] not in _NEUTRAL}
        if "humour" not in found:  # explicit words the small model sometimes misses ("no jokes at all")
            if _NO_HUMOUR.search(description):
                found["humour"] = "off"
            elif _PLAYFUL.search(description):
                found["humour"] = "playful"
        traits = tuple(sorted(found.items()))
        flags = tuple(f for f in FLAGS if raw.get(f) is True)
        if not traits and not flags:
            raise PersonalityError("I couldn't turn that into a style I can follow")
        return cls(traits, flags, " ".join(description.split())[:MAX_DESCRIPTION],
                   datetime.now().isoformat(timespec="seconds"))

    @classmethod
    def from_stored(cls, raw: Any) -> "Profile | None":
        if not isinstance(raw, dict):
            return None
        traits = raw.get("traits") if isinstance(raw.get("traits"), dict) else {}
        flags = raw.get("flags") if isinstance(raw.get("flags"), list) else []
        clean = tuple(sorted((k, v) for k, v in traits.items() if k in TRAITS and v in TRAITS[k]))
        clean_flags = tuple(f for f in FLAGS if f in flags)
        if not clean and not clean_flags:
            return None
        description = raw.get("description") if isinstance(raw.get("description"), str) else ""
        return cls(clean, clean_flags, description[:MAX_DESCRIPTION], str(raw.get("updated") or ""))

    def stored(self) -> dict:
        return {"traits": dict(self.traits), "flags": list(self.flags), "description": self.description,
                "updated": self.updated}

    def values(self) -> dict[str, Any]:
        values: dict[str, Any] = dict(self.traits)
        values.update({flag: True for flag in self.flags})
        return values

    def summary(self) -> str:
        """In plain words, from the validated traits (not from the model's text)."""
        words = {("tone", "warm"): "warm", ("tone", "neutral"): "neutral tone", ("tone", "direct"): "direct",
                 ("formality", "casual"): "casual", ("formality", "neutral"): "neither formal nor casual",
                 ("formality", "formal"): "formal", ("expressiveness", "restrained"): "restrained",
                 ("expressiveness", "balanced"): "balanced", ("expressiveness", "expressive"): "expressive",
                 ("humour", "off"): "no jokes", ("humour", "light"): "a little humour",
                 ("humour", "playful"): "playful", ("reply_length", "short"): "short replies",
                 ("reply_length", "normal"): "normal-length replies", ("reply_length", "detailed"): "detailed replies",
                 ("explanations", "brief"): "brief explanations", ("explanations", "detailed"): "detailed explanations"}
        traits = dict(self.traits)
        parts = [words[(key, traits[key])] for key in TRAITS if key in traits]
        if "challenge" in self.flags:
            parts.append("challenges your assumptions")
        if "patient" in self.flags:
            parts.append("patient, step by step")
        return ", ".join(parts)


# --- recognising a personality request (deterministic; no model) ---------------------------------------------------

_SCOPE = (r"(?:(?:for|in)\s+(?:this|the\s+rest\s+of\s+this)\s+(?:chat|session|conversation)|for\s+now|from\s+now\s+on|"
          r"going\s+forward|okay|ok|please|hey\s+syami|syami)[,:]?\s+")
_SAVE = re.compile(r"^(?:(?:from\s+now\s+on|going\s+forward|always)[,]?\s+)+(?:always\s+)?(?:behave|be|act|talk|stay)\s+"
                   r"(?:like\s+)?(?:this|that)(?:\s+way)?\b|^(?:save|keep|remember)\s+(?:this|that|the\s+current)\s+"
                   r"(?:personality|style)\b|^make\s+(?:this|that)\s+(?:my|your)\s+default\b", re.I)
_RESET = re.compile(r"^(?:please\s+)?(?:(?:go|switch|get)\s+back\s+to|return\s+to|back\s+to|reset\s+to)\s+(?:your\s+)?"
                    r"(?:normal|default|regular|original|old|usual\s+self)\s*(?:personality|self|style|mode|tone)?\b"
                    r"|^(?:reset|drop|clear)\s+(?:your|the)\s+personality\b|^be\s+(?:your|you)\s*self\s+again\b"
                    r"|^stop\s+(?:acting|behaving)\s+like\b", re.I)
_RESTORE = re.compile(r"^(?:please\s+)?(?:use|go\s+back\s+to|switch\s+(?:back\s+)?to|restore|load)\s+my\s+(?:usual|saved|"
                      r"default|own|regular)\s+(?:personality|style)\b", re.I)
_ADJECTIVES = (r"professional|formal|casual|friendly|warm|direct|blunt|strict|witty|playful|patient|gentle|honest|"
               r"critical|concise|chill|relaxed|encouraging|supportive|polite|kind|calm|cheerful|sassy|sarcastic|nerdy|"
               r"enthusiastic|brutally|harsh|tough|nice|sweet|chatty|quiet|humble|confident")
_SET = re.compile(
    rf"^(?:{_SCOPE})*(?:"
    r"(?:act|behave|talk|speak|respond|reply|write)\s+(?:like|as)\s+(?:a|an|my|the|if|someone)\b"
    r"|be\s+(?:a|an|my|like)\s+\w"
    rf"|be\s+(?:more\s+|less\s+|very\s+|really\s+|a\s+bit\s+(?:more\s+)?)?(?:{_ADJECTIVES})\b"
    r"|(?:change|switch|set|adjust|update)\s+your\s+(?:personality|style|tone|attitude|vibe)\b"
    r"|(?:don'?t|do\s+not)\s+(?:just\s+)?(?:agree\s+with\s+(?:me|everything)|sugar-?coat|be\s+a\s+yes-?man)"
    r"|(?:challenge|question)\s+my\s+(?:assumptions|reasoning|ideas|thinking|plans?)"
    r"|point\s+out\s+(?:the\s+)?(?:flaws|mistakes|holes|weaknesses|problems))", re.I)
_PERSIST = re.compile(r"^\s*(?:from\s+now\s+on|going\s+forward|always)\b", re.I)


def read_request(text: str) -> tuple[str, str] | None:
    """("set" | "set_and_offer_save" | "reset" | "restore" | "save", the description) when the whole message is
    about Syami's personality; otherwise None (searches and tasks are never personality requests)."""
    stripped = text.strip()
    if _SAVE.match(stripped):
        return "save", ""
    if _RESTORE.match(stripped):
        return "restore", ""
    if _RESET.match(stripped):
        return "reset", ""
    if _SET.match(stripped):
        return ("set_and_offer_save" if _PERSIST.match(stripped) else "set"), stripped
    return None


# --- reading a description with the model (once per request) ---------------------------------------------------------

def schema() -> dict:
    properties: dict[str, Any] = {trait: {"enum": [*values, None]} for trait, values in TRAITS.items()}
    properties.update({flag: {"type": ["boolean", "null"]} for flag in FLAGS})
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def interpret(chat: Callable[..., Any], description: str) -> Profile:
    """One model call; raises PersonalityError (or the runtime's errors) when no profile can be made."""
    messages = [{"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
                {"role": "user", "content": f"Description: {description}"}]
    result = chat(messages, schema=schema(), max_tokens=120, temperature=0.0, purpose="personality")
    try:
        raw = json.loads(result.content)
    except ValueError as error:
        raise PersonalityError("the model's answer was not readable") from error
    return Profile.from_raw(raw, description)
