"""G1.5: the publication journal and the batched publisher (GROUP_1_REVISED_IMPLEMENTATION_PLAN.md §9).

Real scan, worker, processing service, publisher, SQLite and LanceDB (registry stores, so the journal and the
active-index guard are exercised), with the tests' bag-of-words embedder. LanceDB commits are counted where the
store records them (`lancedb_store._note_commit`). Races are made deterministic in one process by running the
competing step at a named barrier.
"""
import time

import pytest

from syami.application import index_rebuild, index_registry
from syami.application.consistency import find_inconsistencies
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.publisher import Bounds, ENV_MODE, publisher_mode
from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.documents.upkeep import upkeep_for
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_rebuild import build_step, start_rebuild
from syami.application.index_registry import active_store, index_in_state
from syami.application.indexing import index_directory
from syami.application.session.lane import BackgroundLane, LaneState
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.filesystem.hasher import calculate_file_hash
from syami.infrastructure.runtime import test_barrier
from syami.infrastructure.runtime.disk_space import SpaceVerdict
from syami.infrastructure.vector import lancedb_store
from syami.infrastructure.vector.errors import VectorStoreUnavailable
from tests.search_env import BagOfWordsEmbedder, SearchEnv

NO_AGE = Bounds(seconds=3600.0)  # the time bound out of the way, where a test is about another rule


# --- helpers ----------------------------------------------------------------------------------------------------------
@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_MODE, raising=False)
    return SearchEnv(tmp_path / "files", tmp_path / "data" / "syami.db")


def _write(env, count, prefix="doc", words=40):
    for number in range(count):
        env.write(f"{prefix}/{prefix}{number:03}.txt",
                  f"unique{prefix}{number:03} " + " ".join(["kalman", "orbit", "harbour", "violet"] * (words // 4)))


def _seed(env):
    """One content-indexed document, so the first-result rule is already satisfied."""
    env.write("seed/seed.txt", "seedword kalman filters estimate hidden state")
    env.index()


def _scan(env):
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))


def _service(env, embedder=None, sleep=0.0):
    embedder = embedder or BagOfWordsEmbedder()
    if sleep:
        real = embedder.embed_chunks

        def slow(texts):
            time.sleep(sleep)
            return real(texts)

        embedder.embed_chunks = slow  # type: ignore[method-assign]
    return DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens), embedder=embedder,
                                     db_path=env.db)  # type: ignore[arg-type]


def _worker(env, bounds=NO_AGE, **service_options):
    return DocumentProcessingWorker(processing_service=_service(env, **service_options), db_path=env.db,
                                    publisher="batched", bounds=bounds)


def _rows(env, sql, parameters=()):
    connection = get_connection(env.db)
    try:
        return [dict(row) for row in connection.execute(sql, parameters)]
    finally:
        connection.close()


def _doc(env, relative):
    return _rows(env, "SELECT * FROM documents WHERE display_path = ?", (str(env.root / relative),))[0]


def _versions(env, document_id):
    summary = active_store(env.db).version_summary().get(document_id, {"chunks": {}, "filenames": {}})
    return set(summary["chunks"]), set(summary["filenames"])


@pytest.fixture
def commits(monkeypatch):
    log: list[tuple[str, str]] = []
    real = lancedb_store._note_commit

    def note(operation, table):
        log.append((operation, str(table)))
        real(operation, table)

    monkeypatch.setattr(lancedb_store, "_note_commit", note)
    return log


def _journal(env):
    return (_rows(env, "SELECT * FROM publication_batches"), _rows(env, "SELECT * FROM publication_items"))


