"""The desktop's page in a real (hidden) Edge window, over a temporary workspace: the whole path from a search to an
approved change, and that nothing connects to the network. Skipped where Edge is not installed."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import threading
import time

import pytest

from syami.application.session.coordinator import SessionCoordinator
from syami.application.tasks.service import TaskService
from syami.interface.desktop import settings
from syami.interface.desktop.bridge import Bridge
from syami.interface.desktop.service import DesktopSession
from syami.interface.desktop.window import Window, WindowUnavailable, edge_path
from tests.search_env import SearchEnv
from tests.task_env import make_env

try:
    edge_path()
except WindowUnavailable:
    pytest.skip("Microsoft Edge is not installed", allow_module_level=True)


class NoLauncher:
    def open(self, path):
        raise AssertionError("nothing is opened here")

    show_in_explorer = open


class App:
    def __init__(self, tmp_path, home, flags=("--headless=new",), asked=True):
        settings.save({"model_asked": asked})  # the first start's question covers the page until it is answered
        self.env = env = SearchEnv(tmp_path / "files", home / "syami.db")
        for i in range(3):
            env.write(f"Notes/kalman_{i}.md", f"the kalman filter predicts then corrects, part {i}")
        env.write("Notes/a &lt;b&gt; 'x' onload=.txt", "a hostile looking name")
        env.write("Archive/raft.txt", "raft consensus elects a leader")
        env.index()
        coordinator = SessionCoordinator(env.db, embedder=env.embedder, background=False,
                                         tasks=TaskService(env.db, make_env(tmp_path)), launcher=NoLauncher())
        self.session, self.bridge = DesktopSession(coordinator), None
        self.session.start()
        self.window = Window(flags=flags)
        self.bridge = Bridge(self.session, self.window.send)
        self.window.load(lambda text: self.bridge.receive(text))
        self.until("S.overview")
        self.opened_on = self.js("S.on")
        self.js("go('home')")  # into the workspace, as a click on it does

    def js(self, code):
        reply = self.window.call("Runtime.evaluate", {"expression": code, "returnByValue": True, "awaitPromise": True})
        assert "exceptionDetails" not in reply, reply["exceptionDetails"]
        return reply["result"].get("value")

    def until(self, condition, seconds=15.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                if self.js(f"!!({condition})"):
                    return
            except (AssertionError, OSError):
                pass  # the page is loading
            time.sleep(0.05)
        raise AssertionError(f"never true: {condition}")

    def close(self):
        if self.bridge is not None:
            self.bridge.close()
        self.window.close()
        self.session.close()


@pytest.fixture
def app(tmp_path, syami_home):
    app = App(tmp_path, syami_home)
    yield app
    app.close()


def test_from_a_search_to_an_approved_move(app):
    root = app.env.root
    app.js("find('kalman filter')")
    app.until("tab().kind === 'search'")
    assert app.js("document.querySelectorAll('.body .tr').length") >= 3
    app.js("attachTab(tab())")
    app.until("S.attached.length")
    target = json.dumps(f'move these to "{root / "Research"}"')
    app.js(f"send({target})")
    app.until("tab().kind === 'preview' && !S.busy")
    assert app.js("S.attached.length") == 0  # an attachment is used once
    assert not (root / "Research").exists()
    assert app.js("document.querySelector('.to-row input').value") == "Research" and app.js("document.querySelector('.name small').textContent") == "new folder"
    assert app.js("[...document.querySelectorAll('.ticks li.on')].map(e => e.textContent)") == [f"kalman_{i}.md" for i in range(3)]
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    assert sorted(p.name for p in (root / "Research").iterdir()) == [f"kalman_{i}.md" for i in range(3)]


def test_names_are_shown_as_text_and_the_page_runs_no_other_script(app):
    app.js("openList('group', {key: 'text'})")
    app.until("tab().kind === 'list'")
    assert "a &lt;b&gt; 'x' onload=.txt" in app.js("[...document.querySelectorAll('.body .nm span')].map(e => e.textContent)")
    assert app.js("(() => { const s = document.createElement('script'); s.textContent = 'window.bad = 1'; "
                  "document.body.append(s); return window.bad === undefined; })()")
    assert app.js("fetch('https://example.com').then(() => 'reached', () => 'blocked')") == "blocked"


def test_a_page_that_is_not_syamis_is_left_and_not_listened_to(app, tmp_path):
    other = tmp_path / "other.html"
    other.write_text("<script>window.syamiSend && syamiSend('{\"id\":1,\"method\":\"history\"}')</script>", encoding="utf-8")
    calls = []
    receive = app.bridge.receive
    app.bridge.receive = lambda text: (calls.append(json.loads(text)["method"]), receive(text))
    app.window.call("Page.navigate", {"url": other.as_uri()})
    app.until("typeof S === 'object' && S.overview")
    assert "history" not in calls


def test_edge_gets_a_second_try(syami_home, monkeypatch):
    """The owner saw "did not answer" once on a busy computer; opening Syami again worked (2026-12-29)."""
    attach, tries = Window._attach, []

    def slow(self):
        tries.append(self)
        if len(tries) == 1:
            raise TimeoutError("no page")
        attach(self)
    monkeypatch.setattr(Window, "_attach", slow)
    window = Window.opened(flags=("--headless=new",))
    try:
        assert len(tries) == 2 and tries[1] is window and not window.closed.is_set()
        assert tries[0]._process.poll() is not None, "the first one is gone"
    finally:
        window.close()
    monkeypatch.setattr(Window, "_attach", lambda self: (_ for _ in ()).throw(TimeoutError("no page")))
    with pytest.raises(WindowUnavailable, match="did not answer"):
        Window.opened(flags=("--headless=new",))


def test_the_window_leaves_no_profile_behind(tmp_path, syami_home):
    app = App(tmp_path, syami_home)
    assert list((syami_home / "desktop-window").iterdir())
    app.close()
    assert app.window.closed.wait(5) and not list((syami_home / "desktop-window").iterdir())


def test_a_profile_file_still_in_use_for_a_moment_is_removed_too(tmp_path, syami_home):
    """Edge's helper processes end a little after the window's own, and Windows keeps their files until then."""
    app = App(tmp_path, syami_home)
    held = open(app.window._profile / "held", "w")
    process = app.window._process
    threading.Thread(target=lambda: (process.wait(20), time.sleep(1), held.close()), daemon=True).start()
    app.close()
    assert not list((syami_home / "desktop-window").iterdir())


CONNECTIONS = r"""$p=@(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object {$_.CommandLine -like '*PROFILE*'} |
ForEach-Object {[int]$_.ProcessId}); "processes $($p.Count)"; Get-NetTCPConnection -ErrorAction SilentlyContinue |
Where-Object {$p -contains [int]$_.OwningProcess -and $_.RemotePort -ne 0} | ForEach-Object {"$($_.RemoteAddress):$($_.RemotePort)"}"""


def test_nothing_connects_to_the_network(tmp_path, syami_home):
    """Edge's own services too, not only the page. In a normal window (out of sight): a headless one starts fewer."""
    app = App(tmp_path, syami_home, flags=("--window-position=-32000,-32000",))
    try:
        for _ in range(3):  # Edge's sign-in used to connect 2 to 4 seconds after the start
            time.sleep(2)
            script = CONNECTIONS.replace("PROFILE", app.window._profile.name)
            lines = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                                   timeout=60).stdout.split("\n")
            assert int(lines[0].split()[1]) > 0
            assert [line.strip() for line in lines[1:] if line.strip()] == []
    finally:
        app.close()


