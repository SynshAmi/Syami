"""Group 0 storage safety with real SQLite, real LanceDB and real processing. Free space is simulated: the data
folder's shared guard measures a FakeDisk, so no test fills a real disk.

Covers: pause before a write that would cross the reserve, committed work kept, resume without duplicates, no
tight retry loop, every indexing entry point guarded, the write path no longer optimising, search staying
consistent, and the storage part of /status.
"""
from pathlib import Path

import pytest

from syami.application.consistency import find_inconsistencies
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.documents.upkeep import PublicationUpkeep
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.application.reconciliation import reconcile
from syami.application.session.coordinator import SessionCoordinator, StatusOutcome
from syami.application.status import storage_status
from syami.domain.document import ContentState, ExtractionStatus
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.runtime import disk_space
from syami.infrastructure.runtime.disk_space import GB, StorageGuard
from syami.infrastructure.runtime.paths import data_root_for
from syami.infrastructure.vector.errors import StoragePressure
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
from syami.interface.render import storage_lines
from tests.search_env import SearchEnv
from tests.storage_fakes import FakeDisk

RESERVE = 10 * GB
PLENTY = 400 * GB
LOW = RESERVE - 1


@pytest.fixture
def env(tmp_path, syami_home):
    return SearchEnv(tmp_path / "files", syami_home / "syami.db")


@pytest.fixture
def disk(env, monkeypatch):
    """The data folder's guard (shared by the worker, scheduler, stores and status) measures this fake disk."""
    fake = FakeDisk(PLENTY)
    root = data_root_for(env.db)
    import os

    monkeypatch.setitem(disk_space._GUARDS, os.path.normcase(str(Path(root).resolve())),
                        StorageGuard(root, disk_usage=fake))
    return fake


def _service(env, **options):
    return DocumentProcessingService(chunker=DocumentChunker(count_tokens=env.embedder.count_tokens),
                                     embedder=env.embedder, db_path=env.db, **options)  # type: ignore[arg-type]


def _scan(env):
    ensure_registry(env.db)
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))


def _rows(env, where=""):
    connection = get_connection(env.db)
    try:
        return {row["filename"]: dict(row) for row in connection.execute(
            f"SELECT * FROM documents WHERE deleted_at IS NULL {where}")}
    finally:
        connection.close()


def _found(env, query):
    """Files whose text contains every quoted word (a phrase search: verified against the chunk text)."""
    response = env.search(f'"{query}"')
    return sorted(r.document.filename for r in response.results)


def _write_files(env, names, words="notes"):
    for name in names:
        env.write(f"{name}.txt", f"{name} {words} about storage safety and the reserve")


# --- pause, keep, resume -------------------------------------------------------------------------------------

def test_indexing_with_enough_space_publishes_everything(env, disk):
    _write_files(env, ["alpha", "beta", "gamma"])
    _scan(env)
    stats = DocumentProcessingWorker(_service(env), db_path=env.db).run(batch_size=10)
    assert stats["completed"] == 3 and "storage" not in stats
    assert all(r["content_state"] == ContentState.CONTENT_INDEXED.value for r in _rows(env).values())
    assert "alpha.txt" in _found(env, "alpha notes")
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_below_the_reserve_nothing_is_claimed_or_written(env, disk):
    _write_files(env, ["alpha", "beta"])
    _scan(env)
    disk.free = LOW
    stats = DocumentProcessingWorker(_service(env), db_path=env.db).run(batch_size=10)
    assert stats["claimed"] == 0 and stats["storage"].reason == "insufficient_free_space"
    rows = _rows(env)
    assert {r["processing_status"] for r in rows.values()} == {ExtractionStatus.PENDING.value}
    assert {r["attempt_count"] for r in rows.values()} == {0}
    store = active_store(env.db)
    assert store.version_summary() == {}  # nothing published


