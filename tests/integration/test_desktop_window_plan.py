"""/plan and Tab in the real window: the page says what is missing, nothing changes before the yes, and undo takes all of it back."""
import time

from tests.integration.test_desktop_window import app  # noqa: F401  fixture


def write(app, field, text):  # noqa: F811
    app.js(f"(() => {{ const e = document.querySelector('{field}'); e.focus(); if (e.select) e.select(); }})()")
    app.window.call("Input.insertText", {"text": text})


def key(app, name, code):  # noqa: F811
    for kind in ("keyDown", "keyUp"):
        app.window.call("Input.dispatchKeyEvent", {"type": kind, "key": name, "code": name, "windowsVirtualKeyCode": code})


def click(app, words):  # noqa: F811
    app.js(f"[...document.querySelectorAll('#view button')].find(b => b.offsetParent && b.textContent === '{words}').click()")


def says(app, words):  # noqa: F811
    app.until(f"document.querySelector('.pn .g').textContent === '{words}'")


def test_a_plan_from_the_first_word_to_the_undo(app):  # noqa: F811
    root = app.env.root
    before = sorted(p for p in root.rglob("*"))
    app.js("send('/plan')")
    says(app, "Which files is it about?")
    assert app.js("document.activeElement.id") == "clue" and app.js("$('rest').hidden")
    write(app, "#clue", "kalman")
    says(app, "Found 3 files. What should happen to them?")
    click(app, "Rename")
    says(app, "Type one new name for the 3 files.")
    write(app, "#val", "a:b")
    says(app, "Windows doesn’t allow : in a name.")
    write(app, "#val", "Part")
    says(app, "Ready. Nothing changes until you have seen the whole plan.")
    click(app, "+ Add another action")
    says(app, "What should happen to the 3 files next?")
    assert app.js("[...document.querySelectorAll('.sg button')].map(b => b.textContent)") == ["Move", "Copy", "Sort"]
    click(app, "Move")
    app.js("(() => { const d = $('dest'); d.value = '*'; d.dispatchEvent(new Event('change')); })()")
    says(app, "Name the new folder.")
    write(app, "#val", "Set")
    app.until("$('review') && !$('review').disabled")
    app.js("$('review').click(); $('review').click()")
    app.until("tab().kind === 'preview' && !S.busy")
    assert app.js("tab().title") == "Rename and move 3 files" and app.js("S.tabs.length") == 2
    assert app.js("[...document.querySelectorAll('.what li')].map(x => x.textContent)") == ["Rename the 3 files to Part (1), (2) …", "Move the 3 files to Set, a new folder"]
    assert sorted(p for p in root.rglob("*")) == before
    app.js("document.querySelector('.pn .go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    assert app.js("document.querySelector('.pn h1').textContent") == "Renamed and moved 3 files"
    assert sorted(p.name for p in (root / "Set").iterdir()) == [f"Part ({n}).md" for n in (1, 2, 3)]
    app.js("document.querySelector('.pn .un').click()")
    app.until("tab().kind === 'preview' && !S.busy")
    app.js("document.querySelector('.go').click()")
    app.until("tab().kind === 'report' && !S.busy")
    assert sorted(p for p in root.rglob("*")) == before


def test_a_plan_can_be_changed_and_cancelled(app):  # noqa: F811
    before = sorted(p for p in app.env.root.rglob("*"))
    app.js("send('/plan kalman')")
    says(app, "Found 3 files. What should happen to them?")
    app.js("addFilter(tab().p, 'size')")
    says(app, "No file is left. Change a filter.")
    click(app, "Remove “size over 100 KB” (3 files)")
    says(app, "Found 3 files. What should happen to them?")
    click(app, "Delete")
    app.until("$('review') && !$('review').disabled")
    app.js("$('review').click()")
    app.until("tab().kind === 'preview' && !S.busy")
    click(app, "Change the plan")
    says(app, "Ready. Nothing changes until you have seen the whole plan.")
    assert app.js("$('clue').value") == "kalman"
    click(app, "Cancel")
    assert app.js("S.log.at(-1).text") == "Plan cancelled. Nothing was changed." and app.js("S.tabs.map(t => t.kind)") == ["home"]
    assert sorted(p for p in app.env.root.rglob("*")) == before
    end = time.monotonic() + 5
    while app.session._plans and time.monotonic() < end:
        time.sleep(0.05)
    assert not app.session._plans  # nothing of it is kept


def test_tab_writes_and_never_sends(app):  # noqa: F811
    write(app, "#say", "mo")
    app.until("ghost")
    key(app, "Tab", 9)
    assert app.js("$('say').value") == "move " and app.js("document.activeElement.id") == "say"
    write(app, "#say", "/und")
    app.until("slash")
    key(app, "Tab", 9)
    assert app.js("$('say').value") == "/undo" and app.js("S.log.length") == 0
    write(app, "#say", "notes")
    time.sleep(0.3)
    key(app, "Tab", 9)
    assert app.js("document.activeElement.id") != "say"  # nothing to complete: on to the next button, as always


def test_the_files_and_the_choices_are_in_sight_together(app):  # noqa: F811
    app.window.call("Emulation.setDeviceMetricsOverride", {"width": 1536, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    app.js("send('/plan')")
    app.until("tab().kind === 'plan' && $('clue')")
    assert app.js("$('found').textContent") == "The files you mean are listed here." and app.js("$('end').children.length") == 0  # nothing to cancel yet
    write(app, "#clue", "kalman")
    says(app, "Found 3 files. What should happen to them?")
    assert app.js("(() => { const a = $('clue').getBoundingClientRect(), b = $('found').getBoundingClientRect(); return b.left > a.right && b.top < a.bottom && b.width > 280; })()")
    app.window.call("Emulation.setDeviceMetricsOverride", {"width": 1000, "height": 800, "deviceScaleFactor": 1, "mobile": False})
    assert app.js("$('found').getBoundingClientRect().top > $('end').getBoundingClientRect().top")  # narrow: below them
