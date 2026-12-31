"""The desktop's session service without a window: which files a message acts on, previews tied to their own approval,
and the lists behind the tabs. Real SQLite, LanceDB and task engine on temporary files; the Recycle Bin double and a
fake launcher."""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
import time

import pytest

from syami.application.session.coordinator import SessionCoordinator
from syami.application.tasks.service import TaskService
from syami.infrastructure.database.db import get_connection
from syami.interface.desktop import service, settings
from syami.interface.desktop.service import DesktopError, DesktopSession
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
    for i in range(4):
        env.write(f"Notes/kalman_{i}.txt", f"kalman filter notes part {i} prediction update")
    env.write("Notes/summary.md", "kalman filter notes summary")
    env.write("Archive/raft.txt", "raft consensus elects a leader")
    env.write("Archive/paxos.md", "paxos consensus quorum")
    env.write("Tools/invoice.pdf.exe", b"MZ disguised")
    env.write("Tools/tool.py", "print('kalman')")
    env.index()
    return env


@pytest.fixture
def coordinator(env, tmp_path):
    c = SessionCoordinator(env.db, embedder=env.embedder, background=False,
                           tasks=TaskService(env.db, make_env(tmp_path)), launcher=FakeLauncher())
    yield c
    c.shutdown()


@pytest.fixture
def desktop(coordinator):
    d = DesktopSession(coordinator)
    d.start()
    return d


def names(view):
    return sorted(r["name"] for r in view["rows"])


def ids(view, *wanted):
    return [r["id"] for r in view["rows"] if not wanted or r["name"] in wanted]


def ask(desktop, text, *views, active=None, **kw):
    return desktop.ask(text, active=(active or (views[-1]["id"] if views else None)), lists=[v["id"] for v in views], **kw)


def sources(reply):
    return sorted(os.path.basename(o["from"]) for o in reply["open"]["operations"] if o["from"])


# --- overview and lists ------------------------------------------------------------------------------------

def test_groups_are_complete_and_add_up_to_the_workspace(desktop):
    active = desktop.overview()["active"]
    assert {g["key"]: g["files"] for g in active["groups"]} == {"text": 5, "markdown": 2, "code": 1, "other": 1}
    assert sum(g["files"] for g in active["groups"]) == active["files"] == 9
    assert names(desktop.group("markdown")) == ["paxos.md", "summary.md"]


def test_the_files_ready_to_search_are_counted_over_every_workspace(desktop, coordinator, env):
    first = coordinator.active_workspace()
    everything = desktop.overview()["ready"]
    assert everything == desktop.overview()["active"]["files"] == 9
    desktop.create_workspace("Notes only", [str(env.root / "Notes")])  # files of the first one too
    inside = desktop.overview()
    assert 0 < inside["active"]["files"] < 9 and inside["ready"] == desktop.status()["all_ready"] == 9  # each file once
    with sqlite3.connect(env.db) as db:
        one, two = [row[0] for row in db.execute("SELECT id FROM documents WHERE filename IN ('paxos.md', 'raft.txt')")]
        db.execute("UPDATE documents SET processing_status = 'failed', content_state = NULL WHERE id = ?", (one,))
        db.execute("UPDATE documents SET processing_status = 'pending', content_state = NULL WHERE id = ?", (two,))
    assert desktop.overview()["ready"] == desktop.status()["all_ready"] == 7  # not the unreadable, nor the waiting
    desktop.use_workspace(first.id)
    active = desktop.overview()["active"]
    assert (active["files"], active["unread"], active["waiting"]) == (9, 1, 1)


def test_reopening_a_group_or_a_search_uses_its_tab(desktop):
    assert desktop.group("text")["id"] == desktop.group("text")["id"]
    first = desktop.search("kalman  filter")
    assert desktop.search("Kalman filter")["id"] == first["id"]
    assert desktop.search("raft consensus")["id"] != first["id"]


def test_the_search_field_never_runs_an_instruction(desktop, env):
    assert desktop.search("move all text files to Archive")["kind"] in ("search", "list")
    assert (env.root / "Notes/kalman_0.txt").exists()
    assert desktop.coordinator.pending_confirmation() is None


def test_an_exclusion_hides_its_files_from_an_open_tab_at_once(desktop, env):
    view = desktop.group("markdown")
    desktop.exclude(str(env.root / "Archive"))
    assert names(desktop.show(view["id"])) == ["summary.md"]
    with pytest.raises(DesktopError):
        desktop.attach(view["id"], ids(view))


# --- which files -------------------------------------------------------------------------------------------

def test_attached_files_are_the_only_ones_a_change_acts_on(desktop, env):
    text, other = desktop.group("text"), desktop.group("markdown")
    made = desktop.attach(text["id"], ids(text, "kalman_1.txt", "raft.txt"))
    reply = ask(desktop, f'move these to "{env.root / "New"}"', text, other, attached=[made["id"]])
    assert sources(reply) == ["kalman_1.txt", "raft.txt"]
    assert reply["used"]["count"] == 2 and reply["open"]["using"][0]["count"] == 2


def test_several_attachments_become_one_set_without_repeats(desktop, env):
    text, found = desktop.group("text"), desktop.group("markdown")
    a = desktop.attach(text["id"], ids(text, "kalman_1.txt", "raft.txt"))
    b = desktop.attach(text["id"], ids(text, "raft.txt", "kalman_2.txt"))
    c = desktop.attach(found["id"], ids(found, "paxos.md"))
    reply = ask(desktop, f'copy these to "{env.root / "New"}"', text, attached=[a["id"], b["id"], c["id"]])
    assert sources(reply) == ["kalman_1.txt", "kalman_2.txt", "paxos.md", "raft.txt"]


