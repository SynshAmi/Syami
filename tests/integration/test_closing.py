"""Leaving while files are being prepared: the question (go on in the background, or stay), the hidden process that goes
on, stopping inside a long file, and that nothing is lost, claimed or counted as a failure. Real lane, scheduler, publisher and extraction; a deterministic embedder."""
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

from prompt_toolkit import PromptSession
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
import pytest

from syami.application import workspaces as ws
from syami.application.documents.processing import EMBED_SLICE, DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.application.session.coordinator import SessionCoordinator
from syami.infrastructure.database.db import get_connection, init_db
from syami.infrastructure.documents.isolation import ExtractorPool, IsolatedExtractor, ProcessingStopped
from syami.infrastructure.runtime.owner_lock import LOCK_FILENAME, FileLock
from syami.interface import background, repl
from syami.interface.console import make_console
from tests.search_env import BagOfWordsEmbedder


class SlowEmbedder(BagOfWordsEmbedder):
    """Takes `delay` for each call that embeds a file's passages."""

    def __init__(self, delay=0.0):
        super().__init__()
        self.delay, self.calls, self.started = delay, [], threading.Event()

    def embed_chunks(self, texts, *args, **kwargs):
        self.calls.append(len(texts))
        self.started.set()
        time.sleep(self.delay)
        return super().embed_chunks(texts, *args, **kwargs)


@pytest.fixture
def in_background(monkeypatch):
    """The hidden process is a real one, with this file's kind of embedder instead of the installed model."""
    monkeypatch.setattr(background, "MODULE", "tests.background_child")
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2]))


def rows(db, sql="SELECT processing_status, attempt_count FROM documents WHERE deleted_at IS NULL"):
    connection = get_connection(db)
    try:
        return [tuple(row) for row in connection.execute(sql)]
    finally:
        connection.close()


@pytest.fixture
def world(tmp_path, syami_home):
    folder = tmp_path / "Notes"
    folder.mkdir()
    db = syami_home / "syami.db"
    init_db(db)
    ws.set_active(db, ws.create_workspace(db, "Notes", [str(folder)]))
    ws.sync_scan_scopes(db, None)  # as creating a workspace in a session does

    class World:
        pass
    w = World()
    w.folder, w.db = folder, db

    def fill(count):
        for n in range(count):
            (folder / f"note{n}.txt").write_text(f"kalman filter note number {n}", encoding="utf-8")
    w.fill = fill

    def run(keys, embedder, before=None, monkey=None):
        """`run_repl` in this thread with the real lane; `keys` typed once something is being embedded. Returns
        (what was printed, seconds from typing to the end)."""
        buffer = io.StringIO()
        session = SessionCoordinator(db, embedder=embedder)
        with create_pipe_input() as pipe:
            prompt = PromptSession(input=pipe, output=DummyOutput(), key_bindings=repl._key_bindings())
            typed = []

            def typist():
                while session.lane is None:
                    time.sleep(0.02)
                (before or embedder.started.wait)(*((session,) if before else (30,)))
                typed.append(time.monotonic())
                pipe.send_text(keys)
            threading.Thread(target=typist, daemon=True).start()
            assert repl.run_repl(make_console(file=buffer, width=200, color_system=None), session, session=prompt) == 0
            took = time.monotonic() - typed[0]
        w.session = session
        return buffer.getvalue(), took
    w.run = run
    return w


def finished(db, count, seconds=60):
    """Every file prepared, and the process that did it ended by itself and let go of the index."""
    deadline = time.monotonic() + seconds
    lock = FileLock(db.parent / LOCK_FILENAME)
    while rows(db) != [("completed", 0)] * count or not lock.acquire():
        assert time.monotonic() < deadline, rows(db)
        time.sleep(0.2)
    lock.release()


def test_yes_closes_and_a_hidden_process_goes_on_until_every_file_is_ready(world, in_background):
    world.fill(40)
    text, took = world.run("/quit\ryes\r", SlowEmbedder(0.3))
    assert "Would you like to continue indexing in the background?" in text and took < 15  # not 40 files' worth
    assert "Indexing goes on in the background" in text and "Stopped" not in text
    assert any(state != "completed" for state, _ in rows(world.db))  # it closed before the work was done
    finished(world.db, 40)
    consistent(world.db)
    assert rows(world.db, "SELECT COUNT(*) FROM documents") == [(40,)]
    assert len(active_store(world.db).version_summary()) == 40  # each file once: nothing was prepared twice


