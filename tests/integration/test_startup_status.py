"""Start-up and workspace status (D-121): a status is never "ready" before the folders' first look has finished,
counts are the active workspace's (each live file once), nothing is scanned before onboarding's confirmation (with
the real background lane), only the chosen folder is indexed, and the session's start-up lines say whether the
workspace was restored, which folders it covers and what Syami is doing."""
import io
import sqlite3
import time

from syami.application import workspaces as ws
from syami.application.indexing import index_directory
from syami.application.session.coordinator import SessionCoordinator
from syami.application.status import workspace_progress
from syami.infrastructure.filesystem.known_folders import Location
from syami.interface import onboarding
from syami.interface.console import make_console
from syami.interface.onboarding import create_flow
from tests.integration.test_onboarding import Script
from tests.search_env import BagOfWordsEmbedder


def wait_for(condition, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


def folder_with(path, names):
    path.mkdir(parents=True, exist_ok=True)
    for name in names:
        (path / name).write_text(f"notes about {name}", encoding="utf-8")
    return path


def rows(db, sql):
    connection = sqlite3.connect(db)
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


def quiet_session(tmp_path):
    session = SessionCoordinator(tmp_path / "syami_home" / "syami.db", background=False, store=None, embedder=object())
    session.start()
    return session


# --- the defect: "Ready" before the first scan had found anything -------------------------------------------------

def test_pending_work_is_unknown_until_the_first_look_has_finished(tmp_path):
    session = quiet_session(tmp_path)
    folder = folder_with(tmp_path / "Notes", ["a.txt"])
    session.create_workspace("Notes", [str(folder)])
    assert session.pending_work() is None  # never looked at

    db = tmp_path / "syami_home" / "syami.db"
    scope_id = rows(db, "SELECT id FROM scan_scopes")[0][0]
    connection = sqlite3.connect(db)
    connection.execute("INSERT INTO scan_sessions (scope_id, started_at, status) VALUES (?, ?, 'running')",
                       (scope_id, time.time()))
    connection.commit()
    connection.close()
    assert session.pending_work() is None  # a scan started, found nothing yet: not "nothing waiting"
    assert workspace_progress(session.db_path, ws.active_workspace(session.db_path)).stage == "first_look"

    index_directory(str(folder), session.db_path, None)  # a whole look, to its end
    assert session.pending_work() == 1  # the file it found waits to be read
    assert workspace_progress(session.db_path, ws.active_workspace(session.db_path)).stage == "reading"


# --- one snapshot: a scan that commits while the status is being read ---------------------------------------------

def scan_commits_while_reading(monkeypatch, folder, db_path):
    """The background lane's first look at `folder` commits between the status's count of files and its read of
    the folders (inside `_unread`, which both status readers call in between): the moment the race needs."""
    from syami.application import status as status_module

    original = status_module._unread
    scanned = []

    def unread_then_scan(*args, **kwargs):
        result = original(*args, **kwargs)
        if not scanned:
            scanned.append(True)
            index_directory(str(folder), db_path, None)  # another connection commits the whole look
        return result

    monkeypatch.setattr(status_module, "_unread", unread_then_scan)
    return scanned


def test_pending_work_is_read_from_one_snapshot(tmp_path, monkeypatch):
    session = quiet_session(tmp_path)
    folder = folder_with(tmp_path / "Notes", ["a.txt", "b.txt"])
    session.create_workspace("Notes", [str(folder)])
    scanned = scan_commits_while_reading(monkeypatch, folder, session.db_path)

    # The read began before the scan: not looked at yet. Never "nothing waiting" with the files still to read.
    assert session.pending_work() is None
    assert scanned
    assert session.pending_work() == 2  # the next read sees the whole look


def test_workspace_progress_is_read_from_one_snapshot(tmp_path, monkeypatch):
    session = quiet_session(tmp_path)
    folder = folder_with(tmp_path / "Notes", ["a.txt", "b.txt"])
    session.create_workspace("Notes", [str(folder)])
    scanned = scan_commits_while_reading(monkeypatch, folder, session.db_path)

    progress = workspace_progress(session.db_path, ws.active_workspace(session.db_path))
    assert scanned
    assert (progress.stage, progress.files) == ("not_started", 0)  # never "ready" with no files
    assert progress.folders[0].documents == 0
    progress = workspace_progress(session.db_path, ws.active_workspace(session.db_path))
    assert (progress.stage, progress.files, progress.folders[0].documents) == ("reading", 2, 2)


# --- counts: the active workspace's, each file once ---------------------------------------------------------------

def test_workspace_progress_counts_only_the_workspace_and_each_file_once(tmp_path):
    session = quiet_session(tmp_path)
    notes = folder_with(tmp_path / "Notes", ["a.txt", "b.txt", "c.bin"])
    photos = folder_with(tmp_path / "Photos", ["x.txt", "y.txt"])
    session.create_workspace("Photos", [str(photos)])
    session.create_workspace("Notes", [str(notes)])  # active
    for folder in (notes, photos):
        index_directory(str(folder), session.db_path, None)

    progress = workspace_progress(session.db_path, ws.active_workspace(session.db_path))
    assert progress.files == 3  # Photos' files are not this workspace's
    assert sum(progress.coverage.values()) == progress.files  # every file in exactly one category
    assert progress.coverage["waiting"] + progress.coverage["unsupported"] == 3
    assert [f.path for f in progress.folders] == [str(notes)]
    assert progress.folders[0].documents == progress.files  # the same count /folders shows for the root
    assert progress.stage == "reading"


# --- no indexing before confirmation; only the chosen folder (the real background lane) ----------------------------

def test_nothing_is_scanned_before_the_confirmation_and_only_the_chosen_folder_after(tmp_path, syami_home,
                                                                                     monkeypatch):
    home = tmp_path / "profile"
    documents = folder_with(home / "Documents", ["thesis.txt", "budget.txt"])
    folder_with(home / "Downloads", ["setup.txt"])
    folder_with(home / "Desktop", ["todo.txt"])
    monkeypatch.setattr(onboarding, "user_folder", lambda: str(home))
    monkeypatch.setattr(onboarding, "other_fixed_drives", lambda: [])
    monkeypatch.setattr(onboarding, "common_locations", lambda: [
        Location(name, str(home / name)) for name in ("Documents", "Downloads", "Desktop")])
    shown = io.StringIO()
    console = make_console(file=shown, width=300, color_system=None)

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None,
                                 interval_seconds=3600)
    session.start()  # the lane starts here, before onboarding, exactly as in the REPL
    try:
        lane = session.lane
        assert lane is not None and wait_for(lambda: lane.snapshot().cycles >= 1)  # its first round has run
        assert not session.workspace_summaries()

        # Documents only, then "No, change nothing" at the summary
        assert not create_flow(console, session, Script(choices=["common", "no"], texts=["1", None]).prompts(),
                               first_run=True)
        lane.trigger()
        time.sleep(1.0)
        db = session.db_path
        assert rows(db, "SELECT COUNT(*) FROM workspaces") == [(0,)]
        assert rows(db, "SELECT COUNT(*) FROM scan_scopes") == [(0,)]
        assert rows(db, "SELECT COUNT(*) FROM scan_sessions") == [(0,)]
        assert rows(db, "SELECT COUNT(*) FROM documents") == [(0,)]

        # Documents only, then "Yes, start"
        assert create_flow(console, session, Script(choices=["common", "yes"], texts=["1", None]).prompts(),
                           first_run=True)
        assert wait_for(lambda: session.pending_work() == 0)
        assert [r[0] for r in rows(db, "SELECT display_path FROM scan_scopes")] == [str(documents)]
        paths = [r[0] for r in rows(db, "SELECT display_path FROM documents")]
        assert sorted(p.rsplit("\\", 1)[-1] for p in paths) == ["budget.txt", "thesis.txt"]
        assert all(p.startswith(str(documents)) for p in paths)
        assert workspace_progress(db, ws.active_workspace(db)).stage == "ready"
        assert "Workspace My folders created. Preparing 2 files for search" in shown.getvalue()  # D-129
    finally:
        assert session.shutdown(timeout=15)


