"""The name of a folder a plan makes: read as it was said, and changed on the plan itself (2026-12-30)."""
import os

import pytest

from syami.interface.desktop.service import DesktopError
from tests.integration.test_desktop_service import coordinator, desktop, env  # noqa: F401  fixtures


def going_to(reply):
    assert reply.get("open", {}).get("kind") == "preview", reply["text"]
    return os.path.basename(os.path.dirname(next(o["to"] for o in reply["open"]["operations"] if o["from"])))


@pytest.mark.parametrize("asked", ["move all kalman related files", "move all markdown files", "copy raft.txt"])
@pytest.mark.parametrize("said, name", [
    ("into Java Folder", "Java Folder"), ("to java folder", "java folder"), ("into Java", "Java"), ("into a folder named Java", "Java"),
    ("into a folder Python", "Python"), ("into folder Python", "Python"), ("into a folder named junk folder", "junk folder"),
    ("into a new folder called Junk Folder", "Junk Folder"), ("into the Java folder", "Java"), ("into a Java folder", "Java"),
    ("into my Java folder", "Java"), ("into a new Java folder", "Java"), ('into "Java Folder"', "Java Folder"), ("into a folder called Java please", "Java"),
    ("into Old Java Folder", "Old Java Folder")])
def test_a_new_folder_has_the_name_that_was_said(desktop, env, asked, said, name):  # noqa: F811
    assert going_to(desktop.ask(f"{asked} {said}")) == name


@pytest.mark.parametrize("said", ["into Java Folder", "into java folder", "into the java folder", "into Java", "into a folder named Java", "into folder Java", "into the folder Java"])
def test_a_folder_that_is_there_is_the_one_meant(desktop, env, said):  # noqa: F811
    (env.root / "Java").mkdir()
    assert going_to(desktop.ask(f"move all markdown files {said}")).lower() == "java" and not (env.root / "Java Folder").exists()


def test_the_exact_name_wins(desktop, env):  # noqa: F811
    for name in ("Java", "Java Folder"):
        (env.root / name).mkdir()
    assert going_to(desktop.ask("move all markdown files into Java Folder")) == "Java Folder"
    assert going_to(desktop.ask("move all markdown files into the Java folder")) == "Java"


def test_a_full_path_keeps_every_word(tmp_path):
    from syami.application.tasks.syntax import resolve_known
    folder = tmp_path / "Java Folder"
    assert resolve_known(f'"{folder}"') == resolve_known(str(folder)) == str(folder)
    (tmp_path / "Archive").mkdir()
    assert resolve_known(f"{tmp_path / 'Archive'} folder") == str(tmp_path / "Archive")
    assert resolve_known(f"{folder}{os.sep}Notes") == str(folder / "Notes")


def test_another_name_for_the_folder_a_plan_makes(desktop, env):  # noqa: F811
    plan = desktop.ask("move all markdown files into Java Folder")["open"]
    assert plan["to"] == {"path": str(env.root / "Java Folder"), "name": "Java Folder", "new": True}
    now = desktop.name_folder(plan["id"], plan["token"], " Notes 2026. ")
    assert now["id"] == plan["id"] and now["to"]["name"] == "Notes 2026" and now["approvable"]
    for wrong in ("", "..", "a\\b", "a:b", "what?"):
        with pytest.raises(DesktopError):
            desktop.name_folder(now["id"], now["token"], wrong)
    with pytest.raises(DesktopError):
        desktop.name_folder(plan["id"], plan["token"], "Late")  # the plan has moved on
    done = desktop.approve(now["id"], now["token"])["open"]
    assert done["ok"] and (env.root / "Notes 2026").is_dir() and not (env.root / "Java Folder").exists()
    assert desktop.show_change(done["id"]) == {"opened": "Notes 2026"}


def test_a_folder_that_is_there_is_not_renamed_by_a_plan(desktop, env):  # noqa: F811
    plan = desktop.ask("move all markdown files into Java Folder")["open"]
    (env.root / "Taken").mkdir()
    there = desktop.name_folder(plan["id"], plan["token"], "taken")
    assert there["to"]["new"] is False
    with pytest.raises(DesktopError):
        desktop.name_folder(there["id"], there["token"], "Other")
    assert (env.root / "Taken").is_dir()


def test_the_window_for_the_folder_says_what_it_is_for(desktop):  # noqa: F811
    asked = []
    desktop._pick = lambda title: asked.append(title)
    assert desktop.pick_folder() is None and desktop.pick_folders() is None
    assert asked == ["Choose where the files should go", "Choose one or more folders for Syami"]
