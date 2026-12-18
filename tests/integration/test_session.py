"""M2 session end to end on a real index (real SQLite, LanceDB and processing; a deterministic embedder):
the coordinator's turns, minimal result references and paging, clarification answers, folder and
exclusion services, status, `--json`, width-safe rendering, the CLI and the REPL loop (D-077, D-084, D-089)."""
from datetime import datetime
import io
import json
import os

import pytest
from rich.cells import cell_len

from syami.application.index_registry import active_store
from syami.application.session import coordinator as coordinator_module
from syami.application.session.coordinator import (
    DetailsOutcome,
    ExclusionsOutcome,
    FolderAdded,
    FolderRemoved,
    FoldersOutcome,
    Message,
    Quit,
    SearchOutcome,
    SessionCoordinator,
    StatusOutcome,
)
from syami.domain.search import ResponseState
from syami.infrastructure.database.db import get_connection
from syami.interface import cli
from syami.interface.console import ensure_utf8_output, make_console
from syami.interface.json_output import SCHEMA, response_to_dict
from syami.interface.render import folder_label, render
from tests.search_env import SearchEnv


def at(day: int) -> datetime:
    return datetime(2026, 11, day, 12, 0).astimezone()


@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    for i in range(23):
        env.write(f"Notes/kalman_part_{i:02}.txt", f"kalman filter notes part {i} prediction update step",
                  created=at(1 + i % 20), modified=at(2 + i % 20))
    env.write("Notes/[draft] kalman \u6771\u4eac \u0b39\u0bbf.txt", "kalman filter draft with a bracketed name",
              created=at(3), modified=at(4))
    env.write("Archive/raft.txt", "raft consensus elects a leader", created=at(5), modified=at(6))
    env.index()
    return env


@pytest.fixture
def session(env):
    s = SessionCoordinator(env.db, embedder=env.embedder, background=False)
    s.start()
    return s


def turn(session, text):
    request = session.route(text)
    assert request is not None
    return session.handle(request)


# --- search, references, paging --------------------------------------------------------------------

def test_a_search_gets_a_handle_pages_and_detail_references(session, env):
    first = turn(session, "kalman filter notes")
    assert isinstance(first, SearchOutcome) and first.result_set.handle == "R1" and first.start == 0
    total = len(first.result_set.items)
    assert 21 <= total <= 25  # the 24 kalman files (and possibly a weak vector candidate)
    matches = first.result_set.response.confident_count
    assert matches is not None and matches > 10
    starts = []  # D-133: `more` reaches every item, five matches at a time, then the weaker files
    while isinstance(page := turn(session, "more"), SearchOutcome):
        assert page.result_set.handle == "R1"
        starts.append(page.start)
    assert starts == [*range(5, matches, 5), *range(matches, total, 5)]
    assert page == Message("no_more", {"handle": "R1", "count": total})
    details = turn(session, "details 3")
    assert isinstance(details, DetailsOutcome) and details.number == 3 and details.exists
    assert details.result.document_id == first.result_set.items[2].document_id
    assert details.result.document is not None
    os.remove(details.result.document.path)
    assert turn(session, "details 3").exists is False  # moved or deleted since indexing: said so
    out_of_range = turn(session, "details 99")  # M3: a reference problem, never another file
    assert out_of_range.code == "reference_problem" and out_of_range.data["code"] == "out_of_range"
    assert turn(session, "raft").result_set.handle == "R2"


def test_a_clarification_is_answered_by_number_and_errors_are_explained(session):
    asked = turn(session, "recent files")
    assert asked.result_set.response.state is ResponseState.CLARIFICATION_REQUIRED
    assert session.pending_questions() == 1
    assert turn(session, "3").code == "answer_range"
    assert session.route("1 2").kind.value == "answer" and turn(session, "1 2").code == "answer_count"
    answered = turn(session, "2")
    assert isinstance(answered, SearchOutcome) and answered.refined_from == "R1"
    assert answered.result_set.answers == {0: "modified"} and answered.result_set.response.sort_basis == "modified_desc"
    assert session.pending_questions() == 0 and session.route("2").kind.value == "search"
    turn(session, "recent files")
    assert turn(session, "never mind").code == "cancelled" and session.pending_questions() == 0


def test_broader_search_reruns_the_latest_search(session):
    assert turn(session, "broader").code == "no_results_yet"
    narrow = turn(session, "pdf files modified in 2001")  # no PDF, nothing from 2001
    assert narrow.result_set.response.broader_search_available
    broader = turn(session, "/broader")
    assert broader.result_set.broader and broader.refined_from == narrow.result_set.handle


