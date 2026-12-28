"""Workspace priority and product status (S7, SYAMI_INDEXING_PLAN_REVIEW.md §2.1, §5.2, §5.3, §5.6): the active
workspace goes first in reading, sweeping and folder order, but the others keep a guaranteed share; a workspace
created inside indexed folders reuses what is there; status counts each file once, says what is still being found
or rechecked, estimates from measured pace only, and an empty search says when it is not the last word."""
import io
import os
import time

import pytest

from syami.application import indexing
from syami.application import workspaces as ws
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.application.documents.worker import BACKGROUND_TURN, DocumentProcessingWorker
from syami.application.folders import list_folders
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.application.session.coordinator import SearchOutcome, SessionCoordinator, StatusOutcome
from syami.application.status import COVERAGE_KEYS, RATE_MIN_SAMPLES, index_status, processing_rate
from syami.infrastructure.database.db import get_connection
from syami.interface.console import make_console
from syami.interface.render import render
from tests.search_env import BagOfWordsEmbedder, SearchEnv


def sql(db, statement, parameters=()):
    connection = get_connection(db)
    try:
        rows = [dict(r) for r in connection.execute(statement, parameters)]
        connection.commit()
        return rows
    finally:
        connection.close()


def write_files(folder, count, word="text"):
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(count):
        (folder / f"f{number}.txt").write_text(f"{word} {number}", encoding="utf-8")


def worker_for(db):
    embedder = BagOfWordsEmbedder()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db)  # type: ignore[arg-type]
    return DocumentProcessingWorker(processing_service=service, db_path=db, publisher="single")


def rendered(outcome) -> str:
    buffer = io.StringIO()
    render(make_console(file=buffer, width=140, color_system=None), outcome)
    return buffer.getvalue()


@pytest.fixture
def two_workspaces(tmp_path):
    """`busy` (active, 40 files waiting) and `other` (5 files waiting, found after busy's, so newer)."""
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    busy, other = tmp_path / "busy", tmp_path / "other"
    write_files(busy, 40)
    write_files(other, 5)
    first = ws.create_workspace(db, "Busy", [str(busy)])
    ws.create_workspace(db, "Other", [str(other)])
    ws.sync_scan_scopes(db, active_store(db))
    ws.set_active(db, first)
    for folder in (busy, other):
        index_directory(str(folder), db_path=db, vector_store=active_store(db))
    return db, busy, other


# --- reading: the active workspace first, with a guaranteed share for the others ------------------------------

def test_the_other_workspaces_get_a_claim_turn_while_the_active_one_has_work(two_workspaces):
    db, busy, other = two_workspaces
    worker = worker_for(db)
    other_prefix = ws.folder_key(str(other)) + os.sep
    claimed = []
    for _ in range(BACKGROUND_TURN):
        claims = worker.claim_documents(1)
        claimed += [sql(db, "SELECT path FROM documents WHERE id = ?", (c.document_id,))[0]["path"] for c in claims]
    # The active workspace's files first; then a turn for the others, though busy still has plenty waiting.
    assert [path.startswith(other_prefix) for path in claimed] == [False] * (BACKGROUND_TURN - 1) + [True]


def test_a_background_turn_with_nothing_elsewhere_reads_the_active_workspace(two_workspaces):
    db, busy, other = two_workspaces
    sql(db, "UPDATE documents SET processing_status = 'completed' WHERE substr(path, 1, ?) = ?",
        (len(ws.folder_key(str(other))) + 1, ws.folder_key(str(other)) + os.sep))
    worker = worker_for(db)
    for _ in range(BACKGROUND_TURN):
        assert len(worker.claim_documents(2)) == 2  # no turn is wasted


def test_continuous_work_in_the_active_workspace_does_not_starve_the_others(two_workspaces):
    db, busy, other = two_workspaces
    worker = worker_for(db)
    other_prefix = ws.folder_key(str(other)) + os.sep
    for turn in range(4 * BACKGROUND_TURN):
        # New files keep arriving in the active workspace, so it always has the newest work waiting.
        write_files(busy / f"new{turn}", 2, word="fresh")
        index_directory(str(busy), db_path=db, vector_store=active_store(db))
        stats = worker.run_once(batch_size=1)
        assert stats["claimed"] == 1
    done_elsewhere = sql(db, "SELECT COUNT(*) AS n FROM documents WHERE substr(path, 1, ?) = ? "
                             "AND processing_status = 'completed'", (len(other_prefix), other_prefix))[0]["n"]
    assert done_elsewhere == 4  # one in every BACKGROUND_TURN batches


