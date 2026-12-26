"""E8: synchronisation under injected failures (S4 M3a; D-016, D-017; invariants 3, 4, 5, 8).

Each test runs the real scan, processing and reconciliation against a real LanceDB store,
injects one failure at one write step, and checks the E8 gates:
- during the failure window, nothing admitted to results is stale or violates a hard constraint;
- after the fault is removed and a normal cycle runs, find_inconsistencies() is empty;
- the file's current content is found.
"""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import sqlite3

import numpy as np
import pytest

from syami.application.consistency import find_inconsistencies
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.indexing import index_directory
from syami.application.reconciliation import reconcile
from syami.application.search.admission import admit_chunks, admit_filenames
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.vector.errors import VectorStoreUnavailable
from syami.infrastructure.vector.filters import Condition
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore


class SimulatedCrash(BaseException):
    """Stops the process mid-flow: not caught by the application's `except Exception` handlers."""


class FakeEmbedder:
    def count_tokens(self, text):
        return len(text.split())

    def embed_text(self, text):
        seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
        v = np.random.default_rng(seed).standard_normal(384).astype("float32")
        return (v / np.linalg.norm(v)).tolist()

    def embed_chunks(self, texts):
        return [self.embed_text(t) for t in texts]


@dataclass
class Env:
    root: Path
    db: Path
    store: LanceDBVectorStore
    embedder: FakeEmbedder
    worker: DocumentProcessingWorker

    def scan(self):
        index_directory(str(self.root), db_path=self.db, vector_store=self.store)

    def process(self):
        with get_connection(self.db) as connection:  # a restarted process: expired leases and due retries
            connection.execute("UPDATE documents SET processing_started_at = 0 WHERE processing_status = 'processing'")
            connection.execute("UPDATE documents SET next_attempt_at = 0 WHERE processing_status = 'failed'")
        self.worker.run(batch_size=10)

    def reconcile(self):
        return reconcile(db_path=self.db, vector_store=self.store, embedder=self.embedder)

    def cycle(self):
        self.scan()
        self.process()
        self.reconcile()

    def documents(self):
        connection = get_connection(self.db)
        try:
            return {row["filename"]: dict(row) for row in connection.execute("SELECT * FROM documents")}
        finally:
            connection.close()

    def admitted(self, token, conditions=()):
        rows = self.store.search_chunks_lexical(token, limit=50)
        connection = get_connection(self.db)
        try:
            return admit_chunks(rows, connection, conditions).rows
        finally:
            connection.close()

    def admitted_filenames(self, token):
        rows = self.store.search_filenames_lexical(token, limit=50)
        connection = get_connection(self.db)
        try:
            return admit_filenames(rows, connection).rows
        finally:
            connection.close()


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "notes.txt").write_text("kalman filters estimate hidden state\nalphaword appears here", encoding="utf-8")
    (root / "other.txt").write_text("raft consensus elects a leader\nbetaword appears here", encoding="utf-8")
    db = tmp_path / "syami.db"
    store = LanceDBVectorStore(db_path=tmp_path / "lancedb")
    embedder = FakeEmbedder()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, vector_store=store, db_path=db)  # type: ignore[arg-type]
    environment = Env(root, db, store, embedder, DocumentProcessingWorker(processing_service=service, db_path=db))
    environment.cycle()
    assert find_inconsistencies(db, store) == []
    return environment


# The batched publisher (G1.5) writes through the batch operations: the same step, injected there.
BATCHED_STEP = {"write_document": "append_rows", "retire": "retire_others"}


def _end_holds(db_path):
    """S4: what a post-absence round and the minimum time make of every absence hold."""
    import time

    from syami.application import absence

    connection = get_connection(db_path)
    try:
        absence.finalize_due(connection, now=time.time() + absence.HOLD_MIN_SECONDS + 1)
        connection.commit()
    finally:
        connection.close()


