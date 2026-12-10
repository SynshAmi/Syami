"""G1.3: schema 11 and attempt-guarded publication (GROUP_1_REVISED_IMPLEMENTATION_PLAN.md §7).

Every test runs the real scan, worker, processing service, reconciler and rebuild against real SQLite and
LanceDB (registry stores, so the active-index guard is exercised). Races are made deterministic in one process
by running the competing step at a named boundary (`test_barrier.barrier` replaced by a hook) or by forcing a
second claim; the real two-process harness is not needed for these, since only the owner process writes.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import sqlite3
import time

import numpy as np
import pytest

from syami.application import index_rebuild, index_registry
from syami.application.consistency import find_inconsistencies
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import AttemptRejected, DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_rebuild import SwitchRefused, build_step, maintain_indexes, start_rebuild, switch_to_build
from syami.application.index_registry import active_store, ensure_registry, index_in_state
from syami.application.indexing import index_directory
from syami.application import reconciliation
from syami.application.reconciliation import ReconcileReport, reconcile
from syami.application.search.admission import admit_chunks
from syami.infrastructure.database import migrations
from syami.infrastructure.database.db import backup_path, get_connection, init_db
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.runtime.owner_lock import MigrationBackupRefused

MODEL = "all-MiniLM-L6-v2"


class FakeEmbedder:
    def __init__(self, model_id=MODEL, on_embed=None):
        self.model_id = model_id
        self.on_embed = on_embed

    def count_tokens(self, text):
        return len(text.split())

    def embed_text(self, text):
        if self.on_embed is not None:
            hook, self.on_embed = self.on_embed, None
            hook()
        seed = int(hashlib.sha256(f"{self.model_id}:{text}".encode()).hexdigest()[:8], 16)
        v = np.random.default_rng(seed).standard_normal(384).astype("float32")
        return (v / np.linalg.norm(v)).tolist()

    def embed_chunks(self, texts):
        return [self.embed_text(t) for t in texts]


@dataclass
class Env:
    root: Path
    db: Path

    def store(self):
        store = active_store(self.db)
        assert store is not None
        return store

    def service(self, model=MODEL):
        embedder = FakeEmbedder(model)
        return DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                         embedder=embedder, db_path=self.db)  # type: ignore[arg-type]

    def worker(self, model=MODEL):
        return DocumentProcessingWorker(processing_service=self.service(model), db_path=self.db)

    def scan(self):
        index_directory(str(self.root), db_path=self.db, vector_store=self.store())

    def process(self):
        return self.worker().run(batch_size=10)

    def write(self, name, text):
        (self.root / name).write_text(text, encoding="utf-8")

    def doc(self, name):
        connection = get_connection(self.db)
        try:
            row = connection.execute("SELECT * FROM documents WHERE filename = ?", (name,)).fetchone()
            return dict(row) if row else None
        finally:
            connection.close()

    def admitted(self, token):
        connection = get_connection(self.db)
        try:
            return admit_chunks(self.store().search_chunks_lexical(token, limit=50), connection).rows
        finally:
            connection.close()

    def stored_versions(self, document_id):
        entry = self.store().version_summary().get(document_id, {"chunks": {}, "filenames": {}})
        return set(entry["chunks"]), set(entry["filenames"])


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    environment = Env(root, tmp_path / "syami.db")
    environment.write("notes.txt", "kalman filters estimate hidden state\nalphaword is here")
    environment.write("other.txt", "raft consensus elects a leader\nbetaword is here")
    ensure_registry(environment.db)
    environment.scan()
    environment.process()
    assert environment.admitted("alphaword") and environment.admitted("betaword")
    return environment


def at_barrier(monkeypatch, name, action):
    """Run `action` once, when the code reaches barrier `name` (in this process, deterministically)."""
    state = {"done": False}

    def hook(reached):
        if reached == name and not state["done"]:
            state["done"] = True
            action()

    monkeypatch.setattr(test_barrier, "barrier", hook)
    return state


def stranded(db) -> list[int]:
    """The acceptance query: completed and content-indexed, but indexed from other content than the file's."""
    connection = get_connection(db)
    try:
        return [row[0] for row in connection.execute(
            "SELECT id FROM documents WHERE processing_status = 'completed' AND content_hash IS NOT "
            "indexed_content_hash AND content_state = 'content_indexed'")]
    finally:
        connection.close()


