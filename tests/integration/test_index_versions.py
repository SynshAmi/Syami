"""Index versioning (S4 M3b; D-050): in-place reprocessing for compatible changes, a separate
index for model or layout changes, validation, switch, interruption and retention."""
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path

import numpy as np
import pyarrow as pa
import pytest

from syami.application import index_rebuild, index_registry
from syami.application.consistency import find_inconsistencies
from syami.application.documents import processing
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.lifecycle import MAX_ATTEMPTS
from syami.application.documents.processing import DocumentProcessingService, IncompatibleIndex, queue_outdated
from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_rebuild import (
    SwitchRefused,
    abandon_build,
    build_step,
    maintain_indexes,
    start_rebuild,
    switch_to_build,
    validate_build,
)
from syami.application.index_registry import (
    IndexRegistryError,
    active_store,
    discard_previous,
    ensure_registry,
    index_in_state,
    list_indexes,
)
from syami.application.indexing import index_directory
from syami.application.search.admission import admit_chunks
from syami.infrastructure.database.db import get_connection
from tests.vector_records import chunk_record


class SimulatedCrash(BaseException):
    pass


def active(db):
    store = active_store(db)
    assert store is not None, "no active index"
    return store


class FakeEmbedder:
    def __init__(self, model_id):
        self.model_id = model_id

    def count_tokens(self, text):
        return len(text.split())

    def embed_text(self, text):
        seed = int(hashlib.sha256(f"{self.model_id}:{text}".encode()).hexdigest()[:8], 16)
        v = np.random.default_rng(seed).standard_normal(384).astype("float32")
        return (v / np.linalg.norm(v)).tolist()

    def embed_chunks(self, texts):
        return [self.embed_text(t) for t in texts]


@dataclass
class Env:
    root: Path
    db: Path

    def service(self, model="all-MiniLM-L6-v2"):
        embedder = FakeEmbedder(model)
        return DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                         embedder=embedder, db_path=self.db)  # type: ignore[arg-type]

    def scan(self):
        index_directory(str(self.root), db_path=self.db, vector_store=active(self.db))

    def process(self, model="all-MiniLM-L6-v2"):
        DocumentProcessingWorker(processing_service=self.service(model), db_path=self.db).run(batch_size=10)

    def documents(self):
        connection = get_connection(self.db)
        try:
            return {row["filename"]: dict(row) for row in connection.execute("SELECT * FROM documents")}
        finally:
            connection.close()

    def admitted(self, token, store=None):
        store = store or active(self.db)
        connection = get_connection(self.db)
        try:
            return admit_chunks(store.search_chunks_lexical(token, limit=50), connection).rows
        finally:
            connection.close()

    def set(self, sql, *args):
        with get_connection(self.db) as connection:
            connection.execute(sql, args)


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "notes.txt").write_text("kalman filters estimate hidden state\nalphaword is here", encoding="utf-8")
    (root / "other.txt").write_text("raft consensus elects a leader\nbetaword is here", encoding="utf-8")
    environment = Env(root, tmp_path / "syami.db")
    ensure_registry(environment.db)
    environment.scan()
    environment.process()
    assert environment.admitted("alphaword") and environment.admitted("betaword")
    return environment


@pytest.fixture
def new_model(monkeypatch):
    """The code now uses a different embedding model, so the active index is incompatible."""
    spec = (index_registry.CURRENT_SPEC[0], "model-B")
    monkeypatch.setattr(index_registry, "CURRENT_SPEC", spec)
    monkeypatch.setattr(index_rebuild, "CURRENT_SPEC", spec)
    return "model-B"


# --- compatible changes: in-place reprocessing --------------------------------------------------------

def test_registry_adopts_the_existing_folder_as_the_active_index(env):
    [record] = list_indexes(env.db)
    assert (record.state, record.directory.name, record.is_current) == ("active", "lancedb", True)


def test_queueing_after_a_pipeline_change_works_page_by_page(env, monkeypatch):
    """S8: queue_outdated commits one page of ids at a time; every page is covered, whatever the page size."""
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", 3)
    monkeypatch.setattr(processing, "QUEUE_PAGE", 1)
    assert queue_outdated(env.db) == 2
    assert {d["processing_status"] for d in env.documents().values() if d["extension"] == ".txt"} == {"pending"}


