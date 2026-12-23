# pyrefly: ignore-errors
"""What a window that is indexing may still write about a file after ANOTHER window saved a rule leaving it out:
nothing. Two real processes: A runs an indexing cycle and is held at a stage; B saves the rule; A goes on.

- never live: no search, list or later start can show the file;
- never written: no LanceDB append holding the file's rows ends after the rule is saved, not even rows that would be
  rejected and deleted straight away;
- gone: after the next cycle nothing of it is left in the database or the index."""
import json
import os
import sqlite3
import subprocess
import sys
import time

import pytest

from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.folders import add_folder
from syami.application.index_registry import active_store, ensure_registry
from syami.infrastructure.database.db import get_connection
from tests.integration.test_visual_search import FakeEncoder
from tests.process_harness import CHILD, ROOT, SyamiChild
from tests.search_env import BagOfWordsEmbedder


def query(db, sql, *params):
    connection = sqlite3.connect(db, timeout=20)
    try:
        return connection.execute(sql, params).fetchall()
    finally:
        connection.close()


class Race:
    def __init__(self, tmp_path):
        self.run, self.home, self.files = tmp_path / "run", tmp_path / "home", tmp_path / "files"
        self.db = self.home / "syami.db"
        self.children = []
        self.private = self.files / "A_Private"  # found, claimed and read before the others
        self.private.mkdir(parents=True)
        (self.files / "Open").mkdir()
        (self.files / "Open" / "first.txt").write_text("open kalman notes")
        self.home.mkdir()
        ensure_registry(self.db)
        add_folder(self.db, str(self.files))
        self.cycle("before")  # the very first file is published alone: the race must meet an ordinary batch
        for n in range(3):
            (self.private / f"private{n}.txt").write_text(f"private kalman notes number {n}")
            (self.files / "Open" / f"open{n}.txt").write_text(f"open kalman notes number {n}")

    def child(self, name, **kwargs):
        self.children.append(SyamiChild(self.run, self.home, name, **kwargs))
        return self.children[-1]

    def cycle(self, name="cycle", *args):
        """A whole cycle with nobody interfering: in this process, unless it needs a child's option."""
        if not args:
            DocumentProcessingScheduler(embedder=BagOfWordsEmbedder(), db_path=self.db).run_cycle(lambda stage: True)
            return
        result = self.child(name).start("cycle", *args).wait()
        assert result.returncode == 0, result.output[-2000:]

    def exclude(self, path=None):
        """Window B: a process of its own. Returns when the rule was committed."""
        return exclude(self.home, path or self.private)

    def ids(self):
        return {i for i, path in query(self.db, "SELECT id, path FROM documents") if "private" in os.path.basename(path)}

    def live(self):
        return [path for path, in query(self.db, "SELECT path FROM documents WHERE deleted_at IS NULL")
                if "private" in os.path.basename(path)]

    def gone(self, private):
        """After the next cycle: no row, no vector, and the other files complete."""
        self.cycle("next")
        assert not self.ids() and not private & set(active_store(self.db).version_summary())
        states = query(self.db, "SELECT DISTINCT processing_status FROM documents WHERE extension = '.txt'")
        assert states == [("completed",)]


