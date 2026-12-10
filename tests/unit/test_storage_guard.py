"""Group 0 storage safety: the free-space guard, its settings, and storage accounting (no real disk pressure:
free space comes from tests/storage_fakes.FakeDisk)."""
import json
import os
from pathlib import Path

import pytest

from syami.infrastructure.runtime import disk_space
from syami.infrastructure.runtime.disk_space import (
    DEFAULT_MIN_FREE_GB,
    GB,
    StorageGuard,
    is_disk_full,
    parse_settings,
    save_settings,
)
from syami.infrastructure.runtime.storage_accounting import StorageAccounting, measure
from tests.storage_fakes import FakeDisk, guard

RESERVE = int(DEFAULT_MIN_FREE_GB * GB)


# --- settings ------------------------------------------------------------------------------------------------

def test_the_default_reserve_is_10_gb():
    assert parse_settings({}).min_free_bytes == 10 * GB
    assert parse_settings({}).problem is None


@pytest.mark.parametrize("value", [-5, 0, 0.5, "10", None, True, float("nan"), float("inf"), 20_000, [10]])
def test_an_invalid_reserve_never_applies(value):
    parsed = parse_settings({"storage": {"min_free_gb": value}})
    assert parsed.min_free_bytes == RESERVE  # the default, never the invalid value
    assert parsed.problem


def test_a_valid_reserve_applies():
    assert parse_settings({"storage": {"min_free_gb": 25}}).min_free_bytes == 25 * GB
    assert parse_settings({"storage": {"min_free_gb": 2.5}}).min_free_bytes == int(2.5 * GB)


def test_an_unreadable_settings_file_keeps_the_default_and_says_so():
    parsed = parse_settings(None)
    assert parsed.min_free_bytes == RESERVE and parsed.problem


def test_saving_validates_and_keeps_other_sections(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps({"llm": {"enabled": True}}), encoding="utf-8")
    assert save_settings(tmp_path, -1) is not None  # refused
    assert save_settings(tmp_path, 15) is None
    data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert data == {"llm": {"enabled": True}, "storage": {"min_free_gb": 15}}


def test_the_guard_rereads_settings_when_the_file_changes(tmp_path):
    g, disk = guard(tmp_path, free=20 * GB)
    assert g.check("publish", 0).ok
    save_settings(tmp_path, 30)
    os.utime(tmp_path / "settings.json", ns=(1, 1))  # a different mtime even within the clock's resolution
    verdict = g.check("publish", 0)
    assert not verdict.ok and verdict.reason == "insufficient_free_space" and verdict.reserve_bytes == 30 * GB


# --- checks --------------------------------------------------------------------------------------------------

def test_above_the_reserve_is_allowed(tmp_path):
    g, _ = guard(tmp_path, free=50 * GB)
    verdict = g.check("publish", 64 * 2**20)
    assert verdict.ok and verdict.reason is None and g.blocked() == {}


def test_exactly_at_the_reserve_after_the_operation_is_allowed(tmp_path):
    g, _ = guard(tmp_path, free=RESERVE + 1000)
    assert g.check("publish", 1000).ok  # free - estimate == reserve


def test_exactly_at_the_reserve_with_a_write_pending_is_refused(tmp_path):
    g, _ = guard(tmp_path, free=RESERVE)
    assert g.check("publish", 0).ok  # nothing to write: at the reserve is still allowed
    verdict = g.check("publish", 1)
    assert not verdict.ok and verdict.reason == "operation_exceeds_reserve"


def test_below_the_reserve_is_refused(tmp_path):
    g, _ = guard(tmp_path, free=RESERVE - 1)
    verdict = g.check("scan", 0)
    assert not verdict.ok and verdict.reason == "insufficient_free_space"
    assert g.blocked()["scan"] is verdict


def test_an_operation_whose_estimated_peak_would_cross_the_reserve_is_refused(tmp_path):
    g, _ = guard(tmp_path, free=RESERVE + 2 * GB)
    assert g.check("maintenance", 1 * GB).ok
    verdict = g.check("maintenance", 3 * GB)
    assert not verdict.ok and verdict.reason == "operation_exceeds_reserve" and verdict.estimate_bytes == 3 * GB
    assert "estimated need" in verdict.describe()


def test_a_failed_disk_query_refuses(tmp_path):
    g, disk = guard(tmp_path)
    disk.fail = True
    verdict = g.check("publish", 0)
    assert not verdict.ok and verdict.reason == "free_space_unknown" and verdict.free_bytes is None
    assert g.free_space() == (None, None)


