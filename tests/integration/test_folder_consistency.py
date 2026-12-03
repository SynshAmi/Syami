"""Folder removal against a running background cycle, and how folders are displayed (M2 checkpoint review).

Race fixed: the scheduler read the enabled folders once per cycle. A folder removed while the cycle
waited at a checkpoint (the lane's exclusive section) was then still scanned, and `index_directory`
re-created its scope: the removed folder came back. The scheduler now re-checks before each scan."""
import os

from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.folders import add_folder, folder_key, list_folders, remove_folder, true_case
from syami.application.index_registry import active_store, ensure_registry
from syami.infrastructure.database.db import get_connection
from tests.search_env import BagOfWordsEmbedder


def make_folder(base, name, files):
    folder = base / name
    folder.mkdir(parents=True)
    for filename, text in files.items():
        (folder / filename).write_text(text, encoding="utf-8")
    return folder


def rows(db, sql, *args):
    connection = get_connection(db)
    try:
        return connection.execute(sql, args).fetchall()
    finally:
        connection.close()


def test_a_folder_removed_while_a_cycle_waits_is_not_scanned_back(tmp_path, syami_home):
    db = syami_home / "syami.db"
    first = make_folder(tmp_path, "First", {"a.txt": "alpha notes"})
    second = make_folder(tmp_path, "Second", {"b.txt": "beta notes", "c.txt": "gamma notes"})
    ensure_registry(db)
    add_folder(db, str(first))
    add_folder(db, str(second))
    embedder = BagOfWordsEmbedder()
    scheduler = DocumentProcessingScheduler(db_path=db, embedder=embedder)
    scheduler.run_cycle()  # both folders indexed
    assert len(rows(db, "SELECT id FROM documents")) == 3

    scans = []

    def checkpoint(stage):
        if stage == "scan":
            scans.append(stage)
            if len(scans) == 2:  # the cycle waits before the second folder: the user removes it now
                remove_folder(db, str(second), active_store(db))
        return True

    scheduler.run_cycle(checkpoint)
    assert [r["path"] for r in rows(db, "SELECT path FROM scan_scopes")] == [folder_key(str(first))]
    assert [os.path.basename(r["path"]) for r in rows(db, "SELECT path FROM documents")] == ["a.txt"]
    store = active_store(db)
    assert store is not None and len(store.list_document_ids()) == 1
    assert second.joinpath("b.txt").exists()


def test_new_folders_are_stored_with_their_spelling_on_disk(tmp_path, syami_home):
    db = syami_home / "syami.db"
    folder = make_folder(tmp_path, "Mixed Case Notes", {"a.txt": "x"})
    added = add_folder(db, str(folder).lower())  # typed in lower case
    assert added.path == str(folder) and added.key == folder_key(str(folder))
    assert rows(db, "SELECT display_path FROM scan_scopes")[0]["display_path"] == str(folder)


def test_folders_scanned_before_m2_recover_their_spelling(tmp_path, syami_home):
    db = syami_home / "syami.db"
    folder = make_folder(tmp_path, "Old Folder", {"a.txt": "x"})
    from syami.application.indexing import index_directory

    index_directory(str(folder), db_path=db)
    connection = get_connection(db)
    try:  # as a pre-M2 scan left it: only the normalised key
        connection.execute("UPDATE scan_scopes SET display_path = NULL")
        connection.commit()
    finally:
        connection.close()
    assert list_folders(db)[0].path == str(folder)  # from the disk while the folder exists

    renamed = folder.with_name("Old Folder Moved")
    folder.rename(renamed)  # unreachable now (as an unplugged drive): taken from a file's recorded path
    assert list_folders(db)[0].path == str(folder)


def test_a_junction_is_shown_as_added_not_as_its_target(tmp_path):
    target = make_folder(tmp_path, "Target", {})
    link = tmp_path / "Link"
    if os.system(f'mklink /J "{link}" "{target}" >NUL 2>&1') != 0:
        return  # junctions unavailable here; nothing to check
    try:
        assert true_case(str(link).lower()).lower() == str(link).lower()
        assert "Target" not in true_case(str(link))
    finally:
        os.rmdir(link)
