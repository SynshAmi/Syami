"""Named workspaces (D-094): membership kept apart from file records, shared rows for overlapping
roots, removal that never touches files or data another workspace needs, workspace exclusions that
never drop another workspace's files, scoped search, and switching while indexing runs."""
import sqlite3
import time

import pytest

from syami.application import workspaces as ws
from syami.application.exclusion.policy import add_user_exclusion
from syami.application.indexing import index_directory
from syami.application.session.coordinator import (
    FolderAdded,
    FoldersOutcome,
    Message,
    RemoveWorkspacePreview,
    SearchOutcome,
    SessionCoordinator,
    WorkspaceInfo,
    WorkspacesOutcome,
)
from syami.application.session.lane import BackgroundLane
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.database.migrations import MIGRATIONS


class RecordingStore:
    def __init__(self):
        self.deleted = []

    def delete_documents(self, document_ids):
        self.deleted.extend(document_ids)


@pytest.fixture
def home(tmp_path):
    """A user folder: Documents (with College inside), Downloads, Pictures."""
    root = tmp_path / "home"
    for relative in ("Documents/report.txt", "Documents/College/maths.txt", "Downloads/setup_notes.txt",
                     "Pictures/trip.txt"):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(relative, encoding="utf-8")
    return root


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "syami_home" / "syami.db"
    init_db(path)
    return path


def rows(db):
    connection = get_connection(db)
    try:
        return {r["filename"]: dict(r) for r in connection.execute("SELECT * FROM documents WHERE deleted_at IS NULL")}
    finally:
        connection.close()


def scopes(db):
    connection = get_connection(db)
    try:
        return sorted(r["path"] for r in connection.execute("SELECT path FROM scan_scopes WHERE enabled = 1"))
    finally:
        connection.close()


def scan_all(db, store=None):
    for path in scopes(db):
        index_directory(path, db_path=db, vector_store=store)


def in_workspace(db, workspace):
    connection = get_connection(db)
    try:
        predicate = ws.workspace_predicate(connection, workspace)
        return {r["filename"] for r in connection.execute(
            f"SELECT filename FROM documents WHERE deleted_at IS NULL AND ({predicate.sql})", predicate.params)}
    finally:
        connection.close()


def refresh(db, workspace):
    return ws.find_workspace(db, workspace.name)


# --- migration ---------------------------------------------------------------------------------------

def test_existing_folders_become_my_folders_with_rows_and_exclusions_unchanged(tmp_path, home):
    fresh = tmp_path / "v7.db"  # a database from before workspaces (schema version 7)
    connection = sqlite3.connect(fresh)
    for version, migrate in MIGRATIONS:
        if version <= 7:
            migrate(connection)
    connection.execute("PRAGMA user_version = 7")
    connection.execute("INSERT INTO scan_scopes (path, display_path, enabled, created_at) VALUES (?, ?, 1, ?)",
                       (ws.folder_key(str(home / "Documents")), str(home / "Documents"), time.time()))
    connection.execute("INSERT INTO user_exclusions (pattern, match_type, enabled, created_at) VALUES ('*.tmp', 'glob', 1, ?)",
                       (time.time(),))
    connection.execute("INSERT INTO documents (path, filename, extension, size, created_at, modified_at, scope_id, "
                       "content_hash) VALUES ('x', 'kept.txt', '.txt', 1, 0, 0, 1, 'abc')")
    connection.commit()
    connection.close()

    init_db(fresh)

    migrated = ws.list_workspaces(fresh)
    assert [w.name for w in migrated] == ["My folders"]
    assert [r.path for r in migrated[0].roots] == [str(home / "Documents")]
    assert ws.active_workspace(fresh) == migrated[0]
    connection = get_connection(fresh)
    try:
        kept = connection.execute("SELECT id, content_hash FROM documents").fetchone()
        exclusion = connection.execute("SELECT pattern, workspace_id FROM user_exclusions").fetchone()
    finally:
        connection.close()
    assert tuple(kept) == (1, "abc")  # rows untouched, nothing re-indexed
    assert tuple(exclusion) == ("*.tmp", None)  # existing exclusions are global