# --- the flag (T1.5-f, part) ------------------------------------------------------------------------------------------
def test_the_publisher_is_batched_unless_single_is_set(env, monkeypatch):
    monkeypatch.delenv(ENV_MODE, raising=False)
    settings = env.db.parent / "settings.json"
    env.db.parent.mkdir(parents=True, exist_ok=True)
    assert publisher_mode(env.db) == "batched"  # no settings file: the default (D-122)
    settings.write_text('{"indexing": {"publisher": "single"}}', encoding="utf-8")
    assert publisher_mode(env.db) == "single"  # still selectable, for diagnostics
    settings.write_text('{"indexing": {"publisher": "fast"}}', encoding="utf-8")
    assert publisher_mode(env.db) == "batched"  # an unknown value means the default
    settings.write_text("not json", encoding="utf-8")
    assert publisher_mode(env.db) == "batched"
    monkeypatch.setenv(ENV_MODE, "single")
    settings.write_text('{"indexing": {"publisher": "batched"}}', encoding="utf-8")
    assert publisher_mode(env.db) == "single"  # the override (tests, measurements)
    monkeypatch.setenv(ENV_MODE, "batched")
    settings.write_text('{"indexing": {"publisher": "single"}}', encoding="utf-8")
    assert publisher_mode(env.db) == "batched"


def test_a_default_worker_uses_the_batched_publisher(env, monkeypatch):
    monkeypatch.delenv(ENV_MODE, raising=False)
    worker = DocumentProcessingWorker(processing_service=_service(env), db_path=env.db)
    assert worker.publisher_mode == "batched" and worker.publisher is not None


def test_single_keeps_one_publication_per_document(env, commits):
    _seed(env)
    _write(env, 5)
    _scan(env)
    worker = DocumentProcessingWorker(processing_service=_service(env), db_path=env.db, publisher="single")
    assert worker.publisher is None and worker.publisher_mode == "single"
    commits.clear()
    assert worker.run(batch_size=10)["completed"] == 5
    assert sum(op == "add" for op, _ in commits) == 10 and sum(op == "retire" for op, _ in commits) == 10
    assert not any(op.endswith("batch") or op == "append_batch" for op, _ in commits)
    assert _journal(env) == ([], [])


# --- T1.5-a: bounds -----------------------------------------------------------------------------------------------------
def test_64_small_documents_are_published_together(env, commits):
    _seed(env)
    _write(env, 70)
    _scan(env)
    worker = _worker(env)
    commits.clear()
    stats = worker.run(batch_size=10)

    flushes = list(worker.publisher.history)
    assert stats["completed"] == 70 and stats["failed"] == 0
    assert [(f.reason, f.documents) for f in flushes] == [("bound", 64), ("drained", 6)]
    first = flushes[0]
    assert len(first.admitted) == 64 and first.commits <= 6
    assert sum(op == "append_batch" for op, _ in commits) == 4  # two flushes x (chunks, filenames)
    assert not any(op in ("add", "retire") for op, _ in commits)  # nothing published one document at a time
    assert len(commits) <= 12  # at most 6 per batch, against 4 x 70 = 280 with `single`
    assert _journal(env) == ([], [])
    for number in (0, 42, 69):
        assert env.search(f"uniquedoc{number:03}").results
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_a_document_over_a_bound_is_published_alone(env):
    _seed(env)
    _write(env, 3, prefix="small", words=20)
    env.write("big/big.txt", " ".join(f"bigword{i % 997} kalman orbit" for i in range(12000)))
    _scan(env)
    worker = _worker(env, bounds=Bounds(rows=150, seconds=3600.0))
    stats = worker.run(batch_size=10)

    assert stats["completed"] == 4
    alone = [f for f in worker.publisher.history if any(d == _doc(env, "big/big.txt")["id"] for d in f.admitted)]
    assert len(alone) == 1 and alone[0].documents == 1 and alone[0].rows > 150
    assert alone[0].reason == "single_over_bound"
    big = _doc(env, "big/big.txt")
    chunks, names = _versions(env, big["id"])
    assert chunks == {big["indexed_chunk_version"]} and names == {big["indexed_filename_version"]}


