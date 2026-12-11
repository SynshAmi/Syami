"""The scheduler's checkpointed cycle (M2 background lane): a checkpoint before every step and between
processing batches; stopping leaves completed steps in place; without a checkpoint nothing changes."""
from syami.application.documents.scheduler import DocumentProcessingScheduler


class FakeWorker:
    def __init__(self, batches):
        self.batches = list(batches)
        self.run_calls = 0

    def run(self, batch_size=10):
        self.run_calls += 1
        claimed = sum(self.batches)
        self.batches = []
        return {"claimed": claimed, "completed": claimed, "unsupported": 0, "failed": 0}

    def run_once(self, batch_size=10, will_yield=None):
        claimed = self.batches.pop(0) if self.batches else 0
        return {"claimed": claimed, "completed": claimed, "unsupported": 0, "failed": 0}


def make(worker, scopes=("a", "b")):
    scanned = []
    reconciled = []
    scheduler = DocumentProcessingScheduler(
        worker=worker, embedder=object(), vector_store=object(),
        scan_function=lambda path, **kw: scanned.append(path),
        reconcile_function=lambda **kw: reconciled.append(1),
        index_maintenance=lambda db_path: {"state": "current"})
    scheduler._enabled_scope_paths = lambda: list(scopes)  # type: ignore[method-assign]
    return scheduler, scanned, reconciled


def test_every_step_and_batch_passes_a_checkpoint(monkeypatch):
    monkeypatch.setattr("syami.application.documents.processing.queue_outdated", lambda db_path: 0)
    scheduler, scanned, reconciled = make(FakeWorker([10, 10, 3]))
    stages = []
    result = scheduler.run_cycle(lambda stage: stages.append(stage) or True)
    # `names` (D-122): filename rows for unread files, asked once even when there are none
    assert stages == ["scan", "scan", "maintain", "process", "process", "process", "process", "names", "reconcile"]
    assert scanned == ["a", "b"] and reconciled == [1]
    assert result["processing"] == {"claimed": 23, "completed": 23, "unsupported": 0, "failed": 0}
    assert "stopped" not in result


def test_stopping_at_a_checkpoint_keeps_what_was_done(monkeypatch):
    monkeypatch.setattr("syami.application.documents.processing.queue_outdated", lambda db_path: 0)
    scheduler, scanned, reconciled = make(FakeWorker([10, 10, 3]))
    calls = []

    def checkpoint(stage):
        calls.append(stage)
        return len(calls) < 5  # stop at the second processing checkpoint

    result = scheduler.run_cycle(checkpoint)
    assert result["stopped"] == "process" and result["processing"]["claimed"] == 10
    assert scanned == ["a", "b"] and reconciled == []


def test_without_a_checkpoint_the_worker_drains_in_one_call(monkeypatch):
    monkeypatch.setattr("syami.application.documents.processing.queue_outdated", lambda db_path: 0)
    worker = FakeWorker([10, 3])
    scheduler, scanned, reconciled = make(worker)
    result = scheduler.run_cycle()
    assert worker.run_calls == 1 and result["processing"]["claimed"] == 13 and reconciled == [1]