def test_a_pause_keeps_committed_work_searchable_and_resume_adds_the_rest_once(env, disk):
    _write_files(env, ["alpha", "beta", "gamma"])
    _scan(env)
    worker = DocumentProcessingWorker(_service(env), db_path=env.db)
    assert worker.run(batch_size=10)["completed"] == 3
    before = {name: (r["indexed_chunk_version"], r["indexed_filename_version"]) for name, r in _rows(env).items()}

    _write_files(env, ["delta", "epsilon"])
    _scan(env)
    disk.free = LOW
    paused = worker.run(batch_size=10)
    assert paused["claimed"] == 0 and "storage" in paused
    # Committed work is untouched and still found; the new files wait, unchanged.
    after = _rows(env)
    assert {name: (after[name]["indexed_chunk_version"], after[name]["indexed_filename_version"])
            for name in before} == before
    assert "alpha.txt" in _found(env, "alpha notes")
    assert after["delta.txt"]["processing_status"] == ExtractionStatus.PENDING.value
    assert after["delta.txt"]["attempt_count"] == 0 and after["delta.txt"]["content_state"] is None

    disk.free = PLENTY  # space freed; the next run checks again
    resumed = worker.run(batch_size=10)
    assert resumed["completed"] == 2 and "storage" not in resumed
    assert worker.run(batch_size=10)["claimed"] == 0  # nothing left, nothing reprocessed
    store = active_store(env.db)
    summary = store.version_summary()
    rows = _rows(env)
    for name, row in rows.items():
        stored = summary[row["id"]]
        assert set(stored["chunks"]) == {row["indexed_chunk_version"]}, name  # exactly one live version
        assert set(stored["filenames"]) == {row["indexed_filename_version"]}, name
    assert {name: (rows[name]["indexed_chunk_version"], rows[name]["indexed_filename_version"])
            for name in before} == before  # the first three were not published again
    assert _found(env, "epsilon notes").count("epsilon.txt") == 1
    assert find_inconsistencies(env.db, store) == []


def test_space_running_out_mid_batch_hands_the_rest_back_unchanged(env, disk):
    _write_files(env, ["a1", "a2", "a3", "a4", "a5"])
    _scan(env)
    service = _service(env)
    original = service.process_document
    calls = []

    def process_then_fill_the_disk(document_id):
        calls.append(document_id)
        result = original(document_id)
        disk.free = LOW  # another program fills the disk after the first document
        return result

    service.process_document = process_then_fill_the_disk  # type: ignore[method-assign]
    worker = DocumentProcessingWorker(service, db_path=env.db)
    stats = worker.run(batch_size=5)  # the drain keeps the partial batch's counts and stops
    assert len(calls) == 1 and stats["completed"] == 1 and stats["claimed"] == 5
    assert stats["storage"].reason == "insufficient_free_space"
    statuses = sorted(r["processing_status"] for r in _rows(env).values())
    assert statuses == [ExtractionStatus.COMPLETED.value] + [ExtractionStatus.PENDING.value] * 4
    assert {r["attempt_count"] for r in _rows(env).values()} == {0}


def test_a_write_refused_inside_the_store_returns_the_document_to_pending(env, disk, tmp_path):
    _write_files(env, ["alpha"])
    _scan(env)
    refusing_disk = FakeDisk(LOW)
    store = LanceDBVectorStore(db_path=data_root_for(env.db) / "lancedb", model_id=env.embedder.model_id,
                               space_guard=StorageGuard(data_root_for(env.db), disk_usage=refusing_disk))
    worker = DocumentProcessingWorker(_service(env, vector_store=store), db_path=env.db)  # its own guard passes
    stats = worker.run_once(batch_size=5)
    assert stats["storage"].reason == "insufficient_free_space" and stats["failed"] == 0
    row = _rows(env)["alpha.txt"]
    assert row["processing_status"] == ExtractionStatus.PENDING.value and row["attempt_count"] == 0
    assert row["processing_error"] is None and row["indexed_chunk_version"] is None
    assert store.version_summary() == {}


def test_a_disk_that_fills_during_a_write_is_storage_pressure_not_a_file_failure(env, disk, monkeypatch):
    _write_files(env, ["alpha"])
    _scan(env)
    store = active_store(env.db)

    class FullTable:
        schema = None

        def add(self, rows):
            raise RuntimeError("LanceError(IO): There is not enough space on the disk. (os error 112)")

    monkeypatch.setattr(store, "_get_table", lambda name: FullTable())
    with pytest.raises(StoragePressure) as raised:
        store.write_document(1, None, [{"document_id": 1, "chunk_index": 0, "content_hash": "h", "text": "t",
                                        "vector": [0.0] * 384, "extension": ".txt", "size": 1, "created_at": 1.0,
                                        "modified_at": 1.0, "unit_type": "", "locator": ""}])
    assert raised.value.verdict.reason == "disk_full"
    assert disk_space.guard_for_database(env.db).blocked()["publish"].reason == "disk_full"


