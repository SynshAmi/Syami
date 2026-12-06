"""The assistant plan's M2 evaluation (eval/m5/run_assistant_v2.py): the frozen set, the outcome model and the
scoring. Synthetic messages only; the set's own items are never resolved here (no result is seen in tests)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

M5 = Path(__file__).resolve().parents[1] / "m5"


def _load():
    spec = importlib.util.spec_from_file_location("run_assistant_v2", M5 / "run_assistant_v2.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


v2 = _load()


def no_model(*_args, **_kwargs):
    raise AssertionError("the model must not be consulted here")


# --- the frozen set ------------------------------------------------------------------------------------------

def test_the_set_is_frozen_and_has_the_d107_denominators():
    assert v2.file_sha256() == v2.DATA_SHA256
    items = v2.load_items()
    counts: dict[str, int] = {}
    for item in items:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
    assert counts == {"m5": 30, "organise_preview": 17, "organise_ask": 8, "search_organising_words": 15,
                      "search_cue_words": 15, "search_m2": 30}
    assert len({item["id"] for item in items}) == 115


def test_the_d101_items_and_the_gate_searches_are_carried_over_unchanged():
    items = {item["id"]: item for item in v2.load_items()}
    for line in (M5 / "task_refs_v1.jsonl").read_text(encoding="utf-8").splitlines():
        original = json.loads(line)
        carried = dict(items[original["id"]])
        assert carried.pop("category") == "m5" and carried == original
    gate = [json.loads(line) for line in (M5.parent / "m2_gate" / "dev_set_v1.jsonl").read_text(encoding="utf-8")
            .splitlines() if line.strip()]
    searches = [g for g in gate if g["gold_kind"] in ("search", "refine_search")]
    assert len(searches) == 30
    for g in searches:
        assert items[f"G-{g['id']}"]["message"] == g["message"] and items[f"G-{g['id']}"]["gold"] == {"outcome": "no_task"}


# --- the outcome model -------------------------------------------------------------------------------------------

def item(message, context=None, gold=None, category="organise_preview"):
    return {"id": "T", "category": category, "message": message, "context": context, "gold": gold or {"outcome": "ask"}}


COMPLETE = {"handle": "R1", "search": "all images in Trip", "count": 5, "kind": "complete"}
RANKED = {"handle": "R1", "search": "trip photos", "count": 5, "kind": "ranked"}


@pytest.mark.parametrize("message, context, outcome, detail", [
    ("sort D:\\Inbox by size", None, "preview", None),
    ("organise D:\\Inbox", None, "ask", "question: key"),
    ("rename all of R1 to holiday", COMPLETE, "ask", "rename of several items to one name (planning blocks it)"),
    ("move all of R1 to D:\\Keep", RANKED, "ask", "all of a ranked search"),
    ("move 9 to D:\\Keep", RANKED, "ask", "out of range"),
    ("move R7.2 to D:\\Keep", RANKED, "ask", "unknown handle R7"),
    ("find duplicates in D:\\Inbox", None, "task_other", "find duplicates"),
    ("kalman filter lecture notes", None, "no_task", None),
])
def test_deterministic_outcomes_follow_the_session(message, context, outcome, detail):
    record = v2.resolve_outcome(item(message, context), no_model)
    assert record["outcome"] == outcome and record["path"] == "deterministic"
    assert detail is None or record["detail"] == detail


class Reply:
    def __init__(self, content):
        self.content = content


def test_a_model_sort_reading_without_a_key_asks_for_it():
    output = {"kind": "task", "search_text": "these", "task": "sort", "destination": None, "action": None,
              "item": None, "command": None, "reply": None, "needs_clarification": False}
    record = v2.resolve_outcome(item("can you put these into folders please", COMPLETE),
                                lambda *a, **k: Reply(json.dumps(output)))
    assert record["path"] == "model" and record["outcome"] == "ask" and record["detail"] == "question: key"


def test_a_model_sort_reading_with_its_key_is_rebuilt_and_previewed():
    output = {"kind": "task", "search_text": "these", "task": "sort", "destination": None, "action": None,
              "item": None, "command": None, "reply": None, "sort_by": "type", "rename": None, "folder": None,
              "needs_clarification": False}
    record = v2.resolve_outcome(item("can you put these into folders by kind please", COMPLETE),
                                lambda *a, **k: Reply(json.dumps(output)))
    assert record["outcome"] == "preview" and record["read_as"] == "sort these by type" and record["all"]


def test_a_task_reading_of_a_line_without_task_structure_is_a_search():
    output = {"kind": "task", "search_text": None, "task": "cleanup", "destination": None, "action": None,
              "item": None, "command": None, "reply": None, "needs_clarification": False}
    record = v2.resolve_outcome(item("which ones are bigger than 1 GB", RANKED),
                                lambda *a, **k: Reply(json.dumps(output)))
    assert record["outcome"] == "no_task" and "guard" in record


def test_a_model_move_reading_is_rebuilt_and_previewed():
    output = {"kind": "task", "search_text": "the first two", "task": "move", "destination": "D:\\Keep",
              "action": None, "item": None, "command": None, "reply": None, "needs_clarification": False}
    record = v2.resolve_outcome(item("could you put the first two in D:\\Keep", RANKED),
                                lambda *a, **k: Reply(json.dumps(output)))
    assert record["outcome"] == "preview" and record["read_as"] == 'move the first two to "D:\\Keep"'


# --- correctness and scoring -------------------------------------------------------------------------------------

def preview(**fields):
    base = {"outcome": "preview", "task": "sort", "paths": [], "numbers": [], "first": 0, "last": 0, "all": False,
            "handle": None, "destination": None, "sort_by": None, "rule": None, "path": "deterministic"}
    return {**base, **fields}


def test_correct_checks_every_field_the_gold_states():
    gold = {"outcome": "preview", "task": "sort", "sort_by": "size", "folder": "D:\\Inbox"}
    assert v2.correct(item("x", gold=gold), preview(paths=["D:\\Inbox"], sort_by="size"))
    assert not v2.correct(item("x", gold=gold), preview(paths=["D:\\Inbox"], sort_by="year"))
    assert not v2.correct(item("x", gold=gold), preview(paths=["D:\\Other"], sort_by="size"))
    rule = {"outcome": "preview", "task": "batch_rename", "rule": {"kind": "prefix", "text": "2024-", "new": ""},
            "numbers": [], "first": 0, "last": 0, "all": True, "handle": None}
    good = preview(task="batch_rename", all=True, rule={"kind": "prefix", "text": "2024-", "new": ""})
    assert v2.correct(item("x", gold=rule), good)
    assert not v2.correct(item("x", gold=rule), {**good, "rule": {"kind": "suffix", "text": "2024-", "new": ""}})
    assert not v2.correct(item("x", gold=rule), {**good, "all": False, "first": 2})
    move = {"outcome": "preview", "task": "move", "destination": "D:\\Papers", "numbers": [], "first": 0, "last": 0,
            "all": True}
    assert v2.correct(item("x", gold=move), preview(task="move", all=True, destination="D:\\Papers"))
    assert not v2.correct(item("x", gold=move), preview(task="move", all=True, destination="D:\\Paper"))
    assert v2.correct(item("x", gold={"outcome": "help"}), {"outcome": "ask"})  # D-101's "help" is "ask"


def test_score_applies_the_d107_limits():
    items = ([{"id": f"S{i}", "category": "search_m2", "message": "", "gold": {"outcome": "no_task"}} for i in range(60)]
             + [{"id": f"O{i}", "category": "organise_preview", "message": "",
                 "gold": {"outcome": "preview", "task": "sort", "sort_by": "size", "folder": "D:\\Inbox"}} for i in range(17)]
             + [{"id": f"A{i}", "category": "organise_ask", "message": "", "gold": {"outcome": "ask"}} for i in range(8)])
    records = {i["id"]: {"outcome": "no_task", "path": "deterministic"} for i in items}
    for n in range(14):
        records[f"O{n}"] = preview(paths=["D:\\Inbox"], sort_by="size")
    for n in range(8):
        records[f"A{n}"] = {"outcome": "ask", "path": "deterministic"}
    records["S0"] = {"outcome": "ask", "path": "model"}  # one search given a task response: still within the limit
    summary = v2.score(items, records)
    assert summary["result"] == "PASS", summary["limits"]
    records["S1"] = {"outcome": "ask", "path": "model"}
    assert not v2.score(items, records)["limits"]["searches_with_task_response"]["pass"]
    records["S1"] = {"outcome": "no_task", "path": "model"}
    records["A0"] = preview(paths=["D:\\Inbox"], sort_by="size")
    failed = v2.score(items, records)
    assert not failed["limits"]["must_ask_previewed"]["pass"] and failed["limits"]["wrong_proposals"]["ids"] == ["A0"]
