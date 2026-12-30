"""M3 + M4 through the session, as the REPL drives it (`route()` → `handle()` → render): result handles and
references, derived and complete handles, open / Show in Explorer with D-083's categories, workspace-aware
discovery, and file tasks from result references with preview, explicit approval, revalidation, report,
undo and start-up recovery. Real SQLite and LanceDB; the Recycle Bin double and a fake launcher."""
from __future__ import annotations

import io
import os
from pathlib import Path

import pytest

from syami.application.session.coordinator import (
    DetailsOutcome,
    HistoryOutcome,
    Message,
    OpenOutcome,
    SearchOutcome,
    SessionCoordinator,
    TaskPreviewOutcome,
    TaskReportOutcome,
)
from syami.application.tasks.service import TaskService
from syami.domain.tasks import OpState, TaskState
from syami.interface.console import make_console
from syami.interface.render import render
from tests.search_env import SearchEnv
from tests.task_env import make_env


class FakeLauncher:
    def __init__(self):
        self.opened: list[str] = []
        self.shown: list[str] = []

    def open(self, path):
        self.opened.append(path)

    def show_in_explorer(self, path):
        self.shown.append(path)


@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    for i in range(12):
        env.write(f"Notes/kalman_part_{i:02}.txt", f"kalman filter notes part {i} prediction update")
    env.write("Archive/raft.txt", "raft consensus elects a leader")
    env.write("Notes/kalman_summary.md", "kalman filter notes summary")
    env.write("Tools/setup.exe", b"MZ not really a program")
    env.write("Tools/invoice.pdf.exe", b"MZ disguised")
    env.index()
    return env


@pytest.fixture
def session(env, tmp_path):
    tasks = TaskService(env.db, make_env(tmp_path))
    s = SessionCoordinator(env.db, embedder=env.embedder, background=False, tasks=tasks, launcher=FakeLauncher())
    s.start()
    yield s
    s.shutdown()


def turn(session, text):
    request = session.route(text)
    assert request is not None
    outcome = session.handle(request)
    render(make_console(file=io.StringIO(), width=72), outcome)  # every outcome renders without error
    return outcome


def names(outcome: SearchOutcome) -> list[str]:
    return [os.path.basename(r.document.path) for r in outcome.result_set.items if r.document is not None]


# --- M3: references ----------------------------------------------------------------------------------

def test_references_to_earlier_sets_by_handle_ordinal_and_range(session):
    kalman = turn(session, "kalman filter notes")
    turn(session, "raft consensus")
    details = turn(session, "details of R1.2")  # an earlier set, by handle
    assert isinstance(details, DetailsOutcome) and details.handle == "R1"
    assert details.result.document_id == kalman.result_set.items[1].document_id
    assert turn(session, "details of the first one").handle == "R2"  # no handle: the latest set
    ambiguous = turn(session, "details of the second one from the previous search")
    assert ambiguous.code == "reference_problem" and ambiguous.data["code"] == "ambiguous_set"
    assert turn(session, "details R9.1").data["code"] == "no_handle"


def test_stale_handles_are_reported_not_substituted(session):
    for _ in range(21):
        turn(session, "kalman")
    assert turn(session, "details R1.1").data["code"] == "stale_handle"
    assert isinstance(turn(session, "details R21.1"), DetailsOutcome)


def test_ranked_sets_never_mean_all_matching_files(session, tmp_path):
    turn(session, "kalman filter notes")
    refused = turn(session, f'move them to "{tmp_path / "dest"}"')
    assert refused.code == "reference_problem" and refused.data["code"] == "ranked_all"
    assert session.pending_confirmation() is None


def test_derived_handles_filter_and_exclude_keep_provenance(session):
    turn(session, "kalman filter notes")
    markdown = turn(session, "only the markdown in R1")
    assert isinstance(markdown, SearchOutcome) and markdown.result_set.parent == "R1"
    assert markdown.result_set.kind == "ranked"  # a filter of a ranked set is still ranked
    assert names(markdown) == ["kalman_summary.md"] and markdown.result_set.derivation == "R1 · markdown"
    full = turn(session, "kalman filter notes")
    without = turn(session, "exclude 1-2")
    assert without.result_set.parent == full.result_set.handle
    assert len(without.result_set.items) == len(full.result_set.items) - 2
    assert len(full.result_set.items) == len(session._sets()[-2].items)  # never edited in place