def test_no_keeps_syami_open_and_indexing(world, monkeypatch):
    def never():
        raise AssertionError("started")
    monkeypatch.setattr(repl, "continue_in_background", never)
    world.fill(12)
    seen = []
    real = repl.execute

    def execute(console, session, request, companion):
        if request.command == "status":  # typed after the no: the session still answers, and still indexes
            seen.append(session.lane.busy)
            deadline = time.monotonic() + 40
            while session.closing_state() == "indexing" and time.monotonic() < deadline:
                time.sleep(0.1)
        return real(console, session, request, companion)
    monkeypatch.setattr(repl, "execute", execute)
    text, _ = world.run("/quit\rno\r/status\r/quit\r", SlowEmbedder(0.3))
    assert "Syami stays open" in text and seen == [True] and text.count("Would you like") == 1
    assert rows(world.db) == [("completed", 0)] * 12


def test_only_yes_or_no_answers_the_question(world, monkeypatch):
    monkeypatch.setattr(repl, "continue_in_background", lambda: True)
    world.fill(40)
    text, _ = world.run("/quit\r\rmaybe\rYES\r", SlowEmbedder(0.3))
    assert text.count("or no to keep Syami open") == 2 and "Indexing goes on in the background" in text


def test_syami_stays_open_when_background_indexing_cannot_start(world, monkeypatch):
    monkeypatch.setattr(repl, "continue_in_background", lambda: False)
    world.fill(40)
    text, _ = world.run("/quit\ryes\r\x03\x03\x03", SlowEmbedder(0.3))
    assert "couldn't start indexing in the background, so it stays open" in text
    assert "Stopped. Syami prepares the rest the next time you open it." in text  # Ctrl+C at the question: close, no process


def test_the_hidden_process_leaves_the_work_to_a_window_that_has_it(world, in_background):
    world.fill(4)
    owner = SessionCoordinator(world.db, embedder=SlowEmbedder())
    owner.start()
    try:
        other = SessionCoordinator(world.db, embedder=SlowEmbedder())
        assert not other.finish_indexing(0.5) and other.lane is None
    finally:
        assert owner.shutdown(timeout=20)


def test_ctrl_c_at_the_question_and_during_the_stop_still_leaves_everything_consistent(world, monkeypatch):
    world.fill(40)
    real, calls = SessionCoordinator.shutdown, []

    def shutdown(self, timeout=10.0):
        calls.append(timeout)
        if len(calls) == 1:
            raise KeyboardInterrupt
        return real(self, timeout)
    monkeypatch.setattr(SessionCoordinator, "shutdown", shutdown)
    text, _ = world.run("\x03\x03\x03", SlowEmbedder(0.3))  # twice to leave, once at the question
    assert calls == [30.0, 0.0] and "Closed before the current step was finished" in text
    lane = world.session.lane
    assert lane is not None and lane.stop(20)
    monkeypatch.setattr(SessionCoordinator, "shutdown", real)
    world.session.shutdown()
    assert all(attempts == 0 for _, attempts in rows(world.db))
    assert SessionCoordinator(world.db, embedder=SlowEmbedder()).finish_indexing(1)
    assert all(state == "completed" for state, _ in rows(world.db))


def test_nothing_is_asked_when_nothing_is_being_prepared_or_it_is_paused(world):
    def ready(session):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and (session.lane.busy or session.pending_work() != 0):
            time.sleep(0.1)
    world.fill(3)
    text, _ = world.run("/quit\r", SlowEmbedder(), before=ready)
    assert "Would you like" not in text and "Stopped" not in text
    world.fill(40)

    def paused(session):
        embedder.started.wait(30)
        session.lane.pause()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and not session.lane.snapshot().paused:
            time.sleep(0.05)
    embedder = SlowEmbedder(0.2)
    text, _ = world.run("/quit\r", embedder, before=paused)
    assert "Would you like" not in text


def test_another_windows_work_is_not_offered_to_stop(world):
    class Elsewhere:
        lane = None

        @staticmethod
        def closing_state():
            return "elsewhere"
    buffer = io.StringIO()

    class NeverAsked:
        def prompt(self, *_args, **_kwargs):
            raise AssertionError("asked")
    console = make_console(file=buffer, width=200, color_system=None)
    assert repl._leave(console, Elsewhere(), NeverAsked()) == "close"  # type: ignore[arg-type]
    assert "goes on preparing your files" in buffer.getvalue() and "Would you like" not in buffer.getvalue()


def test_closing_state_tells_an_observer_from_the_owner(world, monkeypatch):
    world.fill(3)
    session = SessionCoordinator(world.db, embedder=SlowEmbedder(0.5))
    session.start()
    try:
        assert session.closing_state() == "indexing"  # from the first moment, before anything is counted
        monkeypatch.setattr(SessionCoordinator, "is_index_owner", property(lambda self: False))
        assert session.closing_state() == "elsewhere"
    finally:
        monkeypatch.undo()
        assert session.shutdown(timeout=20)


