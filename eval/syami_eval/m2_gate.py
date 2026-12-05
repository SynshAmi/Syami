"""M2 LLM default gate (EVALUATION §3.4, §3.5; D-082, D-089): scoring.

Thresholds (approved, D-082; not to be changed here):
- structured-output validity: 100 % of every request;
- request-kind accuracy: >= 90 % of every request;
- Task -> Search: <= 10 % of Population T (predicted `search` or `refine_search`);
- Search -> Task: <= 2 % of the requests whose gold kind is `search` or `refine_search` (predicted `task`).

Chat is in neither misread rate (§3.4). Invalid outputs stay in every denominator and count against validity
and accuracy, never in a misread numerator. Each rate carries n and a Wilson 95 % CI. A gate result is only
authoritative once the owner has reviewed the labels (`labels_reviewed`).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from syami_eval.stats import wilson_interval

THRESHOLDS = {
    "validity": (">=", 1.0),
    "kind_accuracy": (">=", 0.90),
    "task_to_search": ("<=", 0.10),
    "search_to_task": ("<=", 0.02),
}
SEARCH_KINDS = ("search", "refine_search")


@dataclass(frozen=True)
class Rate:
    numerator: int
    denominator: int

    @property
    def value(self) -> float | None:
        return self.numerator / self.denominator if self.denominator else None

    def as_dict(self) -> dict[str, Any]:
        low, high = wilson_interval(self.numerator, self.denominator) if self.denominator else (None, None)
        return {"numerator": self.numerator, "n": self.denominator, "value": self.value, "wilson95": [low, high]}


def _passes(metric: str, rate: Rate) -> bool | None:
    if rate.value is None:
        return None
    op, threshold = THRESHOLDS[metric]
    return rate.value >= threshold if op == ">=" else rate.value <= threshold


def score(items: list[dict], records: dict[str, dict], *, labels_reviewed: bool) -> dict[str, Any]:
    """`items`: the dev set (gold labels). `records`: by item id, {"valid": bool, "kind": str | None,
    "task": str | None, "latency_ms": float}. Every item must have a record."""
    missing = [item["id"] for item in items if item["id"] not in records]
    if missing:
        raise ValueError(f"no model output for {len(missing)} items: {missing[:5]}")
    valid = Rate(sum(1 for i in items if records[i["id"]]["valid"]), len(items))
    correct = Rate(sum(1 for i in items if records[i["id"]]["valid"] and records[i["id"]]["kind"] == i["gold_kind"]),
                   len(items))
    population_t = [i for i in items if i["population"] == "T"]
    task_to_search = Rate(sum(1 for i in population_t if records[i["id"]]["valid"]
                              and records[i["id"]]["kind"] in SEARCH_KINDS), len(population_t))
    searches = [i for i in items if i["gold_kind"] in SEARCH_KINDS]
    search_to_task = Rate(sum(1 for i in searches if records[i["id"]]["valid"] and records[i["id"]]["kind"] == "task"),
                          len(searches))
    tasks = [i for i in items if i["gold_kind"] == "task"]
    task_type = Rate(sum(1 for i in tasks if records[i["id"]]["valid"] and records[i["id"]]["kind"] == "task"
                         and records[i["id"]].get("task") == i.get("gold_task")), len(tasks))
    metrics = {"validity": valid, "kind_accuracy": correct, "task_to_search": task_to_search,
               "search_to_task": search_to_task}
    gate = {name: _passes(name, rate) for name, rate in metrics.items()}
    confusion = Counter((i["gold_kind"], records[i["id"]]["kind"] if records[i["id"]]["valid"] else "invalid")
                        for i in items)
    by_register: dict[str, dict[str, Any]] = {}
    for register in sorted({i["register"] for i in items}):
        subset = [i for i in items if i["register"] == register]
        by_register[register] = Rate(sum(1 for i in subset if records[i["id"]]["valid"]
                                         and records[i["id"]]["kind"] == i["gold_kind"]), len(subset)).as_dict()
    latencies = sorted(r["latency_ms"] for r in records.values() if r.get("latency_ms") is not None)

    def percentile(p: float) -> float | None:
        if not latencies:
            return None
        return latencies[min(len(latencies) - 1, int(round(p * (len(latencies) - 1))))]

    all_pass = all(v is True for v in gate.values())
    return {
        "metrics": {name: rate.as_dict() for name, rate in metrics.items()},
        "reported_not_gated": {"task_type_accuracy": task_type.as_dict()},
        "thresholds": {k: f"{op} {value:.0%}" for k, (op, value) in THRESHOLDS.items()},
        "gate": gate,
        "result": ("PASS" if all_pass else "FAIL") if labels_reviewed else
                  ("PASS (provisional: labels not owner-reviewed)" if all_pass else
                   "FAIL (provisional: labels not owner-reviewed)"),
        "authoritative": labels_reviewed,
        "confusion": {f"{gold} -> {predicted}": count for (gold, predicted), count in sorted(confusion.items())},
        "kind_accuracy_by_register": by_register,
        "latency_ms": {"p50": percentile(0.5), "p95": percentile(0.95), "n": len(latencies)},
        "misread_items": {
            "task_to_search": [i["id"] for i in population_t if records[i["id"]]["valid"]
                               and records[i["id"]]["kind"] in SEARCH_KINDS],
            "search_to_task": [i["id"] for i in searches if records[i["id"]]["valid"]
                               and records[i["id"]]["kind"] == "task"],
            "wrong_kind": [i["id"] for i in items if not (records[i["id"]]["valid"]
                                                          and records[i["id"]]["kind"] == i["gold_kind"])],
        },
    }
