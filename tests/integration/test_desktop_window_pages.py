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
    app.until("S.peek && !S.busy")
    app.js("go(S.peek)")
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
    assert app.js("[...document.querySelectorAll('.th')].map(e => e.textContent)") == ["Down\\MDnew folder, 9 files", "Down\\TXTnew folder, 9 files"]
    app.js("document.querySelector('.th button').click()")
    assert app.js("document.querySelectorAll('.ticks li').length") == 9
    app.js("document.querySelector('.th input').click()")
    assert app.js("document.querySelector('.acts .go').disabled") and app.js("document.querySelector('.acts .go').textContent") == "Sort 9 files"
    app.until("(tab().without || []).length === 9 && !tab().out && document.querySelectorAll('.ticks li:not(.on)').length === 9")
    app.until("!document.querySelector('.acts .go').disabled")
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    assert (root / "Down" / "n0.md").is_file() and (root / "Down" / "TXT" / "t0.txt").is_file() and not (root / "Down" / "MD").exists()


def test_the_strong_matches_of_a_subject_come_ticked(app):
    app.js("send('move all kalman related files to Archive')")
    app.until("tab().group && !S.busy")
    assert app.js("document.querySelectorAll('.ticks li.on').length") >= 1


def test_tabs_and_chats_belong_to_their_workspace(app):
    first = app.js("active().id")
    folder = app.env.root / "Archive"
    app.js(f"call('create_workspace', {{name: 'Second', paths: [{json.dumps(str(folder))}]}}).then(() => reload())")
    app.until("S.overview.workspaces.length === 2 && !S.going")
    second = app.js("active().id")
    assert second != first and app.js("S.tabs.map(t => t.title).join()") == "My folders,Second"
    app.js(f"enter(S.overview.workspaces.find(w => w.id === {first}))")
    assert app.js("active().id") == first and app.js("document.querySelectorAll('.pile').length") >= 2  # at once, from memory
    app.until(f"!S.going && active().id === {first}")
    app.js("find('kalman')")
    app.until("tab().kind === 'search'")
    app.js("window.found = S.on; send('largest files')")
    app.until("S.log.length === 2 && !S.busy")
    app.js(f"enter(S.overview.workspaces.find(w => w.id === {second}))")
    app.until("!S.going")
    assert app.js("tab().title") == "Second" and app.js("S.log.length") == 0  # its own chat
    assert app.js("S.tabs.filter(t => !t.quiet).map(t => t.title).join()") == "My folders,kalman,Second"  # no tab went away
    assert app.js("[...document.querySelectorAll('.tab small')].map(e => e.textContent).join()") == "My folders"
    app.js("send('delete these')")
    app.until("S.log.length === 2 && !S.busy")
    assert app.js("tab().kind") == "home" and not app.js("S.log[1].which")  # the other workspace's files are never meant
    app.js("go(found)")
    assert app.js("tab().title") == "kalman" and app.js("S.log.length") == 2 and app.js("S.log[0].text") == "largest files"
    app.until("!S.going")
    assert app.session.coordinator.active_workspace().id == first and app.js("document.querySelectorAll('.body .tr').length") >= 3


def test_an_answer_goes_to_the_chat_it_was_asked_in(app):
    first, folder = app.js("active().id"), app.env.root / "Archive"
    app.js(f"call('create_workspace', {{name: 'Second', paths: [{json.dumps(str(folder))}]}}).then(() => reload())")
    app.until("S.overview.workspaces.length === 2 && !S.going")
    app.js(f"enter(S.overview.workspaces.find(w => w.id === {first}))")
    app.until("!S.going")
    app.js("send('delete all markdown files'); enter(S.overview.workspaces.find(w => !w.active))")
    app.until("!S.going && !S.busy")
    assert app.js("tab().title") == "Second" and app.js("S.log.length") == 0  # the page on screen stays
    assert app.js("S.tabs.find(t => t.kind === 'preview').space") == first and "My folders: " in app.js("$('toast').textContent")
    app.js("go(S.tabs.find(t => t.kind === 'preview').id)")
    app.until("!S.going")
    app.js("document.querySelectorAll('.acts button')[1].click()")
    app.until("!S.busy && !S.tabs.some(t => t.kind === 'preview')")
    assert app.js("S.log.length === 2 && S.log[1].text") == "Okay. Nothing changed." and app.js("active().id") == first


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
    app.until("S.peek && !S.busy && S.tabs.filter(t => t.kind !== 'home').length === 1")
    app.js("go(S.peek)")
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


STRIP = "[...document.querySelectorAll('#tabs .tab')].map(e => e.textContent)"


def _sizes(app):
    for n, size in (("b10.txt", 3000), ("b2.txt", 9000), ("a.txt", 6000), ("c.txt", 4000)):
        app.env.write(f"Sizes/{n}", "x" * size)
    app.env.index()