def test_pipeline_change_reprocesses_in_place_and_stays_searchable(env, monkeypatch):
    before = env.documents()["notes.txt"]
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", 3)
    assert queue_outdated(env.db) == 2
    queued = env.documents()["notes.txt"]
    assert queued["processing_status"] == "pending" and queued["content_state"] == "content_indexed"
    assert env.admitted("alphaword")  # old rows stay live while queued
    env.process()
    after = env.documents()["notes.txt"]
    assert after["indexed_pipeline"] == processing.pipeline_version(".txt")
    assert after["indexed_chunk_version"] != before["indexed_chunk_version"]
    assert env.admitted("alphaword") and find_inconsistencies(env.db, active(env.db)) == []
    assert queue_outdated(env.db) == 0


def test_failed_reprocess_keeps_the_previous_content_searchable(env, monkeypatch):
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", 3)
    queue_outdated(env.db)
    service = env.service()

    def broken(*args, **kwargs):
        raise RuntimeError("new extractor bug")

    monkeypatch.setattr(service._processors[".txt"], "process", broken)
    DocumentProcessingWorker(processing_service=service, db_path=env.db).run(batch_size=10)
    row = env.documents()["notes.txt"]
    assert row["processing_status"] == "failed" and row["content_state"] == "content_indexed"
    assert env.admitted("alphaword")  # unchanged file: the old rows are still correct (D-050)


def test_crash_during_reprocess_leaves_exactly_one_live_version(env, monkeypatch):
    monkeypatch.setitem(processing.EXTRACTOR_VERSIONS, "text", 3)
    queue_outdated(env.db)
    store = active(env.db)
    service = env.service()
    service._vector_store = store
    worker = DocumentProcessingWorker(processing_service=service, db_path=env.db)
    # The write step of either publisher (G1.5): one document's write, or a batch's chunk append.
    step = "append_rows" if worker.publisher_mode == "batched" else "write_document"
    original = getattr(store, step)

    def crash_after_write(*args, **kwargs):
        original(*args, **kwargs)
        raise SimulatedCrash()

    monkeypatch.setattr(store, step, crash_after_write)
    with pytest.raises(SimulatedCrash):
        worker.run(batch_size=10)
    assert len(store.search_chunks_lexical("alphaword")) == 2  # both versions are stored...
    assert len(env.admitted("alphaword")) == 1  # ...exactly one is valid


def test_embedder_of_another_model_never_writes_into_the_index(env):
    env.set("UPDATE documents SET processing_status = 'pending'")
    service = env.service(model="model-B")
    with pytest.raises(IncompatibleIndex):
        service.process_document(env.documents()["notes.txt"]["id"])
    assert env.documents()["notes.txt"]["content_state"] == "content_indexed"


# --- incompatible changes: a separate index --------------------------------------------------------------

def test_build_leaves_the_active_index_and_document_state_untouched(env, new_model):
    active_before = active(env.db).version_summary()
    state_before = env.documents()
    build = start_rebuild(env.db)
    stats = build_step(env.db, env.service(new_model))
    assert stats["done"] == 2 and build.directory.exists() and build.directory != active(env.db)._db_path
    assert active(env.db).version_summary() == active_before
    assert env.documents() == state_before
    assert env.admitted("alphaword")  # still served by the old index


def test_a_build_stops_between_files_and_continues_later(env, new_model):
    """Syami closing (or a pause) during a rebuild waits for one file, not for the whole index."""
    service, read, allowed = env.service(new_model), [], [True]
    prepare = service.prepare

    def counted(document, *args, **kwargs):
        read.append(document["filename"])
        allowed[0] = False  # asked to stop while the first file is being built
        return prepare(document, *args, **kwargs)

    service.prepare = counted
    status = maintain_indexes(env.db, service, proceed=lambda: allowed[0], will_yield=lambda: not allowed[0])
    assert status["state"] == "building" and status["built"]["stopped"] and len(read) == 1
    assert status["built"]["done"] == 1 and env.admitted("alphaword")  # published; the old index still serves
    service.prepare = prepare
    assert maintain_indexes(env.db, service)["state"] == "switched"


