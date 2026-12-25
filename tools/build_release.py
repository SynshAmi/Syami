"""Build Syami's release ZIP from a git commit, reproducibly. Standard library and git only.

    .venv\\Scripts\\python tools\\build_release.py              the release of HEAD (committed files only): both ZIPs and
                                                               the manifest installed copies read
    .venv\\Scripts\\python tools\\build_release.py --ref v1.0   another commit or tag
    .venv\\Scripts\\python tools\\build_release.py --worktree   a TEST build of the working tree (uncommitted
                                                               changes included; named "-worktree", not a release)
    --model-from <folder>   where to take the search model's files from (default: Syami's model store)

Output in dist\\v<version>\\ (a test build: v<version>-worktree\\), all of it to be uploaded to one GitHub release:
    Syami-v<version>-Windows.zip            the command line (setup.cmd), with a .sha256 file next to it
    Syami-Desktop-v<version>-Windows.zip    Syami Desktop (install-desktop.cmd), with a .sha256 file next to it
    ...-update.zip                          each of the two without the search model (about 1 MB), for an update of a copy that
                                            has the same model already. The packages above stay what people download
    syami-release.json                      the manifest: version, notes, and each package's address, size and SHA-256.
                                            The notes are the "In short" lines of RELEASE_NOTES.md
Both hold the same program; each holds only its own way to install it.

Reproducible: the files come from `git archive` (so .gitattributes line endings apply: .cmd files are CRLF), are
written in sorted order with the commit's timestamp and fixed permissions, so the same commit always gives the
same bytes. The ZIP holds one folder, syami-<version>\\, with only what a user needs (INCLUDE below): the
program, its pinned lock file, the launchers (setup.cmd, syami.cmd, bin\\syami.cmd) and the user documentation
(README, SETUP, USER_GUIDE), and the search model (D-134): the 11 files of all-MiniLM-L6-v2 that the catalog pins,
each checked against its pinned size and SHA-256 before it goes in, beside its licence and notice (models\\). The
optional models (language, visual) are not included: each is downloaded by its own command. No tests, evaluation
data or development notes.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import time
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

# Paths (files, or folders ending in "/") shipped to users.
INCLUDE = (
    "src/syami/",
    "tools/setup_syami.py",
    "tools/install_python.ps1",  # setup.cmd offers it when Python 3.12 is missing
    "tools/uninstall.ps1",
    "tools/apply_update.ps1",  # finishes `syami update` and the window's "Update now"
    "tools/install_desktop.ps1",  # Syami Desktop in its own folder, without a terminal (install-desktop.cmd)
    "tools/setup_desktop.py",
    "install-desktop.cmd",
    "uninstall.cmd",
    "setup.cmd",
    "syami.cmd",
    "syami-desktop.cmd",
    "bin/syami.cmd",
    "pyproject.toml",
    "uv.lock",
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "RELEASE_NOTES.md",
    "QUERY_CAPABILITIES.md",
    "models/",  # the search model's licence and notice; build() adds its files (D-134)
    "docs/SETUP.md",
    "docs/USER_GUIDE.md",
)  # Developer documents (DEVELOPMENT, ARCHITECTURE, ...) stay in the repository; the shipped ones link only here.
ONLY = {"cli": ("setup.cmd", "syami.cmd", "syami-desktop.cmd", "bin/syami.cmd"),
        "desktop": ("install-desktop.cmd", "tools/install_desktop.ps1", "tools/setup_desktop.py")}
NAMES = {"cli": "Syami-v{}-Windows", "desktop": "Syami-Desktop-v{}-Windows"}
RELEASES = "https://github.com/SynshAmi/Syami/releases/download"
MINIMUM = "1.0.0"  # the oldest version that can update itself to this one: the first with an updater
NEVER = ("__pycache__/", ".pyc")
BUNDLED = "all-minilm-l6-v2"  # the search model: shipped so setup needs no model download (D-134)
CATALOG = "src/syami/application/models/catalog.json"


def default_model_folder(entry: dict) -> Path:
    # The build runs from a git checkout, whose default data folder is Syami-dev (runtime/paths.py), not the
    # installed product's %LOCALAPPDATA%\Syami.
    home = Path(os.environ.get("SYAMI_HOME") or Path(os.environ["LOCALAPPDATA"]) / "Syami-dev")
    return home / "models" / entry["id"] / entry["revision"].replace(":", "-").replace("/", "-")


def bundled_model(files: dict[str, bytes], source: Path | None) -> dict[str, bytes]:
    """The search model's pinned files from `source`, each checked against the catalog of the commit being built."""
    entry = next(m for m in json.loads(files[CATALOG])["models"] if m["id"] == BUNDLED)
    source = source or default_model_folder(entry)
    out = {}
    for pinned in entry["files"]:
        path = source.joinpath(*pinned["path"].split("/"))
        data = path.read_bytes() if path.is_file() else b""
        if len(data) != pinned["size"] or hashlib.sha256(data).hexdigest() != pinned["sha256"]:
            raise SystemExit(f"{path} is missing or is not the pinned file (size or SHA-256 differ). Install the search "
                             "model first (syami models install search --yes) or pass --model-from <folder>.")
        out[f"models/{BUNDLED}/{pinned['path']}"] = data
    return out


