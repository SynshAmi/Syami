"""S4: reversible absence and identity-based moves across folders (absence.py; SYAMI_INDEXING_PLAN_REVIEW.md §2.3–2.5).

Real scans, processing, SQLite and LanceDB. Two scanned folders (A and B) are separate scopes on one volume.
"""
import os
import shutil
import time

import pytest

from syami.application import absence
from syami.application.consistency import find_inconsistencies
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.application.reconciliation import reconcile
from syami.infrastructure.database.db import get_connection
from tests.search_env import BagOfWordsEmbedder


class Env:
    def __init__(self, tmp_path):
        self.base = tmp_path / "files"
        self.a, self.b = self.base / "A", self.base / "B"
        self.a.mkdir(parents=True)
        self.b.mkdir(parents=True)
        self.db = tmp_path / "data" / "syami.db"
        ensure_registry(self.db)

    def scan(self, folder, **options):
        return index_directory(str(folder), db_path=self.db, vector_store=active_store(self.db), **options)

    def process(self):
        embedder = BagOfWordsEmbedder()
        service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                            embedder=embedder, db_path=self.db)  # type: ignore[arg-type]
        return DocumentProcessingWorker(processing_service=service, db_path=self.db, publisher="single").run(10)

    def sql(self, statement, parameters=()):
        connection = get_connection(self.db)
        try:
            rows = [dict(r) for r in connection.execute(statement, parameters)]
            connection.commit()
            return rows
        finally:
            connection.close()

    def doc(self, document_id):
        return self.sql("SELECT * FROM documents WHERE id = ?", (document_id,))[0]

    def by_name(self, name):
        return self.sql("SELECT * FROM documents WHERE filename = ? ORDER BY id", (name,))

    def holds(self):
        return {r["document_id"] for r in self.sql("SELECT document_id FROM absence_holds")}

    def chunk_hits(self, word):
        return {int(r["document_id"]) for r in active_store(self.db).search_chunks_lexical(word)}

    def end_holds(self, extra=1.0):
        connection = get_connection(self.db)
        try:
            count = absence.finalize_due(connection, now=time.time() + absence.HOLD_MIN_SECONDS + extra)
            connection.commit()
            return count
        finally:
            connection.close()


@pytest.fixture
def env(tmp_path):
    env = Env(tmp_path)
    (env.a / "report.txt").write_text("quarterly report harbourword about the lattice budget", encoding="utf-8")
    (env.b / "other.txt").write_text("unrelated notes violetword", encoding="utf-8")
    env.scan(env.a)
    env.scan(env.b)
    env.process()
    return env


def _visible(env, document_id):
    from syami.application.search.admission import admit_chunks

    store = active_store(env.db)
    connection = get_connection(env.db)
    try:
        rows = store.search_chunks_lexical("harbourword")
        return document_id in {r["document_id"] for r in admit_chunks(rows, connection, (), False).rows}
    finally:
        connection.close()


def test_a_move_into_another_folder_keeps_the_document_and_its_search_data(env):
    report = env.by_name("report.txt")[0]
    os.rename(env.a / "report.txt", env.b / "report.txt")  # same volume: same file identity

    scan_a = env.scan(env.a)
    assert scan_a.held == 1 and scan_a.deleted == 0
    held = env.doc(report["id"])
    assert held["deleted_at"] is not None and env.holds() == {report["id"]}
    assert not _visible(env, report["id"])  # hidden at once
    assert report["id"] in env.chunk_hits("harbourword")  # but its search data is kept

    scan_b = env.scan(env.b)
    assert scan_b.moved == 1 and scan_b.new == 0
    moved = env.doc(report["id"])
    assert moved["deleted_at"] is None and moved["path"].endswith(os.path.join("b", "report.txt"))
    assert moved["processing_status"] == "completed"  # not read again
    assert moved["indexed_chunk_version"] == report["indexed_chunk_version"]  # the same search data
    assert env.holds() == set() and _visible(env, report["id"])
    assert env.process()["completed"] == 0
    reconcile(db_path=env.db, vector_store=active_store(env.db), embedder=BagOfWordsEmbedder())
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_the_move_seen_from_the_destination_first_also_keeps_the_document(env):
    report = env.by_name("report.txt")[0]
    os.rename(env.a / "report.txt", env.b / "report.txt")
    scan_b = env.scan(env.b)  # B first: the live document's old path is confirmed absent: moved at once (S6)
    assert scan_b.moved == 1 and scan_b.new == 0
    moved = env.doc(report["id"])
    assert moved["deleted_at"] is None and moved["path"].endswith(os.path.join("b", "report.txt"))
    assert moved["indexed_chunk_version"] == report["indexed_chunk_version"] and _visible(env, report["id"])
    scan_a = env.scan(env.a)
    assert scan_a.held == 0 and scan_a.deleted == 0 and env.holds() == set()
    assert len(env.by_name("report.txt")) == 1 and env.process()["completed"] == 0


