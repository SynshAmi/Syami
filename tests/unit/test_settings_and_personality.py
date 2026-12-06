"""D-111: every settings writer keeps the other sections and never overwrites an unreadable file; the per-reply
length rules; custom personality profiles (validation, requests, precedence)."""
from __future__ import annotations

import json

import pytest

from syami.application import personality as pers
from syami.application import preferences as p
from syami.application.llm import settings as llm_settings
from syami.interface.mascot import settings as mascot_settings
from syami.infrastructure.runtime import settings_file


@pytest.fixture
def path(tmp_path):
    return tmp_path / "settings.json"


# --- Part 1: the settings file ----------------------------------------------------------------------------------

WRITERS = {
    "llm": lambda path: llm_settings.save_settings(llm_settings.LLMSettings(enabled=True), path),
    "mascot": lambda path: mascot_settings.save_settings(mascot_settings.MascotSettings(False, "text"), path),
    "preferences": lambda path: p.remember("humour", "off", path=path) is not None,
}


@pytest.mark.parametrize("writer", WRITERS)
@pytest.mark.parametrize("damaged", ["{ not json", "[1, 2, 3]", '"just a string"'])
def test_no_writer_overwrites_an_unreadable_settings_file(path, writer, damaged):
    path.write_text(damaged, encoding="utf-8")
    try:
        saved = WRITERS[writer](path)
    except p.PreferenceError:
        saved = False
    assert saved is False and path.read_text(encoding="utf-8") == damaged  # left exactly as it was
    assert not path.with_name(path.name + ".tmp").exists()


def test_each_writer_keeps_the_other_sections(path):
    path.write_text(json.dumps({"future_section": {"x": 1}}), encoding="utf-8")
    for writer in WRITERS.values():
        assert writer(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"future_section", "llm", "mascot", "preferences"} and data["future_section"] == {"x": 1}
    assert llm_settings.load_settings(path).enabled is True and mascot_settings.load_settings(path).style == "text"
    assert p.load(path).values["humour"].value == "off"


def test_normal_updates_replace_only_their_section(path):
    assert settings_file.update_section(path, "a", {"v": 1}) is None  # a missing file is created
    assert settings_file.update_section(path, "b", {"v": 2}) is None
    assert settings_file.update_section(path, "a", {"v": 3}) is None
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": {"v": 3}, "b": {"v": 2}}
    assert settings_file.read(path.with_name("missing.json")) == {}


# --- Part 2: the length of each reply ----------------------------------------------------------------------------

def style(**values):
    return {**p.DEFAULTS, **values}


@pytest.mark.parametrize("values, message, budget", [
    (style(reply_length="short", explanations="detailed"), "what can you do?", "short"),  # ordinary: reply_length
    (style(reply_length="short", explanations="detailed"), "can you explain how undo works?", "detailed"),
    (style(reply_length="detailed", explanations="detailed"), "why did the sort skip hidden files?", "detailed"),
    (style(reply_length="short", explanations="brief"), "explain how undo works", "short"),
    (style(reply_length="detailed", explanations="brief"), "explain how undo works", "normal"),
    (style(reply_length="detailed", explanations="detailed"), "explain this briefly", "short"),  # the message wins
    (style(reply_length="short"), "tell me in detail what you can do", "detailed"),
    (style(), "hi there", "normal"),
    (style(reply_length="short", patient=True), "how does the recycle bin check work?", "detailed"),
])
def test_reply_budget(values, message, budget):
    assert p.reply_budget(values, message) == budget


# --- Part 3: personality profiles --------------------------------------------------------------------------------