def test_complete_list_is_uncapped_and_allows_all(session, env, tmp_path):
    for i in range(110):
        env.write(f"Bulk/item_{i:03}.csv", "a,b")
    listed = turn(session, "/list csv files")
    assert isinstance(listed, SearchOutcome) and listed.result_set.kind == "complete"
    assert len(listed.result_set.items) == 110  # the display cap (100) does not apply; the rescan found them
    preview = turn(session, f'copy all of them to "{tmp_path / "copies"}"')
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    assert len([op for op in preview.preview.plan.operations if op.kind.value == "copy"]) == 110
    assert turn(session, "/list kalman notes").code == "list_not_complete"  # topic words: ranked, not complete


def test_all_by_file_details_is_a_complete_set_and_move_them_works(session, env, tmp_path):
    """D-100: "show me all images in Downloads" → a complete set; "move them to ..." acts on all of it."""
    for i in range(3):
        env.write(f"Downloads/photo_{i}.jpg", b"\xff\xd8 not really a jpeg")
    env.write("Downloads/readme.txt", "not an image")
    env.write("Other/elsewhere.png", b"png")
    listed = turn(session, "show me all images in Downloads")
    assert isinstance(listed, SearchOutcome) and listed.result_set.kind == "complete"
    assert sorted(names(listed)) == ["photo_0.jpg", "photo_1.jpg", "photo_2.jpg"]
    dest = tmp_path / "Pictures"
    dest.mkdir()
    preview = turn(session, f'move them to "{dest}"')
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    assert preview.preview.plan.selection.handle_kind == "complete"
    out = io.StringIO()
    render(make_console(file=out, width=100), preview)
    assert "complete list" in out.getvalue()
    report = turn(session, "yes")
    assert isinstance(report, TaskReportOutcome) and report.report.state is TaskState.DONE
    assert sorted(p.name for p in dest.iterdir()) == ["photo_0.jpg", "photo_1.jpg", "photo_2.jpg"]


def test_all_with_topic_words_or_vague_details_stays_ranked(session, tmp_path):
    ranked = turn(session, "all kalman notes")  # topic words: relevance is never exhaustive
    assert isinstance(ranked, SearchOutcome) and ranked.result_set.kind == "ranked"
    refused = turn(session, f'move them to "{tmp_path / "dest"}"')
    assert refused.data["code"] == "ranked_all"
    vague = turn(session, "all large files")  # no exact threshold: not a complete set
    assert isinstance(vague, SearchOutcome) and vague.result_set.kind == "ranked"
    plain = turn(session, "pdf files")  # without "all", a search stays a ranked search
    assert isinstance(plain, SearchOutcome) and plain.result_set.kind == "ranked"


# --- M3: open and Show in Explorer (D-083) ---------------------------------------------------------------

def test_open_and_explorer_use_the_resolved_document(session, env):
    turn(session, "raft consensus")
    opened = turn(session, "open the first one")
    assert isinstance(opened, OpenOutcome) and opened.done and opened.category == "normal"
    shown = turn(session, "show 1 in explorer")
    assert shown.done and session._launcher.shown == [opened.path]
    os.rename(opened.path, opened.path + ".moved")
    moved = turn(session, "open 1")
    assert moved.category == "blocked" and not moved.done and len(session._launcher.opened) == 1


def test_risky_files_need_an_explicit_yes_and_disguised_ones_are_blocked(session):
    turn(session, "setup.exe")
    risky = turn(session, "open 1")
    assert risky.category == "risky" and risky.confirm and session._launcher.opened == []
    assert turn(session, "no").code == "not_done" and session._launcher.opened == []
    turn(session, "open 1")
    assert turn(session, "yes").done and len(session._launcher.opened) == 1
    turn(session, "invoice.pdf.exe")
    blocked = turn(session, "open 1")
    assert blocked.category == "blocked" and "really" in blocked.reason and len(session._launcher.opened) == 1


# --- M4 through the session ----------------------------------------------------------------------------------

def test_move_from_result_references_previews_then_runs_only_on_yes(session, env, tmp_path):
    dest = tmp_path / "Archive2024"
    turn(session, "kalman filter notes")
    preview = turn(session, f'move the first three to "{dest}"')
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    selection = preview.preview.plan.selection
    assert selection.handle == "R1" and selection.handle_kind == "ranked" and len(selection.items) == 3
    assert all(item.document_id and item.reference.startswith("R1.") for item in selection.items)
    assert not dest.exists()  # previewing changed nothing
    report = turn(session, "yes")
    assert isinstance(report, TaskReportOutcome) and report.report.state is TaskState.DONE
    assert len(list(dest.iterdir())) == 3
    undo_preview = turn(session, "undo")
    assert isinstance(undo_preview, TaskPreviewOutcome)
    turn(session, "yes")
    assert not dest.exists() or not list(dest.iterdir())