def test_an_answer_stays_in_the_chat_until_its_list_is_opened(app):
    _sizes(app)
    app.js("openList('group', {key: 'markdown'})")
    app.until("tab().kind === 'list'")
    before, on = app.js(STRIP), app.js("S.on")
    app.js("send('files above 2 kb')")
    app.until("S.peek && !S.busy")
    assert app.js(STRIP) == before and app.js("S.on") == on, "the tab on screen stays"
    assert app.js("[...document.querySelectorAll('.few .nm')].map(e => e.textContent)") == ["b2.txt", "a.txt", "c.txt"]
    assert app.js("document.querySelector('#log .ref small').textContent") == "See all 4 in a tab"
    assert app.js("document.querySelector('#context b').textContent") == app.js("S.tabs.find(t => t.id === S.peek).title")
    app.js("document.querySelector('#log .ref').click()")
    assert app.js("tab().kind") == "list" and app.js(NAMES) == ["b2.txt", "a.txt", "c.txt", "b10.txt"] and len(app.js(STRIP)) == len(before) + 1


def test_these_after_an_answer_in_the_chat(app):
    """They are the answer's files, as the line above the message box says; never quietly the ones of the open tab."""
    _sizes(app)
    app.js("send('files above 2 kb')")
    app.until("S.peek && !S.busy")
    app.js("send('delete these')")
    app.until("tab().kind === 'preview' && !S.busy")
    assert sorted(app.js("tab().operations.map(o => o.from.split('\\\\').pop())")) == ["a.txt", "b10.txt", "b2.txt", "c.txt"]
    app.js("send('no')")
    app.until("tab().kind !== 'preview' && !S.busy")

    app.js("openList('group', {key: 'markdown'})")  # the user went on to another list
    app.until("tab().kind === 'list' && !S.peek")
    app.js("send('files above 2 kb')")
    app.until("S.peek && !S.busy")
    app.js("tab().sel.add(tab().rows[0].id); draw()")  # files picked on screen are meant before the answer
    picked = app.js("tab().rows[0].name")
    assert app.js("document.querySelector('#context b').textContent") == picked
    app.js("window.on = S.on; send('delete these')")
    app.until("S.log.at(-1).card && !S.busy")
    assert app.js("S.on === on && document.querySelector('#log .cd .step .nm').textContent") == picked  # one file: a card in the chat
    app.js("send('yes')")
    app.until("!S.busy && S.log.at(-1).text === 'Done.'")
    assert app.js("[...document.querySelectorAll('#log .cd')].at(-1).textContent").endswith("Undo")


def test_clearing_the_chat_forgets_the_lists_it_held(app):
    _sizes(app)
    app.js("send('files above 2 kb')")
    app.until("S.peek && !S.busy")
    view = app.js("S.peek")
    app.js("clearChat()")
    app.until("!S.busy && !S.peek")
    assert app.js("S.tabs.map(t => t.kind).join()") == "home"
    app.until("true")
    assert view not in app.session._views or app.js("new Promise(r => setTimeout(() => r(true), 500))") and view not in app.session._views


def test_from_the_settings_a_workspace_opens_on_its_overview(app):
    (app.env.root.parent / "second").mkdir()
    first = app.session.overview()["active"]["id"]
    app.session.create_workspace("Second", [str(app.env.root.parent / "second")])
    app.js("reload()")
    app.until("S.overview.workspaces.length === 2 && !S.going")
    for page in ("local('settings', 'Settings')", "workspacePage(active())"):
        other = app.js("S.overview.workspaces.find(w => !w.active).id")
        app.js(page)
        app.js(f"enter(S.overview.workspaces.find(w => w.id === {other}))")
        app.until(f"active().id === {other} && !S.going")
        assert app.js("tab().kind") == "home", page
    assert first


def test_the_overview_does_not_wait_for_its_example_searches(app, monkeypatch):
    counted = app.session.coordinator.count_listed
    monkeypatch.setattr(app.session.coordinator, "count_listed", lambda text: time.sleep(1) or counted(text))
    app.session._examples.clear()
    began = time.monotonic()
    overview = app.session.overview()
    assert time.monotonic() - began < 1 and overview["active"]["counted"] is False
    app.js("reload()")
    app.until("active().counted && active().examples.length && document.querySelector('.egs .lk')", 30)
    app.session._examples.clear()  # the next start: the first page has them at once, before they are counted again
    app.js("findExamples = () => {}; go('den'); 0")
    assert app.js("call('overview').then(now => { adopt(now); draw(); return [active().counted, document.querySelectorAll('.start .egs .lk').length > 0]; })") == [False, True]


