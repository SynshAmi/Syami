"""Filename rows for files Syami cannot read (D-122, names.py): written for unsupported and unread files, never with
content; kept in step through renames, removals, a read that later succeeds, a missing row and a stale candidate."""
from pathlib import Path

import pytest

from syami.application.consistency import find_inconsistencies
from syami.application.documents.names import _publish_group, publish_name_rows, waiting_name_rows
from syami.application.index_registry import active_store
from syami.application.reconciliation import reconcile
from syami.infrastructure.database.db import get_connection
from tests.search_env import SearchEnv


def _row(env, relative):
    connection = get_connection(env.db)
    try:
        return dict(connection.execute(
            "SELECT id, filename, processing_status, content_state, indexed_chunk_version, indexed_filename_version, "
            "claim_seq, extension, size, created_at, modified_at FROM documents WHERE display_path = ?",
            (str(env.root / relative),)).fetchone())
    finally:
        connection.close()


def _active(env):
    store = active_store(env.db)
    assert store is not None
    return store


def _stored(env, document_id):
    return _active(env).version_summary().get(document_id, {"chunks": {}, "filenames": {}})


def _settle(env):
    """A later cycle: scan, read, names, then the reconciler (renames are re-embedded there)."""
    env.index()
    store = _active(env)
    reconcile(db_path=env.db, vector_store=store, embedder=env.embedder)
    store.optimize()


@pytest.fixture
def env(tmp_path):
    environment = SearchEnv(tmp_path / "files", tmp_path / "syami.db")
    environment.write("Media/holiday_fireworks_video.mp4", b"\x00\x01 not a real video" * 10)
    environment.write("Docs/quarterly_budget_review.docx", b"PK this is not a zip archive")  # reading fails
    environment.write("Docs/zebra_notes.txt", "observations about zebra migration across the plains")
    environment.index()
    return environment


def test_unsupported_and_unread_files_get_a_name_row_and_no_content(env):
    for relative, status in (("Media/holiday_fireworks_video.mp4", "unsupported"),
                             ("Docs/quarterly_budget_review.docx", "failed")):
        row = _row(env, relative)
        assert row["processing_status"] == status
        assert row["indexed_filename_version"] is not None and row["indexed_chunk_version"] is None
        stored = _stored(env, row["id"])
        assert list(stored["filenames"]) == [row["indexed_filename_version"]] and not stored["chunks"]
    assert _row(env, "Media/holiday_fireworks_video.mp4")["content_state"] == "unsupported"  # nothing pretends
    assert waiting_name_rows(env.db) == 0
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_plain_words_of_the_name_find_them_and_content_search_is_unchanged(env):
    assert "Media/holiday_fireworks_video.mp4" in env.names(env.search("fireworks video"))
    assert "Docs/quarterly_budget_review.docx" in env.names(env.search("budget review"))
    assert env.names(env.search("mp4 files")) == ["Media/holiday_fireworks_video.mp4"]
    # A content query ranks the read file first; the others, if listed at all in so small a folder, have only their
    # name to show: no content channel and no passage.
    response = env.search("zebra migration")
    assert env.names(response)[0] == "Docs/zebra_notes.txt"
    for result in response.results[1:]:
        assert not result.passages
        assert not {"content_bm25", "content_vector"} & set(result.channel_ranks)


def test_a_renamed_unsupported_file_is_found_by_its_new_name_only(env):
    old = env.root / "Media/holiday_fireworks_video.mp4"
    old.rename(old.with_name("birthday_cake_clip.mp4"))
    _settle(env)
    row = _row(env, "Media/birthday_cake_clip.mp4")
    assert list(_stored(env, row["id"])["filenames"]) == [row["indexed_filename_version"]]
    [(_, live)] = _stored(env, row["id"])["filenames"].items()
    assert live["filename_text"] == "birthday cake clip mp4"  # the old name's words are gone from search
    env.ids = {**env.ids, "Media/birthday_cake_clip.mp4": row["id"]}
    assert env.names(env.search("birthday cake"))[0] == "Media/birthday_cake_clip.mp4"
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_a_removed_unsupported_file_is_not_found(env):
    document_id = _row(env, "Media/holiday_fireworks_video.mp4")["id"]
    (env.root / "Media/holiday_fireworks_video.mp4").unlink()
    _settle(env)
    assert document_id not in [r.document_id for r in env.search("fireworks video").results]


def test_a_read_that_later_succeeds_replaces_the_name_only_row(env):
    from docx import Document

    before = _row(env, "Docs/quarterly_budget_review.docx")
    path = env.root / "Docs/quarterly_budget_review.docx"
    document = Document()
    document.add_paragraph("the capybara allocation for next quarter")
    document.save(str(path))
    _settle(env)
    row = _row(env, "Docs/quarterly_budget_review.docx")
    assert row["processing_status"] == "completed" and row["content_state"] == "content_indexed"
    assert row["indexed_filename_version"] != before["indexed_filename_version"]
    stored = _stored(env, row["id"])
    assert list(stored["filenames"]) == [row["indexed_filename_version"]]  # the name-only row was retired
    assert env.names(env.search("capybara allocation"))[0] == "Docs/quarterly_budget_review.docx"
    assert find_inconsistencies(env.db, active_store(env.db)) == []