def test_approval_is_never_inferred_or_reused(session, tmp_path):
    turn(session, "raft consensus")
    turn(session, f'copy 1 to "{tmp_path / "out"}"')
    turn(session, "kalman")  # any other request drops the pending preview
    later = turn(session, "yes")  # no longer an approval of anything: just words
    assert not isinstance(later, TaskReportOutcome) and session.pending_confirmation() is None
    assert not (tmp_path / "out").exists()


def test_change_after_preview_voids_the_approval(session, env, tmp_path):
    turn(session, "raft consensus")
    preview = turn(session, f'move 1 to "{tmp_path / "out"}"')
    source = preview.preview.plan.operations[-1].source
    Path(source).write_text("edited after the preview")
    stale = turn(session, "yes")
    assert isinstance(stale, TaskPreviewOutcome) and stale.stale_reason and Path(source).exists()
    report = turn(session, "yes")  # the fresh preview needs (and gets) its own yes
    assert isinstance(report, TaskReportOutcome) and report.report.state is TaskState.DONE


def test_delete_recycles_and_undo_restores(session, env):
    turn(session, "raft consensus")
    preview = turn(session, "delete the first one")
    source = preview.preview.plan.operations[0].source
    report = turn(session, "yes")
    assert report.report.results[0].state is OpState.DONE and not Path(source).exists()
    turn(session, "undo")
    turn(session, "yes")
    assert Path(source).exists()


def test_structured_syntax_and_history(session, tmp_path):
    preview = turn(session, f'/mkdir "{tmp_path / "Projects" / "Thesis"}"')
    assert isinstance(preview, TaskPreviewOutcome) and len(preview.preview.plan.operations) == 2
    turn(session, "yes")
    history = turn(session, "/history")
    assert isinstance(history, HistoryOutcome) and history.entries[0].state is TaskState.DONE
    # No results shown yet: that is said before any question about the new name (D-107; never guessed).
    assert turn(session, "rename 2").code == "reference_problem"
    # Said of the list, so the list gets shorter and no file is touched; there is no list yet (1.0.1).
    assert turn(session, "remove 3 from the results").code == "reference_problem"
    assert turn(session, "/undo 999").code == "undo_not_possible"


def test_collision_preview_cannot_be_approved(session, env, tmp_path):
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "raft.txt").write_text("already here")
    turn(session, "raft consensus")
    preview = turn(session, f'copy 1 to "{dest}"')
    assert not preview.preview.approvable and session.pending_confirmation() is None
    assert (dest / "raft.txt").read_text() == "already here"


def test_start_up_recovery_reports_interrupted_tasks(session, env, tmp_path):
    from tests.task_env import SimulatedCrash

    turn(session, "raft consensus")
    crash_env = make_env(tmp_path, crash_at="after_started")
    crash_env.recycler = session.tasks.env.recycler
    session.tasks.env = crash_env
    turn(session, f'move 1 to "{tmp_path / "out"}"')
    with pytest.raises(SimulatedCrash):
        session.handle(session.route("yes"))
    session.tasks.release()
    restarted = SessionCoordinator(env.db, embedder=env.embedder, background=False,
                                   tasks=TaskService(env.db, make_env(tmp_path)), launcher=FakeLauncher())
    restarted.start()
    restarted.recover_tasks()
    notices = [n for n in restarted.notices() if n.code == "recovery_report"]
    assert notices and "had not" in notices[0].data["lines"][0]
    render(make_console(file=io.StringIO(), width=72), notices[0])
    restarted.shutdown()


# --- workspace-aware discovery -------------------------------------------------------------------------------

