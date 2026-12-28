"""Open-sided dates in everyday words: "older than a year", "before 2024", "newer than 2 weeks" (1.0.1)."""
from datetime import date, datetime

import pytest

from syami.application.search.planning import QueryPlanner
from syami.domain.query_plan import DateRange, Field, QueryMode

NOW = datetime(2026, 12, 16, 12, 0).astimezone()
START, TODAY = date(1601, 1, 1), date(2026, 12, 16)


def plan(text):
    return QueryPlanner(NOW).plan(text)


@pytest.mark.parametrize("text, field, start, end", [
    ("files older than a year", Field.MODIFIED, START, date(2025, 12, 15)),
    ("files older than 2 months", Field.MODIFIED, START, date(2026, 10, 15)),
    ("files more than two years old", Field.MODIFIED, START, date(2024, 12, 15)),
    ("files modified more than 3 weeks ago", Field.MODIFIED, START, date(2026, 11, 24)),
    ("files newer than a week", Field.MODIFIED, date(2026, 12, 9), TODAY),
    ("files older than 2024", Field.MODIFIED, START, date(2023, 12, 31)),
    ("files modified before 2024", Field.MODIFIED, START, date(2023, 12, 31)),
    ("files before 2024", Field.CREATED, START, date(2023, 12, 31)),
    ("files changed after March 2026", Field.MODIFIED, date(2026, 4, 1), TODAY),
    ("files created before last week", Field.CREATED, START, date(2026, 12, 6)),
    ("files modified before 2025-06-01", Field.MODIFIED, START, date(2025, 5, 31))])
def test_a_date_with_one_open_side(text, field, start, end):
    result = plan(text)
    assert result.mode is QueryMode.METADATA_ONLY
    assert [(c.field, c.value) for c in result.constraints] == [(field, DateRange(start, end))]


@pytest.mark.parametrize("text", ["europe after 1945", "history before 1900", "kids over 5 years old story", "notes after class",
                                  "report before christmas", "files modified before 2025-13-01", "the day after tomorrow"])
def test_the_same_words_in_a_subject_stay_words(text):
    assert not plan(text).constraints


def test_a_subject_and_an_age_together():
    result = plan("kalman notes older than a month")
    assert [c.field for c in result.constraints] == [Field.MODIFIED] and "kalman" in result.topic.lexical_text


@pytest.mark.parametrize("text, start, end", [
    ("files not older than a year", date(2025, 12, 16), TODAY), ("files that are not older than 2 months", date(2026, 10, 16), TODAY),
    ("files not newer than a week", START, date(2026, 12, 8)), ("files not modified after 2024", START, date(2024, 12, 31)),
    ("files not changed before 2024", date(2024, 1, 1), TODAY)])
def test_not_turns_the_side_round(text, start, end):
    result = plan(text)
    assert result.mode is QueryMode.METADATA_ONLY and not result.warnings
    assert [(c.field, c.value) for c in result.constraints] == [(Field.MODIFIED, DateRange(start, end))]


def test_a_not_about_something_else_is_said_not_guessed():
    result = plan("notes not about cars older than a year")
    assert not result.constraints and result.warnings
