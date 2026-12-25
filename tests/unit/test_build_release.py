"""D-134: the release ZIP carries the search model's pinned files, each checked against the catalog it is built with."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("build_release", ROOT / "tools" / "build_release.py")
assert _spec is not None and _spec.loader is not None
build_release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_release)


def catalog(files: dict[str, bytes]) -> dict[str, bytes]:
    entry = {"id": build_release.BUNDLED,
             "files": [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in files.items()]}
    return {build_release.CATALOG: json.dumps({"models": [{"id": "other", "files": []}, entry]}).encode()}


def test_only_the_pinned_files_are_bundled_and_a_changed_one_stops_the_build(tmp_path):
    pinned = {"model.safetensors": b"weights", "1_Pooling/config.json": b"{}"}
    (tmp_path / "1_Pooling").mkdir()
    for path, data in pinned.items():
        (tmp_path / path).write_bytes(data)
    (tmp_path / "extra.bin").write_bytes(b"not pinned")
    bundled = build_release.bundled_model(catalog(pinned), tmp_path)
    assert bundled == {f"models/{build_release.BUNDLED}/{p}": b for p, b in pinned.items()}

    (tmp_path / "model.safetensors").write_bytes(b"weightz")  # same size, other bytes
    with pytest.raises(SystemExit, match="not the pinned file"):
        build_release.bundled_model(catalog(pinned), tmp_path)
    (tmp_path / "model.safetensors").unlink()
    with pytest.raises(SystemExit, match="missing"):
        build_release.bundled_model(catalog(pinned), tmp_path)


def test_the_model_folder_and_its_licence_are_in_the_release():
    folder = ROOT / "models" / build_release.BUNDLED
    assert build_release.included(f"models/{build_release.BUNDLED}/LICENSE.txt")
    assert "Apache License" in (folder / "LICENSE.txt").read_text(encoding="utf-8")[:200]
    assert "1110a243fdf4706b3f48f1d95db1a4f5529b4d41" in (folder / "NOTICE.txt").read_text(encoding="utf-8")


def test_each_package_holds_only_its_own_way_to_install_and_the_updater_for_both():
    both = {name for names in build_release.ONLY.values() for name in names}
    assert both <= set(build_release.INCLUDE) and "tools/apply_update.ps1" in set(build_release.INCLUDE) - both


def test_the_notes_installed_copies_show_come_from_the_release_notes():
    notes = build_release.in_short((ROOT / "RELEASE_NOTES.md").read_text(encoding="utf-8"))
    assert 1 <= len(notes) <= 6
    with pytest.raises(SystemExit, match="In short"):
        build_release.in_short("# Syami\n\n## Install\n- x\n")


def test_the_builder_and_an_installed_copy_mean_the_same_by_the_same_search_model(tmp_path):
    from syami.application.updates import MODEL, fingerprint

    assert MODEL == f"models/{build_release.BUNDLED}"
    files = {f"{MODEL}/model.safetensors": b"w", f"{MODEL}/1_Pooling/config.json": b"{}", f"{MODEL}/LICENSE.txt": b"l", "README.md": b"r"}
    for name, data in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    assert build_release.fingerprint(files) == fingerprint(tmp_path / MODEL)
    files[f"{MODEL}/LICENSE.txt"] = b"L"
    assert build_release.fingerprint(files) != fingerprint(tmp_path / MODEL)


def test_every_shipped_font_has_its_licence_and_copyright_beside_it():
    """SIL OFL 1.1, condition 2; and the notices list what the packages hold."""
    assert build_release.included("THIRD_PARTY_NOTICES.md")
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    for folder in (ROOT / "src/syami/interface/desktop/web/assets", ROOT / "website/assets/fonts"):
        licence = (folder / "OFL.txt").read_text(encoding="utf-8")
        notice = (folder / "NOTICE.txt").read_text(encoding="utf-8")
        assert "PERMISSION & CONDITIONS" in licence and "TERMINATION" in licence and "OTHER DEALINGS IN THE FONT SOFTWARE" in licence
        families = {font.name.split("-")[0].lower() for font in folder.glob("*.woff2")}
        assert families == {"figtree", "ibmplexmono", "pixelify"}
        for holder in ("The Figtree Project Authors", 'IBM Corp. with Reserved Font Name "Plex"', "The Pixelify Sans Project Authors"):
            assert holder in licence and holder in notice and holder in notices