def test_a_missing_name_row_is_written_again_without_reading_the_file(env):
    row = _row(env, "Media/holiday_fireworks_video.mp4")
    store = _active(env)
    store.delete_document(row["id"])
    reconcile(db_path=env.db, vector_store=store, embedder=env.embedder)
    assert _row(env, "Media/holiday_fireworks_video.mp4")["indexed_filename_version"] is None
    assert publish_name_rows(env.db, store, env.embedder) == 1
    after = _row(env, "Media/holiday_fireworks_video.mp4")
    assert after["processing_status"] == "unsupported"
    assert list(_stored(env, row["id"])["filenames"]) == [after["indexed_filename_version"]]


def test_a_candidate_renamed_meanwhile_is_rejected_and_its_rows_removed(env):
    row = _row(env, "Media/holiday_fireworks_video.mp4")
    store = _active(env)
    env.sql("UPDATE documents SET indexed_filename_version = NULL WHERE id = ?", row["id"])
    store.delete_document(row["id"])
    stale = {**row, "filename": "an_older_name.mp4"}  # what the step read before a rename
    assert _publish_group(env.db, store, env.embedder, [stale], set()) == 0
    assert _row(env, "Media/holiday_fireworks_video.mp4")["indexed_filename_version"] is None
    assert not _stored(env, row["id"])["filenames"]
    assert publish_name_rows(env.db, store, env.embedder) == 1  # the next run uses the current name


def test_the_step_stops_at_the_lane_checkpoint(env):
    env.sql("UPDATE documents SET indexed_filename_version = NULL WHERE processing_status IN ('unsupported', 'failed')")
    asked = []
    assert publish_name_rows(env.db, active_store(env.db), env.embedder,
                             proceed=lambda stage: asked.append(stage) or False) == 0
    assert asked == ["names"] and waiting_name_rows(env.db) == 2


def test_a_lane_cycle_writes_name_rows_after_reading_with_its_checkpoint(tmp_path):
    from syami.application.documents.chunker import DocumentChunker
    from syami.application.documents.processing import DocumentProcessingService
    from syami.application.documents.scheduler import DocumentProcessingScheduler
    from syami.application.documents.worker import DocumentProcessingWorker
    from syami.application.index_registry import ensure_registry
    from tests.search_env import BagOfWordsEmbedder

    folder, db = tmp_path / "files", tmp_path / "syami.db"
    folder.mkdir()
    (folder / "lecture_recording.mp4").write_bytes(b"\x00" * 32)
    (folder / "notes.txt").write_text("plain notes", encoding="utf-8")
    ensure_registry(db)
    embedder = BagOfWordsEmbedder()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db)  # type: ignore[arg-type]
    scheduler = DocumentProcessingScheduler(worker=DocumentProcessingWorker(processing_service=service, db_path=db),
                                            embedder=embedder, db_path=db,
                                            index_maintenance=lambda db_path: {"state": "current"},
                                            reconcile_function=lambda **kwargs: None)
    scheduler._enabled_scope_paths = lambda: [str(folder)]  # type: ignore[method-assign]
    stages = []
    result = scheduler.run_cycle(checkpoint=lambda stage: stages.append(stage) or True)
    assert result["names"] == 1 and waiting_name_rows(db) == 0
    assert stages.index("names") > max(i for i, s in enumerate(stages) if s == "process")
    assert stages.index("names") < stages.index("reconcile")


@pytest.fixture
def twins(tmp_path):
    """A read file and an unreadable one with the same name: their name evidence is equal (owner's check, D-122)."""
    environment = SearchEnv(tmp_path / "files", tmp_path / "syami.db")
    environment.write("Work/budget_report.txt", "budget report with quarterly revenue figures and spending forecasts")
    environment.write("Work/budget_report.mp4", b"\x00\x01 not a real video" * 10)
    environment.write("Work/garden_planning.txt", "planting schedule for tomatoes and beans")
    environment.index()
    return environment


def test_the_read_file_ranks_above_its_same_named_unread_twin_for_content_queries(twins):
    for query in ("quarterly revenue figures", "budget report spending forecasts", "budget report"):
        names = twins.names(twins.search(query))
        assert names[0] == "Work/budget_report.txt", query
        if "Work/budget_report.mp4" in names:
            assert names.index("Work/budget_report.txt") < names.index("Work/budget_report.mp4"), query


def test_exact_name_and_name_operator_find_the_unread_twin(twins):
    assert twins.names(twins.search("budget_report.mp4"))[0] == "Work/budget_report.mp4"
    assert twins.names(twins.search("budget_report.txt"))[0] == "Work/budget_report.txt"
    assert set(twins.names(twins.search("name:budget_report"))) == {"Work/budget_report.mp4", "Work/budget_report.txt"}