def test_a_file_left_out_during_a_build_is_not_read_for_it(env, new_model):
    service, read = env.service(new_model), []
    prepare = service.prepare

    def excludes_the_rest(document, *args, **kwargs):
        read.append(document["filename"])
        env.set("UPDATE documents SET deleted_at = 1 WHERE id != ?", document["id"])  # as an exclusion does
        return prepare(document, *args, **kwargs)

    service.prepare = excludes_the_rest
    assert maintain_indexes(env.db, service)["state"] == "switched"
    assert len(read) == 1


def test_switch_after_validation(env, new_model):
    start_rebuild(env.db)
    build_step(env.db, env.service(new_model))
    report = validate_build(env.db)
    assert report.ready and report.content_loss == [] and report.problems == []
    old = index_in_state(env.db, "active")
    new = switch_to_build(env.db)
    previous = index_in_state(env.db, "previous")
    assert previous is not None and old is not None and previous.id == old.id and previous.directory.exists()
    assert new.model_id == "model-B" and index_in_state(env.db, "building") is None
    store = active(env.db)
    assert store._db_path == new.directory and store.model_id == "model-B"
    assert env.admitted("alphaword") and find_inconsistencies(env.db, store) == []
    assert not index_rebuild.rebuild_needed(env.db)


def test_maintain_indexes_builds_and_switches_when_clean(env, new_model):
    assert maintain_indexes(env.db, env.service(new_model))["state"] == "switched"
    assert active(env.db).model_id == "model-B" and env.admitted("betaword")


def test_files_changed_or_deleted_during_the_build_are_handled_before_the_switch(env, new_model):
    start_rebuild(env.db)
    build_step(env.db, env.service(new_model))
    (env.root / "notes.txt").write_text("kalman filters estimate hidden state\ngammaword replaced it", encoding="utf-8")
    (env.root / "other.txt").unlink()
    env.scan()
    assert not validate_build(env.db).ready  # the changed file must be rebuilt first
    build_step(env.db, env.service(new_model))
    switch_to_build(env.db)
    assert env.admitted("gammaword") and env.admitted("alphaword") == []
    assert all(r["document_id"] != 2 for r in env.admitted("betaword"))


def test_failed_build_waits_then_requires_a_decision_and_the_old_index_stays_usable(env, new_model, monkeypatch):
    service = env.service(new_model)
    real = service._processors[".txt"].process

    def fail_for_notes(document_id, source_path):
        if source_path.endswith("notes.txt"):
            raise RuntimeError("cannot extract")
        return real(document_id=document_id, source_path=source_path)

    monkeypatch.setattr(service._processors[".txt"], "process", fail_for_notes)
    assert maintain_indexes(env.db, service)["state"] == "building"  # retries remain: not switched
    env.set("UPDATE rebuild_items SET attempt_count = 5")  # retries exhausted
    status = maintain_indexes(env.db, service)
    assert status["state"] == "awaiting_decision" and status["content_loss"] == [env.documents()["notes.txt"]["id"]]
    with pytest.raises(SwitchRefused):
        switch_to_build(env.db)
    assert active(env.db).model_id == "all-MiniLM-L6-v2" and env.admitted("alphaword")
    with pytest.raises(TypeError):
        switch_to_build(env.db, accept_content_loss=True)  # type: ignore[arg-type]  # must name the files
    switch_to_build(env.db, accept_content_loss=status["content_loss"])  # the owner's explicit decision
    notes = env.documents()["notes.txt"]
    assert notes["content_state"] == "metadata_only" and notes["content_state_reason"] == "rebuild_failed"
    assert env.admitted("betaword") and index_in_state(env.db, "previous") is not None


def _make_unavailable(service, monkeypatch, *names):
    """Simulate files on an unplugged drive: opening them fails as Windows reports it."""
    real = service._processors[".txt"].process

    def process(document_id, source_path):
        if Path(source_path).name in names:
            raise FileNotFoundError(2, "The system cannot find the path specified", source_path)
        return real(document_id=document_id, source_path=source_path)

    monkeypatch.setattr(service._processors[".txt"], "process", process)
    return lambda: monkeypatch.setattr(service._processors[".txt"], "process", real)