def test_no_tight_retry_loop_while_paused(env, disk):
    _write_files(env, [f"f{i}" for i in range(12)])
    _scan(env)
    disk.free = LOW
    disk.calls = 0
    worker = DocumentProcessingWorker(_service(env), db_path=env.db)
    stats = worker.run(batch_size=5)  # the drain loop ends at once
    assert stats["claimed"] == 0 and disk.calls <= 2
    scheduler = DocumentProcessingScheduler(worker=worker, embedder=env.embedder, db_path=env.db,
                                            index_maintenance=lambda db_path: {"state": "current"},
                                            reconcile_function=lambda **kw: None)
    disk.calls = 0
    result = scheduler.run_cycle(lambda stage: True)
    # Found files waiting: the fair loop's first step is a processing slice (S6), refused like a scan would be.
    assert result["stopped"] == "storage" and result["storage"].operation in ("scan", "publish")
    assert disk.calls <= 2  # one refused check ends the cycle; the lane waits for its interval or /scan


# --- every entry point ---------------------------------------------------------------------------------------

def test_the_lane_cycle_stops_before_scanning_or_processing(env, disk):
    _write_files(env, ["alpha"])
    scanned = []
    scheduler = DocumentProcessingScheduler(
        worker=DocumentProcessingWorker(_service(env), db_path=env.db), embedder=env.embedder, db_path=env.db,
        scan_function=lambda path, **kw: scanned.append(path),
        index_maintenance=lambda db_path: {"state": "current"}, reconcile_function=lambda **kw: None)
    scheduler._enabled_scope_paths = lambda: [str(env.root)]  # type: ignore[method-assign]
    disk.free = LOW
    assert scheduler.run_cycle()["stopped"] == "storage" and scanned == []  # without a checkpoint too
    assert scheduler.run_cycle(lambda stage: True)["stopped"] == "storage" and scanned == []


def test_the_lane_cycle_resumes_after_a_fresh_check(env, disk):
    _write_files(env, ["alpha", "beta"])
    _scan(env)
    scheduler = DocumentProcessingScheduler(
        worker=DocumentProcessingWorker(_service(env), db_path=env.db), embedder=env.embedder, db_path=env.db,
        scan_function=lambda path, **kw: None, index_maintenance=lambda db_path: {"state": "current"},
        reconcile_function=lambda **kw: None)
    scheduler._enabled_scope_paths = lambda: []  # type: ignore[method-assign]
    disk.free = LOW
    assert scheduler.run_cycle(lambda stage: True)["stopped"] == "storage"
    disk.free = PLENTY
    result = scheduler.run_cycle(lambda stage: True)
    assert "stopped" not in result and result["processing"]["completed"] == 2


def test_a_separate_index_build_is_guarded(env, disk, monkeypatch):
    from syami.application import index_rebuild, index_registry

    _write_files(env, ["alpha", "beta"])
    _scan(env)
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", (999, env.embedder.model_id))
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", (999, env.embedder.model_id))
    index_rebuild.start_rebuild(env.db)
    disk.free = LOW
    stats = index_rebuild.build_step(env.db, _service(env))
    assert stats["done"] == 0 and stats["storage"].reason == "insufficient_free_space"
    connection = get_connection(env.db)
    try:
        assert {row[0] for row in connection.execute("SELECT status FROM rebuild_items")} == {"pending"}
    finally:
        connection.close()
    disk.free = PLENTY
    assert index_rebuild.build_step(env.db, _service(env))["done"] == 2


def test_maintenance_and_repairs_are_guarded(env, disk):
    _write_files(env, ["alpha"])
    _scan(env)
    DocumentProcessingWorker(_service(env), db_path=env.db).run(batch_size=5)
    store = active_store(env.db)
    disk.free = RESERVE + 10 * 2**20  # enough for nothing that needs 64 MB
    with pytest.raises(StoragePressure):
        store.optimize()
    with pytest.raises(StoragePressure):
        store.maintain(__import__("datetime").timedelta(hours=1))
    with pytest.raises(StoragePressure):
        store.update_document_metadata(1, {"size": 5})
    report = reconcile(db_path=env.db, vector_store=store, embedder=env.embedder)
    assert report.errors >= 1  # maintenance refused, logged, retried next cycle
    blocked = disk_space.guard_for_database(env.db).blocked()
    assert blocked["maintenance"].reason == "operation_exceeds_reserve"
    store.delete_document(999)  # deletes are not refused: they are how deleted files leave the index


