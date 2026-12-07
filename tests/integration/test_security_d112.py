"""Security checkpoint (D-112): aliases of protected places, data streams, the Recycle Bin pre-check on the real
volume, terminal output from file names and document text, and result handles that no longer name the same file."""
from __future__ import annotations

import ctypes
import io
import os
from pathlib import Path
import subprocess

import pytest
from rich.table import Table
from rich.text import Text

from syami.application.session.coordinator import Message, TaskPreviewOutcome
from syami.application.tasks.planning import TaskEnvironment, build_preview, explicit_selection
from syami.domain.tasks import TaskReport, TaskSpec, TaskType
from syami.infrastructure.filesystem import operations as fsops
from syami.interface.console import make_console, safe_text
from tests.integration.test_organise import env, session, turn  # noqa: F401
from tests.task_env import FakeRecycleBin


def short_name(path: Path) -> str | None:
    buffer = ctypes.create_unicode_buffer(1024)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, 1024):
        return None
    return buffer.value if buffer.value.lower() != str(path).lower() else None


def junction(link: Path, target: Path) -> bool:
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    return result.returncode == 0 and link.exists()


@pytest.fixture
def protected(tmp_path):
    home = tmp_path / "SyamiHomeWithALongName"
    home.mkdir()
    (home / "syami.db").write_text("database")
    (tmp_path / "dest").mkdir()
    return home, TaskEnvironment(FakeRecycleBin(tmp_path / "bin"), protected=(str(home),))


def blocked(env, source: str, destination: str | None) -> list[str]:
    preview = build_preview(TaskSpec(TaskType.MOVE, explicit_selection((source,)), destination, "x"), env)
    assert not preview.approvable
    return [issue.code for issue in preview.blocking]


def test_an_8dot3_alias_of_a_protected_place_is_still_protected(protected, tmp_path):
    home, env = protected
    alias = short_name(home / "syami.db")
    if alias is None:
        pytest.skip("8.3 short names are disabled on this volume")
    assert blocked(env, alias, str(tmp_path / "dest")) == ["protected"]
    (tmp_path / "a.txt").write_text("a")
    assert blocked(env, str(tmp_path / "a.txt"), short_name(home)) == ["protected"]  # as a destination too


def test_a_junction_into_a_protected_place_is_still_protected(protected, tmp_path):
    home, env = protected
    if not junction(tmp_path / "alias", home):
        pytest.skip("could not create a junction here")
    assert blocked(env, str(tmp_path / "alias" / "syami.db"), str(tmp_path / "dest")) == ["protected"]


def test_an_extended_length_path_into_a_protected_place_is_refused(protected, tmp_path):
    home, env = protected
    assert blocked(env, "\\\\?\\" + str(home / "syami.db"), str(tmp_path / "dest"))
    assert fsops.real_path("\\\\?\\" + str(home / "syami.db")).lower() == str(home / "syami.db").lower()


def test_data_streams_are_refused_and_ordinary_paths_are_not(tmp_path):
    env = TaskEnvironment(FakeRecycleBin(tmp_path / "bin"))
    (tmp_path / "dest").mkdir()
    target = tmp_path / "report.txt"
    target.write_text("main")
    with open(str(target) + ":hidden", "w") as stream:
        stream.write("hidden")
    assert blocked(env, str(target) + ":hidden", str(tmp_path / "dest")) == ["stream"]
    assert blocked(env, str(target), str(tmp_path / "dest") + ":evil") == ["stream"]
    recycle = build_preview(TaskSpec(TaskType.RECYCLE, explicit_selection((str(target) + ":hidden",)), None, "x"), env)
    assert [i.code for i in recycle.blocking] == ["stream"]
    ok = build_preview(TaskSpec(TaskType.MOVE, explicit_selection((str(target),)), str(tmp_path / "dest"), "x"), env)
    assert ok.approvable


def test_the_recycle_bin_pre_check_uses_the_real_volume(tmp_path, monkeypatch):
    from syami.infrastructure.filesystem import recycle_bin

    real = tmp_path / "real"
    real.mkdir()
    (real / "a.txt").write_text("a")
    if not junction(tmp_path / "via", real):
        pytest.skip("could not create a junction here")
    seen = []
    monkeypatch.setattr(recycle_bin.fsops, "volume_root", lambda path: seen.append(path) or "C:\\")
    monkeypatch.setattr(recycle_bin.fsops, "drive_type", lambda path: 2)  # removable: refused
    [check] = recycle_bin.WindowsRecycleBin().check([(str(tmp_path / "via" / "a.txt"), 1)])
    assert not check.ok and os.path.normcase(seen[0]) == os.path.normcase(str(real / "a.txt"))


def test_control_and_bidi_characters_never_reach_the_terminal():
    buffer = io.StringIO()
    console = make_console(file=buffer, width=100, color_system="truecolor", force_terminal=True)
    console.print(Text("passage \x1b]0;pwned\x07 and \x1b[2J clear", "bold"))
    table = Table()
    table.add_column("Name")
    table.add_row(Text("invoice\u202efdp.exe"))
    console.print(table)
    out = buffer.getvalue()
    assert "\x1b]0;" not in out and "\x1b[2J" not in out and "\u202e" not in out
    assert "\x1b[1m" in out  # Rich's own styling is kept
    assert safe_text("plain name.pdf") == "plain name.pdf" and safe_text("a\tb\nc") == "a\tb\nc"


