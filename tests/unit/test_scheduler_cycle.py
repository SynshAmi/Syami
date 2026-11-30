"""S2.9: the scheduler scans every enabled scope, then processes, then reconciles."""
import time

from syami.application.documents.scheduler import DocumentProcessingScheduler
from syami.infrastructure.database.db import get_connection, init_db


class FakeWorker:
    def __init__(self, calls):
        self.calls = calls

    def run(self, batch_size):
        self.calls.append("process")
        return {"claimed": 0, "completed": 0, "unsupported": 0, "failed": 0}


def test_cycle_scans_enabled_scopes_then_processes_then_reconciles(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    connection = get_connection(db)
    connection.execute("INSERT INTO scan_scopes (path, enabled, created_at) VALUES ('c:\\on', 1, ?)", (time.time(),))
    connection.execute("INSERT INTO scan_scopes (path, enabled, created_at) VALUES ('c:\\off', 0, ?)", (time.time(),))
    connection.commit()
    connection.close()

    calls = []
    scheduler = DocumentProcessingScheduler(
        worker=FakeWorker(calls),
        db_path=db,
        vector_store=object(),
        scan_function=lambda path, db_path, vector_store: calls.append(("scan", path)),
        reconcile_function=lambda db_path, vector_store, embedder: calls.append("reconcile"),
    )
    scheduler.run_cycle()

    assert calls == [("scan", "c:\\on"), "process", "reconcile"]


def test_a_failing_scope_does_not_stop_the_cycle(tmp_path):
    db = tmp_path / "s.db"
    init_db(db)
    connection = get_connection(db)
    connection.execute("INSERT INTO scan_scopes (path, enabled, created_at) VALUES ('c:\\missing', 1, ?)", (time.time(),))
    connection.commit()
    connection.close()

    calls = []

    def failing_scan(path, db_path, vector_store):
        raise FileNotFoundError(path)

    scheduler = DocumentProcessingScheduler(
        worker=FakeWorker(calls),
        db_path=db,
        vector_store=object(),
        scan_function=failing_scan,
        reconcile_function=lambda db_path, vector_store, embedder: calls.append("reconcile"),
    )
    result = scheduler.run_cycle()

    assert calls == ["process", "reconcile"]
    assert result["scan_failures"] == 1