def test_the_first_page_stands_on_one_line(app):  # noqa: F811
    app.until("active().counted && active().examples.length", 30)

    def left(selector: str) -> str:
        return f"(e => Math.round(e.getBoundingClientRect().left + parseFloat(getComputedStyle(e).paddingLeft)))(document.querySelector('{selector}'))"

    app.js("go('den'); 0")
    app.until("document.querySelector('.start .egs .lk')")
    assert len({app.js(left(s)) for s in (".greet", ".start .egs", ".start h2", ".start .doors button")}) == 1
    lines = app.js("[...document.querySelectorAll('.start .egs .lk')].map(x => getComputedStyle(x, '::before').width)")
    assert set(lines[1:]) <= {"1px"} and lines[0] != "1px"  # between the examples, not before the first


@pytest.mark.parametrize(("panel", "key", "inwards"), [("lf", "left_width", 300), ("rt", "right_width", 900)])
def test_the_edge_of_a_panel_lights_up_only_while_it_is_dragged(app, panel, key, inwards):  # noqa: F811
    app.js("setting({left_open: true, right_open: true}); go('home'); 0")
    app.until(f"document.querySelector('.{panel} .grip').getBoundingClientRect().width")
    line = f"getComputedStyle(document.querySelector('.{panel}')).boxShadow"
    quiet, before = app.js(line), app.js(f"S.settings.{key}")
    app.js(f"document.querySelector('.{panel} .grip').dispatchEvent(new PointerEvent('pointerdown', {{ bubbles: true }})); 0")
    lit = app.js(line)
    assert lit != quiet and app.js(f"getComputedStyle(document.querySelector('.{panel} .grip')).backgroundColor") == "rgba(0, 0, 0, 0)"
    app.js(f"document.dispatchEvent(new PointerEvent('pointermove', {{ clientX: {inwards} }})); document.dispatchEvent(new PointerEvent('pointerup')); 0")
    app.until(f"{line} === {quiet!r}")
    assert app.js(f"S.settings.{key}") != before


def test_the_dragon_sits_on_the_line_in_every_place(app):  # noqa: F811
    app.js("setting({dragon: true, dragon_home: true, right_open: true}); go('den'); 0")
    app.until("document.querySelector('.start .fs') && document.querySelector('.perch canvas')")
    over = "Math.round(document.querySelector('{}').getBoundingClientRect().bottom - document.querySelector('{}').getBoundingClientRect().top)"
    assert app.js(over.format(".perch canvas", ".start .fs")) == 7  # its feet end 7 pixels above the picture's edge
    app.js("go('home'); 0")
    app.until("document.querySelector('.stat .dragon canvas').getBoundingClientRect().height")
    assert app.js(over.format(".stat .dragon canvas", "#composer")) == 7


def test_every_page_has_one_left_edge_and_one_right_edge(app):  # noqa: F811
    edges = """(sels => { const text = n => { const r = document.createRange(); r.selectNodeContents(n); return r.getBoundingClientRect(); };
      const out = sels.map(([s, side]) => { const n = document.querySelector('#view ' + s); return Math.round(side === 'right' ? n.getBoundingClientRect().right : side ? n.getBoundingClientRect().left : text(n).left); });
      return Math.max(...out) - Math.min(...out); })"""
    app.js("local('settings', 'Settings'); 0")
    app.until("document.querySelector('#view .cards') && document.querySelector('#view .set > div')")
    assert app.js(edges + "([['h1'], ['h2'], ['.set > div > span']])") <= 1
    assert app.js(edges + "([['.set', 'right'], ['.cards', 'right'], ['.set > div', 'right']])") <= 1
    app.js("go('home'); 0")
    app.until("document.querySelector('#view .fs') && document.querySelector('#view .stacks, #view h1')")
    assert app.js("(() => { const v = document.querySelector('#view .fs').parentElement, c = getComputedStyle(v), r = v.getBoundingClientRect(); return Math.round(r.left + v.clientWidth - parseFloat(c.paddingRight) - document.querySelector('#view .fs').getBoundingClientRect().right); })()") <= 1
    for opened in ("true", "false"):  # the small panel on the left changes nothing outside of it
        app.js("setting({left_open: %s}); 0" % opened)
        assert app.js("(() => { const n = document.createElement('div'); n.className = 'near'; n.innerHTML = '<h3>a</h3><button class=it><b>b</b></button>'; document.querySelector('#view').append(n); const at = [n, n.querySelector('b')].map(x => Math.round(x.getBoundingClientRect().left)); n.remove(); return at[0] - at[1]; })()") == 0
    app.js("local('create', 'New workspace'); 0")
    app.until("document.querySelectorAll('.duo > *').length === 2")
    assert app.js(edges + "([['.duo input', 'box'], ['.duo button', 'box']])") <= 1 and app.js(edges + "([['.duo label b'], ['.duo div b']])") <= 1