def test_an_attachment_stays_fixed_when_its_tab_changes_or_closes(desktop, env):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text), whole=True)
    env.write("Notes/later.txt", "a later note")
    env.index()
    assert "later.txt" in names(desktop.group("text"))
    desktop.close_view(text["id"])
    reply = ask(desktop, f'move these to "{env.root / "New"}"', attached=[made["id"]])
    assert "later.txt" not in sources(reply) and len(sources(reply)) == 5


def test_a_missing_attached_file_stops_the_message(desktop, env):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt", "kalman_0.txt"))
    os.remove(env.root / "Archive/raft.txt")
    env.index()
    with pytest.raises(DesktopError):
        ask(desktop, f'move these to "{env.root / "New"}"', attached=[made["id"]])
    assert (env.root / "Notes/kalman_0.txt").exists()


def test_a_change_with_several_lists_open_asks_which(desktop, env):
    text, other = desktop.group("text"), desktop.group("markdown")
    reply = ask(desktop, f'move these to "{env.root / "New"}"', text, other)
    assert "open" not in reply
    assert [o["label"] for o in reply["which"]["options"]] == ["Markdown", "Text"]  # the one on screen first
    chosen = desktop.choose(reply["which"]["id"], reply["which"]["options"][1]["id"])
    assert len(sources(chosen)) == 5
    with pytest.raises(DesktopError):  # answered once
        desktop.choose(reply["which"]["id"], reply["which"]["options"][0]["id"])


@pytest.mark.parametrize("words", ["move these to {}", "move all of them to {}", "copy it to {}", "move 1-2 to {}",
                                   "delete these", "rename these with prefix old_", "move these", "sort these by date"])
def test_no_wording_changes_files_nobody_pointed_at(desktop, env, words):
    text, other = desktop.group("text"), desktop.group("markdown")
    reply = ask(desktop, words.format(f'"{env.root / "New"}"'), text, other)
    assert "open" not in reply and "which" in reply


def test_one_open_complete_list_is_what_these_means(desktop, env):
    text = desktop.group("text")
    assert len(sources(ask(desktop, f'move these to "{env.root / "New"}"', text))) == 5


def test_numbered_results_of_the_one_open_search_are_used(desktop, env):
    found = desktop.search("kalman filter")
    assert len(sources(ask(desktop, f'move 1-2 to "{env.root / "New"}"', found))) == 2


def test_attached_files_do_not_widen_to_files_the_words_describe(desktop, env):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    reply = ask(desktop, f'move all markdown files to "{env.root / "New"}"', text, attached=[made["id"]])
    assert reply["error"] and "open" not in reply


def test_a_described_change_uses_every_file_described(desktop, env):
    text = desktop.group("text")
    reply = ask(desktop, f'move all markdown files to "{env.root / "New"}"', text)
    assert sources(reply) == ["paxos.md", "summary.md"]


def test_a_described_change_is_not_narrowed_to_a_list_made_earlier(desktop, env):
    """A list of such files made in the chat is not what the words mean once it is off screen."""
    found = desktop.search("kalman filter")
    ask(desktop, "all markdown files in Notes")
    reply = ask(desktop, f'move all markdown files to "{env.root / "New"}"', found)
    assert sources(reply) == ["paxos.md", "summary.md"]
    assert desktop.coordinator.last_handle_number >= 3 and len(desktop.coordinator._result_sets) >= 3  # none is lost


def test_a_described_change_uses_the_one_list_open_when_it_is_exactly_that(desktop, env):
    listed = desktop.group("markdown")
    assert sources(ask(desktop, f'move all markdown files to "{env.root / "New"}"', listed)) == ["paxos.md", "summary.md"]


def test_a_ranked_search_is_never_taken_as_all_of_them(desktop, env):
    found = desktop.search("kalman filter")
    reply = ask(desktop, f'move these to "{env.root / "New"}"', found)
    assert "which" in reply and "open" not in reply


def test_a_list_from_another_tab_is_used_only_when_named(desktop, env):
    text, other = desktop.group("text"), desktop.group("markdown")
    reply = ask(desktop, f'move {text["handle"]}.1 to "{env.root / "New"}"', text, other)
    assert len(sources(reply)) == 1


def test_selected_files_are_used_and_only_them(desktop, env):
    text, other = desktop.group("text"), desktop.group("markdown")
    reply = ask(desktop, f'copy these to "{env.root / "New"}"', other, text, selected=ids(text, "raft.txt"))
    assert sources(reply) == ["raft.txt"] and reply["used"]["how"] == "selected"


def test_a_missing_part_is_asked_and_the_answer_keeps_the_files(desktop, env):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    asked = ask(desktop, "move these", text, attached=[made["id"]])
    assert "open" not in asked
    desktop.group("markdown")  # something else becomes the latest list meanwhile
    reply = ask(desktop, str(env.root / "New"), text)
    assert sources(reply) == ["raft.txt"]


# --- preview, approval, undo -------------------------------------------------------------------------------

def _preview(desktop, env, name="raft.txt", folder="New"):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, name))
    return ask(desktop, f'move these to "{env.root / folder}"', text, attached=[made["id"]])["open"]