# --- claim order by cost (indexing performance pass, 2026-12-22) ------------------------------------------------

def _mixed_folder(folder):
    """Files found in this order (so oldest first): large data, an image, small code, a note, a PDF, large notes."""
    folder.mkdir(parents=True)
    (folder / "a_data.json").write_text("[" + ",".join(["1.25"] * 8000) + "]", encoding="utf-8")  # ~40 KB
    (folder / "b_photo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    (folder / "c_tool.py").write_text("print('small')", encoding="utf-8")
    (folder / "d_notes.md").write_text("notes " * 2000, encoding="utf-8")  # 12 KB of prose
    (folder / "e_paper.pdf").write_bytes(b"%PDF-1.4 not really")
    (folder / "f_huge.xml").write_text("x" * (1100 * 1024), encoding="utf-8")  # over 1 MiB


@pytest.mark.parametrize("window", [2000, 1])
def test_claims_take_documents_and_notes_before_images_and_large_data(tmp_path, monkeypatch, window):
    from syami.application.documents import worker as worker_module

    monkeypatch.setattr(worker_module, "CLAIM_WINDOW", window)  # 1: the per-tier folder ranges decide
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    inside, outside = tmp_path / "inside", tmp_path / "outside"
    _mixed_folder(inside)
    _mixed_folder(outside)
    active = ws.create_workspace(db, "Inside", [str(inside)])
    ws.create_workspace(db, "Outside", [str(outside)])
    ws.sync_scan_scopes(db, active_store(db))
    ws.set_active(db, active)
    for folder in (inside, outside):
        index_directory(str(folder), db_path=db, vector_store=active_store(db))
    worker = worker_for(db)
    order = []
    while claims := worker.claim_documents(1):
        row = sql(db, "SELECT path FROM documents WHERE id = ?", (claims[0].document_id,))[0]
        order.append((os.path.basename(os.path.dirname(row["path"])), os.path.basename(row["path"])))
    cost_order = ["c_tool.py", "d_notes.md", "e_paper.pdf", "b_photo.png", "a_data.json", "f_huge.xml"]
    assert [name for folder, name in order if folder == "inside"] == cost_order
    assert [name for folder, name in order if folder == "outside"] == cost_order
    # Every BACKGROUND_TURN-th claim still goes to the other workspace first (S7).
    assert [folder for folder, _ in order[:BACKGROUND_TURN]] == ["inside"] * (BACKGROUND_TURN - 1) + ["outside"]


def test_claims_defer_large_documents_and_medium_data_behind_everyday_files(tmp_path):
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    folder = tmp_path / "ws"
    folder.mkdir()
    # Discovered in worst-case order: huge PDF, medium JSON dump, medium Python, small note, image.
    (folder / "1_huge.pdf").write_bytes(b"%PDF-1.4 " + b"0" * (3 * 1024 * 1024))  # > 2 MiB -> Tier 2
    (folder / "2_dump.json").write_text("[" + ",".join(["1.25"] * 8000) + "]", encoding="utf-8")  # ~40 KB -> Tier 3
    (folder / "3_module.py").write_text("x = 1\n" * 4000, encoding="utf-8")  # ~24 KB -> Tier 2
    (folder / "4_note.md").write_text("hello world\n", encoding="utf-8")  # < 256 KiB -> Tier 0
    (folder / "5_pic.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 64)  # Image -> Tier 1
    ws.create_workspace(db, "WS", [str(folder)])
    ws.sync_scan_scopes(db, active_store(db))
    index_directory(str(folder), db_path=db, vector_store=active_store(db))

    worker = worker_for(db)
    order = []
    while claims := worker.claim_documents(1):
        row = sql(db, "SELECT path FROM documents WHERE id = ?", (claims[0].document_id,))[0]
        order.append(os.path.basename(row["path"]))

    # Tier 0 (note) -> Tier 1 (image) -> Tier 2 (huge PDF, medium Python in id order) -> Tier 3 (JSON dump)
    assert order == ["4_note.md", "5_pic.png", "1_huge.pdf", "3_module.py", "2_dump.json"]


# --- sweeping: the active workspace's folders first ------------------------------------------------------------

@pytest.fixture
def listings(monkeypatch):
    listed: list[str] = []
    real = indexing.list_directory

    def record(current, *args, **kwargs):
        listed.append(os.path.basename(current))
        return real(current, *args, **kwargs)

    monkeypatch.setattr(indexing, "list_directory", record)
    return listed


def test_a_sweep_lists_the_active_workspace_folders_first(tmp_path, listings):
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    root = tmp_path / "files"
    for name in ("a", "b", "c"):
        write_files(root / name, 2)
    write_files(root / "c" / "deep" / "semester", 3)
    write_files(root / "c" / "deep" / "semester" / "week1", 2)
    ws.create_workspace(db, "Documents", [str(root)])
    semester = ws.create_workspace(db, "Semester", [str(root / "c" / "deep" / "semester")])
    ws.set_active(db, semester)
    report = index_directory(str(root), db_path=db, vector_store=active_store(db))
    assert report.outcome == "completed"
    # The way down to Semester, then everything in it, before the rest (which is still listed: only order changes).
    assert listings[:5] == ["files", "c", "deep", "semester", "week1"]
    assert sorted(listings[5:]) == ["a", "b"]
    assert sql(db, "SELECT COUNT(*) AS n FROM documents")[0]["n"] == 2 * 3 + 3 + 2


def test_without_a_workspace_inside_the_folder_the_sweep_order_is_unchanged(tmp_path, listings):
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    root = tmp_path / "files"
    for name in ("a", "b"):
        write_files(root / name, 1)
    ws.set_active(db, ws.create_workspace(db, "Documents", [str(root)]))
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    assert listings == ["files", "a", "b"]


def test_the_folders_holding_the_active_workspace_take_the_first_sweep_turn(tmp_path):
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    first, second = tmp_path / "first", tmp_path / "second"
    write_files(first, 1)
    write_files(second / "inner", 1)
    ws.create_workspace(db, "First", [str(first)])
    inner = ws.create_workspace(db, "Inner", [str(second / "inner")])
    ws.create_workspace(db, "Second", [str(second)])
    ws.sync_scan_scopes(db, active_store(db))
    scheduler = DocumentProcessingScheduler(worker=worker_for(db), embedder=BagOfWordsEmbedder(), db_path=db)
    paths = scheduler._enabled_scope_paths()
    assert paths == [ws.folder_key(str(first)), ws.folder_key(str(second))]
    ws.set_active(db, inner)
    assert scheduler._workspace_first(paths) == [ws.folder_key(str(second)), ws.folder_key(str(first))]


# --- a workspace inside indexed folders reuses what is there ---------------------------------------------------

def test_a_nested_workspace_reuses_prepared_files_without_reading_them_again(tmp_path):
    env = SearchEnv(tmp_path / "files", tmp_path / "data" / "syami.db")
    env.write("courses/semester/notes.txt", "kalman filters estimate hidden state")
    env.write("courses/other.txt", "unrelated words")
    ensure_registry(env.db)
    documents = ws.create_workspace(env.db, "Documents", [str(env.root)])
    ws.sync_scan_scopes(env.db, active_store(env.db))
    env.index()
    before = sql(env.db, "SELECT id, claim_seq, processing_status FROM documents ORDER BY id")
    assert {row["processing_status"] for row in before} == {"completed"}

    semester = ws.create_workspace(env.db, "Semester", [str(env.root / "courses" / "semester")])
    changes = ws.sync_scan_scopes(env.db, active_store(env.db))
    ws.set_active(env.db, semester)
    assert not changes.changed  # covered already: no new folder to scan, nothing removed
    assert ws.workspace_document_count(env.db, semester) == 1  # visible at once, by membership alone
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))
    assert sql(env.db, "SELECT id, claim_seq, processing_status FROM documents ORDER BY id") == before  # no new work

    session = SessionCoordinator(env.db, embedder=env.embedder, background=False)
    session.start()
    outcome = session.handle(session.route("kalman filters"))
    assert isinstance(outcome, SearchOutcome) and outcome.result_set.workspace == "Semester"
    assert [r.document.path for r in outcome.result_set.response.results][:1] == [str(env.root / "courses" / "semester"
                                                                             / "notes.txt")]
    assert outcome.incomplete is None
    ws.remove_workspace(env.db, semester)
    assert ws.workspace_document_count(env.db, documents) == 2  # removing Semester removes visibility only