# --- T1.3-a --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("boundary", [test_barrier.AFTER_REHASH, test_barrier.PREPARED, test_barrier.WRITTEN])
def test_a_scan_during_the_attempt_wins_and_the_file_is_processed_next(env, monkeypatch, boundary):
    env.write("notes.txt", "kalman filters estimate hidden state\ngammaword first edit")
    env.scan()

    def edit_and_scan():
        env.write("notes.txt", "kalman filters estimate hidden state\ndeltaword second edit")
        env.scan()

    hit = at_barrier(monkeypatch, boundary, edit_and_scan)
    stats = env.worker().run_once(batch_size=10)  # one batch: the drain loop would reprocess at once
    assert hit["done"]
    notes = env.doc("notes.txt")
    assert notes["processing_status"] == "pending" and notes["content_state"] == "stale_content"
    assert notes["content_hash"] != notes["indexed_content_hash"]
    assert stats["failed"] == 0 and stats["rejected"] == 1  # superseded: never counted against the file
    assert env.admitted("gammaword") == [] and env.admitted("deltaword") == []
    chunks, names = env.stored_versions(notes["id"])
    assert chunks == {notes["indexed_chunk_version"]} and names == {notes["indexed_filename_version"]}
    assert stranded(env.db) == []
    monkeypatch.undo()
    env.process()  # the next batch processes the new content
    assert env.admitted("deltaword") and env.admitted("alphaword") == []
    assert env.doc("notes.txt")["processing_status"] == "completed" and stranded(env.db) == []
    assert find_inconsistencies(env.db, env.store()) == []


# --- T1.3-b --------------------------------------------------------------------------------------------------------
def test_only_the_latest_claim_is_published_and_the_older_one_removes_only_its_rows(env):
    env.write("notes.txt", "kalman filters estimate hidden state\nepsilonword edited")
    env.scan()
    first, second = env.worker(), env.worker()
    [old_claim] = [c for c in first.claim_documents(10) if c.document_id == env.doc("notes.txt")["id"]]
    with get_connection(env.db) as connection:  # the lease ran out while the first attempt was still alive
        connection.execute("UPDATE documents SET processing_started_at = 0 WHERE processing_status = 'processing'")
    [new_claim] = second.claim_documents(10)
    assert new_claim.claim_seq == old_claim.claim_seq + 1
    second.process_claimed_documents([new_claim.document_id])
    live = env.doc("notes.txt")
    assert live["processing_status"] == "completed" and live["claim_seq"] == new_claim.claim_seq

    with pytest.raises(AttemptRejected):  # the older attempt finishes late
        first._processing_service.process_document(old_claim.document_id, claim=old_claim)
    after = env.doc("notes.txt")
    assert {k: after[k] for k in ("indexed_chunk_version", "indexed_filename_version", "processing_status")} == \
           {k: live[k] for k in ("indexed_chunk_version", "indexed_filename_version", "processing_status")}
    chunks, names = env.stored_versions(live["id"])
    assert chunks == {live["indexed_chunk_version"]} and names == {live["indexed_filename_version"]}
    assert env.admitted("epsilonword") and find_inconsistencies(env.db, env.store()) == []