def test_the_match_is_never_cut_off_and_narrow_settings_never_scroll_sideways(app):  # noqa: F811
    cut = """(cols => { const n = document.createElement('div'); n.className = 'ranked'; n.style.cssText = 'display:grid;width:700px;grid-template-columns:var(--cols)';
      n.innerHTML = '<i></i><i></i><i></i><div style="padding:0 10px;white-space:nowrap"></div>'; n.lastChild.append(...pips(2)); document.querySelector('#view').append(n);
      const e = n.lastChild, over = e.scrollWidth - e.clientWidth; n.remove(); return over; })()"""
    app.js("go('home'); 0")
    app.until("document.querySelector('#view .fs')")
    assert app.js(cut) <= 0
    app.js("local('settings', 'Settings'); 0")
    app.until("document.querySelector('#view .caps')")
    assert app.js("(() => { const c = [...document.querySelectorAll('#view .caps')].sort((a, b) => b.offsetWidth - a.offsetWidth)[0]; c.style.width = '150px'; const over = c.scrollWidth - c.clientWidth; c.style.width = ''; return over; })()") <= 0


def test_ticks_change_the_one_plan_and_a_yes_waits_for_them(app):  # noqa: F811
    env = app.env
    for i in range(3):
        env.write(f"Study/java notes {i}.txt", f"java threads collections part {i} " * 20)
    env.index()
    app.js("send('move java related files to Archive')")
    app.until("tab().group && !S.busy")
    app.js("window.plan = S.on; window.first = document.querySelector('.ticks li.on input').ariaLabel")
    ticked = app.js("document.querySelectorAll('.ticks li.on').length")
    app.js("document.querySelector('.ticks li.on input').click(); send('yes')")  # at once: before Syami worked the plan out anew
    app.until("tab().kind === 'report' && !S.busy")
    assert app.js("S.on === plan && tab().operations.filter(o => o.from).length") == ticked - 1
    stayed = app.js("first").split(",")[0]
    assert (env.root / "Study" / stayed).exists()
    app.js("[...document.querySelectorAll('#view button')].find(b => b.textContent === 'Undo').click()")
    app.until("tab().task === 'undo' && !S.busy")
    app.js("[...document.querySelectorAll('.acts button')].at(-1).click()")  # no: the change is shown as it was
    app.until("tab().kind === 'report' && !S.busy")
    assert app.js("S.on === plan && tab().title").startswith("Done: ")


def test_a_plan_that_is_done_offers_nothing_more(app):  # noqa: F811
    """What the owner met on 2026-12-29: an undo plan with a folder without a name, and an old tab that still asked."""
    env = app.env
    for i in range(14):
        env.write(f"Study/java {i}.txt", f"java threads part {i}")
    for name in ("setup.exe", "core.dll", "ui.dll", "a.txt", "b.txt"):
        env.write(f"Installer/{name}", f"part {name}")
    env.index()
    text = f'copy all text files to "{env.root / "java files"}"'
    app.js(f"send({json.dumps(text)})")
    app.until("tab().kind === 'preview' && !S.busy")
    assert "2 files inside program folders were left out" in app.js("$('view').textContent") and "R1" not in app.js("$('view').textContent")
    app.js("document.querySelector('.ops.left .gh button').click()")
    assert app.js("[...document.querySelectorAll('.ops.left li .nm')].map(e => e.textContent)") == ["a.txt", "b.txt"]
    app.js("window.first = S.on")
    app.js(f"send({json.dumps(text)})")  # the same again: still one plan
    app.until("S.log.at(-1).text.includes('already waits') && !S.busy")
    assert app.js("S.on === first && S.tabs.filter(t => t.kind === 'preview').length === 1")
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    app.js("[...document.querySelectorAll('#view button')].find(b => b.textContent === 'Undo').click()")
    app.until("tab().kind === 'preview' && tab().task === 'undo' && !S.busy")
    assert app.js("S.on === first") and app.js("[...document.querySelectorAll('#view .op')].every(e => e.children[1].textContent.trim())")
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    assert not (env.root / "java files").exists()