# --- status: each file once, discovery and freshness beside it, measured estimates ---------------------------

def test_status_counts_each_file_in_exactly_one_category(two_workspaces):
    db, busy, other = two_workspaces
    worker = worker_for(db)
    worker.run_once(batch_size=10)
    sql(db, "UPDATE documents SET processing_status = 'failed' WHERE id = (SELECT MAX(id) FROM documents)")
    status = index_status(db)
    assert set(status.coverage) == set(COVERAGE_KEYS)
    assert sum(status.coverage.values()) == status.files == 45
    assert status.coverage["waiting"] == status.queued and status.coverage["failed"] == status.failed == 1
    assert status.coverage["content"] == 10


def test_the_estimate_is_measured_and_ignores_idle_time(two_workspaces):
    db, busy, other = two_workspaces
    now = time.time()
    ids = [row["id"] for row in sql(db, "SELECT id FROM documents ORDER BY id")]
    assert processing_rate(get_connection(db), now) is None  # nothing measured: no estimate
    done = ids[:21]
    for position, document_id in enumerate(done):
        # One file every 2 seconds, with an hour's pause in the middle (the lane idle or paused).
        at = now - 3600 - 2 * (len(done) - position) if position < 10 else now - 2 * (len(done) - position)
        sql(db, "UPDATE documents SET processing_status = 'completed', processed_at = ? WHERE id = ?",
            (at, document_id))
    connection = get_connection(db)
    try:
        rate = processing_rate(connection, now)
    finally:
        connection.close()
    assert rate is not None and 0.1 < rate < 0.5  # about one every 2 s; the hour counts as at most 2 minutes
    status = index_status(db)
    waiting = len(ids) - len(done)
    assert status.coverage["waiting"] == waiting
    assert status.remaining_seconds == pytest.approx(waiting * 2, rel=0.05)  # and not at all in the time left