def test_image_encoding_is_guarded(env, disk):
    class Encoder:
        model_id = "clip-test"
        calls = 0

        def encode_images(self, paths, wanted=None):
            Encoder.calls += 1
            return [(p, [0.0] * 4, None) for p in paths]

    env.write("photo.png", "not really a png")
    _scan(env)
    session = SessionCoordinator(env.db, embedder=env.embedder, background=False, vision=Encoder())
    disk.free = LOW
    assert session._encode_images(lambda: True) == 0 and Encoder.calls == 0
    disk.free = PLENTY
    assert session._encode_images(lambda: True) == 1


# --- the write path ------------------------------------------------------------------------------------------

def test_writes_no_longer_optimise_and_unfolded_rows_are_still_searched(env, disk):
    from tests.vector_records import chunk_record

    store = LanceDBVectorStore(db_path=env.db.parent / "lancedb", model_id=env.embedder.model_id)
    for document_id in range(1, 81):
        store.replace_document(document_id, None, [chunk_record(document_id, 0, f"word{document_id} filler")])
    table = store._get_table("chunks")
    fts = next(i for i in table.list_indices() if str(i.index_type).upper() == "FTS")
    assert table.index_stats(fts.name).num_unindexed_rows >= 80  # nothing folded during the writes
    assert store.search_chunks_lexical("word77")[0]["document_id"] == 77  # yet found
    hits = store.search_chunks_phrase("word42 filler")
    assert [row["document_id"] for row in hits.rows] == [42]
    store.optimize()  # explicit maintenance still folds them in
    fresh = store._get_table("chunks")
    assert fresh.index_stats(fts.name).num_unindexed_rows == 0
    assert store.search_chunks_lexical("word77")[0]["document_id"] == 77


def test_an_edited_file_never_returns_its_old_text(env, disk):
    path = env.write("note.txt", "oldword about the storage reserve")
    _scan(env)
    worker = DocumentProcessingWorker(_service(env), db_path=env.db)
    worker.run(batch_size=5)
    assert _found(env, "oldword") == ["note.txt"]
    import os, time

    path.write_text("newword about the storage reserve", encoding="utf-8")
    os.utime(path, (time.time() + 5, time.time() + 5))
    _scan(env)
    worker.run(batch_size=5)
    assert _found(env, "newword") == ["note.txt"]
    assert "note.txt" not in _found(env, "oldword")
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_upkeep_runs_every_n_documents_and_retries_when_refused():
    class Store:
        def __init__(self):
            self.calls, self.refuse, self.fail = 0, False, False

        def maintain(self, retention):
            self.calls += 1
            if self.refuse:
                verdict = disk_space.SpaceVerdict(False, "maintenance", "insufficient_free_space", 1, 2, 3, "c:", 0.0)
                raise StoragePressure(verdict)
            if self.fail:
                from syami.infrastructure.vector.errors import VectorStoreUnavailable

                raise VectorStoreUnavailable("boom")

    store, upkeep = Store(), PublicationUpkeep(every=3)
    assert upkeep.published(store, 2) is None and store.calls == 0
    assert upkeep.published(store, 1) == "maintained" and store.calls == 1 and upkeep.pending == 0
    store.refuse = True
    assert upkeep.published(store, 3) == "blocked" and upkeep.pending == 3  # kept: tried at the next boundary
    assert upkeep.published(store, 1) == "blocked" and store.calls == 3
    store.refuse, store.fail = False, True
    assert upkeep.published(store, 0) is None  # nothing published: no attempt
    assert upkeep.published(store, 1) == "failed" and upkeep.pending == 0


def test_the_lane_runs_upkeep_at_batch_boundaries(env, disk, monkeypatch):
    from syami.application.documents import scheduler as scheduler_module

    _write_files(env, [f"f{i}" for i in range(7)])
    _scan(env)
    maintained = []
    store = active_store(env.db)
    monkeypatch.setattr(type(store), "maintain", lambda self, retention: maintained.append(retention))
    shared = PublicationUpkeep(every=3)
    monkeypatch.setattr(scheduler_module, "upkeep_for", lambda store: shared)
    scheduler = DocumentProcessingScheduler(
        # Upkeep at the single publisher's batch boundaries (with batching, documents publish per flush).
        worker=DocumentProcessingWorker(_service(env), db_path=env.db, publisher="single"), embedder=env.embedder,
        db_path=env.db, batch_size=2, scan_function=lambda path, **kw: None,
        index_maintenance=lambda db_path: {"state": "current"}, reconcile_function=lambda **kw: None)
    scheduler._enabled_scope_paths = lambda: []  # type: ignore[method-assign]
    result = scheduler.run_cycle(lambda stage: True)
    # Batches of 2, 2, 2, 1: due after the second batch (4 >= 3) and after the fourth (3 more).
    assert result["processing"]["completed"] == 7 and len(maintained) == 2
    from syami.application.reconciliation import SNAPSHOT_RETENTION

    assert maintained == [SNAPSHOT_RETENTION, SNAPSHOT_RETENTION]  # the existing retention floor, unchanged