def test_a_moved_file_with_changed_content_keeps_its_identity_and_is_read_again(env):
    report = env.by_name("report.txt")[0]
    os.rename(env.a / "report.txt", env.b / "report.txt")
    with open(env.b / "report.txt", "a", encoding="utf-8") as f:  # edited in place: same file identity
        f.write(" plus a new paragraph")
    env.scan(env.a)
    env.scan(env.b)
    moved = env.doc(report["id"])
    assert moved["deleted_at"] is None and moved["processing_status"] == "pending"
    assert moved["content_hash"] != report["content_hash"]


def test_a_copy_never_takes_the_original_identity(env):
    report = env.by_name("report.txt")[0]
    shutil.copy2(env.a / "report.txt", env.b / "report.txt")  # a new file identity
    (env.a / "report.txt").unlink()
    env.scan(env.a)
    env.scan(env.b)
    assert env.holds() == {report["id"]}  # the original stays held
    copies = [d for d in env.by_name("report.txt") if d["deleted_at"] is None]
    assert len(copies) == 1 and copies[0]["id"] != report["id"]  # the copy is its own document


def test_a_second_hard_link_is_never_merged_with_a_live_path(env):
    report = env.by_name("report.txt")[0]
    os.link(env.a / "report.txt", env.b / "linked.txt")  # two live paths, one file identity
    env.scan(env.b)
    live = env.sql("SELECT id, path FROM documents WHERE deleted_at IS NULL AND filename IN ('report.txt', 'linked.txt')")
    assert len(live) == 2 and env.doc(report["id"])["deleted_at"] is None


def test_an_ambiguous_identity_moves_nothing(env):
    report = env.by_name("report.txt")[0]
    other = env.by_name("other.txt")[0]
    (env.a / "report.txt").unlink()
    (env.b / "other.txt").unlink()
    env.scan(env.a)
    env.scan(env.b)
    assert env.holds() == {report["id"], other["id"]}
    shared = report["file_id"]
    env.sql("UPDATE absence_holds SET file_id = ?", (shared,))  # two held documents claim one identity
    (env.b / "new.txt").write_text("fresh", encoding="utf-8")
    connection = get_connection(env.db)
    try:
        assert absence.held_match(connection, shared, lambda path: "absent") is None
    finally:
        connection.close()


def test_a_held_document_whose_old_path_is_back_is_not_moved(env):
    report = env.by_name("report.txt")[0]
    (env.a / "report.txt").unlink()
    env.scan(env.a)
    (env.a / "report.txt").write_text("quarterly report harbourword about the lattice budget", encoding="utf-8")
    connection = get_connection(env.db)
    try:  # the old path exists again: no move can be inferred from absence
        from syami.application.indexing import _presence

        assert absence.held_match(connection, report["file_id"], _presence) is None
    finally:
        connection.close()
    env.scan(env.a)  # the scan restores it in place; processing checks the bytes (S5) ...
    back = env.doc(report["id"])
    assert back["deleted_at"] is None and back["content_hash"] is None and env.holds() == set()
    env.process()  # ... and, the same bytes, keeps the kept search data without reading it again
    back = env.doc(report["id"])
    assert back["processing_status"] == "completed" and back["content_hash"] == report["content_hash"]
    assert back["indexed_chunk_version"] == report["indexed_chunk_version"] and _visible(env, report["id"])


def test_holds_survive_a_restart(env, tmp_path):
    report = env.by_name("report.txt")[0]
    os.rename(env.a / "report.txt", env.b / "report.txt")
    env.scan(env.a)
    restarted = Env.__new__(Env)  # a new process: only what SQLite and the folders hold
    restarted.base, restarted.a, restarted.b, restarted.db = env.base, env.a, env.b, env.db
    assert restarted.holds() == {report["id"]}
    restarted.scan(env.b)
    assert restarted.doc(report["id"])["deleted_at"] is None


def test_a_hold_ends_only_after_every_folder_on_the_volume_was_checked_again_and_time_passed(env):
    report = env.by_name("report.txt")[0]
    (env.a / "report.txt").unlink()
    env.scan(env.a)
    assert env.end_holds(extra=-3600) == 0  # too early, even though nothing else ran
    assert env.end_holds() == 0  # old enough, but folder B was not scanned since the absence
    env.scan(env.b)
    assert env.end_holds() == 0  # folder A's absence scan started before... A must be scanned again too
    env.scan(env.a)
    assert env.end_holds() == 1 and env.holds() == set()
    reconcile(db_path=env.db, vector_store=active_store(env.db), embedder=BagOfWordsEmbedder())
    assert report["id"] not in env.chunk_hits("harbourword")
    assert env.sql("SELECT id FROM documents WHERE id = ?", (report["id"],)) == []


