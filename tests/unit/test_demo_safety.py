"""D-128: the demo rehearsal's safety boundaries (tools/demo.py), with disposable folders only.

The rehearsal types lines into a real session; these pin that it can approve nothing but a file task whose every
path lies inside the disposable demo folder and that uses no Recycle Bin, and that it refuses to start unless its
session is confined to its scratch data folder and the demo workspace."""
import importlib.util
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("syami_demo_tool", ROOT / "tools" / "demo.py")
assert _spec is not None and _spec.loader is not None
demo_tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_tool)


@pytest.fixture
def demo(tmp_path):
    folder = tmp_path / "Syami Demo"
    (folder / "Downloads" / "deep").mkdir(parents=True)
    return folder


# --- paths -------------------------------------------------------------------------------------------------------

def test_paths_inside_the_demo_folder_at_any_depth_are_inside(demo):
    for path in (demo, demo / "Downloads", demo / "Downloads" / "deep" / "new folder" / "x.txt",
                 Path(str(demo).upper()) / "Downloads"):  # case does not matter on Windows
        assert not demo_tool.outside_demo(str(path), demo)


def test_absolute_sibling_parent_traversal_and_other_drive_paths_are_outside(demo, tmp_path):
    outside = [
        tmp_path / "fake_profile" / "Downloads" / "a.txt",       # an absolute path elsewhere
        tmp_path / "Syami Demo2" / "a.txt",                      # a sibling sharing the name's prefix
        tmp_path,                                                # the parent
        demo / ".." / "elsewhere" / "a.txt",                     # .. escaping the root
        demo / "Downloads" / ".." / ".." / "x",                  # deeper escape
        Path(os.environ.get("USERPROFILE", "C:\\Users\\someone")) / "Downloads",
    ]
    for path in outside:
        assert demo_tool.outside_demo(str(path), demo), path
    other_drive = "Z:\\Archive\\a.txt" if not str(demo).upper().startswith("Z:") else "Y:\\a.txt"
    assert demo_tool.outside_demo(other_drive, demo)


def test_a_junction_inside_the_demo_folder_that_leads_outside_is_outside(demo, tmp_path):
    target = tmp_path / "real_place"
    target.mkdir()
    link = demo / "Downloads" / "shortcut"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if made.returncode != 0:
        pytest.skip("could not create a junction here")
    assert demo_tool.outside_demo(str(link / "a.txt"), demo)


# --- plans -------------------------------------------------------------------------------------------------------

def op(kind, source=None, destination=None, cross_volume=False, bin_item=None):
    return SimpleNamespace(kind=SimpleNamespace(value=kind), source=source, destination=destination,
                           cross_volume=cross_volume, bin_item=bin_item)


def plan(*operations):
    return SimpleNamespace(operations=operations)


def test_a_plan_entirely_inside_the_demo_folder_may_be_approved(demo):
    d = str(demo)
    safe = plan(op("create_folder", destination=d + "\\Downloads\\deep\\Physics"),
                op("move", d + "\\Downloads\\a.txt", d + "\\Downloads\\deep\\a.txt"),
                op("copy", d + "\\a.pdf", d + "\\Downloads\\a.pdf"),
                op("remove_empty_folder", source=d + "\\Downloads\\deep\\Physics"))
    assert demo_tool.refusal_reason(safe, demo) is None


@pytest.mark.parametrize("operation", [
    op("move", "{demo}\\a.txt", "{real}\\Downloads\\a.txt"),       # destination outside
    op("move", "{real}\\Downloads\\a.txt", "{demo}\\a.txt"),       # source outside
    op("create_folder", destination="{real}\\Downloads\\Documents"),
    op("move", "{demo}\\a.txt", "{demo}\\..\\escape\\a.txt"),     # traversal
    op("recycle", source="{demo}\\a.txt"),                         # the real Recycle Bin, even inside
    op("restore", source="{demo}\\a.txt", destination="{demo}\\a.txt", bin_item="C:\\$Recycle.Bin\\S-1\\$R1.txt"),
    op("move", "{demo}\\a.txt", "{demo}\\b.txt", cross_volume=True),
])
def test_a_plan_with_any_unsafe_step_is_refused(demo, tmp_path, operation):
    fill = {"demo": str(demo), "real": str(tmp_path / "fake_profile")}
    resolved = SimpleNamespace(kind=operation.kind, cross_volume=operation.cross_volume,
                               bin_item=operation.bin_item,
                               source=operation.source.format(**fill) if operation.source else None,
                               destination=operation.destination.format(**fill) if operation.destination else None)
    mixed = plan(op("create_folder", destination=str(demo / "ok")), resolved)
    assert demo_tool.refusal_reason(mixed, demo)


# --- the script ----------------------------------------------------------------------------------------------------

def test_the_shipped_demo_script_names_no_real_folder():
    assert demo_tool.script_problems(demo_tool.SCRIPT) == []


@pytest.mark.parametrize("line", ["organise my Downloads folder", "move 1 to Pictures", "sort the Documents folder by type",
                                  "copy them to Desktop", "clean up my downloads", "create folder C:\\Temp\\x"])
def test_script_lines_that_could_reach_real_folders_are_rejected(line):
    assert demo_tool.script_problems([(line, set(), "")])


# --- the environment -----------------------------------------------------------------------------------------------

def fake_session(db, roots, workspaces=1):
    workspace = SimpleNamespace(roots=tuple(SimpleNamespace(path=str(r)) for r in roots))
    return SimpleNamespace(db_path=db, workspace_summaries=lambda: tuple(SimpleNamespace(workspace=workspace)
                                                                         for _ in range(workspaces)))


def test_the_rehearsal_runs_only_in_its_own_data_folder_and_demo_workspace(tmp_path, demo, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("SYAMI_HOME", str(home))
    demo_tool.verify_disposable(fake_session(home / "syami.db", [demo]), home, demo)  # confined: no error
    demo_tool.verify_disposable(fake_session(None, [demo]), home, demo)  # defaults: the path SYAMI_HOME gives

    real_data = tmp_path / "LocalAppData" / "Syami"
    cases = [
        fake_session(real_data / "syami.db", [demo]),                    # the database is elsewhere
        fake_session(home / "syami.db", [demo], workspaces=2),           # another workspace exists
        fake_session(home / "syami.db", [tmp_path / "fake_profile"]),    # the workspace is not the demo
        fake_session(home / "syami.db", [demo, tmp_path / "other"]),     # the demo plus more
        fake_session(home / "syami.db", [tmp_path]),                     # a parent of the demo
    ]
    for session in cases:
        with pytest.raises(demo_tool.UnsafeEnvironment):
            demo_tool.verify_disposable(session, home, demo)


def test_without_the_scratch_data_folder_set_the_rehearsal_refuses(tmp_path, demo, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.delenv("SYAMI_HOME", raising=False)
    with pytest.raises(demo_tool.UnsafeEnvironment):
        demo_tool.verify_disposable(fake_session(home / "syami.db", [demo]), home, demo)
    monkeypatch.setenv("SYAMI_HOME", str(tmp_path / "LocalAppData" / "Syami"))
    with pytest.raises(demo_tool.UnsafeEnvironment):
        demo_tool.verify_disposable(fake_session(home / "syami.db", [demo]), home, demo)
