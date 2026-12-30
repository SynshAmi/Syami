"""install-desktop.cmd: tools\\install_desktop.ps1 and tools\\setup_desktop.py. Everything goes to temporary folders and a
throwaway registry key; the parts that download are replaced."""
from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows install")


@pytest.fixture
def release(tmp_path) -> Path:
    """An unzipped release, with a stand-in for the part that downloads."""
    root = tmp_path / "Downloads (x86) & co" / "syami-9.9.9"
    for name in ("RELEASE.txt", "setup.cmd", "src/syami/new.py", "src/syami/interface/cli.py", "src/syami/__pycache__/a.pyc"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("new", encoding="utf-8")
    (root / "tools").mkdir()
    shutil.copyfile(ROOT / "tools" / "install_desktop.ps1", root / "tools" / "install_desktop.ps1")
    (root / "tools" / "setup_desktop.py").write_text(
        "import sys, pathlib\npathlib.Path(__file__).with_name('ran.txt').write_text('\\n'.join(sys.argv[1:]), 'utf-8')\n"
        "print('the reason')\nsys.exit(pathlib.Path(__file__).with_name('fail').exists())\n", encoding="utf-8")
    return root


def install(root: Path, target: Path, *more: str) -> tuple[int, str]:
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                           str(root / "tools" / "install_desktop.ps1"), "-Quiet", "-Target", str(target),
                           "-AppsKey", r"Software\SyamiNoSuchKey", *more], capture_output=True, text=True, timeout=120,
                          stdin=subprocess.DEVNULL)
    return done.returncode, done.stdout + done.stderr


def test_it_installs_in_its_own_folder_and_passes_the_chosen_shortcuts(release, tmp_path):
    target = tmp_path / "Programs" / "Syami Desktop"
    code, out = install(release, target, "-StartMenu", "-StartMenuFolder", str(tmp_path / "my menu"))
    assert code == 0, out
    assert (target / "src/syami/new.py").is_file() and not (target / "src/syami/__pycache__").exists()
    assert (target / "tools/ran.txt").read_text("utf-8").splitlines() == [
        "--apps-key", r"Software\SyamiNoSuchKey", "--shortcut", str(tmp_path / "my menu")]


def test_an_update_replaces_the_program_and_keeps_its_environment(release, tmp_path):
    target = tmp_path / "Syami Desktop"
    for name in ("RELEASE.txt", "src/syami/old.py", ".venv/Scripts/python.exe", "my notes.txt"):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_text("old", encoding="utf-8")
    code, out = install(release, target)
    assert code == 0, out
    assert not (target / "src/syami/old.py").exists() and (target / "src/syami/new.py").exists()
    assert (target / "RELEASE.txt").read_text() == "new"
    assert (target / ".venv/Scripts/python.exe").exists() and (target / "my notes.txt").exists()


def test_a_folder_with_other_files_and_a_development_copy_are_refused(release, tmp_path):
    target = tmp_path / "Pictures"
    target.mkdir()
    (target / "holiday.jpg").write_text("x")
    code, out = install(release, target)
    assert code == 1 and "not Syami's" in out
    assert [p.name for p in target.iterdir()] == ["holiday.jpg"]
    (release / ".git").mkdir()
    code, out = install(release, tmp_path / "new")
    assert code == 1 and "release" in out and not (tmp_path / "new").exists()


def test_an_open_syami_is_not_replaced(release, tmp_path):
    target = tmp_path / "Syami Desktop"
    target.mkdir()
    (target / "RELEASE.txt").write_text("old")
    waiting = shutil.copyfile(Path(r"C:\Windows\System32\PING.EXE"), target / "syami.exe")
    running = subprocess.Popen([str(waiting), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
    try:
        code, out = install(release, target, "-Wait", "1")
    finally:
        running.kill()
        running.wait()
    assert code == 1 and "Syami is still open" in out
    assert (target / "RELEASE.txt").read_text() == "old"


def test_a_syami_that_is_just_closing_is_waited_for(release, tmp_path):
    target = tmp_path / "Syami Desktop"
    target.mkdir()
    (target / "RELEASE.txt").write_text("old")
    waiting = shutil.copyfile(Path(r"C:\Windows\System32\PING.EXE"), target / "syami.exe")
    running = subprocess.Popen([str(waiting), "-n", "7", "127.0.0.1"], stdout=subprocess.DEVNULL)  # ends by itself
    try:
        code, out = install(release, target)
    finally:
        running.kill()
        running.wait()
    assert code == 0 and "Waiting for Syami to close" in out, out
    assert (target / "RELEASE.txt").read_text() == "new"


def test_a_failed_setup_says_why_and_can_be_repeated(release, tmp_path):
    (release / "tools" / "fail").write_text("")
    code, out = install(release, tmp_path / "Syami Desktop")
    assert code == 1 and "the reason" in out and "Not installed" in out
    (release / "tools" / "fail").unlink()
    (tmp_path / "Syami Desktop" / "tools" / "fail").unlink()
    assert install(release, tmp_path / "Syami Desktop")[0] == 0


@pytest.fixture
def desktop(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "tools"))
    module = importlib.import_module("setup_desktop")
    monkeypatch.setattr(module.setup, "ROOT", tmp_path)
    monkeypatch.setattr(module.setup, "LOG", tmp_path / "setup.log")
    monkeypatch.setattr(module.setup, "VENV_PYTHONW", tmp_path / "pythonw.exe")
    return module


def test_a_missing_visual_c_runtime_is_said_and_does_not_stop_the_installation(desktop, capsys):
    def missing(name):
        raise OSError

    desktop.check_runtime(missing)
    assert "Visual C++ runtime, which is missing" in capsys.readouterr().out
    desktop.check_runtime(lambda name: None)
    assert not capsys.readouterr().out


def test_the_entry_in_settings_names_the_version_and_the_uninstaller(desktop, tmp_path):
    import winreg

    (tmp_path / "RELEASE.txt").write_text("Syami 9.9.9\nCommit: abc\n", encoding="utf-8")
    key = rf"Software\SyamiTest-{uuid.uuid4().hex}"
    try:
        desktop.register(key)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as entry:
            assert winreg.QueryValueEx(entry, "DisplayVersion")[0] == "9.9.9"
            assert winreg.QueryValueEx(entry, "UninstallString")[0] == f'"{tmp_path / "uninstall.cmd"}"'
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def test_a_shortcut_that_is_not_syamis_is_left_alone(desktop, tmp_path, capsys):
    desktop.setup._shortcut("write", tmp_path)
    assert desktop.setup.shortcut_state(tmp_path) == "ours"
    link = tmp_path / "Syami.lnk"
    link.write_bytes(b"something else")
    before = link.read_bytes()
    desktop.add_shortcut(tmp_path)
    assert link.read_bytes() == before and "Note:" in capsys.readouterr().out


def test_the_installer_is_in_the_release():
    spec = importlib.util.spec_from_file_location("build_release", ROOT / "tools" / "build_release.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    for name in ("install-desktop.cmd", "tools/install_desktop.ps1", "tools/setup_desktop.py"):
        assert build.included(name) and (ROOT / name).is_file()