def test_unavailable_searchable_file_needs_a_decision_and_uses_no_attempts(env, new_model, monkeypatch):
    service = env.service(new_model)
    _make_unavailable(service, monkeypatch, "notes.txt")
    notes_id = env.documents()["notes.txt"]["id"]
    status = {}
    for _ in range(MAX_ATTEMPTS + 1):  # however many cycles pass, it is never built, failed or given up on
        status = maintain_indexes(env.db, service)
    assert status["state"] == "awaiting_decision" and status["content_loss"] == [notes_id]
    assert status["loss_reasons"] == {notes_id: "unavailable"} and status["unavailable"] == 1
    assert "could not be read" in status["consequences"][0] and "name and metadata only" in status["consequences"][0]
    with get_connection(env.db) as connection:
        item = connection.execute("SELECT * FROM rebuild_items WHERE document_id = ?", (notes_id,)).fetchone()
    assert (item["status"], item["attempt_count"], item["chunk_version"]) == ("unavailable", 0, None)
    # Without a decision nothing switches, and the old index keeps serving the file's content.
    with pytest.raises(SwitchRefused) as refused:
        switch_to_build(env.db)
    assert refused.value.report.content_loss == [notes_id]
    assert active(env.db).model_id == "all-MiniLM-L6-v2" and env.admitted("alphaword")
    assert env.documents()["notes.txt"]["content_state"] == "content_indexed"


def test_accepted_unavailable_file_is_never_recorded_as_indexed_and_recovers_later(env, new_model, monkeypatch):
    service = env.service(new_model)
    restore = _make_unavailable(service, monkeypatch, "notes.txt")
    notes_id = env.documents()["notes.txt"]["id"]
    status = maintain_indexes(env.db, service)
    switch_to_build(env.db, accept_content_loss=status["content_loss"])
    notes = env.documents()["notes.txt"]
    assert (notes["content_state"], notes["content_state_reason"], notes["processing_status"]) == (
        "metadata_only", "rebuild_unavailable", "pending")
    assert notes["indexed_content_hash"] is None and notes["indexed_chunk_version"] is None
    assert notes["indexed_filename_version"] is None and notes["indexed_pipeline"] is None
    assert active(env.db).model_id == "model-B" and env.admitted("alphaword") == [] and env.admitted("betaword")
    assert index_in_state(env.db, "previous") is not None  # the old index is kept

    # Still unplugged: normal processing waits for it without using attempts.
    worker = DocumentProcessingWorker(processing_service=service, db_path=env.db)
    worker.run()
    notes = env.documents()["notes.txt"]
    assert (notes["processing_status"], notes["attempt_count"]) == ("failed", 0)
    assert (notes["content_state"], notes["content_state_reason"]) == ("metadata_only", "source_unavailable")
    assert notes["next_attempt_at"] > notes["processed_at"] + 30 * 60

    # The drive returns: the next due attempt indexes it into the new index.
    restore()
    env.set("UPDATE documents SET next_attempt_at = 0 WHERE id = ?", notes_id)
    worker.run()
    notes = env.documents()["notes.txt"]
    assert notes["content_state"] == "content_indexed" and [r["document_id"] for r in env.admitted("alphaword")] == [notes_id]
    assert find_inconsistencies(env.db, active(env.db)) == []


def test_a_decision_covers_only_the_files_it_names(env, new_model, monkeypatch):
    service = env.service(new_model)
    _make_unavailable(service, monkeypatch, "notes.txt")
    seen = maintain_indexes(env.db, service)["content_loss"]  # the owner looks: one file
    _make_unavailable(service, monkeypatch, "notes.txt", "renamed.txt")
    os.rename(env.root / "other.txt", env.root / "renamed.txt")
    env.scan()  # other.txt was renamed (its content stays searchable), so it is rebuilt: unavailable
    build_step(env.db, service)
    with pytest.raises(SwitchRefused) as refused:
        switch_to_build(env.db, accept_content_loss=seen)
    assert "without an accepted decision" in str(refused.value)
    assert active(env.db).model_id == "all-MiniLM-L6-v2" and env.admitted("alphaword")


