"""D-131: uv.lock must hold every dependency pyproject.toml declares.

Setup installs exactly what the lock lists (`uv sync --frozen`, tools/setup_syami.py), so a dependency added to
pyproject.toml without re-locking is silently missing from every clean install. That happened with the eight
Windows OCR packages from M8 (c9afb8e) until D-131.
"""
from pathlib import Path
import re
import tomllib

REPO = Path(__file__).resolve().parents[2]


def _name(requirement: str) -> str:
    return re.split(r"[\s<>=!~;\[@]", requirement.strip(), maxsplit=1)[0].lower().replace("_", "-").replace(".", "-")


def test_every_pyproject_dependency_is_in_the_lock():
    project = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
    lock = tomllib.loads((REPO / "uv.lock").read_text(encoding="utf-8"))
    declared = {_name(r) for r in project["project"]["dependencies"]}
    declared |= {_name(r) for group in project.get("dependency-groups", {}).values() for r in group
                 if isinstance(r, str)}
    packages = {p["name"].lower() for p in lock["package"]}
    syami = next(p for p in lock["package"] if p["name"] == "syami")
    locked_for_syami = {d["name"].lower() for d in syami.get("dependencies", [])}
    locked_for_syami |= {d["name"].lower() for deps in syami.get("dev-dependencies", {}).values() for d in deps}
    assert declared - packages == set(), "declared but not locked: run `uv lock`"
    assert declared - locked_for_syami == set(), "the lock's own record of syami's dependencies is stale: run `uv lock`"


def test_ocr_bindings_are_locked_for_windows():
    lock = (REPO / "uv.lock").read_text(encoding="utf-8")
    for package in ("winrt-runtime", "winrt-windows-media-ocr", "winrt-windows-graphics-imaging"):
        assert f'name = "{package}"' in lock
