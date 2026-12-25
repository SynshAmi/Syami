"""The `syami` command for any terminal (setup.cmd step 5, bin\\syami.cmd)."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows command and registry")


def _setup_module():
    spec = importlib.util.spec_from_file_location("setup_syami", ROOT / "tools" / "setup_syami.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


setup_syami = _setup_module()


def _install(folder: Path, with_environment: bool) -> Path:
    """A minimal Syami folder: the launcher, the bin shim, setup's marker file and (optionally) the environment."""
    (folder / "bin").mkdir(parents=True)
    (folder / "tools").mkdir()
    shutil.copyfile(ROOT / "syami.cmd", folder / "syami.cmd")
    shutil.copyfile(ROOT / "bin" / "syami.cmd", folder / "bin" / "syami.cmd")
    (folder / "tools" / "setup_syami.py").write_text("", encoding="utf-8")
    if with_environment:
        scripts = folder / ".venv" / "Scripts"
        scripts.mkdir(parents=True)
        shutil.copyfile(ROOT / ".venv" / "Scripts" / "syami.exe", scripts / "syami.exe")
    return folder / "bin"


def test_adding_keeps_every_other_entry_and_is_idempotent(tmp_path):
    folder = tmp_path / "bin"
    path = r"%LOCALAPPDATA%\tool\bin;C:\Python312\Scripts\;C:\other"
    added = setup_syami.with_command(path, folder)
    assert added.split(";") == [r"%LOCALAPPDATA%\tool\bin", "C:\\Python312\\Scripts\\", r"C:\other", str(folder)]
    assert setup_syami.with_command(added, folder) == added
    assert setup_syami.without_command(added, folder) == path


def test_another_syami_folder_is_replaced_so_the_command_means_one_syami(tmp_path):
    old = _install(tmp_path / "old copy", with_environment=False)
    new = tmp_path / "new" / "bin"
    path = f"C:\\a;{old};C:\\b"
    assert setup_syami.with_command(path, new).split(";") == ["C:\\a", "C:\\b", str(new)]


def test_an_unrelated_bin_folder_is_kept(tmp_path):
    other = tmp_path / "tool" / "bin"
    other.mkdir(parents=True)
    (other / "syami.cmd").write_text("", encoding="utf-8")  # not a Syami folder: no tools\setup_syami.py
    assert str(other) in setup_syami.with_command(str(other), tmp_path / "x" / "bin").split(";")


def test_the_registry_value_and_its_type_round_trip():
    import winreg

    key = rf"Software\SyamiSetupTest\{uuid.uuid4().hex}"
    try:
        setup_syami.write_user_path(r"%USERPROFILE%\a;C:\b", winreg.REG_EXPAND_SZ, key)
        assert setup_syami.read_user_path(key) == (r"%USERPROFILE%\a;C:\b", winreg.REG_EXPAND_SZ)
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\SyamiSetupTest")
        except OSError:
            pass  # another run's key is still there