def test_the_bottom_line_is_silent_about_changes_and_undo_is_where_the_change_is(app):  # noqa: F811
    env = app.env
    for i in range(3):
        env.write(f"Study/java {i}.txt", f"java threads part {i}")
    env.index()
    app.js("send('copy all text files in Study to Java Folder')")
    app.until("tab().kind === 'preview' && !S.busy")
    assert app.js("tab().title").startswith("Copy 3 files to")  # files, not "items", when all of them are
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    app.js("poll()")
    env.index()
    app.js("poll()")
    app.until("!S.status.text")
    assert app.js("[...document.querySelectorAll('#bar > *')].slice(1).map(e => e.textContent).join('')") == ""
    assert app.js("document.querySelector('#view h1').textContent").startswith("Copied 3 files to") and app.js("!!document.querySelector('#view .un') && !!document.querySelector('#log .un')")
    app.js("document.querySelector('#log .un').click()")
    app.until("tab().kind === 'preview' && tab().task === 'undo' && !S.busy")  # a preview first, as always
    app.js("document.querySelector('.acts .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    assert not (env.root / "Java Folder").exists()


def test_the_new_folder_gets_another_name_on_the_plan(app):  # noqa: F811
    env = app.env
    for i in range(3):
        env.write(f"Study/java {i}.txt", f"java threads part {i}")
    (env.root / "Taken").mkdir()
    env.index()
    app.js("field = () => document.querySelector('#view .to-row input'); type = v => { field().focus(); field().value = v; field().dispatchEvent(new Event('input')); }")
    app.js("send('copy all text files in Study to Java Folder')")
    app.until("tab().kind === 'preview' && !S.busy")
    assert app.js("[field().value, document.querySelector('.selall span').textContent]") == ["Java Folder", "3 of 3 selected"]
    app.js("type('No:Name'); field().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))")
    app.until("document.querySelector('#toast').textContent.includes('can’t be a folder name')")
    app.js("type('Java Notes'); field().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }))")
    app.until("tab().to.name === 'Java Notes'")
    app.js("document.querySelector('.selall input').click()")
    app.until("tab().without.length === 3 && !tab().out")
    assert app.js("document.querySelector('.acts .go').disabled") and app.js("tab().to.new")
    app.js("document.querySelector('.selall input').click()")
    app.until("tab().without.length === 0 && !tab().out && tab().approvable")
    app.js("type('Taken'); document.querySelector('.acts .go').click()")  # there already: the plan says so and waits
    app.until("!tab().to.new && document.querySelector('#toast').textContent.includes('already there')")
    assert not list((env.root / "Taken").iterdir()) and app.js("!field()")
    app.js("send('copy all text files in Study to Java Folder')")
    app.until("tab().to && tab().to.new && !S.busy")
    app.js("type('Best Java'); document.querySelector('.acts .go').click()")  # still being typed: taken with the yes
    app.until("tab().kind === 'report' && !S.busy")
    assert len(list((env.root / "Best Java").iterdir())) == 3 and not (env.root / "Java Folder").exists()


def test_files_of_programs_left_out_of_duplicates_can_be_seen(app):  # noqa: F811
    env = app.env
    for name in ("one/copy.txt", "two/copy.txt"):
        env.write(name, "the same words")
    for name in ("setup.exe", "core.dll", "ui.dll", "a.txt", "b.txt"):
        env.write(f"Installer/{name}", "part")
    env.index()
    app.js("send('find duplicates')")
    app.until("tab().same && !S.busy")
    app.js("document.querySelector('.ops.left .gh button').click()")
    assert app.js("[...document.querySelectorAll('.ops.left li .nm')].map(e => e.textContent)") == ["a.txt", "b.txt", "core.dll", "setup.exe", "ui.dll"]


def test_explanations_in_the_settings_wait_behind_an_i(app):  # noqa: F811
    app.js("local('settings', 'Settings')")
    app.until("document.querySelectorAll('.inf').length > 3")
    shown = "[...document.querySelectorAll('.inf span')].filter(e => e.offsetParent).length"
    assert app.js(shown) == 0 and "(" not in app.js("document.querySelector('.set').innerText")
    assert app.js("[...document.querySelectorAll('.inf button')].every(b => b.getAttribute('aria-label').length > 10)")
    app.js("document.querySelector('.inf button').focus({ focusVisible: true })")
    assert app.js(shown) == 1


def test_no_type_stands_alone_in_a_second_row(app):  # noqa: F811
    types = "txt md pdf png docx pptx xlsx mp4 zip py".split()
    for ending in types:
        app.env.write(f"kinds/one.{ending}", f"words {ending}")
    app.env.index()
    app.js("reload()")
    app.until("document.querySelectorAll('.pile').length === 10")
    rows = "Object.values(Object.groupBy([...document.querySelectorAll('.pile')], p => p.offsetTop)).map(r => r.length)"
    for width, count in ((1720, [10]), (1320, [5, 5])):
        app.window.call("Emulation.setDeviceMetricsOverride", {"width": width, "height": 900, "deviceScaleFactor": 1, "mobile": False})
        app.until(f"innerWidth === {width}")
        assert app.js(rows) == count, width


def test_a_folder_answers_the_click_at_once_and_opens_only_once(app):
    """2026-12-30: a folder of thousands of files showed nothing for a second, so it was clicked again."""
    app.js("window.kept = call; call = (m, a) => m === 'folder' ? new Promise(done => { window.answer = () => done(kept(m, a)); }) : kept(m, a); 0")
    row = "document.querySelector('#left .it.sub')"
    assert app.js(f"{row}.click(); {row}.click(); JSON.stringify([tab().kind, tab().title === S.overview.active.folders[0].name, "
                  "S.tabs.filter(t => t.kind === 'load').length, document.getElementById('view').textContent.includes('Opening the list')])") == '["load",true,1,true]'
    app.js("answer(); 0")
    app.until("tab().kind === 'list'")
    app.js("call = kept; go('home')")
    app.js(f"{row}.click()")
    assert app.js("tab().kind") == "list"  # known already: shown at once
    assert app.js("S.tabs.filter(t => t.kind === 'load' || t.kind === 'list').length") == 1


def test_every_open_question_is_shown_and_an_answer_takes_it_away_at_once(app):  # noqa: F811
    app.env.index()
    app.js("poll = async () => {}; go('home'); 0")
    app.until("document.querySelector('#progress')")
    app.js("sent = []; call = (m, a) => { sent.push([m, a]); return new Promise(() => {}); };"
           "S.settings.speed_asked = false; S.status = { ...S.status, stage: 'reading', text: 'Reading', files: 90, ready: 9, reading: { speed: 'gentle', text: 'Slower', later: { count: 0, names: [] } } };"
           "S.large = { of: active().id, list: [{ path: 'C:\\\\a\\\\build', name: 'build', files: 400, mostly: 'code', program: false }, { path: 'C:\\\\a\\\\game', name: 'game', files: 900, mostly: 'other', program: true }] }; draw(); 0")
    asked = "document.querySelectorAll('.tell').length + document.querySelectorAll('.heavy > div').length"
    assert app.js(asked) == 4
    app.js("[...document.querySelectorAll('.heavy button')].find(b => b.ariaLabel === 'Search in build').click()")  # Syami never answers here
    assert app.js(asked) == 3 and app.js("sent.at(-1)") == ["keep_folder", {"path": "C:\\a\\build"}]
    app.js("[...document.querySelectorAll('.heavy button')].find(b => b.ariaLabel === 'Leave out game').click()")
    app.js("[...document.querySelectorAll('.tell button')].find(b => b.textContent === 'Speed up now').click()")
    assert app.js(asked) == 0 and app.js("S.settings.speed_asked")


def test_the_shortcut_key_is_chosen_by_pressing_it(app):
    app.session.shortcut = lambda s: s["quick_keys"] != "Alt+F9"
    keys = "(document.querySelector('.keys') || {textContent: ''}).textContent"
    press = "document.querySelector('.keys').dispatchEvent(new KeyboardEvent('keydown', %s))"
    app.js("local('settings', 'Settings')")
    app.until(f"{keys} === 'CtrlShiftSpace'")
    app.js("document.querySelector('.keys').click()")
    assert "Press the new keys" in app.js(keys)
    app.js(press % "{code: 'KeyS', key: 's', ctrlKey: true, altKey: true, bubbles: true}")
    app.until(f"{keys} === 'CtrlAltS'")
    app.js("document.querySelector('.keys').click()")
    app.js(press % "{code: 'F9', key: 'F9', altKey: true, bubbles: true}")
    app.until("document.body.textContent.includes('Another program already uses Alt+F9')")
    app.until(f"{keys} === 'CtrlAltS'")
    app.js("[...document.querySelectorAll('.seg button')].find(b => b.textContent === 'Off').click()")
    app.until("!document.querySelector('.keys')")


def test_new_keys_can_be_cancelled_and_the_old_ones_rest_meanwhile(app):
    used = []
    app.session.shortcut = lambda s: used.append(s["quick_keys"]) or True
    app.js("local('settings', 'Settings')")
    app.until("document.querySelector('.keys')")
    cancel = "[...document.querySelectorAll('.set button')].find(b => b.textContent === 'Cancel')"
    for stop in (cancel + ".click()", "document.querySelector('.keys').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))"):
        app.js("document.querySelector('.keys').click()")
        app.js("call('overview')")  # after the call before it
        assert used[-1] is None and app.js("!!" + cancel)
        app.js(stop)
        app.js("call('overview')")
        assert used[-1] == "Ctrl+Shift+Space" and app.js("document.querySelector('.keys').textContent") == "CtrlShiftSpace" and not app.js("!!" + cancel)


def test_the_part_of_a_bar_pointed_at_says_what_it_is(app):
    app.js("draw = () => {}; const v = document.getElementById('view'); v.replaceChildren(h('div', {class: 'card'}, h('div', {vars: {height: '80px'}}), parts([{name: 'Search data', size: 97, text: '970 MB', cls: 's0'}, {name: 'Logs', size: 0, text: '0 B', cls: 's1'}, {name: 'Lists and history', size: 3, text: '30 MB', cls: 's2'}])))")
    x, y, right = app.js("(b => { const r = document.querySelector('.parts i:last-of-type').getBoundingClientRect(); return [r.x + r.width / 2, r.y - 4, b.right]; })(document.querySelector('.parts').getBoundingClientRect())")
    app.window.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})  # just above it is near enough
    app.until("getComputedStyle(document.querySelector('.parts i:last-of-type span')).opacity === '1'")
    app.until("getComputedStyle(document.querySelector('.parts i')).opacity === '0.38'")
    assert app.js("[...document.querySelectorAll('.parts i')].map(i => i.textContent)") == ["Search data970 MB", "Lists and history30 MB"]
    assert app.js("document.querySelector('.parts i:last-of-type span').getBoundingClientRect().right") <= right + 1  # a narrow part at the end
    app.window.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y + 200})
    app.until("[...document.querySelectorAll('.parts i, .parts span')].every(e => getComputedStyle(e).opacity === (e.localName === 'i' ? '1' : '0'))")