def fail(monkeypatch, store, method, crash_after=False, times=1, worker=None):
    """Make store.<method> fail: raise before acting, or act and then crash (crash_after). With a batched
    `worker`, the batched publisher's equivalent step fails instead."""
    if worker is not None and getattr(worker, "publisher_mode", "single") == "batched":
        method = BATCHED_STEP.get(method, method)
    original = getattr(store, method)
    state = {"left": times}

    def faulty(*args, **kwargs):
        if state["left"] <= 0:
            return original(*args, **kwargs)
        state["left"] -= 1
        if crash_after:
            original(*args, **kwargs)
            raise SimulatedCrash(method)
        raise VectorStoreUnavailable(f"injected failure in {method}")

    monkeypatch.setattr(store, method, faulty)


def assert_no_stale_or_invalid_results(env, tokens, conditions=()):
    """Gates 2 and 3 during a failure window: every admitted chunk is live, current and valid."""
    documents = {d["id"]: d for d in env.documents().values()}
    for token in tokens:
        for row in env.admitted(token, conditions):
            document = documents[row["document_id"]]
            assert row["row_version"] == document["indexed_chunk_version"]
            assert row["content_hash"] == document["content_hash"]
            current = Path(document["path"]).read_text(encoding="utf-8")
            assert row["text"] in current  # never text the file no longer contains


def assert_recovered(env, token):
    assert find_inconsistencies(env.db, env.store) == []
    assert env.admitted(token), f"current content containing {token!r} is not found"


def edit(env, name, text):
    path = env.root / name
    path.write_text(text, encoding="utf-8")
    stamp = os.stat(path).st_mtime + 10
    os.utime(path, (stamp, stamp))


# --- new and changed content ---------------------------------------------------------------------

@pytest.mark.parametrize("method, crash_after", [("write_document", False), ("write_document", True),
                                                 ("retire", False)])
def test_changed_content_survives_a_failure_at_each_write_step(env, monkeypatch, method, crash_after):
    edit(env, "notes.txt", "kalman filters estimate hidden state\ngammaword replaces the old line")
    env.scan()
    fail(monkeypatch, env.store, method, crash_after=crash_after, worker=env.worker)
    try:
        env.process()
    except SimulatedCrash:
        pass
    # During the window: the old text is stale and never admitted; nothing invalid is admitted.
    assert env.admitted("alphaword") == []
    assert_no_stale_or_invalid_results(env, ["alphaword", "gammaword", "kalman", "betaword"])
    monkeypatch.undo()
    env.cycle()
    assert_recovered(env, "gammaword")
    assert env.admitted("alphaword") == []


def test_new_file_written_but_not_recorded_is_invisible_then_recovered(env, monkeypatch):
    (env.root / "new.txt").write_text("deltaword in a brand new file", encoding="utf-8")
    env.scan()
    fail(monkeypatch, env.store, "write_document", crash_after=True, worker=env.worker)
    with pytest.raises(SimulatedCrash):
        env.worker.run(batch_size=10)
    assert env.store.search_chunks_lexical("deltaword")  # rows exist in LanceDB...
    assert env.admitted("deltaword") == []  # ...but SQLite never recorded them as live
    monkeypatch.undo()
    env.cycle()
    assert_recovered(env, "deltaword")


def test_sqlite_commit_failure_after_writing_leaves_the_previous_version_live(env, monkeypatch):
    edit(env, "notes.txt", "kalman filters estimate hidden state\nepsilonword is new")
    env.scan()
    real_connect = get_connection

    class FailingCommit:
        """The commit that would record a new live version fails (single: the document's own; batched (G1.5):
        the batch's admission)."""
        def __init__(self, connection):
            self._connection, self._publishing = connection, False

        def execute(self, sql, *args):
            if sql.lstrip().upper().startswith("UPDATE") and "indexed_chunk_version" in sql:
                self._publishing = True
            return self._connection.execute(sql, *args)

        def commit(self):
            if self._publishing:
                self._publishing = False
                raise sqlite3.OperationalError("injected: disk I/O error")
            return self._connection.commit()

        def __getattr__(self, name):
            return getattr(self._connection, name)

    monkeypatch.setattr("syami.application.documents.processing.get_connection",
                        lambda *a, **k: FailingCommit(real_connect(*a, **k)))
    monkeypatch.setattr("syami.application.documents.publisher.get_connection",
                        lambda *a, **k: FailingCommit(real_connect(*a, **k)))
    env.process()
    assert_no_stale_or_invalid_results(env, ["alphaword", "epsilonword", "kalman"])
    assert env.admitted("epsilonword") == []
    monkeypatch.undo()
    env.cycle()
    assert_recovered(env, "epsilonword")


