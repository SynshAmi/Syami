"""E2 plan scoring (eval/syami_eval/plan_scoring.py)."""
from datetime import datetime, timedelta, timezone

from syami_eval.plan_scoring import compare, from_b1, from_gold, from_v2, score, tokens

REF = datetime(2026, 11, 26, 12, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))


def gold(constraints=(), topic=("raft",), quotes=(), ambiguities=()):
    return from_gold({"constraints": list(constraints), "topic_tokens": list(topic), "quoted_phrases": list(quotes),
                      "ambiguities": [{"span": a} for a in ambiguities], "clarification_expected": False})


def v2(constraints=(), topic="raft", quotes=(), ambiguities=()):
    return from_v2({"constraints": list(constraints), "topic": {"lexical_text": topic}, "quoted_phrases": list(quotes),
                    "ambiguities": [{"span": a, "ask": False} for a in ambiguities]})


PDF_HARD = {"field": "type", "value": [".pdf"], "enforcement": "hard", "interpretation": "explicit"}
PDF_PREFERRED = {**PDF_HARD, "enforcement": "strict_preferred"}


def test_a_hard_constraint_gold_does_not_have_is_harmful():
    assert score(gold([PDF_PREFERRED]), v2([PDF_HARD]))["harmful_hard"] == 1.0
    assert score(gold([PDF_HARD]), v2([PDF_HARD]))["harmful_hard"] == 0.0
    wider = {**PDF_HARD, "value": [".pdf", ".docx"]}
    assert score(gold([PDF_HARD]), v2([wider]))["harmful_hard"] == 0.0  # covers gold: excludes nothing gold keeps
    assert score(gold(), v2(quotes=["m looking for my friend"]))["harmful_hard"] == 1.0  # an invented quote


def test_missed_and_enforcement():
    s = score(gold([PDF_PREFERRED]), v2())
    assert s["missed_explicit"] == 1.0 and s["enforcement_correct"] == 0.0
    s = score(gold([PDF_PREFERRED]), v2([PDF_HARD]))
    assert s["missed_explicit"] == 0.0 and s["enforcement_correct"] == 0.0
    assert score(gold([PDF_PREFERRED]), v2([PDF_PREFERRED]))["enforcement_correct"] == 1.0


def test_topic_recall_ambiguity_and_date_field():
    s = score(gold(topic=["b-tree", "a/b", "friend's"]), v2(topic="B-tree A/B friend's notes"))
    assert s["topic_recall"] == 1.0 and s["ambiguity_flagged"] is None
    assert score(gold(ambiguities=["word"]), v2(ambiguities=["Word"]))["ambiguity_flagged"] == 1.0
    created = {"field": "created", "value": ["2026-11-16", "2026-11-22"], "enforcement": "strict_preferred",
               "interpretation": "explicit"}
    assert score(gold([created]), v2([{**created, "field": "modified"}]))["date_field_correct"] == 0.0
    assert tokens("torch.nn as nn") == {"torch", "nn", "as"}


def test_version_1_plans_are_mapped():
    plan = {"metadata_predicates": [
        {"field": "extension", "canonical_value": ".pdf", "operator": "eq", "enforcement": "mandatory", "precision": "exact"},
        {"field": "modified_at", "operator": "between", "enforcement": "strict_preferred", "precision": "range",
         "canonical_value": (datetime(2026, 11, 16, tzinfo=REF.tzinfo).timestamp(),
                             datetime(2026, 11, 23, tzinfo=REF.tzinfo).timestamp())}],
        "topical_text": "raft", "quoted_phrases": [], "mode": "standard"}
    mapped = from_b1(plan, REF)
    assert mapped["constraints"][0]["enforcement"] == "hard"
    assert mapped["constraints"][1]["value"] == (datetime(2026, 11, 16).date(), datetime(2026, 11, 22).date())


def test_compare_counts_one_directional_disagreements():
    rows = lambda value: [{"query_id": str(i), "group": "g", "scores": {
        "harmful_hard": value, "missed_explicit": 0.0, "enforcement_correct": 1.0, "ambiguity_flagged": None,
        "date_field_correct": None, "topic_recall": 1.0}} for i in range(25)]
    result = compare(rows(1.0), rows(0.0))["g"]
    assert result["screened"] and result["harmful_hard"]["only_candidate_good"] == 25 and result["harmful_hard"]["p"] < 0.05
