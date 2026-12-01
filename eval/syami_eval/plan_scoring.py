"""E2 plan-level scoring (results.md E2): a planner's plan against a gold plan.

Plans from either planner are first mapped to the gold-plan shapes (eval/LABELLING_GUIDE.md):
- type: a set of extensions;
- created/modified: an inclusive [start, end] date range, or None when vague;
- size: {"op", "bytes"}, or None when vague;
- folder: one lower-case segment name.

Per query (None where a metric does not apply):
- harmful_hard: the plan has a hard constraint, or a quoted phrase, that the gold plan does not
  support. Hard means a prefilter, so it can exclude a relevant file. A hard constraint is
  supported when gold has a hard constraint on the same field that it covers (a type set or date
  range at least as wide, the same folder or size bound).
- missed_explicit: a gold constraint (explicit or descriptive, not vague) has no plan constraint
  on the same field with the same value.
- enforcement_correct: every gold constraint is matched with its enforcement, and the plan adds no
  non-vague constraint that gold does not have.
- topic_recall: share of gold topic tokens present in the plan's lexical topic text.
- ambiguity_flagged: every gold ambiguity span overlaps a plan ambiguity (gold with ambiguities only).
- date_field_correct: the plan's date fields equal gold's (gold with a date constraint only).
"""
from collections import defaultdict
from datetime import date, datetime, timedelta
import re
from typing import Any

from syami_eval.stats import mcnemar_exact, paired_bootstrap_ci

BINARY = ("harmful_hard", "missed_explicit", "enforcement_correct", "ambiguity_flagged", "date_field_correct")
# For the regression screen each binary metric is read as "good" when:
GOOD_WHEN = {"harmful_hard": False, "missed_explicit": False, "enforcement_correct": True,
             "ambiguity_flagged": True, "date_field_correct": True}
E2_STRATA = {"plain_explicit": "explicit", "explicit_restrictive": "explicit", "descriptive": "descriptive",
             "ambiguous": "ambiguous", "pure_topical": "pure_topic"}
MIN_SCREEN = 20  # E2: strata with fewer test queries are not screened

_TOKEN = re.compile(r"\w[\w'+\-/]*")


def tokens(text: str | None) -> set[str]:
    """Topic tokens as the gold plans write them: lower case, split on spaces and punctuation other
    than apostrophes, hyphens, plus signs and slashes inside a word."""
    return {t.rstrip("'-/") for t in _TOKEN.findall((text or "").lower().replace(".", " ")) if t.rstrip("'-/")}


def _fold(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.casefold())).strip()


# --- normalising plans ------------------------------------------------------------------------------

def from_v2(plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "constraints": [{"field": c["field"], "value": _value(c["field"], c["value"]), "enforcement": c["enforcement"],
                         "vague": c.get("vague") is not None or c["value"] is None} for c in plan["constraints"]],
        "topic": tokens(plan["topic"]["lexical_text"]),
        "quotes": [_fold(q) for q in plan["quoted_phrases"]],
        "ambiguities": [a["span"].lower() for a in plan["ambiguities"]],
        "clarify": any(a.get("ask") for a in plan["ambiguities"]),
    }


_B1_ENFORCEMENT = {"mandatory": "hard", "strict_preferred": "strict_preferred", "soft_only": "soft"}
_B1_FIELD = {"extension": "type", "modified_at": "modified", "size": "size", "path_prefix": "folder"}


def from_b1(plan: dict[str, Any], reference: datetime) -> dict[str, Any]:
    """The version 1 `SearchQueryPlan` (experiments/b1_planning.py) in the same shapes."""
    constraints = []
    for p in plan["metadata_predicates"]:
        field = _B1_FIELD.get(p["field"], p["field"])
        value: Any = p["canonical_value"]
        if field == "type":
            value = frozenset([value])
        elif field == "modified":
            value = _b1_range(p["operator"], value, reference)
        elif field == "size":
            value = (">" if p["operator"] == "gte" else "<", int(value))
        elif field == "folder":
            value = str(value).lower()
        constraints.append({"field": field, "value": value, "enforcement": _B1_ENFORCEMENT[p["enforcement"]],
                            "vague": p.get("precision") == "range" and field == "size"})
    return {"constraints": constraints, "topic": tokens(plan.get("topical_text")),
            "quotes": [_fold(q) for q in plan["quoted_phrases"]], "ambiguities": [],
            "clarify": plan.get("mode") == "recent"}


def _b1_range(operator: str, value: Any, reference: datetime) -> tuple[date, date]:
    def day(ts: float) -> date:
        return datetime.fromtimestamp(ts, tz=reference.tzinfo).date()
    if operator == "between":
        start, end = value
        return day(start), day(end) - timedelta(days=1)  # B1 ranges end at the next period's start
    return day(value), reference.date()


def _value(field: str, value: Any) -> Any:
    if value is None:
        return None
    if field == "type":
        return frozenset(value)
    if field in ("created", "modified"):
        return date.fromisoformat(value[0]), date.fromisoformat(value[1])
    if field == "size":
        return value["op"], int(value["bytes"])
    if field == "folder":
        return str(value).lower()
    return value


