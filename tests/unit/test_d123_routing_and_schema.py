"""D-123: fewer search lines go to the model (cues the planner already reads), and the model's structured output is
compact (request-schema-v2: each kind carries only its own fields) while validation stays strict."""
import json

import pytest

from syami.application.interpreter.interpreter import (
    InterpretationError,
    PROMPT_VERSION,
    SessionContext,
    build_messages,
    load_prompt,
    validate,
)
from syami.application.session.router import addresses_syami, route
from syami.domain.request import RequestKind

# --- routing (1b) ------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line", [
    "only Word documents about Kalman tuning", "just the ppt about raft", "kalman sensor fusion noise covariances, docx only",
    "markdown fenced code blocks and tables, only .txt", "sourdough hydration file created earlier this week",
    "only PDFs on Japan Dotonbori food and Nara day trip",
    "how to make each slide carry one clear idea"])
def test_cues_the_planner_reads_in_full_do_not_reach_the_model(line):
    request = route(line)
    assert request is not None and request.kind is RequestKind.SEARCH and not request.free_form


@pytest.mark.parametrize("line", [
    "only the pdfs", "only those from last week", "only the ones from 2023", "the earlier results but only pdfs",
    "just the ones I opened yesterday", "only Word documents, not the drafts",
    # questions about Syami without its name still reach the model (1c is not implemented)
    "how do I add a folder?", "do my files leave this computer?", "what can it do", "where are my files kept?"])
def test_refinements_questions_and_other_cues_still_reach_the_model(line):
    request = route(line)
    assert request is not None and request.kind is RequestKind.SEARCH and request.free_form


@pytest.mark.parametrize("line,addressed", [
    ("can you open files?", True), ("kya tum internet use karte ho?", True), ("syami, help me", True),
    ("what's your status", True), ("aap kaun ho", True), ("how to make slides", False),
    ("a youtube tutorial on yoga", False),
    ("the yours truly letter", True)])  # conservative: such a line keeps the model's reading, as before D-123
def test_lines_that_speak_to_syami(line, addressed):
    assert addresses_syami(line) is addressed


# --- compact output (request-schema-v2) --------------------------------------------------------------------------------

def _branches():
    _, schema, _ = load_prompt()
    return {json.dumps(b["properties"]["kind"]): b for b in schema["anyOf"]}


def test_each_kind_carries_only_its_own_fields():
    expected = {
        '{"enum": ["search", "refine_search"]}': (["kind", "search_text"], ["target_handle"]),
        # search_text is required for a task (null when no files are meant): the grammar emits required fields
        # first, and optional, the model left a move's or copy's reference out (D-123 evaluation)
        '{"const": "task"}': (["kind", "search_text", "task"], ["destination", "sort_by", "rename", "folder"]),
        '{"const": "reference_action"}': (["kind", "action", "item"], []),
        '{"const": "command"}': (["kind", "command"], ["folder"]),
        '{"const": "chat"}': (["kind", "reply"], []),
        '{"const": "out_of_scope"}': (["kind"], ["reply"]),
        '{"const": "undo"}': (["kind"], []),
        '{"const": "preference"}': (["kind", "pref_key", "pref_value"], []),
    }
    branches = _branches()
    assert set(branches) == set(expected)
    for kind, (required, optional) in expected.items():
        branch = branches[kind]
        assert branch["required"] == required and branch["additionalProperties"] is False
        order = ["kind", "search_text", "task", "destination", "sort_by", "rename", "folder"]             if kind == '{"const": "task"}' else [*required, *optional]
        assert list(branch["properties"]) == order  # the grammar emits this order: v1's, as in the examples
        assert "needs_clarification" not in branch["properties"]
        assert not any(json.dumps(spec).find('"null"') >= 0 or None in spec.get("enum", [])
                       for name, spec in branch["properties"].items() if (kind, name) != ('{"const": "task"}', "search_text"))
    assert PROMPT_VERSION.startswith("interpreter-v2")


def test_the_examples_show_compact_answers():
    messages = build_messages("find my notes", SessionContext())
    answers = [m["content"] for m in messages if m["role"] == "assistant"]
    assert answers and not any("null" in answer.replace('"search_text": null', "") or "needs_clarification" in answer
                               for answer in answers)
    tasks = [json.loads(answer) for answer in answers if '"kind": "task"' in answer]
    assert tasks and all(list(task)[:3] == ["kind", "search_text", "task"] for task in tasks)  # as the grammar emits
    system = messages[0]["content"]
    assert "needs_clarification" not in system and "null for every other kind" not in system