def test_file_operations_chat_and_unknown_commands_get_honest_replies(session):
    # M4: a task whose destination is not a full path, a known folder or a folder in the workspace is explained,
    # never guessed. D-129: "the Archive folder" is the workspace's Archive; "these" then needs results first.
    assert turn(session, "move these to the Nowhere folder").code == "task_help"
    assert turn(session, "move these to the Archive folder").code == "reference_problem"
    # Organising (M6; follow-up questions 2026-12-07): a sort without its key is asked about, never guessed.
    from syami.application.session.coordinator import TaskQuestionOutcome

    sort = turn(session, "sort my downloads")
    assert isinstance(sort, TaskQuestionOutcome) and sort.question.slot.name == "key"
    assert turn(session, "cancel").code == "cancelled"
    assert turn(session, "hi").code == "chat"
    unknown = turn(session, "/frobnicate")
    assert unknown.code == "unknown_command" and unknown.error
    assert isinstance(turn(session, "/quit"), Quit)


def test_activity_events_follow_the_turn(session):
    seen = []
    session.events.subscribe(lambda e: seen.append(e.activity.value))
    turn(session, "kalman")
    turn(session, "/frobnicate")
    assert seen == ["searching", "success", "idle", "working", "error", "idle"]


# --- folders, exclusions, status --------------------------------------------------------------------

def test_folders_of_the_active_workspace_are_added_listed_refused_and_removed_with_their_rows(session, env, tmp_path):
    outside = tmp_path / "Other"
    outside.mkdir()
    (outside / "a.txt").write_text("x", encoding="utf-8")
    listed = turn(session, "/folders")
    assert isinstance(listed, FoldersOutcome) and len(listed.folders) == 1  # SearchEnv's scan made one
    assert turn(session, f"/folders add {tmp_path / 'missing'}").data["reason"] == "That folder does not exist."
    assert "file" in turn(session, f"/folders add {outside / 'a.txt'}").data["reason"]
    assert "already covered" in turn(session, f"/folders add {env.root / 'Notes'}").data["reason"]
    added = turn(session, f"/folders add {outside}")
    assert isinstance(added, FolderAdded) and added.folder.path == str(outside) and not added.scanning
    assert added.workspace == "My folders"  # SearchEnv's folder was adopted into it at start (D-094)
    assert "already in My folders" in turn(session, f"/folders add {outside}").data["reason"]

    store = active_store(env.db)
    assert store is not None and store.list_document_ids()
    removed = turn(session, "/folders remove 1")
    assert isinstance(removed, FolderRemoved) and removed.removal.documents_removed == 25
    connection = get_connection(env.db)
    try:
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM scan_scopes").fetchone()[0] == 1  # only Other is left
    finally:
        connection.close()
    assert not turn(session, "kalman").result_set.items
    assert env.root.joinpath("Archive", "raft.txt").exists()  # the files themselves are untouched
    assert not store.list_document_ids()  # their vectors are gone too


def test_exclusions_are_added_switched_and_removed(session, env):
    listed = turn(session, "/exclude")
    assert isinstance(listed, ExclusionsOutcome) and any(r["id"] == "version_control" for r in listed.rules)
    added = turn(session, "/exclude add *.tmp")
    assert added.changed["applies_to"] == "glob" and added.changed["patterns"] == ["*.tmp"]
    assert turn(session, "/exclude add *.tmp").code == "exclusion_error"
    folder = turn(session, f"/exclude add {env.root / 'Archive'}")
    assert folder.changed["applies_to"] == "directory"
    assert turn(session, "/exclude add C:/no/such/place").code == "exclusion_error"
    off = turn(session, "/exclude off python_caches")
    assert off.changed == {**off.changed, "id": "python_caches", "enabled": False}
    assert turn(session, "/exclude off no_such_rule").code == "exclusion_error"
    removed = turn(session, f"/exclude remove {added.changed['id']}")
    assert removed.removed == added.changed["id"] and all(r["id"] != added.changed["id"] for r in removed.rules)
    assert turn(session, "/exclude remove version_control").code == "exclusion_error"


def test_status_counts_what_is_indexed(session):
    status = turn(session, "/status")
    assert isinstance(status, StatusOutcome)
    assert status.index.files == 25 and status.index.content["content_indexed"] == 25
    assert status.index.queued == 0 and status.index.failed == 0 and len(status.index.folders) == 1
    assert status.lane is None  # one-shot mode: no background lane


# --- output: JSON and rendering -----------------------------------------------------------------------

