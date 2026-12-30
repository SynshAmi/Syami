"""The command line and the desktop are two interfaces to one Syami: one data folder, one set of workspaces, one index,
one history. Each interface runs in its own process here, both open at once, as a user has them."""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import shutil
import sqlite3
import subprocess
import sys
import threading
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
CHILD = ROOT / "tests" / "front_end_child.py"
pytestmark = pytest.mark.skipif(os.name != "nt", reason="the interfaces are Windows programs")


class FrontEnd:
    def __init__(self, kind: str, scratch: Path, *extra: str, env: dict[str, str] | None = None):
        self.kind = kind
        scratch.mkdir(parents=True, exist_ok=True)
        self._log = open(scratch / f"{kind}.log", "ab")  # noqa: SIM115 - closed with the process
        self.process = subprocess.Popen(
            [sys.executable, str(CHILD), kind, str(scratch), *extra], cwd=str(ROOT), env=env or dict(os.environ),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._log, text=True, encoding="utf-8",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self._lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        assert self.reply() == "started"

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            if line.startswith("{"):
                self._lines.put(json.loads(line))
        self._lines.put({"error": "the process ended", "unexpected": True})

    def message(self, timeout: float = 60) -> dict:
        return self._lines.get(timeout=timeout)

    def reply(self, error: bool = False):
        got = self.message()
        assert not got.get("unexpected"), (self.kind, got)
        assert ("error" in got) is error, (self.kind, got)
        return got["error" if error else "ok"]

    def send(self, *action) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(json.dumps(action) + "\n")
        self.process.stdin.flush()

    def say(self, text: str):
        self.send("say", text)
        return self.reply()

    def call(self, method: str, error: bool = False, **args):
        self.send("call", method, args)
        return self.reply(error)

    def run(self, expression: str):
        self.send("run", expression)
        return self.reply()

    def kill(self) -> None:
        subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"], capture_output=True)
        self.process.wait(30)

    def close(self) -> None:
        if self.process.poll() is None:
            try:
                self.send("quit")
                self.process.wait(60)
            except (OSError, subprocess.TimeoutExpired):
                self.kill()
        self._log.close()


@pytest.fixture
def opened(tmp_path):
    """Open an interface on this test's data folder; every one is closed at the end."""
    made: list[FrontEnd] = []

    def open_one(kind: str, *extra: str, env=None) -> FrontEnd:
        made.append(FrontEnd(kind, tmp_path / "scratch", *extra, env=env))
        return made[-1]

    yield open_one
    for front_end in made:
        front_end.close()


@pytest.fixture
def notes(tmp_path):
    folder = tmp_path / "Notes"
    folder.mkdir()
    for name, text in (("kalman.txt", "kalman filter prediction"), ("raft.txt", "raft consensus leader"),
                       ("bread.md", "bread flour yeast")):
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def until(check, what: str, seen: object = "", timeout: float = 30):
    deadline = time.monotonic() + timeout
    while not (value := check()):
        assert time.monotonic() < deadline, f"never happened: {what} {seen}"
        time.sleep(0.2)
    return value


def ready(front_end: FrontEnd, files: int) -> None:
    state = "[c.pending_work(), sum(x.documents for x in c.workspace_summaries() if x.active)]"
    seen: list = []

    def there() -> bool:
        seen[:] = front_end.run(state)
        return seen == [0, files]
    until(there, f"{files} files ready in the {front_end.kind}", seen)


def rows(home: Path, sql: str) -> list[tuple]:
    connection = sqlite3.connect(home / "syami.db")
    try:
        return connection.execute(sql).fetchall()
    finally:
        connection.close()


def workspaces(desktop: FrontEnd) -> dict[str, int]:
    return {w["name"]: w["files"] for w in desktop.call("overview")["workspaces"]}


def attach_all(desktop: FrontEnd, group: str = "text", *names: str) -> tuple[dict, dict]:
    view = desktop.call("group", key=group)
    made = desktop.call("attach", view_id=view["id"],
                        document_ids=[r["id"] for r in view["rows"] if not names or r["name"] in names])
    return view, made


def preview(desktop: FrontEnd, text: str, *names: str) -> dict:
    view, made = attach_all(desktop, "text", *names)
    return desktop.call("ask", text=text, attached=[made["id"]], active=view["id"], lists=[view["id"]])["open"]


def approve(desktop: FrontEnd, view: dict) -> dict:
    return desktop.call("approve", view_id=view["id"], token=view["token"])


def sound(home: Path) -> None:
    assert rows(home, "PRAGMA integrity_check") == [("ok",)]
    assert rows(home, "PRAGMA foreign_key_check") == []


# --- one place --------------------------------------------------------------------------------------------------------

def test_both_interfaces_of_an_installed_copy_use_the_established_data_folder(tmp_path, notes, opened, monkeypatch):
    """Code laid out as in the release ZIP (no `.git`), no override: %LOCALAPPDATA%\\Syami for both, and nothing else."""
    copy = tmp_path / "Installed" / "src"
    shutil.copytree(ROOT / "src", copy, ignore=shutil.ignore_patterns("__pycache__"))
    env = {k: v for k, v in os.environ.items() if k != "SYAMI_HOME"} | {"SYAMI_TEST_CODE": str(copy)}
    cli, desktop = opened("cli", env=env), opened("desktop", env=env)
    cli.say("/workspaces new Study")
    cli.say(f'/folders add "{notes}"')
    assert "Study" in workspaces(desktop)
    local = Path(os.environ["LOCALAPPDATA"])
    homes = {f.run("str(c.tasks.db_path.parent)") for f in (cli, desktop)}
    assert homes == {str(local / "Syami")}
    assert [p.name for p in local.iterdir()] == ["Syami"]
    assert [p.name for p in local.rglob("*.db")] == ["syami.db"]


# --- workspaces, index, exclusions, preferences -----------------------------------------------------------------------

@pytest.mark.parametrize("first, second", [("cli", "desktop"), ("desktop", "cli")])
def test_a_workspace_made_and_indexed_in_one_is_ready_in_the_other(first, second, notes, opened, syami_home):
    maker, other = opened(first), opened(second)
    assert maker.run("c.is_index_owner") and other.run("c.observing")
    if first == "cli":
        maker.say("/workspaces new Study")
        maker.say(f'/folders add "{notes}"')
    else:
        maker.call("create_workspace", name="Study", paths=[str(notes)])
    ready(other, 3)
    found = other.say("kalman filter")["text"] if second == "cli" else json.dumps(other.call("search", text="kalman filter"))
    assert "kalman.txt" in found
    indexed = "SELECT id, file_id, attempt_count, claim_seq, processed_at FROM documents ORDER BY id"
    before = rows(syami_home, indexed)
    maker.close()  # the other keeps the files up to date from now on, and has nothing to index again
    until(lambda: other.run("c.is_index_owner"), "the other interface takes over")
    until(lambda: other.run("c.lane.snapshot().cycles >= 1 and not c.lane.busy"), "its first look through the folders")
    assert rows(syami_home, indexed) == before
    assert rows(syami_home, "SELECT COUNT(*) FROM workspaces") == [(1,)]
    (notes / "later.txt").write_text("a later note", encoding="utf-8")
    other.run("c._rescan()")
    ready(other, 4)
    sound(syami_home)


def test_an_observing_desktop_adds_a_workspace_that_the_cli_then_indexes(notes, opened, syami_home):
    cli, desktop = opened("cli"), opened("desktop")
    desktop.call("create_workspace", name="From the window", paths=[str(notes)])
    ready(desktop, 3)
    assert "From the window" in cli.say("/workspaces")["text"]
    assert cli.run("c.lane.snapshot().last_result is not None")
    assert desktop.run("c.lane.snapshot().cycles") == 0  # one process reads the files, never both


@pytest.mark.parametrize("first,second", [("cli", "desktop"), ("desktop", "cli")])
def test_the_window_that_does_not_index_still_lists_and_says_how_current_the_list_is(first, second, notes, opened):
    """It used to refuse ("Couldn't check your folders for changes before listing"), and to say only that another window
    was preparing the files, which also kept the themes away."""
    owner = opened(first)
    owner.run(f"c.create_workspace('Notes', [{str(notes)!r}]) and None")
    ready(owner, 3)
    observer = opened(second)
    assert observer.run("c.observing")
    ready(observer, 3)
    (notes / "late.txt").write_text("written after the last look", encoding="utf-8")
    if second == "desktop":
        found = observer.call("search", text="txt files in Notes")
        assert sorted(r["name"] for r in found["rows"]) == ["kalman.txt", "raft.txt"]
        assert "when Syami last looked" in found["checked"] and "asked to look again" in found["checked"]
        status = observer.call("status")
        assert status["stage"] == "ready" and not [n for n in status["notices"] if "window" in n]
    else:
        text = observer.say("/list txt files in Notes")["text"]
        assert "kalman.txt" in text and "late.txt" not in text and "when Syami last looked" in text
    # a change that picks its files by these words alone still needs the folders looked through first
    move = f'move all txt files to "{notes.parent / "Elsewhere"}"'
    refused = observer.run(f"(lambda o: getattr(o, 'code', None) or str(o))(c.handle(c.route({move!r})))")
    assert refused == "list_rescan_elsewhere"
    # the request reaches the window that indexes, and the next list has the file
    until(lambda: observer.run("c.count_listed('txt files in Notes')") == 3, "the new file listed")


def test_exclusions_folders_and_preferences_are_the_same_in_both(tmp_path, notes, opened):
    more = tmp_path / "More"
    more.mkdir()
    (more / "extra.txt").write_text("extra words", encoding="utf-8")
    cli, desktop = opened("cli"), opened("desktop")
    desktop.call("create_workspace", name="Study", paths=[str(notes)])
    ready(cli, 3)
    view = desktop.call("group", key="text")
    cli.say(f'/exclude add "{notes / "raft.txt"}"')
    assert [r["name"] for r in desktop.call("show", view_id=view["id"])["rows"]] == ["kalman.txt"]
    assert any("raft.txt" in r["text"] for r in desktop.call("exclusions")["rules"])
    desktop.call("exclude", pattern=str(notes / "bread.md"))
    assert "bread.md" in cli.say("/exclude")["text"]
    desktop.call("add_folders", paths=[str(more)])
    assert "More" in cli.say("/folders")["text"]
    ready(cli, 2)
    cli.say(f'/folders remove "{more}"')
    assert [f["name"] for f in desktop.call("overview")["active"]["folders"]] == ["Notes"]
    cli.say("/memory set humour off")
    assert desktop.run("c.style()['humour']") == "off"
    desktop.call("ask", text="/memory set humour playful")
    assert cli.run("c.style()['humour']") == "playful"


def test_each_interface_stays_in_the_workspace_its_user_chose(tmp_path, notes, opened):
    """Switching in one window must not make the other search, or change, a workspace its user did not open."""
    other = tmp_path / "Recipes"
    other.mkdir()
    (other / "soup.txt").write_text("kalman soup", encoding="utf-8")
    cli, desktop = opened("cli"), opened("desktop")
    cli.say("/workspaces new Study")
    cli.say(f'/folders add "{notes}"')
    ready(cli, 3)
    until(lambda: desktop.call("overview")["active"], "the first workspace opens in a window that had none")
    mark = desktop.call("status")["mark"]
    desktop.call("create_workspace", name="Recipes", paths=[str(other)])
    ready(desktop, 1)
    assert desktop.call("status")["mark"] != mark
    assert cli.run("c.active_workspace().name") == "Study"
    assert "soup.txt" not in cli.say("kalman")["text"]
    assert desktop.call("overview")["active"]["name"] == "Recipes"
    # removed in the other window: this one moves on, and says so
    cli.say("/workspaces remove Recipes")
    cli.say("yes")
    assert desktop.call("overview")["active"]["name"] == "Study"
    assert any("Recipes" in n for n in desktop.call("status")["notices"])


# --- file tasks, history and undo ----------------------------------------------------------------------------------------

def test_both_can_change_files_and_undo_each_others_changes(tmp_path, notes, opened, syami_home):
    cli, desktop = opened("cli"), opened("desktop")
    cli.say("/workspaces new Study")
    cli.say(f'/folders add "{notes}"')
    ready(desktop, 3)
    out = tmp_path / "Out"
    mark = desktop.call("status")["mark"]
    done = approve(desktop, preview(desktop, f'move these to "{out}"', "kalman.txt"))
    assert done["open"]["kind"] == "report" and (out / "kalman.txt").exists()
    assert desktop.call("status")["mark"] != mark
    assert "Out" in cli.say("/history")["text"]
    cli.say("/undo 1")
    assert cli.say("yes")["kind"] == "TaskReportOutcome"
    assert (notes / "kalman.txt").exists() and not (out / "kalman.txt").exists()

    cli.say(f'move "{notes / "raft.txt"}" to "{out}"')
    assert cli.say("yes")["kind"] == "TaskReportOutcome" and (out / "raft.txt").exists()
    newest = desktop.call("history")[0]
    assert newest["undo"] and newest["task"] == 3
    undone = desktop.call("undo", task=newest["task"])["open"]
    assert approve(desktop, undone)["open"]["kind"] == "report" and (notes / "raft.txt").exists()
    states = {e["task"]: e["undo"] for e in desktop.call("history")}
    assert not any(states.values())
    sound(syami_home)


def test_the_same_undo_waiting_in_both_runs_once(tmp_path, notes, opened):
    cli, desktop = opened("cli"), opened("desktop")
    cli.say("/workspaces new Study")
    cli.say(f'/folders add "{notes}"')
    ready(desktop, 3)
    cli.say(f'move "{notes / "raft.txt"}" to "{tmp_path / "Out"}"')
    cli.say("yes")
    waiting = desktop.call("undo", task=1)["open"]
    cli.say("/undo 1")
    assert cli.say("yes")["kind"] == "TaskReportOutcome"
    late = approve(desktop, waiting)
    assert late["error"] and "already undone" in late["text"]
    assert not late["open"]["approvable"]
    assert (notes / "raft.txt").exists() and [x["state"] for x in desktop.call("history")] == ["Undone"]


def test_two_approvals_for_one_file_at_the_same_moment_move_it_once(tmp_path, notes, opened, syami_home):
    cli, desktop = opened("cli"), opened("desktop")
    cli.say("/workspaces new Study")
    cli.say(f'/folders add "{notes}"')
    ready(desktop, 3)
    for n in range(8):
        source = next(p for p in (notes, tmp_path / "A", tmp_path / "B") if (p / "raft.txt").exists())
        cli.say(f'move "{source / "raft.txt"}" to "{tmp_path / ("A" if source.name != "A" else "Notes")}"')
        view = desktop.call("ask", text=f'move "{source / "raft.txt"}" to "{tmp_path / ("B" if source.name != "B" else "Notes")}"')["open"]
        cli.send("say", "yes")
        desktop.send("call", "approve", {"view_id": view["id"], "token": view["token"]})
        cli.reply(), desktop.reply()
        assert sum((tmp_path / p / "raft.txt").exists() for p in ("Notes", "A", "B")) == 1, n
        cli.say("no")
    states = {state for (state,) in rows(syami_home, "SELECT state FROM tasks")}
    assert states <= {"done"}, states
    assert rows(syami_home, "SELECT COUNT(*) FROM tasks")[0][0] >= 8
    sound(syami_home)


def test_while_one_changes_files_the_other_is_told_and_can_say_yes_again(tmp_path, notes, opened):
    cli, desktop = opened("cli"), opened("desktop", "hold", "kalman")
    cli.say("/workspaces new Study")
    cli.say(f'/folders add "{notes}"')
    ready(desktop, 3)
    view = preview(desktop, f'move these to "{tmp_path / "Out"}"', "kalman.txt")
    cli.say(f'move "{notes / "raft.txt"}" to "{tmp_path / "Elsewhere"}"')
    desktop.send("call", "approve", {"view_id": view["id"], "token": view["token"]})
    assert desktop.message() == {"holding": True}
    refused = cli.say("yes")
    assert refused["code"] == "tasks_locked" and (notes / "raft.txt").exists()
    assert cli.run("c.tasks.recover()") is None  # a running task is never "recovered" by the other window
    (tmp_path / "scratch" / "go").touch()
    assert desktop.reply()["open"]["ok"]
    assert cli.say("yes")["kind"] == "TaskReportOutcome" and (tmp_path / "Elsewhere" / "raft.txt").exists()


def test_a_change_cut_off_in_one_is_settled_by_the_other_before_its_next_change(tmp_path, notes, opened, syami_home):
    cli, desktop = opened("cli"), opened("desktop", "hold", "kalman")
    cli.say("/workspaces new Study")
    cli.say(f'/folders add "{notes}"')
    ready(desktop, 3)
    view = preview(desktop, f'move these to "{tmp_path / "Out"}"', "kalman.txt")
    desktop.send("call", "approve", {"view_id": view["id"], "token": view["token"]})
    assert desktop.message() == {"holding": True}
    desktop.kill()
    assert ("running",) in rows(syami_home, "SELECT state FROM tasks")
    cli.say(f'move "{notes / "raft.txt"}" to "{tmp_path / "Out"}"')
    assert cli.say("yes")["kind"] == "TaskReportOutcome"
    assert rows(syami_home, "SELECT state FROM tasks ORDER BY id") == [("interrupted",), ("done",)]
    assert "recovery_report" in cli.run("[n.code for n in c.notices()]")
    assert (notes / "kalman.txt").exists() != (tmp_path / "Out" / "kalman.txt").exists()


# --- writing at the same time ------------------------------------------------------------------------------------------------

def test_both_writing_at_once_lose_nothing(tmp_path, opened, syami_home):
    """Workspaces, folders, exclusions, preferences and searches from both at once, while one of them indexes."""
    folders = []
    for n in range(24):
        folder = tmp_path / "many" / f"f{n:02}"
        folder.mkdir(parents=True)
        for i in range(3):
            (folder / f"n{n:02}_{i}.txt").write_text(f"note {n} {i} orbit", encoding="utf-8")
        folders.append(str(folder))
    cli, desktop = opened("cli"), opened("desktop")
    sides = {cli: folders[::2], desktop: folders[1::2]}
    for n in range(12):
        for side, mine in sides.items():
            who = side.kind
            side.send("run", f"[c.create_workspace({who + str(n)!r}, [{mine[n]!r}]), c.search('orbit'), "
                             f"c.handle(c.route('/exclude add {who}{n}*.tmp'))] and None")
        for side in sides:
            side.reply()
        key = {cli: "/memory set humour " + ("off" if n % 2 else "light"),
               desktop: "/memory set reply_length " + ("short" if n % 2 else "detailed")}
        for side in sides:
            side.send("run", f"c.handle(c.route({key[side]!r})) and None")
        for side in sides:
            side.reply()
    assert cli.run("[c.style()['humour'], c.style()['reply_length']]") == ["off", "short"]
    assert {w for w in workspaces(desktop)} == {f"{k}{n}" for k in ("cli", "desktop") for n in range(12)}
    assert rows(syami_home, "SELECT COUNT(*) FROM scan_scopes WHERE enabled = 1") == [(24,)]
    assert rows(syami_home, "SELECT COUNT(*) FROM user_exclusions") == [(24,)]
    until(lambda: rows(syami_home, "SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND processing_status = "
                                   "'completed'") == [(72,)], "every file indexed once")
    assert rows(syami_home, "SELECT COUNT(*) FROM documents") == [(72,)]
    sound(syami_home)


def test_the_same_new_name_in_both_makes_one_workspace(opened, syami_home):
    cli, desktop = opened("cli"), opened("desktop")
    for n in range(10):
        for side in (cli, desktop):
            side.send("run", f"c.handle(c.route('/workspaces new Same {n}'))")
        assert cli.reply() and desktop.reply()
    assert rows(syami_home, "SELECT COUNT(*) FROM workspaces") == [(10,)]


def test_clearing_one_windows_chat_leaves_the_other_and_what_they_share_alone(opened, notes, tmp_path):
    cli, desktop = opened("cli"), opened("desktop")
    desktop.call("create_workspace", name="Study", paths=[str(notes)])
    ready(cli, 3)
    cli.say("raft consensus")
    waiting = cli.say(f'move 1 to "{notes / "Mine"}"')
    assert waiting["kind"] == "TaskPreviewOutcome"
    made = desktop.call("ask", text=f'create folder "{notes / "Kept"}"')["open"]
    desktop.call("approve", view_id=made["id"], token=made["token"])
    asked = desktop.call("ask", text=f'create folder "{notes / "Dropped"}"')["open"]

    assert desktop.call("clear")["closed"] == [asked["id"]]
    assert desktop.run("[c.latest(), c.pending_confirmation(), c._turn_log]") == [None, None, []]
    desktop.call("approve", error=True, view_id=asked["id"], token=asked["token"])
    assert cli.run("c.pending_confirmation()") == "task" and cli.run("c.latest().search_text") == "raft consensus"
    assert cli.say("yes")["kind"] == "TaskReportOutcome" and (notes / "Mine" / "raft.txt").exists()
    assert len(desktop.call("history")) == 2 and not (notes / "Dropped").exists()

    desktop.call("rename_workspace", name="Renamed")
    assert cli.run("c.active_workspace().name") == "Renamed"
    left = desktop.call("remove_workspace_now", token=desktop.call("remove_workspace")["token"])
    assert left["active"] is None and cli.run("c.active_workspace()") is None
    assert (notes / "kalman.txt").exists()


def names(front_end: FrontEnd, text: str) -> list[str]:
    if front_end.kind == "cli":
        said = front_end.say(text)["text"]
        return sorted(n for n in ("kalman.txt", "raft.txt", "bread.md") if n in said)
    return sorted(row["name"] for row in front_end.call("search", text=text)["rows"])


@pytest.mark.parametrize("remover", ["cli", "desktop"])
def test_removing_a_workspace_in_one_leaves_what_others_need_the_shared_rules_and_undo(remover, opened, notes, tmp_path, syami_home):
    cli, desktop = opened("cli"), opened("desktop")
    desktop.call("create_workspace", name="First", paths=[str(notes)])
    ready(cli, 3)
    desktop.call("create_workspace", name="Second", paths=[str(notes)])
    cli.say("/workspaces use First")
    assert cli.say(f'/exclude add -w "{notes / "bread.md"}"')["kind"] == "ExclusionsOutcome"
    cli.say("/exclude add *.tmp")
    cli.say("raft consensus")
    cli.say(f'move 1 to "{tmp_path / "Notes" / "Moved"}"')
    assert cli.say("yes")["kind"] == "TaskReportOutcome" and (notes / "Moved" / "raft.txt").exists()
    until(lambda: rows(syami_home, "SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND path LIKE '%moved%'")[0][0] == 1, "re-read")
    assert "bread.md" not in names(cli, "bread flour")
    assert "bread.md" in names(desktop, "bread flour")

    if remover == "cli":
        assert "Its own rule for files to leave out goes with it" in cli.say("/workspaces remove First")["text"]
        cli.say("yes")
    else:
        first = next(w["id"] for w in desktop.call("overview")["workspaces"] if w["name"] == "First")
        desktop.call("use_workspace", workspace_id=first)
        asked = desktop.call("remove_workspace")
        assert "Its own rule" in asked["rules"]
        desktop.call("remove_workspace_now", token=asked["token"])
    assert rows(syami_home, "SELECT name FROM workspaces") == [("Second",)]
    assert [r[0] for r in rows(syami_home, "SELECT pattern FROM user_exclusions")] == ["*.tmp"]
    assert rows(syami_home, "SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL")[0][0] == 3
    for front_end in (cli, desktop):
        until(lambda: front_end.run("c.active_workspace().name if c.active_workspace() else None") == "Second", "moved on")  # noqa: B023
        assert "bread.md" in names(front_end, "bread flour")
    # A change made in the removed workspace is still in the history, and undone from the other interface.
    other = desktop if remover == "cli" else cli
    if other is desktop:
        view = desktop.call("undo", task=desktop.call("history")[0]["task"])["open"]
        desktop.call("approve", view_id=view["id"], token=view["token"])
    else:
        cli.say("/undo")
        cli.say("yes")
    assert (notes / "raft.txt").exists() and rows(syami_home, "PRAGMA integrity_check") == [("ok",)]


def test_a_workspace_renamed_or_removed_while_the_other_has_a_preview_waiting(opened, notes, tmp_path):
    cli, desktop = opened("cli"), opened("desktop")
    desktop.call("create_workspace", name="Study", paths=[str(notes)])
    ready(cli, 3)
    cli.say("raft consensus")
    assert cli.say(f'move 1 to "{notes / "A"}"')["kind"] == "TaskPreviewOutcome"
    desktop.call("rename_workspace", name="Renamed")
    assert cli.say("yes")["kind"] == "TaskReportOutcome" and (notes / "A" / "raft.txt").exists()
    cli.say("kalman prediction")
    assert cli.say(f'move 1 to "{notes / "B"}"')["kind"] == "TaskPreviewOutcome"
    desktop.call("remove_workspace_now", token=desktop.call("remove_workspace")["token"])
    said = cli.say("yes")
    moved, stayed = (notes / "B" / "kalman.txt").exists(), (notes / "kalman.txt").exists()
    assert moved is not stayed and moved is (said["kind"] == "TaskReportOutcome")
    assert (notes / "bread.md").exists() and cli.run("c.active_workspace()") is None