def test_the_pages_first_message_is_never_missed(syami_home):
    """The page asks for its contents once. However late Syami starts to listen, that message must arrive."""
    window, first = Window(flags=("--headless=new",)), []
    try:
        time.sleep(1.0)  # long enough for a page loaded too early to have asked already
        window.load(first.append)
        end = time.monotonic() + 15
        while not first and time.monotonic() < end:
            time.sleep(0.02)
        assert first and json.loads(first[0])["method"] == "start"
    finally:
        window.close()


def test_what_a_terminal_changes_appears_without_touching_the_window(app, tmp_path):
    """Another interface on the same data: its workspace, exclusion and history show up by themselves, and the window
    stays in the workspace open in it."""
    more = tmp_path / "More"
    more.mkdir()
    terminal = SessionCoordinator(app.env.db, embedder=app.env.embedder, background=False, vision=None,
                                  tasks=TaskService(app.env.db, make_env(tmp_path)))
    terminal.start()
    try:
        name = app.js("S.overview.active.name")
        app.js("guard(call('group', {key: 'markdown'}).then(v => { put(v); go(v.id); }))")
        app.until("tab().rows && tab().rows.length === 3")
        terminal.handle(terminal.route(f'/exclude add "{app.env.root / "Notes" / "kalman_1.md"}"'))
        app.until("tab().rows.length === 2")
        app.js("S.history = null, local('history', 'History')")
        app.until("S.history && S.history.length === 0")
        terminal.handle(terminal.route(f'create folder "{tmp_path / "Made"}"'))
        terminal.handle(terminal.route("yes"))
        app.until("S.history && S.history.length === 1")
        terminal.create_workspace("From the terminal", [str(more)])
        app.until("document.getElementById('left').textContent.includes('From the terminal')")
        assert app.js("S.overview.active.name") == name and app.js("S.on") == "history"
    finally:
        terminal.shutdown()


def test_the_clear_button_starts_a_new_conversation(app):
    root = app.env.root
    app.js("openList('group', {key: 'markdown'})")
    app.until("tab().kind === 'list'")
    app.js("choose(tab(), 0, 'one')")
    app.js("choose(tab(), 1, 'toggle')")
    app.js("send('move these to " + json.dumps(str(root / "Research"))[1:-1].replace("\\", "\\\\") + "')")
    app.until("tab().kind === 'preview' && !S.busy")
    app.js("document.getElementById('fresh').click()")
    app.until("!S.busy && !S.log.length")
    assert app.js("S.tabs.map(t => t.kind).join()") == "home,list" and app.js("tab().kind") == "home"
    assert "withdrawn" in app.js("document.getElementById('toast').textContent")
    app.js("go(S.tabs[1].id)")
    assert app.js("picked(tab()).length") == 0 and "R1" not in app.js("document.getElementById('view').textContent")
    assert "All of " in app.js("document.getElementById('context').textContent")
    app.js("send('yes')")
    app.until("!S.busy && S.log.length === 2")
    app.js("send('delete these')")
    app.until("!S.busy && S.log.length === 4")
    assert app.js("S.log[3].which.options.length") == 1 and app.js("tab().kind") != "preview"
    assert not (root / "Research").exists() and len(list((root / "Notes").iterdir())) == 4


FOCUS = "(e => e === document.body ? 'nowhere' : e.id || e.getAttribute('aria-label') || e.textContent)(document.activeElement)"


def _press(app, key, code=None):
    codes = {"Enter": 13, "ArrowRight": 39, "ArrowLeft": 37, "Delete": 46, "ArrowDown": 40}
    for kind in ("keyDown", "keyUp"):
        app.window.call("Input.dispatchKeyEvent", {"type": kind, "key": key, "code": key, "windowsVirtualKeyCode": codes[key],
                                                   **({"text": "\r"} if key == "Enter" and kind == "keyDown" else {})})


def test_the_keyboard_never_loses_its_place(app):
    app.js("document.querySelector('.pile').focus()")
    _press(app, "Enter")
    app.until("tab().kind === 'list'")
    assert app.js(FOCUS) == "view"  # the next Tab goes to the first thing in the new tab
    app.js("choose(tab(), 0, 'one'); document.querySelector('#picked .full').focus()")
    _press(app, "Enter")
    app.until("S.attached.length")
    assert app.js(FOCUS) == "say"
    app.js("document.querySelector('.chip .x').focus()")
    _press(app, "Enter")
    app.until("!S.attached.length")
    assert app.js(FOCUS) == "say"
    app.js("local('settings', 'Settings')")
    app.js("[...document.querySelectorAll('.seg button')].find(b => b.textContent === 'Light').focus()")
    _press(app, "Enter")
    app.until("S.settings.mode === 'light'")
    assert app.js(FOCUS) == "Light"
    app.js("document.getElementById('tab-settings').focus()")
    _press(app, "ArrowLeft")
    app.until("tab().kind === 'list'")
    assert app.js(FOCUS) == app.js("'tab-' + S.on")
    _press(app, "Delete")
    app.until("S.tabs.map(t => t.kind).join() === 'home,settings'")
    assert app.js(FOCUS) == "tab-settings"



def test_a_closed_list_stays_closed_when_its_late_answer_arrives(app, monkeypatch):
    """Going to a list asks for it again. Closed before the answer came, the tab was put back by it."""
    app.js("document.querySelector('.pile').click()")
    app.until("tab().kind === 'list'")
    app.js("window.list = S.on; local('settings', 'Settings')")
    show, answered = app.session.show, []

    def slowly(view_id):
        time.sleep(0.5)
        answered.append(view_id)
        return show(view_id)
    monkeypatch.setattr(app.session, "show", slowly)
    app.js("go(window.list); window.asked = refresh(tab()); close(window.list); window.asked")  # until it was answered
    assert answered and app.js("S.tabs.map(t => t.kind).join()") == "home,settings"