# --- T1.3-c --------------------------------------------------------------------------------------------------------
def test_a_file_deleted_during_the_attempt_is_not_published_and_its_tombstone_finishes(env, monkeypatch):
    env.write("notes.txt", "kalman filters estimate hidden state\nzetaword edited")
    env.scan()
    notes_id = env.doc("notes.txt")["id"]

    def delete_and_scan():
        (env.root / "notes.txt").unlink()
        env.scan()

    at_barrier(monkeypatch, test_barrier.WRITTEN, delete_and_scan)
    stats = env.process()
    assert stats.get("rejected") == 1 and stats["failed"] == 0
    gone = env.doc("notes.txt")  # the scan removed it (or left a tombstone for the reconciler)
    assert gone is None or gone["deleted_at"] is not None
    assert env.admitted("zetaword") == [] and env.store().search_chunks_lexical("zetaword") == []
    monkeypatch.undo()
    reconcile(db_path=env.db, vector_store=env.store())
    if env.doc("notes.txt") is not None:  # S4: held for a while in case it moved, hidden meanwhile
        from syami.application import absence

        env.scan()  # a scan after the absence (the post-absence round), then past the minimum time
        with get_connection(env.db) as connection:
            absence.finalize_due(connection, now=time.time() + absence.HOLD_MIN_SECONDS + 1)
        reconcile(db_path=env.db, vector_store=env.store())
    assert env.doc("notes.txt") is None and notes_id not in env.store().list_document_ids()


def test_a_folder_removed_during_the_attempt_is_not_published(env, monkeypatch):
    from syami.application.folders import list_folders, remove_folder

    env.write("notes.txt", "kalman filters estimate hidden state\netaword edited")
    env.scan()
    at_barrier(monkeypatch, test_barrier.PREPARED,
               lambda: remove_folder(env.db, list_folders(env.db)[0].key, env.store()))
    env.process()
    assert env.admitted("etaword") == []
    monkeypatch.undo()
    reconcile(db_path=env.db, vector_store=env.store())
    assert env.store().list_document_ids() == set()


# --- T1.3-d --------------------------------------------------------------------------------------------------------
def _failing(service, monkeypatch):
    def explode(*args, **kwargs):
        raise RuntimeError("simulated extraction failure")

    monkeypatch.setattr(service._processors[".txt"], "process", explode)


def test_a_stale_failure_never_overwrites_a_newer_success(env, monkeypatch):
    env.write("notes.txt", "kalman filters estimate hidden state\nthetaword edited")
    env.scan()
    first, second = env.worker(), env.worker()
    [old_claim] = [c for c in first.claim_documents(10) if c.document_id == env.doc("notes.txt")["id"]]
    with get_connection(env.db) as connection:
        connection.execute("UPDATE documents SET processing_started_at = 0 WHERE processing_status = 'processing'")
    second.process_claimed_documents([c.document_id for c in second.claim_documents(10)])
    published = env.doc("notes.txt")
    _failing(first._processing_service, monkeypatch)
    with pytest.raises(RuntimeError):
        first._processing_service.process_document(old_claim.document_id, claim=old_claim)
    assert env.doc("notes.txt") == published  # not failed, no attempt counted, no error recorded


def test_a_stale_failure_never_overwrites_a_pending_reset(env, monkeypatch):
    env.write("notes.txt", "kalman filters estimate hidden state\niotaword edited")
    env.scan()
    worker = env.worker()
    [claim] = [c for c in worker.claim_documents(10) if c.document_id == env.doc("notes.txt")["id"]]
    env.write("notes.txt", "kalman filters estimate hidden state\nkappaword edited again")
    env.scan()  # resets the document to pending with the new hash
    reset = env.doc("notes.txt")
    _failing(worker._processing_service, monkeypatch)
    with pytest.raises(RuntimeError):
        worker._processing_service.process_document(claim.document_id, claim=claim)
    assert env.doc("notes.txt") == reset


def test_a_stale_release_leaves_a_newer_claim_alone(env):
    env.write("notes.txt", "kalman filters estimate hidden state\nlambdaword edited")
    env.scan()
    first, second = env.worker(), env.worker()
    notes_id = env.doc("notes.txt")["id"]
    first.claim_documents(10)
    with get_connection(env.db) as connection:
        connection.execute("UPDATE documents SET processing_started_at = 0 WHERE processing_status = 'processing'")
    second.claim_documents(10)
    assert first.release_claimed([notes_id]) == 0  # the first worker's claim is no longer the document's
    assert env.doc("notes.txt")["processing_status"] == "processing"


