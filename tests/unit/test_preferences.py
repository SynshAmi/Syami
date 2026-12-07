"""Preferences (assistant plan M4, D-110): the store in settings.json, validation, precedence, and explicit style
instructions."""
from __future__ import annotations

import json

import pytest

from syami.application import preferences as p
from syami.application.llm import settings as llm_settings
from syami.application.session.router import route
from syami.domain.request import RequestKind


@pytest.fixture
def path(tmp_path):
    return tmp_path / "settings.json"


def test_nothing_saved_gives_the_defaults(path):
    memory = p.load(path)
    assert memory.values == {} and memory.learning_paused is False
    assert p.effective(memory) == p.DEFAULTS and p.describe_style(p.effective(memory)) == ""


def test_saved_values_survive_a_reload_with_their_metadata(path):
    p.remember("reply_length", "short", path=path)
    p.remember("organise_by", "date", path=path)  # an alias: stored as the allowed value
    p.set_paused(True, path)
    memory = p.load(path)
    assert memory.values["reply_length"].value == "short" and memory.values["reply_length"].source == "stated"
    assert memory.values["organise_by"].value == "year" and memory.values["reply_length"].updated
    assert memory.learning_paused is True


@pytest.mark.parametrize("key, value", [("mood", "happy"), ("humour", "sarcastic"), ("language", "French"),
                                        ("organise_by", "colour"), ("reply_length", "")])
def test_unknown_keys_and_values_are_refused(path, key, value):
    with pytest.raises(p.PreferenceError):
        p.remember(key, value, path=path)
    assert p.load(path).values == {}


def test_values_are_matched_case_insensitively_and_keys_have_aliases(path):
    p.remember("Language", "hinglish", path=path)
    p.remember("humor", "OFF", path=path)
    values = p.load(path).values
    assert values["language"].value == "Hinglish" and values["humour"].value == "off"


def test_forget_and_clear(path):
    p.remember("humour", "off", path=path)
    p.remember("language", "Hinglish", path=path)
    p.set_paused(True, path)
    memory, changed = p.forget("humour", path)
    assert changed and "humour" not in memory.values and "language" in p.load(path).values
    assert p.forget("humour", path)[1] is False
    cleared = p.clear(path)
    assert cleared.values == {} and p.load(path).values == {} and p.load(path).learning_paused is True


def test_an_inferred_value_never_replaces_a_stated_one(path):
    p.remember("reply_length", "short", "stated", path)
    memory, changed = p.remember("reply_length", "detailed", "inferred", path)
    assert not changed and memory.values["reply_length"].value == "short"
    p.remember("humour", "playful", "inferred", path)
    assert p.remember("humour", "off", "stated", path)[0].values["humour"].source == "stated"


def test_other_settings_are_kept_and_an_unreadable_file_is_never_overwritten(path):
    llm_settings.save_settings(llm_settings.LLMSettings(enabled=True), path)
    p.remember("humour", "off", path=path)
    assert llm_settings.load_settings(path).enabled is True
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == {"llm", "preferences"}
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(p.PreferenceError):
        p.remember("humour", "light", path=path)
    assert path.read_text(encoding="utf-8") == "{ not json"  # left as it was: no data lost


def test_damaged_entries_are_ignored(path):
    path.write_text(json.dumps({"preferences": {"learning_paused": "yes", "values": {
        "humour": {"value": "sarcastic", "source": "stated"}, "mood": {"value": "x", "source": "stated"},
        "language": {"value": "Hinglish", "source": "stated", "updated": "t", "evidence": -3}}}}), encoding="utf-8")
    memory = p.load(path)
    assert list(memory.values) == ["language"] and memory.values["language"].evidence == 0
    assert memory.learning_paused is False


def test_session_values_win_over_saved_ones(path):
    p.remember("humour", "playful", path=path)
    assert p.effective(p.load(path), {"humour": "off"})["humour"] == "off"
    assert p.describe_style(p.effective(p.load(path), {"language": "Hinglish"})) == "playful humour; language Hinglish"


# --- explicit instructions ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("Keep your replies short from now on.", [("reply_length", "short", True, False)]),
    ("Actually, explain things in more detail.", [("explanations", "detailed", False, True)]),
    ("Don't joke around.", [("humour", "off", False, False)]),
    ("no jokes please", [("humour", "off", False, False)]),
    ("No, keep it short.", [("reply_length", "short", False, True)]),
    ("Let's use Hinglish.", [("language", "Hinglish", False, False)]),
    ("English mein baat karo", [("language", "English", False, False)]),
    ("From now on, organise by date.", [("organise_by", "year", True, False)]),
    ("always sort by type", [("organise_by", "type", True, False)]),
    ("be serious and keep your replies short from now on", [("humour", "off", True, False),
                                                            ("reply_length", "short", True, False)]),
])
def test_instructions(text, expected):
    assert [(i.key, i.value, i.persistent, i.correction) for i in p.read_instructions(text)] == expected


@pytest.mark.parametrize("text", [
    "organise by date",  # without "from now on" it is about files, not a default
    "Organise my Downloads folder.",
    "notes on how to keep answers short in interviews",
    "short stories collection",
    "hinglish notes",
    "explain the kalman filter notes",
    "jokes for the farewell speech",
    "detailed project report",
])
def test_searches_and_tasks_are_not_instructions(text):
    assert p.read_instructions(text) == []


def test_the_router_sends_instructions_to_the_preference_handler():
    request = route("keep your replies short from now on")
    assert request is not None and request.kind is RequestKind.COMMAND and request.command == "prefer"
    memory = route("/memory set humour off")
    assert memory is not None and memory.command == "memory" and memory.args == ("set", "humour", "off")


@pytest.mark.parametrize("text", ["stop with the jokes please", "enough with the jokes", "cut the jokes", "drop the humour"])
def test_more_ways_to_say_no_jokes(text):
    """Found in the M6 real-model conversation: "stop with the jokes please" became a search (D-116)."""
    assert [(i.key, i.value) for i in p.read_instructions(text)] == [("humour", "off")]