def _gone_and_rechecked_except_b(env):
    report = env.by_name("report.txt")[0]
    (env.a / "report.txt").unlink()
    env.scan(env.a)
    env.scan(env.a)  # folder A fully checked again after the absence; only B decides now
    return report


def test_a_folder_scan_that_could_not_read_a_subfolder_does_not_end_a_hold(env, monkeypatch):
    from syami.infrastructure.filesystem import scanner

    report = _gone_and_rechecked_except_b(env)
    (env.b / "locked").mkdir()
    real_scandir = os.scandir

    def scandir(path):
        if os.path.basename(str(path)) == "locked":
            raise PermissionError("access denied")
        return real_scandir(path)

    monkeypatch.setattr(scanner.os, "scandir", scandir)
    result = env.scan(env.b)
    assert result.status == "completed" and result.outcome == "unreadable"
    assert env.end_holds() == 0 and env.holds() == {report["id"]}  # the file may have moved into "locked"
    reconcile(db_path=env.db, vector_store=active_store(env.db), embedder=BagOfWordsEmbedder())
    assert report["id"] in env.chunk_hits("harbourword")
    monkeypatch.setattr(scanner.os, "scandir", real_scandir)
    env.scan(env.b)  # readable again: a genuine round
    assert env.end_holds() == 1


def test_an_unreachable_folder_does_not_end_a_hold(env):
    report = _gone_and_rechecked_except_b(env)
    away = env.base / "B-away"
    os.rename(env.b, away)  # a disconnected or inaccessible folder
    with pytest.raises(OSError):
        env.scan(env.b)
    assert env.sql("SELECT status FROM scan_sessions ORDER BY id DESC LIMIT 1")[0]["status"] == "failed"
    assert env.end_holds() == 0 and env.holds() == {report["id"]}
    os.rename(away, env.b)
    env.scan(env.b)
    assert env.end_holds() == 1


def test_a_stopped_folder_scan_does_not_end_a_hold(env):
    report = _gone_and_rechecked_except_b(env)
    for number in range(30):
        (env.b / f"filler{number}.txt").write_text(f"filler {number}", encoding="utf-8")
    assert env.scan(env.b, checkpoint=lambda stage: False, batch_entries=5).outcome == "stopped"
    assert env.end_holds() == 0 and env.holds() == {report["id"]}


def test_the_reconciler_never_deletes_held_search_data(env):
    report = env.by_name("report.txt")[0]
    (env.a / "report.txt").unlink()
    env.scan(env.a)
    reconcile(db_path=env.db, vector_store=active_store(env.db), embedder=BagOfWordsEmbedder())
    assert report["id"] in env.chunk_hits("harbourword") and env.holds() == {report["id"]}
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_an_interrupted_scan_holds_nothing(env):
    (env.a / "report.txt").unlink()
    for number in range(30):
        (env.a / f"filler{number}.txt").write_text(f"filler {number}", encoding="utf-8")
    report = env.scan(env.a, checkpoint=lambda stage: False, batch_entries=5)
    assert report.outcome == "stopped" and report.held == 0 and env.holds() == set()


def test_an_exclusion_removes_at_once_without_a_hold(env):
    report = env.by_name("report.txt")[0]
    env.sql("INSERT INTO user_exclusions (pattern, match_type, created_at) VALUES (?, 'file', ?)",
            (str(env.a / "report.txt"), time.time()))
    env.scan(env.a)
    assert env.holds() == set()
    assert env.sql("SELECT id FROM documents WHERE id = ?", (report["id"],)) == []  # finished: deliberate


def test_removing_the_folder_ends_its_holds(env):
    from syami.application.folders import list_folders, purge_removed_folders, remove_folder

    report = env.by_name("report.txt")[0]
    (env.a / "report.txt").unlink()
    env.scan(env.a)
    assert env.holds() == {report["id"]}
    folder = next(f for f in list_folders(env.db) if f.path.lower().endswith(os.sep + "a"))
    remove_folder(env.db, folder.path, vector_store=active_store(env.db))
    purge_removed_folders(env.db)
    assert env.holds() == set()
    assert env.sql("SELECT id FROM documents WHERE id = ?", (report["id"],)) == []


def test_status_says_how_many_missing_files_are_kept(env):
    from syami.application.status import index_status

    (env.a / "report.txt").unlink()
    env.scan(env.a)
    status = index_status(env.db)
    assert status.held == 1 and status.awaiting_cleanup == 0 and status.files == 1
