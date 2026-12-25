"""Newer versions of Syami: finding out about one, and preparing it beside the running one.

The same for the command line and the window. What a release is made of is said by one small file, its manifest
(`syami-release.json`), published with the packages on GitHub Releases. Pushing code announces nothing: an update exists
once a release with its manifest is published there.

    check()     is there a newer stable version? One request without anything about this computer or its user; its
                answer is kept in update-check.json. A failure changes nothing and is tried again later.
    prepare()   after the user's yes: download the package (the one without the search model, about 1 MB, if the model
                here is the same, file by file), check it against the manifest's SHA-256, unpack it in
                `.update` inside the program folder, get its components ready there if they changed, and start its code
                once. The installed program is not touched.
    `.update\\apply.ps1` (tools/apply_update.ps1) then swaps the files once Syami has closed, checks the result and goes
                back to the old files if anything fails.

None of it opens Syami's data. The checksum finds a damaged or swapped package; it is no signature: whoever controls the
GitHub release controls both files.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import tomllib
from typing import Any
import zipfile

from syami.infrastructure.models.download import DownloadError, allowed_url, download, fetch_small
from syami.infrastructure.runtime import settings_file
from syami.infrastructure.runtime.paths import CODE_ROOT, resolve_home

logger = logging.getLogger(__name__)

MANIFEST_URL = "https://github.com/SynshAmi/Syami/releases/latest/download/syami-release.json"
DOWNLOADS_PAGE = "https://syami.pages.dev"
SECTION = "updates"  # {"check": false} in settings.json turns the look at the start off
STATE_FILE = "update-check.json"
START_EVERY = 3600.0  # seconds: starting Syami again and again asks once an hour at most
RUNNING_EVERY = 6 * 3600.0
WORK = ".update"
MODEL = "models/all-minilm-l6-v2"  # the search model a release brings with it
READY = 75  # exit code of `syami update`: prepared, and syami.cmd starts apply.ps1 now
UNAVAILABLE = "Update check unavailable. Syami is running normally."
_MAX_PACKAGE = 2 * 2**30
_ENVIRONMENT_FREE = 3 * 2**30  # as setup asks for: the components, and room for uv's unpacking
_NO_WINDOW = 0x08000000

Progress = Callable[[str, int, int], None]  # what, bytes done, bytes total (0, 0: no count)


class UpdateError(Exception):
    """Why there is no update now. The message is shown to the user; the installed Syami is unchanged."""


class _NoDownload(UpdateError):
    pass


@dataclass(frozen=True)
class Installation:
    root: Path
    version: str
    package: str  # "cli" or "desktop"


@dataclass(frozen=True)
class Package:
    url: str
    size: int
    sha256: str
    model: str = ""  # without the search model: for a copy whose model folder has this fingerprint


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str
    notes: tuple[str, ...]
    minimum: str  # the oldest version that can update itself to this one
    small: Package | None = None  # the same without the search model


def installation(root: Path = CODE_ROOT) -> Installation | None:
    """This copy, if it is an installed release; None in a development checkout, which never checks or updates."""
    try:
        lines = (root / "RELEASE.txt").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return None
    version = lines[0].removeprefix("Syami ").strip() if lines else ""
    if (root / ".git").exists() or number(version) is None:
        return None
    return Installation(root, version, "desktop" if "Package: desktop" in lines else "cli")


def number(version: Any) -> tuple[int, ...] | None:
    """1.2.3 as (1, 2, 3). Anything else, such as a test version (1.2.0-rc1), is not a stable release."""
    if not isinstance(version, str) or not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version):
        return None
    return tuple(int(part) for part in version.split("."))


def _newer(one: str, than: str) -> bool:
    return (number(one) or ()) > (number(than) or ())


# --- finding out ------------------------------------------------------------------------------------------------

def read_manifest(raw: bytes, package: str) -> Release:
    try:
        data = json.loads(raw)
        if data["schema"] != 1:
            raise UpdateError(f"The newest Syami can't be installed by this version. Get it from {DOWNLOADS_PAGE}; your "
                              "workspaces, index and settings stay.")
        part = data["packages"][package]
        release = Release(data["version"], part["url"], part["size"], part["sha256"].lower(),
                          tuple(str(note)[:200] for note in data.get("notes", [])[:6]), data.get("minimum", "0.0.0"), _small(part.get("small")))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise UpdateError(UNAVAILABLE) from error
    if (number(release.version) is None or number(release.minimum) is None or not isinstance(release.url, str)
            or not allowed_url(release.url) or type(release.size) is not int or not 0 < release.size < _MAX_PACKAGE
            or not re.fullmatch(r"[0-9a-f]{64}", release.sha256)):
        raise UpdateError(UNAVAILABLE)
    return release


def _small(part: Any) -> Package | None:
    """The package without the search model. Anything wrong with it: the whole package is used."""
    try:
        small = Package(part["url"], part["size"], part["sha256"].lower(), part["model"])
        if (allowed_url(small.url) and type(small.size) is int and 0 < small.size < _MAX_PACKAGE
                and all(re.fullmatch(r"[0-9a-f]{64}", digest) for digest in (small.sha256, small.model))):
            return small
    except (KeyError, TypeError, AttributeError):
        pass
    return None


def fingerprint(folder: Path) -> str:
    """Which files are in `folder` and what is in them, from reading them all. tools/build_release.py makes the same."""
    lines = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        with open(path, "rb") as stream:
            lines.append(f"{hashlib.file_digest(stream, 'sha256').hexdigest()} {path.relative_to(folder).as_posix()}\n")
    return hashlib.sha256("".join(sorted(lines)).encode()).hexdigest()


def _state_path() -> Path:
    return resolve_home() / STATE_FILE


def _state() -> dict[str, Any]:
    return settings_file.read(_state_path()) or {}


def check(here: Installation) -> Release | None:
    """The newest release if it is newer than this copy. Asks now; UpdateError when there is no answer."""
    raw = None
    try:
        raw = fetch_small(os.environ.get("SYAMI_UPDATE_URL") or MANIFEST_URL)
        release = read_manifest(raw, here.package)
    except DownloadError as error:
        logger.info("The update check got no answer: %s", error)
        raise UpdateError(UNAVAILABLE) from error
    finally:
        try:
            resolve_home().mkdir(parents=True, exist_ok=True)
            old = _state().get("manifest")
            partial = _state_path().with_name(f"{STATE_FILE}.{os.getpid()}.new")
            partial.write_text(json.dumps({"asked": time.time(), "manifest": raw.decode("utf-8", "replace") if raw else old}),
                               encoding="utf-8")
            os.replace(partial, _state_path())  # Syami's own file
        except OSError:
            pass  # asked again next time
    return release if _newer(release.version, here.version) else None


def known(here: Installation) -> Release | None:
    """The newer release found by the last check, without asking."""
    try:
        release = read_manifest(str(_state().get("manifest") or "").encode(), here.package)
    except UpdateError:
        return None
    return release if _newer(release.version, here.version) else None


def checking(turn: bool | None = None) -> bool:
    """Whether Syami looks for a newer version by itself. With `turn`, that is changed first."""
    path = resolve_home() / "settings.json"
    if turn is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        problem = settings_file.update_section(path, SECTION, {"check": turn})
        if problem:
            raise UpdateError(f"Not changed: {problem}.")
    section = (settings_file.read(path) or {}).get(SECTION)
    return not (isinstance(section, dict) and section.get("check") is False)


def watch(found: Callable[[Release], None], stop: threading.Event, here: Installation | None = None) -> threading.Thread | None:
    """Look now and every few hours, on a thread of its own, and call `found` once for each newer version. Nothing waits
    for it, and a failure is only logged."""
    here = here or installation()
    if here is None or not checking():
        return None

    def look() -> None:
        told = None
        while True:
            try:
                asked = _state().get("asked")
                recent = isinstance(asked, (int, float)) and 0 <= time.time() - asked < START_EVERY
                release = known(here) if recent else check(here)
            except UpdateError:
                release = known(here)
            except Exception as error:
                logger.warning("The update check failed (%s).", type(error).__name__)
                release = None
            if release is not None and release.version != told:
                told = release.version
                found(release)
            if stop.wait(RUNNING_EVERY) or not checking():
                return
    thread = threading.Thread(target=look, name="update-check", daemon=True)
    thread.start()
    return thread


# --- preparing --------------------------------------------------------------------------------------------------

def _components(root: Path) -> tuple[Any, ...]:
    """What the environment in .venv is made from. Syami's own version there says nothing about it."""
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    for package in lock.get("package", []):
        if package.get("name") == "syami":
            package.pop("version", None)
    return lock, project.get("requires-python"), project.get("dependencies"), project.get("scripts")


