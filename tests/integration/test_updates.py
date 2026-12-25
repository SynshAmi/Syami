"""Updates: finding a newer version, preparing it beside the running one, and tools\\apply_update.ps1 swapping the files.

Everything is invented and temporary: a tiny "Syami" with a real (empty) virtual environment, a local web server in
GitHub's place, and throwaway registry keys."""
from __future__ import annotations

from collections.abc import Callable
import functools
import hashlib
import http.server
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile

import pytest

from syami.application import updates
from syami.application.updates import Installation, UpdateError

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows update")
LOCK = '[[package]]\nname = "syami"\nversion = "{0}"\n\n[[package]]\nname = "numpy"\nversion = "{1}"\n'


def release_files(version: str, numpy: str = "1", starts: bool = True, package: str = "cli") -> dict[str, str]:
    """What a release holds, as small as it can be. Its code says its version."""
    return {"RELEASE.txt": f"Syami {version}\nPackage: {package}\n", "README.md": version, "syami.cmd": f"rem {version}",
            "pyproject.toml": f'[project]\nname = "syami"\nversion = "{version}"\n', "uv.lock": LOCK.format(version, numpy),
            "src/syami/__init__.py": "" if starts else "raise SystemError('broken')",
            "src/syami/interface/__init__.py": "", "src/syami/interface/cli.py": f"VERSION = '{version}'",
            "src/syami/interface/desktop/__init__.py": "", "src/syami/interface/desktop/service.py": "",
            "src/syami/application/__init__.py": "", "src/syami/application/session/__init__.py": "",
            "src/syami/application/session/coordinator.py": "",
            "src/syami/application/updates.py": "from pathlib import Path\nclass H:\n  version = (Path(__file__).parents[3] / 'RELEASE.txt')"
                                                ".read_text().split()[1]\ndef installation(): return H\n",
            f"src/syami/only_{version.replace('.', '_')}.py": "", "models/all-minilm-l6-v2/model.bin": version,
            "tools/apply_update.ps1": (ROOT / "tools" / "apply_update.ps1").read_text(encoding="utf-8")}


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8", newline="")


def state(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): p.read_text(encoding="utf-8") for p in root.rglob("*")
            if p.is_file() and not {".venv", ".update", "__pycache__"} & set(p.relative_to(root).parts)}


@pytest.fixture(scope="session")
def empty_venv(tmp_path_factory) -> Path:
    made = tmp_path_factory.mktemp("venv") / ".venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(made)], check=True)
    return made


