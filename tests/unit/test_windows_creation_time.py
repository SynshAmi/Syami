"""D-028 / QUERY_ARCHITECTURE §9.3: Windows creation-time fixtures.

"Created" means when the file appeared on this disk. These tests pin the NTFS
behaviour Syami relies on and documents, and check that the scanner reports it.
"""
import os
import shutil
import sys
import time

import pytest

from syami.infrastructure.filesystem.scanner import scan_directory

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows file-time behaviour")

GAP = 1.2  # seconds between creating the original and acting on it


def birth(path):
    return os.stat(path).st_birthtime


@pytest.fixture
def original(tmp_path):
    path = tmp_path / "original.txt"
    path.write_text("hello", encoding="utf-8")
    created = birth(path)
    time.sleep(GAP)
    return path, created


def test_copy_gets_a_new_creation_time(original, tmp_path):
    path, created = original
    copy = tmp_path / "copy.txt"
    shutil.copy2(path, copy)
    assert birth(copy) - created >= GAP - 0.2
    assert os.stat(copy).st_mtime == pytest.approx(os.stat(path).st_mtime, abs=0.01)


def test_rename_and_same_volume_move_preserve_creation_time(original, tmp_path):
    path, created = original
    renamed = tmp_path / "renamed.txt"
    os.rename(path, renamed)
    (tmp_path / "sub").mkdir()
    moved = tmp_path / "sub" / "moved.txt"
    shutil.move(renamed, moved)
    assert birth(moved) == pytest.approx(created, abs=0.01)


def test_atomic_save_gets_a_new_creation_time(original, tmp_path):
    path, created = original
    temp = tmp_path / "original.txt.tmp"
    temp.write_text("new content", encoding="utf-8")
    os.replace(temp, path)
    assert birth(path) - created >= GAP - 0.2


def test_delete_and_recreate_inherits_creation_time_through_tunnelling(original):
    path, created = original
    path.unlink()
    path.write_text("recreated", encoding="utf-8")
    # NTFS tunnelling (enabled by default) restores the old creation time.
    assert birth(path) == pytest.approx(created, abs=0.01)


def test_scanner_reports_birth_time_and_file_identity(original, tmp_path):
    path, created = original
    [entry] = [f for f in scan_directory(str(tmp_path)) if f.filename == "original.txt"]
    assert entry.created_at == pytest.approx(created, abs=0.01)
    assert entry.file_id