def test_approve_runs_the_plan_then_undo_has_its_own_preview(desktop, env):
    preview = _preview(desktop, env)
    assert (env.root / "Archive/raft.txt").exists()
    done = desktop.approve(preview["id"], preview["token"])
    assert done["open"]["kind"] == "report" and done["open"]["ok"] and done["open"]["id"] == preview["id"]
    assert (env.root / "New/raft.txt").exists()
    undo = desktop.undo(done["open"]["task"])
    assert undo["open"]["kind"] == "preview" and (env.root / "New/raft.txt").exists()
    desktop.approve(undo["open"]["id"], undo["open"]["token"])
    assert (env.root / "Archive/raft.txt").exists()
    assert desktop.history()[0]["task"] == done["open"]["task"] and desktop.history()[0]["state"] == "Undone"


def test_each_approval_runs_only_its_own_preview_and_only_once(desktop, env):
    first, second = _preview(desktop, env, "raft.txt", "A"), _preview(desktop, env, "kalman_0.txt", "B")
    with pytest.raises(DesktopError):
        desktop.approve(first["id"], second["token"])
    desktop.approve(first["id"], first["token"])
    assert (env.root / "A/raft.txt").exists() and not (env.root / "B").exists()
    with pytest.raises(DesktopError):
        desktop.approve(first["id"], first["token"])


def test_a_typed_yes_needs_the_preview_on_screen(desktop, env):
    text, preview = desktop.group("text"), _preview(desktop, env)
    reply = ask(desktop, "yes", text)
    assert reply["open"]["id"] == preview["id"] and (env.root / "Archive/raft.txt").exists()
    ask(desktop, "yes", active=preview["id"])
    assert (env.root / "New/raft.txt").exists()


def test_a_plan_the_disk_no_longer_matches_comes_back_as_a_new_preview(desktop, env):
    preview = _preview(desktop, env)
    (env.root / "New").mkdir()
    (env.root / "New/raft.txt").write_text("in the way")
    reply = desktop.approve(preview["id"], preview["token"])
    assert (env.root / "Archive/raft.txt").exists() and (env.root / "New/raft.txt").read_text() == "in the way"
    assert reply["open"]["kind"] == "preview" and reply["open"]["token"] != preview["token"]


def test_declining_changes_nothing(desktop, env):
    preview = _preview(desktop, env)
    assert desktop.reject(preview["id"], preview["token"])["closed"] == preview["id"]
    with pytest.raises(DesktopError):
        desktop.approve(preview["id"], preview["token"])
    assert (env.root / "Archive/raft.txt").exists()


# --- opening files -----------------------------------------------------------------------------------------

def test_opening_keeps_the_blocked_and_risky_rules(desktop, coordinator):
    launcher = coordinator._launcher
    text, other, code = desktop.group("text"), desktop.group("other"), desktop.group("code")
    assert desktop.open_file(text["id"], 1)["opened"]
    assert len(launcher.opened) == 1
    with pytest.raises(DesktopError):
        desktop.open_file(other["id"], 1)  # an .exe disguised as a PDF
    warned = desktop.open_file(code["id"], 1)
    assert "warning" in warned and len(launcher.opened) == 1
    desktop.open_file(text["id"], 1, explorer=True)  # anything else drops the warning
    with pytest.raises(DesktopError):
        desktop.open_anyway(warned["warning"]["token"])
    assert len(launcher.opened) == 1


# --- workspaces, settings, plain data ----------------------------------------------------------------------

def test_a_first_start_without_a_workspace(tmp_path, syami_home, env):
    c = SessionCoordinator(syami_home / "fresh.db", embedder=env.embedder, background=False)
    d = DesktopSession(c, pick_folder=lambda _: str(tmp_path / "files"))
    try:
        assert d.start()["overview"]["active"] is None
        folder = d.pick_folder()
        assert folder is not None
        made = d.create_workspace("Study", [folder["path"]])
        assert made["active"]["name"] == "Study" and len(made["active"]["folders"]) == 1
        with pytest.raises(DesktopError):
            d.create_workspace("Study", [folder["path"]])
    finally:
        c.shutdown()


def _settles_on(session, query, names, seconds=40):
    """What a search finds once nothing is being looked through or read any more."""
    deadline, quiet, found = time.monotonic() + seconds, 0, None
    while quiet < 5 or found != names:
        assert time.monotonic() < deadline, found
        view = session.search(query)
        found = {row["name"] for row in view["rows"]}
        session.close_view(view["id"])  # the same words again would show the open tab
        quiet = quiet + 1 if not session.coordinator.indexing and session.status()["stage"] == "ready" else 0
        time.sleep(0.1)