class World:
    def __init__(self, base: Path, venv: Path, url: str, served: Path):
        self.root, self.url, self.served = base / "My Apps (x86) & co" / "syami-1.0.0", url, served
        write(self.root, {**release_files("1.0.0"), "my notes.txt": "mine", "docs/mine.txt": "mine"})
        shutil.copytree(venv, self.root / ".venv")
        (self.root / ".venv/Lib/site-packages/syami.pth").write_text(str(self.root / "src"), encoding="utf-8")
        self.here = Installation(self.root, "1.0.0", "cli")
        self.keys = [rf"Software\SyamiTest-{uuid.uuid4()}" for _ in range(2)]

    def publish(self, version: str = "1.2.0", change: Callable[[dict], None] | None = None, files: dict[str, str] | None = None) -> None:
        with zipfile.ZipFile(self.served / "p.zip", "w") as archive:
            for name, text in (files or release_files(version)).items():
                archive.writestr(f"syami-{version}/{name}", text)
        data = (self.served / "p.zip").read_bytes()
        manifest = {"schema": 1, "version": version, "minimum": "1.0.0", "notes": ["Better"], "packages": {
            "cli": {"url": f"{self.url}/p.zip", "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}}}
        if change:
            change(manifest)
        (self.served / "m.json").write_text(json.dumps(manifest), encoding="utf-8")

    def prepare(self) -> Path:
        release = updates.check(self.here)
        assert release is not None
        return updates.prepare(release, self.here)

    def apply(self, *more: str, wait: int = 1) -> tuple[int, str]:
        done = subprocess.run([*updates.finish_command(self.root / ".update/apply.ps1", "-Wait", str(wait), "-AppsKey", self.keys[0],
                                                       "-RunOnceKey", self.keys[1], *more)], capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout + done.stderr


@pytest.fixture
def world(tmp_path, empty_venv, monkeypatch):
    import winreg

    served = tmp_path / "served"
    served.mkdir()

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(served)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("SYAMI_UPDATE_URL", f"{url}/m.json")
    made = World(tmp_path, empty_venv, url, served)
    yield made
    server.shutdown()
    for key in made.keys:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass


# --- finding out --------------------------------------------------------------------------------------------------

def test_a_development_checkout_never_checks(monkeypatch):
    assert updates.installation() is None
    monkeypatch.setattr(updates, "fetch_small", lambda *_: pytest.fail("no request"))
    assert updates.watch(lambda _: None, threading.Event()) is None


@pytest.mark.parametrize("version, newer", [("1.2.0", True), ("1.10.0", True), ("1.0.0", False), ("0.9.9", False)])
def test_only_a_higher_stable_version_is_an_update(world, version, newer):
    world.publish(version)
    assert (updates.check(world.here) is not None) is newer
    assert (updates.known(world.here) is not None) is newer  # kept for the next start


@pytest.mark.parametrize("change", [
    lambda m: m.update(version="1.2.0-rc1"), lambda m: m.update(version=None), lambda m: m.pop("packages"),
    lambda m: m["packages"]["cli"].update(url="http://example.com/p.zip"), lambda m: m["packages"]["cli"].update(sha256="x"),
    lambda m: m["packages"]["cli"].update(size=-1), lambda m: m["packages"]["cli"].update(size=True), lambda m: m["packages"].pop("cli")])
def test_a_manifest_that_is_not_right_is_no_update(world, change):
    world.publish(change=change)
    with pytest.raises(UpdateError, match="unavailable"):
        updates.check(world.here)


def test_without_an_answer_it_says_so_and_does_not_ask_again_at_once(world, monkeypatch):
    world.publish()
    updates.check(world.here)
    monkeypatch.setenv("SYAMI_UPDATE_URL", f"{world.url}/gone.json")
    with pytest.raises(UpdateError, match="Syami is running normally"):
        updates.check(world.here)
    assert updates.known(world.here).version == "1.2.0"  # what was known stays known
    monkeypatch.setattr(updates, "check", lambda _: pytest.fail("asked again within the hour"))
    found, stop = [], threading.Event()
    updates.watch(found.append, stop, world.here)
    end = time.monotonic() + 5
    while not found and time.monotonic() < end:
        time.sleep(0.01)
    stop.set()
    assert [r.version for r in found] == ["1.2.0"]


def test_a_server_that_never_answers_holds_nothing_up(world, monkeypatch):
    asked = threading.Event()
    monkeypatch.setattr(updates, "fetch_small", lambda *_: asked.set() or time.sleep(3) or b"")
    began = time.monotonic()
    updates.watch(lambda _: None, threading.Event(), world.here)
    assert time.monotonic() - began < 0.5 and asked.wait(2)


def test_looking_can_be_turned_off_and_keeps_the_other_settings(world, syami_home):
    syami_home.mkdir(exist_ok=True)
    (syami_home / "settings.json").write_text('{"llm": {"a": 1}}')
    assert updates.checking() is True and updates.checking(False) is False
    assert updates.watch(lambda _: None, threading.Event(), world.here) is None
    assert json.loads((syami_home / "settings.json").read_text())["llm"] == {"a": 1}


# --- preparing ----------------------------------------------------------------------------------------------------

def test_preparing_changes_nothing_of_the_installed_program(world):
    before = state(world.root)
    world.publish()
    script = world.prepare()
    assert script == world.root / ".update/apply.ps1" and state(world.root) == before


def _not_syami(files: dict[str, str]) -> dict[str, str]:
    return files


@pytest.mark.parametrize("why, publish", [
    ("checksum", dict(change=lambda m: m["packages"]["cli"].update(sha256="0" * 64))),
    ("can't be installed over", dict(change=lambda m: m.update(minimum="1.1.5"))),
    ("can't be installed by this version", dict(change=lambda m: m.update(schema=2))),
    ("free space", dict(change=lambda m: m["packages"]["cli"].update(size=2**31 - 1))),
    ("404", dict(change=lambda m: m["packages"]["cli"].update(url=m["packages"]["cli"]["url"] + "x"))),
    ("not a Syami release", dict(files={"../../evil.txt": "x"})),
    ("not the announced version", dict(files=release_files("1.3.0"))),
    ("not the announced version", dict(files=release_files("1.2.0", package="desktop"))),
    ("doesn't start", dict(files=release_files("1.2.0", starts=False)))])
def test_what_cannot_be_installed_is_said_and_changes_nothing(world, monkeypatch, why, publish):
    monkeypatch.setattr(updates.shutil, "disk_usage", lambda _: shutil._ntuple_diskusage(10**10, 0, 4 * 2**30))
    before = state(world.root)
    world.publish(**publish)
    with pytest.raises(UpdateError, match=why):
        world.prepare()
    assert state(world.root) == before and not (world.root / ".update/plan.json").exists()
    assert not list(world.root.parent.parent.glob("evil*"))


def _with_small(world, extra: dict[str, str] | None = None, **change) -> None:
    """Publish 1.2.0 with the model 1.0.0 has, and beside it the package without the model."""
    files = {**release_files("1.2.0"), "models/all-minilm-l6-v2/model.bin": "1.0.0"}
    world.publish(files=files)
    with zipfile.ZipFile(world.served / "s.zip", "w") as archive:
        for name, text in {**files, **(extra or {})}.items():
            if not name.startswith("models/") or name in (extra or {}):
                archive.writestr(f"syami-1.2.0/{name}", text)
    data = (world.served / "s.zip").read_bytes()
    manifest = json.loads((world.served / "m.json").read_text())
    manifest["packages"]["cli"]["small"] = {"url": f"{world.url}/s.zip", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                                            "model": updates.fingerprint(world.root / updates.MODEL), **change}
    (world.served / "m.json").write_text(json.dumps(manifest))


def _downloads(world, monkeypatch) -> list[str]:
    asked, real = [], updates.download
    monkeypatch.setattr(updates, "download", lambda url, *a, **k: asked.append(url.rsplit("/", 1)[1]) or real(url, *a, **k))
    return asked


def test_an_update_leaves_the_same_search_model_out_and_keeps_the_one_there(world, monkeypatch):
    _with_small(world)
    asked = _downloads(world, monkeypatch)
    world.prepare()
    assert asked == ["s.zip"]
    code, out = world.apply()
    assert code == 0, out
    now = state(world.root)
    assert now["README.md"] == "1.2.0" and now[r"models\all-minilm-l6-v2\model.bin"] == "1.0.0"


@pytest.mark.parametrize("damage", ["changed", "missing", "no folder", "one more"])
def test_a_search_model_that_is_not_whole_comes_with_the_update(world, monkeypatch, damage):
    _with_small(world)
    model = world.root / updates.MODEL
    if damage == "no folder":
        shutil.rmtree(model)
    elif damage == "missing":
        (model / "model.bin").unlink()
    else:
        (model / ("model.bin" if damage == "changed" else "other.bin")).write_text("1.0.1")  # changed: the same size
    asked = _downloads(world, monkeypatch)
    world.prepare()
    assert asked == ["p.zip"] and world.apply()[0] == 0
    assert [(p.name, p.read_text()) for p in model.iterdir()] == [("model.bin", "1.0.0")]


@pytest.mark.parametrize("change, first", [(dict(url="http://example.com/s.zip"), []), (dict(sha256="0" * 64), ["s.zip"]),
                                           (dict(size=None), []), (dict(model="x"), [])])
def test_a_small_package_that_cannot_be_had_is_no_obstacle(world, monkeypatch, change, first):
    _with_small(world, **change)
    asked = _downloads(world, monkeypatch)
    world.prepare()
    assert asked == [*first, "p.zip"] and world.apply()[0] == 0


def test_a_small_package_with_a_part_of_the_model_is_refused(world):
    before = state(world.root)
    _with_small(world, extra={"models/all-minilm-l6-v2/LICENSE.txt": "x"})
    with pytest.raises(UpdateError, match="not the announced version"):
        world.prepare()
    assert state(world.root) == before


# --- swapping -----------------------------------------------------------------------------------------------------

def test_an_update_replaces_the_program_and_keeps_what_the_user_added(world):
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, world.keys[0]) as key:
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(world.root))
    world.publish()
    world.prepare()
    code, out = world.apply()
    assert code == 0 and "updated from 1.0.0 to 1.2.0" in out, out
    now = state(world.root)
    assert now.pop("my notes.txt") == now.pop(r"docs\mine.txt") == "mine"
    assert now == {name.replace("/", "\\"): text for name, text in release_files("1.2.0").items()}  # no file of the old version
    assert updates.last_result(world.root)["ok"] is True and updates.last_result(world.root) is None
    assert sorted(p.name for p in (world.root / ".update").iterdir()) == ["apply.log", "apply.ps1", "lock", "plan.json"]
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, world.keys[0]) as key:
        assert winreg.QueryValueEx(key, "DisplayVersion")[0] == "1.2.0"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, world.keys[1]) as key, pytest.raises(FileNotFoundError):
        winreg.QueryValueEx(key, "SyamiUpdate")