def test_drive_returning_before_the_decision_switches_without_loss(env, new_model, monkeypatch):
    service = env.service(new_model)
    restore = _make_unavailable(service, monkeypatch, "notes.txt")
    assert maintain_indexes(env.db, service)["state"] == "awaiting_decision"
    restore()  # the drive is plugged back in
    assert maintain_indexes(env.db, service)["state"] == "switched"
    notes = env.documents()["notes.txt"]
    assert notes["content_state"] == "content_indexed" and notes["indexed_content_hash"] == notes["content_hash"]
    assert env.admitted("alphaword") and active(env.db).model_id == "model-B"


def test_unavailable_file_with_nothing_to_lose_does_not_block_the_switch(env, new_model, monkeypatch):
    env.set("UPDATE documents SET content_state = 'metadata_only', content_state_reason = 'extraction_failed' "
            "WHERE filename = 'notes.txt'")
    service = env.service(new_model)
    _make_unavailable(service, monkeypatch, "notes.txt")
    status = maintain_indexes(env.db, service)
    assert status["state"] == "switched"
    notes = env.documents()["notes.txt"]
    assert (notes["content_state"], notes["content_state_reason"], notes["indexed_content_hash"]) == (
        "metadata_only", "rebuild_unavailable", None)


def test_normal_processing_of_an_unavailable_file_uses_no_attempts(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    (root / "a.txt").write_text("alphaword", encoding="utf-8")
    db = tmp_path / "s.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active(db))
    embedder = FakeEmbedder("all-MiniLM-L6-v2")
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db)  # type: ignore[arg-type]
    (root / "a.txt").unlink()  # gone between the scan and processing (e.g. the drive was unplugged)
    for _ in range(MAX_ATTEMPTS + 2):
        with get_connection(db) as connection:
            connection.execute("UPDATE documents SET next_attempt_at = 0 WHERE processing_status = 'failed'")
        DocumentProcessingWorker(processing_service=service, db_path=db).run()
    with get_connection(db) as connection:
        row = connection.execute("SELECT * FROM documents").fetchone()
    assert (row["processing_status"], row["attempt_count"], row["content_state_reason"]) == (
        "failed", 0, "source_unavailable")


def test_validation_failure_refuses_the_switch(env, new_model):
    build = start_rebuild(env.db)
    build_step(env.db, env.service(new_model))
    index_registry.open_store(build).delete_document(env.documents()["notes.txt"]["id"])  # built rows lost
    report = validate_build(env.db)
    assert not report.ready and any("missing" in p for p in report.problems)
    with pytest.raises(SwitchRefused):
        switch_to_build(env.db)
    assert active(env.db).model_id == "all-MiniLM-L6-v2" and env.admitted("alphaword")


def test_interrupted_switch_changes_nothing_and_can_be_retried(env, new_model, monkeypatch):
    start_rebuild(env.db)
    build_step(env.db, env.service(new_model))
    state_before = env.documents()
    real_connect = get_connection

    class CrashMidSwitch:
        def __init__(self, connection):
            self._connection, self._updates = connection, 0

        def execute(self, sql, *args):
            if sql.lstrip().startswith("UPDATE documents SET processing_status"):
                self._updates += 1
                if self._updates == 2:
                    raise SimulatedCrash()
            return self._connection.execute(sql, *args)

        def __getattr__(self, name):
            return getattr(self._connection, name)

    monkeypatch.setattr(index_rebuild, "get_connection", lambda *a, **k: CrashMidSwitch(real_connect(*a, **k)))
    with pytest.raises(SimulatedCrash):
        switch_to_build(env.db)
    monkeypatch.setattr(index_rebuild, "get_connection", real_connect)
    assert active(env.db).model_id == "all-MiniLM-L6-v2" and env.documents() == state_before
    assert index_in_state(env.db, "building") is not None and env.admitted("alphaword")
    switch_to_build(env.db)
    assert active(env.db).model_id == "model-B" and env.admitted("alphaword")


