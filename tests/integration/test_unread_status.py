"""What the start-up lines and `/status` say about files Syami couldn't read (D-122): a retry is promised only when one
is scheduled, "found by name" only when the names are in search, "All files were ready" only when every file is, and
singular counts read as singular. A long file names its step, never a percentage."""
import io
import time

from syami.application import workspaces as ws
from syami.application.documents import activity
from syami.application.documents.lifecycle import MAX_ATTEMPTS
from syami.application.indexing import index_directory
from syami.application.status import workspace_progress
from syami.interface.console import make_console
from syami.interface.render import reading_words, render_status, render_workspace_start
from tests.integration.test_startup_status import folder_with, quiet_session, start_lines


def _setup(tmp_path):
    session = quiet_session(tmp_path)
    folder = folder_with(tmp_path / "Notes", ["read.txt", "broken.txt"])
    (folder / "clip.mp4").write_bytes(b"\x00" * 64)
    session.create_workspace("College", [str(folder)])
    index_directory(str(folder), session.db_path, None)
    sql(session, "UPDATE documents SET processing_status = 'completed', content_state = 'content_indexed', "
                 "indexed_filename_version = 1 WHERE filename = 'read.txt'")
    sql(session, "UPDATE documents SET indexed_filename_version = 3 WHERE filename = 'clip.mp4'")
    return session


def sql(session, statement, *args):
    from syami.infrastructure.database.db import get_connection

    connection = get_connection(session.db_path)
    try:
        connection.execute(statement, args)
        connection.commit()
    finally:
        connection.close()


def _fail(session, attempts, named=True):
    sql(session, "UPDATE documents SET processing_status = 'failed', content_state = 'metadata_only', "
                 "attempt_count = ?, next_attempt_at = ?, indexed_filename_version = ? WHERE filename = 'broken.txt'",
        attempts, time.time() + 600, 2 if named else None)


def status_text(session):
    request = session.route("/status")
    assert request is not None
    buffer = io.StringIO()
    render_status(make_console(file=buffer, width=400, color_system=None), session.handle(request))
    return buffer.getvalue()


def test_every_file_ready_is_complete(tmp_path):
    session = _setup(tmp_path)
    sql(session, "UPDATE documents SET processing_status = 'completed', content_state = 'content_indexed', "
                 "indexed_filename_version = 2 WHERE filename = 'broken.txt'")
    progress = workspace_progress(session.db_path, ws.active_workspace(session.db_path))
    assert progress.stage == "ready" and progress.outcome == "complete"
    assert "All files were ready at the last check" in start_lines(session)
    assert "all files are ready" in status_text(session)


def test_a_file_that_used_every_attempt_is_not_promised_a_retry(tmp_path):
    session = _setup(tmp_path)
    _fail(session, MAX_ATTEMPTS)
    progress = workspace_progress(session.db_path, ws.active_workspace(session.db_path))
    assert progress.stage == "ready" and progress.outcome == "partial"
    text = start_lines(session)
    assert "All files were ready" not in text and "tried again later" not in text
    assert "1 couldn't be read (not tried again unless changed)" in text
    assert "except 1 file Syami couldn't read (not tried again unless it changes; found by name)" in text
    status = status_text(session)
    assert "tries again later" not in status
    assert f"1 couldn't be read after {MAX_ATTEMPTS} tries (found by name; not tried again unless the file changes)" \
        in status


def test_a_file_with_a_retry_scheduled_says_so(tmp_path):
    session = _setup(tmp_path)
    _fail(session, 1)
    progress = workspace_progress(session.db_path, ws.active_workspace(session.db_path))
    assert progress.outcome == "retrying"
    text = start_lines(session)
    assert "All files were ready" not in text
    assert "1 couldn't be read yet (tried again later)" in text
    assert "1 file couldn't be read, and Syami tries it again later" in text
    assert "1 couldn't be read yet (found by name; Syami tries again later)" in status_text(session)


def test_found_by_name_is_not_claimed_before_the_names_are_in_search(tmp_path):
    session = _setup(tmp_path)
    _fail(session, MAX_ATTEMPTS, named=False)
    status = status_text(session)
    assert "found by name" not in status.replace("found by exact name", "")
    assert "1 file Syami can't read is being added to name search (found by exact name meanwhile)" in status
    assert "found by exact name for now" in start_lines(session)


def test_names_waiting_alone_is_not_called_ready(tmp_path):
    session = _setup(tmp_path)
    sql(session, "UPDATE documents SET processing_status = 'completed', content_state = 'content_indexed', "
                 "indexed_filename_version = 2 WHERE filename = 'broken.txt'")
    sql(session, "UPDATE documents SET indexed_filename_version = NULL WHERE filename = 'clip.mp4'")
    text = start_lines(session)
    assert "All files were ready" not in text
    assert "the names of 1 file Syami can't read are being added to search" in text


def test_singular_counts_read_as_singular(tmp_path):
    session = _setup(tmp_path)
    sql(session, "UPDATE documents SET processing_status = 'completed', content_state = 'content_indexed', "
                 "indexed_filename_version = 2 WHERE filename = 'broken.txt'")
    sql(session, "UPDATE documents SET deleted_at = ? WHERE filename = 'clip.mp4'", time.time())
    sql(session, "INSERT INTO absence_holds (document_id, volume, path, absent_at) "
                 "SELECT id, 'C:', path, ? FROM documents WHERE filename = 'clip.mp4'", time.time())
    status = status_text(session)
    assert "1 missing file kept for about a day in case it was moved" in status
    assert "1 missing files" not in status


def test_a_long_file_names_its_step_without_a_percentage():
    activity.begin(r"C:\files\big.txt", 1_900_000)
    try:
        activity.step("embedding", passages=1870)
        reading = activity.current()
        assert reading is not None and activity.long_reading(reading.started_at + 1) is None  # not long yet
        assert activity.long_reading(reading.started_at + 41) == reading
        words = reading_words(reading, now=reading.started_at + 41)
        assert words == ("a large file is taking a while: big.txt (1.8 MB), preparing 1,870 passages for search "
                         "(41 s so far)")
        assert "%" not in words
    finally:
        activity.end()
    assert activity.current() is None


def test_status_is_not_ready_before_a_new_folder_was_looked_through(tmp_path):
    session = quiet_session(tmp_path)
    session.create_workspace("Fresh", [str(folder_with(tmp_path / "Fresh", ["a.txt"]))])
    status = status_text(session)  # nothing scanned yet: the background lane is off in this session
    assert "all files are ready" not in status
    assert "the first look through 1 folder hasn't finished" in status
