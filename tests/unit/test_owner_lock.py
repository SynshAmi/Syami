"""G1.1 owner lock, in one process: who owns, migration under the lock, and what an observing session does."""
import sqlite3

import pytest

from syami.infrastructure.database.db import init_db
from syami.infrastructure.database.migrations import LATEST_SCHEMA_VERSION
from syami.infrastructure.runtime.owner_lock import (
    LOCK_FILENAME,
    FileLock,
    IndexOwnership,
    SchemaUpgradeBlocked,
    ownership_for,
)


def test_one_holder_per_process_and_folder(tmp_path):
    ownership = IndexOwnership(tmp_path / "syami.db")
    first, second = object(), object()
    assert ownership.try_acquire(first)
    assert ownership.try_acquire(first)  # again: still the owner
    assert not ownership.try_acquire(second)
    assert ownership.owned_by(first) and not ownership.owned_by(second)
    ownership.release(second)  # not the owner: nothing happens
    assert ownership.owned_by(first)
    ownership.release(first)
    assert ownership.try_acquire(second)
    ownership.release(second)


def test_another_handle_cannot_take_a_held_lock(tmp_path):
    ownership = IndexOwnership(tmp_path / "syami.db")
    holder = object()
    assert ownership.try_acquire(holder)
    other = FileLock(tmp_path / LOCK_FILENAME)  # like another process
    assert not other.acquire()
    ownership.release(holder)
    assert other.acquire()
    other.release()


def test_ownership_is_shared_per_data_folder(tmp_path):
    assert ownership_for(tmp_path / "syami.db") is ownership_for(tmp_path / "." / "syami.db")


def test_a_current_schema_is_only_read(tmp_path):
    db = tmp_path / "syami.db"
    init_db(db)
    other = FileLock(tmp_path / LOCK_FILENAME)
    assert other.acquire()  # another process owns the index
    try:
        init_db(db)  # current: no lock needed, nothing written
    finally:
        other.release()


def test_a_needed_migration_is_refused_while_another_process_owns_the_index(tmp_path):
    db = tmp_path / "syami.db"
    init_db(db)
    connection = sqlite3.connect(db)
    connection.execute(f"PRAGMA user_version = {LATEST_SCHEMA_VERSION - 1}")
    connection.close()
    other = FileLock(tmp_path / LOCK_FILENAME)
    assert other.acquire()
    try:
        with pytest.raises(SchemaUpgradeBlocked):
            init_db(db)
    finally:
        other.release()
    connection = sqlite3.connect(db)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION - 1
    connection.close()
    init_db(db)  # free again: migrated
    connection = sqlite3.connect(db)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
    connection.close()


def test_the_owner_migrates_with_the_lock_it_holds(tmp_path):
    db = tmp_path / "syami.db"
    ownership = ownership_for(db)
    holder = object()
    assert ownership.try_acquire(holder)
    try:
        init_db(db)  # a new database, migrated by the owning process
        connection = sqlite3.connect(db)
        assert connection.execute("PRAGMA user_version").fetchone()[0] == LATEST_SCHEMA_VERSION
        connection.close()
    finally:
        ownership.release(holder)


def test_an_observing_session(tmp_path):
    """A second interactive session on the same data folder: it observes, says so, and does not scan."""
    from syami.application.session.coordinator import Message, SessionCoordinator, StatusOutcome
    from syami.domain.request import Request, RequestKind, Source
    from tests.search_env import BagOfWordsEmbedder

    db = tmp_path / "home" / "syami.db"
    owner = SessionCoordinator(db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                               owner_retry_seconds=3600)
    observer = SessionCoordinator(db, embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600,
                                  owner_retry_seconds=3600)
    owner.start()
    observer.start()
    try:
        assert owner.is_index_owner and not owner.observing
        assert observer.observing and not observer.is_index_owner
        assert any(m.code == "indexing_elsewhere" for m in observer.notices())
        assert observer.lane is not None and not observer.lane.busy

        def command(name):
            return observer.handle(Request(RequestKind.COMMAND, Source.COMMAND, f"/{name}", command=name, args=()))

        status = command("status")
        assert isinstance(status, StatusOutcome) and status.indexing_elsewhere
        for name in ("pause", "resume"):
            outcome = command(name)
            assert isinstance(outcome, Message) and outcome.code == "indexing_elsewhere"
        observer._rescan()  # records a request for the owner instead of scanning
        assert owner._take_rescan_request() and not owner._take_rescan_request()

        owner.shutdown()  # the owner leaves: the observer takes over at its next check
        assert observer._ownership.try_acquire(observer)
        assert observer.is_index_owner and not observer.observing
    finally:
        observer.shutdown()
        owner.shutdown()
