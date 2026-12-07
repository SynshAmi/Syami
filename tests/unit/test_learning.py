"""M5 (D-113, D-114): habits as counts; low / medium / high confidence; undone sorts; dismiss and reconsider."""
from __future__ import annotations

import json

import pytest

from syami.application import preferences as p


@pytest.fixture
def path(tmp_path):
    return tmp_path / "settings.json"


def say(path, n, session, key="reply_length", value="short"):
    return [p.record_instruction(key, value, session, path) for _ in range(n)]


def sort(path, key, task, session):
    return p.record_sort(key, task, session, path)


# --- levels for one-time instructions ---------------------------------------------------------------------------

def test_low_confidence_is_counted_only(path):
    assert say(path, 1, "s1") == [None]
    assert say(path, 9, "s1") == [None] * 9  # many times in one session is never enough
    assert p.load(path).values == {}


def test_medium_confidence_suggests_once_and_saves_nothing(path):
    say(path, 3, "s1")
    results = say(path, 2, "s2")
    assert results[0] is None and results[1] is not None and not results[1].saved
    assert results[1].command == "/memory set reply_length short"
    assert say(path, 1, "s2") == [None]  # not shown again
    assert p.load(path).values == {}


def test_high_confidence_saves_automatically_as_learned(path):
    say(path, 3, "s1")
    say(path, 3, "s2")
    results = say(path, 2, "s3")  # 8 instructions over 3 sessions
    learned = results[-1]
    assert learned is not None and learned.saved and learned.count == 8 and learned.sessions == 3
    entry = p.load(path).values["reply_length"]
    assert entry.value == "short" and entry.source == "inferred" and entry.evidence == 8


def test_conflicting_instructions_never_reach_high_confidence(path):
    say(path, 1, "s0", value="detailed")  # once, the opposite
    say(path, 3, "s1")
    say(path, 3, "s2")
    say(path, 4, "s3")
    assert "reply_length" not in p.load(path).values  # suggested at most, never saved


def test_language_is_suggested_but_never_saved_automatically(path):
    for session in ("s1", "s2", "s3", "s4"):
        say(path, 3, session, "language", "Hinglish")
    assert "language" not in p.load(path).values


def test_nothing_against_a_saved_value_and_nothing_while_paused(path):
    p.remember("reply_length", "normal", path=path)
    for session in ("s1", "s2", "s3"):
        assert say(path, 3, session) == [None] * 3
    assert p.load(path).values["reply_length"].source == "stated"
    p.set_paused(True, path)
    for session in ("s4", "s5", "s6"):
        assert say(path, 3, session, "humour", "off") == [None] * 3
    assert "humour" not in p.load(path).values and "humour=off" not in p.load(path).learning.signals


# --- sorts ------------------------------------------------------------------------------------------------------

def test_sorts_medium_and_high(path):
    assert sort(path, "type", 1, "s1") is None and sort(path, "year", 2, "s1") is None
    suggestion = sort(path, "type", 3, "s1") or sort(path, "type", 4, "s2")
    assert suggestion is not None and not suggestion.saved  # 3 of the last 5: suggested
    assert "organise_by" not in p.load(path).values
    learned = sort(path, "type", 5, "s3")  # 4 of the last 5, over 3 sessions: saved
    assert learned is not None and learned.saved and p.load(path).values["organise_by"].source == "inferred"


def test_sorts_in_one_session_are_never_high_confidence(path):
    for task in range(1, 6):
        sort(path, "type", task, "s1")
    assert "organise_by" not in p.load(path).values


def test_a_sort_undone_in_full_is_no_longer_evidence(path):
    sort(path, "type", 10, "s1")
    sort(path, "type", 11, "s2")
    assert p.sort_undone(11, path) is True
    assert [s["task"] for s in p.load(path).learning.recent_sorts] == [10]
    assert p.sort_undone(99, path) is False  # the undo of another task changes nothing
    assert sort(path, "type", 12, "s2") is None  # 2 of the last 5 again: still low


# --- forget, dismiss, reconsider ------------------------------------------------------------------------------------

def test_forgetting_a_learned_value_dismisses_it_until_reconsidered(path):
    for session in ("s1", "s2", "s3"):
        say(path, 3, session)
    assert p.load(path).values["reply_length"].source == "inferred"
    p.forget("reply_length", path)
    memory = p.load(path)
    assert "reply_length" not in memory.values and "reply_length=short" in memory.learning.dismissed
    for session in ("s4", "s5", "s6"):
        assert say(path, 3, session) == [None] * 3  # neither suggested nor learned again
    assert "reply_length" not in p.load(path).values
    memory, found = p.reconsider("reply_length", path)
    assert memory.learning.dismissed == () and [s.command for s in found] == ["/memory set reply_length short"]
    assert "reply_length" not in p.load(path).values  # reconsidering only suggests


def test_dismiss_turns_down_a_suggestion(path):
    say(path, 3, "s1")
    say(path, 2, "s2")  # suggested
    memory, added = p.dismiss("reply_length", path)
    assert added == ["reply_length=short"]
    for session in ("s3", "s4"):
        say(path, 3, session)  # would be high confidence
    assert "reply_length" not in p.load(path).values
    _, found = p.reconsider(None, path)
    assert found and found[0].key == "reply_length"


def test_accepting_and_clear(path):
    say(path, 3, "s1")
    say(path, 2, "s2")
    count = p.suggested(p.load(path), "reply_length", "short")
    assert count == 5 and p.suggested(p.load(path), "humour", "off") is None
    p.remember("reply_length", "short", "confirmed", path, evidence=count)
    assert p.load(path).values["reply_length"].source == "confirmed"
    p.dismiss("humour", path)
    p.clear(path)
    assert p.load(path).learning == p.Learning() and p.load(path).values == {}


def test_reload_old_format_and_damaged_evidence(path):
    path.write_text(json.dumps({"preferences": {"learning": {
        "signals": {"reply_length=short": {"count": 2, "sessions": ["a"]}, "mood=happy": {"count": 9, "sessions": []},
                    "humour=off": {"count": -2, "sessions": []}},
        "recent_sorts": ["type", "colour", {"key": "year", "task": 4, "session": "b"}, {"key": "x"}],
        "offered": ["rm -rf=/"], "dismissed": ["humour=off", 7]}}}), encoding="utf-8")
    learning = p.load(path).learning
    assert set(learning.signals) == {"reply_length=short"} and learning.offered == ()
    assert learning.recent_sorts == ({"key": "type", "task": None, "session": ""}, {"key": "year", "task": 4, "session": "b"})
    assert learning.dismissed == ("humour=off",)
    say(path, 1, "s1")
    assert "kalman" not in path.read_text(encoding="utf-8")  # counts only, never message text