def from_gold(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "constraints": [{"field": c["field"], "value": _value(c["field"], c["value"]), "enforcement": c["enforcement"],
                         "vague": c.get("interpretation") == "vague" or c["value"] is None}
                        for c in record["constraints"]],
        "topic": {t.lower() for t in record["topic_tokens"]},
        "quotes": [_fold(q) for q in record["quoted_phrases"]],
        "ambiguities": [a["span"].lower() for a in record["ambiguities"]],
        "clarify": record["clarification_expected"],
    }


# --- metrics ----------------------------------------------------------------------------------------

def _covers(field: str, wide: Any, narrow: Any) -> bool:
    if wide is None or narrow is None:
        return wide is None and narrow is None
    if field == "type":
        return wide >= narrow
    if field in ("created", "modified"):
        return wide[0] <= narrow[0] and narrow[1] <= wide[1]
    return wide == narrow


def _same(field: str, a: Any, b: Any) -> bool:
    return a == b


def score(gold: dict[str, Any], plan: dict[str, Any]) -> dict[str, float | None]:
    g_hard = [c for c in gold["constraints"] if c["enforcement"] == "hard"]
    harmful = any(
        c["enforcement"] == "hard" and not any(g["field"] == c["field"] and _covers(c["field"], c["value"], g["value"])
                                                for g in g_hard)
        for c in plan["constraints"]) or any(q not in gold["quotes"] for q in plan["quotes"])

    expressed = [c for c in gold["constraints"] if not c["vague"]]
    planned = [c for c in plan["constraints"] if not c["vague"]]

    def match(g):
        return next((c for c in planned if c["field"] == g["field"] and _same(g["field"], c["value"], g["value"])), None)

    missed = any(match(g) is None for g in expressed)
    enforcement_ok = all((m := match(g)) is not None and m["enforcement"] == g["enforcement"] for g in expressed) \
        and all(any(g["field"] == c["field"] and _same(c["field"], c["value"], g["value"]) for g in expressed)
                for c in planned)
    recall = (len(gold["topic"] & plan["topic"]) / len(gold["topic"])) if gold["topic"] else None
    flagged = None
    if gold["ambiguities"]:
        flagged = float(all(any(g in p or p in g for p in plan["ambiguities"]) for g in gold["ambiguities"]))
    dates_gold = {c["field"] for c in gold["constraints"] if c["field"] in ("created", "modified")}
    dates_plan = {c["field"] for c in plan["constraints"] if c["field"] in ("created", "modified")}
    return {
        "harmful_hard": float(harmful),
        "missed_explicit": float(missed),
        "enforcement_correct": float(enforcement_ok),
        "topic_recall": recall,
        "ambiguity_flagged": flagged,
        "date_field_correct": float(dates_gold == dates_plan) if dates_gold else None,
    }


def summarise(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Mean of each metric per stratum (`group` key), with the number of applicable queries."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(row)
        groups["all"].append(row)
    out = {}
    for name, members in sorted(groups.items()):
        entry: dict[str, Any] = {"queries": len(members)}
        for metric in BINARY + ("topic_recall",):
            values = [m["scores"][metric] for m in members if m["scores"][metric] is not None]
            entry[metric] = {"mean": round(sum(values) / len(values), 4), "n": len(values)} if values else None
        out[name] = entry
    return out


def compare(baseline: list[dict[str, Any]], candidate: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """E2 regression screen per stratum: exact McNemar on each binary metric (read as good/bad) and a
    paired bootstrap CI on the topic-recall difference (candidate − baseline)."""
    by_id = {r["query_id"]: r for r in baseline}
    groups: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    for row in candidate:
        pair = (by_id[row["query_id"]], row)
        groups[row["group"]].append(pair)
        groups["all"].append(pair)
    out: dict[str, dict[str, Any]] = {}
    for name, pairs in sorted(groups.items()):
        entry: dict[str, Any] = {"queries": len(pairs), "screened": len(pairs) >= MIN_SCREEN}
        for metric in BINARY:
            good = GOOD_WHEN[metric]
            both = [(b["scores"][metric], c["scores"][metric]) for b, c in pairs
                    if b["scores"][metric] is not None and c["scores"][metric] is not None]
            only_baseline = sum(1 for b, c in both if (b == good) and (c != good))
            only_candidate = sum(1 for b, c in both if (c == good) and (b != good))
            entry[metric] = {"n": len(both), "only_baseline_good": only_baseline, "only_candidate_good": only_candidate,
                             "p": round(mcnemar_exact(only_baseline, only_candidate), 4)}
        diffs = [c["scores"]["topic_recall"] - b["scores"]["topic_recall"] for b, c in pairs
                 if b["scores"]["topic_recall"] is not None and c["scores"]["topic_recall"] is not None]
        if diffs:
            mean, low, high = paired_bootstrap_ci(diffs, resamples=2000)
            entry["topic_recall_diff"] = {"mean": round(mean, 4), "ci": [round(low, 4), round(high, 4)],
                                          "regression_signal": high < 0}
        out[name] = entry
    return out