def test_a_new_workspace_leaves_out_what_was_chosen_and_only_there(tmp_path, syami_home, env):
    files = tmp_path / "library"
    for name in ("keep/lighthouse.txt", "private/diary.txt", "private/deep/older.txt", "drafts/outline.txt", "drafts/notes.log"):
        (files / name).parent.mkdir(parents=True, exist_ok=True)
        (files / name).write_text(f"the lighthouse keeper writes {name}", "utf-8")
    db, answers = syami_home / "fresh.db", []

    def start():
        session = DesktopSession(SessionCoordinator(db, embedder=env.embedder), pick_left_out=lambda kind, start: answers.pop())
        session.start()
        return session

    def found(session, *names):
        _settles_on(session, "lighthouse keeper", set(names))

    d = start()
    try:
        d.exclude("*.log", here=False)  # everywhere, before any workspace
        root = str(files)
        answers[:] = [str(files / "drafts" / "outline.txt"), None, str(files / "private"), str(files / "private" / "deep")]
        out = d.pick_left_out("folder", [root])
        out = d.pick_left_out("folder", [root], out)  # the folder around it stands for both
        assert out == [str(files / "private")] and d.pick_left_out("folder", [root], out) is None
        out = d.pick_left_out("file", [root], out)
        for wrong in (str(tmp_path), root):  # not inside the folders; all of a folder
            answers[:] = [wrong]
            with pytest.raises(DesktopError):
                d.pick_left_out("folder", [root], out)
        d.create_workspace("Study", [root], out)
        found(d, "lighthouse.txt")
        rules = [r for r in d.exclusions()["rules"] if r["own"]]
        assert sorted((r["text"], r["here"], r["everywhere"]) for r in rules) == sorted(
            [("*.log", False, True), (str(files / "private"), True, False), (str(files / "drafts" / "outline.txt"), True, False)])
        connection = sqlite3.connect(db)
        read = {row[0].casefold() for row in connection.execute("SELECT path FROM documents")}
        connection.close()
        assert len(read) == 1  # what was left out never reached the index, not even for a moment
    finally:
        d.close()

    d = start()  # Syami is opened again
    try:
        found(d, "lighthouse.txt")
        d.create_workspace("Everything", [str(files)])
        found(d, "lighthouse.txt", "diary.txt", "older.txt", "outline.txt")  # only the rule for all applies
        rules = [r for r in d.exclusions()["rules"] if r["own"]]
        assert [r["text"] for r in rules if r["everywhere"]] == ["*.log"] and not any(r["here"] for r in rules)
        study = next(w for w in d.overview()["workspaces"] if w["name"] == "Study")
        d.use_workspace(study["id"])
        found(d, "lighthouse.txt")
        d.include_again(next(r["id"] for r in d.exclusions()["rules"] if r["text"] == str(files / "private")))
        found(d, "lighthouse.txt", "diary.txt", "older.txt")
        d.include_again(next(r["id"] for r in d.exclusions()["rules"] if r["everywhere"] and r["own"]))
        found(d, "lighthouse.txt", "diary.txt", "older.txt", "notes.log")  # the outline is still left out here
    finally:
        d.close()


def test_everything_the_page_receives_is_plain_data(desktop, env):
    text, found = desktop.group("text"), desktop.search("kalman filter")
    preview = _preview(desktop, env)
    everything = [desktop.start(), text, found, preview, desktop.status(), desktop.exclusions(), desktop.about(),
                  desktop.history(), ask(desktop, "hello", text), ask(desktop, "/help", text)]
    json.dumps(everything)
    assert found["ranked"] and found["matches"] >= 1 and found["rows"][0]["level"] >= 1


def test_settings_survive_damage_and_refuse_nonsense(syami_home):
    assert settings.load() == settings.DEFAULTS
    settings.save({"mode": "dark", "left_width": 300})
    assert settings.load()["mode"] == "dark"
    for bad in ({"mode": "pink"}, {"left_width": 5}, {"other": True}, {"dragon": 1}):
        with pytest.raises(ValueError):
            settings.save(bad)
    settings.settings_path().write_text("{broken")
    assert settings.load() == settings.DEFAULTS


def test_a_dismissed_warning_is_not_answered_by_a_later_yes(desktop, coordinator):
    warned = desktop.open_file(desktop.group("code")["id"], 1)
    assert "warning" in warned
    ask(desktop, "yes")
    assert coordinator._launcher.opened == [] and coordinator.pending_confirmation() is None


@pytest.mark.parametrize("meanwhile", ["open_file", "settings", "search", "folder"])
def test_a_question_still_waits_after_looking_at_something_else(desktop, env, meanwhile):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    ask(desktop, "move these", text, attached=[made["id"]])  # "where to?"
    turns = list(desktop.coordinator._turn_log)
    if meanwhile == "open_file":
        desktop.open_file(text["id"], 2)
    elif meanwhile == "settings":
        desktop.exclusions(), desktop.about()
        assert desktop.coordinator._turn_log == turns  # settings are no part of the conversation
    elif meanwhile == "search":
        desktop.search("paxos")
    else:
        warned = desktop.open_file(desktop.group("code")["id"], 1)
        desktop.open_anyway(warned["warning"]["token"])
    assert sources(ask(desktop, str(env.root / "New"), text)) == ["raft.txt"]


def test_a_workspace_is_renamed_and_removed_only_with_its_own_yes(desktop, coordinator, env, tmp_path):
    (tmp_path / "Other").mkdir()
    first = coordinator.active_workspace()
    desktop.create_workspace("Other", [str(tmp_path / "Other")])
    assert desktop.rename_workspace("1")["active"]["name"] == "1"  # a name that is also a list number
    renamed = desktop.overview()["active"]
    desktop.use_workspace(first.id)
    assert desktop.use_workspace(renamed["id"])["active"]["name"] == "1"
    with pytest.raises(DesktopError):
        desktop.rename_workspace("  ")
    with pytest.raises(DesktopError):
        desktop.rename_workspace(first.name)
    asked = desktop.remove_workspace()
    assert asked["name"] == "1" and len(desktop.overview()["workspaces"]) == 2
    ask(desktop, "yes")  # dismissed: this yes is about something else
    with pytest.raises(DesktopError):
        desktop.remove_workspace_now(asked["token"])
    assert len(desktop.overview()["workspaces"]) == 2
    left = desktop.remove_workspace_now(desktop.remove_workspace()["token"])
    assert [w["name"] for w in left["workspaces"]] == [first.name] and left["active"]["id"] == first.id
    assert (tmp_path / "Other").is_dir() and (env.root / "Archive/raft.txt").exists()


