"""G1.6: publication journal recovery and the batched kill matrix (GROUP_1_REVISED_IMPLEMENTATION_PLAN.md §10).

Real kills: an interactive session with the batched publisher is killed (taskkill /T /F) at each publication
boundary of a batch, then a normal session restarts. Nothing is edited between kill and restart. Set
SYAMI_KILL_ROUNDS to repeat each kill point (the plan's matrix runs each >= 5 times; the suite runs it once).

In process: building-mode batches and mixed outcomes, where the "kill" is a BaseException raised at the barrier
(the process's memory is lost the same way; the database and index are left exactly as a kill leaves them).
"""
import os
import sys

import pytest

from syami.application import index_rebuild, index_registry
from syami.application.consistency import find_inconsistencies
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.publisher import Bounds, ENV_MODE
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_rebuild import build_step, start_rebuild
from syami.application.index_registry import active_store, index_in_state, open_store
from syami.application.indexing import index_directory
from syami.application.recovery import recover_index_state
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.runtime import test_barrier as tb
from tests.process_harness import SyamiChild, database_state, setup_home, write_text_files
from tests.search_env import BagOfWordsEmbedder, SearchEnv

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the crash harness is Windows only")
ROUNDS = int(os.environ.get("SYAMI_KILL_ROUNDS", "1"))
BATCHED = {ENV_MODE: "batched"}


def _sql(db, statement, parameters=()):
    connection = get_connection(db)
    try:
        rows = [dict(row) for row in connection.execute(statement, parameters)]
        connection.commit()
        return rows
    finally:
        connection.close()


# --- real kills at every batch boundary --------------------------------------------------------------------------------
@windows_only
@pytest.mark.parametrize("round_", range(ROUNDS))
@pytest.mark.parametrize("barrier", [tb.JOURNAL_COMMITTED, tb.CHUNKS_APPENDED, tb.FILENAMES_APPENDED, tb.ADMITTED,
                                     tb.RETIRED])
def test_a_kill_at_each_batch_boundary_converges_at_the_next_start(tmp_path, barrier, round_):
    run, home, folder = tmp_path / "run", tmp_path / "home", tmp_path / "files"
    write_text_files(folder, 30, seed=7 + round_)
    setup_home(run, home, folder)
    # The first batch is the first-result flush (one document); the second holds the rest: kill inside it.
    victim = SyamiChild(run, home, "victim", stop_at=[barrier], skip=1, extra_env=BATCHED).start("session", "3600", "0")
    victim.wait_reached(barrier, timeout=180)
    victim.kill()
    killed = database_state(home)
    journal = _sql(home / "syami.db", "SELECT state FROM publication_batches")
    assert journal, f"no journal entry left by a kill at {barrier}"
    expected_state = "open" if barrier in (tb.JOURNAL_COMMITTED, tb.CHUNKS_APPENDED, tb.FILENAMES_APPENDED) \
        else "committed"
    assert [b["state"] for b in journal] == [expected_state]

    restart = SyamiChild(run, home, "restart", extra_env=BATCHED).start("session", "3600", "0")
    try:
        started = restart.wait_event("started", timeout=120)
        restart.wait_event("cycle", timeout=300)
        end = database_state(home)
    finally:
        restart.kill()
    assert started["recovery"]["journal_replayed"] == 1 and started["recovery"]["errors"] == []
    assert _sql(home / "syami.db", "SELECT * FROM publication_batches") == []
    assert _sql(home / "syami.db", "SELECT * FROM publication_items") == []
    assert end["processing_ids"] == [] and end["status"] == {"completed": 30}, end
    assert end["live_missing"] == [] and end["unadmitted_versions"] == {} and end["inconsistencies"] == []
    if expected_state == "committed":  # what the batch admitted before the kill stayed live
        assert killed["status"].get("completed", 0) >= 2


# --- in process: the journal state machine, per destination ------------------------------------------------------------
class Killed(BaseException):
    """Stands for the process being killed at a barrier."""


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV_MODE, raising=False)
    env = SearchEnv(tmp_path / "files", tmp_path / "data" / "syami.db")
    env.write("seed.txt", "seedword kalman filters estimate hidden state")
    env.index()
    return env


def _write(env, count):
    for number in range(count):
        env.write(f"doc/doc{number:03}.txt", f"uniquedoc{number:03} kalman orbit harbour violet " * 6)


def _worker(env, embedder=None):
    embedder = embedder or BagOfWordsEmbedder()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=env.db)  # type: ignore[arg-type]
    return DocumentProcessingWorker(processing_service=service, db_path=env.db, publisher="batched",
                                    bounds=Bounds(seconds=3600.0))


def _kill_at(monkeypatch, name, before=None):
    def hook(reached):
        if reached == name:
            if before is not None:
                before()
            raise Killed(name)

    monkeypatch.setattr(tb, "barrier", hook)


def _doc(env, name):
    return _sql(env.db, "SELECT * FROM documents WHERE filename = ?", (name,))[0]