def test_text_being_typed_survives_a_redraw_but_stays_in_its_tab(app):
    app.js("focusSearch(); document.getElementById('q').value = 'half a tho'; draw()")
    assert app.js("document.getElementById('q').value") == "half a tho" and app.js(FOCUS) == "q"
    app.js("find('kalman filter')")
    app.until("tab().kind === 'search'")
    app.js("focusSearch(); document.getElementById('q').value = 'half a tho'; go('home')")
    assert app.js("document.getElementById('q').value") == ""


def test_a_screen_reader_hears_only_the_new_answer_and_finds_names_for_everything(app):
    app.js("send('thanks')")
    app.until("!S.busy && S.log.length === 2")
    app.js("window.first = document.getElementById('log').children[1]; send('thanks')")
    app.until("!S.busy && S.log.length === 4")
    assert app.js("document.getElementById('log').children[1] === window.first && window.first.isConnected")
    app.js("find('kalman filter')")
    app.until("tab().kind === 'search'")
    nodes = [n for n in app.window.call("Accessibility.getFullAXTree")["nodes"] if not n.get("ignored")]
    roles = [n["role"]["value"] for n in nodes]
    assert roles.count("gridcell") >= 4 and "tabpanel" in roles
    assert [n for n in nodes if n["role"]["value"] in ("button", "textbox", "tab") and not n.get("name", {}).get("value")] == []


def test_a_workspace_is_renamed_and_removed_in_the_settings(app):
    app.js("local('settings', 'Settings')")
    app.js("document.querySelector('[aria-label^=\"Settings of\"]').click()")
    app.until("document.querySelector('[aria-label=\"Workspace name\"]')")
    app.js("const field = document.querySelector('[aria-label=\"Workspace name\"]'); field.value = 'Study'; field.form.requestSubmit()")
    app.until("active().name === 'Study'")
    app.js("removeWorkspace()")
    app.until("document.getElementById('ask')")
    app.js("document.querySelector('#ask button').click()")  # "Keep it"
    app.js("send('yes')")
    app.until("!S.busy && S.log.length === 2")
    assert app.js("S.overview.workspaces.length") == 1
    app.js("removeWorkspace()")
    app.until("document.getElementById('ask')")
    app.js("document.querySelectorAll('#ask button')[1].click()")
    app.until("!S.overview.active && document.getElementById('view').textContent.includes('Choose folders')")
    assert len(list((app.env.root / "Notes").iterdir())) == 4


def test_the_next_window_opens_at_the_last_size_and_fits_the_screen(tmp_path, syami_home):
    from syami.interface.desktop import settings
    from syami.interface.desktop.__main__ import _remember
    from syami.interface.desktop.window import _fitting

    app = App(tmp_path, syami_home, flags=("--window-position=-32000,-32000",))
    before = settings.settings_path().read_text(encoding="utf-8")
    try:
        first = app.window.shape()
        assert first is not None and abs(first[0] - _fitting((1280, 820))[0]) <= 2 and not first[2]
        assert _remember(first, first) == first and settings.settings_path().read_text(encoding="utf-8") == before
        shown = app.window.call("Browser.getWindowForTarget", {"targetId": app.window._target}, page=False)["windowId"]
        app.window.call("Browser.setWindowBounds", {"windowId": shown, "bounds": {"width": 900, "height": 640}}, page=False)
        end = time.monotonic() + 10
        while app.window.shape() == first and time.monotonic() < end:
            time.sleep(0.05)
        _remember(app.window.shape(), first)
        saved = settings.load()
        assert abs(saved["window_width"] - 900) <= 2 and abs(saved["window_height"] - 640) <= 2
        _remember((1600, 900, True), first)
        saved = settings.load()
        assert saved["maximized"] and saved["window_width"] < 1000  # the size to go back to is kept
    finally:
        app.close()
    assert app.window.shape() is None
    assert max(_fitting((100_000, 100_000))) < 100_000


def _press_close(app):
    app.window._quietly("Page.close", {})  # as the window's own X: the page is asked first


def test_closing_while_files_are_indexed_asks_and_no_keeps_the_window(app, monkeypatch):
    from syami.interface.desktop import service

    monkeypatch.setattr(app.session.coordinator, "closing_state", lambda: "indexing")
    app.session.on_leave = app.window.end
    app.js("poll()")
    app.until("S.status.indexing")
    _press_close(app)
    app.until("document.querySelector('#ask[open]')")
    words = app.js("document.querySelector('#ask').textContent")
    assert "What should happen to it when Syami closes?" in words and "It goes on from there when you open Syami again" in words
    assert app.js("[...document.querySelectorAll('#ask button b')].map(b => b.textContent)") == [
        "Keep Syami open", "Continue indexing in the background and exit", "Stop indexing and exit"]
    assert app.js("document.activeElement.textContent").startswith("Keep Syami open")  # Enter alone never exits
    app.js("document.querySelectorAll('#ask button')[0].click()")
    app.until("!document.querySelector('#ask[open]')")
    assert not app.window.closed.wait(1) and not app.session.left
    started = []
    monkeypatch.setattr(service, "continue_in_background", lambda: started.append(1) or True)
    _press_close(app)
    app.until("document.querySelector('#ask[open]')")
    app.js("document.querySelectorAll('#ask button')[1].click()")
    assert app.window.closed.wait(10) and started == [1] and app.session.left


def _indexing(app, monkeypatch):
    monkeypatch.setattr(app.session.coordinator, "closing_state", lambda: "indexing")
    app.session.on_leave = app.window.end
    app.js("poll()")
    app.until("S.status.indexing")


def test_stopping_the_indexing_closes_the_window_and_starts_nothing(app, monkeypatch):
    from syami.interface.desktop import service

    def never():
        raise AssertionError("started")
    monkeypatch.setattr(service, "continue_in_background", never)
    _indexing(app, monkeypatch)
    _press_close(app)
    app.until("document.querySelector('#ask[open]')")
    app.js("document.querySelectorAll('#ask button')[2].click()")
    assert app.window.closed.wait(10) and app.session.left


def test_the_close_button_asks_at_once_every_time_while_syami_is_busy(app, monkeypatch):
    """The question waits for no answer from the session, which may be behind other work, and a late one never brings an
    answered question back."""
    _indexing(app, monkeypatch)
    real = app.session.status
    monkeypatch.setattr(app.session, "status", lambda: time.sleep(1.5) or real())
    app.js("clearTimeout(polling)")
    for _ in range(4):
        _press_close(app)
        pressed = time.monotonic()
        app.until("document.querySelector('#ask[open]')")
        assert time.monotonic() - pressed < 1.0
        _press_close(app)  # again while it is asked: still the one question
        app.js("window.first = document.querySelector('#ask')")
        app.js("document.querySelectorAll('#ask button')[0].click()")
        assert app.js("document.querySelectorAll('#ask[open]').length") == 0
    time.sleep(3.5)
    assert app.js("document.querySelectorAll('#ask[open]').length") == 0
    assert not app.window.closed.is_set() and not app.session.left and app.js("S.leaving") is not True