def test_the_themes_have_the_glass_of_the_first_page(app):
    look = "(c => { const e = h('div', {class: c}, h('button')); e.style.pointerEvents = 'none'; document.body.append(e); const s = getComputedStyle(c === 'doors' ? e.firstChild : e), v = [s.backgroundImage, s.backgroundColor, s.boxShadow]; e.remove(); return v; })"
    for mode in ("dark", "light"):
        app.js(f"document.documentElement.dataset.mode = '{mode}'")
        assert app.js(look + "('doors')") == app.js(look + "('th1')")


def test_the_lines_of_a_section_are_all_the_same(app):
    """The first one was clear and the others nearly invisible (2026-12-31)."""
    app.js("local('settings', 'Settings')")
    app.until("document.querySelectorAll('.set > div').length > 5")
    assert app.js("new Set([...document.querySelectorAll('.set')].flatMap(s => [getComputedStyle(s).borderTopColor, ...[...s.children].map(r => getComputedStyle(r).borderBottomColor)])).size") == 1


def test_the_shortcut_key_waits_for_new_keys_after_a_real_click(app):
    """A mouse gives the button the focus; drawing it anew took that away and ended the waiting (2026-12-31)."""
    app.session.shortcut = lambda s: True
    app.js("local('settings', 'Settings')")
    app.until("document.querySelector('.keys')")
    app.js("document.querySelector('.keys').scrollIntoView({ block: 'center' })")
    x, y = app.js("(r => [r.x + r.width / 2, r.y + r.height / 2])(document.querySelector('.keys').getBoundingClientRect())")
    for kind in ("mousePressed", "mouseReleased"):
        app.window.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})
    app.js("new Promise(done => setTimeout(done, 150))")
    assert "Press the new keys" in app.js("document.querySelector('.keys').textContent")
    app.window.call("Input.dispatchKeyEvent", {"type": "keyDown", "code": "KeyS", "key": "s", "modifiers": 3})
    app.until("document.querySelector('.keys').textContent === 'CtrlAltS'")
    app.js("document.querySelector('.keys').click(); document.activeElement.blur()")
    app.until("document.querySelector('.keys').textContent === 'CtrlAltS' && !S.keying")