# --- /status -------------------------------------------------------------------------------------------------

def test_status_on_a_fresh_data_folder(env, disk):
    status = storage_status(env.db, refresh=True)
    assert status.free_bytes == PLENTY and status.reserve_bytes == RESERVE and status.blocked == ()
    lines = dict((label, text) for label, text, _ in storage_lines(status))
    assert "Free space" in lines and "10 GB" in lines["Free space"]


def test_status_shows_space_used_and_a_pause_with_its_reason(env, disk):
    _write_files(env, ["alpha", "beta"])
    _scan(env)
    DocumentProcessingWorker(_service(env), db_path=env.db).run(batch_size=5)
    status = storage_status(env.db, refresh=True)
    active = next(i for i in status.indexes if i.state == "active")
    assert active.data.bytes > 0 and active.fulltext.bytes > 0 and active.metadata.bytes > 0
    assert active.live_bytes is not None and active.live_bytes > 0
    assert status.report.categories["database"].bytes > 0
    assert status.report.total.bytes == sum(u.bytes for u in status.report.categories.values())

    disk.free = LOW
    DocumentProcessingWorker(_service(env), db_path=env.db).run(batch_size=5)
    session = SessionCoordinator(env.db, embedder=env.embedder, background=False)
    session.start()
    outcome = session.handle(session.route("/status"))
    assert isinstance(outcome, StatusOutcome) and outcome.storage is not None
    rows = storage_lines(outcome.storage)
    paused = [text for label, text, _ in rows if label == "Paused"]
    assert paused and "Preparing files for search is paused" in paused[0] and "below the 10 GB reserve" in paused[0]
    assert any("Search still works" in text for _, text, _ in rows)
    assert outcome.index.files == 2  # the rest of /status is unchanged


def test_status_never_breaks_when_storage_cannot_be_read(env, disk, monkeypatch):
    import syami.application.status as status_module

    monkeypatch.setattr(status_module, "storage_status", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    session = SessionCoordinator(env.db, embedder=env.embedder, background=False)
    session.start()
    outcome = session.handle(session.route("/status"))
    assert isinstance(outcome, StatusOutcome) and outcome.storage is None
    assert storage_lines(None)[0][0] == "Storage"


def test_a_scan_from_any_caller_is_guarded(env, disk):
    _write_files(env, ["alpha"])
    ensure_registry(env.db)
    disk.free = LOW
    with pytest.raises(StoragePressure):
        index_directory(str(env.root), db_path=env.db)
    connection = get_connection(env.db)
    try:
        assert connection.execute("SELECT COUNT(*) FROM scan_sessions").fetchone()[0] == 0  # nothing recorded
        assert connection.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
    finally:
        connection.close()


def test_a_scan_stops_at_the_next_commit_when_space_runs_low_and_keeps_what_it_committed(env, disk, monkeypatch):
    _write_files(env, [f"n{i:03}" for i in range(30)])
    ensure_registry(env.db)
    checks = {"n": 0}
    original = StorageGuard.check

    def check(self, operation, estimate_bytes=0):
        if operation == "scan":
            checks["n"] += 1
            if checks["n"] == 3:  # after the first commit (check 1 is at the start, check 2 after batch 1)
                disk.free = LOW
        return original(self, operation, estimate_bytes)

    monkeypatch.setattr(StorageGuard, "check", check)
    report = index_directory(str(env.root), db_path=env.db, batch_entries=10)
    assert report.outcome == "stopped" and 0 < report.new < 30  # a first scan inserts batch by batch
    kept = len(_rows(env))
    assert kept == report.new  # committed rows kept, nothing deleted
    disk.free = PLENTY
    assert index_directory(str(env.root), db_path=env.db).outcome == "completed"
    assert len(_rows(env)) == 30