# --- T1.5-b: the first result -------------------------------------------------------------------------------------------
def test_an_empty_workspace_gets_its_first_result_after_one_document(env):
    _write(env, 5)
    index_registry.ensure_registry(env.db)
    _scan(env)
    worker = _worker(env)
    seen_at_first_flush = {}
    real_flush = worker.publisher.flush

    def watching(reason="requested"):
        report = real_flush(reason)
        if report is not None and not seen_at_first_flush:
            seen_at_first_flush["found"] = bool(env.search("uniquedoc000").results)
        return report

    worker.publisher.flush = watching  # type: ignore[method-assign]
    assert worker.run(batch_size=10)["completed"] == 5

    reasons = [(f.reason, f.documents) for f in worker.publisher.history]
    assert reasons[0] == ("first_result", 1)
    assert seen_at_first_flush == {"found": True}  # searchable after one document, not after the batch
    assert sum(documents for _, documents in reasons[1:]) == 4
    assert all(reason != "first_result" for reason, _ in reasons[1:])  # the rule ends once a result exists


def test_the_time_bound_flushes_after_the_next_document(env):
    _seed(env)
    _write(env, 6)
    _scan(env)
    now = {"t": 0.0}
    worker = _worker(env, bounds=Bounds(seconds=2.0))
    worker.publisher._clock = lambda: now["t"]  # a controlled clock: each document "takes" 1 s
    real_prepare = worker._processing_service.prepare_claim

    def prepare_claim(document_id, claim):
        now["t"] += 1.0
        return real_prepare(document_id, claim)

    worker._processing_service.prepare_claim = prepare_claim  # type: ignore[method-assign]
    worker.run(batch_size=10)
    ages = [(f.reason, f.documents) for f in worker.publisher.history]
    assert ages[0] == ("age", 3)  # added at t=1, 2, 3; at t=3 the oldest is 2 s old
    assert all(f.oldest_wait <= 2.0 for f in worker.publisher.history)


# --- T1.5-c: a user turn waits for at most one document and one flush ---------------------------------------------------
def test_a_user_turn_waits_for_one_document_and_one_flush(env):
    _seed(env)
    _write(env, 30)
    _scan(env)
    worker = _worker(env, sleep=0.15)  # each document's preparation takes at least 0.15 s
    scheduler = DocumentProcessingScheduler(worker=worker, embedder=BagOfWordsEmbedder(), db_path=env.db,
                                            index_maintenance=lambda db_path: {"state": "current"},
                                            reconcile_function=lambda **kwargs: None)
    scheduler._enabled_scope_paths = lambda: []  # type: ignore[method-assign]
    lane_holder = {}
    lane = BackgroundLane(lambda: (lambda checkpoint: scheduler.run_cycle(
        checkpoint, will_yield=lane_holder["lane"].will_yield)), interval_seconds=3600, poll_seconds=0.01)
    lane_holder["lane"] = lane
    lane.start(run_now=True)
    try:
        deadline = time.monotonic() + 30
        while worker.publisher.buffered < 3 and time.monotonic() < deadline:
            time.sleep(0.005)  # processing is under way, with documents waiting in the buffer
        assert worker.publisher.buffered >= 3
        with lane.interactive():
            asked = time.monotonic()
            while lane.snapshot().state is not LaneState.WAITING and time.monotonic() - asked < 30:
                time.sleep(0.002)
            waited = time.monotonic() - asked
            assert lane.snapshot().state is LaneState.WAITING
            assert worker.publisher.buffered == 0  # flushed before yielding: nothing waits through the turn
            last = worker.publisher.history[-1]
            assert last.reason == "yield"
            # One document's preparation (0.15 s plus its own work) and one flush, with scheduling slack.
            assert waited <= 0.15 + 0.5 + last.seconds, f"waited {waited:.2f} s; flush {last.seconds:.2f} s"
            done = _rows(env, "SELECT COUNT(*) AS n FROM documents WHERE processing_status = 'completed'")[0]["n"]
            claimed = _rows(env, "SELECT COUNT(*) AS n FROM documents WHERE processing_status = 'processing'")[0]["n"]
            assert claimed == 0  # the unprepared claims went back to pending while the turn runs
            time.sleep(0.3)
            assert _rows(env, "SELECT COUNT(*) AS n FROM documents WHERE processing_status = 'completed'")[0]["n"] == done
        deadline = time.monotonic() + 60
        while lane.snapshot().cycles < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        lane.stop(10)
    assert _rows(env, "SELECT COUNT(*) AS n FROM documents WHERE processing_status = 'completed'")[0]["n"] == 31
    print(f"\nuser turn waited {waited * 1000:.0f} ms (flush {last.seconds * 1000:.0f} ms)")