def test_the_estimate_is_measured_when_files_finish_fast_and_in_batches(tmp_path):
    """D-124: 5 files a second, published 10 at a time every 2 s (the batched publisher). The latest 50 finished
    files span only about 8 s of work, under the 10 s needed to read a pace: the estimate must look further back
    instead of disappearing while indexing is fastest (seen on a real folder: no estimate for 15 minutes)."""
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    folder = tmp_path / "many"
    write_files(folder, 300)
    ws.set_active(db, ws.create_workspace(db, "Many", [str(folder)]))
    ws.sync_scan_scopes(db, active_store(db))
    index_directory(str(folder), db_path=db, vector_store=active_store(db))
    ids = [row["id"] for row in sql(db, "SELECT id FROM documents ORDER BY id")]
    now = time.time()
    done = ids[:250]
    for position, document_id in enumerate(done):
        batch, within = divmod(position, 10)
        at = now - 2.0 * (len(done) // 10 - batch) + within * 1e-4  # one batch every 2 s, microseconds apart
        sql(db, "UPDATE documents SET processing_status = 'completed', processed_at = ? WHERE id = ?",
            (at, document_id))
    connection = get_connection(db)
    try:
        rate = processing_rate(connection, now)
    finally:
        connection.close()
    assert rate is not None and 4.0 < rate < 6.0  # about 5 files a second
    assert index_status(db).remaining_seconds == pytest.approx(50 / rate, rel=0.01)


def test_the_estimate_counts_each_kind_of_file_at_its_own_pace(tmp_path):
    """D-129 (D-124's finding): pictures were read about 20 times faster than large text files, so one blended pace
    said about an hour while reading pictures and a day while reading text. Each kind now uses its own pace."""
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    folder = tmp_path / "mixed"
    folder.mkdir()
    for number in range(260):
        (folder / f"p{number}.png").write_bytes(b"\x89PNG" + bytes(20))
    for number in range(80):
        (folder / f"t{number}.txt").write_text(f"text {number}", encoding="utf-8")
    ws.set_active(db, ws.create_workspace(db, "Mixed", [str(folder)]))
    ws.sync_scan_scopes(db, active_store(db))
    index_directory(str(folder), db_path=db, vector_store=active_store(db))
    rows = sql(db, "SELECT id, lower(extension) AS ext FROM documents ORDER BY id")
    pictures = [r["id"] for r in rows if r["ext"] == ".png"]
    texts = [r["id"] for r in rows if r["ext"] == ".txt"]
    now = time.time()
    # Done: 60 pictures, one every 0.2 s (5 a second), then 40 text files, one every 4 s (0.25 a second).
    for position, document_id in enumerate(pictures[:60]):
        sql(db, "UPDATE documents SET processing_status = 'completed', processed_at = ? WHERE id = ?",
            (now - 400 - 0.2 * (60 - position), document_id))
    for position, document_id in enumerate(texts[:40]):
        sql(db, "UPDATE documents SET processing_status = 'completed', processed_at = ? WHERE id = ?",
            (now - 4.0 * (40 - position), document_id))
    status = index_status(db)
    assert status.coverage["waiting"] == 200 + 40
    expected = 200 / 5.0 + 40 / 0.25  # 40 s of pictures + 160 s of text
    assert status.remaining_seconds == pytest.approx(expected, rel=0.1)
    progress = workspace_progress_of(db)
    assert progress.remaining_seconds == pytest.approx(expected, rel=0.1)


def workspace_progress_of(db):
    from syami.application.status import workspace_progress

    return workspace_progress(db, ws.active_workspace(db))


def test_status_shows_folders_still_being_looked_through_then_due_again(tmp_path):
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    root = tmp_path / "files"
    for name in ("a", "b", "c"):
        write_files(root / name, 3)
    ws.set_active(db, ws.create_workspace(db, "Documents", [str(root)]))
    ws.sync_scan_scopes(db, active_store(db))
    first = index_directory(str(root), db_path=db, vector_store=active_store(db), deadline=0.0, batch_entries=1)
    assert first.outcome == "suspended"
    folder = list_folders(db)[0]
    assert folder.folders_to_list > 0 and folder.last_full_check_at is None and not folder.recheck_due
    session = SessionCoordinator(db, embedder=BagOfWordsEmbedder(), background=False)
    session.start()
    text = rendered(session.handle(session.route("/status")))
    assert "still looking through 1 folder" in text and "not yet (checking now)" in text
    assert "all files are ready" not in text

    second = index_directory(str(root), db_path=db, vector_store=active_store(db))
    assert second.resumed and second.outcome == "completed"
    folder = list_folders(db)[0]
    assert folder.folders_to_list == 0 and folder.last_full_check_at is not None and folder.recheck_due
    outcome = session.handle(session.route("/status"))
    assert isinstance(outcome, StatusOutcome)
    text = rendered(outcome)
    assert "1 folder to check again for changes made during a break" in text and "(checking again soon)" in text

    third = index_directory(str(root), db_path=db, vector_store=active_store(db))  # the revalidation sweep
    assert not third.resumed and not list_folders(db)[0].recheck_due


# --- an empty search says when it is not the last word -------------------------------------------------------

def test_an_empty_search_says_what_is_still_being_prepared(tmp_path):
    env = SearchEnv(tmp_path / "files", tmp_path / "data" / "syami.db")
    env.write("notes/kalman.txt", "kalman filters estimate hidden state")
    env.index()
    session = SessionCoordinator(env.db, embedder=env.embedder, background=False)
    session.start()
    outcome = session.handle(session.route('"zebra migration"'))
    assert isinstance(outcome, SearchOutcome) and not outcome.result_set.response.results
    assert outcome.incomplete is None  # everything is prepared: an empty result is the answer

    env.write("notes/later.txt", "zebra migration routes")
    index_directory(str(env.root), db_path=env.db, vector_store=active_store(env.db))  # found, not yet read
    outcome = session.handle(session.route('"zebra migration"'))
    assert isinstance(outcome, SearchOutcome) and not outcome.result_set.response.results  # its name doesn't match
    assert outcome.incomplete == (1, False)
    assert "1 file here is still being read" in rendered(outcome)


def test_a_small_workspace_gets_an_estimate_after_a_few_files(tmp_path):
    """D-131: 23 files at about one a second. With 6 finished the pace is known (before, 20 files and 10 s of work
    were needed, so a workspace this small said "estimating time…" almost to the end)."""
    from syami.infrastructure.database.db import init_db

    db = tmp_path / "small.db"
    init_db(db)
    now = time.time()
    connection = get_connection(db)
    try:
        for n in range(23):
            connection.execute(
                "INSERT INTO documents (path, filename, extension, size, created_at, modified_at, processing_status, "
                "processed_at) VALUES (?, ?, '.txt', 10, 0, 0, ?, ?)",
                (f"C:\\\\w\\\\f{n}.txt", f"f{n}.txt", "completed" if n < 6 else "pending",
                 now - (6 - n) if n < 6 else None))
        connection.commit()
        rate = processing_rate(connection, now)
        assert rate is not None and 0.5 < rate < 2.0
        two = processing_rate(connection, now, (".pdf",))
        assert two is None  # no PDF finished: that kind has no pace of its own yet
    finally:
        connection.close()