def _unpack(package: Path, target: Path, version: str) -> None:
    top = f"syami-{version}/"
    with zipfile.ZipFile(package) as archive:
        for info in archive.infolist():
            inside = info.filename.removeprefix(top)
            if info.is_dir():
                continue
            parts = inside.split("/")
            if inside == info.filename or ".." in parts or "" in parts or re.search(r'[\\:]', inside):
                raise UpdateError("The downloaded package is not a Syami release. Nothing was changed.")
            path = target.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, open(path, "wb") as out:
                shutil.copyfileobj(source, out, 1 << 20)


def _python() -> str:
    """The Python that .venv was made from (the window runs its pythonw.exe)."""
    return str(Path(getattr(sys, "_base_executable", sys.executable)).with_name("python.exe"))


def _uv() -> list[str]:
    found = shutil.which("uv")
    if found:
        return [found]
    python = _python()
    if subprocess.run([python, "-m", "uv", "--version"], capture_output=True, creationflags=_NO_WINDOW).returncode == 0:
        return [python, "-m", "uv"]
    raise UpdateError("This update needs uv, the installer tool Syami was set up with, and it was not found. Get the new "
                      f"version from {DOWNLOADS_PAGE}; its setup installs it. Your data stays.")


def _free(folder: Path, need: int) -> None:
    free = shutil.disk_usage(folder).free
    if free < need:
        raise UpdateError(f"The update needs about {need / 2**30:.1f} GB of free space on this drive, and {free / 2**30:.1f} GB "
                          "is free. Nothing was changed.")


