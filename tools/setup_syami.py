"""One-step setup of Syami on Windows (run through setup.cmd). Standard library only.

    setup.cmd                    set up or repair: check, install the pinned environment, get the search model,
                                 verify, and offer the `syami` command for every terminal
    setup.cmd --check            verify only: changes nothing, uses no network
    setup.cmd --remove-command   take this folder's `syami` command off your user PATH (nothing else changes)
    setup.cmd --remove-shortcut  take this folder's Syami out of the Start menu (nothing else changes)

What it changes, and nothing else:
- this folder's `.venv` (created, or completed: `uv sync --frozen --no-dev --inexact` installs exactly the
  pinned runtime packages and never removes extra packages, so a developer's test tools stay);
- uv's download cache, and Syami's model store (%LOCALAPPDATA%\\Syami\\models), which gets the search model
  (about 90 MB, Apache-2.0) from the verified copy in this folder's `models` (D-134), or, without it, downloaded;
- after a yes: your user PATH (HKCU\\Environment), which gets this folder's `bin` (holding only `syami.cmd`), so
  `syami lockin` works in any new terminal. Another Syami folder's `bin` already there is replaced, so the
  command always means one Syami;
- after another yes: one shortcut, Syami, in your own Start menu, which opens Syami in a window.
It never touches Syami's index, history or settings (in %LOCALAPPDATA%\\Syami) and never installs anything
outside the folder without asking (uv itself, if missing, only after a yes).
Every step is printed and also written to setup.log in this folder.
"""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
VENV_PYTHON = VENV / "Scripts" / "python.exe"
VENV_PYTHONW = VENV / "Scripts" / "pythonw.exe"  # no terminal window
SYAMI_EXE = VENV / "Scripts" / "syami.exe"
ICON = ROOT / "src" / "syami" / "interface" / "desktop" / "web" / "assets" / "icon.ico"
LOG = ROOT / "setup.log"
BUNDLED_MODEL = ROOT / "models" / "all-minilm-l6-v2"  # the search model's files, shipped in the release ZIP (D-134)
SEARCH_MODEL = "all-minilm-l6-v2"
BIN = ROOT / "bin"  # holds only syami.cmd: the folder put on the user PATH
ENVIRONMENT_KEY = "Environment"  # under HKEY_CURRENT_USER: the user's own environment variables
MIN_FREE_GB = 3.0  # environment about 0.5 GB, search model 90 MB, room for uv's unpacking
REQUIRED = (3, 12)


class SetupError(Exception):
    """A step failed: the message says what happened and what to do."""


def say(text: str = "") -> None:
    print(text, flush=True)
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(text + "\n")


