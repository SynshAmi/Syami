"""Safe recursive traversal (D-094): links and junctions are never followed, a junction loop ends,
cloud-only placeholders are never opened, and scans commit and yield in batches.

Uses real Windows mechanisms where possible: junctions from `mklink /J`, symbolic links where the OS
allows creating them, and FILE_ATTRIBUTE_OFFLINE (one of the cloud-only attributes) set on a real file.
"""
import builtins
import ctypes
import io
import os
import subprocess
import sys
from typing import Any, cast

import pytest

from syami.application.documents.processing import DocumentProcessingService
from syami.application.indexing import index_directory
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.filesystem.cloud import FILE_ATTRIBUTE_OFFLINE, CloudOnlyFile, is_cloud_only
from syami.infrastructure.filesystem.hasher import calculate_file_hash
from syami.infrastructure.filesystem import scanner
from syami.infrastructure.filesystem.scanner import scan_directory

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows file-system behaviour")


def junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


@pytest.fixture
def links():
    """Junctions and links made by a test, removed afterwards without touching their targets."""
    made = []
    yield made
    for link in made:
        if os.path.lexists(link):
            os.rmdir(link) if os.path.isdir(link) else os.unlink(link)


def set_offline(path, offline: bool):
    kernel32 = ctypes.windll.kernel32
    kernel32.GetFileAttributesW.restype = ctypes.c_uint32
    attributes = kernel32.GetFileAttributesW(str(path))
    attributes = (attributes | FILE_ATTRIBUTE_OFFLINE) if offline else (attributes & ~FILE_ATTRIBUTE_OFFLINE)
    assert kernel32.SetFileAttributesW(str(path), attributes)


def documents(db):
    connection = get_connection(db)
    try:
        return {row["filename"]: dict(row) for row in connection.execute(
            "SELECT * FROM documents WHERE deleted_at IS NULL")}
    finally:
        connection.close()


@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "root"
    (folder / "sub").mkdir(parents=True)
    (folder / "top.txt").write_text("top", encoding="utf-8")
    (folder / "sub" / "inner.txt").write_text("inner", encoding="utf-8")
    return folder


@pytest.fixture
def db(tmp_path):
    return tmp_path / "syami_home" / "syami.db"


# --- links and loops -------------------------------------------------------------------------------

def test_a_junction_loop_ends_and_each_file_is_indexed_once(root, db, links):
    loop = root / "sub" / "back_to_root"
    junction(loop, root)
    links.append(loop)

    report = index_directory(str(root), db_path=db)

    assert set(documents(db)) == {"top.txt", "inner.txt"}
    assert report.links_skipped == 1 and report.outcome == "completed"


def test_a_junction_to_another_folder_is_not_followed(root, db, tmp_path, links):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("outside the chosen folder", encoding="utf-8")
    link = root / "linked"
    junction(link, outside)
    links.append(link)

    index_directory(str(root), db_path=db)

    assert "secret.txt" not in documents(db)


def test_symbolic_links_to_folders_and_files_are_not_followed(root, db, tmp_path, links):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "elsewhere.txt").write_text("elsewhere", encoding="utf-8")
    try:
        os.symlink(outside, root / "folder_link", target_is_directory=True)
        links.append(root / "folder_link")
        os.symlink(outside / "elsewhere.txt", root / "file_link.txt")
        links.append(root / "file_link.txt")
    except OSError:
        pytest.skip("creating symbolic links needs Developer Mode or administrator rights")

    report = index_directory(str(root), db_path=db)

    assert set(documents(db)) == {"top.txt", "inner.txt"}
    assert report.links_skipped == 2


def test_a_folder_seen_twice_is_walked_once(root, monkeypatch):
    # A second guard behind link detection: the same folder identity is never walked twice.
    monkeypatch.setattr(scanner, "_directory_identity", lambda path: (1, 1))
    skipped = []
    found = [f.filename for f in scan_directory(str(root), on_skip=lambda kind, path: skipped.append(kind))]
    assert found == ["top.txt"] and skipped == ["loop"]


def test_files_keep_their_path_under_the_chosen_folder(root, db):
    index_directory(str(root).lower(), db_path=db)  # scopes are stored lower-case (normcase)
    shown = documents(db)["inner.txt"]["display_path"]
    assert shown == str(root / "sub" / "inner.txt")  # the spelling on disk, not the key


# --- cloud-only placeholders -----------------------------------------------------------------------

@pytest.fixture
def cloud_file(root):
    path = root / "cloud.pdf"
    path.write_bytes(b"%PDF-1.4 placeholder")
    set_offline(path, True)
    yield path
    set_offline(path, False)


@pytest.fixture
def no_reads_of(monkeypatch):
    """Fail the test if anything opens the named file for reading."""
    names = set()
    real_open = builtins.open

    def guarded(file, mode="r", *args, **kwargs):
        if isinstance(file, (str, os.PathLike)) and os.path.basename(os.fspath(file)) in names:
            raise AssertionError(f"{os.fspath(file)} was opened ({mode})")
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded)
    monkeypatch.setattr(io, "open", guarded)
    return names