CONTEXT = SessionContext("R1", "kalman filter notes", 12, "College")


@pytest.mark.parametrize("raw,kind", [
    ({"kind": "search", "search_text": "kalman notes"}, RequestKind.SEARCH),
    ({"kind": "refine_search", "search_text": "kalman filter notes pdf"}, RequestKind.SEARCH),
    ({"kind": "task", "search_text": "all", "task": "recycle"}, RequestKind.TASK),
    ({"kind": "task", "search_text": None, "task": "sort", "folder": "Downloads"}, RequestKind.TASK),
    ({"kind": "reference_action", "action": "open", "item": 2}, RequestKind.REFERENCE_ACTION),
    ({"kind": "command", "command": "status"}, RequestKind.COMMAND),
    ({"kind": "chat", "reply": "Hi!"}, RequestKind.CHAT),
    ({"kind": "out_of_scope"}, RequestKind.OUT_OF_SCOPE),
    ({"kind": "undo"}, RequestKind.COMMAND),
])
def test_compact_outputs_validate(raw, kind):
    text = {"search": "find kalman notes", "refine_search": "only the pdf ones", "task": "recycle all of them",
            "command": "status please"}.get(raw["kind"], "sort my Downloads folder")
    assert validate(raw, text, CONTEXT).request.kind is kind


def test_the_v1_form_with_every_field_spelled_out_is_still_accepted():
    raw = {"kind": "search", "search_text": "kalman notes", "task": None, "destination": None, "action": None,
           "item": None, "command": None, "reply": None, "sort_by": None, "rename": None, "folder": None,
           "pref_key": None, "pref_value": None, "needs_clarification": False}
    assert validate(raw, "find kalman notes", CONTEXT).request.kind is RequestKind.SEARCH


@pytest.mark.parametrize("raw", [
    {"kind": "search", "search_text": "kalman notes", "confidence": 0.9},  # a key outside the schema
    {"kind": "search", "search_text": "kalman notes", "destination": "D:\\x"},  # a field of another kind
    {"kind": "task"},  # a task without its task
    {"kind": "reference_action", "action": "open"},  # without its item
    {"kind": "delete_everything"},
])
def test_validation_stays_strict(raw):
    with pytest.raises(InterpretationError):
        validate(raw, "find kalman notes", CONTEXT)


# --- status questions take the status command without the model (H02) --------------------------------------------------

@pytest.mark.parametrize("line", [
    "is indexing finished?", "Is indexing done", "how many files are indexed?", "How many files have you indexed so far?",
    "how many files have been indexed till now", "Is Syami still processing?", "are you still indexing my files?",
    "What's the indexing status?", "indexing progress", "syami, is indexing finished?"])
def test_status_questions_are_the_status_command(line):
    request = route(line)
    assert request is not None and request.kind is RequestKind.COMMAND and request.command == "status"


@pytest.mark.parametrize("line", [
    "what is the current directory we are in", "where am I?", "which folder am I in", "What's the current workspace",
    "what is my current location", "syami, where are we right now"])
def test_where_questions_show_the_active_workspace(line):
    """D-134: a question about where Syami is looking is never a file search."""
    request = route(line)
    assert request is not None and request.command == "workspaces" and request.args == ("info",)


@pytest.mark.parametrize("line", [
    "indexing status report pdf", "how many files about raft", "is the raft notes file finished",
    "indexing notes from last week", "the finished budget report", "status of my visa application",
    "how many files are about kalman filters", "current directory notes", "where are the invoices",
    "what is the current folder structure of my project"])
def test_searches_that_share_their_words_stay_searches(line):
    request = route(line)
    assert request is not None and request.kind is RequestKind.SEARCH


# --- "aur" (Hindi "and") between item numbers (M09) --------------------------------------------------------------------

def test_aur_joins_item_numbers_like_and():
    from syami.application.session.references import parse_selection

    assert parse_selection("2 aur 5") == parse_selection("2 and 5")
    assert parse_selection("2 aur 5 aur sab") is None  # any other word still makes it no reference


def test_a_reference_with_aur_is_rebuilt_only_from_the_users_numbers():
    text = "bro shift 2 and 5 to downloads only"
    reading = {"kind": "task", "search_text": "2 aur 5", "task": "move", "destination": "Downloads"}
    assert validate(reading, text, CONTEXT).request.args == ("move 2 aur 5 to Downloads",)  # a preview, needs a yes
    for unbacked in ("2 aur 7", "2 aur 5 aur sab"):  # a number the user did not say, or another word: asked instead
        assert validate({**reading, "search_text": unbacked}, text, CONTEXT).request.args == ()