def run(command: list[str], what: str, env: dict | None = None) -> None:
    """Run a step. Its full output goes to setup.log only; if it fails, the end of it is shown as well."""
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"  > {' '.join(command)}\n")
    result = subprocess.run(command, cwd=ROOT, env=env if env is not None else clean_env(), capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    output = (result.stdout or "") + (result.stderr or "")
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(output)
    if result.returncode != 0:
        tail = "\n".join(line for line in output.strip().splitlines()[-12:])
        if tail:
            print("  What it said:\n    " + tail.replace("\n", "\n    "), flush=True)
        raise SetupError(f"{what} didn't work. A network problem is the usual cause: check the connection and run "
                         f"setup.cmd again (it continues where it stopped). More help: \"Troubleshooting\" in "
                         f"docs\\SETUP.md.")


def check_platform() -> None:
    if sys.platform != "win32":
        raise SetupError("Syami runs on Windows 10 or 11 only.")
    if struct.calcsize("P") * 8 != 64:
        raise SetupError("This Python is 32-bit. Install Python 3.12.10 (\"Windows installer (64-bit)\") from "
                         "https://www.python.org/downloads/release/python-31210/ and run setup.cmd again.")
    if sys.version_info[:2] != REQUIRED:
        raise SetupError(f"This is Python {platform.python_version()}; Syami needs Python 3.12 (64-bit). Install it "
                         f"Python 3.12.10 from https://www.python.org/downloads/release/python-31210/ (\"Windows installer (64-bit)\"), then run setup.cmd "
                         f"again.")
    say(f"  Windows {platform.release()}, Python {platform.python_version()} 64-bit: ok")


def check_space() -> None:
    free = shutil.disk_usage(ROOT).free / 2**30
    if free < MIN_FREE_GB:
        raise SetupError(f"Only {free:.1f} GB is free on this drive; setup needs about {MIN_FREE_GB:.0f} GB. Free up "
                         f"space and run setup.cmd again.")
    say(f"  {free:.0f} GB free on this drive: ok")


def find_uv(may_install: bool) -> list[str]:
    found = shutil.which("uv")
    if found:
        return [found]
    probe = subprocess.run([sys.executable, "-m", "uv", "--version"], capture_output=True, text=True)
    if probe.returncode == 0:
        return [sys.executable, "-m", "uv"]
    if not may_install:
        raise SetupError("uv (the package installer Syami uses) is not installed. Run setup.cmd without --check to "
                         "install it, or see docs\\SETUP.md.")
    say("  uv, a small installer tool Syami uses to set itself up, is not installed.")
    say(f"  It can be installed for your user with: \"{sys.executable}\" -m pip install --user uv")
    try:
        answer = input("  Install uv now? Type yes to install, anything else to stop: ").strip().lower()
    except EOFError:
        answer = ""
    if answer != "yes":
        raise SetupError("uv is needed. Install it (command above, or https://docs.astral.sh/uv/), then run "
                         "setup.cmd again.")
    run([sys.executable, "-m", "pip", "install", "--user", "uv"], "Installing uv")
    return [sys.executable, "-m", "uv"]


def uv_version(uv: list[str]) -> str:
    result = subprocess.run(uv + ["--version"], capture_output=True, text=True)
    return result.stdout.strip() or "unknown"


def model_state(env: dict) -> str:
    """"own" (in Syami's model store), "shared" (it only loads from the copy another program keeps on this computer,
    which can go when that program does) or "missing"."""
    result = subprocess.run([str(VENV_PYTHON), "-m", "syami.infrastructure.embedding", "--check", "--own"], cwd=ROOT,
                            env=env, capture_output=True, text=True)
    return {0: "own", 2: "shared"}.get(result.returncode, "missing")


def clean_env() -> dict:
    """The environment for uv and the model download: another activated virtual environment is ignored (uv would
    warn about it), and Hugging Face's Windows symlink warning is silenced (its cache works without them)."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    return env


def offline_env() -> dict:
    env = clean_env()
    env["HF_HUB_OFFLINE"] = "1"  # checks never use the network
    env["TRANSFORMERS_OFFLINE"] = "1"
    return env


def _same_folder(entry: str, folder: Path) -> bool:
    expanded = os.path.expandvars(entry.strip().strip('"')).rstrip("\\/")
    return bool(expanded) and os.path.normcase(os.path.abspath(expanded)) == os.path.normcase(str(folder))


def _is_syami_bin(entry: str) -> bool:
    """A PATH entry that is some Syami folder's `bin` (this one or another copy)."""
    folder = Path(os.path.expandvars(entry.strip().strip('"')))
    return (folder.name.lower() == "bin" and (folder / "syami.cmd").is_file()
            and (folder.parent / "tools" / "setup_syami.py").is_file())


def with_command(path_value: str, folder: Path) -> str:
    """The PATH value with `folder` added at the end and any other Syami `bin` removed; other entries unchanged."""
    entries = [e for e in path_value.split(";") if e.strip()]
    kept = [e for e in entries if not _same_folder(e, folder) and not _is_syami_bin(e)]
    return ";".join(kept + [str(folder)])


def without_command(path_value: str, folder: Path) -> str:
    """The PATH value with `folder` removed; other entries unchanged."""
    return ";".join(e for e in path_value.split(";") if e.strip() and not _same_folder(e, folder))


def read_user_path(key: str = ENVIRONMENT_KEY) -> tuple[str, int]:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            value, kind = winreg.QueryValueEx(handle, "Path")
            return str(value), kind
    except FileNotFoundError:
        return "", winreg.REG_EXPAND_SZ


def write_user_path(value: str, kind: int, key: str = ENVIRONMENT_KEY) -> None:
    """Write the user PATH, keeping its registry type (normally REG_EXPAND_SZ, so %VARIABLES% keep working), and
    tell Windows it changed, so terminals opened from now on see it."""
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
        winreg.SetValueEx(handle, "Path", 0, kind, value)
    if key == ENVIRONMENT_KEY:
        result = ctypes.c_size_t()
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 5000,
                                                 ctypes.byref(result))  # HWND_BROADCAST, WM_SETTINGCHANGE