# --- renames, metadata changes and deletions ---------------------------------------------------------

def test_stale_type_copy_never_satisfies_a_hard_type_constraint(env, monkeypatch):
    os.rename(env.root / "notes.txt", env.root / "notes.md")
    fail(monkeypatch, env.store, "update_document_metadata", times=10)
    env.scan()  # SQLite now says .md; the LanceDB copies still say .txt
    raw = env.store.search_chunks_lexical("alphaword", conditions=[Condition("extension", "eq", ".txt")])
    assert raw  # the stale copy matches the prefilter...
    assert env.admitted("alphaword", [Condition("extension", "eq", ".txt")]) == []  # ...but is not admitted
    assert env.admitted("alphaword", [Condition("extension", "eq", ".md")])
    monkeypatch.undo()
    env.cycle()
    assert_recovered(env, "alphaword")


def test_stale_date_copy_never_satisfies_a_hard_date_constraint(env, monkeypatch):
    path = env.root / "other.txt"
    os.utime(path, (2_000_000_000, 2_000_000_000))  # touched: same content, new modified time
    fail(monkeypatch, env.store, "update_document_metadata", times=10)
    env.scan()
    env.reconcile()  # the repair fails too: the copies keep the old modified time
    old_window = [Condition("modified_at", "lt", 1_900_000_000.0)]
    assert env.store.search_chunks_lexical("betaword", conditions=old_window)
    assert env.admitted("betaword", old_window) == []
    monkeypatch.undo()
    env.cycle()
    assert_recovered(env, "betaword")


@pytest.mark.parametrize("crash_after", [False, True])
def test_rename_reembedding_failure_keeps_one_live_filename(env, monkeypatch, crash_after):
    os.rename(env.root / "notes.txt", env.root / "kalman_summary.txt")
    env.scan()
    fail(monkeypatch, env.store, "write_filename", crash_after=crash_after)
    try:
        env.reconcile()
    except SimulatedCrash:
        pass
    assert env.admitted_filenames("summary") == []  # the new name is not live yet
    assert len(env.admitted_filenames("notes")) == 1  # exactly one live filename row
    monkeypatch.undo()
    env.cycle()
    assert_recovered(env, "alphaword")
    assert len(env.admitted_filenames("summary")) == 1 and env.admitted_filenames("notes") == []


def test_failed_vector_delete_never_returns_a_deleted_file(env, monkeypatch):
    os.remove(env.root / "other.txt")
    fail(monkeypatch, env.store, "delete_documents", times=10)
    env.scan()
    env.reconcile()
    assert env.store.search_chunks_lexical("betaword")  # rows still in LanceDB
    assert env.admitted("betaword") == []  # but never admitted
    monkeypatch.undo()
    env.cycle()
    assert find_inconsistencies(env.db, env.store) == []
    assert env.admitted("betaword") == []  # held in case it moved (S4): kept, never admitted
    _end_holds(env.db)  # the post-absence round (the cycle's scan) is done; past the minimum time
    env.reconcile()
    assert find_inconsistencies(env.db, env.store) == []
    assert env.store.search_chunks_lexical("betaword") == []


def test_file_changed_during_processing_writes_nothing(env, monkeypatch):
    edit(env, "notes.txt", "kalman filters estimate hidden state\nzetaword first edit")
    env.scan()
    real_process = env.worker._processing_service._processors[".txt"].process

    def edit_while_extracting(*args, **kwargs):
        result = real_process(*args, **kwargs)
        edit(env, "notes.txt", "kalman filters estimate hidden state\netaword second edit")
        return result

    monkeypatch.setattr(env.worker._processing_service._processors[".txt"], "process", edit_while_extracting)
    env.process()
    assert env.store.search_chunks_lexical("zetaword") == []  # extracted text was never written
    assert_no_stale_or_invalid_results(env, ["zetaword", "etaword", "alphaword"])
    monkeypatch.undo()
    env.cycle()
    assert_recovered(env, "etaword")