def included(path: str) -> bool:
    if any(part in path for part in NEVER):
        return False
    return any(path == item or (item.endswith("/") and path.startswith(item)) for item in INCLUDE)


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def committed_files(ref: str) -> dict[str, bytes]:
    """The included files at `ref`, as `git archive` writes them (line-ending attributes applied)."""
    archive = git("archive", "--format=tar", ref)
    files = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if member.isfile() and included(member.name):
                files[member.name] = tar.extractfile(member).read()  # type: ignore[union-attr]
    return files


def worktree_files() -> dict[str, bytes]:
    """The included files of the working tree: tracked plus untracked, not ignored."""
    names = git("ls-files", "-z", "--cached", "--others", "--exclude-standard").decode("utf-8").split("\0")
    files = {name: (ROOT / name).read_bytes() for name in sorted(set(names))
             if name and included(name) and (ROOT / name).is_file()}
    for name in files:  # as .gitattributes asks (git archive applies it for commits): batch files are CRLF
        if name.endswith((".cmd", ".bat")):
            files[name] = files[name].replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return files


def in_short(release_notes: str) -> list[str]:
    """The lines an installed copy shows for this version: the list under "## In short"."""
    part = release_notes.replace("\r\n", "\n").partition("\n## In short\n")[2].partition("\n## ")[0]
    notes = [line[2:].strip() for line in part.split("\n") if line.startswith("- ")]
    if not 1 <= len(notes) <= 6 or any(len(note) > 200 for note in notes):
        raise SystemExit('RELEASE_NOTES.md needs an "## In short" list of 1 to 6 lines, each of 200 characters at most.')
    return notes


def write_zip(target: Path, files: dict[str, bytes], top: str, stamp: int) -> None:
    date_time = time.gmtime(max(stamp, 315532800))[:6]  # ZIP dates start in 1980
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(files):
            info = zipfile.ZipInfo(top + path, date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            info.create_system = 0
            archive.writestr(info, files[path])


def fingerprint(files: dict[str, bytes]) -> str:
    """The search model's files in one number: application/updates.py makes the same from an installed copy's."""
    top = f"models/{BUNDLED}/"
    lines = sorted(f"{hashlib.sha256(data).hexdigest()} {path.removeprefix(top)}\n" for path, data in files.items() if path.startswith(top))
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def build(ref: str, worktree: bool, model_from: Path | None = None) -> Path:
    commit = git("rev-parse", ref).decode().strip()
    stamp = int(git("show", "-s", "--format=%ct", ref).decode().strip())
    files = worktree_files() if worktree else committed_files(ref)
    missing = [item for item in INCLUDE if not any(included(name) and (name == item or name.startswith(item))
                                                   for name in files)]
    if missing:
        raise SystemExit(f"These release files are missing at {ref}: {', '.join(missing)} (are they committed?)")
    version = tomllib.loads(files["pyproject.toml"].decode("utf-8"))["project"]["version"]
    files.update(bundled_model(files, model_from))
    folder = DIST / (f"v{version}" + ("-worktree" if worktree else ""))
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"schema": 1, "version": version, "minimum": MINIMUM, "commit": commit,
                "page": f"https://github.com/SynshAmi/Syami/releases/tag/v{version}",
                "notes": in_short(files["RELEASE_NOTES.md"].decode("utf-8")), "packages": {}}
    start = {"cli": "Set up: double-click setup.cmd (type yes to add the syami command). Start: type syami lockin in a new "
                    "terminal, or double-click syami.cmd.",
             "desktop": "Install: double-click install-desktop.cmd. Start: Syami in the Start menu."}
    for package, name in NAMES.items():
        others = {path for other, paths in ONLY.items() if other != package for path in paths}
        mine = {path: data for path, data in files.items() if path not in others}
        mine["RELEASE.txt"] = (f"Syami {version}\nPackage: {package}\nCommit: {commit}\n"
                               f"{'Built from the working tree (test build, not a release).' if worktree else ''}\n"
                               f"{start[package]} Details: docs\\SETUP.md\n").encode("utf-8")

        def pack(target: Path, files: dict[str, bytes]) -> dict:
            write_zip(target, files, f"syami-{version}/", stamp)
            digest = hashlib.sha256(target.read_bytes()).hexdigest()
            print(f"{target}  ({target.stat().st_size / 2**20:.1f} MiB, {len(files)} files)\nsha256 {digest}")
            return {"url": f"{RELEASES}/v{version}/{target.name}", "size": target.stat().st_size, "sha256": digest}
        target = folder / f"{name.format(version)}.zip"
        about = pack(target, mine)
        (folder / f"{target.name}.sha256").write_text(f"{about['sha256']}  {target.name}\n", encoding="ascii", newline="\n")  # LF: sha256sum -c rejects CRLF
        small = {path: data for path, data in mine.items() if not path.startswith(f"models/{BUNDLED}/")}  # all of that folder: it is swapped whole
        about["small"] = {**pack(folder / f"{name.format(version)}-update.zip", small), "model": fingerprint(mine)}
        manifest["packages"][package] = about
    (folder / "syami-release.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return folder


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="build_release.py")
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--worktree", action="store_true", help="test build of the working tree (not a release)")
    parser.add_argument("--model-from", type=Path, help="folder holding the search model's pinned files")
    args = parser.parse_args(argv)
    if not args.worktree and git("status", "--porcelain", "--untracked-files=no", "--", *INCLUDE).strip() \
            and args.ref == "HEAD":
        print("Note: some release files have uncommitted changes; the ZIP contains the committed versions.")
    build(args.ref, args.worktree, args.model_from)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
