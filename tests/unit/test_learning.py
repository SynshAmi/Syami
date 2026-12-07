"""M5 (D-113): habits as counts, suggestions once, never saved without the user."""
from __future__ import annotations

import json

import pytest

from syami.application import preferences as p


@pytest.fixture
def path(tmp_path):
    return tmp_path / "settings.json"


def say(path, n, session, key="reply_length", value="short"):
    return [p.record_instruction(key, value, session, path) for _ in range(n)]


def test_one_off_and_single_session_habits_are_not_suggested(path):
    assert say(path, 1, "s1") == [None]
    assert say(path, 6, "s1") == [None] * 6  # many times, but one session
    assert p.load(path).values == {}


def test_five_instructions_across_two_sessions_give_one_suggestion(path):
    assert say(path, 3, "s1") == [None] * 3
    first, second = say(path, 2, "s2")
    assert first is None and second is not None and second.command == "/memory set reply_length short"
    assert say(path, 3, "s3") == [None] * 3  # shown once only
    assert p.load(path).values == {}  # nothing saved without the user


def test_no_suggestion_against_a_saved_value(path):
    p.remember("reply_length", "normal", path=path)
    say(path, 3, "s1")
    assert say(path, 3, "s2") == [None] * 3
    assert p.load(path).values["reply_length"].value == "normal"


def test_paused_learning_records_nothing(path):
    p.set_paused(True, path)
    say(path, 5, "s1")
    say(path, 5, "s2")
    assert p.record_sort("type", path) is None
    memory = p.load(path)
    assert memory.learning == p.Learning() and memory.values == {}


def test_sorts_three_of_the_last_five(path):
    assert [p.record_sort(k, path) for k in ("type", "year", "type", "size")] == [None] * 4
    suggestion = p.record_sort("type", path)
    assert suggestion is not None and suggestion.key == "organise_by" and suggestion.value == "type"
    assert p.record_sort("type", path) is None  # once
    for key in ("year", "month", "size", "year", "month"):
        p.record_sort(key, path)
    assert p.load(path).learning.recent_sorts == ("year", "month", "size", "year", "month")  # a window of five


def test_accepting_marks_the_source_and_forget_and_clear_remove_the_evidence(path):
    say(path, 3, "s1")
    say(path, 2, "s2")
    memory = p.load(path)
    count = p.suggested(memory, "reply_length", "short")
    assert count == 5 and p.suggested(memory, "humour", "off") is None
    p.remember("reply_length", "short", "confirmed", path, evidence=count)
    entry = p.load(path).values["reply_length"]
    assert entry.source == "confirmed" and entry.evidence == 5
    p.forget("reply_length", path)
    assert p.load(path).learning.signals == {} and p.load(path).learning.offered == ()
    say(path, 2, "s1")
    p.record_sort("type", path)
    p.clear(path)
    assert p.load(path).learning == p.Learning()


def test_learning_survives_a_reload_and_damaged_evidence_is_dropped(path):
    say(path, 2, "s1")
    p.record_sort("month", path)
    assert p.load(path).learning.signals["reply_length=short"]["count"] == 2
    data = json.loads(path.read_text(encoding="utf-8"))
    data["preferences"]["learning"]["signals"]["mood=happy"] = {"count": 9, "sessions": ["x"]}
    data["preferences"]["learning"]["signals"]["humour=off"] = {"count": -2, "sessions": []}
    data["preferences"]["learning"]["recent_sorts"].append("colour")
    data["preferences"]["learning"]["offered"].append("rm -rf=/")
    path.write_text(json.dumps(data), encoding="utf-8")
    learning = p.load(path).learning
    assert set(learning.signals) == {"reply_length=short"} and learning.recent_sorts == ("month",)
    assert learning.offered == ()
    assert "kalman" not in path.read_text(encoding="utf-8")  # counts only, never message text