# --- clearing the conversation -------------------------------------------------------------------------------

def _memory(coordinator):
    """Everything the session remembers of a conversation, by name."""
    return {name: value for name in ("_result_sets", "_pending", "_task_question", "_paused_question", "_confirm",
                                     "_paused_confirm", "_turn_log", "_last_item", "_last_folder", "_shown", "_off_topic")
            if (value := getattr(coordinator, name))}


REFERS_BACK = ["which of these mention raft?", "only the ones in Archive", "what's in the second one?", "tell me more about it",
               "open the first one", "why these?", "move these to {}", "move it to {}", "delete them", "move 1-2 to {}",
               "copy the first one to {}", "rename these with prefix old_"]


def _talk_then_clear(desktop):
    text = desktop.group("text")
    desktop.open_file(text["id"], 1)  # "it"
    ask(desktop, "which of these mention raft?", text)
    desktop.clear()
    return text


@pytest.mark.parametrize("words", REFERS_BACK)
def test_after_clearing_the_list_on_screen_is_not_what_these_means(desktop, coordinator, env, words):
    text = _talk_then_clear(desktop)
    launched = list(coordinator._launcher.opened)
    reply = ask(desktop, words.format(f'"{env.root / "New"}"'), text)
    assert "open" not in reply and "opened" not in reply and coordinator._launcher.opened == launched
    assert coordinator.pending_confirmation() is None and not (env.root / "New").exists()


@pytest.mark.parametrize("words", [*REFERS_BACK, "yes", "do it", "undo that", "resume", "1", "keep only the pdfs"])
def test_after_clearing_every_phrase_means_what_it_means_in_a_new_session(desktop, coordinator, env, tmp_path, words):
    _talk_then_clear(desktop)
    fresh = SessionCoordinator(env.db, embedder=env.embedder, background=False, launcher=FakeLauncher(),
                               tasks=TaskService(env.db, make_env(tmp_path / "fresh")))
    try:
        other, replies = DesktopSession(fresh), []
        other.start()
        for session in (desktop, other):
            reply = ask(session, words.format(f'"{env.root / "New"}"'))
            opened = reply.get("open", {})
            replies.append((reply["text"], opened.get("kind"), [r["path"] for r in opened.get("rows", [])]))
        assert replies[0] == replies[1]
        assert coordinator.pending_confirmation() is None is fresh.pending_confirmation()
    finally:
        fresh.shutdown()


def test_clearing_forgets_the_conversation_and_only_that(desktop, coordinator, env):
    preview = _preview(desktop, env)
    desktop.approve(preview["id"], preview["token"])
    desktop.exclude("*.tmp")
    ask(desktop, "from now on keep replies short", desktop.group("text"))
    ask(desktop, "show me the contents of Notes")
    preferences = (env.db.parent / "settings.json").read_text()
    before = (desktop.overview(), desktop.history(), desktop.exclusions(), coordinator.active_workspace().key)
    assert _memory(coordinator)
    desktop.clear()
    assert _memory(coordinator) == {}
    context = coordinator._context()  # what the language model is told
    assert (desktop.overview(), desktop.history(), desktop.exclusions(), coordinator.active_workspace().key) == before
    assert (env.db.parent / "settings.json").read_text() == preferences and "short" in context.style
    assert context.latest_handle is None and not (context.recent_sets or context.recent_turns or context.last_item
                                                  or context.last_folder or context.pending_task)


def test_clearing_withdraws_a_preview_and_no_yes_can_run_it(desktop, coordinator, env):
    preview = _preview(desktop, env)
    assert desktop.clear()["closed"] == [preview["id"]]
    with pytest.raises(DesktopError):
        desktop.approve(preview["id"], preview["token"])
    ask(desktop, "/finish 1"), ask(desktop, "resume")  # a paused preview does not come back either
    for words in ("yes", "ok", "do it"):
        assert ask(desktop, words, active=preview["id"]).get("open", {}).get("kind") not in ("preview", "report")
    assert (env.root / "Archive/raft.txt").exists() and not (env.root / "New").exists() and desktop.history() == []


def test_a_paused_preview_or_question_cannot_be_resumed_after_clearing(desktop, coordinator, env):
    preview = _preview(desktop, env)
    ask(desktop, "thanks", active=preview["id"])
    assert coordinator._paused_confirm is not None
    desktop.clear()
    assert "open" not in ask(desktop, "resume")

    text = desktop.group("text")
    ask(desktop, "move these", text)
    ask(desktop, "/history", text)
    assert coordinator._paused_question is not None
    desktop.clear()
    ask(desktop, "resume")
    assert _memory(coordinator).keys() <= {"_turn_log"} and coordinator.pending_questions() == 0