def test_pressing_close_again_while_the_background_starts_waits_for_it(app, monkeypatch):
    from syami.interface.desktop import service

    ready, started = threading.Event(), []
    monkeypatch.setattr(service, "continue_in_background", lambda: started.append(1) or ready.wait(20))
    _indexing(app, monkeypatch)
    _press_close(app)
    app.until("document.querySelector('#ask[open]')")
    app.js("document.querySelectorAll('#ask button')[1].click()")
    _press_close(app)
    _press_close(app)
    assert not app.window.closed.wait(1.5) and app.js("document.querySelectorAll('#ask[open]').length") == 0
    ready.set()
    assert app.window.closed.wait(10) and started == [1] and app.session.left


def test_after_a_failed_move_to_the_background_the_window_can_be_closed_again(app, monkeypatch):
    from syami.interface.desktop import service

    monkeypatch.setattr(service, "continue_in_background", lambda: False)
    _indexing(app, monkeypatch)
    _press_close(app)
    app.until("document.querySelector('#ask[open]')")
    app.js("document.querySelectorAll('#ask button')[1].click()")
    app.until("document.querySelector('#toast').textContent.includes('stays open')")
    _press_close(app)
    app.until("document.querySelector('#ask[open]')")
    assert not app.window.closed.is_set()


def test_a_new_workspace_shows_what_it_leaves_out_and_the_settings_keep_the_two_kinds_apart(app, tmp_path):
    folder = tmp_path / "shelf"
    for name in ("in/a.txt", "out/b.txt"):
        (folder / name).parent.mkdir(parents=True)
        (folder / name).write_text("shelf", "utf-8")
    app.session.exclude("*.bak", here=False)
    app.session._pick, app.session._pick_left_out = lambda _: [str(folder)], lambda kind, start: [str(folder / "out")]
    press = "[...document.querySelectorAll('#view button')].find(b => b.textContent.startsWith('%s')).click()"
    app.js("local('create', 'New workspace')")
    app.until("document.querySelector('#view form')")
    assert "Leave anything out" not in app.js("$('view').textContent")
    app.js(press % "Choose folders")
    app.until("$('view').textContent.includes('Leave anything out?') && $('view').textContent.includes('Optional.') && $('view').textContent.includes('*.bak')")
    app.js(press % "Leave out folders")
    app.until("S.draft.out.length === 1")
    app.js("document.querySelector('[aria-label^=\"Don’t include\"]').click()")  # the folder goes, and what was left out of it
    assert app.js("S.draft.out.length + S.draft.folders.length") == 0
    app.js(press % "Choose folders")
    app.until("S.draft.folders.length === 1")
    app.js(press % "Leave out folders")
    app.until("S.draft.out.length === 1")
    app.js("S.draft.name = 'Shelf'; draw()")
    app.js("local('settings', 'Settings')")  # what is left out everywhere is changed there, and the form shows it
    app.until("S.rules && $('view').textContent.includes('*.bak')")
    app.js("document.querySelector('[aria-label=\"Pattern to leave out\"]').value = '*.old'")
    app.js("document.querySelector('[aria-label=\"Pattern to leave out\"]').form.requestSubmit()")
    app.until("S.rules.some(r => r.text === '*.old' && r.everywhere && !r.here)")
    app.js("local('create', 'New workspace')")
    app.until("$('view').textContent.includes('*.old')")
    app.js(press % "Create workspace")
    app.until("active() && active().name === 'Shelf'")
    app.js("S.rules = null; S.rulesAsked = false; local('settings', 'Settings')")
    app.until("$('view').textContent.includes('*.bak') && S.about && S.rules")
    section = "[...document.querySelectorAll('#view .sec')].find(s => s.querySelector('h2').textContent.startsWith('%s')).textContent"
    everywhere = app.js(section % "Left out of every workspace")
    app.js("workspacePage(active())")
    app.until("$('view').textContent.includes('Left out of Shelf') && tab().data")
    here = app.js(section % "Left out of Shelf")
    assert str(folder / "out") in here and "*.bak" not in here
    assert "*.bak" in everywhere and str(folder / "out") not in everywhere


def test_closing_with_nothing_to_index_asks_nothing(app):
    _press_close(app)
    assert app.window.closed.wait(10)


def test_the_window_opens_on_syamis_home_and_a_workspace_is_entered_by_choice(app):
    assert app.opened_on == "den"
    app.js("go('den')")
    assert app.js("document.querySelector('.start h1').textContent") in app.js("Object.values(WORDS).flat().map(w => w[0])")
    assert app.js("getComputedStyle(document.getElementById('right')).display") == "none"  # nothing to ask about yet
    app.js("document.querySelector('.doors button').click()")
    assert app.js("tab().title") == "My folders" and app.js("!!document.querySelector('.stats')")
    app.js("local('history', 'History'); go('den'); poll()")
    time.sleep(.3)
    assert app.js("S.on") == "den"  # nothing in the background leads away from it
    assert app.js("S.tabs.map(t => t.kind).join()") == "home,history"  # and the workspace's tabs are kept


def test_the_bar_counts_what_can_be_searched_and_the_unreadable_number_looks_like_the_others(app, tmp_path):
    bar = "document.querySelector('#bar span').textContent"
    (tmp_path / "Empty").mkdir()
    first = app.js("S.overview.active.id")
    app.session.create_workspace("Empty", [str(tmp_path / "Empty")])
    app.session.use_workspace(first)
    with sqlite3.connect(app.env.db) as db:
        db.execute("UPDATE documents SET processing_status = 'failed', content_state = NULL WHERE filename = 'raft.txt'")
    app.js("poll()")
    app.until("S.overview.ready === 4 && S.overview.workspaces.length === 2")
    app.js("go('den')")
    assert "Getting ready" not in app.js("document.querySelector('#bar').textContent")  # said only until the page is there
    assert app.js(bar) == "2 workspaces, 4 files ready to search"
    app.js("go('home')")
    assert app.js(bar).startswith("5 files, checked ")  # the number the overview gives
    assert "read" not in app.js("document.querySelector('#bar').textContent")
    look = ("(s => ['fontSize', 'fontWeight', 'color', 'fontFamily', 'textDecorationLine'].map(k => getComputedStyle(s)[k]).join())"
            "(document.querySelector('.stats %s'))")
    assert app.js(look % "button") == app.js(look % "div") and app.js(look % "button b") == app.js(look % "div b")
    assert app.js("new Set([...document.querySelectorAll('.stats b')].map(e => Math.round(e.getBoundingClientRect().bottom))).size") == 1
    app.js("document.querySelector('.stats button').click()")
    app.until("tab().kind === 'list'")
    assert app.js("tab().rows.map(r => r.name).join()") == "raft.txt"


