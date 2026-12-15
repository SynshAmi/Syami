"""D-131 planner additions: open date bounds, `empty`, and a bare type word after a command word."""
from datetime import date, datetime

import pytest

from syami.application.search.planning import QueryPlanner
from syami.domain.query_plan import DateRange, Field, QueryMode, SizeBound
from syami.interface import copy

NOW = datetime(2026, 12, 16, 12, 0).astimezone()


def plan(text):
    return QueryPlanner(NOW).plan(text)


@pytest.mark.parametrize("value, start, end", [
    ("<2024", date(1601, 1, 1), date(2023, 12, 31)), ("<=2024", date(1601, 1, 1), date(2024, 12, 31)),
    (">2024", date(2025, 1, 1), date(2026, 12, 16)), (">=2024-05", date(2024, 5, 1), date(2026, 12, 16))])
def test_a_date_operator_takes_an_open_bound(value, start, end):
    result = plan(f"pdf files modified:{value}")
    assert result.mode is QueryMode.METADATA_ONLY and not result.warnings
    assert [c.value for c in result.constraints if c.field is Field.MODIFIED] == [DateRange(start, end)]


@pytest.mark.parametrize("text", ["find empty files", "empty", "all empty files", "empty text files"])
def test_empty_is_a_file_detail(text):
    result = plan(text)
    assert result.mode is QueryMode.METADATA_ONLY
    assert SizeBound("<", 1) in [c.value for c in result.constraints]


def test_empty_inside_a_topic_stays_a_word():
    assert not plan("empty set theory notes").constraints


@pytest.mark.parametrize("text, kind", [("find images", QueryMode.METADATA_ONLY), ("all images", QueryMode.METADATA_ONLY),
                                        ("docker images", QueryMode.TOPICAL), ("notes about images", QueryMode.TOPICAL)])
def test_a_bare_type_word_after_a_command_word_is_the_type(text, kind):
    assert plan(text).mode is kind


def test_every_filter_in_help_is_one_the_planner_reads():
    for written, _ in copy.HELP_FILTERS:
        result = plan(written)
        assert not result.warnings, written
        assert result.constraints or result.quoted_phrases, written