# --- the start-up lines -------------------------------------------------------------------------------------------

def start_lines(session):
    from syami.interface.render import render_workspace_start

    buffer = io.StringIO()
    render_workspace_start(make_console(file=buffer, width=300, color_system=None), session.workspace_start(restored=True))
    return buffer.getvalue()


def test_a_restored_workspace_is_named_with_its_folders_counts_and_stage(tmp_path):
    session = quiet_session(tmp_path)
    notes = folder_with(tmp_path / "Notes", ["a.txt", "b.txt"])
    session.create_workspace("College", [str(notes)])

    text = start_lines(session)
    assert "Restored workspace College" in text and str(notes) in text
    assert "Ready" not in text and "ready" not in text.lower().replace("already", "")
    assert "hasn't looked through" in text  # never scanned

    index_directory(str(notes), session.db_path, None)
    text = start_lines(session)
    assert "2 files found" in text and "2 waiting to be read" in text
    assert "ready" not in text.lower().replace("already", "")


def test_a_workspace_without_folders_is_never_ready(tmp_path):
    session = quiet_session(tmp_path)
    from syami.application.session.coordinator import WorkspacesOutcome

    request = session.route("/workspaces new Empty")
    assert request is not None
    created = session.handle(request)
    assert isinstance(created, WorkspacesOutcome) and created.changed == "created"  # a workspace, no folders yet
    assert workspace_progress(session.db_path, ws.active_workspace(session.db_path)).stage == "no_folders"
    text = start_lines(session)
    assert "Restored workspace Empty" in text and "no folders yet" in text and "/folders add" in text
    assert "ready" not in text.lower().replace("already", "")


def test_many_folders_are_summarised_not_listed_in_full(tmp_path):
    session = quiet_session(tmp_path)
    folders = [str(folder_with(tmp_path / f"F{n}", ["a.txt"])) for n in range(7)]
    session.create_workspace("Many", folders)
    text = start_lines(session)
    assert folders[0] in text and folders[4] in text and folders[6] not in text
    assert "and 2 more (/folders lists them)" in text


def test_the_repl_says_restored_for_an_existing_workspace_and_not_for_a_new_one(tmp_path):
    from prompt_toolkit import PromptSession
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from syami.interface.repl import _key_bindings, run_repl

    notes = folder_with(tmp_path / "Notes", ["a.txt"])
    db = tmp_path / "syami_home" / "syami.db"

    def run(prompts):
        buffer = io.StringIO()
        with create_pipe_input() as pipe:
            session = PromptSession(input=pipe, output=DummyOutput(), key_bindings=_key_bindings())
            pipe.send_text("/quit\r")
            coordinator = SessionCoordinator(db, background=False, store=None, embedder=object())
            assert run_repl(make_console(file=buffer, width=300, color_system=None), coordinator, session=session,
                            prompts=prompts) == 0
        return buffer.getvalue()

    first = run(Script(choices=["folders", "done", "yes"], texts=["Notes"], picks=[str(notes)]).prompts())
    assert "Welcome to Syami" in first and "Workspace Notes" in first and "Restored" not in first
    assert str(notes) in first

    second = run(Script().prompts())  # no onboarding question is asked: the Script has no answers to give
    assert "Restored workspace Notes" in second and str(notes) in second
    assert "Which files should I get ready" not in second