def test_a_new_version_that_does_not_start_is_taken_back(world):
    before = state(world.root)
    world.publish()
    world.prepare()
    (world.root / ".update/new/src/syami/interface/cli.py").write_text("raise SystemError")  # damaged after the check
    code, out = world.apply()
    assert code == 1 and "did not start" in out and state(world.root) == before
    assert updates.last_result(world.root)["ok"] is False and not updates.interrupted(world.root)


def test_changed_components_that_cannot_be_installed_leave_the_old_ones(world):
    before = state(world.root)
    world.publish()
    world.prepare()
    plan = json.loads((world.root / ".update/plan.json").read_text())
    plan["uv"] = [sys.executable, "-c", "raise SystemExit(1)"]
    (world.root / ".update/plan.json").write_text(json.dumps(plan))
    (world.root / ".update/new/.venv").mkdir()
    code, out = world.apply()
    assert code == 1 and "components" in out and state(world.root) == before
    assert (world.root / ".venv/Scripts/python.exe").is_file()


def test_an_open_syami_is_not_replaced(world):
    before = state(world.root)
    world.publish()
    world.prepare()
    running = subprocess.Popen([str(world.root / ".venv/Scripts/python.exe"), "-c", "import time; time.sleep(60)"])
    try:
        code, out = world.apply()
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(running.pid)], capture_output=True)
    assert code == 1 and "still open" in out and state(world.root) == before


