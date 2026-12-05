"""D-099 (owner-reviewed 2026-12-05): risky and blocked files for `open`."""
from __future__ import annotations

from pathlib import Path

import pytest

from syami.application import open_policy as policy
from syami.application.open_policy import (
    DIRECTION_CONTROLS,
    RISKY_EXTENSIONS,
    WARNING_OF,
    WARNINGS,
    classify,
    disguising_suffix,
    mark_of_the_web,
)

ADDED = {".msu": "windows_update", ".appinstaller": "app_installer", ".diagcab": "diagnostic",
         ".cab": "system_package", ".wim": "system_package", ".jnlp": "java", ".svg": "web", ".html": "web",
         ".htm": "web"}


def make(tmp_path: Path, name: str, content: bytes = b"x") -> str:
    path = tmp_path / name
    path.write_bytes(content)
    return str(path)


def mark(path: str, text: bytes) -> None:
    with open(path + ":Zone.Identifier", "wb") as stream:
        stream.write(text)


# --- extensions and warnings ------------------------------------------------------------------------------

@pytest.mark.parametrize("extension, group", sorted(ADDED.items()))
def test_every_added_extension_is_risky_with_its_own_warning(tmp_path, extension, group):
    decision = classify(make(tmp_path, f"file{extension}"))
    assert decision.category == "risky" and decision.reason == WARNINGS[group]


def test_every_risky_extension_has_exactly_one_known_warning():
    assert set(WARNING_OF) == RISKY_EXTENSIONS and set(WARNING_OF.values()) <= set(WARNINGS)
    assert len(RISKY_EXTENSIONS) == 103  # 94 reviewed + the 9 added by the owner; none removed


@pytest.mark.parametrize("extension, group", [
    (".chm", "help"), (".hlp", "help"), (".grp", "shortcut"), (".mdb", "database"), (".accdb", "database"),
    (".mde", "database"), (".accde", "database"), (".ade", "database"), (".adp", "database"), (".mda", "database"),
    (".mdz", "database"), (".cer", "certificate"), (".reg", "system_settings"), (".exe", "program"),
    (".ps1", "script"), (".lnk", "shortcut"), (".docm", "macro"), (".iso", "disk_image")])
def test_warning_categories_are_accurate(extension, group):
    assert WARNING_OF[extension] == group


def test_no_package_or_image_warning_claims_opening_runs_it():
    for group in ("system_package", "web", "app_installer", "diagnostic", "windows_update", "java", "help", "database"):
        text = WARNINGS[group]
        assert " can " in f" {text} " and not any(word in text for word in (" will ", "runs it", "executes"))
    for group in ("help", "database", "system_package", "shortcut"):
        assert "it is a script" not in WARNINGS[group]


def test_html_stays_document_looking_for_disguise_detection():
    assert {".html", ".htm"} <= policy.DOCUMENT_LOOKING


# --- direction-control characters (any extension) --------------------------------------------------------

@pytest.mark.parametrize("name", ["report‮txt.pdf", "notes⁧.docx", "plain‎.txt"])
def test_direction_controls_block_normal_files(tmp_path, name):
    assert classify(make(tmp_path, name)).category == "blocked"


@pytest.mark.parametrize("name", ["cv‮fdp.exe", "run⁦.ps1", "page‏.html"])
def test_direction_controls_block_risky_files(tmp_path, name):
    decision = classify(make(tmp_path, name))
    assert decision.category == "blocked" and "disguise" in (decision.reason or "")


def test_every_listed_direction_control_blocks(tmp_path):
    for i, ch in enumerate(sorted(DIRECTION_CONTROLS)):
        assert classify(make(tmp_path, f"f{i}{ch}.txt")).category == "blocked"


# --- disguised extensions ------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["invoice.pdf.exe", "report.docx.scr", "photo.jpg.svg", "INVOICE.PDF.EXE",
                                  "invoice.pdf   .exe", "invoice.pdf. .exe", "a.b.pdf.exe", "page.html.htm",
                                  "song.mp3.lnk", "data.csv.cab"])
