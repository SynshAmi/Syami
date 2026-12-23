# pyrefly: ignore-errors
"""An exclusion takes effect when it is saved, on every path that shows, reads or cleans up files, and never
drops what another workspace needs. The reference for "correct" is a full rescan under the same rules: the index
right after a change must already show what the next complete scan would leave."""
import hashlib
import io
import itertools
import os
import sqlite3
import time

import pytest

from syami.application import workspaces as ws
from syami.application.exclusion import policy as exclusion_policy
from syami.application.exclusion.policy import (
    add_user_exclusion, apply_recorded_rules, remove_user_exclusion, set_default_rule_enabled)
from syami.application.indexing import index_directory
from syami.application.reconciliation import reconcile
from syami.application.session.coordinator import Message, SearchOutcome, SessionCoordinator
from syami.infrastructure.database.db import get_connection, init_db
from syami.interface.console import make_console
from syami.interface.render import render
from tests.integration.test_visual_search import FakeEncoder
from tests.search_env import BagOfWordsEmbedder, SearchEnv


def turn(session, text):
    return session.handle(session.route(text))


def shown(outcome) -> str:
    out = io.StringIO()
    render(make_console(file=out, width=110), outcome)
    return " ".join(out.getvalue().split())


def names(outcome):
    assert isinstance(outcome, SearchOutcome), outcome
    return sorted(r.document.filename for r in outcome.result_set.items)


def notes(outcome):
    """The text files found (ranked searches may add weaker matches of other types)."""
    return [name for name in names(outcome) if name.endswith(".txt")]


def digest(folder):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


def live(db):
    with sqlite3.connect(db) as connection:
        return {os.path.basename(row[0]) for row in connection.execute("SELECT path FROM documents WHERE deleted_at IS NULL")}


def included(db, name):
    workspace = ws.find_workspace(db, name)
    ids = ws.workspace_document_ids(db, workspace)
    with sqlite3.connect(db) as connection:
        return {os.path.basename(path) for i, path in connection.execute("SELECT id, path FROM documents") if i in ids}


# --- every view, through the session ----------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    env.write("Keep/beach_keep.jpg", b"jpeg 1")
    env.write("Keep/plan.txt", "kalman filter notes")
    env.write("Private/beach_private.jpg", b"jpeg 2")
    env.write("Private/diary.txt", "kalman filter notes")  # the same bytes as plan.txt: a duplicate
    env.index()
    return env


@pytest.fixture
def session(env):
    s = SessionCoordinator(env.db, embedder=env.embedder, background=False, vision=FakeEncoder())
    s.start()  # adopts the folder as the workspace "My folders"
    yield s
    s.shutdown()


@pytest.mark.parametrize("scope", ["", "-w "])
def test_an_exclusion_leaves_every_view_at_once_and_touches_no_file(env, session, scope):
    before = digest(env.root)
    assert notes(turn(session, "kalman")) == ["diary.txt", "plan.txt"]
    assert names(turn(session, "photos of a beach")) == ["beach_keep.jpg", "beach_private.jpg"]

    outcome = turn(session, f"/exclusions add {scope}{env.root / 'Private'}")
    assert "no longer searched" in shown(outcome) and "next scan" not in shown(outcome)

    # No scan, no background cycle has run.
    assert notes(turn(session, "kalman")) == ["plan.txt"]
    assert not [n for n in names(turn(session, "/search all kalman")) if "private" in n or "diary" in n]
    assert names(turn(session, "photos of a beach")) == ["beach_keep.jpg"]
    assert "Private" not in shown(turn(session, "/list txt files"))
    assert not turn(session, "find duplicates").report.groups
    assert turn(session, "/folders").folders[0].documents == 2
    assert turn(session, "/workspaces").workspaces[0].documents == 2
    assert dict(turn(session, "/workspaces info").extensions) == {".jpg": 1, ".txt": 1}
    assert digest(env.root) == before


