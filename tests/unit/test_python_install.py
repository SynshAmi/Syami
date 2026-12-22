"""setup.cmd's Python 3.12 handling: detection, the optional automatic install (tools\\install_python.ps1) and the
manual fallback.

The script's steps are tested with its download and installer launch replaced (a real Python installer run would
repair or change this computer's own Python 3.12). The download and both checks run for real against python.org
only with SYAMI_NETWORK_TESTS=1.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "install_python.ps1"
PSF_SIGNED = Path(sys.base_prefix) / "python.exe"   # the base Python 3.12 of .venv: signed by the PSF
OTHER_SIGNED = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "curl.exe"  # validly signed by Microsoft
MANUAL = "Install Python 3.12.10 from https://www.python.org/downloads/release/python-31210/"
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows setup")


def _ps(literal: Path | str) -> str:
    return "'" + str(literal).replace("'", "''") + "'"


def run_script(tmp_path: Path, answer: str | None, *, source: Path = PSF_SIGNED, pin: Path | None = None,
               installer_code: int = 0, installed_ok: bool = True, download_fails: bool = False,
               registered: str | None = None) -> tuple[int, str, list[str]]:
    """Invoke-Main with the download, the installer and (optionally) the registry check replaced."""
    calls = tmp_path / "calls.txt"
    harness = tmp_path / "harness.ps1"
    pin_line = f"$Sha256 = (Get-FileHash -LiteralPath {_ps(pin)} -Algorithm SHA256).Hash" if pin else ""
    harness.write_text(f"""