def test_a_missing_data_folder_is_measured_on_its_nearest_existing_parent(tmp_path):
    g, disk = guard(tmp_path / "not" / "created" / "yet")
    assert g.check("publish", 0).ok
    assert not (tmp_path / "not").exists()  # checking never creates the folder


def test_space_becoming_insufficient_between_checks(tmp_path):
    g, disk = guard(tmp_path, free=RESERVE + 5 * GB)
    assert g.check("publish", 64 * 2**20).ok
    disk.free = RESERVE - 1  # another program filled the disk meanwhile
    assert not g.check("publish", 64 * 2**20).ok
    assert disk.calls == 2  # measured fresh each time, never cached


def test_a_refusal_is_remembered_per_operation_until_that_operation_passes(tmp_path):
    g, disk = guard(tmp_path, free=RESERVE + GB // 2)
    assert not g.check("maintenance", GB).ok
    assert g.check("publish", 64 * 2**20).ok  # a smaller operation passing does not clear maintenance's refusal
    assert set(g.blocked()) == {"maintenance"}
    disk.free = RESERVE + 5 * GB
    assert g.check("maintenance", GB).ok
    assert g.blocked() == {}


def test_the_temporary_folder_on_another_drive_needs_the_reserve_too(tmp_path):
    disk = FakeDisk(free=500 * GB)
    other = "q:" if not str(tmp_path).lower().startswith("q:") else "r:"
    disk.free_by_drive[other] = RESERVE - 1
    g = StorageGuard(tmp_path, disk_usage=disk, temp_dir=Path(other + "\\temp"))
    verdict = g.check("publish", 0)
    assert not verdict.ok and verdict.reason == "temporary_storage_unavailable"
    disk.free_by_drive[other] = None  # cannot be measured
    assert g.check("publish", 0).reason == "temporary_storage_unavailable"
    assert g.check("scan", 0).ok  # a scan writes only the database


def test_the_temporary_folder_on_the_same_drive_is_covered_by_the_main_check(tmp_path):
    disk = FakeDisk(free=500 * GB)
    g = StorageGuard(tmp_path, disk_usage=disk, temp_dir=tmp_path / "temp")
    assert g.check("publish", 0).ok and disk.calls == 1


def test_a_disk_full_write_is_recorded_as_a_refusal(tmp_path):
    g, _ = guard(tmp_path)
    verdict = g.record_disk_full("publish", OSError(28, "No space left on device"))
    assert not verdict.ok and verdict.reason == "disk_full" and g.blocked()["publish"] is verdict


@pytest.mark.parametrize("error, full", [
    (OSError(28, "No space left on device"), True),
    (RuntimeError("LanceError(IO): There is not enough space on the disk. (os error 112)"), True),
    (RuntimeError("lance error: commit conflict"), False),
    (ValueError("bad value"), False),
])
def test_disk_full_errors_are_recognised(error, full):
    assert is_disk_full(error) is full


def test_a_wrapped_disk_full_error_is_recognised():
    try:
        try:
            raise OSError(28, "No space left on device")
        except OSError as inner:
            raise RuntimeError("Could not write 'chunks'") from inner
    except RuntimeError as outer:
        assert is_disk_full(outer)


def test_one_guard_per_data_folder(tmp_path):
    assert disk_space.guard_for(tmp_path) is disk_space.guard_for(tmp_path / "." )
    assert disk_space.guard_for(tmp_path) is not disk_space.guard_for(tmp_path / "other")


def test_a_state_change_is_logged_once_not_at_every_check(tmp_path, caplog):
    g, disk = guard(tmp_path, free=RESERVE - 1)
    with caplog.at_level("INFO", logger="syami.infrastructure.runtime.disk_space"):
        for _ in range(20):
            g.check("publish", 0)
        disk.free = 100 * GB
        g.check("publish", 0)
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    infos = [r for r in caplog.records if r.levelname == "INFO"]
    assert len(warnings) == 1 and len(infos) == 1


# --- accounting ----------------------------------------------------------------------------------------------

def _file(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def test_an_empty_or_missing_data_folder(tmp_path):
    missing = measure(tmp_path / "missing")
    assert not missing.exists and missing.total.bytes == 0 and missing.complete
    assert not (tmp_path / "missing").exists()
    empty = measure(tmp_path)
    assert empty.exists and empty.total.files == 0


def test_a_partially_initialised_folder_without_an_index(tmp_path):
    _file(tmp_path / "syami.db", 4096)
    report = measure(tmp_path)
    assert report.categories["database"].bytes == 4096 and report.indexes == {}
    assert report.index_total().bytes == 0


def test_every_file_is_counted_once_in_its_category(tmp_path):
    _file(tmp_path / "syami.db", 1000)
    _file(tmp_path / "syami.db-wal", 300)
    _file(tmp_path / "syami.db-shm", 32)
    _file(tmp_path / "lancedb" / "chunks.lance" / "data" / "a.lance", 5000)
    _file(tmp_path / "lancedb" / "chunks.lance" / "_indices" / "u1" / "part.lance", 700)
    _file(tmp_path / "lancedb" / "chunks.lance" / "_versions" / "1.manifest", 90)
    _file(tmp_path / "lancedb" / "chunks.lance" / "_transactions" / "0-x.txn", 40)
    _file(tmp_path / "lancedb" / "chunks.lance" / "_deletions" / "0-1-2.arrow", 20)
    _file(tmp_path / "lancedb-3" / "documents.lance" / "data" / "b.lance", 800)
    _file(tmp_path / "models" / "all-minilm" / "model.safetensors", 2000)
    _file(tmp_path / "models" / ".staging-123" / "part", 50)
    _file(tmp_path / "logs" / "syami.log", 60)
    _file(tmp_path / "settings.json.tmp", 7)
    _file(tmp_path / "settings.json", 11)
    report = measure(tmp_path)
    c = report.categories
    assert (c["database"].bytes, c["database_journal"].bytes) == (1000, 332)
    assert (c["index_data"].bytes, c["index_fulltext"].bytes, c["index_metadata"].bytes) == (5800, 700, 150)
    assert (c["models"].bytes, c["model_staging"].bytes, c["logs"].bytes) == (2000, 50, 60)
    assert (c["temporary"].bytes, c["other"].bytes) == (7, 11)
    assert report.index_total("lancedb").bytes == 5850 and report.index_total("lancedb-3").bytes == 800
    on_disk = sum(f.stat().st_size for f in tmp_path.rglob("*") if f.is_file())
    assert report.total.bytes == on_disk and report.total.files == 14  # nothing twice, nothing missed
    assert report.total.on_disk >= report.total.bytes


def test_links_are_not_followed(tmp_path):
    _file(tmp_path / "home" / "syami.db", 100)
    _file(tmp_path / "elsewhere" / "big", 10_000)
    try:
        os.symlink(tmp_path / "elsewhere", tmp_path / "home" / "link", target_is_directory=True)
    except OSError:
        pytest.skip("creating a symbolic link needs Developer Mode or elevation on this machine")
    assert measure(tmp_path / "home").total.bytes == 100


def test_a_large_folder_stops_counting_and_says_it_is_incomplete(tmp_path):
    for number in range(30):
        _file(tmp_path / "lancedb" / "chunks.lance" / "_versions" / f"{number}.manifest", 10)
    report = measure(tmp_path, max_entries=10)
    assert not report.complete and report.total.files <= 10


def test_accounting_is_cached_and_can_be_invalidated(tmp_path):
    now = [0.0]
    calls = []

    def counting_measure(root, max_entries):
        calls.append(root)
        return measure(root, max_entries)

    accounting = StorageAccounting(tmp_path, ttl=60, clock=lambda: now[0], measure_function=counting_measure)
    _file(tmp_path / "syami.db", 100)
    assert accounting.report().total.bytes == 100
    _file(tmp_path / "syami.db-wal", 50)
    assert accounting.report().total.bytes == 100 and len(calls) == 1  # cached
    now[0] = 61.0
    assert accounting.report().total.bytes == 150 and len(calls) == 2  # expired
    _file(tmp_path / "syami.db-shm", 5)
    accounting.invalidate()
    assert accounting.report().total.bytes == 155 and len(calls) == 3
    assert accounting.report(refresh=True) is not None and len(calls) == 4


def test_junctions_are_not_followed(tmp_path):
    import subprocess

    _file(tmp_path / "home" / "syami.db", 100)
    _file(tmp_path / "elsewhere" / "big", 10_000)
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "home" / "junction"),
                           str(tmp_path / "elsewhere")], capture_output=True)
    if made.returncode != 0:
        pytest.skip("could not create a junction here")
    assert measure(tmp_path / "home").total.bytes == 100