def test_excluded_folders_stay_visible_and_marked(env, session):
    env.write("Keep/secret.txt", "one file")
    turn(session, f"/exclusions add -w {env.root / 'Private'}")
    turn(session, f"/exclusions add -w {env.root / 'Keep' / 'secret.txt'}")
    tree = turn(session, "/folders tree")
    assert {os.path.basename(e.path): (e.left_out, e.files, e.files_left_out) for e in tree.folders if e.depth} == {
        "Keep": (False, 3, 1), "Private": (True, 2, 0)}
    text = shown(tree)
    assert "Private 2 files · left out by an exclusion" in text and "Keep 3 files · 1 left out" in text
    assert "Private (left out)" in shown(turn(session, "/workspaces info"))
    contents = turn(session, "/contents Private")
    assert contents.code == "folder_left_out" and "leaves it out" in shown(contents)


def test_earlier_results_no_longer_show_or_act_on_a_file_left_out(env, session):
    result = turn(session, "kalman").result_set
    found = [r.document.filename for r in result.items]
    number, other = found.index("diary.txt") + 1, found.index("plan.txt") + 1
    turn(session, f"/exclusions add -w {env.root / 'Private'}")
    for request in (f"details {number}", f"/open {number}", f"/explorer {number}", f"move {number} to {env.root}", None):
        outcome = turn(session, request) if request else session._reference(("passage", str(number), "kalman"))
        assert isinstance(outcome, Message) and outcome.code == "results_left_out", (request, outcome)
        assert "diary" not in shown(outcome)
    assert "diary" not in shown(session._evidence())
    assert not isinstance(turn(session, f"details {other}"), Message)
    assert (env.root / "Private" / "diary.txt").exists()


def test_why_names_a_workspace_only_rule_that_another_workspace_does_not_share(env, session):
    ws.create_workspace(env.db, "Second", [str(env.root / "Private")])
    turn(session, f"/exclusions add -w {env.root / 'Private'}")
    assert turn(session, f"/exclusions why {env.root / 'Private' / 'diary.txt'}").code == "exclusion_why"


# --- shared workspaces --------------------------------------------------------------------------------------------

@pytest.fixture
def shared(tmp_path, syami_home):
    db, root = syami_home / "syami.db", tmp_path / "Home"
    for path in ("Docs/a.txt", "Docs/Deep/b.txt", "Docs/cache.old/c.txt", "Docs/x.old", "Other/d.txt", "e.txt"):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(path)
    init_db(db)
    return db, root


def scan(db):
    for folder in ws_scopes(db):
        index_directory(folder, db_path=db)


def ws_scopes(db):
    with sqlite3.connect(db) as connection:
        return [row[0] for row in connection.execute("SELECT path FROM scan_scopes WHERE enabled = 1")]


def test_only_the_last_workspace_leaving_a_file_out_removes_it(shared):
    db, root = shared
    one = ws.create_workspace(db, "One", [str(root)])
    two = ws.create_workspace(db, "Two", [str(root / "Docs")])
    ws.sync_scan_scopes(db, None)
    scan(db)
    add_user_exclusion(db, str(root / "Docs"), one.id)
    assert included(db, "One") == {"d.txt", "e.txt"}
    assert included(db, "Two") == {"a.txt", "b.txt", "c.txt", "x.old"} <= live(db)  # kept: Two needs them
    add_user_exclusion(db, str(root / "Docs" / "Deep"), two.id)
    assert "b.txt" not in live(db) and "a.txt" in live(db)
    ws.remove_workspace(db, two)
    assert live(db) == {"d.txt", "e.txt"}  # hidden with the workspace, not at some later scan


def test_removing_a_folder_from_the_only_workspace_that_included_it_hides_its_files(shared):
    db, root = shared
    one = ws.create_workspace(db, "One", [str(root)])
    two = ws.create_workspace(db, "Two", [str(root / "Docs")])
    ws.sync_scan_scopes(db, None)
    scan(db)
    add_user_exclusion(db, str(root / "Docs"), one.id)
    ws.remove_root(db, ws.find_workspace(db, two.name), "1")
    assert live(db) == {"d.txt", "e.txt"}