def test_the_dragon_opens_the_assistant_again(app):
    app.js("document.querySelector('.tools .ic').click()")
    assert app.js("getComputedStyle(document.getElementById('right')).display") == "none"
    button = "document.querySelector('.tools .ask')"
    assert app.js(f"[{button}.textContent, {button}.getAttribute('aria-label'), !!{button}.querySelector('img')].join()") == ",Ask Syami,true"
    app.js(f"{button}.click()")
    assert app.js("getComputedStyle(document.getElementById('right')).display") != "none"
    assert app.js("!document.querySelector('.tools .ask')")


TREE = "[...document.querySelectorAll('.body .tr')].map(e => e.getAttribute('aria-level') + ' ' + e.querySelector('.nm').textContent)"


PLACES = """(names => names.map(n => { const r = document.querySelector(n).getBoundingClientRect(); return [n, Math.round(r.x), Math.round(r.y), Math.round(r.width)]; }))"""


@pytest.mark.parametrize("ask, done, parts", [
    ("openList('folder', {path: active().folders[0].path}, 'F')", "tab().tree", ["#view h1", "#view .soft", ".fl", ".th", "#table .dir"]),
    ("find('kalman')", "tab().kind === 'search'", ["#view h1", "#view .soft", "#view .best", ".fl", ".th"])])
def test_what_waits_has_the_shape_of_what_comes(app, ask, done, parts):
    """The placeholders were narrower than the page after them, so everything jumped (2026-12-31)."""
    app.js("window.real = call; call = async (...a) => { const r = await real(...a); if (['folder', 'search'].includes(a[0])) await new Promise(go => window.go_ = go); return r; }; 0")
    app.js(f"void ({ask})")
    app.until("window.go_ && document.querySelector('#table .sk')")
    waiting = app.js(f"{PLACES}({json.dumps(parts)})")
    app.js("go_(); 0")
    app.until(f"{done} && !document.querySelector('#table .sk')")
    now = app.js(f"{PLACES}({json.dumps(parts)})")
    assert all(a[0] == b[0] and max(abs(x - y) for x, y in zip(a[1:], b[1:])) <= 2 for a, b in zip(waiting, now)), (waiting, now)


def test_the_window_has_its_saved_measures_before_syami_answers(app):
    app.js("window.kept = [S.overview, S.settings]; S.overview = null; S.on = 'den'; look(); drawLeft(); $('view').replaceChildren(denView()); 0")
    before = app.js(f"{PLACES}(['#left', '#left .it', '.greet h1', '.fs.big', '.doors'])")
    app.js("S.overview = kept[0]; draw(); 0")
    assert app.js(f"{PLACES}(['#left', '#left .it', '.greet h1', '.fs.big', '.doors'])") == before


def test_a_folder_opens_as_folders_in_folders(app):
    app.js("document.querySelector('.it.sub').click()")
    app.until("tab().tree && document.querySelector('.dir')")
    assert app.js(TREE)[1:] == ["2 Archive", "2 Notes"]
    app.js("document.querySelectorAll('.dir')[1].click()")
    assert app.js(TREE)[1:] == ["2 Archive", "3 raft.txt", "2 Notes"]
    app.js("[...document.querySelectorAll('.pk button')].at(-1).click()")  # Select all in Notes, still folded
    assert app.js("picked(tab()).length") == 4
    app.js("attach(tab(), picked(tab()), false)")
    app.until("S.attached.length")
    assert app.js("S.attached[0].count") == 4
    app.js("t = tab(); t.filter = 'kalman_1'; draw()")
    assert app.js(TREE)[1:] == ["2 Notes", "3 kalman_1.md"]  # what matches, in its own folder
    app.js("t.filter = ''; t.at = 0; draw(); document.querySelector('.body .tr').focus()")
    for key in ("ArrowLeft", "ArrowRight", "ArrowRight", "ArrowRight"):
        app.js(f"document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {{key: '{key}', bubbles: true}}))")
    assert app.js("document.activeElement.textContent.includes('raft.txt')")


@pytest.mark.parametrize("wanted, names", [
    ("*.md", ["kalman_0.md", "kalman_1.md", "kalman_2.md"]), (".TXT archive", ["raft.txt"]), ("kalman_?.md 2", ["kalman_2.md"]),
    ("files\\\\archive", ["raft.txt"]), ('"a &lt;b&gt;"', ["a &lt;b&gt; 'x' onload=.txt"]), ("consensus", [])])
def test_the_filter_is_about_names_and_paths_only(app, wanted, names):
    app.js("openList('folder', {path: S.overview.active.folders[0].path})")
    app.until("tab().tree")
    app.js(f"tab().filter = '{wanted}'")
    assert sorted(app.js("shown(tab()).map(r => r.name)")) == names


def test_every_bar_of_the_chart_stands_on_the_same_line(app):
    app.js("S.overview.active.groups = [['a', 'PDFs', 9], ['b', 'Audio and video', 2], ['c', 'A name so long that it needs three lines', 1]]"
           ".map(([key, title, files]) => ({key, title, files})); draw()")
    for width in (1000, 1300, 1700):
        app.window.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 800, "deviceScaleFactor": 1.5, "mobile": False})
        assert app.js("new Set([...document.querySelectorAll('.pile .sheets')].map(e => e.getBoundingClientRect().bottom)).size") == 1
        assert app.js("new Set([...document.querySelectorAll('.pile > span')].map(e => e.getBoundingClientRect().top)).size") == 1


def test_the_dragon_can_be_carried_and_always_flies_home(app):
    app.js("document.hasFocus = () => true; document.getElementById('say').focus()")
    where = "(r => [r.x, r.y])(document.getElementById('dragon').getBoundingClientRect())"
    seat = app.js(where)
    x, y = seat[0] + 60, seat[1] + 60

    def mouse(kind, x, y, down=True):
        app.window.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "buttons": int(down), "clickCount": 1})
    for far in ((-400, -200), (3000, 3000)):  # inside the window, and let go outside it
        mouse("mousePressed", x, y)
        mouse("mouseMoved", x + far[0] / 2, y + far[1] / 2)
        mouse("mouseMoved", x + far[0], y + far[1])
        assert app.js(where) != seat and app.js("dragon.state") == "held"
        mouse("mouseReleased", x + far[0], y + far[1], False)
        app.until(f"JSON.stringify({where}) === JSON.stringify({json.dumps(seat)})", 5)
        assert app.js("document.activeElement.id") == "say"  # the chat box keeps the keyboard
    app.js("setting({dragon: false})")
    assert app.js("document.getElementById('dragon').offsetWidth") == 0