def test_the_history_offers_undo_shows_what_was_undone_and_can_be_cleared(app):
    app.js("""call = async m => m === 'history' ? [{ task: 3, text: 'Move 2 files', at: 1798600000, state: 'Done', done: 2, total: 2, undo: true, finish: false },
        { task: 1, text: 'Copy 1 file', at: 1798500000, state: 'Undone', done: 1, total: 1, undo: false, finish: false }] : m === 'clear_history' ? [] : null; S.history = null; local('history', 'History')""")
    app.until("document.querySelectorAll('.set b').length === 2")
    rows = app.js("[...document.querySelectorAll('#view .set > div')].map(r => r.textContent)")
    assert rows[0].endswith("Undo…") and rows[1].endswith("Undone") and "Done" not in rows[0]
    press = "[...document.querySelectorAll('button')].find(b => b.offsetParent && b.textContent === %r).click()"
    app.js(press % "Clear history…")
    app.until("document.querySelector('dialog[open]')")
    app.js(press % "Clear history")
    app.until("document.querySelector('#view').textContent.includes('Nothing yet')")


def test_the_app_does_not_zoom(app):
    turned = "(() => { const e = new WheelEvent('wheel', { ctrlKey: %s, deltaY: 90, bubbles: true, cancelable: true }); document.body.dispatchEvent(e); return e.defaultPrevented; })()"
    assert app.js(turned % "true") is True and app.js(turned % "false") is False  # a pinch on a touchpad is the same event
    pressed = "['+', '=', '-', '0'].map(key => { const e = new KeyboardEvent('keydown', { key, ctrlKey: %s, bubbles: true, cancelable: true }); document.body.dispatchEvent(e); return e.defaultPrevented; })"
    assert app.js(pressed % "true") == [True] * 4 and app.js(pressed % "false") == [False] * 4


