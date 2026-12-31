"""Files inside a program's folder are never taken by a description, and of identical files one always stays (2026-12-28)."""
import os

import pytest

from syami.application.programs import without_including
from syami.application.tasks.planning import default_protected
from syami.interface.desktop.service import DesktopError
from tests.integration.test_desktop_service import coordinator, desktop, env, sources  # noqa: F401  fixtures


@pytest.fixture
def program(env):  # noqa: F811
    """An unpacked installer beside ordinary files, with a file that is also elsewhere."""
    for name in ("setup.exe", "core.dll", "ui.dll", "readme.txt", "bin/helper.exe"):
        env.write(f"Installer/{name}", f"part {name}")
    env.write("Inbox/tool.exe", "a tool")
    for name in ("a/photo list.txt", "b/photo list copy.txt", "c/third.txt", "Installer/list.txt"):
        env.write(name, "the same words in every one")
    env.index()
    return env


@pytest.mark.parametrize("text, plain", [
    ("move all exe files to X including program folders", "move all exe files to X"), ("find duplicates, including program files.", "find duplicates"),
    ("delete all exe files including the files in program folders", "delete all exe files")])
def test_the_words_for_including_programs(text, plain):
    assert without_including(text) == (plain, True)


@pytest.mark.parametrize("text", ["include programs", "move all exe files to programs", "notes about the program including tests"])
def test_other_words_are_left_alone(text):
    assert without_including(text) == (text, False)


def test_all_exe_files_leaves_the_program_whole(desktop, program):  # noqa: F811
    reply = desktop.ask(f'move all .exe files to "{program.root / "exe"}"')
    assert sources(reply) == ["invoice.pdf.exe", "tool.exe"]
    assert reply["open"]["programs"].startswith("2 files inside program folders were left out")
    (left,) = reply["open"]["left_in"]  # which ones, to be looked at
    assert left["folder"] == str(program.root / "Installer") and left["count"] == 2
    assert [os.path.basename(p) for p in left["files"]] == ["helper.exe", "setup.exe"]
    assert "every match for" in reply["open"]["read_as"] and "complete list" not in reply["open"]["read_as"]  # nor its number, R1
    more = desktop.ask(reply["open"]["with_programs"])
    assert sources(more) == ["helper.exe", "invoice.pdf.exe", "setup.exe", "tool.exe"] and not more["open"]["programs"]
    assert any("inside a program's folder (Installer)" in w["text"] for w in more["open"]["warnings"])


def test_a_programs_folder_that_is_named_is_meant(desktop, program):  # noqa: F811
    reply = desktop.ask(f'move all .exe files in "{program.root / "Installer"}" to "{program.root / "exe"}"')
    assert "open" in reply, reply["text"]
    assert sources(reply) == ["helper.exe", "setup.exe"] and reply["open"]["approvable"]


def test_only_program_files_match_and_nothing_is_planned(desktop, program):  # noqa: F811
    reply = desktop.ask(f'move all .dll files to "{program.root / "x"}"')
    assert "open" not in reply and "all inside program folders" in reply["text"]


def test_identical_files_are_shown_together_with_one_to_keep(desktop, program):  # noqa: F811
    desktop.coordinator.tasks.set_workspace_roots(())  # the first request after a start (2026-12-31)
    reply = desktop.ask("find duplicates")
    assert desktop.coordinator.tasks.env.workspace_roots
    assert "\\" not in reply["text"] and "R1" not in reply["text"] and reply["text"].startswith("I found ")
    group = next(g for g in reply["open"]["same"] if any(f["name"] == "third.txt" for f in g["files"]))
    assert len(group["files"]) == 3 and not any("Installer" in f["path"] for f in group["files"])
    everything = desktop.ask(reply["again"]["text"])
    assert any(len(g["files"]) == 4 for g in everything["open"]["same"])


def keeping(desktop, view, names):  # noqa: F811
    """The plan of "find duplicates" with the ticks moved: in the set of third.txt only the files called `names` stay."""
    group = next(g for g in view["same"] if any(f["name"] == "third.txt" for f in g["files"]))
    others = [f["path"] for g in view["same"] if g is not group for f in g["files"][:1]]
    return desktop.leave_out(view["id"], view["token"], others + [f["path"] for f in group["files"] if f["name"] in names])


def test_the_file_the_user_keeps_is_the_one_that_stays(desktop, program):  # noqa: F811
    view = desktop.ask("find duplicates")["open"]
    assert view["group"] and view["task"] == "recycle" and len(view["without"]) == len(view["same"])  # one of each stays
    plan = keeping(desktop, view, ["third.txt"])
    assert {"photo list copy.txt", "photo list.txt"} <= set(sources({"open": plan})) and "third.txt" not in sources({"open": plan})
    done = desktop.approve(plan["id"], plan["token"])["open"]
    assert done["id"] == view["id"] and done["same"] == view["same"] and (program.root / "c" / "third.txt").exists()  # both copies are still shown


def test_all_of_a_group_can_never_go(desktop, program):  # noqa: F811
    view = desktop.ask("find duplicates")["open"]
    group = next(g for g in view["same"] if any(f["name"] == "third.txt" for f in g["files"]))
    with pytest.raises(DesktopError, match="keep at least one"):
        keeping(desktop, view, [])
    os.remove(group["files"][0]["path"])  # the one to stay is gone by now
    with pytest.raises(DesktopError, match="keep at least one"):
        desktop.approve(view["id"], view["token"])
    assert all(os.path.exists(f["path"]) for f in group["files"][1:])


def test_a_copy_that_changed_since_is_not_deleted(desktop, program):  # noqa: F811
    view = desktop.ask("find duplicates")["open"]
    (program.root / "c" / "third.txt").write_text("now something else entirely")
    with pytest.raises(DesktopError, match="changed or went away|keep at least one"):
        desktop.approve(view["id"], view["token"])
    assert (program.root / "c" / "third.txt").exists()


def test_the_installed_app_is_protected(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert any(p.endswith(os.path.join("programs", "syami desktop")) for p in default_protected())