@pytest.mark.parametrize("moves", [0, 1, 2, 3, 6, 11, 15, 40])
def test_an_update_cut_off_anywhere_goes_back_to_the_old_version(world, moves):
    """The helper is ended without warning after some of its moves; -Recover, as at the next sign-in, puts all back."""
    before = state(world.root)
    world.publish()
    script = world.prepare()
    text = script.read_text(encoding="utf-8")
    cut = text.replace("    $null = [IO.Directory]::CreateDirectory((Split-Path -Parent $To))\n",
                       "    $null = [IO.Directory]::CreateDirectory((Split-Path -Parent $To))\n"
                       f"    if ($script:moved++ -ge {moves}) {{ [Diagnostics.Process]::GetCurrentProcess().Kill() }}\n")
    assert cut != text
    script.write_text(cut, encoding="utf-8")
    world.apply()
    script.write_text(text, encoding="utf-8")
    if moves == 40:  # more than there are: it finished
        assert state(world.root)["README.md"] == "1.2.0" and not updates.interrupted(world.root)
        return
    assert updates.interrupted(world.root)
    code, out = world.apply("-Recover")
    assert code == 0 and "back as it was" in out, out
    assert state(world.root) == before and not updates.interrupted(world.root)
    world.prepare()
    assert world.apply()[0] == 0 and state(world.root)["README.md"] == "1.2.0"  # and it can be done again


