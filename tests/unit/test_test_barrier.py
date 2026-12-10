"""The crash-test barrier (G1.0): inert without its environment variable; deterministic with it."""
import importlib
import threading
import time

import pytest

from syami.infrastructure.runtime import test_barrier


@pytest.fixture
def configure(monkeypatch):
    """Reload the module under a given environment; always reload it inert afterwards."""
    def apply(**env):
        for key in (test_barrier.ENV_DIR, test_barrier.ENV_ONLY, test_barrier.ENV_TIMEOUT, test_barrier.ENV_SKIP):
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, str(value))
        return importlib.reload(test_barrier)

    yield apply
    for key in (test_barrier.ENV_DIR, test_barrier.ENV_ONLY, test_barrier.ENV_TIMEOUT, test_barrier.ENV_SKIP):
        monkeypatch.delenv(key, raising=False)
    importlib.reload(test_barrier)
    assert not test_barrier.enabled()


def test_inert_without_the_variable(configure, tmp_path):
    module = configure()
    assert not module.enabled()
    module.barrier(module.ADMITTED)
    module.barrier("not even a real name")  # no validation cost either: nothing happens at all
    assert list(tmp_path.iterdir()) == []


def test_unknown_name_is_refused_when_enabled(configure, tmp_path):
    module = configure(SYAMI_TEST_BARRIER_DIR=tmp_path)
    with pytest.raises(ValueError):
        module.barrier("admited")


def test_waits_until_released(configure, tmp_path):
    module = configure(SYAMI_TEST_BARRIER_DIR=tmp_path, SYAMI_TEST_BARRIER_TIMEOUT=30)
    passed = threading.Event()
    worker = threading.Thread(target=lambda: (module.barrier(module.WRITTEN), passed.set()), daemon=True)
    worker.start()
    deadline = time.monotonic() + 10
    while not list(tmp_path.glob("written.*.reached")) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert [p.read_text() for p in tmp_path.glob("written.*.reached")] == ["1"]
    time.sleep(0.1)
    assert not passed.is_set(), "the barrier must hold until released"
    (tmp_path / "written.release").write_text("go")
    worker.join(5)
    assert passed.is_set()
    module.barrier(module.WRITTEN)  # released barriers stay open; the arrival is still counted
    assert [p.read_text() for p in tmp_path.glob("written.*.reached")] == ["2"]


def test_skip_passes_the_first_arrivals(configure, tmp_path):
    module = configure(SYAMI_TEST_BARRIER_DIR=tmp_path, SYAMI_TEST_BARRIER_SKIP=2, SYAMI_TEST_BARRIER_TIMEOUT=0.2)
    started = time.monotonic()
    module.barrier(module.ADMITTED)
    module.barrier(module.ADMITTED)
    assert time.monotonic() - started < 0.15
    assert not list(tmp_path.glob("*.timeout"))
    module.barrier(module.ADMITTED)  # the third waits, then times out (nothing releases it)
    assert [p.read_text() for p in tmp_path.glob("admitted.*.timeout")] == ["3"]


def test_only_listed_names_stop(configure, tmp_path):
    module = configure(SYAMI_TEST_BARRIER_DIR=tmp_path, SYAMI_TEST_BARRIERS="retired",
                       SYAMI_TEST_BARRIER_TIMEOUT=0.2)
    module.barrier(module.CLAIMED)
    assert list(tmp_path.iterdir()) == []
    module.barrier(module.RETIRED)
    assert len(list(tmp_path.glob("retired.*.timeout"))) == 1


def test_timeout_lets_a_forgotten_barrier_continue(configure, tmp_path):
    module = configure(SYAMI_TEST_BARRIER_DIR=tmp_path, SYAMI_TEST_BARRIER_TIMEOUT=0.1)
    started = time.monotonic()
    module.barrier(module.BEFORE_OPTIMIZE)
    assert 0.09 <= time.monotonic() - started < 5