def test_previous_index_is_kept_until_explicitly_discarded(env, new_model):
    maintain_indexes(env.db, env.service(new_model))
    previous = index_in_state(env.db, "previous")
    assert previous is not None and previous.directory.exists()
    maintain_indexes(env.db, env.service(new_model))  # routine cycles never delete it
    assert previous.directory.exists()
    active = index_in_state(env.db, "active")
    assert active is not None
    with pytest.raises(IndexRegistryError):
        discard_previous(env.db, active.id)  # the active index can never be discarded
    discard_previous(env.db, previous.id)
    assert not previous.directory.exists() and index_in_state(env.db, "previous") is None
    assert active.directory.exists() and env.admitted("alphaword")


def test_abandoned_build_is_removed_and_the_active_index_untouched(env, new_model):
    build = start_rebuild(env.db)
    build_step(env.db, env.service(new_model))
    abandon_build(env.db)
    assert not build.directory.exists() and index_in_state(env.db, "building") is None
    assert env.admitted("alphaword")


def test_folder_with_an_older_layout_is_kept_and_a_build_starts(tmp_path):
    import lancedb

    legacy = tmp_path / "lancedb"
    lancedb.connect(str(legacy)).create_table("chunks", data=pa.table({"document_id": [1], "title": ["old"]}))
    db = tmp_path / "syami.db"
    ensure_registry(db)
    [record] = list_indexes(db)
    assert record.state == "previous" and record.directory == legacy  # kept, not deleted or rewritten
    assert active_store(db) is None and index_rebuild.rebuild_needed(db)


def test_scheduler_pauses_processing_while_building(tmp_path):
    from syami.infrastructure.database.db import init_db

    db = tmp_path / "s.db"
    init_db(db)
    calls = []

    class Worker:
        def run(self, batch_size):
            calls.append("process")
            return {}

    scheduler = DocumentProcessingScheduler(
        worker=Worker(), db_path=db, vector_store=object(),  # type: ignore[arg-type]
        scan_function=lambda path, db_path, vector_store: None,
        reconcile_function=lambda db_path, vector_store, embedder: calls.append("reconcile"),
        index_maintenance=lambda db_path: {"state": "building"},
    )
    result = scheduler.run_cycle()
    assert calls == ["reconcile"] and result["index"]["state"] == "building"


def test_reconciler_and_admission_work_on_the_new_index_after_a_switch(env, new_model):
    maintain_indexes(env.db, env.service(new_model))
    store = active(env.db)
    store.write_document(1, None, [chunk_record(1, 0, "leftover alphaword", content_hash="x")])  # not live
    assert any(i.kind == "leftover_versions" for i in find_inconsistencies(env.db, store))
    from syami.application.reconciliation import reconcile

    reconcile(db_path=env.db, embedder=FakeEmbedder(new_model))  # resolves the active index itself
    assert find_inconsistencies(env.db, store) == [] and len(env.admitted("alphaword")) == 1


def test_a_switch_moves_name_only_rows_to_the_new_index(env, new_model):
    # D-122: an unsupported file's filename row lives in the active index; the build leaves it out, the switch
    # clears its version, and the name step writes it into the new index.
    from syami.application.documents.names import publish_name_rows, waiting_name_rows

    (env.root / "lecture_recording.mp4").write_bytes(b"\x00" * 32)
    env.scan()
    assert publish_name_rows(env.db, active(env.db), FakeEmbedder("all-MiniLM-L6-v2")) == 1
    start_rebuild(env.db)
    build_step(env.db, env.service(new_model))
    switch_to_build(env.db)
    store = active(env.db)
    assert env.documents()["lecture_recording.mp4"]["indexed_filename_version"] is None
    assert find_inconsistencies(env.db, store) == []
    assert publish_name_rows(env.db, store, FakeEmbedder(new_model)) == 1 and waiting_name_rows(env.db) == 0
    row = env.documents()["lecture_recording.mp4"]
    assert list(store.version_summary()[row["id"]]["filenames"]) == [row["indexed_filename_version"]]
    assert find_inconsistencies(env.db, store) == []