def command_registered(key: str = ENVIRONMENT_KEY) -> bool:
    value, _ = read_user_path(key)
    return any(_same_folder(e, BIN) for e in value.split(";"))


def offer_command() -> None:
    """Step 5: make `syami` work in any terminal, after a yes."""
    say("5. The syami command for any terminal")
    if command_registered():
        say("  already set up: in a new terminal, type  syami lockin")
        return
    say(f"  This adds {BIN} to your user PATH, so you can type  syami lockin  in any new terminal.")
    say("  It changes nothing else; setup.cmd --remove-command takes it off again.")
    try:
        answer = input("  Add it? Type yes to add, anything else to skip: ").strip().lower()
    except EOFError:
        answer = ""
    if answer != "yes":
        say("  skipped: start Syami with syami.cmd in this folder (run setup.cmd again to add it later)")
        return
    value, kind = read_user_path()
    write_user_path(with_command(value, BIN), kind)
    say("  added: open a NEW terminal and type  syami lockin")


def remove_command() -> int:
    value, kind = read_user_path()
    if not any(_same_folder(e, BIN) for e in value.split(";")):
        say("The syami command of this folder is not on your user PATH; nothing changed.")
        return 0
    write_user_path(without_command(value, BIN), kind)
    say(f"Removed {BIN} from your user PATH. Terminals opened from now on no longer know `syami`.")
    return 0


# The shell's own shortcut object: WScript.Shell, the usual way, fails on folder names outside the Windows code page
# (a user name in Hindi, for example). Values arrive as environment variables, so no name can become code.
_SHORTCUT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$folder = if ($env:SYAMI_LNK_FOLDER) { $env:SYAMI_LNK_FOLDER } else { [Environment]::GetFolderPath('Programs') }
$file = Join-Path $folder 'Syami.lnk'
if ($env:SYAMI_LNK_DO -eq 'write') {
    $new = -not (Test-Path -LiteralPath $file)
    if ($new) { [IO.File]::WriteAllBytes($file, @()) }
    try {
        $link = (New-Object -ComObject Shell.Application).NameSpace($folder).ParseName('Syami.lnk').GetLink
        $link.Path = $env:SYAMI_LNK_TARGET
        $link.Arguments = '-m syami.interface.desktop'
        $link.WorkingDirectory = $env:SYAMI_LNK_ROOT
        $link.Description = 'Find, ask about and organise your files'
        $link.SetIconLocation($env:SYAMI_LNK_ICON, 0)
        $link.Save($file)
    } catch { if ($new) { [IO.File]::Delete($file) }; throw }
}
if ($env:SYAMI_LNK_DO -eq 'remove') { [IO.File]::Delete($file) }
if (Test-Path -LiteralPath $file) {
    $link = (New-Object -ComObject Shell.Application).NameSpace($folder).ParseName('Syami.lnk').GetLink
    'path=' + $link.Path
    'arguments=' + $link.Arguments
}
"""


def _shortcut(do: str, folder: Path | None = None) -> dict[str, str]:
    """`read`, `write` or `remove` Syami.lnk in the user's Start menu (or `folder`, for tests); what is there after."""
    env = {**os.environ, "SYAMI_LNK_DO": do, "SYAMI_LNK_FOLDER": str(folder or ""), "SYAMI_LNK_ROOT": str(ROOT),
           "SYAMI_LNK_TARGET": str(VENV_PYTHONW), "SYAMI_LNK_ICON": str(ICON)}
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SHORTCUT], env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        with open(LOG, "a", encoding="utf-8") as log:
            log.write(done.stderr + "\n")
        raise OSError("the Start menu shortcut could not be read or changed")
    return dict(line.split("=", 1) for line in done.stdout.splitlines() if "=" in line)


def shortcut_state(folder: Path | None = None) -> str:
    """`none`, `ours`, `other` (another copy of Syami) or `foreign` (something else called Syami)."""
    found = _shortcut("read", folder)
    if not found:
        return "none"
    if _same_folder(found.get("path", ""), VENV_PYTHONW):
        return "ours"
    return "other" if "syami.interface.desktop" in found.get("arguments", "") else "foreign"