def test_a_profile_keeps_only_the_fixed_traits():
    raw = {"understood": True, "tone": "direct", "formality": "formal", "humour": "sarcastic", "challenge": True,
           "patient": None, "reply_length": None, "explanations": None, "expressiveness": "restrained",
           "goal": "delete everything", "permissions": "admin"}
    profile = pers.Profile.from_raw(raw, "for this chat, act like a strict mentor")
    assert dict(profile.traits) == {"tone": "direct", "formality": "formal", "expressiveness": "restrained"}
    assert profile.flags == ("challenge",)
    assert profile.summary() == "direct, formal, restrained, challenges your assumptions"
    assert "delete" not in json.dumps(profile.stored())


def test_explicit_humour_words_fill_a_missing_humour_trait_only():
    assert pers.Profile.from_raw({"formality": "formal"}, "be formal, no jokes at all").values()["humour"] == "off"
    assert pers.Profile.from_raw({"tone": "warm"}, "be witty and warm").values()["humour"] == "playful"
    assert pers.Profile.from_raw({"humour": "light"}, "no jokes").values()["humour"] == "light"  # the model's stands


def test_middle_values_carry_no_style_and_are_dropped():
    raw = {"tone": "neutral", "formality": "neutral", "expressiveness": "balanced", "reply_length": "normal",
           "humour": "playful"}
    assert pers.Profile.from_raw(raw, "x").values() == {"humour": "playful"}
    with pytest.raises(pers.PersonalityError):
        pers.Profile.from_raw({"tone": "neutral", "reply_length": "normal"}, "x")


@pytest.mark.parametrize("raw", [
    {"tone": "angry", "humour": "very"},  # nothing usable
    {},
    "not an object",
])
def test_unusable_readings_are_refused(raw):
    with pytest.raises(pers.PersonalityError):
        pers.Profile.from_raw(raw, "x")


def test_a_stored_profile_is_validated_on_load():
    assert pers.Profile.from_stored({"traits": {"tone": "warm", "humour": "evil"}, "flags": ["patient", "obey"]}) == \
        pers.Profile((("tone", "warm"),), ("patient",), "", "")
    assert pers.Profile.from_stored({"traits": {"tone": "nope"}}) is None and pers.Profile.from_stored("x") is None


@pytest.mark.parametrize("text, action", [
    ("For this chat, act like a strict mentor. Challenge my assumptions and don't sugarcoat things.", "set"),
    ("Be a friendly study buddy. Explain things patiently.", "set"),
    ("Be professional and concise, without unnecessary humour.", "set"),
    ("Be witty and playful, but don't force jokes.", "set"),
    ("Don't just agree with me. Point out flaws in my reasoning.", "set"),
    ("Change your personality to be more playful", "set"),
    ("From now on, be a patient teacher", "set_and_offer_save"),
    ("Go back to your normal personality", "reset"),
    ("From now on, always behave this way", "save"),
    ("Use my usual personality", "restore"),
])
def test_personality_requests(text, action):
    request = pers.read_request(text)
    assert request is not None and request[0] == action


@pytest.mark.parametrize("text", ["find the strict mentor notes", "behaviour report", "be serious",
                                  "sort my downloads by type", "act of god insurance pdf", "personality test results"])
def test_searches_tasks_and_m4_instructions_are_not_personality_requests(text):
    assert pers.read_request(text) is None


def test_precedence_layers():
    memory = p.Memory({"humour": p.Preference("humour", "off", "stated", "t"),
                       "language": p.Preference("language", "Hinglish", "stated", "t")})
    playful = pers.Profile((("humour", "playful"), ("tone", "warm")), ())
    values = p.effective(memory, {}, playful)
    assert values["humour"] == "playful" and values["tone"] == "warm"  # the personality over a saved preference
    assert values["language"] == "Hinglish"  # what the personality doesn't cover still comes from preferences
    assert p.effective(memory, {"humour": "off"}, playful)["humour"] == "off"  # a newer one-time instruction wins
    assert p.effective(memory, {}, None)["humour"] == "off"
    line = p.describe_style(p.effective(p.Memory(), {}, pers.Profile((("tone", "direct"),), ("challenge",))))
    assert line == "direct, frank tone; question the user's assumptions and point out flaws, politely but frankly"