# --- T1.5-d: a mixed outcome in one batch -------------------------------------------------------------------------------
def _at_barrier(monkeypatch, name, action):
    state = {"done": False}

    def hook(reached):
        if reached == name and not state["done"]:
            state["done"] = True
            action()

    monkeypatch.setattr(test_barrier, "barrier", hook)
    return state


@pytest.mark.parametrize("boundary", [test_barrier.JOURNAL_COMMITTED, test_barrier.FILENAMES_APPENDED])
def test_a_document_changed_mid_batch_is_rejected_and_the_rest_admitted(env, monkeypatch, boundary):
    _seed(env)
    _write(env, 4)
    _scan(env)

    def edit_and_scan():
        env.write("doc/doc002.txt", "uniquedoc002 rewritten while its batch was being written newword")
        _scan(env)

    hit = _at_barrier(monkeypatch, boundary, edit_and_scan)
    worker = _worker(env)
    stats = worker.run_once(batch_size=10)
    assert hit["done"]
    batch = worker.publisher.history[0]
    changed = _doc(env, "doc/doc002.txt")
    assert sorted(batch.rejected) == [changed["id"]] and len(batch.admitted) == 3
    assert stats["completed"] == 3 and stats.get("rejected") == 1 and stats["failed"] == 0
    # The admitted documents are visible and complete: exactly their batch version, every chunk.
    for number in (0, 1, 3):
        document = _doc(env, f"doc/doc{number:03}.txt")
        assert document["processing_status"] == "completed"
        assert document["indexed_chunk_version"] == document["indexed_filename_version"]
        assert _versions(env, document["id"]) == ({document["indexed_chunk_version"]},
                                                   {document["indexed_filename_version"]})
        assert env.search(f"uniquedoc{number:03}").results
    # The rejected document has no rows of the batch and is pending with its new content.
    assert changed["processing_status"] == "pending" and changed["indexed_chunk_version"] is None
    assert _versions(env, changed["id"]) == (set(), set())
    assert _journal(env) == ([], [])
    monkeypatch.undo()
    assert _worker(env).run(batch_size=10)["completed"] == 1  # processed next
    assert env.search("newword").results
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_the_journal_records_the_batch_until_it_is_closed(env, monkeypatch):
    _seed(env)
    _write(env, 3)
    _scan(env)
    seen = {}

    def hook(reached):
        if reached in (test_barrier.JOURNAL_COMMITTED, test_barrier.ADMITTED):
            seen[reached] = _journal(env)

    monkeypatch.setattr(test_barrier, "barrier", hook)
    _worker(env).run(batch_size=10)

    [batch], items = seen[test_barrier.JOURNAL_COMMITTED]
    active = index_in_state(env.db, "active")
    assert (batch["state"], batch["mode"], batch["index_id"]) == ("open", "active", active.id)
    assert len(items) == 3 and all(i["outcome"] is None and i["wrote_filename"] == 1 for i in items)
    assert all(i["chunk_rows"] >= 1 and i["claim_seq"] >= 1 for i in items)
    [batch], items = seen[test_barrier.ADMITTED]
    assert batch["state"] == "committed" and {i["outcome"] for i in items} == {"admitted"}
    assert _journal(env) == ([], [])  # closed after the retire