def test_leftovers_with_very_long_paths_are_cleared(world):
    """Staged components sit deeper than installed ones; what a cut-off update left must not stop the next one."""
    def leave(folder: str) -> Path:
        deep = Path("\\\\?\\" + str(world.root / ".update" / folder / ".venv" / ("d" * 120) / ("e" * 120)))
        deep.mkdir(parents=True)
        (deep / "LICENSE.txt").write_text("x")
        return deep
    left = leave("new")
    world.publish()
    world.prepare()
    assert not left.exists() and not (world.root / ".update/new/.venv").exists()
    left = [leave("old"), leave("undone")]
    code, out = world.apply()
    assert code == 0, out
    assert not any(path.exists() for path in left) and not (world.root / ".update/old").exists()


@pytest.mark.parametrize("app, helper, code", [(0, 0, 0), (1, 0, 1), (75, 0, 0), (75, 1, 1), (75, -1, 1), (76, 0, 1)])
def test_the_command_says_whether_the_update_worked(tmp_path, app, helper, code):
    """-1 is what a helper leaves that was ended from outside."""
    shutil.copy(ROOT / "syami.cmd", tmp_path)
    text = (tmp_path / "syami.cmd").read_text(encoding="utf-8").replace('"%SYAMI_EXE%" %* && exit /b 0', f'cmd /c exit {app} && exit /b 0')
    assert f"cmd /c exit {app}" in text
    (tmp_path / "syami.cmd").write_text(text, encoding="utf-8")
    write(tmp_path, {".venv/Scripts/syami.exe": "", ".update/apply.ps1": f"exit {helper}"})
    assert subprocess.run([str(tmp_path / "syami.cmd"), "update"], capture_output=True, timeout=30).returncode == code


def test_two_updates_never_run_at_once(world):
    world.publish()
    world.prepare()
    (world.root / ".update/swapping").write_text("")
    with open(world.root / ".update/lock", "w") as held:
        import msvcrt
        msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
        code, out = world.apply("-Recover")
    assert code == 1 and "being installed" in out


# --- the window ---------------------------------------------------------------------------------------------------

def test_the_window_says_it_installs_it_and_leaves_for_it(tmp_path, syami_home, monkeypatch):
    from tests.integration.test_desktop_window import App

    app = App(tmp_path, syami_home)
    try:
        assert app.js("document.getElementById('update').childElementCount") == 0
        session = app.session
        session._here = Installation(tmp_path, "1.0.0", "desktop")
        session._found(updates.Release("1.2.0", "https://x/p.zip", 1, "0" * 64, ("<b>Better</b>",), "1.0.0"))
        app.js("poll()")
        app.until("document.querySelector('#update .bt')")
        card = app.js("document.getElementById('update').innerText")
        assert "Syami 1.2.0 is available" in card and "You have 1.0.0" in card and "<b>Better</b>" in card
        app.js("[...document.querySelectorAll('#update button')].find(b => b.textContent === 'Later').click()")
        assert app.js("document.getElementById('update').childElementCount") == 0
        app.js("find('kalman')")  # and everything goes on
        app.until("tab().kind === 'search'")
        assert app.js("document.getElementById('update').childElementCount") == 0

        outcome = [UpdateError("no network")]
        go = threading.Event()

        def prepare(release, here, progress):
            progress("Downloading", 2**20, 2**21)
            go.wait(20)
            if outcome:
                raise outcome.pop()
        monkeypatch.setattr(updates, "prepare", prepare)
        monkeypatch.setattr(updates, "check", lambda here: session._release)
        for ending in ("failed", "ready"):
            go.clear()
            app.js("call('update', {do: 'look'}).then(x => { S.later = null; S.status.update = x.update; drawUpdate(); })")
            app.until("document.querySelector('#update .full')")
            app.js("document.querySelector('#update .full').click()")
            app.until("document.getElementById('update').innerText.includes('1 of 2 MB')")
            session.on_leave = app.window.end
            go.set()
            if ending == "failed":
                app.until("document.getElementById('update').innerText.includes('no network')")
                assert not session.updating and not app.window.closed.is_set()
        assert app.window.closed.wait(15) and session.updating
    finally:
        app.close()