def exclude(home, path):
    environment = {**SyamiChild(home, home, "b").environment()}
    done = subprocess.run([sys.executable, str(CHILD), str(home), "exclude", str(path)], cwd=str(ROOT), env=environment,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0 and '"ExclusionsOutcome"' in done.stdout, done.stdout[-1500:] + done.stderr[-1500:]
    return next(json.loads(line)["t"] for line in done.stdout.splitlines() if '"saved"' in line)


@pytest.fixture
def race(tmp_path):
    race = Race(tmp_path)
    yield race
    for child in race.children:  # a failed test leaves its window held
        if child.process is not None and child.process.poll() is None:
            child.kill()


def finish_race(race, stage, *args, **options):
    """A is held at `stage`, B saves the rule, A finishes. Then the promises above."""
    a = race.child("a", stop_at=[stage], **options).start("cycle", *args)
    a.wait_reached(stage)
    private = race.ids()
    assert private and race.live()
    if stage in ("chunks_appended", "filenames_appended", "written", "admitted"):
        assert [e for e in a.events("append") if private & set(e["ids"])]  # the held step is the private files' own
    saved = race.exclude()
    assert not race.live()  # hidden before the command returns, whatever A is doing
    a.release(stage)
    result = a.wait()
    assert result.returncode == 0, result.output[-2000:]
    late = [e for e in a.events("append") if e["done"] > saved and private & set(e["ids"])]
    assert not late, f"written after the rule was saved: {late}"
    assert not race.live()
    race.gone(private)


@pytest.mark.parametrize("stage", ["claimed", "extracting", "after_rehash", "prepared", "journal_committed",
                                   "chunks_appended", "written", "admitted"])
def test_reading_files_in_batches(race, stage):
    finish_race(race, stage)


@pytest.mark.parametrize("stage", ["after_rehash", "prepared", "written"])
def test_reading_files_one_at_a_time(race, stage):
    finish_race(race, stage, extra_env={"SYAMI_INDEXING_PUBLISHER": "single"})


def test_a_rule_asked_for_during_an_index_write_is_saved_after_it(race):
    """The write in progress is finished first; the command returns only then, and nothing follows it."""
    race.exclude("*.nothing")  # the window's first start also writes (it sets up the workspace)
    a = race.child("a", stop_at=["chunks_appended"], extra_env={"SYAMI_INDEXING_PUBLISHER": "single"}).start("cycle")
    a.wait_reached("chunks_appended")  # between the two appends of one file
    private = race.ids()
    b = race.child("b").start("exclude", str(race.private))
    b.wait_event("asking")
    time.sleep(1.0)
    assert not b.events("saved") and race.live()
    a.release("chunks_appended")
    assert b.wait().returncode == 0
    saved = b.events("saved")[0]["t"]
    assert a.wait().returncode == 0
    appends = [e for e in a.events("append") if private & set(e["ids"])]
    assert appends and all(e["done"] <= saved for e in appends)
    assert not race.live()
    race.gone(private)


@pytest.mark.parametrize("publisher,stage", [("batched", "journal_committed"), ("batched", "before_switch"),
                                             ("single", "after_rehash")])
def test_rebuilding_the_index(race, publisher, stage):
    race.cycle("first")
    connection = get_connection(race.db)
    connection.execute("UPDATE vector_indexes SET model_id = 'an-earlier-model' WHERE state = 'active'")
    connection.commit()
    connection.close()
    skip = 1 if (publisher, stage) == ("single", "after_rehash") else 0  # past Open\\first.txt, built first
    finish_race(race, stage, skip=skip, extra_env={"SYAMI_INDEXING_PUBLISHER": publisher})


@pytest.mark.parametrize("identity", [[], ["no-file-id"]])
@pytest.mark.parametrize("what", ["file", "pattern"])
def test_a_scan_that_already_found_the_file(race, identity, what):
    """Found before the rule was saved, recorded after it: on a drive without file identities new files wait for the
    end of the walk."""
    race.cycle("first", *identity)
    (race.files / "a_private.txt").write_text("private kalman notes")
    for n in range(700):  # more than one commit
        (race.files / f"b{n:03}.bin").write_text("")
    a = race.child("a", stop_at=["scan_committed"]).start("cycle", *identity)
    a.wait_reached("scan_committed")
    saved = race.exclude(race.files / "a_private.txt" if what == "file" else "a_private*")
    a.release("scan_committed")
    result = a.wait()
    assert result.returncode == 0, result.output[-2000:]
    found = [path for path in race.live() if path.endswith("a_private.txt")]
    assert not found, "live again after the rule was saved"
    ids = {i for i, path in query(race.db, "SELECT id, path FROM documents") if path.endswith("a_private.txt")}
    assert not [e for e in a.events("append") if e["done"] > saved and ids & set(e["ids"])]


# --- the paths without a pause point: A is this process, B is another one, called from inside A's step ---------------

@pytest.fixture
def appended(monkeypatch):
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    written, append = [], LanceDBVectorStore._append

    def recording(self, table, rows, *args, **kwargs):
        written.append((table, set(rows.column("document_id").to_pylist())))
        return append(self, table, rows, *args, **kwargs)
    monkeypatch.setattr(LanceDBVectorStore, "_append", recording)
    return written


class ExcludingEmbedder(BagOfWordsEmbedder):
    """Another process saves the rule while the first file name is embedded."""

    def __init__(self, race):
        super().__init__()
        self.race, self.saved = race, False

    def embed_text(self, text):
        if not self.saved:
            self.saved = True
            self.race.exclude()
        return super().embed_text(text)


def test_name_rows_of_files_that_are_not_read(race, appended):
    from syami.application.documents.names import publish_name_rows
    from syami.application.indexing import index_directory

    race.cycle("first")
    appended.clear()
    (race.private / "private.xyz").write_text("x")
    (race.files / "Open" / "open.xyz").write_text("x")
    index_directory(str(race.files), db_path=race.db)
    private = race.ids()
    assert publish_name_rows(race.db, active_store(race.db), ExcludingEmbedder(race)) == 1
    assert appended and not [ids for _, ids in appended if ids & private]
    assert not race.live()
    race.gone(private)


def test_the_name_row_of_a_renamed_file(race, appended):
    from syami.application.indexing import index_directory
    from syami.application.reconciliation import reconcile

    race.cycle("first")
    appended.clear()
    (race.private / "private0.txt").rename(race.private / "private_renamed.txt")
    index_directory(str(race.files), db_path=race.db)
    private = race.ids()
    embedder = ExcludingEmbedder(race)
    reconcile(race.db, active_store(race.db), embedder)
    assert embedder.saved and not [ids for _, ids in appended if ids & private]
    assert not race.live()
    race.gone(private)


@pytest.mark.parametrize("path", ["scan", "reconcile"])
def test_the_copied_details_of_moved_files(race, monkeypatch, path):
    """Size, dates and type copied to the index rows: not after the rule is saved, for the files still to come."""
    from syami.application.indexing import index_directory
    from syami.application.reconciliation import reconcile
    from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore

    race.cycle("first")
    for n in range(3):
        (race.private / f"private{n}.txt").rename(race.private / f"private_renamed{n}.txt")
    if path == "reconcile":
        index_directory(str(race.files), db_path=race.db)  # without the index: the copies stay due
    private, updated, update = race.ids(), [], LanceDBVectorStore.update_document_metadata

    def updating(self, document_id, *args):
        updated.append(document_id)
        return update(self, document_id, *args)
    monkeypatch.setattr(LanceDBVectorStore, "update_document_metadata", updating)
    store = active_store(race.db)
    if path == "reconcile":
        reconcile(race.db, store, ExcludingEmbedder(race))  # saved while the first file's new name is embedded
        assert len([i for i in updated if i in private]) == 1
    else:
        from syami.application import indexing

        sync = indexing._sync_vector_store
        monkeypatch.setattr(indexing, "_sync_vector_store", lambda *args: (race.exclude(), sync(*args))[1])
        index_directory(str(race.files), db_path=race.db, vector_store=store)
        assert not [i for i in updated if i in private]
    assert not race.live()
    race.gone(private)


@pytest.mark.parametrize("reused", [False, True])
def test_a_picture_being_encoded(race, reused):
    """`reused`: meanwhile the clean-up finished and the row's id now names another file."""
    from syami.application.images import encode_pending
    from syami.application.indexing import index_directory

    (race.private / "private.jpg").write_bytes(b"jpeg")
    index_directory(str(race.files), db_path=race.db)
    (number,), = query(race.db, "SELECT id FROM documents WHERE filename = 'private.jpg'")

    class Encoder(FakeEncoder):
        def encode_images(self, paths, wanted=lambda path: True):
            out = super().encode_images(paths, wanted)
            if any("private" in path for path in paths):
                race.exclude()
                if reused:
                    connection = get_connection(race.db)
                    connection.execute("DELETE FROM documents WHERE id = ?", (number,))
                    connection.execute("INSERT INTO documents (id, path, filename, extension, size, created_at, modified_at, "
                                       "processing_status) "
                                       "VALUES (?, 'c:\\open\\other.jpg', 'other.jpg', '.jpg', 1, 1, 1, 'unsupported')", (number,))
                    connection.commit()
                    connection.close()
            return out
    encode_pending(race.db, Encoder(), max_batches=1)
    assert query(race.db, "SELECT * FROM image_vectors") == []


# --- a duplicate search or clean-up already running: nothing is written, but files are read and listed --------------

@pytest.mark.parametrize("rule", ["", "-w "])
@pytest.mark.parametrize("text", ["find duplicates", "clean up"])
def test_a_duplicate_search_that_is_already_running(race, text, rule):
    """A's search is held while it reads a file; B saves the rule and does not wait for A. A then opens no file the
    rule leaves out and shows none, also not those it had read before."""
    long_ago = 1_400_000_000  # the oldest copy is kept, and "clean up" lists old files
    for size, names in ((400, ("A_Private/private_kept", "Open/open_one", "Open/open_two")),
                        (300, ("A_Private/private_pair1", "A_Private/private_pair2")),
                        (200, ("Open/hold1", "Open/hold2")),
                        (150, ("A_Private/private_late1", "A_Private/private_late2"))):
        for name in names:  # the largest are read first
            (race.files / f"{name}.txt").write_text("x" * size)
            if "private" in name:
                os.utime(race.files / f"{name}.txt", (long_ago, long_ago))
    release = race.run / "go"
    a = race.child("a").start("request", text, "hold", str(release))
    a.wait_event("read", where=lambda event: event["file"].startswith("hold"))
    before = {e["file"] for e in a.events("read")}
    assert {"private_kept.txt", "private_pair1.txt"} <= before and "private_late1.txt" not in before
    saved = exclude(race.home, f"{rule}{race.private}")
    release.write_text("go")
    result = a.wait()
    assert result.returncode == 0, result.output[-2000:]
    assert not [e["file"] for e in a.events("read") if e["t"] > saved and "private" in e["file"]]
    shown, listed = result.result["result"]["shown"], result.result["result"]["listed"]
    assert "private" not in shown.lower() and not [name for name in listed if "private" in name]
    assert {"open_two.txt", "hold2.txt"} <= set(listed) and "open_one.txt" not in listed  # the oldest one left is kept
