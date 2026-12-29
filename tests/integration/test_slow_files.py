"""A file whose text takes long is read alongside the others, never before them; it can be skipped and read after all;
closing or an approved change never waits for it. Real worker, SQLite, LanceDB and extraction processes."""
import threading
import time

import pytest

from syami.application import overview
from syami.application.documents import activity, processing, worker as working
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.documents import isolation
from tests.search_env import BagOfWordsEmbedder


@pytest.fixture
def reading(tmp_path, monkeypatch):
    """Files, and a worker over them whose slow files count as slow after 0.3 s."""
    monkeypatch.setattr(working, "SLOW_FILE_SECONDS", 0.3)
    monkeypatch.setattr(isolation, "SLOW_FILE_SECONDS", 0.3)
    root, db = tmp_path / "files", tmp_path / "data" / "syami.db"
    root.mkdir()
    pool = isolation.ExtractorPool(2, factory=lambda: isolation.IsolatedExtractor(30, target="tests.extraction_targets:behave"))
    embedder = BagOfWordsEmbedder()
    service = processing.DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens), embedder=embedder,
                                                   db_path=db, isolated_extractor=pool)  # type: ignore[arg-type]
    worker = working.DocumentProcessingWorker(processing_service=service, db_path=db, publisher="batched")  # as the app runs it
    order: list[str] = []
    begin = activity.begin
    monkeypatch.setattr(activity, "begin", lambda path, *a: (order.append(path.rsplit("\\", 1)[-1]), begin(path, *a))[1])

    class Reading:
        def __init__(self):
            self.db, self.root, self.worker, self.service, self.order = db, root, worker, service, order

        def files(self, *names):
            for name in names:
                (root / name).write_text(f"text of {name}" * (30 if name.startswith("book") else 1), encoding="utf-8")
            ensure_registry(db)
            index_directory(str(root), db_path=db, vector_store=active_store(db))

        def rows(self):
            connection = get_connection(db)
            try:
                return {r["filename"]: r for r in connection.execute(
                    "SELECT id, filename, processing_status, attempt_count, content_state_reason FROM documents")}
            finally:
                connection.close()

    yield Reading()
    activity._aside.clear(), activity._skipped.clear(), activity._for_last.clear(), activity.end()
    service.stop_when(lambda: True)  # no waiting for a file that hangs
    pool.close()


def drain(reading, stop=None, seconds=30):
    deadline = time.monotonic() + seconds
    while reading.worker.run_once(batch_size=10, keep_buffer=True)["claimed"] and not (stop is not None and stop.is_set()):
        assert time.monotonic() < deadline
    reading.worker.flush("stop" if stop is not None and stop.is_set() else "cycle_end")


def test_the_other_files_do_not_wait_for_a_slow_one(reading):
    reading.files("held.txt", "x1.txt", "x2.txt", "x3.txt")
    runner = threading.Thread(target=drain, args=(reading,), daemon=True)
    runner.start()
    deadline = time.monotonic() + 20
    while len(reading.order) < 3:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert sorted(reading.order) == ["x1.txt", "x2.txt", "x3.txt"]
    (reading.root / "held.txt.go").write_text("", encoding="utf-8")
    runner.join(20)
    assert reading.order[-1] == "held.txt" and len(reading.order) == 4
    assert {r["processing_status"] for r in reading.rows().values()} == {"completed"}
    assert activity.current() is None and not activity._aside


def test_a_slow_file_that_is_all_there_is_left_is_named_and_put_down_at_once(reading):
    reading.files("hang.txt", "x1.txt")
    stop = threading.Event()
    reading.service.stop_when(stop.is_set)
    runner = threading.Thread(target=drain, args=(reading, stop), daemon=True)
    runner.start()
    deadline = time.monotonic() + 20
    while "x1.txt" not in reading.order or (now := activity.current()) is None or now.filename != "hang.txt":
        assert time.monotonic() < deadline
        time.sleep(0.02)
    began = time.monotonic()
    stop.set()  # Syami closes, or an approved change comes first
    runner.join(10)
    assert not runner.is_alive() and time.monotonic() - began < 5
    rows = reading.rows()
    assert rows["x1.txt"]["processing_status"] == "completed"
    assert (rows["hang.txt"]["processing_status"], rows["hang.txt"]["attempt_count"]) == ("pending", 0)
    assert activity.current() is None and not activity._aside


def test_a_skipped_file_is_found_by_name_and_read_after_all_when_asked(reading, monkeypatch):
    monkeypatch.setattr(activity, "LONG_READ_SECONDS", 0.5)
    reading.files("hang.txt", "x1.txt")
    runner = threading.Thread(target=drain, args=(reading,), daemon=True)
    runner.start()
    deadline = time.monotonic() + 20
    slow = activity.slow_files()
    while [r.filename for r in slow] != ["hang.txt"]:  # on a busy computer x1 is slow for a moment, too
        assert time.monotonic() < deadline
        time.sleep(0.02)
        slow = activity.slow_files()
    activity.skip(slow[0].document_id)  # listed once, though it is both waited for and set aside
    runner.join(10)
    assert not runner.is_alive() and not activity.slow_files()
    row = reading.rows()["hang.txt"]
    assert (row["processing_status"], row["content_state_reason"]) == ("completed", "skipped")
    activity.skip(row["id"], False)
    assert overview.read_again(reading.db, [row["id"], reading.rows()["x1.txt"]["id"]]) and \
        [n for n, r in reading.rows().items() if r["processing_status"] == "pending"] == ["hang.txt"]