def test_the_logo_goes_home_and_the_page_draws_its_new_parts(app):
    app.js("document.querySelector('[title=Settings]').click()")
    app.until("document.querySelectorAll('.card').length === 4 && !document.querySelector('.parts:empty')")
    app.js("document.querySelector('.logo').click()")
    assert app.js("S.on") == "den"
    app.js("go('home')")
    app.until("document.querySelector('.piles')")
    text = app.js("document.body.textContent")
    assert "Each sheet" not in text and "Everything stays on this computer" not in text and "Another Syami window" not in text
    app.until("[...document.querySelectorAll('h2')].some(e => e.textContent === 'Themes')")
    assert app.js("document.querySelector('#dragon canvas').width") == 268


def test_settings_has_totals_a_gear_a_card_for_each_model_and_the_dragons_switches(app):
    app.js("local('settings', 'Settings')")
    app.until("S.about && S.language && document.querySelectorAll('.model').length === 2 && document.querySelector('.sums')")
    files = app.js("S.overview.workspaces[0].files")
    assert app.js("document.querySelector('.sums b').textContent") == str(files)
    # an installed language model has its switch in its own card, and what it says follows it
    card = "document.querySelector('.model')"
    app.js("S.about.search.find(l => l.pack === 'language').install = undefined; Object.assign(S.about.search.find(l => l.pack === 'language'), {state: 'Ready', tone: 'ok', note: ''});"
           "S.language = {installed: true, on: true, words: 'Ready.'}; draw()")
    assert app.js(card + ".querySelector('.get p').textContent") == "Installed" and app.js(card + ".querySelector('[aria-pressed=true]').textContent") == "On"
    app.js("Object.assign(S.about.search.find(l => l.pack === 'language'), {state: 'Turned off', tone: 'off'}); S.language.on = false; draw()")
    assert app.js(card + ".querySelector('.get p').textContent") == "Turned off" and app.js(card + ".querySelector('[aria-pressed=true]').textContent") == "Off"
    # each place of the dragon by itself
    app.js("[...document.querySelectorAll('.pickone')].find(l => l.textContent === 'On the home page').click()")
    app.until("S.settings.dragon_home === false && S.settings.dragon === true")
    app.js("go('den')")
    assert app.js("getComputedStyle(document.querySelector('.perch')).display") == "none"
    app.js("go('settings'); document.querySelector('[aria-label^=\"Settings of\"]').click()")
    app.until("S.on.startsWith('ws') && document.querySelector('.card.wide .lead b')")
    assert app.js("document.querySelector('.card.wide .lead b').textContent") == "Up to date"


def test_the_page_is_known_however_the_drive_letter_is_written():
    from syami.interface.desktop.window import _same

    assert _same("file:///C:/A%20b/index.html#x", "file:///c:/A%20b/index.html")
    assert not _same("file:///C:/other.html", "file:///c:/A%20b/index.html")


# --- the menu of a tab ---------------------------------------------------------------------------------------------------

OPEN_MENU = ("document.querySelector('#tab-%s').parentElement.dispatchEvent(new MouseEvent('contextmenu', "
             "{bubbles: true, cancelable: true, clientX: 300, clientY: 20}))")
CHOOSE = "[...document.querySelectorAll('#tabmenu button')].find(b => b.textContent === '%s').click()"


@pytest.fixture
def tabs(app):
    """The overview, a list and a search, History and Settings; `menu(tab, choice)` as a right click and a click do, giving the tabs left."""
    for wait, job in (("tab().kind === 'list'", "openList('group', {key: 'text'})"), ("S.on === 'history'", "local('history', 'History')"),
                      ("S.on === 'settings'", "local('settings', 'Settings')"), ("tab().kind === 'search'", "find('kalman filter')")):
        app.js(job)
        app.until(wait)
    names = app.js("S.tabs.map(t => t.id)")
    assert len(names) == 5 and names[0].startswith("home") and names[3:] == ["history", "settings"]  # a workspace's tabs stay together

    def menu(tab, choice):
        app.js(OPEN_MENU % tab)
        app.js(CHOOSE % choice)
        assert not app.js("!!$('tabmenu')")
        return app.js("S.tabs.map(t => t.id)"), app.js("S.on")
    app.names, app.menu = names, menu
    return app


@pytest.mark.parametrize("on,choice,left,then", [
    (1, "Close tab", (0, 2, 3, 4), 2), (2, "Close tab", (0, 1, 3, 4), 4), (0, "Close tab", (1, 2, 3, 4), 2), (1, "Close other tabs", (1,), 1),
    (3, "Close tabs to the left", (3, 4), 3), (1, "Close tabs to the right", (0, 1), 1), (2, "Close all tabs", (), None)])
def test_the_menu_of_a_tab_closes_what_it_says(tabs, on, choice, left, then):
    names = tabs.names
    now, shown = tabs.menu(names[on], choice)
    assert now == [names[i] for i in left] and shown == ("den" if then is None else names[then])
    assert tabs.js("document.activeElement.id") == ("view" if then is None else "tab-" + shown)
    assert sorted(v for v in tabs.session._views) == sorted(n for n in now if n.startswith("v"))  # none is left behind


def test_only_the_user_closes_an_overview_and_its_workspace_opens_it_again(tabs):
    home = tabs.names[0]
    assert tabs.menu(home, "Close other tabs") == ([home], home)
    tabs.js("close(S.on)")
    assert tabs.js("S.tabs.length") == 0 and tabs.js("S.on") == "den"
    tabs.js("document.querySelector('#left .it').click()")
    assert tabs.js("S.on") == home and tabs.js("tab().title") == "My folders"


def test_the_tab_menu_works_with_the_keyboard_and_goes_away(tabs):
    key = "$('tabmenu').dispatchEvent(new KeyboardEvent('keydown', {key: '%s', bubbles: true, cancelable: true}))"
    tabs.js(OPEN_MENU % "history")
    assert tabs.js("document.activeElement.textContent") == "Close tab"
    tabs.js(key % "ArrowUp")
    assert tabs.js("document.activeElement.textContent") == "Close all tabs"
    tabs.js(key % "Escape")
    assert not tabs.js("!!$('tabmenu')") and tabs.js("document.activeElement.id") == "tab-" + tabs.names[2]
    tabs.js(OPEN_MENU % "history")
    tabs.js("$('view').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))")
    assert not tabs.js("!!$('tabmenu')") and tabs.js("S.tabs.length") == 5


