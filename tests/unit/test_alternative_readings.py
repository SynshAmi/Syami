"""File-type readings not taken are labelled with working syntax (D-009 amendment, 2026-12-02)."""
from datetime import datetime

import pytest

from syami.application.search import labels as L
from syami.application.search.planning import QueryPlanner
from syami.application.search.planning import vocabulary as V
from syami.domain.query_plan import Field

P = QueryPlanner(datetime(2026, 12, 2, 12, 0).astimezone())

# Format words the planner reads as part of the topic here, and the bare extension tokens it reads
# the same way ("notes about java generics").
WORDS = sorted(set(V.STRONG_FORMAT_WORDS) | set(V.WEAK_FORMAT_WORDS) | {"java", "mp4", "zip", "htm", "csv"})


def type_labels(query: str, answers=None):
    return L.alternative_readings(P.plan(query, answers or {}), answers or {})


@pytest.mark.parametrize("word", WORDS)
def test_the_label_syntax_requests_at_least_the_types_the_word_names(word):
    query = f"notes about {word} parsing"
    plan = P.plan(query)
    cues = [a for a in plan.ambiguities if L.is_type_cue(a)]
    if not cues:
        pytest.skip(f"'{word}' is not read as a topic word in this frame")
    [label] = type_labels(query)
    named = set(P.plan(query, {cues[0].span.start: label.reading}).constraints[0].value)
    [explicit] = [c for c in P.plan(f"kalman {label.syntax}").constraints if c.field is Field.TYPE]
    assert named <= set(explicit.value), (word, label.syntax)


def test_year_recency_and_date_ambiguities_get_no_label():
    plan = P.plan("latest kalman 2024 notes from last week")
    assert plan.ambiguities and not any(L.is_type_cue(a) for a in plan.ambiguities)
    assert L.alternative_readings(plan, {}) == ()


def test_an_answered_word_gets_no_label():
    [label] = type_labels("PDF parsing reading order")
    assert type_labels("PDF parsing reading order", {0: "topic"}) == ()
    assert type_labels("PDF parsing reading order", label.answer) == ()


def test_no_label_when_the_query_already_keeps_that_type():
    assert type_labels("PDF parsing reading order type:pdf") == ()
    assert [a.syntax for a in type_labels("PDF parsing reading order type:docx")] == ["type:pdf"]


def test_one_label_per_format_word_in_span_order():
    assert [(a.span, a.syntax) for a in type_labels("pdf word text 2024 survey")] == \
           [("pdf", "type:pdf"), ("word", "type:word"), ("text", "type:text")]