def test_multiple_suffix_disguises_are_blocked(tmp_path, name):
    decision = classify(make(tmp_path, name))
    assert decision.category == "blocked" and "looks like" in (decision.reason or "")


@pytest.mark.parametrize("name, expected", [("invoice.pdf.exe", ".pdf"), ("my.backup.exe", None),
                                            ("report.pdf", None), ("photo.jpg.svg", ".jpg"), ("x.exe", None)])
def test_disguising_suffix(name, expected):
    assert disguising_suffix(name) == expected


def test_non_disguised_multiple_suffixes_stay_risky(tmp_path):
    assert classify(make(tmp_path, "setup.v2.exe")).category == "risky"
    assert classify(make(tmp_path, "archive.tar.gz")).category == "normal"


# --- Mark of the Web ------------------------------------------------------------------------------------------

def test_motw_absent(tmp_path):
    path = make(tmp_path, "tool.exe")
    assert mark_of_the_web(path).state == "absent" and classify(path).category == "risky"


@pytest.mark.parametrize("zone, category", [(0, "risky"), (1, "risky"), (2, "risky"), (3, "blocked"), (4, "blocked")])
def test_motw_zones(tmp_path, zone, category):
    path = make(tmp_path, "tool.exe")
    mark(path, f"[ZoneTransfer]\r\nZoneId={zone}\r\nReferrerUrl=https://example.invalid/\r\n".encode())
    assert mark_of_the_web(path).zone == zone and classify(path).category == category


@pytest.mark.parametrize("content", [b"[ZoneTransfer]\r\nZoneId=three\r\n", b"[ZoneTransfer]\r\n", b"",
                                     b"[ZoneTransfer]\r\nZoneId=9\r\n", b"ZoneId=1\r\nZoneId=3\r\n",
                                     b"\xff\xfe\x00\xd8garbage", b"\x80\x81\x82ZoneId=3"])
def test_malformed_motw_fails_closed(tmp_path, content):
    path = make(tmp_path, "tool.exe")
    mark(path, content)
    assert mark_of_the_web(path).state == "unreadable"
    decision = classify(path)
    assert decision.category == "blocked" and "cannot be read" in (decision.reason or "")


def test_unreadable_motw_stream_fails_closed(tmp_path, monkeypatch):
    path = make(tmp_path, "tool.exe")
    real_open = open

    def denied(name, *args, **kwargs):
        if str(name).endswith(":Zone.Identifier"):
            raise PermissionError(13, "Access is denied")
        return real_open(name, *args, **kwargs)

    monkeypatch.setattr("builtins.open", denied)
    assert mark_of_the_web(path).state == "unreadable"
    assert classify(path).category == "blocked"


def test_volume_without_streams_has_no_mark(tmp_path, monkeypatch):
    path = make(tmp_path, "tool.exe")
    real_open = open

    def invalid(name, *args, **kwargs):
        if str(name).endswith(":Zone.Identifier"):
            raise OSError(22, "Invalid argument")
        return real_open(name, *args, **kwargs)

    monkeypatch.setattr("builtins.open", invalid)
    monkeypatch.setattr(policy, "_supports_named_streams", lambda p: False)
    assert mark_of_the_web(path).state == "absent"
    monkeypatch.setattr(policy, "_supports_named_streams", lambda p: None)  # capability unknown: fail closed
    assert mark_of_the_web(path).state == "unreadable"


def test_motw_on_normal_files_does_not_block(tmp_path):
    path = make(tmp_path, "report.pdf")
    mark(path, b"[ZoneTransfer]\r\nZoneId=3\r\n")
    assert classify(path).category == "normal"


def test_this_volume_reports_stream_support(tmp_path):
    assert policy._supports_named_streams(str(tmp_path)) is True  # NTFS test machine