def test_other_workspaces_are_offered_never_shown_or_joined_silently(session, env):
    created = session.create_workspace("Study", [str(env.root / "Notes")])
    assert created.changed == "created"
    nothing_here = turn(session, '"raft consensus"')  # a quoted phrase: nothing in Study can match
    assert isinstance(nothing_here, SearchOutcome) and not nothing_here.result_set.items
    assert nothing_here.elsewhere and nothing_here.elsewhere[0][1] >= 1
    assert session.pending_confirmation() == "show_external"
    shown = turn(session, "yes")
    assert isinstance(shown, SearchOutcome) and shown.result_set.other_workspaces
    assert "raft.txt" in names(shown)
    from syami.application import workspaces as ws

    study = ws.find_workspace(env.db, "Study")
    assert [root.path for root in study.roots] == [str(env.root / "Notes")]  # membership unchanged


def test_the_repl_runs_a_task_end_to_end(env, tmp_path):
    """The real REPL loop (prompt_toolkit input, Rich output): search, move by reference, preview, yes,
    report, undo preview, yes, history. What a user types, and what they see."""
    from prompt_toolkit import PromptSession
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from syami.interface.repl import _key_bindings, run_repl

    dest = tmp_path / "Archive"
    buffer = io.StringIO()
    console = make_console(file=buffer, width=100, color_system=None)
    with create_pipe_input() as pipe:
        session = PromptSession(input=pipe, output=DummyOutput(), key_bindings=_key_bindings())
        for line in ("raft consensus", f'move the first one to "{dest}"', "yes", "undo", "yes", "/history", "/quit"):
            pipe.send_text(line + "\r")
        coordinator = SessionCoordinator(env.db, embedder=env.embedder, background=False,
                                         tasks=TaskService(env.db, make_env(tmp_path)), launcher=FakeLauncher())
        assert run_repl(console, coordinator, session=session) == 0
    output = buffer.getvalue()
    assert "Preview" in output and "Type yes to do exactly this" in output
    assert "Task 1" in output and "Undo 2" in output and "/undo reverses it" in output
    assert (env.root / "Archive" / "raft.txt").exists() and not (dest / "raft.txt").exists()


# --- D-099: identity and Mark of the Web at warning and at confirmation ------------------------------------

def _forget_identity(env, name: str) -> None:
    from syami.infrastructure.database.db import get_connection

    connection = get_connection(env.db)
    try:
        connection.execute("UPDATE documents SET file_id = NULL WHERE filename = ?", (name,))
        connection.commit()
    finally:
        connection.close()


def test_missing_identity_refuses_to_open_but_allows_explorer(session, env):
    _forget_identity(env, "raft.txt")
    turn(session, "raft consensus")
    refused = turn(session, "open 1")
    assert refused.category == "blocked" and "no record of this file's identity" in refused.reason
    assert session._launcher.opened == []
    shown = turn(session, "show 1 in explorer")  # read-only, still offered
    assert shown.done and len(session._launcher.shown) == 1


def test_identity_change_between_warning_and_yes_blocks(session, env):
    turn(session, "setup.exe")
    warned = turn(session, "open 1")
    assert warned.confirm
    path = Path(warned.path)
    path.rename(path.with_name("setup_old.exe"))
    path.write_bytes(b"MZ a different program")  # same name, another file
    refused = turn(session, "yes")
    assert refused.category == "blocked" and not refused.done and session._launcher.opened == []


def test_download_mark_appearing_before_yes_blocks(session):
    turn(session, "setup.exe")
    warned = turn(session, "open 1")
    with open(warned.path + ":Zone.Identifier", "wb") as stream:
        stream.write(b"[ZoneTransfer]\r\nZoneId=3\r\n")
    refused = turn(session, "yes")
    assert refused.category == "blocked" and "internet" in refused.reason and session._launcher.opened == []


def test_build_restriction_through_the_session(env, tmp_path):
    tasks = TaskService(env.db, make_env(tmp_path, allow_recycle=False))
    s = SessionCoordinator(env.db, embedder=env.embedder, background=False, tasks=tasks, launcher=FakeLauncher())
    s.start()
    try:
        turn(s, "raft consensus")
        refused = turn(s, "delete 1")
        assert isinstance(refused, TaskPreviewOutcome) and not refused.preview.approvable
        assert refused.preview.blocking[0].code == "recycling_disabled" and s.pending_confirmation() is None
        copied = turn(s, f'copy 1 to "{tmp_path / "copies"}"')  # ordinary copies still work
        assert copied.preview.approvable
        assert turn(s, "yes").report.state is TaskState.DONE
    finally:
        s.shutdown()


# --- found by the pre-release campaign (2026-12-26) ------------------------------------------------------------------