# --- T1.3-e --------------------------------------------------------------------------------------------------------
def test_requeue_missing_never_touches_a_document_published_after_the_observation(env):
    notes = env.doc("notes.txt")
    observed_summary = {}  # observed: no rows at all, as if they were missing
    observed_documents = {notes["id"]: {k: notes[k] for k in ("deleted_at", "processing_status", "content_state",
                                                             "indexed_chunk_version", "indexed_filename_version")}}
    env.write("notes.txt", "kalman filters estimate hidden state\nmuword edited")
    env.scan()
    env.process()  # published after the observation: new live versions
    report = ReconcileReport()
    connection = get_connection(env.db)
    try:
        reconciliation._requeue_missing(connection, observed_summary, observed_documents, report)
    finally:
        connection.close()
    assert report.requeued == 0
    assert env.doc("notes.txt")["processing_status"] == "completed" and env.admitted("muword")


def test_a_projection_repair_racing_a_publication_keeps_the_publication(env):
    os.replace(env.root / "notes.txt", env.root / "renamed notes.txt")
    env.scan()
    renamed = env.doc("renamed notes.txt")
    assert renamed["vector_sync_pending"] == 1

    def publish_meanwhile():  # the document is reprocessed while the repair embeds its new name
        env.service().process_document(renamed["id"])

    report = reconcile(db_path=env.db, vector_store=env.store(), embedder=FakeEmbedder(on_embed=publish_meanwhile))
    after = env.doc("renamed notes.txt")
    assert report.filenames_reembedded == 0  # the repair's row was not recorded...
    chunks, names = env.stored_versions(after["id"])
    assert names == {after["indexed_filename_version"]}  # ...and was removed; the publication's row is live
    assert chunks == {after["indexed_chunk_version"]} and env.admitted("alphaword")
    reconcile(db_path=env.db, vector_store=env.store(), embedder=FakeEmbedder())
    assert find_inconsistencies(env.db, env.store()) == []


def test_leftovers_are_removed_by_their_observed_versions_only(env):
    notes = env.doc("notes.txt")
    store = env.store()
    env.write("notes.txt", "kalman filters estimate hidden state\nnuword edited")
    env.scan()
    service = env.service()
    original = service._store

    def crash_store():
        s = original()
        real = s.write_document

        def write_then_crash(*args, **kwargs):
            real(*args, **kwargs)
            raise KeyboardInterrupt  # a crash after the write: the rows are leftovers
        s.write_document = write_then_crash
        return s

    service._store = crash_store
    with pytest.raises(KeyboardInterrupt):
        service.process_document(notes["id"])
    service._store = original
    summary = store.version_summary()
    leftover = set(summary[notes["id"]]["chunks"]) - {notes["indexed_chunk_version"]}
    assert leftover
    documents = {notes["id"]: env.doc("notes.txt")}
    env.service().process_document(notes["id"])  # a newer publication after the observation
    report = ReconcileReport()
    reconciliation._retire_leftovers(store, summary, documents, report)
    live = env.doc("notes.txt")
    chunks, _ = env.stored_versions(notes["id"])
    assert live["indexed_chunk_version"] in chunks  # the newer live version was not observed, so it stays
    assert not (leftover & chunks)


# --- T1.3-f --------------------------------------------------------------------------------------------------------
def test_a_file_rewritten_with_the_same_bytes_during_extraction_is_not_published(env, monkeypatch):
    env.write("notes.txt", "kalman filters estimate hidden state\nxiword edited")
    env.scan()
    before = env.doc("notes.txt")
    path = env.root / "notes.txt"
    service = env.service()
    real = service._processors[".txt"].process

    def rewrite_same_bytes(*args, **kwargs):
        result = real(*args, **kwargs)
        data = path.read_bytes()
        path.write_bytes(data)  # the same bytes (ABA)...
        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))  # ...with a new time
        return result

    monkeypatch.setattr(service._processors[".txt"], "process", rewrite_same_bytes)
    with pytest.raises(Exception, match="modified while it was read"):
        service.process_document(before["id"])
    after = env.doc("notes.txt")
    assert after["indexed_chunk_version"] == before["indexed_chunk_version"]  # not published
    assert after["attempt_count"] == before["attempt_count"]  # no attempt used
    assert env.admitted("xiword") == []
    monkeypatch.undo()
    env.scan()  # the scan records the new time
    with get_connection(env.db) as connection:
        connection.execute("UPDATE documents SET next_attempt_at = 0")
    env.process()
    assert env.admitted("xiword") and stranded(env.db) == []


