"""The session with its real background lane (D-084, D-089): the prompt never waits for indexing; adding a
folder indexes it in the background; the lane yields to turns; removal waits for a safe point; shutdown
stops at the next checkpoint. Uses the real scheduler, isolated extraction and LanceDB, with a
deterministic embedder."""
import time

from syami.application.session.coordinator import FolderAdded, FolderRemoved, ModelState, SessionCoordinator
from syami.application.session.lane import LaneState
from tests.search_env import BagOfWordsEmbedder


def wait_for(condition, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


def turn(session, text):
    return session.handle(session.route(text))


def test_a_folder_added_in_the_session_is_indexed_in_the_background_and_removed_cleanly(tmp_path, syami_home):
    folder = tmp_path / "Notes"
    folder.mkdir()
    (folder / "kalman.txt").write_text("kalman filters estimate hidden state", encoding="utf-8")
    (folder / "raft.md").write_text("raft consensus elects a leader", encoding="utf-8")

    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder())
    started = time.perf_counter()
    session.start()
    assert time.perf_counter() - started < 2.0  # start-up returns without waiting for models or indexing
    assert [n.code for n in session.notices()] == ["no_folders"]
    try:
        assert wait_for(lambda: session.embedding_state is ModelState.READY)
        added = turn(session, f"/folders add {folder}")
        assert isinstance(added, FolderAdded) and added.scanning

        def indexed():
            status = turn(session, "/status")
            return status.index.files == 2 and status.index.queued == 0 and status.index.content["content_indexed"] == 2
        assert wait_for(indexed)
        names = [r.document.filename for r in turn(session, "kalman filters").result_set.items]
        assert names[0] == "kalman.txt"

        removed = turn(session, "/folders remove 1")  # waits for any running step, then removes
        assert isinstance(removed, FolderRemoved) and removed.removal.documents_removed == 2
        assert not turn(session, "kalman filters").result_set.items
        assert folder.joinpath("kalman.txt").exists()
        assert turn(session, "/scan").code == "no_folders"
        assert turn(session, "/pause").code == "background_paused"
        lane = session.lane
        assert lane is not None
        assert wait_for(lambda: lane.snapshot().state is LaneState.PAUSED or not lane.busy)
        assert turn(session, "/resume").code == "background_resumed"
    finally:
        assert session.shutdown(timeout=15)
    assert session.lane is not None and session.lane.snapshot().state is LaneState.STOPPED


def test_a_missing_embedding_model_is_a_notice_not_a_failure(tmp_path, syami_home):
    from syami.infrastructure.embedding.embedder import EmbeddingModelUnavailable

    class MissingModel(BagOfWordsEmbedder):
        def embed_query(self, text):
            raise EmbeddingModelUnavailable("not installed")

    session = SessionCoordinator(syami_home / "syami.db", embedder=MissingModel())
    session.start()
    try:
        assert wait_for(lambda: session.embedding_state is ModelState.MISSING, timeout=20)
        assert "embedding_missing" in [n.code for n in session.notices()]
    finally:
        session.shutdown(timeout=15)