def test_clearing_drops_every_question_that_waited(desktop, coordinator, env):
    text, other = desktop.group("text"), desktop.group("markdown")
    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    which = ask(desktop, f'move these to "{env.root / "New"}"', text, other)["which"]
    desktop.clear()
    with pytest.raises(DesktopError):
        desktop.choose(which["id"], which["options"][0]["id"])
    with pytest.raises(DesktopError):  # an attachment made before
        ask(desktop, f'move these to "{env.root / "New"}"', attached=[made["id"]])

    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    ask(desktop, "move these", text, attached=[made["id"]])  # "where to?"
    desktop.clear()
    assert "open" not in ask(desktop, str(env.root / "New")) or coordinator.pending_confirmation() is None
    assert coordinator.pending_confirmation() is None

    warned = desktop.open_file(desktop.group("code")["id"], 1)
    desktop.clear()
    with pytest.raises(DesktopError):
        desktop.open_anyway(warned["warning"]["token"])
    ask(desktop, "/workspaces remove " + coordinator.active_workspace().name)
    desktop.clear()
    ask(desktop, "yes")
    assert coordinator.active_workspace() is not None and coordinator._launcher.opened == []


def test_after_clearing_a_list_counts_again_once_the_user_points_at_it(desktop, coordinator, env):
    text = desktop.group("text")
    desktop.clear()
    shown = desktop.show(text["id"])
    assert names(shown) == names(text) and shown["apart"] and not shown["handle"]  # still there to read
    assert ask(desktop, f'move {text["handle"]}.1 to "{env.root / "New"}"', text).get("open") is None

    asked = ask(desktop, f'move these to "{env.root / "New"}"', text)  # Syami asks; the choice is the user's
    assert len(sources(desktop.choose(asked["which"]["id"], asked["which"]["options"][0]["id"]))) == 5
    desktop.clear()
    assert sources(ask(desktop, f'copy these to "{env.root / "New"}"', text, selected=ids(text, "raft.txt"))) == ["raft.txt"]
    desktop.clear()
    desktop.open_file(text["id"], 1)  # looking at one file does not bring the list back
    assert coordinator.latest() is None
    again = desktop.group("text")
    assert again["id"] == text["id"] and not again["apart"] and again["handle"] != text["handle"]
    assert len(sources(ask(desktop, f'move these to "{env.root / "New"}"', again))) == 5


def test_searching_follow_ups_and_changes_work_as_before_after_clearing(desktop, env):
    old = desktop.search("kalman filter")
    desktop.clear()
    new = desktop.search("kalman filter")  # the same words are a new search, not the old tab
    assert new["handle"] not in ("", old["handle"]) and not new["apart"] and names(new) == names(old)
    narrowed = ask(desktop, "only the md files", new)
    assert "open" in narrowed, narrowed
    assert "summary.md" in names(narrowed["open"]) and all(n.endswith(".md") for n in names(narrowed["open"]))
    preview = ask(desktop, f'move all markdown files to "{env.root / "New"}"')["open"]
    done = desktop.approve(preview["id"], preview["token"])["open"]
    desktop.clear()
    undo = ask(desktop, "undo")["open"]  # the history is no part of the conversation
    assert undo["kind"] == "preview" and done["ok"]
    desktop.approve(undo["id"], undo["token"])
    assert (env.root / "Notes/summary.md").exists() and (env.root / "Archive/paxos.md").exists()


def test_a_typed_clear_does_the_same(desktop, coordinator):
    text = desktop.group("text")
    assert ask(desktop, "/clear", text)["cleared"]
    assert _memory(coordinator) == {}


def test_a_reloaded_page_starts_a_new_conversation(desktop, coordinator):
    ask(desktop, "which of these mention raft?", desktop.group("text"))
    desktop.start()
    assert _memory(coordinator) == {}


def test_each_workspace_has_its_own_conversation(desktop, coordinator, env, tmp_path):
    """The owner's choice of 2026-12-29: a chat for each. What waits in one goes on waiting, and is never meant in another."""
    (tmp_path / "Other").mkdir()
    (tmp_path / "Other" / "tax.txt").write_text("tax return", encoding="utf-8")
    preview, first = _preview(desktop, env), coordinator.active_workspace()
    with pytest.raises(DesktopError):
        desktop.create_workspace(first.name, [str(tmp_path / "Other")])  # refused: nothing is lost
    assert coordinator.latest() is not None
    desktop.create_workspace("Other", [str(tmp_path / "Other")])
    assert _memory(coordinator) == {}
    with pytest.raises(DesktopError):
        desktop.approve(preview["id"], preview["token"])
    said = ask(desktop, "delete these")
    assert "open" not in said and "which" not in said  # nothing was shown here
    other = coordinator.active_workspace().id
    desktop.use_workspace(first.id)
    assert coordinator.latest() is not None and desktop.show(preview["id"])["approvable"]
    assert desktop.clear()["closed"] == [preview["id"]]
    desktop.use_workspace(other)
    assert _memory(coordinator) == {}


def test_a_workspace_is_looked_at_without_opening_it(desktop, coordinator, tmp_path):
    (tmp_path / "Other").mkdir()
    first = coordinator.active_workspace()
    other = desktop.create_workspace("Other", [str(tmp_path / "Other")])["active"]
    seen = desktop.glance(first.id)
    assert coordinator.active_workspace().id == other["id"] and desktop.glance(10**6) is None
    now = desktop.use_workspace(first.id)["active"]
    assert {k: v for k, v in now.items() if k not in ("examples", "counted")} == {k: v for k, v in seen.items() if k not in ("examples", "counted")}