# --- shared rows and scanned folders -------------------------------------------------------------

def test_overlapping_workspaces_share_one_row_per_file(db, home):
    full = ws.create_workspace(db, "My user files", [str(home)])
    docs = ws.create_workspace(db, "Docs", [str(home / "Documents")])
    ws.sync_scan_scopes(db, None)
    assert scopes(db) == [ws.folder_key(str(home))]  # one scan covers both
    scan_all(db)

    assert set(rows(db)) == {"report.txt", "maths.txt", "setup_notes.txt", "trip.txt"}  # each file once
    assert in_workspace(db, docs) == {"report.txt", "maths.txt"}
    assert in_workspace(db, full) == set(rows(db))


def test_removing_a_workspace_keeps_files_and_data_other_workspaces_need(db, home):
    full = ws.create_workspace(db, "My user files", [str(home)])
    ws.create_workspace(db, "Docs", [str(home / "Documents")])
    ws.sync_scan_scopes(db, None)
    scan_all(db)
    before = rows(db)
    store = RecordingStore()

    ws.remove_workspace(db, full)
    changes = ws.sync_scan_scopes(db, store)

    after = rows(db)
    assert set(after) == {"report.txt", "maths.txt"}
    assert {name: row["id"] for name, row in after.items()} == {n: before[n]["id"] for n in after}  # same rows
    assert after["report.txt"]["content_hash"] == before["report.txt"]["content_hash"]
    assert sorted(store.deleted) == sorted(before[n]["id"] for n in ("setup_notes.txt", "trip.txt"))
    assert changes.documents_removed == 2
    assert scopes(db) == [ws.folder_key(str(home / "Documents"))]
    assert (home / "Downloads" / "setup_notes.txt").exists() and (home / "Pictures" / "trip.txt").exists()


def test_a_containing_root_folds_existing_scans_in_without_reindexing(db, home):
    ws.create_workspace(db, "Docs", [str(home / "Documents")])
    ws.sync_scan_scopes(db, None)
    scan_all(db)
    before = rows(db)

    ws.create_workspace(db, "My user files", [str(home)])
    changes = ws.sync_scan_scopes(db, None)
    assert (changes.added, changes.merged) == (1, 1)
    report = index_directory(str(home), db_path=db)

    after = rows(db)
    assert report.unchanged == 2 and report.new == 2  # Documents' files were not re-read
    assert after["report.txt"]["id"] == before["report.txt"]["id"]
    assert after["report.txt"]["processing_status"] == before["report.txt"]["processing_status"]


def test_removing_a_folder_from_one_workspace_keeps_it_for_another(db, home):
    docs = ws.create_workspace(db, "Docs", [str(home / "Documents")])
    college = ws.create_workspace(db, "College", [str(home / "Documents" / "College")])
    ws.sync_scan_scopes(db, None)
    scan_all(db)

    ws.remove_root(db, docs, "1")
    ws.sync_scan_scopes(db, RecordingStore())

    assert set(rows(db)) == {"maths.txt"}
    assert in_workspace(db, refresh(db, college)) == {"maths.txt"}


# --- exclusions --------------------------------------------------------------------------------------

def test_a_workspace_exclusion_never_drops_files_another_workspace_needs(db, home):
    full = ws.create_workspace(db, "My user files", [str(home)])
    docs = ws.create_workspace(db, "Docs", [str(home / "Documents")])
    ws.sync_scan_scopes(db, None)
    add_user_exclusion(db, str(home / "Documents"), workspace_id=full.id)  # hidden from "My user files" only
    scan_all(db)

    assert {"report.txt", "maths.txt"} <= set(rows(db))  # Docs still covers them: indexed
    assert in_workspace(db, full) == {"setup_notes.txt", "trip.txt"}
    assert in_workspace(db, docs) == {"report.txt", "maths.txt"}

    ws.remove_workspace(db, docs)  # now every workspace covering Documents excludes it
    ws.sync_scan_scopes(db, RecordingStore())
    scan_all(db, RecordingStore())
    assert set(rows(db)) == {"setup_notes.txt", "trip.txt"}  # the exclusion change reconciled the index