. {_ps(SCRIPT)}
$TargetDir = {_ps(tmp_path / 'Python312')}
{pin_line}
function Get-RegisteredPython312 {{ {('return ' + _ps(registered)) if registered else 'return $null'} }}
function Save-Installer([string]$Destination) {{
    Add-Content -LiteralPath {_ps(calls)} -Value 'download'
    {'throw "no network"' if download_fails else f'Copy-Item -LiteralPath {_ps(source)} -Destination $Destination'}
}}
function Invoke-PythonInstaller([string]$File, [string[]]$Arguments) {{
    Add-Content -LiteralPath {_ps(calls)} -Value ('install ' + ($Arguments -join ' '))
    return {installer_code}
}}
function Test-Python312([string]$Python) {{ return ${'true' if installed_ok else 'false'} }}
exit (Invoke-Main)
""", encoding="utf-8")
    temp = tmp_path / "temp"  # the script's download folder goes here, so a test sees only its own
    temp.mkdir(exist_ok=True)
    result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                             str(harness)], input=None if answer is None else answer + "\n",
                            env={**os.environ, "TEMP": str(temp), "TMP": str(temp)},
                            stdin=subprocess.DEVNULL if answer is None else None,
                            capture_output=True, text=True, timeout=120)
    lines = calls.read_text(encoding="utf-8-sig").splitlines() if calls.exists() else []
    return result.returncode, result.stdout + result.stderr, lines


def test_declining_installs_nothing_and_downloads_nothing(tmp_path):
    code, out, calls = run_script(tmp_path, "no")
    assert code == 2
    assert "Install Python 3.12.10 now?" in out and "skipped" in out
    assert calls == []


def test_closed_input_counts_as_no(tmp_path):
    code, _, calls = run_script(tmp_path, None)
    assert code == 2 and calls == []


def test_yes_downloads_checks_and_installs_for_this_user_only(tmp_path):
    code, out, calls = run_script(tmp_path, "yes", pin=PSF_SIGNED)
    assert code == 0, out
    assert calls[0] == "download" and calls[1].startswith("install ")
    arguments = calls[1]
    for expected in ("/passive", "InstallAllUsers=0", "PrependPath=0", "Include_launcher=0",
                     "InstallLauncherAllUsers=0", "AssociateFiles=0", f'TargetDir="{tmp_path / "Python312"}"'):
        assert expected in arguments
    assert "/quiet" not in arguments and "InstallAllUsers=1" not in arguments
    assert "installed and checked" in out
    assert not list((tmp_path / "temp").iterdir())  # the download folder is deleted after a success


def test_a_file_with_another_hash_is_deleted_and_never_run(tmp_path):
    code, out, calls = run_script(tmp_path, "yes")  # the real pin: a copied python.exe is not the installer
    assert code == 1
    assert "not the published installer" in out
    assert calls == ["download"]


def test_a_validly_signed_file_from_another_publisher_is_refused(tmp_path):
    assert OTHER_SIGNED.is_file()
    code, out, calls = run_script(tmp_path, "yes", source=OTHER_SIGNED, pin=OTHER_SIGNED)
    assert code == 1
    assert "not signed by the Python Software Foundation" in out
    assert calls == ["download"]


def test_an_unsigned_file_with_the_pinned_hash_is_refused(tmp_path):
    unsigned = tmp_path / "unsigned.exe"
    unsigned.write_bytes(b"MZ not a real installer")
    code, out, calls = run_script(tmp_path, "yes", source=unsigned, pin=unsigned)
    assert code == 1
    assert "signature is not valid" in out
    assert calls == ["download"]


def test_a_failed_download_is_reported(tmp_path):
    code, out, calls = run_script(tmp_path, "yes", download_fails=True)
    assert code == 1
    assert "download didn't work" in out and "no network" in out
    assert calls == ["download"]


def test_a_cancelled_installation_is_reported(tmp_path):
    code, out, _ = run_script(tmp_path, "yes", pin=PSF_SIGNED, installer_code=1602)
    assert code == 1 and "cancelled" in out


def test_a_failed_installation_keeps_its_log_and_is_reported(tmp_path):
    code, out, _ = run_script(tmp_path, "yes", pin=PSF_SIGNED, installer_code=1603)
    assert code == 1 and "stopped with code 1603" in out and "python-install.log" in out
    assert len(list((tmp_path / "temp").glob("syami-python-*"))) == 1  # kept, for the installer's log


def test_an_installation_that_does_not_start_is_reported(tmp_path):
    code, out, _ = run_script(tmp_path, "yes", pin=PSF_SIGNED, installed_ok=False)
    assert code == 1 and "does not start" in out


def test_an_existing_python_312_is_never_changed(tmp_path):
    code, out, calls = run_script(tmp_path, "yes", registered=r"HKCU:\Software\Python\PythonCore\3.12")
    assert code == 1
    assert "will not change an existing Python" in out
    assert "Install Python 3.12.10 now?" not in out and calls == []


def test_the_registry_and_folder_guard_sees_this_computers_python(tmp_path):
    # Unreplaced: on a computer with a registered Python 3.12 (this one, if py -3.12 works) the guard fires.
    result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                             f". {_ps(SCRIPT)}; $r = Get-RegisteredPython312; if ($r) {{ 'FOUND ' + $r }} else {{ 'NONE' }}"],
                            capture_output=True, text=True, timeout=60)
    registered = subprocess.run(["py", "-3.12", "-c", "import sys; print(sys.prefix)"], capture_output=True,
                                text=True).returncode == 0 if shutil.which("py") else False
    assert result.stdout.strip().startswith("FOUND" if registered else ("FOUND", "NONE"))


@pytest.mark.skipif(os.environ.get("SYAMI_NETWORK_TESTS") != "1", reason="downloads 26 MB from python.org")
def test_the_real_download_passes_both_checks(tmp_path):
    target = tmp_path / "python-3.12.10-amd64.exe"
    result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                             f". {_ps(SCRIPT)}; Save-Installer {_ps(target)}; $p = Test-Installer {_ps(target)}; "
                             "if ($p) { 'FAIL ' + $p } else { 'PASS' }"],
                            capture_output=True, text=True, timeout=900)
    assert result.stdout.strip().endswith("PASS"), result.stdout + result.stderr


# --- setup.cmd itself, from a copy whose setup_syami.py is a stub that prints the Python it was started with -----

def _setup_copy(tmp_path: Path) -> Path:
    folder = tmp_path / "My Apps (test)" / "syami"
    (folder / "tools").mkdir(parents=True)
    shutil.copyfile(ROOT / "setup.cmd", folder / "setup.cmd")
    shutil.copyfile(SCRIPT, folder / "tools" / "install_python.ps1")
    (folder / "tools" / "setup_syami.py").write_text(
        "import sys, struct\nprint('STUB', sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8)\n",
        encoding="utf-8")
    return folder


def _no_python_on_path(local_app_data: Path) -> dict:
    system = os.environ.get("SystemRoot", r"C:\Windows")
    env = dict(os.environ)
    env.pop("VIRTUAL_ENV", None)
    env["PATH"] = ";".join([rf"{system}\System32", system, rf"{system}\System32\WindowsPowerShell\v1.0"])
    env["LOCALAPPDATA"] = str(local_app_data)
    env["ProgramFiles"] = str(local_app_data / "ProgramFiles")
    return env


def _run_setup(folder: Path, args: list[str], env: dict | None = None, answer: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(["cmd", "/c", str(folder / "setup.cmd"), *args], cwd=folder, env=env, input=answer,
                          capture_output=True, text=True, timeout=180)


def test_setup_uses_an_installed_python_312(tmp_path):
    folder = _setup_copy(tmp_path)
    result = _run_setup(folder, ["--check"])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STUB 3 12 64" in result.stdout


def test_setup_finds_python_312_in_its_own_folder_without_path_or_launcher(tmp_path):
    real_local = Path.home() / "AppData" / "Local"  # tests run with a temporary LOCALAPPDATA (conftest)
    own = real_local / "Programs" / "Python" / "Python312" / "python.exe"
    if not own.is_file():
        pytest.skip("no per-user Python 3.12 on this computer")
    folder = _setup_copy(tmp_path)
    env = _no_python_on_path(tmp_path / "unused")
    env["LOCALAPPDATA"] = str(real_local)
    result = _run_setup(folder, ["--check"], env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STUB 3 12 64" in result.stdout


def test_setup_check_without_python_only_explains(tmp_path):
    folder = _setup_copy(tmp_path)
    result = _run_setup(folder, ["--check"], _no_python_on_path(tmp_path / "local"))
    assert result.returncode == 1
    assert MANUAL in result.stdout
    assert "STUB" not in result.stdout and "Install Python 3.12.10 now?" not in result.stdout


def test_setup_without_python_offers_the_install_and_declining_keeps_the_manual_steps(tmp_path):
    folder = _setup_copy(tmp_path)
    result = _run_setup(folder, [], _no_python_on_path(tmp_path / "local"), answer="no\n\n")
    assert result.returncode == 1
    assert MANUAL in result.stdout and "STUB" not in result.stdout
    # The offer, or (on a computer with a registered Python 3.12, like a developer's) the refusal to change it.
    assert "Install Python 3.12.10 now?" in result.stdout or "will not change an existing Python" in result.stdout