def test_a_waiting_preview_may_be_closed_but_not_a_change_that_is_running(tabs, monkeypatch):
    tabs.js("attachTab(tab())")
    tabs.until("S.attached.length")
    tabs.js("send('add prefix old_')")
    tabs.until("tab().kind === 'preview' && !S.busy")
    preview = tabs.js("S.on")
    going, real = threading.Event(), tabs.session.approve
    monkeypatch.setattr(tabs.session, "approve", lambda **k: going.wait(10) and real(**k))
    tabs.js("document.querySelector('.acts .go').click()")
    tabs.until("tab().working")
    assert tabs.menu(preview, "Close all tabs") == ([preview], preview)
    assert "still making this change" in tabs.js("$('toast').textContent")
    going.set()
    tabs.until("tab().kind === 'report' && !S.busy && !tab().working")
    assert (tabs.env.root / "Notes" / "old_kalman_0.md").exists()
    tabs.js("undo(tab().task, false, S.on)")
    tabs.until("tab().kind === 'preview' && !S.busy")
    assert tabs.menu(preview, "Close all tabs") == ([], "den")  # the undo was only a preview
    assert "Nothing was changed" in tabs.js("$('toast').textContent") and (tabs.env.root / "Notes" / "old_kalman_0.md").exists()


# --- a change, from its yes to its undo --------------------------------------------------------------------------------------

def test_nothing_says_working_once_a_change_its_undo_or_a_failure_is_over(app, monkeypatch):
    quiet = "!S.busy && $('doing').textContent === '' && ![...document.querySelectorAll('button')].some(b => b.textContent === 'Working…')"
    app.js("find('kalman filter')")
    app.until("tab().kind === 'search'")
    app.js("attachTab(tab())")
    app.until("S.attached.length")
    app.js("send('add prefix old_')")
    app.until("tab().kind === 'preview' && " + quiet)
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && " + quiet)
    done = app.js("S.on")
    assert app.js("tab().title").startswith("Done: ")
    app.js("[...document.querySelectorAll('.vw button')].find(b => b.textContent === 'Undo').click()")
    app.until("tab().kind === 'preview' && S.on === '%s' && %s" % (done, quiet))
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && " + quiet)
    assert app.js("S.on") == done and app.js("tab().title").startswith("Undone: ")
    assert not app.js("[...document.querySelectorAll('.vw button, #log button')].some(b => b.textContent === 'Undo')")
    app.js("local('history', 'History')")
    app.until("S.history && S.history.length === 1")
    assert "Undone" in app.js("$('view').textContent")

    app.js("send('delete kalman_0.md')")
    app.until(quiet)
    app.js("openList('group', {key: 'text'})")
    app.until("tab().kind === 'list'")
    app.js("attachTab(tab())")
    app.until("S.attached.length")
    app.js("send('delete')")
    app.until("tab().kind === 'preview' && !S.busy")

    def broken(**k):
        raise RuntimeError("the disk went away")
    monkeypatch.setattr(app.session, "approve", broken)
    app.js("document.querySelector('.acts .go').click()")
    app.until("S.log[S.log.length - 1].error && " + quiet)


# --- the language model -------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("button,installs", [("Install model", 1), ("Skip for now", 0), ("Escape", 0)])
def test_the_first_start_asks_once_about_the_language_model(tmp_path, syami_home, monkeypatch, button, installs):
    started = []

    def install(self, pack="language", do="install"):
        started.append((pack, do))
        self._model = {"state": "working", "pack": pack, "name": "language model", "text": "Getting the files: 5 of 10 MB", "share": .5}
        return self._model
    monkeypatch.setattr(DesktopSession, "install_model", install)
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "no ollama"))  # a copy there would be used, not downloaded
    app = App(tmp_path, syami_home, asked=False)
    try:
        app.until("!!document.querySelector('#ask[open]')")
        said = app.js("$('ask').textContent")
        assert "Install the language model?" in said and "later in Settings" in said and "GB" in said
        if button == "Escape":
            for kind in ("keyDown", "keyUp"):
                app.window.call("Input.dispatchKeyEvent", {"type": kind, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27})
        else:  # Edge tells a covered or locked window nothing about a closed dialog: the answer must be kept without that
            app.js("document.addEventListener('close', e => e.stopImmediatePropagation(), true)")
            app.js("[...document.querySelectorAll('#ask button')].find(b => b.textContent === '%s').click()" % button)
        app.until("!document.querySelector('#ask[open]') && S.settings.model_asked")
        end = time.monotonic() + 5
        while not settings.load()["model_asked"] and time.monotonic() < end:
            time.sleep(0.02)
        assert settings.load()["model_asked"] and started == [("language", "install")] * installs
        app.js("local('settings', 'Settings')")  # nothing is blocked, and Settings has the same way
        app.until("S.about && !!document.querySelector('[data-pack=language]')")
        line = app.js("document.querySelector('[data-pack=language]').textContent")
        if installs:
            assert line.endswith("Stop") and "Not installed" not in app.js("document.querySelector('.model').textContent")
            assert app.js("getComputedStyle($('model')).display") == "none"  # said once on this page
            assert "5 of 10 MB" in line and "Installing the language model" in app.js("$('model').textContent")
            app.js("window.stops = [...document.querySelectorAll('#model button, [data-pack=language] button')]; window.stops[0].focus()")
            app.session._model = {**app.session._model, "text": "Getting the files: 7 of 10 MB", "share": .7}
            app.until("[$('model'), document.querySelector('[data-pack=language]')].every(e => e.textContent.includes('7 of 10 MB') && e.querySelector('.far i').style.width === '70%')")
            assert app.js("window.stops.length === 3 && window.stops.every(b => b.isConnected) && document.activeElement === window.stops[0]")
            app.session._model = {"state": "failed", "pack": "language", "name": "language model", "text": "No connection.", "share": None}
            app.until("$('model').textContent.includes('Try again')")
            assert "No connection." in app.js("document.querySelector('[data-pack=language]').textContent")
            app.session._model = {"state": "done", "pack": "language", "name": "language model", "text": "It is ready to use.", "share": None}
            app.js("poll()")
            app.until("$('model').textContent.includes('is installed')")
        else:
            assert line.startswith("Not installed") and "Install, " in line and app.js("$('model').textContent") == ""
            app.js("document.querySelector('[data-pack=language] button').click()")
            app.until("$('model').textContent.includes('5 of 10 MB')")
            assert started == [("language", "install")]
        app.js("window.before = true")
        app.window.call("Page.reload", {})
        app.until("!window.before && S.overview && S.settings.model_asked")
        assert not app.js("!!$('ask')")
    finally:
        app.close()


