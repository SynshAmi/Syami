"""Opening and showing files (infrastructure/filesystem/launch.py): what is opened may come to the front. Nothing is really
opened here; the paths do not exist."""
from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from syami.infrastructure.filesystem import launch


@pytest.mark.parametrize("action", ["open", "show_in_explorer"])
def test_what_is_opened_may_come_forward_and_a_missing_file_is_an_error(action, tmp_path, monkeypatch):
    asked = []
    monkeypatch.setattr(launch, "_let_it_come_forward", lambda: asked.append(1))
    monkeypatch.setattr(launch, "_without_console", lambda: None)  # in this process
    with pytest.raises(launch.LaunchError):
        getattr(launch.WindowsLauncher(), action)(str(tmp_path / "gone.txt"))
    assert asked == [1]


def test_asking_windows_to_let_it_come_forward_never_fails():
    launch._let_it_come_forward()


ATTACH = """import ctypes, sys, time
k = ctypes.WinDLL("kernel32")
attached = k.AttachConsole(0xFFFFFFFF)  # what an Electron program does when it starts
open(sys.argv[1], "w").write(str(attached))
"""


def _open_from_a_console(tmp_path, name: str) -> str:
    """Opens `<name>.lnk` through Syami's launcher from a process with a console; "1": what opened could write there."""
    quiet = Path(sys.base_prefix, "pythonw.exe")  # the environment's own only starts this one
    said = tmp_path / f"{name}.txt"
    (tmp_path / "attach.py").write_text(ATTACH, encoding="utf-8")
    code = ("import sys, time, pathlib\nfrom syami.infrastructure.filesystem import launch\n"
            f"{'launch._without_console = lambda: None' if name == 'direct' else ''}\n"
            "launch._let_it_come_forward = lambda: None\n"
            f"launch.WindowsLauncher().open({str(tmp_path / (name + '.lnk'))!r})\n"
            f"end = time.time() + 20\nwhile time.time() < end and not (pathlib.Path({str(said)!r}).is_file() and "
            f"pathlib.Path({str(said)!r}).read_text()): time.sleep(.05)\n")
    _shortcut(tmp_path / f"{name}.lnk", quiet, f'"{tmp_path / "attach.py"}" "{said}"')
    subprocess.run([sys.executable, "-c", code], creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=60)
    return said.read_text()


def _shortcut(link: Path, target: Path, arguments: str) -> None:
    quoted = [str(x).replace("'", "''") for x in (link, target, arguments)]
    subprocess.run(["powershell", "-NoProfile", "-Command", "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{}'); "
                    "$s.TargetPath = '{}'; $s.Arguments = '{}'; $s.Save()".format(*quoted)], check=True, timeout=60)


def test_a_program_opened_from_the_terminal_cannot_write_into_it(tmp_path):
    """VS Code wrote its log into Syami's terminal: it attaches to the console of the process that started it."""
    assert _open_from_a_console(tmp_path, "direct") == "1"  # the cause, so this test would notice a change in Windows
    assert _open_from_a_console(tmp_path, "launcher") == "0"


def test_the_helpers_error_is_the_launchers(tmp_path):
    with pytest.raises(launch.LaunchError) as raised:
        launch.WindowsLauncher().open(str(tmp_path / "gone.txt"))
    assert raised.value.errno == 2