def test_json_has_the_same_keys_in_every_state(session):
    keys = None
    for query in ("kalman filter notes", "zzzz nothing at all", "recent files"):
        outcome = session.search(query)
        document = json.loads(json.dumps(response_to_dict(outcome.result_set.response, "R1"), ensure_ascii=False))
        assert document["schema"] == SCHEMA
        keys = keys or set(document)
        assert set(document) == keys
    assert document["state"] == "clarification_required"
    assert document["clarification"]["questions"][0]["options"][1] == {
        "number": 2, "label": document["clarification"]["questions"][0]["options"][1]["label"],
        "answer": {"0": "modified"}}


@pytest.mark.parametrize("width", [40, 60, 100])
def test_rendering_never_exceeds_the_width_and_shows_file_text_literally(session, width):
    buffer = io.StringIO()
    console = make_console(file=buffer, width=width, color_system=None)
    for text in ("kalman draft", "more", "details 1", "recent files", "/status", "/folders", "/exclude", "/help"):
        render(console, turn(session, text))
    output = buffer.getvalue()
    lines = output.splitlines()
    assert lines and max(cell_len(line) for line in lines) <= width
    assert "[draft]" in output and "\u6771\u4eac" in output  # not markup, not mangled


def test_narrow_windows_get_cards_with_every_fact_and_wide_ones_a_table(session):
    """D-134: below 100 columns each file is two lines, the name, then folder · type · date · a short match."""
    for width, table in ((80, False), (120, True)):
        buffer = io.StringIO()
        render(make_console(file=buffer, width=width, color_system=None), turn(session, "kalman draft"))
        output = buffer.getvalue()
        assert ("Match" in output) is table and ("Name" in output) is table
        match_lines = [line for line in output.splitlines() if " · name" in line or "high" in line]
        assert match_lines and all(len(line) <= width for line in output.splitlines())


def test_folders_are_relative():
    assert folder_label(r"C:\Data\Work\College\NLP\a.pdf", (r"C:\Data\Work",)) == "Work \u203a College \u203a NLP"
    assert folder_label(r"C:\Data\Work\a.pdf", (r"C:\Data\Work",)) == "Work"


def test_redirected_output_is_utf8():
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252")
    ensure_utf8_output(stream)
    stream.write("\u6771\u4eac.txt \U0001F4C4")
    stream.flush()
    assert raw.getvalue().decode("utf-8") == "\u6771\u4eac.txt \U0001F4C4"


# --- the command line and the REPL ---------------------------------------------------------------------

@pytest.fixture
def fake_default_embedder(env, monkeypatch):
    monkeypatch.setattr(coordinator_module, "_default_embedder", lambda: env.embedder)


def test_cli_search_json_and_plain(env, fake_default_embedder, capsys):
    assert cli.main(["search", "kalman", "filter", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["state"] == "results" and document["results"][0]["path"].endswith(".txt")
    assert cli.main(["search", "recent", "files", "--answer", "0=modified", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["state"] == "results"
    assert cli.main(["search", "x", "--answer", "nonsense"]) == 2
    assert cli.main([]) == 0 and "lockin" in capsys.readouterr().out


def test_lockin_refuses_without_a_terminal(capsys):
    assert cli.run_lockin() == 2
    assert "syami search" in capsys.readouterr().err


def test_the_repl_greets_answers_and_handles_ctrl_c(env):
    from prompt_toolkit import PromptSession
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from syami.interface.repl import _key_bindings, run_repl

    buffer = io.StringIO()
    console = make_console(file=buffer, width=80, color_system=None)
    with create_pipe_input() as pipe:
        session = PromptSession(input=pipe, output=DummyOutput(), key_bindings=_key_bindings())
        pipe.send_text("hi\r")
        pipe.send_text("kalman draft\r")
        pipe.send_text("typed then cleared\x03")  # Ctrl+C on a typed line clears it
        pipe.send_text("\x03")  # first Ctrl+C on an empty line: a hint
        pipe.send_text("/help\r")
        pipe.send_text("\x03\x03")  # twice: leave
        coordinator = SessionCoordinator(env.db, embedder=env.embedder, background=False)
        assert run_repl(console, coordinator, session=session) == 0
    output = buffer.getvalue()
    assert "Welcome back" in output and "What are we looking for?" in output
    assert "[draft] kalman" in output and "R1" in output
    assert output.count("Press Ctrl+C again to leave") == 2  # once before /help, once at the end
    assert "typed then cleared" not in output  # the cleared line never ran as a search
    assert "/folders" in output  # help was shown