def _run_from_elsewhere(bin_folder: Path, cwd: Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV",)}
    env["PATH"] = f"{bin_folder};{os.environ['SystemRoot']}\\System32"
    env["SYAMI_HOME"] = str(cwd / "data")  # never the real data folder
    return subprocess.run(["cmd", "/d", "/c", "syami", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=120)


@pytest.mark.skipif(not (ROOT / ".venv" / "Scripts" / "syami.exe").exists(), reason="needs the set-up environment")
def test_the_command_works_from_any_folder_in_a_path_with_spaces_and_parentheses(tmp_path):
    bin_folder = _install(tmp_path / "My Apps (x86)" / "syami 1.0", with_environment=True)
    elsewhere = tmp_path / "somewhere else"
    elsewhere.mkdir()
    result = _run_from_elsewhere(bin_folder, elsewhere, "--help")
    assert result.returncode == 0, result.stderr
    assert "lockin" in result.stdout
    # Arguments pass through unchanged; a session needs a real terminal and says so instead of starting.
    result = _run_from_elsewhere(bin_folder, elsewhere, "lockin")
    assert result.returncode != 0
    assert "interactive terminal" in (result.stdout + result.stderr)


def test_the_command_before_setup_points_to_setup_cmd(tmp_path):
    bin_folder = _install(tmp_path / "unzipped (copy)", with_environment=False)
    result = _run_from_elsewhere(bin_folder, tmp_path, "lockin")
    assert result.returncode == 1
    assert "not set up" in result.stdout and "setup.cmd" in result.stdout
    assert str(tmp_path / "unzipped (copy)") in result.stdout


def test_setup_offers_each_optional_model_with_its_size_and_installs_only_after_yes(capsys):
    """D-129: the language model and visual search are opt-ins in setup, installed by `syami models install`."""
    from types import SimpleNamespace

    answers, calls = ["yes", "no"], []

    def run(command, cwd=None):
        calls.append(command)
        return SimpleNamespace(returncode=0)
    assert setup_syami.offer_extras(ask=lambda prompt: answers.pop(0), run=run) == ["language"]
    assert [c[1:] for c in calls] == [["models", "install", "language", "--yes"]]
    out = capsys.readouterr().out
    assert "about 2.7 GB to download" in out and "about 610 MB to download" in out
    assert "/models install visual" in out  # how to add the skipped one later

    def no_keyboard(prompt):
        raise EOFError
    calls.clear()
    assert setup_syami.offer_extras(ask=no_keyboard, run=run) == [] and calls == []  # nothing without a yes

    failing = lambda command, cwd=None: SimpleNamespace(returncode=1)  # noqa: E731
    assert setup_syami.offer_extras(ask=lambda prompt: "yes", run=failing) == []
    assert "Setup is still complete" in capsys.readouterr().out


def test_the_search_model_comes_from_the_included_copy_else_a_download(tmp_path, monkeypatch, capsys):
    """D-134: the copy in the ZIP is imported (checked against its SHA-256) without the network; without it, or when
    it fails its check, `syami models install search` downloads it with its progress shown; both failing stops setup."""
    from types import SimpleNamespace

    calls, codes = [], []

    def run(command, cwd=None, env=None):
        calls.append((command[1:3], env is not None and env.get("HF_HUB_OFFLINE") == "1"))
        return SimpleNamespace(returncode=codes.pop(0))
    monkeypatch.setattr(setup_syami, "BUNDLED_MODEL", tmp_path)
    (tmp_path / "model.safetensors").write_bytes(b"x")
    codes[:] = [0]
    setup_syami.install_search_model(run=run)
    assert calls == [(["models", "import"], True)]  # offline: only the included files

    calls.clear()
    codes[:] = [1, 0]
    setup_syami.install_search_model(run=run)
    assert [c[0] for c in calls] == [["models", "import"], ["models", "install"]]
    assert "didn't pass its check" in capsys.readouterr().out

    (tmp_path / "model.safetensors").unlink()
    calls.clear()
    codes[:] = [1]
    with pytest.raises(setup_syami.SetupError, match="continues where it stopped"):
        setup_syami.install_search_model(run=run)
    assert [c[0] for c in calls] == [["models", "install"]]


@pytest.mark.parametrize("code, state", [(0, "own"), (2, "shared"), (1, "missing")])
def test_setup_tells_its_own_model_from_another_programs(monkeypatch, code, state):
    from types import SimpleNamespace

    asked = []
    monkeypatch.setattr(setup_syami.subprocess, "run", lambda command, **_: asked.append(command) or SimpleNamespace(returncode=code))
    assert setup_syami.model_state({}) == state and asked[0][-2:] == ["--check", "--own"]


# --- Syami in the Start menu (step 6); every test uses its own folder, never the real Start menu ----------------------

@pytest.fixture
def menu(tmp_path, monkeypatch):
    """A Syami folder and a Start menu folder whose names are outside the Windows code page."""
    root, folder = tmp_path / "My Apps (x86) & 'co' \u0938\u092f" / "syami 1.0", tmp_path / "Programs \u0938\u092f"
    (root / ".venv" / "Scripts").mkdir(parents=True)
    folder.mkdir()
    (root / ".venv" / "Scripts" / "pythonw.exe").write_bytes(b"")
    monkeypatch.setattr(setup_syami, "ROOT", root)
    monkeypatch.setattr(setup_syami, "VENV_PYTHONW", root / ".venv" / "Scripts" / "pythonw.exe")
    monkeypatch.setattr(setup_syami, "LOG", tmp_path / "setup.log")
    return folder


def _answers(monkeypatch, *answers: str) -> list[str]:
    left = list(answers)

    def read(prompt=""):
        if not left:
            raise EOFError
        return left.pop(0)
    monkeypatch.setattr("builtins.input", read)
    return left


def test_the_shortcut_is_added_only_after_a_yes_and_opens_this_copy(menu, monkeypatch, capsys):
    for answer in ((), ("",), ("y",)):
        _answers(monkeypatch, *answer)
        setup_syami.offer_shortcut(menu)
        assert list(menu.iterdir()) == []
    _answers(monkeypatch, "yes")
    setup_syami.offer_shortcut(menu)
    assert [p.name for p in menu.iterdir()] == ["Syami.lnk"]
    assert setup_syami._shortcut("read", menu) == {"path": str(setup_syami.VENV_PYTHONW),
                                                  "arguments": "-m syami.interface.desktop"}
    capsys.readouterr()
    _answers(monkeypatch)  # a second setup asks nothing
    setup_syami.offer_shortcut(menu)
    assert "already there" in capsys.readouterr().out
    assert setup_syami.remove_shortcut(menu) == 0 and list(menu.iterdir()) == []
    assert setup_syami.remove_shortcut(menu) == 0


def test_another_copys_shortcut_is_replaced_after_a_yes_but_never_removed(menu, monkeypatch, capsys):
    mine, other = setup_syami.VENV_PYTHONW, menu.parent / "old" / "pythonw.exe"
    monkeypatch.setattr(setup_syami, "VENV_PYTHONW", other)
    setup_syami._shortcut("write", menu)
    monkeypatch.setattr(setup_syami, "VENV_PYTHONW", mine)
    assert setup_syami.shortcut_state(menu) == "other"
    setup_syami.remove_shortcut(menu)
    assert setup_syami.shortcut_state(menu) == "other"
    _answers(monkeypatch, "yes")
    setup_syami.offer_shortcut(menu)
    assert "another copy" in capsys.readouterr().out and setup_syami.shortcut_state(menu) == "ours"


def test_a_shortcut_that_is_not_syamis_is_left_alone(menu, monkeypatch):
    (menu / "Syami.lnk").write_bytes(b"something else")
    _answers(monkeypatch, "yes")
    setup_syami.offer_shortcut(menu)
    setup_syami.remove_shortcut(menu)
    assert (menu / "Syami.lnk").read_bytes() == b"something else"


def test_a_start_menu_that_cannot_be_written_does_not_stop_setup(menu, monkeypatch, capsys):
    _answers(monkeypatch, "yes")
    setup_syami.offer_shortcut(menu / "missing")
    assert "not added" in capsys.readouterr().out


def test_the_shortcuts_icon_is_in_the_release():
    assert setup_syami.ICON.read_bytes()[:4] == b"\0\0\1\0" and setup_syami.ICON.is_relative_to(ROOT / "src" / "syami")
