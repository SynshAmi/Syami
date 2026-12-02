"""Answered readings re-plan a query deterministically (QUERY_ARCHITECTURE §13.5; S6 task 8)."""
from datetime import date, datetime

from syami.application.search.planning import QueryPlanner
from syami.domain.query_plan import DateRange, Enforcement, Field, QueryMode

P = QueryPlanner(datetime(2026, 12, 2, 12, 0).astimezone())


def test_default_plans_are_unchanged_by_empty_or_unknown_readings():
    for query in ("notes from last week", "budget 2024", "text classification survey", "recent files"):
        assert P.plan(query) == P.plan(query, {}) == P.plan(query, {999: "modified"})
        start = P.plan(query).ambiguities[0].span.start
        assert P.plan(query, {start: "nonsense"}) == P.plan(query)


def test_a_date_field_answer_sets_the_field_and_removes_the_question():
    plan = P.plan("notes from last week", {11: "modified"})
    [constraint] = plan.constraints
    assert constraint.field is Field.MODIFIED and constraint.field_stated and not plan.ambiguities
    assert constraint.value == DateRange(date(2026, 11, 23), date(2026, 11, 29))


def test_recent_files_answer_sets_the_field():
    plan = P.plan("recent files", {0: "modified"})
    assert plan.constraints[0].field is Field.MODIFIED and not plan.ambiguities
    assert plan.mode is QueryMode.METADATA_ONLY


def test_constraint_readings_of_topic_cues():
    year = P.plan("budget 2024", {7: "created=year"})
    assert year.constraints[0].value == DateRange(date(2024, 1, 1), date(2024, 12, 31))
    assert year.topic.lexical_text == "budget"
    text = P.plan("text classification survey", {0: "type=text"})
    assert text.constraints[0].value == (".txt",) and text.constraints[0].enforcement is Enforcement.STRICT_PREFERRED
    assert text.topic.lexical_text == "classification survey"
    latest = P.plan("latest research on transformers", {0: "recency"})
    assert latest.constraints[0].vague == "latest" and "latest" not in latest.topic.lexical_text


def test_readings_are_deterministic():
    assert P.plan("text classification survey", {0: "type=text"}) == P.plan("text classification survey", {0: "type=text"})