def test_only_what_undo_cannot_bring_back_is_red(app):
    app.js("workspacePage(S.overview.workspaces[0])")
    app.until("tab().data")
    red = "[...document.querySelectorAll('.risk, .lost')].map(b => b.textContent)"
    assert app.js(red) == ["Remove workspace…"]
    app.js("document.querySelector('.risk').click()")
    app.until("document.getElementById('ask')")
    assert app.js("[...document.querySelectorAll('#ask .lost')].map(b => b.textContent)") == ["Remove workspace"]
    outline = "getComputedStyle(document.activeElement).outlineStyle"
    assert app.js("document.activeElement.textContent") == "Keep it" and app.js(outline) == "none"
    app.js("document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Tab', bubbles: true}))")
    assert app.js(outline) == "solid"  # who moves with the keyboard sees where they are
    app.js("document.querySelector('#ask button').click()")
    app.js("document.querySelector('.set input[type=checkbox]').click()")
    assert app.js(red) == ["Stop looking after it…", "Remove workspace…"]


def test_the_technical_report_has_a_tab_of_its_own(app):
    app.js("local('settings', 'Settings')")
    app.until("S.about")
    assert not app.js("document.querySelector('.report')")
    app.js("[...document.querySelectorAll('#view .sec')].at(-1).querySelector('.set > div:last-child button').click()")
    app.until("S.on === 'technical' && document.querySelectorAll('.report section').length > 2")


def test_the_slash_list_in_the_chat(app):
    write = "(t => { const s = document.getElementById('say'); s.focus(); s.value = t; s.dispatchEvent(new Event('input')); })(%s)"
    press = "document.getElementById('say').dispatchEvent(new KeyboardEvent('keydown', {key: %s, bubbles: true, cancelable: true}))"
    names = "[...document.querySelectorAll('#slash .r b')].map(e => e.textContent).join()"
    chosen = "(document.querySelector('#slash [aria-selected=true] b') || {textContent: ''}).textContent"
    app.js("document.hasFocus = () => true; 0")
    app.js(write % "'/'")
    app.until(f"{names}.startsWith('/plan,/move,/copy')")
    assert app.js(f"{names}.split(',').length") == 13 and app.js(chosen) == "/plan"
    app.js(write % "'/d'")
    app.until(f"{names} === '/delete,/duplicates'")
    app.js(press % "'ArrowDown'")
    assert app.js(chosen) == "/duplicates"
    app.js(write % "'/mo'")
    app.until(f"{names} === '/move,/models'")
    app.js(press % "'Enter'")  # it is written, not sent
    app.until("document.getElementById('say').value === '/move ' && document.querySelector('#slash .now')")
    assert app.js("document.querySelector('#slash .now').textContent") == "which files" and app.js("S.log.length") == 0
    app.js(press % "'Enter'")
    assert app.js("S.log.length") == 0 and app.js("document.getElementById('say').value") == "/move "  # a part is missing
    app.js(write % "'/duplicates '")
    app.until("slash && slash.picks && slash.picks.length")
    assert app.js(chosen) == ""  # it may be left empty: Enter looks in the whole workspace
    app.js(write % "'/move all markdown files'")
    app.until("slash && slash.next")
    app.js(press % "'Tab'")
    app.until("document.querySelector('#slash .now')?.textContent === 'which folder'")
    assert app.js("document.querySelector('#slash .say b').textContent") == "all markdown files" and app.js(chosen) == "Archive"
    app.js(write % "'/move all markdown files to Arch'")
    app.until(f"{names} === 'Archive,Browse…'")
    assert app.js(chosen) == ""  # it may be a new folder: Enter sends what is written
    app.js(press % "'Tab'")
    app.until("document.getElementById('say').value === '/move all markdown files to Archive' && slash && !slash.picks.length")
    app.js(press % "'Enter'")
    app.until("tab().kind === 'preview' && !S.busy")
    assert app.js("tab().title") == "Move 3 files to Archive" and app.js("!document.querySelector('#slash .sl')") and app.js("S.log[0].text") == "/move all markdown files to Archive"
    app.js(write % "'/'")
    app.until("document.querySelector('#slash .sl')")
    app.js(press % "'Escape'")
    assert app.js("!document.querySelector('#slash .sl') && document.getElementById('say').value === '/'")
    app.js(write % "'either / or'")
    app.js("new Promise(r => setTimeout(r, 200))")
    assert app.js("!document.querySelector('#slash .sl')")