# --- T1.3-g --------------------------------------------------------------------------------------------------------
@pytest.fixture
def new_model(monkeypatch):
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    return "model-B"


def test_a_switch_racing_a_scan_is_refused_then_completes_after_the_rebuild(env, new_model, monkeypatch):
    start_rebuild(env.db)
    build_step(env.db, env.service(new_model))

    def edit_and_scan():
        env.write("notes.txt", "kalman filters estimate hidden state\nomicronword changed before the switch")
        env.scan()

    at_barrier(monkeypatch, test_barrier.BEFORE_SWITCH, edit_and_scan)
    old = index_in_state(env.db, "active")
    with pytest.raises(SwitchRefused, match="changed after validation"):
        switch_to_build(env.db)
    assert index_in_state(env.db, "active").id == old.id  # nothing switched
    assert index_in_state(env.db, "building") is not None
    no_barrier(monkeypatch)  # (not undo: the new model stays)
    result = maintain_indexes(env.db, env.service(new_model))  # the next cycle rebuilds the file and switches
    assert result["state"] == "switched"
    store = env.store()
    assert store.model_id == new_model
    connection = get_connection(env.db)
    try:
        hits = admit_chunks(store.search_chunks_lexical("omicronword", limit=10), connection).rows
    finally:
        connection.close()
    assert hits and stranded(env.db) == []


def no_barrier(monkeypatch):
    monkeypatch.setattr(test_barrier, "barrier", lambda name: None)


def test_maintain_indexes_reports_building_when_the_switch_is_refused(env, new_model, monkeypatch):
    start_rebuild(env.db)
    build_step(env.db, env.service(new_model))

    def edit_and_scan():
        env.write("other.txt", "raft consensus elects a leader\npiword changed")
        env.scan()

    at_barrier(monkeypatch, test_barrier.BEFORE_SWITCH, edit_and_scan)
    # the build is complete, so maintain validates and tries to switch: refused, reported as building
    assert maintain_indexes(env.db, env.service(new_model))["state"] == "building"
    assert index_in_state(env.db, "active").model_id == MODEL


# --- T1.3-h: migration 11 ------------------------------------------------------------------------------------------
def _database_at_10(db: Path, rows: int, monkeypatch) -> None:
    """A schema-10 database (the previous release) holding `rows` documents."""
    with monkeypatch.context() as patch:
        patch.setattr(migrations, "MIGRATIONS", migrations.MIGRATIONS[:10])
        patch.setattr(migrations, "LATEST_SCHEMA_VERSION", 10)
        connection = sqlite3.connect(db)
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            assert migrations.migrate(connection) == 10
            connection.execute("INSERT INTO scan_scopes (id, path, display_path, enabled, created_at) "
                               "VALUES (1, 'c:\\root', 'c:\\root', 1, 0)")
            connection.executemany(
                "INSERT INTO documents (path, display_path, filename, extension, size, created_at, modified_at, "
                "content_hash, processing_status, scope_id, filename_key, stem_key, path_key) "
                "VALUES (?, ?, ?, '.txt', 1, 0, 0, ?, 'completed', 1, ?, ?, ?)",
                ((f"c:\\root\\f{i:07d}.txt", f"c:\\root\\f{i:07d}.txt", f"f{i:07d}.txt", f"{i:x}",
                  f"f{i:07d}.txt", f"f{i:07d}", f"c:\\root\\f{i:07d}.txt") for i in range(rows)))
            connection.commit()
        finally:
            connection.close()


