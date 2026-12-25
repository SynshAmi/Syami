"""Starting the window: without a terminal, whatever goes wrong before it shows is said in a message box."""
import sqlite3

import pytest

from syami.interface.desktop import __main__ as start


@pytest.fixture
def said(monkeypatch, syami_home):
    texts: list[str] = []
    monkeypatch.setattr(start, "_say", texts.append)
    return texts


def test_a_damaged_index_is_said_and_left_alone(said, syami_home):
    syami_home.mkdir(parents=True, exist_ok=True)
    (syami_home / "syami.db").write_text("this is no database")
    assert start.main() == 1
    assert "damaged" in said[0] and str(syami_home / "syami.db") in said[0]
    assert (syami_home / "syami.db").read_text() == "this is no database"


@pytest.mark.parametrize("error, words", [(ModuleNotFoundError("x"), "setup.cmd"), (sqlite3.OperationalError("x"), "try again"),
                                          (PermissionError(r"C:\private\name.txt"), "syami.log")])
def test_any_other_failure_is_said_without_its_own_words(said, monkeypatch, error, words):
    def fail():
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
