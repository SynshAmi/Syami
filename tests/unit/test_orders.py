"""Orders in plain words: "largest file here" lists files by size, "largest element in an array" stays a search."""
from datetime import datetime

import pytest

from syami.application.search.planning import QueryPlanner
from syami.domain.query_plan import Field, QueryMode

NOW = datetime(2026, 12, 29).astimezone()


def plan(text):
    return QueryPlanner(NOW).plan(text)


@pytest.mark.parametrize("text, field, descending, count", [
    ("largest files", "size", True, None), ("largest file here", "size", True, 1), ("biggest pdf", "size", True, 1),
    ("which is the biggest file", "size", True, 1), ("what is the largest of these", "size", True, 1),
    ("top 5 largest files", "size", True, 5), ("5 biggest videos", "size", True, 5), ("the three smallest images", "size", False, 3),
    ("heaviest files", "size", True, None), ("smallest image", "size", False, 1), ("oldest file", "created", False, 1),
    ("oldest documents", "created", False, None), ("what takes the most space", "size", True, None),
    ("which files take up the most disk space", "size", True, None), ("top 10 files by size", "size", True, 10),
    ("show me the largest excel files", "size", True, None), ("videos largest first", "size", True, None),
    ("largest files modified in 2024", "size", True, None), ("longest video", "size", True, 1), ("biggest file on my laptop", "size", True, 1),
])
def test_an_order_is_not_searched_for(text, field, descending, count):
    made = plan(text)
    assert made.sort is not None and (made.sort.field, made.sort.descending, made.sort.count) == (field, descending, count)
    assert made.mode is QueryMode.METADATA_ONLY and made.topic.lexical_text == ""


@pytest.mark.parametrize("text", ["largest element in an array", "biggest loser", "top 10 songs of 2020 list history", "oldest civilisation notes",
                                  "largest prime factor python", "smallest set cover", "longest common subsequence", "shortest path algorithm",
                                  "top 5 interview questions", "the biggest challenge in my project", "largest rectangle in histogram pdf"])
def test_a_subject_with_such_a_word_stays_a_search(text):
    made = plan(text)
    assert made.sort is None and made.mode is QueryMode.TOPICAL


def test_an_order_over_the_files_about_something():
    made = plan("largest files about physics")
    assert made.sort.field == "size" and made.topic.lexical_text == "physics"


@pytest.mark.parametrize("text, extension", [("videos", ".mp4"), ("my songs", ".mp3"), ("biggest pdf", ".pdf"), ("smallest image", ".png"),
                                             ("music files", ".mp3"), ("movies from 2023", ".mkv")])
def test_what_is_ordered_or_listed_has_its_type(text, extension):
    types = [c for c in plan(text).constraints if c.field is Field.TYPE]
    assert len(types) == 1 and extension in types[0].value


@pytest.mark.parametrize("text", ["music theory", "video lecture notes", "song lyrics", "audio processing course", "video games essay"])
def test_a_played_kind_inside_a_subject_stays_the_subject(text):
    assert not plan(text).constraints
