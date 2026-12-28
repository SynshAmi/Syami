"""The pages of 1.0.1 clicked through in a real (hidden) Edge window: a list sorted and filtered, a limit taken out, a big plan thinned
out by folder, copies kept or not, and workspaces that keep their tabs."""
import json
import os
import time

import pytest

from tests.integration.test_desktop_window import App

NAMES = "[...document.querySelectorAll('.body .tr:not(.dir) .nm span')].map(e => e.textContent)"


@pytest.fixture
def app(tmp_path, syami_home):
    app = App(tmp_path, syami_home)
    yield app
    app.close()


def test_a_list_is_sorted_by_its_headings_and_filtered(app):
    for n, size in (("b10.txt", 3000), ("b2.txt", 9000), ("a.txt", 6000)):
        app.env.write(f"Sizes/{n}", "x" * size)
    app.env.index()
    app.js("send('files above 2 kb')")
    app.until("tab().kind === 'list' && !S.busy")
    assert app.js(NAMES) == ["b2.txt", "a.txt", "b10.txt"] and app.js("document.querySelector('[aria-sort]').textContent") == "Size"
    app.js("document.querySelector('[data-by=name]').click()")
    assert app.js(NAMES) == ["a.txt", "b2.txt", "b10.txt"], "numbers in names count as numbers"
    app.js("document.querySelector('[data-by=name]').click()")
    assert app.js(NAMES) == ["b10.txt", "b2.txt", "a.txt"] and app.js("document.querySelector('[aria-sort]').getAttribute('aria-sort')") == "descending"
    app.js("document.querySelector('[data-by=name]').click()")
    assert app.js(NAMES) == ["b2.txt", "a.txt", "b10.txt"]
    app.js("(() => { const f = document.querySelector('.fl input'); f.value = 'b'; f.dispatchEvent(new Event('input')); })()")
    assert app.js(NAMES) == ["b2.txt", "b10.txt"]
    assert not app.js("/\\bR\\d/.test($('view').textContent)"), "numbers for typed commands are not shown here"


def test_a_search_has_the_same_head_and_a_limit_that_can_be_taken_out(app):
    app.js("find('kalman markdown files')")
    app.until("tab().kind === 'search'")
    assert app.js("!!document.querySelector('.fl input') && !document.getElementById('q')")
    app.js("document.querySelector('.limit button').click()")
    app.until("tab().title === 'kalman' && !document.querySelector('.limit')")
    app.js("[...document.querySelectorAll('.rh .bt')].find(b => b.textContent === 'Edit search').click()")
    app.until("document.getElementById('q')")
    assert app.js("document.getElementById('q').value") == "kalman"


def test_a_big_plan_is_gathered_by_folder_and_one_is_left_out(app):
    root = app.env.root
    for i in range(9):
        app.env.write(f"Down/n{i}.md", f"note {i}")
        app.env.write(f"Down/t{i}.txt", f"text {i}")
    app.env.index()
    app.js(f"send({json.dumps(f'sort {chr(34)}{root / chr(68)}own{chr(34)} by extension')})")
    app.until("tab().kind === 'preview' && !S.busy")
    assert app.js("[...document.querySelectorAll('.gh')].map(e => e.textContent)") == ["Down\\MDnew folder9 filesLeave out", "Down\\TXTnew folder9 filesLeave out"]
    app.js("document.querySelector('.gh button').click()")
    assert app.js("document.querySelectorAll('.grp li').length") == 9
    app.js("document.querySelector('.gh .lk').click()")
    app.until("(tab().without || []).length === 9 && document.querySelectorAll('.gh').length === 1")
    app.until("!document.querySelector('.acts .go').disabled")
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    assert (root / "Down" / "n0.md").is_file() and (root / "Down" / "TXT" / "t0.txt").is_file() and not (root / "Down" / "MD").exists()


def test_the_strong_matches_of_a_subject_come_ticked(app):
    app.js("send('move all kalman related files to Archive')")
    app.until("tab().then && !S.busy")
    assert app.js("document.querySelectorAll('.tick.on').length") >= 1


def test_each_workspace_keeps_its_tabs(app):
    first = app.js("active().id")
    folder = app.env.root / "Archive"
    app.js(f"call('create_workspace', {{name: 'Second', paths: [{json.dumps(str(folder))}]}}).then(o => {{ S.overview = o; draw(); }})")
    app.until("S.overview.workspaces.length === 2")
    app.js(f"enter(S.overview.workspaces.find(w => w.id === {first}))")
    app.until(f"!S.going && active().id === {first}")
    app.js("find('kalman')")
    app.until("tab().kind === 'search'")
    app.js(f"enter(S.overview.workspaces.find(w => w.id !== {first}))")
    app.until(f"!S.going && active().id !== {first}")
    assert not app.js("S.tabs.some(t => t.kind === 'search')")
    app.js(f"enter(S.overview.workspaces.find(w => w.id === {first}))")
    app.until(f"!S.going && active().id === {first}")
    app.until("tab().kind === 'search' && tab().title === 'kalman'")
    assert app.session.coordinator.active_workspace().id == first and app.js("document.querySelectorAll('.body .tr').length") >= 3


def _choose_only(app, by, label):
    app.js(f"document.querySelector('[data-only={by}]').click()")
    app.js(f"[...document.querySelectorAll('#tabmenu button')].find(b => b.textContent.includes('{label}')).click()")


def test_filter_buttons_narrow_a_list_and_what_these_means(app):
    for name, size in (("one.txt", 3000), ("two.txt", 2 * 1024 * 1024), ("three.md", 3000), ("old.md", 4000)):
        app.env.write(f"Mix/{name}", "word " * (size // 5))
    old = app.env.root / "Mix" / "old.md"
    os.utime(old, (time.time() - 3 * 365 * 86400,) * 2)
    app.env.index()
    app.js("send('files above 2 kb')")
    app.until("tab().kind === 'list' && !S.busy && S.tabs.length === 1")
    assert sorted(app.js(NAMES)) == ["old.md", "one.txt", "three.md", "two.txt"]
    app.js("document.querySelector('[data-only=type]').click()")
    assert app.js("[...document.querySelectorAll('#tabmenu button')].map(b => b.textContent)") == ["Any", "Markdown2", "Text2"]
    app.js("document.querySelector('#tabmenu button:enabled').click()")
    assert sorted(app.js(NAMES)) == ["old.md", "three.md"] and app.js("$('count').textContent").startswith("2 of 4 files")
    assert app.js("document.activeElement.dataset.only") == "type", "the keyboard stays on the button"
    app.js("send('delete these')")
    app.until("tab().kind === 'preview' && !S.busy")
    assert sorted(app.js("tab().operations.map(o => o.from.split('\\\\').pop())")) == ["old.md", "three.md"], "never the hidden ones"
    app.js("go(S.tabs.find(t => t.kind === 'list').id)")
    _choose_only(app, "modified", "Older than 12 months")
    assert app.js(NAMES) == ["old.md"]
    app.js("[...document.querySelectorAll('#only button')].find(b => b.textContent === 'Clear').click()")
    assert len(app.js(NAMES)) == 4
    app.js("document.querySelector('[data-only=size]').click(); window.before = tab(); refresh(tab())")
    app.until("tab() !== window.before")  # the list was read anew while the menu was open
    app.js("[...document.querySelectorAll('#tabmenu button')].find(b => b.textContent.includes('1 to 10 MB')).click()")
    assert app.js(NAMES) == ["two.txt"]
