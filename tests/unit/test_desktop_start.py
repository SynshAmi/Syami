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