# --- space and write failures ---------------------------------------------------------------------------------------------
def test_a_flush_refused_for_space_releases_its_claims_and_writes_nothing(env, commits):
    _seed(env)
    _write(env, 4)
    _scan(env)
    worker = _worker(env)
    refused = SpaceVerdict(False, "publish", "insufficient_free_space", 0, 10**9, 64 * 2**20, "C:", time.time())

    class Refusing:
        def check(self, operation, estimate):
            return refused

    worker.publisher._space_guard = Refusing()
    commits.clear()
    stats = worker.run_once(batch_size=10)
    assert stats["storage"] is refused and stats["completed"] == 0 and stats.get("released") == 4
    assert commits == [] and _journal(env) == ([], [])
    states = {r["processing_status"] for r in _rows(env, "SELECT processing_status FROM documents WHERE path LIKE '%doc0%'")}
    assert states == {"pending"}
    attempts = {r["attempt_count"] for r in _rows(env, "SELECT attempt_count FROM documents")}
    assert attempts == {0}  # no attempt used


def test_a_failed_append_records_failures_and_leaves_nothing_live(env, monkeypatch):
    _seed(env)
    _write(env, 3)
    _scan(env)
    store_class = lancedb_store.LanceDBVectorStore
    real = store_class.append_rows
    calls = {"n": 0}

    def failing(self, table, rows, version):
        calls["n"] += 1
        if table == "filenames":
            raise VectorStoreUnavailable("injected: filename append failed")
        return real(self, table, rows, version)

    monkeypatch.setattr(store_class, "append_rows", failing)
    worker = _worker(env)
    stats = worker.run(batch_size=10)  # the batch fails, nobody charged; then one at a time, each fails alone
    assert stats["failed"] == 3 and stats["completed"] == 0
    assert [f.documents for f in worker.publisher.history] == [3, 1, 1, 1]
    assert len(worker.publisher.history[0].released) == 3
    for number in range(3):
        document = _doc(env, f"doc/doc{number:03}.txt")
        assert document["processing_status"] == "failed" and document["attempt_count"] == 1
        assert _versions(env, document["id"]) == (set(), set())  # the appended chunks were removed again
    assert _journal(env) == ([], [])
    monkeypatch.undo()
    connection = get_connection(env.db)
    connection.execute("UPDATE documents SET next_attempt_at = 0 WHERE processing_status = 'failed'")
    connection.commit()
    connection.close()
    assert _worker(env).run(batch_size=10)["completed"] == 3


# --- T1.5-e: building mode -----------------------------------------------------------------------------------------------
class ModelB(BagOfWordsEmbedder):
    model_id = "model-B"


def test_a_build_publishes_into_rebuild_items_and_leaves_the_active_index_alone(env, monkeypatch, commits):
    _seed(env)
    _write(env, 5)
    env.index()
    before = {r["id"]: (r["indexed_chunk_version"], r["indexed_filename_version"], r["processing_status"])
              for r in _rows(env, "SELECT * FROM documents")}
    active_before = active_store(env.db).version_summary()
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    monkeypatch.setenv(ENV_MODE, "batched")
    build = start_rebuild(env.db)
    commits.clear()

    stats = build_step(env.db, _service(env, embedder=ModelB()))

    assert stats["done"] == 6 and stats["failed"] == 0
    items = _rows(env, "SELECT * FROM rebuild_items WHERE index_id = ?", (build.id,))
    assert {i["status"] for i in items} == {"done"}
    assert len({i["filename_version"] for i in items}) == 1  # one batch, one version
    assert sum(op == "append_batch" for op, _ in commits) == 2
    after = {r["id"]: (r["indexed_chunk_version"], r["indexed_filename_version"], r["processing_status"])
             for r in _rows(env, "SELECT * FROM documents")}
    assert after == before  # the active pointers are untouched
    assert active_store(env.db).version_summary() == active_before
    assert _journal(env) == ([], [])