RULES = ("Docs", "Docs/Deep", "Docs/a.txt", "*.old", "b*", "*.txt")


@pytest.mark.parametrize("first,second", list(itertools.combinations(RULES, 2)))
@pytest.mark.parametrize("where", ["all+one", "one+two"])
def test_the_index_right_after_a_rule_is_what_a_full_rescan_leaves(shared, first, second, where):
    db, root = shared
    one = ws.create_workspace(db, "One", [str(root)])
    two = ws.create_workspace(db, "Two", [str(root / "Docs")])
    ws.sync_scan_scopes(db, None)
    scan(db)
    for rule, workspace_id in zip((first, second), (None, one.id) if where == "all+one" else (one.id, two.id)):
        add_user_exclusion(db, rule if "*" in rule else str(root / rule), workspace_id)
    at_once = live(db), included(db, "One"), included(db, "Two")
    scan(db)
    assert (live(db), included(db, "One"), included(db, "Two")) == at_once
    assert at_once[0] == at_once[1] | at_once[2]  # indexed exactly when some workspace includes it


# --- crashes, restarts, older data -----------------------------------------------------------------------------------

def test_a_rule_and_its_effect_are_saved_together_or_not_at_all(shared, monkeypatch):
    db, root = shared
    ws.create_workspace(db, "One", [str(root)])
    ws.sync_scan_scopes(db, None)
    scan(db)
    everything = live(db)

    def crash(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(exclusion_policy, "hide_excluded", crash)
    with pytest.raises(KeyboardInterrupt):
        add_user_exclusion(db, "*.txt")
    assert live(db) == everything
    assert not [r for r in exclusion_policy.exclusion_rules(db) if r["source"] == "user"]


def test_rules_saved_by_an_earlier_version_are_applied_once(shared):
    db, root = shared
    ws.create_workspace(db, "One", [str(root)])
    ws.sync_scan_scopes(db, None)
    scan(db)
    with sqlite3.connect(db) as connection:  # what v1.0.0 stored: the rule, its effect left to a later scan
        connection.execute("INSERT INTO user_exclusions (pattern, match_type, enabled, created_at) "
                           "VALUES (?, 'directory', 1, 0)", (str(root / "Docs"),))
    assert "a.txt" in live(db)
    assert apply_recorded_rules(db, page=2) == 4
    assert live(db) == {"d.txt", "e.txt"}
    assert apply_recorded_rules(db) == 0


def test_a_removed_rule_brings_the_files_back_and_a_default_rule_applies_at_once(shared):
    db, root = shared
    (root / "node_modules").mkdir()
    (root / "node_modules" / "lib.txt").write_text("x")
    set_default_rule_enabled(db, "javascript_dependencies", False)
    ws.create_workspace(db, "One", [str(root)])
    ws.sync_scan_scopes(db, None)
    scan(db)
    assert "lib.txt" in live(db)
    set_default_rule_enabled(db, "javascript_dependencies", True)
    assert "lib.txt" not in live(db) and "a.txt" in live(db)
    rule = add_user_exclusion(db, str(root / "Docs"))
    remove_user_exclusion(db, rule["id"])
    scan(db)
    assert {"a.txt", "b.txt"} <= live(db)


def test_index_data_of_files_left_out_is_deleted_and_only_theirs(env):
    from syami.application.index_registry import active_store

    ws.adopt_unowned_folders(env.db)
    add_user_exclusion(env.db, str(env.root / "Private"))
    store = active_store(env.db)
    assert len(store.version_summary()) == 4  # deleted by the reconciler, not under a running search
    reconcile(db_path=env.db, vector_store=store, embedder=env.embedder)
    assert len(store.version_summary()) == 2
    with sqlite3.connect(env.db) as connection:
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 2


# --- a rule added while files are being found or read -------------------------------------------------------------------

@pytest.mark.parametrize("rule", ["Docs", "*.old", "Docs/Deep"])
@pytest.mark.parametrize("at", [1, 2, 3, 4, 5])
def test_a_scan_never_brings_back_what_another_window_left_out(shared, monkeypatch, rule, at):
    """Another process saves a rule between two commits of this scan (after the scan read its rules)."""
    from syami.application import indexing

    db, root = shared
    ws.create_workspace(db, "One", [str(root)])
    ws.sync_scan_scopes(db, None)
    if at % 2:  # over files already indexed, and as a first scan
        scan(db)
    commits = itertools.count(1)

    def between_commits(name):
        if name == indexing.test_barrier.SCAN_COMMITTED and next(commits) == at:
            add_user_exclusion(db, rule if "*" in rule else str(root / rule))

    monkeypatch.setattr(indexing.test_barrier, "barrier", between_commits)
    index_directory(ws_scopes(db)[0], db_path=db, batch_entries=1)
    left = live(db)
    monkeypatch.undo()
    scan(db)
    assert left <= live(db)  # nothing the rule leaves out is indexed, even for a moment after the scan
    assert next(commits) > at


class CountingEmbedder(BagOfWordsEmbedder):
    def __init__(self, delay=0.05):
        super().__init__()
        self.read, self.delay = [], delay

    def embed_chunks(self, texts):
        self.read += [t for t in texts if "secret" in t]
        time.sleep(self.delay)
        return super().embed_chunks(texts)


def wait_for(condition, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture
def many(tmp_path):
    root = tmp_path / "W"
    (root / "Private").mkdir(parents=True)
    for i in range(60):
        (root / "Private" / f"p{i:02}.txt").write_text(f"secret number {i}")
    (root / "Private" / "keep").mkdir()
    (root / "ok.txt").write_text("ordinary words")
    return root


@pytest.mark.parametrize("window", ["same", "second"])
def test_files_left_out_during_indexing_are_not_read(many, syami_home, window):
    embedder = CountingEmbedder()
    owner = SessionCoordinator(syami_home / "syami.db", embedder=embedder, owner_retry_seconds=0.5)
    owner.start()
    other = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), owner_retry_seconds=0.5)
    try:
        owner.create_workspace("One", [str(many)])
        assert wait_for(lambda: len(embedder.read) >= 5)
        window_used = owner
        if window == "second":
            other.start()
            assert other.observing
            window_used = other
        turn(window_used, f"/exclusions add {many / 'Private'}")
        at_change = len(embedder.read)
        cycles = owner.lane.snapshot().cycles
        assert wait_for(lambda: owner.lane.snapshot().cycles > cycles and not owner.lane.busy)
        assert len(embedder.read) <= at_change + 1  # at most the file being read when the rule was saved
        assert live(syami_home / "syami.db") == {"ok.txt"}
    finally:
        other.shutdown(15)
        owner.shutdown(15)