def test_the_command_lines_clear_still_only_clears_the_screen(desktop, coordinator):
    found = desktop.search("kalman filter")
    coordinator.handle(coordinator.route("/clear"))
    assert coordinator.latest().handle == found["handle"]


# --- what the lists, the overview and the Status page say -----------------------------------------------------------------

def _mark(env, name, **columns):
    connection = get_connection(env.db)
    try:
        changed = connection.execute(f"UPDATE documents SET {', '.join(f'{c} = ?' for c in columns)} WHERE filename = ?",
                                     (*columns.values(), name)).rowcount
        connection.commit()
        assert changed == 1
    finally:
        connection.close()


def test_a_file_that_could_not_be_read_is_said_to_be(desktop, env):
    names = sorted(p.name for p in env.root.rglob("*") if p.is_file())
    _mark(env, names[0], processing_status="failed", content_state=None, attempt_count=5)
    _mark(env, names[1], processing_status="pending", content_state=None)
    here = desktop.overview()["active"]
    assert (here["unread"], here["waiting"]) == (1, 1)
    unread = desktop.group("unread")
    assert [(r["name"], r["read"]) for r in unread["rows"]] == [(names[0], "failed")]
    everything = desktop.folder(here["folders"][0]["path"])
    states = {r["name"]: r["read"] for r in everything["rows"]}
    assert states[names[0]] == "failed" and states[names[1]] == "waiting" and "content" in states.values()
    page = desktop.workspace(desktop.overview()["workspaces"][0]["id"])["status"]
    assert {c["name"]: c["files"] for c in page["counts"]}["Could not be read"] == 1
    assert page["summary"]["state"] == "Reading your files"  # one still waits


def test_a_list_from_the_index_says_when_the_folders_were_last_looked_through(desktop, env):
    folder = desktop.overview()["active"]["folders"][0]["path"]
    assert "when Syami last looked through these folders" in desktop.folder(folder)["checked"]
    connection = get_connection(env.db)
    connection.execute("UPDATE scan_sessions SET status = 'failed'")
    connection.commit()
    connection.close()
    assert desktop.folder(folder)["checked"].startswith("Not complete yet")


def test_every_example_search_finds_files(desktop):
    assert desktop.overview()["active"]["counted"] is False
    examples = desktop.examples()["examples"]
    assert desktop.overview()["active"]["examples"] == examples and desktop.overview()["active"]["counted"]
    assert examples and all(desktop.search(text)["total"] for text in examples)
    desktop._examples.clear()  # as after a new start: there at once, and counted again afterwards
    active = desktop.overview()["active"]
    assert active["examples"] == examples and active["counted"] is False and desktop.examples()["examples"] == examples
    path = settings.settings_path().with_name("desktop-examples.json")
    assert not set("abcdefghijklmnopqrstuvwxyz") & set(path.read_text(encoding="utf-8").lower())  # numbers, no names
    desktop._examples.clear()
    for damaged in ("nonsense", "[]", '{"1": 5}', '{"1": [[99, 0], [0, -5]]}'):
        path.write_text(damaged, encoding="utf-8")
        assert desktop.overview()["active"]["examples"] == []


def test_the_status_page_has_its_sections_and_keeps_the_report(desktop):
    page = desktop.about()
    own = desktop.workspace(page["workspaces"][0]["id"])["status"]
    assert own["summary"]["state"] == "Up to date" and own["folders"][0]["state"] == "Checked"
    assert page["together"]["files"] == desktop.overview()["workspaces"][0]["files"] >= page["together"]["ready"] > 0
    assert page["together"]["bytes"] == sum(f.stat().st_size for f in Path(own["folders"][0]["path"]).rglob("*") if f.is_file()) > 0
    assert [line["name"] for line in page["search"]] == ["Names, words and dates", "Search by meaning", "Everyday language",
                                                         "Search in pictures"]
    primary = repr([own, page["search"], page["storage"]]).lower()
    assert not any(word in primary for word in ("vulkan", "cpu", "llama", "minilm"))  # how it runs: only in the report
    assert page["storage"]["used"] and page["storage"]["free"]
    report = {section["title"]: section["rows"] for section in page["report"]}
    assert list(report)[:4] == ["Indexing, all workspaces", "Folders", "Search", "Models and engines"]
    assert any("vulkan" in name for name, _ in report["Models and engines"]) and all(
        name and value for rows in report.values() for name, value in rows)


def test_a_file_in_two_workspaces_counts_once_in_all_of_them_together(desktop):
    first = desktop.about()["together"]
    folder = desktop.overview()["workspaces"][0]["folders"][0]
    desktop.create_workspace("The same again", [folder])
    page = desktop.about()
    assert [w["files"] for w in page["workspaces"]] == [first["files"]] * 2 and page["together"] == first


def test_the_dragon_has_a_switch_for_each_place_and_the_old_one_meant_both(syami_home):
    path = settings.settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"dragon": false}', encoding="utf-8")
    assert (settings.load()["dragon"], settings.load()["dragon_home"]) == (False, False)
    settings.save({"dragon": True})
    assert (settings.load()["dragon"], settings.load()["dragon_home"]) == (True, False)


