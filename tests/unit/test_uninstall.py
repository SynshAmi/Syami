"""uninstall.cmd / tools\\uninstall.ps1: removes only Syami's own files, and only after a typed yes.

Every test runs a copy of the script inside a temporary Syami folder, with LOCALAPPDATA pointing into the same
temporary folder and the user PATH replaced by a throwaway registry key, so nothing real can be reached.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows uninstall")


class Install:
    def __init__(self, base: Path):
        self.root = base / "My Apps (x86) & co" / "syami-9.9.9"
        self.local = base / "local"
        self.data = self.local / "Syami"
        self.mine = base / "my files"
        for name in (".venv/Scripts/python.exe", "src/syami/interface/cli.py", "src/syami.egg-info/PKG-INFO",
                     "models/all-minilm-l6-v2/model.safetensors", "docs/SETUP.md", "docs/USER_GUIDE.md",
                     "bin/syami.cmd", "tools/setup_syami.py", "tools/install_python.ps1",
                     "tools/__pycache__/setup_syami.pyc", "setup.cmd", "syami.cmd", "setup.log", "pyproject.toml",
                     "uv.lock", "README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "RELEASE_NOTES.md", "QUERY_CAPABILITIES.md", "RELEASE.txt"):
            self.write(self.root / name)
        shutil.copyfile(ROOT / "tools" / "uninstall.ps1", self.root / "tools" / "uninstall.ps1")
        shutil.copyfile(ROOT / "uninstall.cmd", self.root / "uninstall.cmd")
        for name in ("syami.db", "syami.db-wal", "syami.db.pre16.bak", "lancedb/t/data.lance", "lancedb_v7/x",
                     "models/m/model.bin", "downloads/part", "logs/syami.log", "settings.json", "settings.lock", "desktop.json",
                     "desktop-themes.json", "desktop-window/run-1/Local State", "index.lock",
                     "tasks.lock"):
            self.write(self.data / name)
        self.write(self.mine / "thesis.txt")
        self.menu = base / "start menu"
        self.icons = base / "desktop"
        self.close_wait = 0
        self.menu.mkdir()
        self.icons.mkdir()

    @staticmethod
    def write(path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
        return path

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k != "SYAMI_HOME"}
        return {**env, "LOCALAPPDATA": str(self.local), **extra}

    def run(self, *answers: str, key: str = r"Software\SyamiNoSuchKey", apps: str = r"Software\SyamiNoSuchKey", run: str = r"Software\SyamiNoSuchKey", **extra: str) -> tuple[int, str]:
        """Invoke-Main with the user PATH read from `key` instead of the real one."""
        script = str(self.root / "tools" / "uninstall.ps1").replace("'", "''")
        harness = self.local.parent / "harness.ps1"
        harness.write_text(f". '{script}'\n$EnvironmentKey = '{key}'\n"
                           f"$StartMenu = '{self.menu}'\n$DesktopIcons = '{self.icons}'\n$AppsKey = '{apps}'\n$RunKey = '{run}'\n$CloseWait = {self.close_wait}\nexit (Invoke-Main)\n", encoding="utf-8-sig")
        done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(harness)],
                              input="".join(a + "\n" for a in answers), env=self.env(**extra), cwd=self.local.parent,
                              capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout + done.stderr

    def files(self) -> set[str]:
        return {str(p) for folder in (self.root, self.data, self.mine) for p in folder.rglob("*")}


@pytest.fixture
def installed(tmp_path) -> Install:
    return Install(tmp_path)


def test_two_yeses_remove_the_program_and_the_data(installed):
    code, out = installed.run("yes", "yes")
    assert code == 0, out
    assert not installed.root.exists() and not installed.data.exists()
    assert (installed.mine / "thesis.txt").exists() and installed.root.parent.exists()
    assert "Syami is uninstalled." in out and "Python 3.12" in out


@pytest.mark.parametrize("answers", [(), ("",), ("no",), ("y",)])
def test_anything_but_yes_changes_nothing(installed, answers):
    before = installed.files()
    code, out = installed.run(*answers)
    assert code == 2 and "Nothing was changed" in out
    assert installed.files() == before


def test_the_data_is_kept_without_its_own_yes(installed):
    before = {p for p in installed.files() if p.startswith(str(installed.data))}
    code, out = installed.run("yes", "")
    assert code == 0 and not installed.root.exists()
    assert {p for p in installed.files() if p.startswith(str(installed.data))} == before
    assert "kept in" in out


@pytest.mark.parametrize("answer", ["", "yes"])
@pytest.mark.parametrize("package, other", [("cli", "desktop"), ("desktop", "cli")])
def test_one_version_goes_and_the_other_stays_with_the_shared_data_as_answered(installed, package, other, answer):
    installed.write(installed.root / "RELEASE.txt").write_text(f"Syami 9.9.9\nPackage: {package}\n", encoding="utf-8")
    second = installed.root.parent / f"syami {other}"
    shutil.copytree(installed.root, second)
    kept = {p.relative_to(second) for p in second.rglob("*")}
    data = {p for p in installed.files() if p.startswith(str(installed.data))}
    code, out = installed.run("yes", answer)
    assert code == 0 and not installed.root.exists(), out
    assert {p.relative_to(second) for p in second.rglob("*")} == kept
    assert {p for p in installed.files() if p.startswith(str(installed.data))} == (set() if answer else data)
    told = " ".join(out[:out.index("Type yes to delete the data")].split())  # what is said before the answer
    name = {"cli": "Command Line", "desktop": "Desktop"}[other]
    assert "The Desktop and Command Line versions share it." in told
    assert f"The {name} version, if you have it, goes on working as before" in told
    assert f"permanently deleted, for the {name} version too" in told
    assert all(part in told for part in ("your workspaces", "the search index", "the models", "the history", "your settings"))
    assert "Your own files and folders are not touched, whichever you choose." in told


def test_files_that_are_not_syamis_stay_and_are_named(installed):
    kept = [installed.write(installed.root / name) for name in ("my notes.txt", "docs/mine.md", "src/project/a.py")]
    kept.append(installed.write(installed.data / "holiday.jpg"))
    code, out = installed.run("yes", "yes")
    assert code == 0
    assert all(p.exists() for p in kept)
    assert sorted(p.name for p in installed.root.iterdir()) == ["docs", "my notes.txt", "src"]
    assert "my notes.txt" in out and "doesn't recognise" in out


def test_links_are_removed_but_never_followed(installed):
    for link in (installed.root / ".venv" / "link", installed.data / "models" / "link"):
        subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(link), str(installed.mine)], check=True,
                       capture_output=True)
    assert (installed.data / "models" / "link" / "thesis.txt").exists()
    code, out = installed.run("yes", "yes")
    assert code == 0, out
    assert not installed.root.exists() and not installed.data.exists()
    assert (installed.mine / "thesis.txt").read_text(encoding="utf-8") == "x"


def test_a_program_folder_that_is_a_link_is_left_alone(installed):
    elsewhere = (installed.root / "models").rename(installed.mine / "models")
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(installed.root / "models"), str(elsewhere)], check=True,
                   capture_output=True)
    code, out = installed.run("yes", "yes")
    assert code == 0 and (elsewhere / "all-minilm-l6-v2" / "model.safetensors").exists()
    assert "is a link to another place" in out and not (installed.root / "src").exists()


def test_a_data_folder_that_is_a_link_is_left_alone(installed):
    elsewhere = installed.data.rename(installed.mine / "moved data")
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(installed.data), str(elsewhere)], check=True,
                   capture_output=True)
    code, out = installed.run("yes", "yes")
    assert code == 0 and (elsewhere / "syami.db").exists()
    assert "is a link to another place" in out


def test_a_custom_data_folder_is_named_and_left_alone(installed):
    custom = installed.write(installed.mine / "home" / "syami.db")
    code, out = installed.run("yes", "yes", SYAMI_HOME=str(custom.parent))
    assert code == 0 and custom.exists() and str(custom.parent) in out


def test_syami_home_set_to_the_usual_folder_is_not_reported_as_left(installed):
    code, out = installed.run("yes", "yes", SYAMI_HOME=str(installed.data) + "\\")
    assert code == 0 and not installed.data.exists() and "SYAMI_HOME" not in out


def test_a_development_copy_is_refused(installed):
    (installed.root / ".git").mkdir()
    before = installed.files()
    code, out = installed.run("yes", "yes")
    assert code == 1 and "Nothing was changed" in out and installed.files() == before


def test_a_folder_without_the_release_marker_is_refused(installed):
    (installed.root / "RELEASE.txt").unlink()
    before = installed.files()
    assert installed.run("yes", "yes")[0] == 1
    assert installed.files() == before


def test_nothing_changes_while_syami_uses_the_data(installed):
    before = installed.files()
    with open(installed.data / "index.lock", "a+b"):
        code, out = installed.run("yes", "yes")
    assert code == 1 and "Syami is running" in out and installed.files() == before


def test_a_syami_that_is_just_closing_is_waited_for(installed):
    installed.close_wait = 30
    held = open(installed.data / "index.lock", "a+b")
    closing = threading.Timer(4, held.close)
    closing.start()
    code, out = installed.run("yes", "yes")
    closing.join()
    assert code == 0 and "Waiting for Syami to close" in out and "Syami is running" not in out, out


def test_a_file_in_use_is_reported_and_a_second_run_finishes(installed):
    with open(installed.root / "src" / "syami" / "interface" / "cli.py", "rb"):
        code, out = installed.run("yes", "yes")
    assert code == 1 and "could not be removed" in out and "cli.py" in out
    assert (installed.root / "uninstall.cmd").exists() and (installed.root / "RELEASE.txt").exists()
    assert installed.run("yes")[0] == 0 and not installed.root.exists()


def test_read_only_items_and_a_long_path_are_removed(installed):
    for folder in (installed.root, installed.root / "src", installed.root / ".venv" / "Scripts", installed.data / "logs"):
        subprocess.run(["attrib", "+r", str(folder)], check=True)
    (installed.root / ".venv" / "Scripts" / "python.exe").chmod(0o444)
    deep = installed.root / ".venv" / ("d" * 60) / ("e" * 60) / ("f" * 60) / ("g" * 60)
    os.makedirs("\\\\?\\" + str(deep))
    with open("\\\\?\\" + str(deep / "module.py"), "w") as f:
        f.write("x")
    code, out = installed.run("yes", "yes")
    assert code == 0, out
    assert not installed.root.exists()


def test_only_this_copys_path_entry_is_removed(installed):
    import winreg

    key = rf"Software\SyamiSetupTest\{uuid.uuid4().hex}"
    other = r"%USERPROFILE%\tool\bin;C:\other syami\bin"
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
            winreg.SetValueEx(handle, "Path", 0, winreg.REG_EXPAND_SZ, f"{other};{installed.root}\\bin")
        code, out = installed.run("yes", "", key=key)
        assert code == 0 and "the syami command: removed" in out
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            assert winreg.QueryValueEx(handle, "Path") == (other, winreg.REG_EXPAND_SZ)
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\SyamiSetupTest")
        except OSError:
            pass


def test_only_this_copys_start_menu_shortcut_is_removed(installed):
    def shortcut(target: Path) -> None:
        (installed.menu / "Syami.lnk").write_bytes(b"")
        script = ("$l = (New-Object -ComObject Shell.Application).NameSpace($env:M).ParseName('Syami.lnk').GetLink; "
                  "$l.Path = $env:T; $l.Save((Join-Path $env:M 'Syami.lnk'))")
        subprocess.run(["powershell", "-NoProfile", "-Command", script], check=True,
                       env={**os.environ, "M": str(installed.menu), "T": str(target)})
    installed.write(installed.root / ".venv" / "Scripts" / "pythonw.exe")
    installed.write(installed.menu / "Other.lnk")
    shortcut(installed.mine / "pythonw.exe")
    code, out = installed.run("no")
    assert code == 2 and "Start menu" not in out
    shortcut(installed.root / ".venv" / "Scripts" / "pythonw.exe")
    code, out = installed.run("no")
    assert code == 2 and "Syami from your Start menu" in out and (installed.menu / "Syami.lnk").exists()
    code, out = installed.run("yes", "")
    assert code == 0 and "shortcut: removed" in out
    assert [p.name for p in installed.menu.iterdir()] == ["Other.lnk"]


@pytest.mark.parametrize("own", [True, False])
def test_starting_with_windows_ends_with_its_own_copy(installed, own):
    import winreg

    key = rf"Software\SyamiTestRun{os.getpid()}"
    folder = installed.root if own else installed.root.parent / "another"
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as made:
            winreg.SetValueEx(made, "Syami", 0, winreg.REG_SZ, f'"{folder}\\.venv\\Scripts\\pythonw.exe" -m syami.interface.desktop --ready')
            winreg.SetValueEx(made, "Other", 0, winreg.REG_SZ, "stays")
        code, text = installed.run("yes", "", run=key)
        assert code == 0 and ("starting with Windows: removed" in text) is own
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as left:
            names = {winreg.EnumValue(left, i)[0] for i in range(winreg.QueryInfoKey(left)[1])}
        assert names == ({"Other"} if own else {"Other", "Syami"})
    finally:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def test_the_desktop_icon_and_the_entry_in_settings_go_only_with_their_own_copy(installed):
    import winreg

    spec = importlib.util.spec_from_file_location("setup_syami", ROOT / "tools" / "setup_syami.py")
    assert spec is not None and spec.loader is not None
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    link, key = installed.icons / "Syami.lnk", rf"Software\SyamiTest-{uuid.uuid4().hex}"
    pythonw = installed.write(installed.root / ".venv" / "Scripts" / "pythonw.exe")
    other = installed.write(installed.root.parent / "other" / "pythonw.exe")
    try:
        for target, place, stays in ((other, installed.root.parent / "other", True), (pythonw, installed.root, False)):
            setup.VENV_PYTHONW = target
            setup._shortcut("write", installed.icons)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as entry:
                winreg.SetValueEx(entry, "InstallLocation", 0, winreg.REG_SZ, str(place))
            code, out = installed.run("yes" if not stays else "no", "", apps=key)
            assert code == (2 if stays else 0), out
            assert ("icon from your desktop" in out) is not stays
            assert link.exists() is stays
        with pytest.raises(FileNotFoundError):
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, key)
    finally:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass


@pytest.fixture
def apps():
    """A throwaway Settings > Apps entry: call it with the folder it says Syami Desktop is installed in."""
    import winreg

    key = rf"Software\SyamiTest-{uuid.uuid4().hex}"

    def entry(folder: Path) -> str:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as made:
            winreg.SetValueEx(made, "InstallLocation", 0, winreg.REG_SZ, str(folder))
        return key

    def exists() -> bool:
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, key).Close()
            return True
        except FileNotFoundError:
            return False
    entry.exists = exists  # type: ignore[attr-defined]
    yield entry
    if exists():
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)


def _package(root: Path, name: str) -> None:
    (root / "RELEASE.txt").write_text(f"Syami 9.9.9\nPackage: {name}\nCommit: x\n", encoding="utf-8")


def _unzipped(installed: Install) -> Path:
    """The Desktop download beside the installed program, as unzipping leaves it: the same files without components."""
    _package(installed.root, "desktop")
    download = installed.root.parent / "Downloads" / "syami-9.9.9"
    shutil.copytree(installed.root, download, ignore=shutil.ignore_patterns(".venv", "setup.log", "*.egg-info"))
    return download


def _from(installed: Install, folder: Path, *answers: str, **kw: str) -> tuple[int, str]:
    home, installed.root = installed.root, folder
    try:
        return installed.run(*answers, **kw)
    finally:
        installed.root = home


def test_the_unzipped_desktop_download_changes_nothing_and_points_to_the_installed_program(installed, apps):
    download = _unzipped(installed)
    key = apps(installed.root)
    installed.write(installed.menu / "Syami.lnk")
    before, unzipped = installed.files(), {p for p in download.rglob("*")}
    code, out = _from(installed, download, "yes", "yes", apps=key)  # whatever is typed
    assert code == 1, out
    assert installed.files() == before and {p for p in download.rglob("*")} == unzipped
    assert apps.exists() and (installed.menu / "Syami.lnk").exists()
    assert "Nothing was changed" in out and "still installed" in out and str(installed.root) in out
    assert "Settings > Apps" in out and "choose Uninstall" in out
    assert "is uninstalled" not in out and "Type yes" not in out


@pytest.mark.parametrize("stale", [False, True])
@pytest.mark.parametrize("data", [False, True])
def test_the_unzipped_desktop_download_says_when_nothing_is_installed(installed, apps, stale, data):
    download = _unzipped(installed)
    more = {"apps": apps(installed.mine / "deleted by hand")} if stale else {}
    if not data:
        shutil.rmtree(installed.data)
    before = installed.files()
    code, out = _from(installed, download, "yes", "yes", **more)
    assert code == 1 and installed.files() == before and download.exists()
    assert "is not installed for your Windows account" in out and "is uninstalled" not in out
    assert (str(installed.data) in out) is data


@pytest.mark.parametrize("answer", ["", "yes"])
def test_the_installed_desktop_program_is_removed_as_before_beside_its_download(installed, apps, answer):
    download = _unzipped(installed)
    key = apps(installed.root)
    data, unzipped = {p for p in installed.data.rglob("*")}, {p for p in download.rglob("*")}
    code, out = installed.run("yes", answer, apps=key)
    assert code == 0, out
    assert not installed.root.exists() and not apps.exists()
    assert {p for p in installed.data.rglob("*")} == (set() if answer else data) and installed.data.exists() is not bool(answer)
    assert {p for p in download.rglob("*")} == unzipped
    assert "Delete Syami application data?" in out and "Syami is uninstalled." in out
    code, out = _from(installed, download, "yes", "yes", apps=key)  # and the download then says nothing is installed
    assert code == 1 and "is not installed" in out


def test_an_interrupted_uninstall_of_the_installed_program_can_still_be_finished(installed, apps):
    _package(installed.root, "desktop")
    shutil.rmtree(installed.root / ".venv")  # as far as the first run got; its entry goes last
    code, out = installed.run("yes", "", apps=apps(installed.root))
    assert code == 0 and not installed.root.exists() and not apps.exists(), out


def test_removing_the_command_line_says_that_desktop_is_still_installed(installed, apps):
    _package(installed.root, "cli")
    desktop = installed.root.parent / "Syami Desktop"
    installed.write(desktop / "uninstall.cmd")
    code, out = installed.run("yes", "", apps=apps(desktop))
    assert code == 0 and not installed.root.exists() and (desktop / "uninstall.cmd").exists() and apps.exists()
    assert "This copy of Syami is uninstalled." in out and "still installed" in out and str(desktop) in out
    assert "Syami is uninstalled." not in out.replace("This copy of Syami is uninstalled.", "")


def test_uninstall_cmd_in_the_unzipped_desktop_download_removes_nothing(installed):
    """The real entry point, as it is double-clicked in the Downloads folder."""
    download = _unzipped(installed)
    before = {p for p in download.rglob("*")} | {p for p in installed.data.rglob("*")}
    done = subprocess.run(["cmd", "/d", "/c", ".\\uninstall.cmd"], cwd=download, env=installed.env(),
                          input="yes\nyes\n\n", capture_output=True, text=True, timeout=120)
    assert done.returncode == 1 and done.stderr == "", done.stdout + done.stderr
    assert "unzipped download" in done.stdout and "is uninstalled" not in done.stdout
    assert {p for p in download.rglob("*")} | {p for p in installed.data.rglob("*")} == before


def test_uninstall_cmd_removes_itself_cleanly(installed):
    """The real entry point, started from inside the Syami folder: declined first, then confirmed."""
    declined = subprocess.run(["cmd", "/d", "/c", ".\\uninstall.cmd"], cwd=installed.root, env=installed.env(),
                              input="no\n\n", capture_output=True, text=True, timeout=120)
    assert declined.returncode == 1 and declined.stderr == "" and (installed.root / "uninstall.cmd").exists()
    done = subprocess.run(["cmd", "/d", "/c", ".\\uninstall.cmd"], cwd=installed.root, env=installed.env(),
                          input="yes\nyes\n\n", capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stderr == ""  # no "batch file cannot be found" after it deleted itself
    assert not installed.root.exists() and not installed.data.exists()


def test_everything_in_the_release_is_covered():
    """A file added to the ZIP must also be added to the uninstall list."""
    spec = importlib.util.spec_from_file_location("build_release", ROOT / "tools" / "build_release.py")
    assert spec is not None and spec.loader is not None
    build_release = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build_release)
    script = (ROOT / "tools" / "uninstall.ps1").read_text(encoding="utf-8")
    for item in build_release.INCLUDE:
        name = f"models/{build_release.BUNDLED}" if item == "models/" else item.rstrip("/")
        assert "'" + name.replace("/", "\\") + "'" in script, item