# --- scrolling ----------------------------------------------------------------------------------------------------------------------

def test_the_page_only_moves_up_and_down(app):
    """Nothing is wider than its place in any view, and the edges don't give way to a touchpad's sideways pull."""
    wide = """[document.documentElement, document.body, $('app'), $('view'), $('log')].filter(e => e.scrollWidth > e.clientWidth).map(e => e.id || e.tagName)"""
    for width in (1536, 1100, 700):
        app.window.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 700, "deviceScaleFactor": 1.25, "mobile": False})
        for job, there in (("go('home')", "tab().kind === 'home'"), ("local('settings', 'Settings')", "S.on === 'settings' && S.about"),
                           ("local('history', 'History')", "S.on === 'history' && S.history"), ("local('create', 'New workspace')", "S.on === 'create'"),
                           ("find('kalman filter')", "tab().kind === 'search'")):
            app.js(job)
            app.until(there)
            assert app.js(wide) == [], (width, job)
    assert set(app.js("[document.documentElement, document.body, $('view'), $('log'), $('left')].map(e => getComputedStyle(e).overscrollBehaviorX)")) == {"none"}


def test_the_sidebar_and_its_page_are_called_history(app):
    assert app.js("[...document.querySelectorAll('.lf .end .it')].map(b => b.textContent)") == ["History", "Settings"]
    app.js("document.querySelector('.lf .end .it').click()")
    app.until("S.on === 'history' && S.history")
    assert app.js("document.querySelector('.vw h1').textContent") == "History"


def test_no_goes_back_to_the_list_the_change_was_asked_for_in(app):
    app.js("openList('group', {key: 'text'})")
    app.until("isList(tab())")
    here = app.js("S.on")
    app.js("t = tab(); t.sel = new Set([t.rows[0].id]); draw(); send('move this to a folder called New')")
    app.until("document.querySelector('#log .cd .go') && !S.busy")
    assert app.js("S.on") == here  # one file: it is answered in the chat
    app.js("send('no')")
    app.until("!S.busy && !S.tabs.some(t => t.kind === 'preview')")
    assert app.js("S.on") == here and "Okay" in app.js("S.log.at(-1).text")


def test_a_folder_clicked_open_keeps_the_keyboard(app):
    app.js("document.querySelector('.it.sub').click()")
    app.until("tab().tree && document.querySelector('.dir')")
    where = app.js("(r => [r.left + 60, r.top + r.height / 2])(document.querySelectorAll('.dir')[1].getBoundingClientRect())")
    for kind in ("mousePressed", "mouseReleased"):
        app.window.call("Input.dispatchMouseEvent", {"type": kind, "x": where[0], "y": where[1], "button": "left", "clickCount": 1})
    app.until("document.querySelectorAll('.body .tr').length === 4")
    _press(app, "ArrowDown")
    assert app.js("document.activeElement.textContent.includes('raft.txt')")


def test_a_redraw_between_press_and_release_loses_no_click(app):
    app.js("openList('group', {key: 'text'})")
    app.until("isList(tab()) && document.querySelector('.body .tr')")
    x, y = app.js("(r => [r.left + 60, r.top + r.height / 2])(document.querySelector('.body .tr').getBoundingClientRect())")

    def mouse(kind):
        app.window.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})
    app.js("window.row = document.querySelector('.body .tr'); 0")
    mouse("mousePressed")
    app.js("refresh(tab()); 0")  # as the progress does every few seconds while files are read
    time.sleep(0.3)
    assert app.js("window.row.isConnected && tab().sel.size === 0")
    mouse("mouseReleased")
    app.until("tab().sel.size === 1 && !window.row.isConnected")  # chosen, and then drawn anew
    mouse("mousePressed")  # held for long: the page goes on
    app.js("refresh(tab()); 0")
    app.until("!held.length && !pressed", 3)
    mouse("mouseReleased")


def test_attached_files_stay_attached_when_the_instruction_is_refused(app):
    app.js("openList('group', {key: 'text'})")
    app.until("isList(tab())")
    app.js("t = tab(); attach(t, t.rows.slice(0, 2), false)")
    app.until("S.attached.length")
    app.js("send('move these three files to Archive')")
    app.until("!S.busy && S.log.length > 1")
    assert app.js("S.log.at(-1).error && S.attached[0].ids.length") == 2
    app.js("send('move these to Archive')")
    app.until("tab().kind === 'preview' && !S.busy")
    assert app.js("S.attached.length") == 0


def test_a_full_stack_of_a_type_stays_below_its_title_when_it_spreads(app):
    app.js("(()=>{ go('home'); active().groups[0].files = 153; draw(); })()")
    app.until("document.querySelector('.pile i')")
    lift = "(()=>{ const p = document.querySelector('.pile'), all = p.querySelectorAll('i'), top = all[0].getBoundingClientRect().top - p.querySelector('.sheets').getBoundingClientRect().top; return [all.length, top - ((all.length - 1) * 1.6 + 2)]; })()"
    sheets, room = app.js(lift)
    assert 8 <= sheets <= 10 and room > 0


def test_the_dragon_of_the_start_page_can_be_carried_and_flies_home(app):
    app.js("go('den')")
    place = "(r => [Math.round(r.left), Math.round(r.top)])(document.querySelector('.perch').getBoundingClientRect())"
    app.until("document.querySelector('.perch')")
    x, y = seat = app.js(place)

    def mouse(kind, x, y, held=1):
        app.window.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "buttons": held, "clickCount": 1})

    mouse("mousePressed", x + 60, y + 60)
    mouse("mouseMoved", x + 40, y + 50)
    mouse("mouseMoved", 60, 400)  # over the left side: nothing cuts it off
    assert app.js(place) == [0, y + 340] or app.js(place)[0] < 60
    assert app.js("document.querySelector('.perch').matches('.loose:popover-open') && document.elementFromPoint(60, 400).closest('.perch') !== null")
    mouse("mouseReleased", 60, 400, 0)
    app.until("!document.querySelector('.perch').matches('.loose, :popover-open')")
    assert app.js(place) == seat


def test_a_search_handed_on_by_the_quick_search_is_a_tab_here(app):
    app.js("go('den')")
    app.session.ask_for("kalman", None)
    app.window.send({"asked": True})
    app.until("tab().kind === 'search' || tab().kind === 'list'")
    assert app.js("tab().title").lower() == "kalman" and app.session.asked_for() is None