def test_a_folder_holding_a_deeper_workspace_root_is_still_walked(db, home):
    full = ws.create_workspace(db, "My user files", [str(home)])
    ws.create_workspace(db, "College", [str(home / "Documents" / "College")])
    ws.sync_scan_scopes(db, None)
    add_user_exclusion(db, str(home / "Documents"), workspace_id=full.id)
    scan_all(db)

    assert "maths.txt" in rows(db)  # College's file, under the folder "My user files" excludes
    assert "report.txt" not in rows(db)  # excluded by the only workspace covering it


def test_global_exclusions_apply_to_every_workspace(db, home):
    (home / "Documents" / "scratch.tmp").write_text("x", encoding="utf-8")
    ws.create_workspace(db, "Docs", [str(home / "Documents")])
    ws.sync_scan_scopes(db, None)
    add_user_exclusion(db, "*.tmp")
    scan_all(db)
    assert "scratch.tmp" not in rows(db)


# --- the session: commands and scoped search ---------------------------------------------------------

@pytest.fixture
def session(db, home):
    s = SessionCoordinator(db, background=False, store=None, embedder=object())
    s.start()
    return s


def turn(session, text):
    return session.handle(session.route(text))


def names(outcome):
    return {r.document.filename for r in outcome.result_set.items if r.document is not None}


def test_folders_and_workspaces_through_the_session(session, db, home):
    added = turn(session, f"/folders add {home / 'Documents'}")
    assert isinstance(added, FolderAdded) and added.workspace == "My folders"
    assert turn(session, f"/folders add {home / 'Documents' / 'College'}").code == "folder_error"  # covered
    created = turn(session, "/workspaces new College")
    assert isinstance(created, WorkspacesOutcome) and created.changed == "created"
    turn(session, f"/folders add {home / 'Documents' / 'College'}")  # fine in another workspace
    assert scopes(db) == [ws.folder_key(str(home / "Documents"))]  # still one scanned folder
    scan_all(db)

    listed = turn(session, "/workspaces")
    assert [(s.workspace.name, s.active, s.documents) for s in listed.workspaces] == [
        ("My folders", False, 2), ("College", True, 1)]
    info = turn(session, "/workspaces info My folders")
    assert isinstance(info, WorkspaceInfo) and len(info.folders) == 1
    assert turn(session, "/workspaces use nowhere").code == "workspace_error"
    assert turn(session, "/workspaces new all").code == "workspace_error"  # reserved
    assert isinstance(turn(session, "/folders"), FoldersOutcome)


def test_search_is_scoped_to_the_active_workspace_unless_asked(session, db, home):
    turn(session, f"/folders add {home}")
    turn(session, "/workspaces new College")
    turn(session, f"/folders add {home / 'Documents' / 'College'}")
    scan_all(db)

    scoped = turn(session, "txt files")
    assert isinstance(scoped, SearchOutcome) and scoped.result_set.workspace == "College"
    assert names(scoped) == {"maths.txt"}

    everywhere = turn(session, "/search all txt files")
    assert everywhere.result_set.everywhere
    assert names(everywhere) == {
        "report.txt", "maths.txt", "setup_notes.txt", "trip.txt"}
    plain = turn(session, "txt files in all workspaces")
    assert plain.result_set.everywhere and len(plain.result_set.items) == 4

    missing = turn(session, "setup_notes.txt")  # only in "My folders"
    assert not missing.result_set.items and missing.offer_all  # offered, never run