def prepare(release: Release, here: Installation, progress: Progress = lambda what, done, total: None) -> Path:
    """Everything that can be done while Syami runs. Returns the script that finishes the update after it has closed."""
    whole = Package(release.url, release.size, release.sha256)
    try:
        small = release.small if release.small and fingerprint(here.root / MODEL) == release.small.model else None
    except OSError:
        small = None  # not all of it can be read: the whole package brings it again
    if small is not None:
        try:
            return _prepare(release, small, here, progress)
        except _NoDownload as error:
            logger.warning("The small package could not be downloaded (%s); trying the whole one.", error)
    return _prepare(release, whole, here, progress)


def _prepare(release: Release, wanted: Package, here: Installation, progress: Progress) -> Path:
    if _newer(release.minimum, here.version):
        raise UpdateError(f"Syami {release.version} can't be installed over {here.version}. Get it from {DOWNLOADS_PAGE}; "
                          "your workspaces, index and settings stay.")
    work = here.root / WORK
    if (work / "swapping").exists():
        raise UpdateError("Another update is being installed. Try again in a minute.")
    new, package = work / "new", work / f"syami-{release.version}{'-small' if wanted.model else ''}.zip"
    try:
        if new.exists():  # of an update that was cut off; in here some paths pass Windows' 260 characters
            shutil.rmtree("\\\\?\\" + str(new.resolve()))
        work.mkdir(exist_ok=True)
        for old in work.glob("*.zip*"):  # of another version; this one's part continues
            if not old.name.startswith(package.name):
                old.unlink()
        _free(work, wanted.size * 4)
        download(wanted.url, package, sha256=wanted.sha256, size=wanted.size, attempts=3,
                 progress=lambda done, total, name: progress("Downloading", done, total or wanted.size))
        progress("Checking the package", 0, 0)
        _unpack(package, new, release.version)
        unpacked = installation(new)
        if (unpacked is None or (unpacked.version, unpacked.package) != (release.version, here.package)
                or (new / MODEL).exists() is bool(wanted.model)):  # a part of the model would replace all of it
            raise UpdateError("The downloaded package is not the announced version. Nothing was changed.")
        plan: dict[str, Any] = {"from": here.version, "to": release.version, "package": here.package, "uv": None}
        python = here.root / ".venv" / "Scripts" / "python.exe"
        if _components(new) != _components(here.root):
            _free(work, _ENVIRONMENT_FREE)
            progress("Getting its components ready", 0, 0)
            plan["uv"] = _uv()
            env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT")}
            made = subprocess.run([*plan["uv"], "sync", "--frozen", "--no-dev", "--python", _python()], cwd=new, env=env, capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
            if made.returncode:
                logger.warning("The update's components could not be installed: %s", (made.stderr or "")[-1500:])
                raise UpdateError("The update's components couldn't be downloaded. Check the network and try again. "
                                  "Nothing was changed.")
            python = new / ".venv" / "Scripts" / "python.exe"
        progress("Checking that it starts", 0, 0)
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import syami.interface.cli, syami.application.session.coordinator,"
                " syami.interface.desktop.service as s; sys.exit(not s.__file__.startswith(sys.argv[1]))")
        tried = subprocess.run([str(python), "-B", "-c", code, str(new / "src")], cwd=new, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
        if tried.returncode:
            logger.warning("The new version did not start: %s", (tried.stderr or "")[-1500:])
            raise UpdateError("The new version doesn't start on this computer, so it was not installed. Nothing was changed.")
        script = work / "apply.ps1"
        shutil.copyfile(new / "tools" / "apply_update.ps1", script)
        (work / "result.json").unlink(missing_ok=True)
        (work / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        return script
    except DownloadError as error:
        words = str(error).replace("un the install", "un the update").replace("unning the install", "unning the update")
        raise _NoDownload(f"{words} Your Syami was not changed.") from error
    except (OSError, zipfile.BadZipFile, tomllib.TOMLDecodeError) as error:
        logger.warning("The update could not be prepared (%s).", type(error).__name__)
        raise UpdateError(f"The update couldn't be prepared ({getattr(error, 'strerror', None) or type(error).__name__}). "
                          "Your Syami was not changed.") from error


# --- after the swap ---------------------------------------------------------------------------------------------

def finish_command(script: Path, *more: str) -> list[str]:
    return ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), *more]


def start_finishing(root: Path, *more: str) -> None:
    """Without a window, and not tied to this process: it waits for it to end. Its folder is not the program's."""
    subprocess.Popen(finish_command(root / WORK / "apply.ps1", *more), cwd=os.environ.get("SystemRoot"), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW | 0x200)


def interrupted(root: Path = CODE_ROOT) -> bool:
    """An update stopped between the old files and the new ones (or is at it now): this code must not run on."""
    return (root / WORK / "swapping").exists()


def last_result(root: Path = CODE_ROOT) -> dict[str, Any] | None:
    """How the last update ended, once."""
    path = root / WORK / "result.json"
    found = settings_file.read(path) if path.exists() else None
    if found:
        try:
            path.unlink()
        except OSError:
            return None
    return found or None
