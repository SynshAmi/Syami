"""Metadata-first discovery (S5, SYAMI_INDEXING_PLAN_REVIEW.md §6.2): the scan reads no file contents; processing
hashes a changed file once and keeps its search data when the bytes are the ones already indexed."""
import os
from pathlib import Path

import pytest

from syami.application import index_rebuild, index_registry, indexing
from syami.application.consistency import find_inconsistencies
from syami.application.reconciliation import reconcile
from syami.application.documents.processing import AttemptRejected, take_claim
from syami.application.index_rebuild import build_step, start_rebuild, switch_to_build, validate_build
from syami.application.index_registry import ensure_registry
from syami.application.indexing import NewFile, VanishedRow, resolve_moves
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.filesystem.scanner import FileMetadata
from tests.integration.test_index_versions import Env, active


class CountingEnv(Env):
    def process_counting(self, monkeypatch):
        """Process, counting the texts embedded and the extractions run."""
        counts = {"extracted": 0}
        from syami.application.documents import processing

        real = processing.extract_with

        def extract(*args, **kwargs):
            counts["extracted"] += 1
            return real(*args, **kwargs)

        monkeypatch.setattr(processing, "extract_with", extract)
        self.process()
        monkeypatch.setattr(processing, "extract_with", real)
        return counts


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "notes.txt").write_text("kalman filters estimate hidden state\nalphaword is here", encoding="utf-8")
    (root / "other.txt").write_text("raft consensus elects a leader\nbetaword is here", encoding="utf-8")
    environment = CountingEnv(root, tmp_path / "syami.db")
    ensure_registry(environment.db)
    environment.scan()
    environment.process()
    assert environment.admitted("alphaword") and environment.admitted("betaword")
    return environment


@pytest.fixture
def no_reads(monkeypatch):
    """Fail if the scan opens a file's contents."""
    def refuse(path):
        raise AssertionError(f"the scan read {path}")

    monkeypatch.setattr(indexing, "calculate_file_hash", refuse)


def _touch(path: Path, seconds: float = 5.0) -> None:
    info = os.stat(path)
    os.utime(path, (info.st_atime, info.st_mtime + seconds))


def test_the_scan_reads_no_file_contents(tmp_path, no_reads):
    root = tmp_path / "files"
    root.mkdir()
    for number in range(5):
        (root / f"doc{number}.txt").write_text(f"text {number}", encoding="utf-8")
    db = tmp_path / "syami.db"
    ensure_registry(db)
    environment = Env(root, db)
    environment.scan()  # first scan
    (root / "doc0.txt").write_text("changed text", encoding="utf-8")
    _touch(root / "doc1.txt")
    (root / "doc5.txt").write_text("new", encoding="utf-8")
    environment.scan()  # later scan: changes, a touch and a new file
    documents = environment.documents()
    assert all(d["content_hash"] is None and d["processing_status"] == "pending" for d in documents.values())


def test_processing_records_the_hash_and_publishes(env):
    documents = env.documents()
    assert all(d["content_hash"] and d["content_hash"] == d["indexed_content_hash"] for d in documents.values())


def test_a_touched_unchanged_file_keeps_its_search_data_without_being_read_again(env, monkeypatch, no_reads):
    before = env.documents()["notes.txt"]
    _touch(env.root / "notes.txt")
    env.scan()
    dirty = env.documents()["notes.txt"]
    assert dirty["content_hash"] is None and dirty["processing_status"] == "pending"
    assert env.admitted("alphaword") == []  # not current until checked: never shown as if it were
    counts = env.process_counting(monkeypatch)
    after = env.documents()["notes.txt"]
    assert counts["extracted"] == 0
    assert after["processing_status"] == "completed" and after["content_state"] == "content_indexed"
    assert after["content_hash"] == before["content_hash"] == after["indexed_content_hash"]
    assert after["indexed_chunk_version"] == before["indexed_chunk_version"]  # the same rows, still live
    assert env.admitted("alphaword")
    assert after["vector_sync_pending"] == 1  # the kept rows' copied size and date are repaired ...
    reconcile(db_path=env.db, vector_store=active(env.db), embedder=env.service().embedder)
    assert find_inconsistencies(env.db, active(env.db)) == []  # ... by the reconciler
    assert env.documents()["notes.txt"]["vector_sync_pending"] == 0