def test_the_window_closes_only_when_indexing_really_goes_on(desktop, monkeypatch):
    closed = []
    desktop.on_leave = lambda: closed.append(1)
    monkeypatch.setattr(service, "continue_in_background", lambda: False)
    with pytest.raises(DesktopError, match="stays open"):
        desktop.leave(keep_indexing=True)
    assert not closed and not desktop.left
    monkeypatch.setattr(service, "continue_in_background", lambda: True)
    desktop.leave(keep_indexing=True)
    assert closed and desktop.left


@pytest.mark.parametrize("words", ["move this", "move it", "Please move this file", "move that one"])
def test_this_means_the_attached_file(desktop, env, words):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    assert sources(ask(desktop, f'{words} to "{env.root / "New"}"', text, attached=[made["id"]])) == ["raft.txt"]


def test_this_folder_is_not_the_attached_file(desktop, env):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    reply = ask(desktop, f'move this folder to "{env.root / "New"}"', text, attached=[made["id"]])
    assert "open" not in reply or sources(reply) != ["raft.txt"]


def test_a_change_that_was_undone_says_so_in_its_own_tab_too(desktop, env):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt", "kalman_0.txt"))
    plan = ask(desktop, f'copy these to "{env.root / "New"}"', text, attached=[made["id"]])["open"]
    done = desktop.approve(plan["id"], plan["token"])
    assert done["updated"] == [] and done["open"]["undoable"] and done["open"]["title"].startswith("Done: Copy")
    back = desktop.undo(done["open"]["task"])["open"]
    assert back["id"] == done["open"]["id"] and back["title"].startswith("Undo: Copy")  # in the same place
    kept = desktop.reject(back["id"], back["token"])["open"]
    assert kept["title"] == done["open"]["title"] and kept["undoable"]  # a "no" shows the change as it was
    back = desktop.undo(done["open"]["task"])["open"]
    now = desktop.approve(back["id"], back["token"])["open"]
    assert now["id"] == back["id"] and now["title"].startswith("Undone: Copy") and not now["undoable"] and now["group"] == kept["group"]
    assert [(e["state"], e["undo"]) for e in desktop.history()] == [("Undone", False)]  # one line, not one more for the undo
    assert desktop.clear_history() == [] == desktop.history()


def test_a_change_that_failed_ends_and_can_not_be_run_again(desktop, env, monkeypatch):
    text = desktop.group("text")
    made = desktop.attach(text["id"], ids(text, "raft.txt"))
    plan = ask(desktop, "delete", text, attached=[made["id"]])["open"]

    def broken(pending):
        raise OSError("the disk went away")
    monkeypatch.setattr(desktop.coordinator, "approve_task", broken)
    with pytest.raises(OSError):
        desktop.approve(plan["id"], plan["token"])
    shown = desktop.show(plan["id"])
    assert shown["failed"] and not shown["approvable"]


# --- found by the pre-release campaign (2026-12-26) ------------------------------------------------------------------

def test_the_same_words_are_searched_again_in_the_same_tab(desktop, env):
    first = desktop.search("quorum lease")
    assert "leases.md" not in names(first)
    env.write("Archive/leases.md", "a quorum lease lets a leader read without a round trip")
    env.index()
    again = desktop.search("quorum lease")
    assert again["id"] == first["id"] and "leases.md" in names(again)


def test_a_finished_change_to_one_file_is_what_it_means_next(desktop, env):
    text = desktop.group("text")
    preview = ask(desktop, f'move this to "{env.root / "New"}"', text, selected=ids(text, "raft.txt"))["open"]
    done = desktop.approve(preview["id"], preview["token"])["open"]
    renamed = desktop.ask("now rename it to consensus", active=done["id"], lists=[text["id"]])  # the index is not there yet
    assert sources(renamed) == ["raft.txt"]
    desktop.clear()
    assert "open" not in desktop.ask("delete it", active=done["id"], lists=[text["id"]])  # a new conversation
    assert "which" in desktop.ask("move these to Archive", active=done["id"], lists=[text["id"]])  # several: asked


def test_the_other_operation_instead_is_about_the_preview_on_screen(desktop, env):
    text = desktop.group("text")
    preview = ask(desktop, f'move these to "{env.root / "New"}"', text, selected=ids(text, "raft.txt"))["open"]
    copied = desktop.ask("actually copy them instead", active=preview["id"], lists=[text["id"]])
    assert sources(copied) == ["raft.txt"] and {o["verb"] for o in copied["open"]["operations"] if o["from"]} == {"Copy"}
    deleting = ask(desktop, "delete this", text, selected=ids(text, "raft.txt"))["open"]
    assert "Which files" in desktop.ask("copy them instead", active=deleting["id"], lists=[text["id"]])["text"]


def test_a_new_instruction_is_read_as_itself_while_a_folder_is_asked_for(desktop, env):
    text = desktop.group("text")
    asked = ask(desktop, "move this to Archive or Notes", text, selected=ids(text, "raft.txt"))
    assert asked["choices"] == ["Archive", "Notes"]
    instead = desktop.ask("delete raft.txt", active=text["id"], lists=[text["id"]])
    assert instead["open"]["task"] == "recycle" and sources(instead) == ["raft.txt"]


def test_duplicates_speak_of_the_window_not_of_typed_commands(desktop, env):
    env.write("Archive/raft copy.txt", "raft consensus elects a leader")
    env.index()
    reply = desktop.ask("find duplicates")
    assert len(reply["open"]["same"][0]["files"]) == 2 and "identical files" in reply["text"]
    assert "<folder>" not in reply["text"] and "exclude <n>" not in reply["text"]