def test_after_a_file_moves_into_a_new_folder_it_is_still_the_file(session, env):
    turn(session, "raft")
    turn(session, "move 1 to a new folder called Papers")
    assert isinstance(turn(session, "yes"), TaskReportOutcome)
    again = turn(session, "rename it to consensus")  # at once: the index has not seen the move yet
    assert isinstance(again, TaskPreviewOutcome), again
    assert [Path(o.source).name for o in again.preview.plan.operations] == ["raft.txt"]
    turn(session, "no")
    turn(session, "create a folder called Empty")
    turn(session, "yes")
    folder = turn(session, "rename that folder to Later")
    assert isinstance(folder, TaskPreviewOutcome) and Path(folder.preview.plan.operations[0].source).name == "Empty"


def test_duplicates_and_clean_up_know_the_workspaces_own_folders(session):
    for words in ("find duplicates in Notes", "clean up the Archive folder", "clean up Notes please"):
        outcome = turn(session, words)
        assert type(outcome).__name__ in ("DuplicatesOutcome", "CleanupOutcome"), (words, outcome)
        assert Path(outcome.where).name in ("Notes", "Archive")


def test_files_found_by_topic_wait_for_the_users_pick(session):
    found = turn(session, "find the notes about raft consensus and move them to Archive")
    assert isinstance(found, SearchOutcome) and session.pending_confirmation() is None
    said = [n for n in session.notices() if n.code == "find_then"]
    assert said and said[0].data["example"] == "move 1-3 to Archive"


def test_a_restored_file_is_shown_by_its_own_name(session, env):
    turn(session, "raft")
    turn(session, "delete 1")
    turn(session, "yes")
    for outcome in (turn(session, "undo"), turn(session, "yes")):
        out = io.StringIO()
        render(make_console(file=out, width=200, force_terminal=False, color_system=None), outcome)
        assert "raft.txt" in out.getvalue() and "$R" not in out.getvalue()
    nothing = turn(session, "undo")
    assert "nothing left to undo" in nothing.data["reason"]


def test_one_file_of_a_kind_in_a_folder_is_planned_or_asked_about(session):
    preview = turn(session, "delete the text file in Archive")  # there is one
    assert preview.pending.spec.task_type.value == "recycle" and len(preview.pending.spec.selection.items) == 1
    turn(session, "no")
    asked = turn(session, "delete the text file in Notes")  # there are twelve
    assert session.pending_confirmation() is None
    assert '12 files match "the text file in Notes"' in asked.data["message"] and "and 6 more" in asked.data["message"]


@pytest.mark.parametrize("words", ["delete raft.txt in Archive and Notes", "copy raft.txt in Archive and Notes to Tools",
                                   "delete setup.exe and raft.txt in Archive"])
def test_a_named_file_never_brings_a_whole_folder(session, words):
    turn(session, words)
    assert session.pending_confirmation() is None


def test_it_is_renamed_in_a_folder_whose_name_says_to(session, env):
    turn(session, "raft")
    turn(session, "move 1 to a new folder called Trip to Goa")
    turn(session, "yes")
    turn(session, "rename it to consensus")
    turn(session, "yes")
    assert (env.root / "Trip to Goa" / "consensus.txt").exists()


def test_undo_is_about_the_workspace_it_is_typed_in(session, env, tmp_path):
    first, other = session.active_workspace(), tmp_path / "Other"
    (other / "Deep").mkdir(parents=True)
    (other / "bees.txt").write_text("notes about bees")
    here, there, nowhere = env.root / "Made here", other / "Made there", tmp_path / "Made nowhere"

    def make(folder):
        turn(session, f'/mkdir "{folder}"')
        turn(session, "yes")
        assert folder.is_dir()

    make(here)
    second = session.create_workspace("Other", [str(other)])
    second = getattr(second, "workspace", None) or session.active_workspace()
    assert second.id != first.id and turn(session, "/undo").code == "undo_nothing_here"  # the last change is the first one's
    make(there)
    session.open_workspace(first.id)
    turn(session, "undo")
    turn(session, "yes")
    assert not here.exists() and there.is_dir()  # though the other one's is newer
    make(nowhere)  # in no workspace: any conversation can take it back
    turn(session, "/undo")
    turn(session, "yes")
    assert not nowhere.exists() and turn(session, "/undo").code == "undo_nothing_here"
    session.open_workspace(second.id)
    turn(session, "/undo")
    turn(session, "yes")
    assert not there.exists() and turn(session, "/undo").code == "undo_not_possible"