def offer_shortcut(folder: Path | None = None) -> None:
    """Step 6: Syami's window in the Start menu, after a yes. Never fails the setup."""
    say("6. Syami in the Start menu")
    try:
        state = shortcut_state(folder)
        if state == "ours":
            _shortcut("write", folder)  # the icon or the command may have changed since
            say("  already there: open the Start menu and type  Syami")
            return
        if state == "foreign":
            say("  skipped: your Start menu already has a different shortcut called Syami. "
                "Start Syami's window with syami-desktop.cmd in this folder.")
            return
        say("  This adds one shortcut to your own Start menu. It opens Syami in a window (shown by Microsoft Edge).")
        if state == "other":
            say("  It replaces the one there now, which opens another copy of Syami.")
        say("  setup.cmd --remove-shortcut takes it out again.")
        try:
            answer = input("  Add it? Type yes to add, anything else to skip: ").strip().lower()
        except EOFError:
            answer = ""
        if answer != "yes":
            say("  skipped: start the window with syami-desktop.cmd in this folder (run setup.cmd again to add it later)")
            return
        _shortcut("write", folder)
        say("  added: open the Start menu and type  Syami")
    except OSError as error:
        say(f"  not added: {error}. Start the window with syami-desktop.cmd in this folder. Details: {LOG}")


def remove_shortcut(folder: Path | None = None) -> int:
    try:
        if shortcut_state(folder) != "ours":
            say("This folder's Syami is not in your Start menu; nothing changed.")
            return 0
        _shortcut("remove", folder)
    except OSError as error:
        say(f"Nothing was removed: {error}. Details: {LOG}")
        return 1
    say("Removed Syami from your Start menu. syami-desktop.cmd in this folder still opens the window.")
    return 0


