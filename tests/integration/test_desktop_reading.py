"""What the window says and offers while files are read: the pace and why, a file that takes long, folders with
unusually many files, and the choice of speed."""
import pytest

from syami.application import overview
from syami.application.documents import activity
from syami.infrastructure.runtime import pace
from syami.interface.desktop.service import DesktopError
from syami.interface.desktop import settings
from tests.integration.test_desktop_service import coordinator, desktop, env  # noqa: F401  fixtures


@pytest.fixture(autouse=True)
def quiet():
    yield
    pace.boost(False)
    activity.end()


def test_full_speed_for_this_reading_is_not_the_choice_in_settings(desktop):  # noqa: F811
    assert desktop.speed() == {"speed": "gentle", "boosted": False}
    assert desktop.speed("now") == {"speed": "gentle", "boosted": True}
    assert desktop.speed("gently") == {"speed": "gentle", "boosted": False}
    assert desktop.speed("fast")["speed"] == "fast" == pace.chosen_speed()
    desktop.speed("gentle")
    assert pace.chosen_speed() == "gentle"


@pytest.mark.parametrize("reason", ["fast", "away", "in_use", "battery", "memory"])
def test_the_window_says_how_fast_it_reads_and_why(desktop, monkeypatch, reason):  # noqa: F811
    monkeypatch.setattr(pace, "now", lambda: pace.Pace("low", reason, 1, 0.5))
    monkeypatch.setattr(type(desktop.coordinator), "indexing", property(lambda self: True))
    said = desktop._reading("reading")
    assert said["text"].startswith(("Slower", "Faster", "Full speed"))
    assert desktop._reading("ready") is None


def test_files_kept_for_last_are_named_while_they_are_in_the_index(desktop, env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(type(desktop.coordinator), "indexing", property(lambda self: True))
    row = desktop.ask("raft.txt")["open"]["rows"][0]
    monkeypatch.setattr(activity, "_for_last", {row["id"]: "A Big Book.pdf", 987654: "gone.pdf"})
    assert desktop._reading("reading")["later"] == {"count": 1, "names": ["A Big Book.pdf"]}


def test_a_folder_of_program_files_is_pointed_out_and_documents_are_not(desktop, env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(overview, "LARGE_FOLDER_FILES", 10)
    for i in range(12):
        env.write(f"Tool/lib/part{i}.dll", b"MZ")
        env.write(f"Papers/paper{i}.docx", b"x")
        env.write(f"Notes/note{i}.md", f"lecture {i}")
    env.write("Tool/tool.exe", b"MZ")
    env.write("Tool/unins000.exe", b"MZ")
    env.index()
    found = desktop.large_folders()
    assert [(f["name"], f["program"], f["files"]) for f in found] == [("Tool", True, 14)]
    assert desktop.folder(found[0]["path"])["tree"] == found[0]["path"]  # which files it means can be seen first
    with pytest.raises(DesktopError):
        desktop.folder(str(env.root.parent))
    desktop.keep_folder(found[0]["path"])
    assert desktop.large_folders() == [] and len(settings.load()["large_kept"]) == 1
    assert found[0]["path"] not in str(settings.load()["large_kept"])  # no folder of the user's in the settings file


def test_the_heavy_parts_are_named_and_not_nearly_the_whole_workspace(desktop, env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(overview, "LARGE_FOLDER_FILES", 10)
    for i in range(30):
        env.write(f"Project/build/part{i}.js", f"let a{i} = {i}")
        env.write(f"Project/packages/lib/p{i}.py", f"a = {i}")
        env.write(f"Project/src/s{i % 9}{i}.py", f"b = {i}")
    env.write("Project/run.exe", b"MZ")
    env.write("Project/unins000.exe", b"MZ")  # looks like a program, but it is what this workspace is for
    env.index()
    assert "Project" not in {f["name"] for f in desktop.large_folders()} and {"build", "lib"} <= {f["name"] for f in desktop.large_folders()}
