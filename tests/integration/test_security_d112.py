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
from syami.domain.tasks import TaskSpec, TaskType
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