def test_a_committed_batch_with_a_mixed_outcome_is_finished(env, monkeypatch):
    _write(env, 4)
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))

    def change_one():
        env.write("doc/doc001.txt", "uniquedoc001 changed while the batch was written newword")
        index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))


    def hook(reached):  # the scan lands before admission; the kill comes right after admission
        if reached == tb.WRITTEN:
            change_one()
        if reached == tb.ADMITTED:
            raise Killed(reached)

    monkeypatch.setattr(tb, "barrier", hook)
    with pytest.raises(Killed):
        _worker(env).run(batch_size=10)
    [batch] = _sql(env.db, "SELECT * FROM publication_batches")
    outcomes = {i["document_id"]: i["outcome"] for i in _sql(env.db, "SELECT * FROM publication_items")}
    assert batch["state"] == "committed" and sorted(outcomes.values()) == ["admitted"] * 3 + ["rejected"]
    store = active_store(env.db)
    changed = _doc(env, "doc001.txt")["id"]
    assert batch["batch_version"] in store.version_summary()[changed]["chunks"]  # the rejected rows are still there
    monkeypatch.undo()

    report = recover_index_state(env.db)

    assert report.journal_replayed == 1 and report.claims_released == 0
    summary = active_store(env.db).version_summary()
    assert changed not in summary  # the rejected document's batch rows are gone (it never had a live version)
    for name in ("doc000.txt", "doc002.txt", "doc003.txt"):
        document = _doc(env, name)
        assert set(summary[document["id"]]["chunks"]) == {batch["batch_version"]}
    assert _sql(env.db, "SELECT * FROM publication_batches") == []
    assert find_inconsistencies(env.db, active_store(env.db)) == []
    assert _worker(env).run(batch_size=10)["completed"] == 1 and env.search("newword").results


def test_an_open_batch_leaves_nothing_live_and_is_processed_again(env, monkeypatch):
    _write(env, 3)
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))
    _kill_at(monkeypatch, tb.FILENAMES_APPENDED)
    with pytest.raises(Killed):
        _worker(env).run(batch_size=10)
    [batch] = _sql(env.db, "SELECT * FROM publication_batches")
    assert batch["state"] == "open"
    monkeypatch.undo()
    report = recover_index_state(env.db)
    assert report.journal_replayed == 1 and report.claims_released == 3
    summary = active_store(env.db).version_summary()
    for name in ("doc000.txt", "doc001.txt", "doc002.txt"):
        assert _doc(env, name)["id"] not in summary and _doc(env, name)["processing_status"] == "pending"
    assert _worker(env).run(batch_size=10)["completed"] == 3
    assert find_inconsistencies(env.db, active_store(env.db)) == []


class ModelB(BagOfWordsEmbedder):
    model_id = "model-B"


@pytest.mark.parametrize("barrier", [tb.FILENAMES_APPENDED, tb.ADMITTED])
def test_a_building_batch_is_finished_against_the_build_index(env, monkeypatch, barrier):
    _write(env, 3)
    env.index()
    active_before = active_store(env.db).version_summary()
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    monkeypatch.setenv(ENV_MODE, "batched")
    build = start_rebuild(env.db)
    embedder = ModelB()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=env.db)  # type: ignore[arg-type]
    real_barrier = tb.barrier
    _kill_at(monkeypatch, barrier)
    with pytest.raises(Killed):
        build_step(env.db, service)
    [batch] = _sql(env.db, "SELECT * FROM publication_batches")
    assert (batch["mode"], batch["index_id"]) == ("building", build.id)
    monkeypatch.setattr(tb, "barrier", real_barrier)

    report = recover_index_state(env.db)

    assert report.journal_replayed == 1
    assert active_store(env.db).version_summary() == active_before  # never the active index
    build_store = open_store(index_in_state(env.db, "building"))
    items = {i["document_id"]: i for i in _sql(env.db, "SELECT * FROM rebuild_items WHERE index_id = ?", (build.id,))}
    summary = build_store.version_summary()
    for document_id, item in items.items():
        rows = summary.get(document_id, {"chunks": {}, "filenames": {}})
        if item["status"] == "done":  # admitted before the kill: exactly its version remains
            assert set(rows["filenames"]) == {item["filename_version"]}
        else:  # open batch: nothing of it remains, the item is still due
            assert set(rows["filenames"]) == set()
    assert build_step(env.db, service)["failed"] == 0
    assert {i["status"] for i in _sql(env.db, "SELECT status FROM rebuild_items WHERE index_id = ?",
                                      (build.id,))} == {"done"}


def test_a_batch_of_an_abandoned_build_is_dropped(env, monkeypatch):
    _write(env, 2)
    env.index()
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    monkeypatch.setenv(ENV_MODE, "batched")
    start_rebuild(env.db)
    embedder = ModelB()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=env.db)  # type: ignore[arg-type]
    real_barrier = tb.barrier
    _kill_at(monkeypatch, tb.CHUNKS_APPENDED)
    with pytest.raises(Killed):
        build_step(env.db, service)
    monkeypatch.setattr(tb, "barrier", real_barrier)
    index_rebuild.abandon_build(env.db)
    report = recover_index_state(env.db)
    assert report.journal_replayed == 1 and report.journal_kept == 0
    assert _sql(env.db, "SELECT * FROM publication_batches") == []


def test_an_index_that_cannot_be_opened_keeps_its_journal_entry(env, monkeypatch):
    _write(env, 2)
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))
    _kill_at(monkeypatch, tb.CHUNKS_APPENDED)
    with pytest.raises(Killed):
        _worker(env).run(batch_size=10)
    monkeypatch.undo()
    real_open = index_registry.open_store

    def unreadable(record, **options):
        raise OSError("injected: the index folder cannot be read")

    monkeypatch.setattr(index_registry, "open_store", unreadable)
    report = recover_index_state(env.db, repair_fulltext=False)
    assert report.journal_kept == 1 and report.journal_replayed == 0
    assert len(_sql(env.db, "SELECT * FROM publication_batches")) == 1  # kept for the next start
    monkeypatch.setattr(index_registry, "open_store", real_open)
    assert recover_index_state(env.db).journal_replayed == 1
    assert _sql(env.db, "SELECT * FROM publication_batches") == []