def test_a_handle_whose_file_was_replaced_is_refused(session, env, tmp_path):
    listed = turn(session, "/list txt files in the Trip folder")
    first = listed.result_set.items[0].document.path
    os.remove(first)
    Path(first).write_text("a different file with the same name")  # a new file id at the old path
    outcome = turn(session, f'move 1 to "{tmp_path / "elsewhere"}"')
    assert isinstance(outcome, Message) and outcome.data["code"] == "stale_item"
    assert isinstance(turn(session, f'move 2 to "{tmp_path / "elsewhere"}"'), TaskPreviewOutcome)  # untouched items work


# --- the window between approval and each operation (D-114) ------------------------------------------------------

def test_a_destination_swapped_for_a_junction_after_approval_is_refused(tmp_path):
    from syami.application.tasks.service import TaskService
    from syami.domain.tasks import OpState
    from tests.task_env import make_env, write

    home = tmp_path / "SyamiData"
    home.mkdir()
    (home / "syami.db").write_text("database")
    destination = tmp_path / "Sorted"
    destination.mkdir()
    first, second = write(tmp_path / "in" / "a.txt", "a"), write(tmp_path / "in" / "b.txt", "b")
    swapped: list[bool] = []

    def swap(op):  # after the first move: the destination becomes a junction into Syami's data
        if swapped:
            return
        os.rename(destination, tmp_path / "Sorted_old")
        swapped.append(junction(destination, home))

    service = TaskService(tmp_path / "db" / "syami.db", make_env(tmp_path, protected=(str(home),),
                                                                  hooks={"after_move": swap}))
    pending = service.preview(TaskSpec(TaskType.MOVE, explicit_selection((str(first), str(second))), str(destination),
                                       "x"))
    assert pending.preview.approvable
    report = service.execute(pending)
    assert isinstance(report, TaskReport)
    if not swapped or not swapped[0]:
        pytest.skip("could not create a junction here")
    assert sorted(p.name for p in home.iterdir()) == ["syami.db"]  # nothing reached Syami's data
    assert second.exists()  # the second file stayed where it was
    states = [r.state for r in report.results]
    assert states[0] is OpState.DONE and states[1] is OpState.SKIPPED
    assert "protected" in (report.results[1].detail or "")


def test_restoring_from_a_recycle_bin_folder_is_not_mistaken_for_a_protected_source(tmp_path):
    """The per-operation check must not refuse undo of a delete: the bin item lives under $Recycle.Bin."""
    from syami.application.tasks.service import TaskService
    from syami.domain.tasks import OpState, TaskState
    from tests.task_env import write

    target = write(tmp_path / "work" / "notes.txt", "keep me")
    env = TaskEnvironment(FakeRecycleBin(tmp_path / "$Recycle.Bin" / "S-1-5-21"))
    service = TaskService(tmp_path / "db" / "syami.db", env)
    report = service.execute(service.preview(TaskSpec(TaskType.RECYCLE, explicit_selection((str(target),)), None, "x")))
    assert isinstance(report, TaskReport)
    assert report.results[0].state is OpState.DONE and not target.exists()
    undo = service.preview(TaskSpec(TaskType.UNDO, undo_task=report.task_id))
    assert undo.preview.approvable
    restored = service.execute(undo)
    assert isinstance(restored, TaskReport)
    assert restored.state is TaskState.DONE and target.read_text() == "keep me"


@pytest.mark.parametrize("moment", ["after_started", "after_verified"])
def test_a_copy_destination_swapped_while_hashing_or_before_publishing_is_refused(tmp_path, moment):
    """Copies hash the source (minutes for big files) before writing: the check is repeated right before the
    temporary copy is written and right before it is published (D-115)."""
    from syami.application.tasks.service import TaskService
    from syami.domain.tasks import OpState
    from tests.task_env import make_env, write

    home = tmp_path / "SyamiData"
    home.mkdir()
    destination = tmp_path / "Backup"
    destination.mkdir()
    source = write(tmp_path / "in" / "big.txt", "data")
    swapped: list[bool] = []

    def swap(op):
        if not swapped:
            os.rename(destination, tmp_path / "Backup_old")
            swapped.append(junction(destination, home))

    service = TaskService(tmp_path / "db" / "syami.db", make_env(tmp_path, protected=(str(home),), hooks={moment: swap}))
    pending = service.preview(TaskSpec(TaskType.COPY, explicit_selection((str(source),)), str(destination), "x"))
    report = service.execute(pending)
    assert isinstance(report, TaskReport)
    if not swapped or not swapped[0]:
        pytest.skip("could not create a junction here")
    assert sorted(p.name for p in home.iterdir()) == []  # nothing reached Syami's data, not even a temporary copy
    assert report.results[0].state is OpState.SKIPPED and "protected" in (report.results[0].detail or "")
    assert source.read_text() == "data"
