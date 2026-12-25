"""The part of the Syami Desktop installer that needs Python (run by install_desktop.ps1, in the installed folder).

It uses the steps of setup_syami.py without their questions: the installer's window has asked. Unlike setup.cmd it never
touches the `syami` command or the user PATH.
"""
from __future__ import annotations

import argparse
import ctypes
from pathlib import Path
import subprocess
import sys
import winreg

import setup_syami as setup

VC_RUNTIME = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


def check_runtime(load=ctypes.CDLL) -> None:
    """The optional language model's engine needs Microsoft's Visual C++ runtime, which a new Windows may not have."""
    try:
        for name in ("msvcp140.dll", "vcruntime140_1.dll"):
            load(name)
    except OSError:
        setup.say(f"Note: the optional language model needs Microsoft's Visual C++ runtime, which is missing here. If you "
                  f"add that model later, install the runtime first from {VC_RUNTIME} (Microsoft's own download).")


def edge_missing() -> bool:
    found = subprocess.run([str(setup.VENV_PYTHON), "-c",
                            "from syami.interface.desktop.window import edge_path; edge_path()"], capture_output=True)
    return found.returncode != 0


def add_shortcut(folder: Path) -> None:
    try:
        if setup.shortcut_state(folder) == "foreign":
            setup.say(f"Note: {folder} already has a different shortcut called Syami, so none was added there.")
            return
        setup._shortcut("write", folder)
    except OSError:
        setup.say(f"Note: the shortcut in {folder} could not be made.")


def register(key: str) -> None:
    """The entry in Settings > Apps. Its removal runs uninstall.cmd, which asks and keeps Syami's data by default."""
    release = (setup.ROOT / "RELEASE.txt").read_text(encoding="utf-8").split("\n", 1)[0]
    size = sum(f.stat().st_size for f in setup.ROOT.rglob("*") if f.is_file()) // 1024
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as entry:
        for name, value in {"DisplayName": "Syami Desktop", "DisplayVersion": release.removeprefix("Syami ").strip(),
                            "Publisher": "Syami", "DisplayIcon": str(setup.ICON), "InstallLocation": str(setup.ROOT),
                            "UninstallString": f'"{setup.ROOT / "uninstall.cmd"}"'}.items():
            winreg.SetValueEx(entry, name, 0, winreg.REG_SZ, value)
        for name, value in {"NoModify": 1, "NoRepair": 1, "EstimatedSize": min(size, 2**32 - 1)}.items():
            winreg.SetValueEx(entry, name, 0, winreg.REG_DWORD, value)


def install(shortcuts: list[Path], apps_key: str) -> None:
    setup.say("Checking this computer")
    setup.check_platform()
    setup.check_space()
    check_runtime()
    setup.input = lambda _prompt="": "yes"  # type: ignore[attr-defined]  # uv: the installer's window said it
    uv = setup.find_uv(may_install=True)
    setup.say("Downloading and installing Syami's components")
    setup.run(uv + ["sync", "--frozen", "--no-dev", "--inexact"] +
              ([] if setup.VENV_PYTHON.exists() else ["--python", sys.executable]), "Installing Syami's components")
    setup.say("Setting up search by meaning")
    if setup.model_state(setup.offline_env()) != "own":
        setup.install_search_model()
        if setup.model_state(setup.offline_env()) != "own":
            raise setup.SetupError("Search by meaning was installed but doesn't start.")
    setup.say("Finishing")
    register(apps_key)
    for folder in shortcuts:
        add_shortcut(folder)
    if edge_missing():
        setup.say("Note: Microsoft Edge was not found. Syami shows its window with Edge, so install it before you open Syami.")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="setup_desktop.py")
    parser.add_argument("--shortcut", type=Path, action="append", default=[], help="a folder that gets a Syami shortcut")
    parser.add_argument("--apps-key", required=True, help="the entry in Settings > Apps, under HKEY_CURRENT_USER")
    args = parser.parse_args(argv)
    try:
        install(args.shortcut, args.apps_key)
    except setup.SetupError as error:
        setup.say(str(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