def test_a_long_file_comes_after_all_the_others(reading, monkeypatch):
    monkeypatch.setattr(working, "LONG_TEXT_CHARS", 200)
    monkeypatch.setattr(working, "SLOW_FILE_SECONDS", 20.0)  # long, not slow
    reading.files("book a.txt", "book b.txt", *(f"x{i:02}.txt" for i in range(25)))  # claimed in three batches
    assert reading.worker.run_once(batch_size=10, keep_buffer=True)["claimed"]
    assert set(activity.kept_for_last().values()) == {"book a.txt", "book b.txt"} and len(reading.order) == 8
    ready_before = []  # what could be searched when a long file began
    prepare = reading.service.prepare_claim
    monkeypatch.setattr(reading.service, "prepare_claim", lambda i, claim: (ready_before.append(sum(
        r["processing_status"] == "completed" for r in reading.rows().values())), prepare(i, claim))[1])
    drain(reading)
    assert sorted(reading.order[-2:]) == ["book a.txt", "book b.txt"] and len(reading.order) == 27
    assert ready_before[-2] == 25
    rows = reading.rows()
    assert {(r["processing_status"], r["attempt_count"]) for r in rows.values()} == {("completed", 0)}
    assert not activity.kept_for_last() and not reading.worker._due


def test_long_files_alone_are_read_without_going_round(reading, monkeypatch):
    monkeypatch.setattr(working, "LONG_TEXT_CHARS", 200)
    monkeypatch.setattr(working, "SLOW_FILE_SECONDS", 20.0)  # long, not slow
    reading.files("book a.txt", "book b.txt")
    assert reading.worker.run_once(batch_size=10, keep_buffer=True)["claimed"] == 2 and len(reading.order) == 2


def test_a_long_file_kept_for_last_can_leave_meanwhile(reading, monkeypatch):
    monkeypatch.setattr(working, "LONG_TEXT_CHARS", 200)
    monkeypatch.setattr(working, "SLOW_FILE_SECONDS", 20.0)  # long, not slow
    reading.files("book a.txt", *(f"x{i:02}.txt" for i in range(12)))
    reading.worker.run_once(batch_size=10, keep_buffer=True)
    (kept,) = activity.kept_for_last()
    (reading.root / "book a.txt").unlink()
    index_directory(str(reading.root), db_path=reading.db, vector_store=active_store(reading.db))
    assert overview.still_listed(reading.db, [kept]) == []
    drain(reading)
    assert "book a.txt" not in reading.order and not activity.kept_for_last()


def test_a_file_that_ran_out_of_time_has_a_longer_second_try_after_the_others(reading, monkeypatch):
    for extractor in reading.service._isolated_extractor._extractors:
        extractor._timeout = 1.0
    reading.files("held.txt", "x1.txt")
    drain(reading)
    row = reading.rows()["held.txt"]
    assert (row["processing_status"], row["attempt_count"], row["content_state_reason"]) == ("failed", 1, "timeout")
    reading.files(*(f"y{i:02}.txt" for i in range(12)))
    connection = get_connection(reading.db)
    connection.execute("UPDATE documents SET next_attempt_at = 1 WHERE filename = 'held.txt'")
    connection.commit(), connection.close()
    runner = threading.Thread(target=drain, args=(reading,), daemon=True)
    runner.start()
    time.sleep(4)  # well past the first limit
    assert sum(n.startswith("y") for n in reading.order) == 12 and reading.rows()["held.txt"]["processing_status"] == "processing"
    reading.files("new.txt")  # what arrives meanwhile doesn't wait for it either
    deadline = time.monotonic() + 15
    while "new.txt" not in reading.order:
        assert time.monotonic() < deadline
        time.sleep(0.05)
    (reading.root / "held.txt.go").write_text("", encoding="utf-8")
    runner.join(20)
    row = reading.rows()["held.txt"]
    assert not runner.is_alive() and (row["processing_status"], row["attempt_count"]) == ("completed", 0)


def test_a_new_folder_is_looked_through_between_two_parts_of_a_long_file(tmp_path):
    from syami.application import workspaces as ws

    (tmp_path / "new").mkdir()
    (tmp_path / "new" / "a.txt").write_text("a", encoding="utf-8")
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    ws.create_workspace(db, "New", [str(tmp_path / "new")])
    ws.sync_scan_scopes(db, None, remove=False)
    scheduler = DocumentProcessingScheduler(db_path=db, embedder=BagOfWordsEmbedder())
    scheduler._first_looks()
    connection = get_connection(db)
    try:
        assert [r["filename"] for r in connection.execute("SELECT filename FROM documents")] == ["a.txt"]
    finally:
        connection.close()
