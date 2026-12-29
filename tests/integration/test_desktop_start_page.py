"""The start page in a real (hidden) Edge window: a search box that says where it looks, the ways into each workspace, and the first
time, when there is no workspace yet."""
from __future__ import annotations

import pytest

from tests.integration.test_desktop_window import App

VIEW = "document.getElementById('view')"


@pytest.fixture
def app(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("SYAMI_HOME", str(home))
    made = App(tmp_path, home)
    yield made
    made.close()


@pytest.fixture
def two(app, tmp_path):
    """A second workspace; the first stays the one used last."""
    (tmp_path / "Second").mkdir()
    (tmp_path / "Second" / "raft two.txt").write_text("raft again", encoding="utf-8")
    first = app.js("S.overview.active.id")
    app.session.create_workspace("Second", [str(tmp_path / "Second")])
    app.session.use_workspace(first)
    app.js("poll()")
    app.until("S.overview.workspaces.length === 2 && active().name === 'My folders'")
    app.js("go('den')")
    return app


def _search(app, words):
    app.js(f"q = document.getElementById('q'); q.value = '{words}'; q.dispatchEvent(new Event('input')); q.form.requestSubmit()")


def test_with_one_workspace_its_name_is_only_said(app):
    app.js("go('den')")
    assert app.js("document.querySelector('.where').tagName + document.querySelector('.where').textContent") == "SPANin My folders"
    _search(app, "raft")
    app.until("tab().kind === 'search' && tab().rows")
    assert "raft.txt" in app.js("tab().rows.map(r => r.name)")


def test_a_search_goes_to_the_workspace_named_in_the_box(two):
    assert two.js("document.querySelector('.where').textContent") == "in My folders"  # the one used last
    two.js("q = document.getElementById('q'); q.value = 'raft'; q.dispatchEvent(new Event('input')); document.querySelector('.where').click()")
    assert two.js("[...document.querySelectorAll('.ctx [role=menuitemradio]')].map(b => b.textContent + b.ariaChecked)") == ["My folderstrue", "Secondfalse"]
    two.js("document.querySelectorAll('.ctx button')[1].click()")
    assert two.js("[document.querySelector('.where').textContent, document.getElementById('q').value, document.activeElement.id]") == ["in Second", "raft", "q"]
    assert two.js("active().name") == "My folders"  # nothing is opened by choosing
    two.js("document.getElementById('q').form.requestSubmit()")
    two.until("tab().kind === 'search' && tab().rows")
    assert two.js("active().name") == "Second"
    assert "raft.txt" not in two.js("tab().rows.map(r => r.name)")  # that one is the other workspace's
    two.js("go('den')")
    assert two.js("[document.querySelector('.where').textContent, document.getElementById('q').value]") == ["in Second", ""]


def test_a_search_is_not_made_elsewhere_when_its_workspace_cannot_be_opened(two):
    two.js("kept = call; asked = []; call = (m, a) => { asked.push(m); return m === 'use_workspace' ? Promise.reject(new Error('It is gone.')) : kept(m, a); };"
           "S.place = S.overview.workspaces[1].id; draw(); 0")
    _search(two, "raft")
    two.until("!S.tabs.some(t => t.kind === 'load')")
    assert "search" not in two.js("asked")
    assert "It is gone." in two.js("document.getElementById('toast').textContent")


def test_nothing_typed_searches_nothing(app):
    app.js("go('den')")
    _search(app, "  ")
    assert app.js("[S.on, document.activeElement.id]") == ["den", "q"]


def test_the_first_time_begins_with_the_folder_window(app, tmp_path):
    app.js("poll = async () => {}; kept = call; answer = null; call = (m, a) => m === 'pick_folders' ? Promise.resolve(answer) : kept(m, a);"
           "S.overview = {...S.overview, ready: 0, workspaces: [], active: null}; S.tabs = []; S.on = 'den'; draw(); 0")
    assert app.js("[...document.querySelectorAll('.start li b')].map(b => b.textContent)") == ["Choose your folders", "Syami reads them", "Ask in your own words"]
    assert app.js("!document.getElementById('q') && document.querySelector('.globe .rock').width > 300")
    begin = "document.querySelector('.start .go').click()"
    app.js(begin)
    assert app.js("new Promise(done => setTimeout(() => done(S.on), 100))") == "den"  # closed without choosing: nothing happens
    app.js("answer = {folders: [{path: 'C:\\\\Papers', name: 'Papers'}], not_done: []}; " + begin)
    app.until("S.on === 'create'")
    assert app.js("[S.draft.name, document.querySelector('.form .mono').textContent]") == ["Papers", "C:\\Papers"]


def test_the_picture_follows_the_mode(app):
    app.js("poll = async () => {}; S.overview = {...S.overview, workspaces: [], active: null}; S.tabs = []; S.on = 'den'; S.settings.mode = 'dark'; draw(); 0")
    pixel = "[...document.querySelector('.rock').getContext('2d').getImageData(150, 20, 1, 1).data].slice(0, 3).reduce((a, b) => a + b)"
    app.until("document.querySelector('.rock').width > 300")
    night = app.js(pixel)
    app.js("S.settings.mode = 'light'; draw(); 0")
    assert app.js(pixel) > night + 250


@pytest.mark.parametrize("width", [420, 560, 1000, 1360])
def test_nothing_sticks_out_sideways(two, width):
    two.window.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 700, "deviceScaleFactor": 1, "mobile": False})
    two.js("look(); draw(); 0")
    assert two.js(f"{VIEW}.scrollWidth <= {VIEW}.clientWidth && document.getElementById('q').offsetWidth > 60")


def test_a_lists_headings_stand_above_their_columns(app):
    app.js("openList('folder', {path: S.overview.active.folders[0].path}, 'files')")
    app.until("tab().kind === 'list'")
    app.js("tab().filter = 'raft'; draw(); 0")
    lefts = "(row => [...row.children].map(c => Math.round(c.getBoundingClientRect().left)))"
    assert app.js(f"{lefts}(document.querySelector('.tr.th'))[1]") == app.js(f"{lefts}([...document.querySelectorAll('.body .tr:not(.dir)')].pop())[1]")
