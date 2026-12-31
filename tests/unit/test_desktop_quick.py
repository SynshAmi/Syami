"""The quick search: its shortcut key, Syami ready without a window, and what it may do."""
from __future__ import annotations

import os
import threading
import time
from types import SimpleNamespace
import winreg

import pytest

from syami.interface.desktop import __main__ as start, hotkey, settings
from syami.interface.desktop.quick import Finder, Found, Quick

KEYS = "Ctrl+Alt+Shift+F11"  # one that nobody has


def until(true, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if true():
            return True
        time.sleep(0.01)
    return False


@pytest.mark.parametrize("keys, code", [("Ctrl+Shift+Space", (6, 0x20)), ("Alt+F1", (1, 0x70)), ("Win+Shift+9", (12, 0x39)), ("Shift+A", None),
                                        ("A", None), ("Ctrl+Ctrl+A", None), ("Ctrl+F13", None), ("Ctrl+Enter", None), ("Ctrl+", None), ("", None)])
def test_what_is_a_shortcut(keys, code):
    assert hotkey.parse(keys) == code
    assert settings._valid("quick_keys", keys) is (code is not None)


def test_a_shortcut_another_program_has_is_said_and_given_back():
    one, two = (hotkey.Calls(lambda: None, lambda: None, lambda: None) for _ in range(2))
    try:
        assert one.use(KEYS) and not two.use(KEYS)
        assert not one.use(None) and two.use(KEYS)
    finally:
        one.close()
        two.close()
    assert not one._thread.is_alive() and not one.use(KEYS)


def test_the_key_reaches_syami():
    pressed = []
    calls = hotkey.Calls(lambda: pressed.append(1), lambda: None, lambda: None)
    try:
        calls._user.PostMessageW(calls._hwnd, hotkey._WM_HOTKEY, 1, 0)  # what Windows sends
        assert until(lambda: pressed)
    finally:
        calls.close()


def test_starting_syami_opens_the_one_that_waits_without_a_window(syami_home):
    rung = []
    assert not hotkey.ring()
    bell = hotkey.Doorbell(lambda: rung.append(1))
    assert hotkey.ring() and until(lambda: rung)
    bell.close()
    hotkey.Doorbell(lambda: rung.append(2)).close()
    assert rung == [1] and not hotkey.ring()


def test_starting_with_windows_is_written_and_taken_back():
    key = rf"Software\SyamiTestStart{os.getpid()}"
    try:
        hotkey.start_with_windows(True, key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as run:
            assert winreg.QueryValueEx(run, "Syami")[0].endswith('" -m syami.interface.desktop --ready')
        hotkey.start_with_windows(False, key)
        hotkey.start_with_windows(False, key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as run:
            assert winreg.QueryInfoKey(run)[1] == 0
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


# --- the window -----------------------------------------------------------------------------------------------------

@pytest.fixture
def box():
    """A quick search over made-up files; everything done to it happens on its own thread."""
    asked, opened, all_of = [], [], []
    files = [Found(1, "lentils.docx", "Recipes", "word"), Found(2, "untitled.txt", "Recipes", "text")]
    finder = Finder(lambda: ([(7, "Home"), (None, "All workspaces")], 0), lambda text, place: asked.append((text, place)) or (files if "soup" in text else []),
                    lambda one, explorer: opened.append((one, explorer)) or ("Not opened: it is gone." if one == 2 else ""), lambda: "dark",
                    lambda text, place: all_of.append((text, place)))
    quick = Quick(finder)

    def do(job):
        done, out = threading.Event(), []
        quick.do(lambda: (out.append(job(quick._window)), done.set()))
        assert done.wait(5)
        return out[0]

    def write(text):
        do(lambda w: (w.words.delete(0, "end"), w.words.insert(0, text), w._typed()))
        assert until(lambda: do(lambda w: w._said_for and w._said_for[0] == text))

    yield SimpleNamespace(quick=quick, do=do, write=write, asked=asked, opened=opened, all_of=all_of, shown=lambda: quick.shown)
    quick.close()
    assert not quick._thread.is_alive()


def test_press_type_open_and_it_stays_until_it_is_closed(box):
    box.quick.press()
    assert until(box.shown)
    box.write("grandma soup")
    assert box.asked == [("grandma soup", 7)]
    box.do(lambda w: w._open())
    assert until(lambda: box.opened == [(1, False)]) and box.shown()
    box.do(lambda w: w.hide())  # its cross, or Esc
    assert not box.shown()
    box.quick.press()  # the same window, empty again
    assert until(box.shown) and box.do(lambda w: (w.words.get(), w._found)) == ("", [])
    box.do(lambda w: setattr(w, "front", True))  # a test may not take the keyboard from whoever has it
    box.quick.press()
    assert until(lambda: not box.shown())


def test_covered_by_another_window_the_key_brings_it_back_with_its_results(box):
    box.quick.press()
    assert until(box.shown)
    box.write("soup")
    box.do(lambda w: (setattr(w, "_since", 0), setattr(w.root, "focus_get", lambda: None), w._look_away()))
    assert box.shown() and not box.do(lambda w: w.front)
    box.quick.press()
    assert until(lambda: box.do(lambda w: w.front)) and box.do(lambda w: (w.words.get(), len(w._found))) == ("soup", 2)


def test_the_buttons_and_the_menu_of_a_file(box):
    at = lambda w, row: SimpleNamespace(x=200, y=w._px(64 + 54 * row + 20), x_root=300, y_root=300, state=0)
    box.quick.press()
    assert until(box.shown)
    box.write("soup")
    box.do(lambda w: w._right(at(w, 1)))
    assert box.do(lambda w: (w._chosen, [name for name, _, _ in w._menu._ways])) == (1, ["Open", "Show in Explorer"])
    box.do(lambda w: (w._menu.key("<Down>"), w._menu.key("<Return>")))
    assert until(lambda: box.opened == [(2, True)]) and box.do(lambda w: w._menu) is None
    box.do(lambda w: (w._right(at(w, 0)), w._menu.key("<Escape>")))
    assert box.shown() and box.do(lambda w: w._menu) is None
    box.do(lambda w: w._right(at(w, 2)))  # the last row is no file
    assert box.do(lambda w: w._menu) is None
    middle = lambda zone: SimpleNamespace(x=(zone[0] + zone[2]) // 2, y=(zone[1] + zone[3]) // 2, x_root=0, y_root=0, state=0)
    box.do(lambda w: w._pressed(middle(next(z for z, job in w._zones if job == w._place_menu))))
    assert box.do(lambda w: [name for name, _, _ in w._menu._ways]) == ["Home", "All workspaces"]
    box.do(lambda w: (w._menu._choose(1), w._menu._take()))
    assert until(lambda: ("soup", None) in box.asked)
    box.do(lambda w: w._pressed(middle(next(z for z, job in w._zones if job == w.hide))))
    assert not box.shown()


@pytest.mark.parametrize("look", ["dark", "light"])
def test_the_glass_has_round_corners_and_a_shadow(look):
    from syami.interface.desktop import quick_look

    for scale in (1, 1.25, 2):
        picture = quick_look.surround(look, round(690 * scale), round(64 * scale), scale)
        see = lambda x, y: picture.getpixel((round(x * scale), round(y * scale)))[3]
        assert picture.size == (round(690 * scale) + 2 * round(34 * scale), round(64 * scale) + 2 * round(34 * scale))
        assert see(34 + 345, 34 + 32) == 255 and see(35, 35) < 255 and 0 < see(34 + 345, 34 + 64 + 4) < 255 and see(1, 1) < 5


def test_it_ends_at_any_moment():
    """Closed right after the key, or while it searches: it used to wait for ever (2026-12-30)."""
    slow = Finder(lambda: ([(1, "Home")], 0), lambda *_: time.sleep(0.2) or [], lambda *_: "", lambda: "light", lambda *_: None)
    for wait in (0, 0, 0.05, 0.3):
        quick = Quick(slow)
        for _ in range(3):
            quick.press()
        time.sleep(wait)
        quick.do(lambda quick=quick: quick._window._search())
        quick.close()
        assert not quick._thread.is_alive()


def test_what_cannot_be_opened_is_said_and_the_window_stays(box):
    box.quick.press()
    assert until(box.shown)
    box.write("soup")
    box.do(lambda w: (w._choose(1), w._open(explorer=True)))
    assert until(lambda: box.do(lambda w: w._note) == "Not opened: it is gone.") and box.shown() and box.opened == [(2, True)]


def test_the_last_row_shows_the_same_search_in_syami(box):
    box.quick.press()
    assert until(box.shown)
    box.write("soup")
    box.do(lambda w: [w._choose(w._chosen + 1) for _ in range(5)])  # down, past the last file
    assert box.do(lambda w: w._chosen) == 2
    box.do(lambda w: w._open())
    assert until(lambda: not box.shown()) and box.all_of == [("soup", 7)] and box.opened == []
    box.quick.press()
    assert until(box.shown)
    box.write("nothing")  # nothing to show there either
    box.do(lambda w: (w._choose(0), w._open()))
    assert box.shown() and len(box.all_of) == 1


def test_enter_never_opens_what_older_words_found(box):
    box.quick.press()
    assert until(box.shown)
    box.write("soup")
    box.do(lambda w: (w.words.insert("end", " other"), w._open()))
    assert until(lambda: ("soup other", 7) in box.asked) and box.opened == []
    box.do(lambda w: w._other_place(1))
    assert until(lambda: ("soup other", None) in box.asked)
    box.write("nothing")
    assert "Nothing found" in box.do(lambda w: w._note)


def test_the_cross_answers_the_pointer_and_is_plain_again_after(box):
    box.quick.press()
    assert until(box.shown)

    def point(w, x):
        w._pointed(SimpleNamespace(x=x, y=w._px(20)))
        return w._over == w.hide
    assert box.do(lambda w: point(w, w._zones[0][0][0] + 5)) and not box.do(lambda w: point(w, w._words_at + 5))
    box.do(lambda w: point(w, w._zones[0][0][0] + 5))
    box.do(lambda w: w.hide())
    assert box.do(lambda w: w._over) is None


# --- Syami without a window -------------------------------------------------------------------------------------------

@pytest.fixture
def running(monkeypatch, syami_home):
    """Syami's own loop, with a window, a session and a shortcut key that are never real."""
    log: list[str] = []
    state = SimpleNamespace(log=log, stays=True, asks=[True, False], leaves=True)

    class Shown:
        closed = threading.Event()
        closed.set()
        end = send = None
        load = lambda self, receive: log.append("window")  # noqa: E731
        shape = lambda self: None  # noqa: E731
        close = lambda self: None  # noqa: E731

    session = SimpleNamespace(begin=lambda: None, close=lambda: log.append("end"), stays=lambda: state.stays, updating=False, left=False, on_leave=None)
    monkeypatch.setattr("syami.interface.desktop.service.DesktopSession", lambda *a, **k: session)
    monkeypatch.setattr("syami.interface.desktop.bridge.Bridge", lambda *a: SimpleNamespace(receive=None, close=lambda: None))
    monkeypatch.setattr("syami.interface.desktop.hotkey.start_with_windows", lambda on: log.append(f"with windows {on}"))
    monkeypatch.setattr(start, "_window", Shown)
    monkeypatch.setattr(start, "_may_leave", lambda _: log.append("may leave") or state.leaves)
    state.ready = SimpleNamespace(wait=lambda: log.append("wait") or state.asks.pop(0), use=lambda wanted: True, close=lambda: None, over=False)
    monkeypatch.setattr(start, "_Ready", lambda _: state.ready)
    return state


def test_closing_the_window_leaves_syami_ready_and_it_opens_again(running):
    assert start._show(start._Opening()) == 0
    assert running.log == ["window", "wait", "window", "wait", "may leave", "end"]


def test_started_with_windows_there_is_no_window_until_one_is_asked_for(running):
    assert start._show(start._Opening(False), hidden=True) == 0
    assert running.log == ["wait", "window", "wait", "may leave", "end"]


def test_quit_by_the_clock_ends_syami_with_its_window_open(running):
    running.ready.over = True
    assert start._show(start._Opening()) == 0
    assert running.log == ["window", "may leave", "end"]


def test_the_icon_by_the_clock_is_there_with_always_whether_or_not_a_window_is_open(monkeypatch):
    icon, front = [], []
    monkeypatch.setattr("syami.interface.desktop.hotkey.Calls", lambda *a: SimpleNamespace(use=lambda k: True, show_icon=icon.append, close=lambda: None))

    def refused(on):
        raise OSError
    monkeypatch.setattr("syami.interface.desktop.hotkey.start_with_windows", refused)
    monkeypatch.setattr(start, "settings_now", lambda: {"quick": "always", "quick_keys": "Alt+F9"})
    ready = start._Ready(SimpleNamespace(places=None, look_up=None, open_found=None, shortcut=None))
    try:
        assert icon == [True]
        ready.window = SimpleNamespace(to_front=lambda: front.append("front"), end=lambda: front.append("end"))
        ready._open()
        ready._quit()
        assert front == ["front", "end"] and ready.over and ready._asked.empty()
    finally:
        ready.close()


def test_turned_off_it_no_longer_starts_with_windows(running):
    running.stays = False
    assert start._show(start._Opening(False), hidden=True) == 0
    assert running.log == ["with windows False", "end"]


def test_otherwise_closing_the_window_ends_syami(running):
    running.stays = False
    assert start._show(start._Opening()) == 0
    assert running.log == ["window", "may leave", "end"]


# --- the search behind it ---------------------------------------------------------------------------------------------

from tests.integration.test_desktop_service import coordinator, desktop, env, ids  # noqa: E402, F401  fixtures


def one(found, name):
    return next(f for f in found if f.name == name)


def test_it_searches_and_opens_and_leaves_the_conversation_alone(desktop, env):  # noqa: F811
    places, at = desktop.places()
    here, launcher = places[at][0], desktop.coordinator._launcher
    asked = desktop.ask("move all markdown files to Archive")
    waiting, handle = desktop.coordinator.pending_confirmation(), desktop.coordinator.last_handle_number
    found = desktop.look_up("kalman notes", here)
    summary = one(found, "summary.md")
    assert summary.group == "markdown" and "Notes" in summary.folder
    assert desktop.open_found(summary.document_id) == "" and launcher.opened[-1].endswith("summary.md")
    assert desktop.coordinator.pending_confirmation() == waiting is not None and desktop.coordinator.last_handle_number == handle
    assert desktop.approve(asked["open"]["id"], asked["open"]["token"]) and (env.root / "Archive" / "summary.md").is_file()


def test_a_risky_file_is_not_opened_from_it_and_a_missing_one_is_said(desktop, env):  # noqa: F811
    launcher = desktop.coordinator._launcher
    risky = one(desktop.look_up("tool.py", None), "tool.py")
    assert "isn’t opened from here" in desktop.open_found(risky.document_id) and not launcher.opened
    assert desktop.coordinator.pending_confirmation() is None
    assert desktop.open_found(risky.document_id, explorer=True) == ""
    raft = one(desktop.look_up("raft", None), "raft.txt")
    (env.root / "Archive" / "raft.txt").unlink()
    assert desktop.open_found(raft.document_id).startswith("Not opened: ")


def test_the_settings_of_the_key(desktop):  # noqa: F811
    from syami.interface.desktop.service import DesktopError

    assert desktop.quick() == {"can": False} and not desktop.stays()
    taken, used = {"Alt+F9"}, []
    desktop.shortcut = lambda s: used.append(s["quick_keys"]) or s["quick"] != "off" and s["quick_keys"] not in taken
    assert desktop.quick() == {"can": True, "mode": "open", "keys": "Ctrl+Shift+Space", "works": True} and not desktop.stays()
    assert desktop.quick(mode="always")["mode"] == "always" and desktop.stays()
    assert desktop.quick(keys="Ctrl+Alt+S")["keys"] == "Ctrl+Alt+S"
    with pytest.raises(DesktopError, match="Another program already uses Alt\\+F9"):
        desktop.quick(keys="Alt+F9")
    assert desktop.quick()["keys"] == used[-1] == "Ctrl+Alt+S"  # the one that worked is back
    with pytest.raises(DesktopError, match="Use Ctrl"):
        desktop.quick(keys="A")
    for keys in ("Ctrl+J", "Ctrl+C", "Ctrl+1", "Alt+F4"):  # taken from every program, if it were allowed
        with pytest.raises(DesktopError, match="Other programs use"):
            desktop.quick(keys=keys)
    desktop.quick(waiting=True)
    assert used[-1] is None and desktop.quick()["keys"] == used[-1] == "Ctrl+Alt+S"  # at rest while new ones are awaited; cancelled
    for refused in ("A", "Ctrl+J", "Alt+F9"):
        desktop.quick(waiting=True)
        with pytest.raises(DesktopError):
            desktop.quick(keys=refused)
        assert used[-1] == "Ctrl+Alt+S"
    desktop.quick(waiting=True)
    assert desktop.quick(keys="Ctrl+Alt+S")["works"] and used[-1] == "Ctrl+Alt+S"  # the same again
    assert desktop.quick(keys="Ctrl+Shift+J")["keys"] == "Ctrl+Shift+J"
    assert desktop.quick(mode="off")["mode"] == "off" and not desktop.stays()


def test_a_search_goes_on_in_the_window_that_is_open_or_in_a_new_one(monkeypatch):
    said, session = [], SimpleNamespace(places=None, look_up=None, open_found=None, ask_for=lambda *a: said.append(a), shortcut=None)
    monkeypatch.setattr(start._Ready, "use", lambda self, wanted: True)
    ready = start._Ready(session)
    try:
        ready._show_all("soup", 7)
        assert said == [("soup", 7)] and ready._asked.get_nowait() == "open"
        ready.window, ready.send = SimpleNamespace(to_front=lambda: said.append("front")), said.append
        ready._show_all("soup", None)
        assert said[1:] == [("soup", None), {"asked": True}, "front"] and ready._asked.empty()
    finally:
        ready.close()
