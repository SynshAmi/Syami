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
                (root / name).write_text(f"text of {name}", encoding="utf-8")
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
    activity._aside.clear(), activity._skipped.clear(), activity.end()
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
    while not (slow := activity.slow_files()):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert [r.filename for r in slow] == ["hang.txt"]  # once, though it is both waited for and set aside
    activity.skip(slow[0].document_id)
    runner.join(10)
    assert not runner.is_alive() and not activity.slow_files()
    row = reading.rows()["hang.txt"]
    assert (row["processing_status"], row["content_state_reason"]) == ("completed", "skipped")
    activity.skip(row["id"], False)
    assert overview.read_again(reading.db, [row["id"], reading.rows()["x1.txt"]["id"]]) and \
        [n for n, r in reading.rows().items() if r["processing_status"] == "pending"] == ["hang.txt"]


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