def test_files_left_out_just_before_closing_are_not_read_after_a_restart(many, syami_home):
    embedder = CountingEmbedder()
    first = SessionCoordinator(syami_home / "syami.db", embedder=embedder)
    first.start()
    first.create_workspace("One", [str(many)])
    assert wait_for(lambda: len(embedder.read) >= 5)
    turn(first, f"/exclusions add {many / 'Private'}")
    assert first.shutdown(15)
    read = len(embedder.read)
    second = SessionCoordinator(syami_home / "syami.db", embedder=embedder)
    second.start()
    try:
        assert wait_for(lambda: second.lane.snapshot().cycles >= 1)
        assert len(embedder.read) == read
        assert live(syami_home / "syami.db") == {"ok.txt"}
    finally:
        second.shutdown(15)


def test_an_image_left_out_while_it_is_encoded_gets_no_vector(env):
    from syami.application.images import encode_pending

    ws.adopt_unowned_folders(env.db)

    class ExcludesMeanwhile(FakeEncoder):
        def encode_images(self, paths):
            add_user_exclusion(env.db, str(env.root / "Private"))
            return super().encode_images(paths)

    encode_pending(env.db, ExcludesMeanwhile())
    connection = get_connection(env.db)
    try:
        assert connection.execute("SELECT COUNT(*) FROM image_vectors").fetchone()[0] == 1
    finally:
        connection.close()
