"""Starting the window: without a terminal, whatever goes wrong before it shows is said in a message box."""
import sqlite3

import pytest

from syami.interface.desktop import __main__ as start


@pytest.fixture
def said(monkeypatch, syami_home):
    texts: list[str] = []
    monkeypatch.setattr(start, "_say", texts.append)
    monkeypatch.setattr(start, "_window", lambda: Shown())
    Shown.closed = 0
    return texts


class Shown:
    """A window that is never really opened."""
    closed = 0

    def close(self):
        Shown.closed += 1


def test_a_damaged_index_is_said_and_left_alone(said, syami_home):
    syami_home.mkdir(parents=True, exist_ok=True)
    (syami_home / "syami.db").write_text("this is no database")
    assert start.main() == 1
    assert Shown.closed == 1  # the window that opened meanwhile doesn't stay behind the message
    assert "damaged" in said[0] and str(syami_home / "syami.db") in said[0]
    assert (syami_home / "syami.db").read_text() == "this is no database"


@pytest.mark.parametrize("error, words", [(ModuleNotFoundError("x"), "setup.cmd"), (sqlite3.OperationalError("x"), "try again"),
                                          (PermissionError(r"C:\private\name.txt"), "syami.log")])
def test_any_other_failure_is_said_without_its_own_words(said, monkeypatch, error, words):
    def fail(*_):
        raise error

    monkeypatch.setattr(start, "_run", fail)
    assert start.main() == 1
    assert words in said[0] and "private" not in said[0]

@pytest.mark.parametrize("answer, background, leaves, started", [(6, True, True, 1), (6, False, False, 1), (7, True, True, 0), (2, True, False, 0)])
def test_the_question_outside_the_window_has_the_same_three_answers(said, monkeypatch, answer, background, leaves, started):
    """Yes, No and Cancel: go on in the background, stop, stay open."""
    from types import SimpleNamespace

    from syami.interface import background as hidden

    asked, starts = [], []
    windows = SimpleNamespace(user32=SimpleNamespace(GetSystemMetrics=lambda _: 0, MessageBoxW=lambda *a: asked.append(a) or answer))
    monkeypatch.setattr(start.ctypes, "windll", windows)
    monkeypatch.setattr(hidden, "continue_in_background", lambda: starts.append(1) or background)
    session = SimpleNamespace(left=False, coordinator=SimpleNamespace(closing_state=lambda: "indexing"))
    assert start._may_leave(session) is leaves and len(starts) == started
    assert "stops it" in asked[0][1] and "resumes from where it left off" in asked[0][1] and "keep Syami open" in asked[0][1]
    assert bool(said) is (answer == 6 and not background)
    session.left = True  # already answered in the window: not asked twice
    assert start._may_leave(session) and len(asked) == 1


def test_the_window_opens_beside_the_rest_and_is_given_once(monkeypatch):
    made = []
    monkeypatch.setattr(start, "_window", lambda: made.append(Shown()) or made[-1])
    opening = start._Opening()
    assert opening.take() is made[0] and opening.take() is made[1]  # kept open after all: a new window
    before = Shown.closed
    opening.drop()
    assert Shown.closed == before  # a window in use is closed by the one who uses it

    def fails():
        raise start.sqlite3.OperationalError("no window")

    monkeypatch.setattr(start, "_window", fails)
    with pytest.raises(sqlite3.OperationalError):
        start._Opening().take()
    start._Opening().drop()


def test_the_search_library_is_not_loaded_with_the_window():
    """It takes a second or two, which was most of the wait when Syami opened (2026-12-30)."""
    import subprocess
    import sys
    code = "import sys, syami.interface.desktop.service, syami.interface.desktop.bridge, syami.application.recovery; print('lancedb' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.split() == ["False"]