# --- stopping inside one long file -----------------------------------------------------------------------------------

def test_a_file_that_takes_minutes_to_extract_is_put_down_at_once(tmp_path):
    stop = threading.Event()
    pool = ExtractorPool(1, factory=lambda: IsolatedExtractor(60, target="tests.extraction_targets:behave"))
    pool.stop_when(stop.is_set)
    hang, fine = tmp_path / "hang.txt", tmp_path / "fine.txt"
    hang.write_text("x", encoding="utf-8"), fine.write_text("x", encoding="utf-8")
    pool.submit(1, str(hang))
    pool.submit(2, str(fine))
    threading.Timer(3.0, stop.set).start()
    with pytest.raises(ProcessingStopped):
        pool(1, str(hang))
    assert stop.is_set()
    with pytest.raises(ProcessingStopped):
        pool(2, str(fine))  # none is started any more
    started = time.monotonic()
    pool.close()
    assert time.monotonic() - started < 5  # and the process can exit


@pytest.mark.parametrize("publisher", ["batched", "single"])
def test_a_long_file_is_put_down_between_slices_without_using_an_attempt(world, publisher):
    words = " ".join(f"word{n}" for n in range(120_000))
    (world.folder / "a-long.txt").write_text(words, encoding="utf-8")
    ensure_registry(world.db)
    index_directory(str(world.folder), db_path=world.db)
    stop = threading.Event()

    class StopsAfterTwo(SlowEmbedder):
        def embed_chunks(self, texts, *args, **kwargs):
            if len(self.calls) == 1:
                stop.set()
            return super().embed_chunks(texts, *args, **kwargs)
    embedder = StopsAfterTwo()
    service = DocumentProcessingService(embedder=embedder, db_path=world.db)
    service.stop_when(stop.is_set)
    DocumentProcessingWorker(service, db_path=world.db, publisher=publisher).run_once()
    assert embedder.calls == [EMBED_SLICE, EMBED_SLICE]  # the file has more
    assert rows(world.db) == [("pending", 0)]
    stop.clear()
    embedder.calls = [0, 0]
    DocumentProcessingWorker(service, db_path=world.db, publisher=publisher).run_once()
    assert rows(world.db) == [("completed", 0)]
    (document_id, version), = rows(world.db, "SELECT id, indexed_chunk_version FROM documents")
    stored = active_store(world.db).chunk_embeddings(document_id, version)
    assert len(stored) > 2 * EMBED_SLICE
    plain = BagOfWordsEmbedder()
    for text in list(stored)[:: max(1, len(stored) // 20)]:  # every slice's vectors belong to their own text
        assert stored[text] == pytest.approx(plain.embed_chunks([text])[0], abs=1e-4)  # stored as 16-bit floats


def test_a_rebuild_puts_a_file_down_and_leaves_it_due(world):
    from syami.application.index_rebuild import build_step, start_rebuild

    world.fill(3)
    ensure_registry(world.db)
    index_directory(str(world.folder), db_path=world.db)
    embedder = SlowEmbedder()
    service = DocumentProcessingService(embedder=embedder, db_path=world.db)
    DocumentProcessingWorker(service, db_path=world.db).run_once()
    start_rebuild(world.db)
    service.stop_when(lambda: True)
    stats = build_step(world.db, service, proceed=iter([True, False]).__next__, will_yield=lambda: True)
    assert stats["stopped"] and stats["done"] == 0 and stats["failed"] == 0
    assert all(status == "pending" and attempts == 0 for status, attempts in
               rows(world.db, "SELECT status, attempt_count FROM rebuild_items"))
    service.stop_when(lambda: False)
    assert build_step(world.db, service)["done"] == 3
    assert os.listdir(world.folder)


# --- whole windows in processes of their own (tests/closing_child.py) ------------------------------------------------

def window(world, keys, limit=30.0, mode="", hold=None):
    env = {**os.environ, "SYAMI_HOME": str(world.db.parent), "PYTHONUTF8": "1"}
    if hold:  # this step never ends
        barriers = world.db.parent.parent / "barriers"
        barriers.mkdir(exist_ok=True)
        env |= {"SYAMI_TEST_BARRIER_DIR": str(barriers), "SYAMI_TEST_BARRIERS": hold}
    return subprocess.Popen([sys.executable, "-m", "tests.closing_child", keys, str(limit), mode], env=env,
                            cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8")


def closed(process):
    """(what the user saw, seconds from typing to the end of the session), once the process has really ended."""
    out, err = process.communicate(timeout=90)
    match = re.search(r"CLOSED ([\d.]+)", out)
    assert process.returncode == 0 and match, out[-500:] + err[-1500:]
    return out, float(match.group(1))


def consistent(db):
    assert rows(db, "PRAGMA integrity_check") == [("ok",)]
    assert all(attempts == 0 for _, attempts in rows(db))


@pytest.mark.parametrize("mode,hold", [("long-embed", None), ("long-hash", None), ("", "chunks_appended"), ("", "admitted")])
def test_a_step_longer_than_the_limit_is_cut_and_done_again_next_time(world, mode, hold):
    world.fill(6)
    text, seconds = closed(window(world, r"/quit\r\x03", 3, mode, hold))
    assert "Closed before the current step was finished. Nothing is lost" in text and "Stopped." not in text
    assert 2.5 <= seconds < 8
    consistent(world.db)
    assert SessionCoordinator(world.db, embedder=BagOfWordsEmbedder()).finish_indexing(5)  # the next start
    consistent(world.db)
    assert rows(world.db) == [("completed", 0)] * 6
    assert rows(world.db, "SELECT COUNT(*) FROM publication_batches") == [(0,)]
    held = active_store(world.db).version_summary()  # the interrupted write left nothing behind
    for document_id, chunk, name in rows(world.db, "SELECT id, indexed_chunk_version, indexed_filename_version FROM documents"):
        assert set(held.pop(document_id)["chunks"]) == {chunk} and chunk == name
    assert not held


def test_a_file_that_never_finishes_extracting_does_not_hold_up_closing(world):
    world.fill(3)
    (world.folder / "hang.txt").write_text("x", encoding="utf-8")
    text, seconds = closed(window(world, r"/quit\r\x03", 30, "hang-extract"))
    assert "Stopped. Syami prepares the rest" in text and seconds < 8
    consistent(world.db)
    assert not [state for state, _ in rows(world.db) if state == "processing"]


def test_closing_a_second_window_leaves_the_first_ones_work_running(world):
    world.fill(60)
    first = window(world, r"/quit\ryes\r", 30, "slow")
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline and not any(state == "completed" for state, _ in rows(world.db)):
        time.sleep(0.1)
    text, seconds = closed(window(world, r"/quit\r"))
    assert "goes on preparing your files" in text and "Would you like" not in text and seconds < 8
    text, _ = closed(first)
    assert "Indexing goes on in the background" in text
    finished(world.db, 60)


def test_an_approved_change_does_not_wait_for_a_file_that_takes_minutes_to_read(world, tmp_path, monkeypatch):
    """Real lane, scheduler and extraction process: the file being read is put down, the change and its undo run at
    once, and the file is due again without an attempt used."""
    from syami.application.documents import activity
    from syami.application.tasks.service import TaskService
    from syami.infrastructure.documents import isolation
    from syami.interface.desktop.service import DesktopSession
    from tests.task_env import make_env

    original = isolation.IsolatedExtractor
    monkeypatch.setattr(isolation, "IsolatedExtractor",
                        lambda *a, **k: original(40, target="tests.extraction_targets:behave"))
    world.fill(2)
    session = SessionCoordinator(world.db, embedder=BagOfWordsEmbedder(), tasks=TaskService(world.db, make_env(tmp_path)))
    session.start()
    try:
        deadline = time.monotonic() + 40
        while rows(world.db) != [("completed", 0)] * 2:
            assert time.monotonic() < deadline
            time.sleep(0.1)
        (world.folder / "hang.txt").write_text("x", encoding="utf-8")
        session.lane.trigger()
        while (now := activity.current()) is None or "hang.txt" not in str(now):
            assert time.monotonic() < deadline
            time.sleep(0.05)
        desktop = DesktopSession(session)
        desktop._started = True  # the session above is the running one
        view = desktop.folder(str(world.folder))
        made = desktop.attach(view["id"], [r["id"] for r in view["rows"] if r["name"] == "note0.txt"])
        plan = desktop.ask("rename to first", attached=[made["id"]], active=view["id"])["open"]
        began = time.monotonic()
        done = desktop.approve(plan["id"], plan["token"])
        assert done["open"]["ok"] and (world.folder / "first.txt").exists()
        back = desktop.undo(done["open"]["task"])["open"]
        assert desktop.approve(back["id"], back["token"])["open"]["ok"] and (world.folder / "note0.txt").exists()
        assert time.monotonic() - began < 15
        assert dict(rows(world.db, "SELECT filename, attempt_count FROM documents WHERE deleted_at IS NULL"))["hang.txt"] == 0
    finally:
        assert session.shutdown(20)
