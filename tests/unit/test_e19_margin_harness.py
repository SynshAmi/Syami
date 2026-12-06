"""The E19 margin experiment harness (spikes/e19_margin, reduced protocol), without a disposable volume: the
cases, outcome detection from filesystem state, positive controls, the verdict, the guard's path boundary and
static checks of the scripts. Nothing here creates, attaches or recycles anything."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from spikes.e19_margin import protocol as P

ROOT = Path(__file__).resolve().parents[2]
CAP = 153 * P.MB
SOURCE = "X:\\syami_e19_x\\A\\m1.syami-e19"


def state(bytes_, records=()):
    return P.BinState(bytes_, len(records), tuple(P.BinRecord(f"X:\\$R{i}", o, s) for i, (o, s) in enumerate(records)))


def call(case="A", margin=10 * P.MB, before=None, after=None, exists=False, source=SOURCE,
         logical=100 * P.MB, control=False, reported="X:\\$Rnew"):
    return P.CallRecord(case, 1, margin, "x", control, source, logical, before or state(0),
                        after or state(logical, [(source, logical)]), exists, reported)


# --- grid and cases -------------------------------------------------------------------------------------------

def test_grid_runs_from_the_boundary_to_p013():
    assert P.grid(CAP) == [(0, "0 (at capacity)"), (P.MB, "1 MB"), (10 * P.MB, "10 MB"), (50 * P.MB, "P-013")]
    assert P.p013_margin(2000 * P.MB) == 100 * P.MB  # 5 % once it exceeds 50 MB


def test_cases_are_the_five_scenarios_only():
    cases = P.plan_cases(CAP)
    kinds = [c.case for c in cases]
    assert kinds.count("A") == 4 and kinds.count("B") == 4  # empty bin; half-full bin; both to the boundary
    assert {c.case for c in cases if c.positive_control} == {"A+", "B+"}
    assert len(cases) * P.REPETITIONS == 30


def test_item_size_leaves_exactly_the_margin():
    assert P.item_size(P.Case("A", 10 * P.MB, "10 MB"), CAP, 0) == CAP - 10 * P.MB
    assert P.item_size(P.Case("B", P.MB, "1 MB", prefill=0.5), CAP, CAP // 2) == CAP - P.MB - CAP // 2
    assert P.item_size(P.Case("A+", None, "C + 1 MB", positive_control=True), CAP, 0) == CAP + P.MB
    assert P.item_size(P.Case("B+", None, "C + 1 MB", prefill=0.8, positive_control=True), CAP, 100) == CAP + P.MB - 100
    assert P.item_size(P.Case("A", 0, "0"), CAP, CAP) is None  # no room: not applicable


# --- outcomes from filesystem state -------------------------------------------------------------------------------

def test_clean_call_and_absolute_accounting_error():
    record = call(after=state(100 * P.MB - 4096, [(SOURCE, 100 * P.MB)]))
    assert not record.evicted and not record.permanently_deleted
    assert record.accounting_error == 4096
    assert call(after=state(100 * P.MB + 8192, [(SOURCE, 100 * P.MB)])).accounting_error == 8192


def test_eviction_is_an_older_record_missing_after_the_call():
    old = ("X:\\syami_e19_x\\prefill\\m0.syami-e19", 50 * P.MB)
    after = P.BinState(100 * P.MB, 1, (P.BinRecord("X:\\$Rnew", SOURCE, 100 * P.MB),))
    record = call(before=state(50 * P.MB, [old]), after=after)
    assert record.evicted == [old[0]] and record.accounting_error is None


def test_permanent_deletion_ignores_what_the_api_reported():
    assert call(after=state(0), reported="X:\\$Rclaimed").permanently_deleted  # claimed a bin item; none there
    assert not call(after=state(0), exists=True, reported=None).permanently_deleted


def test_positive_controls_are_verified_from_the_filesystem():
    assert P.control_passed(call("A+", None, after=state(0), control=True, reported="X:\\$Rclaimed"))
    assert not P.control_passed(call("A+", None, control=True))  # an $I record names it: not deleted
    old = ("X:\\syami_e19_x\\prefill\\m0.syami-e19", 50 * P.MB)
    evicted = call("B+", None, before=state(50 * P.MB, [old]),
                   after=P.BinState(CAP, 1, (P.BinRecord("X:\\$Rnew", "X:\\syami_e19_x\\B+\\m1.syami-e19", CAP),)),
                   control=True)
    assert P.control_passed(evicted)
    kept = call("B+", None, before=state(50 * P.MB, [old]), after=state(CAP, [old, ("X:\\syami_e19_x\\B+\\m.syami-e19", 1)]),
                control=True)
    assert not P.control_passed(kept)


# --- the verdict -----------------------------------------------------------------------------------------------------

def _controls():
    return [call("A+", None, after=state(0), control=True),
            call("B+", None, before=state(1, [("X:\\syami_e19_x\\p\\m.syami-e19", 1)]), after=state(2), control=True)]


def _records(bad: set[int], error: int = 0, repetitions: int = P.REPETITIONS):
    """A full run: every planned case, every repetition."""
    out = []
    for repetition in range(1, repetitions + 1):
        for case in P.plan_cases(CAP):
            if case.positive_control:
                record = _controls()[0 if case.case == "A+" else 1]
            elif case.margin in bad:
                record = call(case.case, case.margin, after=state(0))
            else:
                record = call(case.case, case.margin, after=state(100 * P.MB + error, [(SOURCE, 1)]))
            record.repetition = repetition
            out.append(record)
    return out


def verdict(records, host_unchanged=True):
    return P.verdict(CAP, records, host_unchanged=host_unchanged)


def test_clean_run_supports_p013():
    result = verdict(_records(set()))
    assert result.valid and result.supported and result.smallest_clean == 0 and P.exit_status(result) == 0


def test_failures_only_at_the_boundary_still_support_p013():
    result = verdict(_records({0, P.MB}))
    assert result.supported and result.smallest_clean == 10 * P.MB


def test_failure_one_step_below_p013_is_not_supported():
    result = verdict(_records({0, P.MB, 10 * P.MB}))
    assert result.valid and not result.supported and P.exit_status(result) == 1


def test_large_accounting_error_is_not_supported():
    assert not verdict(_records(set(), error=10 * P.MB)).supported


def test_invalid_without_passing_controls():
    records = [r for r in _records(set()) if not r.positive_control]
    assert not verdict(records).valid
    failed = _records(set())
    failed[[r.case for r in failed].index("B+")] = call("B+", None, control=True)  # one repetition fails
    result = verdict(failed)
    assert not result.valid and not result.supported and P.exit_status(result) == 2


def test_a_changed_host_bin_invalidates_an_otherwise_clean_run():
    result = verdict(_records(set()), host_unchanged=False)
    assert not result.valid and not result.supported and "C: Recycle Bin" in result.reason
    assert P.exit_status(result) == 2


def test_a_missing_or_duplicated_call_invalidates_the_run():
    records = _records(set())
    assert not P.missing_calls(CAP, records)
    for broken in (records[1:], records + records[:1], _records(set(), repetitions=2)):
        result = verdict(broken)
        assert not result.valid and not result.supported, result.reason
    assert not P.verdict(CAP, _records(set(), repetitions=2), host_unchanged=True, repetitions=2).valid


# --- incomplete $I/$R pairs and the starting state --------------------------------------------------------------

OLD = "X:\\syami_e19_x\\prefill\\m0.syami-e19"


def test_an_incomplete_pair_is_a_loss_not_a_recycle():
    lost_data = P.BinRecord("X:\\$R0", OLD, 50 * P.MB, data_present=False)
    record = call(before=state(50 * P.MB, [(OLD, 50 * P.MB)]),
                  after=P.BinState(150 * P.MB, 2, (lost_data, P.BinRecord("X:\\$R1", SOURCE, 100 * P.MB))))
    assert record.evicted == [OLD] and record.accounting_error is None  # the older marker's $R vanished
    only_info = call(after=P.BinState(0, 1, (P.BinRecord("X:\\$Rnew", SOURCE, 100 * P.MB, data_present=False),)))
    assert only_info.permanently_deleted  # an $I record without its data does not hold the source


def test_check_start_requires_exactly_the_markers_and_the_target():
    markers = [f"X:\\syami_e19_x\\prefill\\m{i}.syami-e19" for i in range(4)]
    good = state(CAP // 2, [(m, CAP // 8) for m in markers])
    assert P.check_start(good, markers, CAP // 2) == []
    assert P.check_start(state(0), [], 0) == []
    assert P.check_start(state(CAP // 2, [(m, CAP // 8) for m in markers[:3]]), markers, CAP // 2)  # one missing
    extra = state(CAP // 2, [(m, CAP // 8) for m in markers] + [("X:\\elsewhere\\x", 1)])
    assert any("unexpected" in p for p in P.check_start(extra, markers, CAP // 2))
    incomplete = P.BinState(CAP // 2, 4, tuple(P.BinRecord(f"X:\\$R{i}", m, CAP // 8, data_present=i != 2)
                                               for i, m in enumerate(markers)))
    assert any("incomplete" in p for p in P.check_start(incomplete, markers, CAP // 2))
    assert P.check_start(state(CAP // 4, [(m, CAP // 16) for m in markers]), markers, CAP // 2)  # short of target


# --- guard boundary and scripts ----------------------------------------------------------------------------------

def test_guard_allows_only_the_test_folder_and_the_test_bin(tmp_path, monkeypatch):
    from spikes.m1.xdrive.volguard import Guard, NotTestVolume

    identity = tmp_path / "identity.json"
    identity.write_text(json.dumps({"disk": {"number": 3}, "volumes": [
        {"role": "c1", "letter": "P", "volume_unique_id": "\\\\?\\Volume{x}\\", "partition_number": 2}]}))
    guard = Guard(identity, "S-1-5-21-1", test_dir="syami_e19_x")

    def letter_only(letter):  # the real check also compares the volume GUID and disk number (needs the VHDX)
        if letter.upper() not in guard.by_letter:
            raise NotTestVolume(letter)

    monkeypatch.setattr(guard, "verify_volume", letter_only)
    guard("P:\\syami_e19_x\\A\\m1.syami-e19")
    guard("P:\\$Recycle.Bin\\S-1-5-21-1\\$R1")
    for bad in ("P:\\syami_e19_x", "P:\\other\\x", "C:\\syami_e19_x\\x", "P:\\$Recycle.Bin\\S-1-5-21-2\\$R1",
                "P:\\syami_m1_x\\x"):
        with pytest.raises(NotTestVolume):
            guard(bad)
    zero = tmp_path / "zero.json"
    zero.write_text(json.dumps({"disk": {"number": 0}, "volumes": []}))
    with pytest.raises(NotTestVolume):
        Guard(zero, "S-1-5-21-1")


def test_runner_refuses_an_identity_outside_the_dedicated_folder(tmp_path):
    from spikes.e19_margin import run_e19_margin

    identity = tmp_path / "identity.json"
    identity.write_text("{}")
    with pytest.raises(SystemExit):
        run_e19_margin.main([str(identity)])


def test_plan_mode_touches_nothing(capsys):
    from spikes.e19_margin import run_e19_margin

    assert run_e19_margin.main(["--plan"]) == 0
    assert "30 measured calls" in capsys.readouterr().out


def test_scripts_keep_the_identity_safeguards():
    setup = (ROOT / "spikes" / "e19_margin" / "vhd_setup_e19.ps1").read_text(encoding="utf-8")
    teardown = (ROOT / "spikes" / "e19_margin" / "vhd_teardown_e19.ps1").read_text(encoding="utf-8")
    runner = (ROOT / "spikes" / "e19_margin" / "run_e19_margin.py").read_text(encoding="utf-8")
    for needle in ("Get-DiskImage -ImagePath $vhdx | Get-Disk", "File Backed Virtual", "$d.Number -eq 0",
                   "Assert-SameDisk", "'syami_e19_vhd'", "SYAMI_E19_C1", "maximum=4096", "$d.Size -ne 4GB"):
        assert needle in setup, needle
    assert "SYAMI_E19_C2" not in setup and "exFAT" not in setup  # the reduced protocol: one NTFS volume
    for needle in ("syami_e19_vhd", "$identity.disk.guid", "Dismount-DiskImage", "after_teardown.json"):
        assert needle in teardown, needle
    # a failed setup: the folder must start empty (checked before the transcript is written), the disk it
    # attached is detached by image path, and the teardown works without identity.json
    assert setup.index("is not empty") < setup.index("Start-Transcript")
    assert "Dismount-DiskImage -ImagePath $vhdx" in setup.split("catch {", 1)[1]
    assert "recovery mode" in teardown and "$disk.Size -ne 4GB" in teardown and "Get-Disk -Number" not in teardown
    import ast

    tree = ast.parse(runner)
    names = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(tree)
             if isinstance(n, (ast.Attribute, ast.Name))}
    assert not {"SHEmptyRecycleBinW", "SHEmptyRecycleBin", "EmptyRecycleBin"} & names  # code, not docstrings
    assert "SetValueEx" not in names  # no registry writes
    assert runner.count("guard(") >= 6 and "query_bin(\"C:\\\\\")" in runner


# --- deferred eviction (run 2, 2026-12-06): settle before measuring; losses at clean-up invalidate ------------

def test_settle_waits_until_the_bin_stops_changing():
    clock = [0.0]
    reads = iter([1, 1, 2, 2, 2] + [2] * 50)  # the bin changes once (a deferred eviction), then stays still
    value, settled = P.settle(lambda: next(reads), stable_for=3, max_wait=60, clock=lambda: clock[0],
                              sleep=lambda s: clock.__setitem__(0, clock[0] + s))
    assert value == 2 and settled and clock[0] >= 5  # 2 s until the change, then 3 s stable
    counter = iter(range(1000))
    value, settled = P.settle(lambda: next(counter), stable_for=3, max_wait=10, clock=lambda: clock[0],
                              sleep=lambda s: clock.__setitem__(0, clock[0] + s))
    assert not settled  # never still: reported, never treated as settled


def test_a_loss_found_after_measurement_invalidates_an_otherwise_clean_run():
    result = P.verdict(CAP, _records(set()), host_unchanged=True, late_losses=("P:\syami_e19_x\prefill\m82",))
    assert not result.valid and not result.supported and "after their call was measured" in result.reason


def test_clear_records_a_vanished_data_file_instead_of_crashing(tmp_path):
    from types import SimpleNamespace

    from spikes.e19_margin import run_e19_margin as R

    test = tmp_path / "syami_e19_x"
    (test / "prefill").mkdir(parents=True)
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    kept, lost = test / "prefill" / "m1.syami-e19", test / "prefill" / "m2.syami-e19"
    (bin_folder / "$Ia").write_bytes(b"")
    (bin_folder / "$Ra").write_bytes(b"data")
    (bin_folder / "$Ib").write_bytes(b"")  # its $R was evicted by Windows: missing
    entries = {"$Ia": (bin_folder / "$Ra", kept), "$Ib": (bin_folder / "$Rb", lost)}
    rb = SimpleNamespace(
        bin_folder=lambda root: str(bin_folder), query_bin=lambda root: (0, 0),
        parse_info_file=lambda info: SimpleNamespace(data_path=str(entries[os.path.basename(info)][0]),
                                                     original_path=str(entries[os.path.basename(info)][1]), size=4))
    volume = R.Volume.__new__(R.Volume)
    volume.rb, volume.guard, volume.root, volume.test, volume.late_losses = rb, lambda p: None, "P:\\", test, []  # pyrefly: ignore[bad-assignment]
    volume.clear()
    assert volume.late_losses == [f"{lost} ($R missing at clean-up)"]  # recorded, not hidden
    assert os.listdir(bin_folder) == []  # both records removed; the kept item was restored, then deleted


def test_clear_survives_the_data_file_vanishing_during_the_move(tmp_path, monkeypatch):
    """The run-2 crash: the $R existed when checked and was gone when moved (WinError 2)."""
    from types import SimpleNamespace

    from spikes.e19_margin import run_e19_margin as R
    from syami.infrastructure.filesystem import operations

    test = tmp_path / "syami_e19_x"
    test.mkdir()
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir()
    (bin_folder / "$Ic").write_bytes(b"")
    (bin_folder / "$Rc").write_bytes(b"data")
    original = test / "prefill" / "m3.syami-e19"

    def vanished(source, destination):
        os.remove(source)  # Windows evicts it at that moment
        raise FileNotFoundError(2, "The system cannot find the file specified")

    monkeypatch.setattr(operations, "move_no_replace", vanished)
    rb = SimpleNamespace(bin_folder=lambda root: str(bin_folder), query_bin=lambda root: (0, 0),
                         parse_info_file=lambda info: SimpleNamespace(data_path=str(bin_folder / "$Rc"),
                                                                      original_path=str(original), size=4))
    volume = R.Volume.__new__(R.Volume)
    volume.rb, volume.guard, volume.root, volume.test, volume.late_losses = rb, lambda p: None, "P:\\", test, []  # pyrefly: ignore[bad-assignment]
    volume.clear()
    assert volume.late_losses == [f"{original} ($R missing at clean-up)"] and os.listdir(bin_folder) == []
