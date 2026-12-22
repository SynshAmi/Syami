"""The lane's fair loop (S6, SYAMI_INDEXING_PLAN_REVIEW.md §5.2, replacing the pending-first bridge): processing and
folder sweeping take turns in bounded slices; a sweep that does not finish in its slice is suspended and resumed;
folders take turns; a sweep resumed after an interruption is followed by a fresh one (revalidation)."""
import time

from syami.application import indexing
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.infrastructure.database.db import get_connection
from tests.search_env import BagOfWordsEmbedder


def make_folder(root, groups, per_group, word="text"):
    for group in range(groups):
        (root / f"g{group}").mkdir(parents=True, exist_ok=True)
        for number in range(per_group):
            (root / f"g{group}" / f"f{number}.txt").write_text(f"{word} {group} {number}", encoding="utf-8")


def rows(db, statement, parameters=()):
    connection = get_connection(db)
    try:
        return [dict(r) for r in connection.execute(statement, parameters)]
    finally:
        connection.close()


def scheduler_for(db, order, scopes, **slices):
    embedder = BagOfWordsEmbedder()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db)  # type: ignore[arg-type]
    real_prepare = service.prepare

    def prepare(*args, **kwargs):
        order.append("read")
        return real_prepare(*args, **kwargs)

    service.prepare = prepare  # type: ignore[method-assign]
    worker = DocumentProcessingWorker(processing_service=service, db_path=db, publisher="single")
    scheduler = DocumentProcessingScheduler(worker=worker, embedder=embedder, db_path=db,
                                            index_maintenance=lambda db_path: {"state": "current"},
                                            reconcile_function=lambda **kwargs: None, **slices)
    real_scan = scheduler._scan

    def scan(path, **kwargs):
        report = real_scan(path, **kwargs)
        order.append(("scan", path, report.outcome))
        return report

    scheduler._scan = scan  # type: ignore[method-assign]
    scheduler._enabled_scope_paths = lambda: [str(s) for s in scopes]  # type: ignore[method-assign]
    return scheduler


def slow_scan(monkeypatch, seconds=0.002):
    real = indexing._record_seen_file

    def slow(*args, **kwargs):
        time.sleep(seconds)
        return real(*args, **kwargs)

    monkeypatch.setattr(indexing, "_record_seen_file", slow)


def test_found_files_are_read_before_and_between_sweep_slices(tmp_path, monkeypatch):
    found, big = tmp_path / "found", tmp_path / "big"
    make_folder(found, 1, 5)
    make_folder(big, 4, 20)
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    index_directory(str(found), db_path=db, vector_store=active_store(db))  # found by an earlier session
    slow_scan(monkeypatch, 0.012)  # about a second: past the scan's first commit (BATCH_SECONDS)
    order: list = []
    result = scheduler_for(db, order, [big, found], process_slice_seconds=0.05,
                           scan_slice_seconds=0.05).run_cycle(lambda stage: True)
    assert order[0] == "read"  # what is waiting is read first: discovery is not a prerequisite
    big_runs = [o for o in order if isinstance(o, tuple) and o[1] == str(big)]
    assert len(big_runs) > 1 and big_runs[0][2] == "suspended" and big_runs[-1][2] == "completed"
    first_big, last_big = order.index(big_runs[0]), order.index(big_runs[-1])
    assert "read" in order[first_big:last_big]  # files the sweep found are read while it continues
    assert rows(db, "SELECT COUNT(*) AS n FROM documents WHERE processing_status = 'pending'")[0]["n"] == 0
    assert result["processing"]["completed"] == 5 + 4 * 20 and "stopped" not in result


def test_folders_take_turns_so_a_small_one_is_not_held_behind_a_large_sweep(tmp_path, monkeypatch):
    big, small = tmp_path / "big", tmp_path / "small"
    make_folder(big, 4, 20)
    make_folder(small, 1, 3)
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    slow_scan(monkeypatch, 0.012)
    order: list = []
    scheduler_for(db, order, [big, small], process_slice_seconds=0.02,
                  scan_slice_seconds=0.05).run_cycle(lambda stage: True)
    scans = [o for o in order if isinstance(o, tuple)]
    small_done = scans.index(("scan", str(small), "completed"))
    big_done = scans.index(("scan", str(big), "completed"))
    assert scans[0] == ("scan", str(big), "suspended") and small_done < big_done