def _version(db: Path) -> int:
    connection = sqlite3.connect(db)
    try:
        return connection.execute("PRAGMA user_version").fetchone()[0]
    finally:
        connection.close()


def test_migration_11_on_a_100k_catalogue_is_fast_and_keeps_a_backup(tmp_path, monkeypatch):
    db = tmp_path / "syami.db"
    _database_at_10(db, 100_000, monkeypatch)
    started = time.perf_counter()
    init_db(db)
    elapsed = time.perf_counter() - started
    assert elapsed <= 10, f"migration 11 took {elapsed:.1f} s"
    assert _version(db) == migrations.LATEST_SCHEMA_VERSION
    backup = backup_path(db)
    assert backup.name == f"syami.db.pre{migrations.LATEST_SCHEMA_VERSION}.bak" and backup.exists()
    copy = sqlite3.connect(backup)
    try:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == 10
        assert copy.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 100_000
    finally:
        copy.close()
    connection = get_connection(db)
    try:
        assert connection.execute("SELECT COUNT(*) FROM documents WHERE claim_seq = 0").fetchone()[0] == 100_000
        for table in ("publication_batches", "publication_items"):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    finally:
        connection.close()


def test_the_previous_release_refuses_the_migrated_database(tmp_path, monkeypatch):
    db = tmp_path / "syami.db"
    init_db(db)
    latest = migrations.LATEST_SCHEMA_VERSION
    monkeypatch.setattr(migrations, "LATEST_SCHEMA_VERSION", 10)
    connection = sqlite3.connect(db)
    try:
        with pytest.raises(RuntimeError, match="newer than this Syami"):
            migrations.migrate(connection)
    finally:
        connection.close()
    assert _version(db) == latest


class SimulatedKill(BaseException):
    pass


def test_an_interrupted_migration_resumes(tmp_path, monkeypatch):
    db = tmp_path / "syami.db"
    _database_at_10(db, 50, monkeypatch)
    real = migrations._migration_11_attempt_guards

    def killed(connection):
        real(connection)  # the column and tables exist inside the open transaction...
        raise SimulatedKill()  # ...when the process dies (no ROLLBACK runs; closing discards the transaction)

    with monkeypatch.context() as patch:
        patch.setattr(migrations, "MIGRATIONS", [*migrations.MIGRATIONS[:10], (11, killed)])
        with pytest.raises(SimulatedKill):
            init_db(db)
    assert _version(db) == 10
    connection = sqlite3.connect(db)
    try:
        assert "claim_seq" not in {row[1] for row in connection.execute("PRAGMA table_info(documents)")}
    finally:
        connection.close()
    init_db(db)  # the next start resumes
    assert _version(db) == migrations.LATEST_SCHEMA_VERSION


def test_a_backup_cut_short_is_redone(tmp_path, monkeypatch):
    db = tmp_path / "syami.db"
    _database_at_10(db, 50, monkeypatch)
    partial = backup_path(db).with_name(backup_path(db).name + ".partial")
    partial.write_bytes(b"half a copy")  # a kill during the copy
    init_db(db)
    assert not partial.exists() and _version(db) == migrations.LATEST_SCHEMA_VERSION
    copy = sqlite3.connect(backup_path(db))
    try:
        assert copy.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 50
    finally:
        copy.close()


def test_the_migration_waits_when_the_backup_does_not_fit(tmp_path, monkeypatch):
    from syami.infrastructure.runtime import disk_space

    db = tmp_path / "syami.db"
    _database_at_10(db, 50, monkeypatch)
    monkeypatch.setattr(disk_space.StorageGuard, "_free", lambda self, path: 1)
    with pytest.raises(MigrationBackupRefused, match="not enough free space"):
        init_db(db)
    assert _version(db) == 10 and not backup_path(db).exists()


def test_a_new_database_needs_no_backup(tmp_path):
    db = tmp_path / "syami.db"
    init_db(db)
    assert _version(db) == migrations.LATEST_SCHEMA_VERSION and not backup_path(db).exists()