def test_a_changed_file_is_read_again(env, monkeypatch):
    before = env.documents()["notes.txt"]
    (env.root / "notes.txt").write_text("kalman filters estimate hidden state\ngammaword now", encoding="utf-8")
    env.scan()
    counts = env.process_counting(monkeypatch)
    after = env.documents()["notes.txt"]
    assert counts["extracted"] == 1 and after["content_hash"] != before["content_hash"]
    assert env.admitted("gammaword") and env.admitted("alphaword") == []


def test_a_same_size_same_date_replacement_is_still_checked(env, monkeypatch):
    target = env.root / "notes.txt"
    original = os.stat(target)
    text = target.read_text(encoding="utf-8").replace("alphaword", "deltaword")
    assert len(text) == len(target.read_text(encoding="utf-8"))
    replacement = env.root / "replacement.tmp"
    replacement.write_text(text, encoding="utf-8")
    os.utime(replacement, ns=(original.st_atime_ns, original.st_mtime_ns))
    os.replace(replacement, target)  # another file: same size and date, other bytes
    if os.stat(target).st_ino in (0, original.st_ino):
        pytest.skip("this file system reports no distinct file identity")
    env.scan()
    assert env.documents()["notes.txt"]["content_hash"] is None
    env.process()
    assert env.admitted("deltaword") and env.admitted("alphaword") == []


def test_a_change_recorded_during_processing_rejects_the_attempt(env):
    document = env.documents()["notes.txt"]
    (env.root / "notes.txt").write_text("first change epsilonword", encoding="utf-8")
    env.scan()
    connection = get_connection(env.db)
    try:
        claim = take_claim(connection, document["id"])
    finally:
        connection.close()
    assert claim is not None and claim.content_hash is None
    (env.root / "notes.txt").write_text("second change zetaword, longer", encoding="utf-8")
    env.scan()  # recorded while the attempt runs: the attempt may not publish
    with pytest.raises(AttemptRejected):
        env.service().process_document(document["id"], claim)
    env.process()
    assert env.admitted("zetaword") and env.admitted("epsilonword") == []


def test_a_rebuild_of_a_file_waiting_to_be_checked_leaves_it_searchable(env, monkeypatch):
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    (env.root / "notes.txt").write_text("kalman filters estimate hidden state\nthetaword", encoding="utf-8")
    env.scan()  # recorded without a hash, then built by the rebuild, which hashes it
    start_rebuild(env.db)
    build_step(env.db, env.service("model-B"))
    assert validate_build(env.db).ready
    switch_to_build(env.db)
    notes = env.documents()["notes.txt"]
    assert notes["content_hash"] is not None and notes["content_hash"] == notes["indexed_content_hash"]
    assert notes["processing_status"] == "completed"
    assert env.admitted("thetaword", active(env.db))


def test_content_hash_move_matching_reads_only_same_size_candidates():
    def new(path, size):
        meta = FileMetadata(path=path, filename=os.path.basename(path), extension=".txt", size=size,
                            created_at=0.0, modified_at=0.0, indexed_at=0.0, file_id=None)
        return NewFile(path=path, file_id=None, content_hash=None, metadata=meta)

    hashed = []

    def hash_of(new_file):
        hashed.append(new_file.path)
        return "h1"

    gone = VanishedRow(id=1, path="old.txt", file_id=None, content_hash="h1", size=10, modified_at=0.0)
    moves, unmatched, rows = resolve_moves([new("a.txt", 10), new("b.txt", 99)], [gone], hash_of=hash_of)
    assert hashed == ["a.txt"]
    assert [(m.document_id, m.new_file.path) for m in moves] == [(1, "a.txt")]
    assert [f.path for f in unmatched] == ["b.txt"] and rows == []
