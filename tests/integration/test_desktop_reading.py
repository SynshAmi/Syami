"""What the window says and offers while files are read: the pace and why, a file that takes long, folders with
unusually many files, and the choice of speed."""
import pytest

from syami.application import overview
from syami.application.documents import activity
from syami.infrastructure.runtime import pace
from syami.interface.desktop import settings
from tests.integration.test_desktop_service import coordinator, desktop, env  # noqa: F401  fixtures


@pytest.fixture(autouse=True)
def quiet():
    yield
    pace.boost(False)
    activity.end()
    activity._skipped.clear()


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
    assert said["text"].startswith(("Slower", "Faster", "Full speed")) and said["slow"] == []
    assert desktop._reading("ready") is None


def test_a_file_that_takes_long_is_offered_to_skip_once(desktop, monkeypatch):  # noqa: F811
    monkeypatch.setattr(activity, "LONG_READ_SECONDS", 0.0)
    monkeypatch.setattr(type(desktop.coordinator), "indexing", property(lambda self: True))
    activity.begin(r"C:\files\big.pdf", 1_900_000, 7)
    assert [s["name"] for s in desktop._reading("reading")["slow"]] == ["big.pdf"]
    desktop.skip_file(7)
    assert desktop._reading("reading")["slow"] == []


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
    assert desktop.large_folders(keep=found[0]["path"]) == []
    assert desktop.large_folders() == [] and len(settings.load()["large_kept"]) == 1
    assert found[0]["path"] not in str(settings.load()["large_kept"])  # no folder of the user's in the settings file


def test_the_last_line_is_quiet_about_changes_from_before_and_old_news(desktop, env, monkeypatch):  # noqa: F811
    import time
    from types import SimpleNamespace

    from syami.interface.desktop import present
    entry = SimpleNamespace(task_id=1, state="done", task_type=SimpleNamespace(value="copy"), created_at=time.time() - 5, finished_at=time.time())
    monkeypatch.setattr(desktop.coordinator.tasks, "history", lambda n: [entry])
    monkeypatch.setattr(desktop.coordinator.tasks.journal, "operations", lambda task: [])
    monkeypatch.setattr(present, "last_change", lambda entry, operations: {"text": entry.task_type.value})
    assert desktop.status()["last"] == {"text": "copy"}
    desktop._window_since = time.time() + 1  # Syami was closed and opened again
    assert desktop.status()["last"] is None
    desktop._window_since, desktop._last, entry.finished_at = 0, None, time.time() - 90
    assert desktop.status()["last"] == {"text": "copy"}  # it can still be undone
    desktop._last, entry.task_type.value = None, "undo"
    assert desktop.status()["last"] is None