def test_removing_a_workspace_asks_first_and_keeps_shared_data(session, db, home):
    turn(session, f"/folders add {home}")
    turn(session, "/workspaces new Docs")
    turn(session, f"/folders add {home / 'Documents'}")
    scan_all(db)

    preview = turn(session, "/workspaces remove My folders")
    assert isinstance(preview, RemoveWorkspacePreview) and preview.documents == 4
    assert set(rows(db)) == {"report.txt", "maths.txt", "setup_notes.txt", "trip.txt"}  # nothing yet
    done = turn(session, "yes")
    assert isinstance(done, WorkspacesOutcome) and done.changed == "removed"
    assert set(rows(db)) == {"report.txt", "maths.txt"}
    assert [w.name for w in ws.list_workspaces(db)] == ["Docs"]
    assert turn(session, "/workspaces remove Docs").workspace.name == "Docs"
    assert isinstance(turn(session, "no"), Message)  # declined: kept
    assert [w.name for w in ws.list_workspaces(db)] == ["Docs"]


def test_exclusions_can_be_limited_to_the_active_workspace_and_explained(session, db, home):
    turn(session, f"/folders add {home}")
    added = turn(session, f"/exclusions add -w {home / 'Pictures'}")
    assert added.changed["workspace"] == "My folders"
    why = turn(session, f"/exclusions why {home / 'Pictures' / 'trip.txt'}")
    assert why.code == "exclusion_why" and why.data["rule"] == added.changed["id"]
    assert why.data["pattern"] == str(home / "Pictures")  # the folder the rule names
    assert turn(session, f"/exclusions why {home / 'Documents'}").code == "exclusion_why_none"
    secret = turn(session, f"/exclusions why {home / '.env'}")
    assert secret.data["rule"] == "secret_files" and secret.data["tier"] == "mandatory"


def test_tool_made_folders_are_adopted_into_my_folders(db, home):
    index_directory(str(home / "Documents"), db_path=db)  # e.g. the evaluation runner
    session = SessionCoordinator(db, background=False, store=None, embedder=object())
    session.start()
    assert [w.name for w in ws.list_workspaces(db)] == ["My folders"]
    assert len(turn(session, "txt files").result_set.items) == 2


# --- switching while indexing ---------------------------------------------------------------------

def test_switching_workspace_never_interrupts_background_indexing(db, home, monkeypatch):
    from syami.application import indexing

    for number in range(200):
        (home / "Downloads" / f"bulk_{number:03}.txt").write_text(str(number), encoding="utf-8")
    full = ws.create_workspace(db, "My user files", [str(home)])
    docs = ws.create_workspace(db, "Docs", [str(home / "Documents")])
    ws.sync_scan_scopes(db, None)
    real = indexing._record_seen_file

    def slow(*args, **kwargs):
        time.sleep(0.003)
        return real(*args, **kwargs)

    monkeypatch.setattr(indexing, "_record_seen_file", slow)
    cycles = []

    def cycle(checkpoint):
        cycles.append(1)
        return {"report": index_directory(scopes(db)[0], db_path=db, checkpoint=checkpoint, batch_entries=10)}

    lane = BackgroundLane(lambda: cycle, interval_seconds=3600, poll_seconds=0.01)
    lane.start()
    try:
        deadline = time.monotonic() + 10
        while len(rows(db)) < 20 and time.monotonic() < deadline:
            time.sleep(0.01)
        for target in (docs, full, docs):  # switching mid-scan, searching each time
            ws.set_active(db, target)
            assert ws.active_workspace(db) == target
            in_workspace(db, target)
        while lane.snapshot().cycles < 1 and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        lane.stop()
    assert cycles == [1]  # one scan, never restarted
    assert len(rows(db)) == 204  # and it finished
    assert in_workspace(db, docs) == {"report.txt", "maths.txt"}