def test_a_sweep_resumed_after_an_interruption_is_followed_by_a_fresh_one(tmp_path):
    root = tmp_path / "files"
    make_folder(root, 6, 10)
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    stops = []
    stopped = index_directory(str(root), db_path=db, vector_store=active_store(db), batch_entries=10,
                              checkpoint=lambda stage: stops.append(stage) or len(stops) < 3)  # Syami closed
    assert stopped.outcome == "stopped"
    (root / "g0" / "f0.txt").unlink()  # meanwhile, in a folder the stopped sweep had listed already
    order: list = []
    scheduler_for(db, order, [root]).run_cycle(lambda stage: True)
    scans = [o for o in order if isinstance(o, tuple)]
    assert scans == [("scan", str(root), "completed"), ("scan", str(root), "completed")]
    sessions = rows(db, "SELECT id, runs, outcome FROM scan_sessions ORDER BY id")
    assert sessions[1]["id"] == stopped.scan_id and sessions[1]["runs"] == 2
    assert len(sessions) == 3 and sessions[2]["runs"] == 1  # the revalidation sweep
    gone = rows(db, "SELECT deleted_at FROM documents WHERE path LIKE '%g0%f0.txt'")
    assert gone and gone[0]["deleted_at"] is not None  # found by the revalidation, in the same cycle


def test_stopping_the_lane_inside_a_sweep_ends_the_cycle_and_the_next_cycle_resumes(tmp_path, monkeypatch):
    root = tmp_path / "files"
    make_folder(root, 6, 10)
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    slow_scan(monkeypatch, 0.012)  # past the scan's first commit, where the lane stops it
    order: list = []
    calls: list = []
    result = scheduler_for(db, order, [root]).run_cycle(
        lambda stage: calls.append(stage) or len(calls) < 2 or stage != "scan")
    assert result["stopped"] == "scan"
    first = rows(db, "SELECT id, outcome FROM scan_sessions")
    assert len(first) == 1 and first[0]["outcome"] == "stopped"
    order.clear()
    scheduler_for(db, order, [root]).run_cycle(lambda stage: True)
    assert rows(db, "SELECT runs, outcome FROM scan_sessions WHERE id = ?", (first[0]["id"],))[0] == {
        "runs": 2, "outcome": "completed"}
    assert rows(db, "SELECT COUNT(*) AS n FROM documents WHERE processing_status = 'completed'")[0]["n"] == 60


def test_interim_work_runs_between_drain_slices_and_never_stops_the_cycle(tmp_path, monkeypatch):
    """Visual encoding (the interim work) gets its share while a long queue is read, not only after it."""
    root = tmp_path / "files"
    make_folder(root, 2, 30)
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active_store(db))  # all 60 waiting: the drain reads them
    order: list = []
    calls: list = []

    def interim(proceed):
        calls.append(proceed())
        order.append("interim")
        if len(calls) == 1:
            raise RuntimeError("an addition never breaks indexing")

    scheduler = scheduler_for(db, order, [], process_slice_seconds=0.001, scan_slice_seconds=0.05)
    scheduler._interim_work = interim
    result = scheduler.run_cycle(lambda stage: True)
    assert result["processing"]["completed"] == 60 and "stopped" not in result
    reads = [i for i, o in enumerate(order) if o == "read"]
    interims = [i for i, o in enumerate(order) if o == "interim"]
    assert len(interims) > 1 and reads[0] < interims[0] < reads[-1]  # between slices, not after the drain
    assert calls[0] is True  # its proceed allows work at the start of its share


def test_interim_work_stops_when_the_lane_must_yield(tmp_path):
    root = tmp_path / "files"
    make_folder(root, 1, 5)
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    seen: list = []
    scheduler = scheduler_for(db, [], [], process_slice_seconds=0.001, scan_slice_seconds=0.05)
    scheduler._interim_work = lambda proceed: seen.append(proceed())
    scheduler.run_cycle(lambda stage: stage != "images")
    assert seen and not any(seen)  # the checkpoint for "images" is asked; it says yield, so no encoding
