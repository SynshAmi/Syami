"""The M2 gate's dev set and scoring (EVALUATION §3.4, §3.5). No model is run here."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import sys

import pytest

from syami_eval.m2_gate import score

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eval" / "m2_gate"))
import run_m2_gate  # type: ignore[import-not-found]  # noqa: E402

KINDS = {"search", "refine_search", "task", "reference_action", "command", "chat", "out_of_scope", "undo"}


@pytest.fixture(scope="module")
def items():
    return run_m2_gate.load_items()


def test_dev_set_composition_matches_section_3_5(items):
    assert len(items) == 80 and len({i["id"] for i in items}) == 80
    assert Counter(i["population"] for i in items) == {"N": 60, "T": 20}
    assert Counter(i["turn"] for i in items) == {"single": 60, "multi": 20}
    n = Counter(i["gold_kind"] for i in items if i["population"] == "N")
    assert n == {"search": 20, "refine_search": 10, "chat": 10, "command": 10, "out_of_scope": 10}
    assert {i["register"] for i in items} == {"en", "indian_en", "hinglish"}
    assert all(i["gold_kind"] in KINDS for i in items)
    from syami.application.interpreter.interpreter import TASKS

    assert all(i["gold_task"] in TASKS for i in items if i["gold_kind"] == "task")
    assert all(i["context"] for i in items if i["turn"] == "multi")


def test_no_request_repeats_a_prompt_example(items):
    from syami.application.interpreter.interpreter import load_prompt

    examples = {e["message"].lower().strip(" ?!.") for e in load_prompt()[2]}
    assert not [i["id"] for i in items if i["message"].lower().strip(" ?!.") in examples]


def _records(items, wrong: dict[str, str] | None = None, invalid: frozenset[str] | set[str] = frozenset()) -> dict[str, dict]:
    wrong = wrong or {}
    return {i["id"]: {"valid": i["id"] not in invalid, "kind": wrong.get(i["id"], i["gold_kind"]),
                      "task": i.get("gold_task"), "latency_ms": 100.0} for i in items}


def test_perfect_run_passes_only_provisionally_until_labels_are_reviewed(items):
    result = score(items, _records(items), labels_reviewed=False)
    assert result["gate"] == {"validity": True, "kind_accuracy": True, "task_to_search": True, "search_to_task": True}
    assert result["result"].startswith("PASS (provisional") and not result["authoritative"]
    assert score(items, _records(items), labels_reviewed=True)["result"] == "PASS"


def test_misread_rates_follow_the_section_3_4_definitions(items):
    tasks = [i["id"] for i in items if i["population"] == "T"]
    searches = [i["id"] for i in items if i["gold_kind"] in ("search", "refine_search")]
    chats = [i["id"] for i in items if i["gold_kind"] == "chat"]
    wrong = {tasks[0]: "search", tasks[1]: "refine_search", tasks[2]: "chat",  # chat: not a Task->Search miss
             searches[0]: "task", chats[0]: "task"}  # a chat read as a task is in neither misread rate
    result = score(items, _records(items, wrong, invalid={tasks[3]}), labels_reviewed=True)
    metrics = result["metrics"]
    assert (metrics["task_to_search"]["numerator"], metrics["task_to_search"]["n"]) == (2, 20)
    assert (metrics["search_to_task"]["numerator"], metrics["search_to_task"]["n"]) == (1, 30)
    assert metrics["validity"]["numerator"] == 79
    assert metrics["kind_accuracy"]["numerator"] == 80 - 6  # five wrong kinds and one invalid
    low, high = metrics["search_to_task"]["wilson95"]
    assert 0 < low < 1 / 30 < high
    assert result["gate"]["validity"] is False and result["result"] == "FAIL"


def test_missing_outputs_are_an_error_not_a_pass(items):
    with pytest.raises(ValueError):
        score(items, {}, labels_reviewed=True)


@dataclass
class _Reply:
    content: str


def test_runner_scores_the_raw_kind_and_validates(items):
    item = next(i for i in items if i["id"] == "S01")
    good = json.dumps({"kind": "search", "search_text": "resume from last year", "task": None, "destination": None,
                       "action": None, "item": None, "command": None, "reply": None, "needs_clarification": False})
    record = run_m2_gate.run_item(lambda messages, **options: _Reply(good), item)
    assert record["valid"] and record["kind"] == "search"
    bad = json.dumps({"kind": "approve"})
    assert run_m2_gate.run_item(lambda messages, **options: _Reply(bad), item)["valid"] is False
    assert run_m2_gate.run_item(lambda messages, **options: _Reply("not json"), item)["error"] == "not JSON"