def test_a_cloud_only_file_is_recorded_without_being_opened(root, db, cloud_file, no_reads_of):
    assert is_cloud_only(str(cloud_file))
    no_reads_of.add("cloud.pdf")

    report = index_directory(str(root), db_path=db)

    row = documents(db)["cloud.pdf"]
    assert report.cloud_only == 1
    assert row["content_hash"] is None and row["processing_status"] == "unsupported"
    assert (row["content_state"], row["content_state_reason"]) == ("metadata_only", "cloud_only")
    assert row["size"] == cloud_file.stat().st_size  # findable by name, size and dates
    assert is_cloud_only(str(cloud_file))  # still a placeholder afterwards


def test_reading_paths_refuse_a_cloud_only_file(cloud_file):
    with pytest.raises(CloudOnlyFile):
        calculate_file_hash(str(cloud_file))

    def extractor_must_not_run(document_id, path):
        raise AssertionError("the extractor opened a cloud-only file")

    service = DocumentProcessingService(chunker=cast(Any, object()), embedder=cast(Any, object()),
                                        vector_store=cast(Any, object()),
                                        isolated_extractor=extractor_must_not_run)
    with pytest.raises(CloudOnlyFile):
        service.prepare({"id": 1, "path": str(cloud_file), "extension": ".pdf", "size": 1,
                         "created_at": 0.0, "modified_at": 0.0, "content_hash": None})


def test_a_cloud_only_file_is_indexed_once_it_is_local(root, db, cloud_file):
    index_directory(str(root), db_path=db)
    set_offline(cloud_file, False)  # the user opened it: OneDrive downloaded it

    index_directory(str(root), db_path=db)

    row = documents(db)["cloud.pdf"]
    assert row["content_hash"] is None  # hashed by processing (S5), now that it is local
    assert row["processing_status"] == "pending"


def test_an_indexed_file_freed_to_the_cloud_keeps_its_content_until_it_changes(root, db):
    path = root / "notes.txt"
    path.write_text("local first", encoding="utf-8")
    index_directory(str(root), db_path=db)
    before = documents(db)["notes.txt"]
    set_offline(path, True)  # "Free up space"
    try:
        index_directory(str(root), db_path=db)
        after = documents(db)["notes.txt"]
        assert after["content_hash"] == before["content_hash"]  # unchanged: nothing re-read
        assert after["file_id"] == before["file_id"]  # identity kept although the file was not opened

        os.utime(path, (1_700_000_000, 1_700_000_000))  # changed in the cloud
        index_directory(str(root), db_path=db)
        changed = documents(db)["notes.txt"]
        assert changed["content_hash"] is None and changed["content_state_reason"] == "cloud_only"
        assert changed["processing_status"] == "unsupported"
    finally:
        set_offline(path, False)


# --- batches and checkpoints -----------------------------------------------------------------------

@pytest.fixture
def many(tmp_path):
    folder = tmp_path / "many"
    for group in range(5):
        (folder / f"g{group}").mkdir(parents=True)
        for number in range(10):
            (folder / f"g{group}" / f"f{number}.txt").write_text(f"{group}-{number}", encoding="utf-8")
    return folder


def test_a_scan_commits_and_yields_between_batches(many, db):
    seen_by_readers = []

    def checkpoint(stage):
        # Another connection reads the committed rows and writes, while the scan waits here.
        connection = get_connection(db)
        try:
            seen_by_readers.append(connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
            connection.execute("INSERT INTO meta (key, value) VALUES ('probe', ?) "
                               "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(len(seen_by_readers)),))
            connection.commit()
        finally:
            connection.close()
        return True

    report = index_directory(str(many), db_path=db, checkpoint=checkpoint, batch_entries=10)

    assert report.outcome == "completed" and report.new == 50
    assert len(seen_by_readers) >= 4
    assert seen_by_readers == sorted(seen_by_readers) and seen_by_readers[0] >= 10  # rows appear batch by batch


def test_stopping_a_scan_keeps_committed_batches_and_deletes_nothing(many, db):
    index_directory(str(many), db_path=db)
    (many / "g4" / "f9.txt").unlink()  # a real deletion the stopped scan must not act on

    report = index_directory(str(many), db_path=db, checkpoint=lambda stage: False, batch_entries=10)

    assert report.outcome == "stopped" and report.deleted == 0
    assert "f9.txt" in {name for name in documents(db)}  # confirmed only by a complete scan
    connection = get_connection(db)
    try:
        outcome = connection.execute("SELECT status, outcome FROM scan_sessions ORDER BY id DESC").fetchone()
    finally:
        connection.close()
    assert tuple(outcome) == ("failed", "stopped")


def test_a_folder_removed_while_its_scan_waits_gets_no_further_rows(many, db):
    def remove_scope(stage):
        connection = get_connection(db)
        try:
            connection.execute("UPDATE scan_scopes SET enabled = 0")
            connection.commit()
        finally:
            connection.close()
        return True

    report = index_directory(str(many), db_path=db, checkpoint=remove_scope, batch_entries=10)

    assert report.outcome == "stopped"
    assert len(documents(db)) == 10  # the first batch only