def setup(check_only: bool) -> None:
    say("1. Checking this computer")
    check_platform()
    if not check_only:
        check_space()
    uv = find_uv(may_install=not check_only)
    say("  installer tool (uv): ok")
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"  {uv_version(uv)}\n")

    say("2. Syami's components")
    if check_only:
        if not VENV_PYTHON.exists() or not SYAMI_EXE.exists():
            raise SetupError("Syami's components are not installed yet. Run setup.cmd (without --check).")
        run(uv + ["sync", "--frozen", "--no-dev", "--inexact", "--check",
                  "--no-install-project"],
            "Checking Syami's components")
        say("  installed and complete: ok")
    else:
        existing = VENV_PYTHON.exists()
        say("  checking and completing them" if existing else
            "  installing them (about 0.5 GB; this takes a few minutes the first time)")
        # An existing environment keeps its own interpreter; a new one is made from this Python 3.12.
        run(uv + ["sync", "--frozen", "--no-dev", "--inexact"] + ([] if existing else ["--python", sys.executable]),
            "Installing Syami's components")

    say("3. Search by meaning (about 90 MB)")
    state = model_state(offline_env())
    if state == "own":
        say("  ready: ok")
    elif check_only and state == "shared":
        say("  ready, with the copy another program keeps on this computer; setup.cmd gives Syami its own")
    elif check_only:
        raise SetupError("Search by meaning is not set up yet. Run setup.cmd (without --check).")
    else:
        install_search_model()
        if model_state(offline_env()) != "own":
            raise SetupError("Search by meaning was installed but doesn't start. Run setup.cmd again; if it "
                             "happens again, see \"Troubleshooting\" in docs\\SETUP.md.")
        say("  ready, and it loads without the network: ok")

    say("4. Syami itself")
    result = subprocess.run([str(SYAMI_EXE), "--help"], cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        with open(LOG, "a", encoding="utf-8") as log:
            log.write((result.stderr or result.stdout) + "\n")
        raise SetupError("Syami was installed but doesn't start. Run setup.cmd again; if it happens again, send "
                         "setup.log with your report.")
    say("  Syami starts: ok")

    if check_only:
        say("5. The syami command for any terminal")
        say("  set up: ok" if command_registered() else
            "  not set up (optional): run setup.cmd to add it, or start Syami with syami.cmd in this folder")
        say("6. Syami in the Start menu")
        try:
            there = shortcut_state() == "ours"
        except OSError:
            there = False
        say("  there: ok" if there else
            "  not there (optional): run setup.cmd to add it, or open the window with syami-desktop.cmd in this folder")
    else:
        offer_command()
        offer_shortcut()
        offer_extras()


def install_search_model(run=subprocess.run) -> None:
    """The copy shipped in this folder, checked file by file against its pinned SHA-256 (no network: D-134); without
    it, or if it fails its check, a download from huggingface.co with progress, retries and resume. Output is shown
    live, so a slow or failing download is never a silent wait."""
    if (BUNDLED_MODEL / "model.safetensors").is_file():
        say("  installing the copy included with Syami; every file is checked against its published SHA-256")
        result = run([str(SYAMI_EXE), "models", "import", SEARCH_MODEL, str(BUNDLED_MODEL), "--yes"], cwd=ROOT,
                     env=offline_env())
        if result.returncode == 0:
            return
        say("  the included copy didn't pass its check (the reason is above), so it will be downloaded instead")
    else:
        say("  this folder has no included copy, so it will be downloaded")
    say("  downloading it from huggingface.co, where it is published (progress below)")
    result = run([str(SYAMI_EXE), "models", "install", "search", "--yes"], cwd=ROOT, env=clean_env())
    if result.returncode != 0:
        raise SetupError("Search by meaning was not installed (the reason is above). Everything before it is set "
                         "up. Check the network and run setup.cmd again: the download continues where it stopped. "
                         "Or extract the full Syami ZIP again, which includes the model, and run setup.cmd.")


EXTRAS = (  # (pack, what it does, sizes) - the one-step installs of `syami models install` (D-129)
    ("language", "The local language model: Syami understands requests in everyday words, follow-up wording and "
                 "style instructions. Search works without it.",
     "about 2.7 GB to download, about 6 GB free needed while installing (2.7 GB afterwards); much less if Ollama "
     "already has this model"),
    ("visual", "Visual search: find photos by what they show (\"photos of a beach\"). Other searches work without it.",
     "about 610 MB to download"),
)


def offer_extras(ask=input, run=subprocess.run) -> list[str]:
    """7. Optional extras: each asked with its size; installed only after a typed yes. Returns the packs installed."""
    say("7. Optional extras (you can add them later with /models install in Syami)")
    installed = []
    for pack, purpose, sizes in EXTRAS:
        say(f"  {purpose}")
        say(f"  Size: {sizes}.")
        try:
            answer = ask("  Install it now? Type yes to install, anything else to skip: ").strip().lower()
        except EOFError:
            answer = ""
        if answer != "yes":
            say(f"  skipped: add it later in Syami with  /models install {pack}")
            continue
        result = run([str(SYAMI_EXE), "models", "install", pack, "--yes"], cwd=ROOT)
        if result.returncode == 0:
            say("  installed and checked: ok")
            installed.append(pack)
        elif result.returncode == 3:
            say("  installed, but its check didn't pass: in Syami, /llm status or /models says more")
            installed.append(pack)
        else:
            say(f"  not ready (the message above says which piece is missing, and why). Setup is still complete; try "
                f"again later with /models install {pack}: it keeps what is installed and continues the rest.")
    return installed


def main(argv: list[str]) -> int:
    check_only = "--check" in argv
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"\n=== setup {' '.join(argv)}\n")
    if "--remove-command" in argv:
        return remove_command()
    if "--remove-shortcut" in argv:
        return remove_shortcut()
    say("Syami setup" + (" (check only: nothing is changed, no network)" if check_only else ""))
    say(f"Folder: {ROOT}")
    say("Your Syami data (%LOCALAPPDATA%\\Syami) is not touched by setup.")
    say()
    try:
        setup(check_only)
    except SetupError as error:
        say()
        say(f"Setup stopped: {error}")
        say(f"Details: {LOG}")
        return 1
    except KeyboardInterrupt:
        say()
        say("Setup was interrupted. Run setup.cmd again: it continues from where it stopped.")
        return 1
    say()
    if check_only:
        say("Everything is in place.")
    else:
        say("Setup complete. Start Syami: type  syami lockin  in a new terminal (if you added the command), or "
            "double-click syami.cmd in this folder. For the window: Syami in the Start menu (if you added it), or "
            "syami-desktop.cmd.")
        say("Optional extras can be added any time: /models in Syami shows what is installed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
