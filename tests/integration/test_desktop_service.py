"""The desktop's session service without a window: which files a message acts on, previews tied to their own approval,
and the lists behind the tabs. Real SQLite, LanceDB and task engine on temporary files; the Recycle Bin double and a
fake launcher."""
from __future__ import annotations

import json
import os

import pytest

from syami.application.session.coordinator import SessionCoordinator
from syami.application.tasks.service import TaskService
from syami.interface.desktop import settings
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
    assert desktop.history()[0]["task"] > done["open"]["task"]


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
