"""Several limits in one instruction: kind, date, size, folder and an exception, read together as a search reads them (2026-12-30)."""
from datetime import datetime, timedelta
import os

import pytest

from tests.integration.test_desktop_service import coordinator, desktop, env  # noqa: F401  fixtures


@pytest.fixture
def java(desktop, env):  # noqa: F811
    now = datetime.now()
    last, old = ((now.replace(day=1) - timedelta(days=5)).timestamp(), (now - timedelta(days=200)).timestamp())
    for sub in ("A", "B"):
        for name, size, when in ((f"BigLast{sub}.java", 60_000, last), (f"SmallLast{sub}.java", 2_000, last), (f"BigNow{sub}.java", 60_000, now.timestamp()),
                                 (f"BigOld{sub}.java", 90_000, old), (f"NoteLast{sub}.txt", 70_000, last)):
            env.write(f"{sub}/{name}", "x" * size)
            os.utime(env.root / sub / name, (when, when))
    (env.root / "x").mkdir()
    env.index()

    def files(words):
        reply = desktop.ask(words)
        return sorted(os.path.basename(o["from"]) for o in (reply.get("open") or {}).get("operations", []) if o["from"]), reply
    return files


BOTH = ["BigLastA.java", "BigLastB.java"]


@pytest.mark.parametrize("words, wanted", [
    ("move all java files modified last month which are above 50 kb into x folder", BOTH),
    ("move all java files modified last month above 50 kb into x", BOTH),
    ("move java files modified last month and larger than 50 kb to x", BOTH),
    ("copy every java file that was modified last month and is over 50 kb to x", BOTH),
    ("move all java files above 50 kb modified last month to a new folder called Big", BOTH),
    ("move all java files in A modified last month which are larger than 50 kb into x folder", ["BigLastA.java"]),
    ("move all java files modified last month above 50 kb in A into x", ["BigLastA.java"]),
    ("move all java files modified last month which are above 50 kb except BigLastB.java into x folder", ["BigLastA.java"]),
    ("move all java files from A that were modified last month to x", ["BigLastA.java", "SmallLastA.java"]),
    ("move all java files above 50 kb except the ones in B into x", ["BigLastA.java", "BigNowA.java", "BigOldA.java"]),
    ("delete all java files smaller than 10 kb", ["SmallLastA.java", "SmallLastB.java"]),
    ("move java files older than 3 months to x", ["BigOldA.java", "BigOldB.java"]),
    ("move files older than 3 months to x", ["BigOldA.java", "BigOldB.java"]),
    ("move all files modified last month over 65 kb to x", ["NoteLastA.txt", "NoteLastB.txt"])])
def test_every_limit_counts(java, words, wanted):
    found, reply = java(words)
    assert found == wanted, reply["text"]


@pytest.mark.parametrize("words", [
    "move all java files not modified last month to x", "move all java files modified last month or above 80 kb to x",
    "move the java files from last month that my brother liked to x", "delete all java files smaller than 10 kb that are not in A"])
def test_what_is_not_certain_is_asked(java, words):
    assert java(words)[0] == []


def test_words_for_shown_results_still_mean_them(java, desktop):  # noqa: F811
    shown = desktop.search("java files modified last month")
    reply = desktop.ask("move the last 2 to x", active=shown["id"], lists=[shown["id"]])
    assert len([o for o in reply["open"]["operations"] if o["from"]]) == 2


def test_a_folder_called_like_a_year_is_a_folder(java, desktop, env):  # noqa: F811
    env.write("2024/one.java", "x")
    env.index()
    assert java("move all java files in 2024 to x")[0] == ["one.java"]


@pytest.mark.parametrize("words", ["move all java files to Old and then delete the empty folders", "move all java files to Old, then delete all txt files",
                                   "copy all java files to Old and delete the txt files"])
def test_a_second_step_is_never_part_of_the_folders_name(java, words):
    sources, reply = java(words)
    assert sources == [] and "two changes" in reply["text"]


def test_a_folder_with_and_in_its_name_is_still_one_change(java):
    assert java("move all java files older than 3 months to Copy and Move Notes")[1]["open"]["title"] == "Move 2 files to Copy and Move Notes"


def test_screenshots_and_the_like_can_be_deleted_by_age(java, env):  # noqa: F811
    for name, days in (("Screenshot 1.png", 500), ("Screenshot 2.png", 3), ("cat.png", 500)):
        env.write(f"A/{name}", "x")
        when = (datetime.now() - timedelta(days=days)).timestamp()
        os.utime(env.root / "A" / name, (when, when))
    env.index()
    assert java("delete screenshots older than a year")[0] == ["Screenshot 1.png"]
