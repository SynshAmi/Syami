"""A format word in the topic is read as a topic word and never asked about (D-009 amendment,
2026-12-02; QUERY_ARCHITECTURE §13.1). The file-type reading is shown as a label with the syntax that
requests it. Created-vs-modified comparisons and the fixed questions are unchanged.

The corpus is built so the file-type reading of "markdown" does change the top 10: under D-009 as
first written, "markdown tables" would have asked.
"""
from datetime import datetime

import pytest

from syami.application.search import execution
from syami.domain.query_plan import Field
from syami.domain.search import ResponseState, ResultGroup
from tests.search_env import SearchEnv

TOPICS = ["soup recipes", "garden planting", "bicycle repair", "patio chairs", "travel packing", "guitar chords",
          "tax forms", "dog training", "bread baking", "running shoes", "camera lenses", "chess openings"]


def at(year: int, month: int, day: int) -> datetime:
    return datetime(year, month, day, 12, 0).astimezone()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("type_words")
    environment = SearchEnv(root / "files", root / "syami.db")
    for i, topic in enumerate(TOPICS):  # Markdown files about other things
        environment.write(f"Misc/{topic.replace(' ', '_')}.md", f"{topic} notes", created=at(2026, 8, i + 1))
    for i in range(12):  # text files about Markdown tables
        environment.write(f"Notes/markdown_tables_{i:02d}.txt",
                          f"markdown tables guide part {i} pipes and dashes align columns", created=at(2026, 9, i + 1))
    # Last week is 2026-11-23..29 (REFERENCE is Wednesday 2026-12-02).
    environment.write("Late/created_last_week.txt", "tables", created=at(2026, 11, 25), modified=at(2026, 12, 1))
    environment.write("Late/modified_last_week.txt", "tables", created=at(2026, 10, 1), modified=at(2026, 11, 26))
    environment.index()
    return environment


def top_10(response) -> set[int]:
    return {r.document_id for r in [r for r in response.results
                                    if r.group in (ResultGroup.PRIMARY, ResultGroup.ALTERNATIVE)][:10]}


@pytest.fixture
def runs(monkeypatch):
    """The plans `_run` executes, including clarification's internal runs."""
    plans = []
    original = execution.SearchCoordinator._run

    def counting(self, plan, connection, relaxed=frozenset(), broader=False):
        plans.append(plan)
        return original(self, plan, connection, relaxed, broader)

    monkeypatch.setattr(execution.SearchCoordinator, "_run", counting)
    return plans


def test_a_format_word_in_the_topic_is_read_as_topic_without_a_question_even_when_material(env, runs):
    coordinator = env.coordinator()
    default = coordinator._planner.plan("markdown tables")
    typed = coordinator._planner.plan("markdown tables", {0: "type=markdown"})
    assert top_10(coordinator.execute(default)) != top_10(coordinator.execute(typed))  # D-009 as first written asks
    runs.clear()

    response = env.search("markdown tables")
    assert response.state is ResponseState.RESULTS and response.clarification is None
    assert len(runs) == 1  # the file-type reading is not run internally
    assert response.plan.constraints == () and "markdown" in response.plan.topic.lexical_text
    assert env.names(response)[0].startswith("Notes/markdown_tables_")
    [label] = response.alternative_readings
    assert (label.span, label.reading, label.syntax, label.answer) == ("markdown", "type=markdown", "type:markdown",
                                                                       {0: "type=markdown"})
    assert "type:markdown" in label.text


def test_the_label_syntax_keeps_only_that_type(env):
    response = env.search("markdown tables type:markdown")
    assert response.results and all(r.document and r.document.extension == ".md" for r in response.results)
    [constraint] = response.plan.constraints
    assert constraint.field is Field.TYPE and constraint.value == (".md",) and constraint.enforcement.value == "hard"
    assert response.alternative_readings == ()  # already requested


def test_the_label_answer_re_plans_the_word_as_a_type_preference(env):
    label = env.search("markdown tables").alternative_readings[0]
    response = env.search("markdown tables", answers=label.answer)
    assert response.state is ResponseState.RESULTS
    [constraint] = response.plan.constraints
    assert constraint.field is Field.TYPE and constraint.enforcement.value == "strict_preferred"
    assert "markdown" not in response.plan.topic.lexical_text.lower()
    assert response.results[0].document and response.results[0].document.extension == ".md"
    assert response.alternative_readings == ()  # answered


def test_an_unfielded_date_is_still_asked_alongside_a_format_word(env, runs):
    response = env.search("markdown tables from last week")
    assert response.state is ResponseState.CLARIFICATION_REQUIRED and response.results == ()
    [asked] = response.clarification.questions
    assert asked.reason == "date_field"
    assert len(runs) == 2  # the default and the modified reading; not the file-type reading
    assert [a.syntax for a in response.alternative_readings] == ["type:markdown"]
    modified = next(o.answer for o in asked.options if "modified" in o.label)
    answered = env.search("markdown tables from last week", answers=modified)
    assert answered.state is ResponseState.RESULTS and env.names(answered)[0] == "Late/modified_last_week.txt"
    assert [a.syntax for a in answered.alternative_readings] == ["type:markdown"]


def test_year_cues_are_still_compared(env, runs):
    env.search("markdown tables 2024")
    assert len(runs) == 2  # the default and the year reading
    assert any(c.field is Field.CREATED for c in runs[1].constraints)


def test_fixed_questions_are_unchanged(env):
    recent = env.search("recent markdown tables")
    assert recent.state is ResponseState.CLARIFICATION_REQUIRED
    assert [q.reason for q in recent.clarification.questions] == ["recent_files"]
    folder = env.search("markdown tables in the Missing folder")
    assert [q.reason for q in folder.clarification.questions] == ["unknown_folder"]
    assert [a.syntax for a in folder.alternative_readings] == ["type:markdown"]