def test_a_build_item_whose_document_changed_mid_batch_stays_due(env, monkeypatch):
    _seed(env)
    _write(env, 3)
    env.index()
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    monkeypatch.setenv(ENV_MODE, "batched")
    build = start_rebuild(env.db)
    changed_id = _doc(env, "doc/doc001.txt")["id"]

    def edit_and_scan():
        env.write("doc/doc001.txt", "uniquedoc001 changed during the build flush")
        index_directory(str(env.root), db_path=env.db, vector_store=None)

    seen = _at_barrier(monkeypatch, test_barrier.WRITTEN, edit_and_scan)
    stats = build_step(env.db, _service(env, embedder=ModelB()))
    assert seen["done"]
    item = _rows(env, "SELECT * FROM rebuild_items WHERE index_id = ? AND document_id = ?", (build.id, changed_id))[0]
    assert stats.get("rejected") == 1
    current = _doc(env, "doc/doc001.txt")
    # Built again after the rejection, from the new bytes (hashed by the build, S5: the scan recorded no hash).
    assert item["status"] != "done" or item["built_content_hash"] == (
        current["content_hash"] or calculate_file_hash(current["path"]))
    build_store = index_registry.open_store(index_in_state(env.db, "building"))
    rows = build_store.version_summary().get(changed_id, {"chunks": {}, "filenames": {}})
    assert set(rows["chunks"]) <= {item["chunk_version"]} and set(rows["filenames"]) <= {item["filename_version"]}


# --- upkeep stays counted in documents -------------------------------------------------------------------------------------
def test_upkeep_counts_documents_not_batches(env):
    _seed(env)
    _write(env, 20)
    _scan(env)
    worker = _worker(env)
    scheduler = DocumentProcessingScheduler(worker=worker, embedder=BagOfWordsEmbedder(), db_path=env.db,
                                            index_maintenance=lambda db_path: {"state": "current"},
                                            reconcile_function=lambda **kwargs: None)
    scheduler._enabled_scope_paths = lambda: []  # type: ignore[method-assign]
    store = active_store(env.db)
    upkeep = upkeep_for(store)
    before = upkeep.pending
    result = scheduler.run_cycle(lambda stage: True)
    assert result["processing"]["completed"] == 20
    assert upkeep.pending == before + 20  # 20 documents toward the 250-document cadence, not 1 batch


def test_a_journal_that_cannot_be_written_writes_nothing_and_records_the_failures(env, monkeypatch, commits):
    import sqlite3

    _seed(env)
    _write(env, 2)
    _scan(env)
    worker = _worker(env)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("injected: database is locked")

    monkeypatch.setattr(worker.publisher, "_open_journal", broken)
    commits.clear()
    stats = worker.run(batch_size=10)
    assert stats["failed"] == 2 and commits == []  # nothing appended
    assert {r["processing_status"] for r in _rows(env, "SELECT processing_status FROM documents "
                                                       "WHERE path LIKE '%doc0%'")} == {"failed"}


def test_one_bad_document_in_a_batch_is_the_only_one_charged(env, monkeypatch):
    _seed(env)
    _write(env, 5)
    _scan(env)
    bad_id = _doc(env, "doc/doc002.txt")["id"]
    store_class = lancedb_store.LanceDBVectorStore
    real = store_class.append_rows

    def failing(self, table, rows, version):
        if bad_id in set(rows.column("document_id").to_pylist()):
            raise VectorStoreUnavailable("injected: this document's rows cannot be written")
        return real(self, table, rows, version)

    monkeypatch.setattr(store_class, "append_rows", failing)
    worker = _worker(env)
    stats = worker.run(batch_size=10)
    assert stats["completed"] == 4 and stats["failed"] == 1
    bad = _doc(env, "doc/doc002.txt")
    assert bad["processing_status"] == "failed" and bad["attempt_count"] == 1
    for number in (0, 1, 3, 4):
        document = _doc(env, f"doc/doc{number:03}.txt")
        assert document["processing_status"] == "completed" and document["attempt_count"] == 0
    assert _journal(env) == ([], [])
    assert find_inconsistencies(env.db, active_store(env.db)) == []
