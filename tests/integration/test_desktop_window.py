"""The desktop's page in a real (hidden) Edge window, over a temporary workspace: the whole path from a search to an
approved change, and that nothing connects to the network. Skipped where Edge is not installed."""
from __future__ import annotations

import json
import subprocess
import time

import pytest

from syami.application.session.coordinator import SessionCoordinator
from syami.application.tasks.service import TaskService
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
    def __init__(self, tmp_path, home, flags=("--headless=new",)):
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
    assert app.js("[...document.querySelectorAll('.op .to')].map(e => e.textContent)") == [
        str(root / "Research"), *(str(root / "Research" / f"kalman_{i}.md") for i in range(3))]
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


def test_the_window_leaves_no_profile_behind(tmp_path, syami_home):
    app = App(tmp_path, syami_home)
    assert list((syami_home / "desktop-window").iterdir())
    app.close()
    assert app.window.closed.wait(5) and not list((syami_home / "desktop-window").iterdir())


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
    app.js("send('move these to " + json.dumps(str(root / "Research"))[1:-1].replace("\\", "\\\\") + "')")
    app.until("tab().kind === 'preview' && !S.busy")
    app.js("document.getElementById('fresh').click()")
    app.until("!S.busy && !S.log.length")
    assert app.js("S.tabs.map(t => t.kind).join()") == "list" and app.js("S.on") == "home"
    assert "withdrawn" in app.js("document.getElementById('toast').textContent")
    app.js("go(S.tabs[0].id)")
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
    assert app.js("tab().kind") == "list" and app.js(FOCUS) == app.js("'tab-' + S.on")
    _press(app, "Delete")
    assert app.js("S.tabs.map(t => t.kind).join()") == "settings" and app.js(FOCUS) == "tab-settings"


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
    app.until("!S.overview.active && document.getElementById('view').textContent.includes('Which files')")
    assert len(list((app.env.root / "Notes").iterdir())) == 4


def test_the_next_window_opens_at_the_last_size_and_fits_the_screen(tmp_path, syami_home):
    from syami.interface.desktop import settings
    from syami.interface.desktop.__main__ import _remember
    from syami.interface.desktop.window import _fitting

    app = App(tmp_path, syami_home, flags=("--window-position=-32000,-32000",))
    try:
        first = app.window.shape()
        assert first is not None and abs(first[0] - _fitting((1280, 820))[0]) <= 2 and not first[2]
        assert _remember(first, first) == first and not settings.settings_path().exists()  # nothing changed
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
