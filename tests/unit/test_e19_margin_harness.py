"""The E19 margin experiment harness (spikes/e19_margin, reduced protocol), without a disposable volume: the
cases, outcome detection from filesystem state, positive controls, the verdict, the guard's path boundary and
static checks of the scripts. Nothing here creates, attaches or recycles anything."""
from __future__ import annotations

import json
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


def _records(bad: set[int], error: int = 0):
    out = []
    for margin, _ in P.grid(CAP):
        out.append(call(margin=margin, after=state(0)) if margin in bad
                   else call(margin=margin, after=state(100 * P.MB + error, [(SOURCE, 1)])))
    return out + _controls()


def test_clean_run_supports_p013():
    result = P.verdict(CAP, _records(set()))
    assert result.valid and result.supported and result.smallest_clean == 0


def test_failures_only_at_the_boundary_still_support_p013():
    result = P.verdict(CAP, _records({0, P.MB}))
    assert result.supported and result.smallest_clean == 10 * P.MB


def test_failure_one_step_below_p013_is_not_supported():
    result = P.verdict(CAP, _records({0, P.MB, 10 * P.MB}))
    assert result.valid and not result.supported


def test_large_accounting_error_is_not_supported():
    assert not P.verdict(CAP, _records(set(), error=10 * P.MB)).supported


def test_invalid_without_passing_controls():
    records = [r for r in _records(set()) if not r.positive_control]
    assert not P.verdict(CAP, records).valid
    failed = records + [call("A+", None, control=True), call("B+", None, control=True)]
    assert not P.verdict(CAP, failed).valid and not P.verdict(CAP, failed).supported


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
    import ast

    tree = ast.parse(runner)
    names = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(tree)
             if isinstance(n, (ast.Attribute, ast.Name))}
    assert not {"SHEmptyRecycleBinW", "SHEmptyRecycleBin", "EmptyRecycleBin"} & names  # code, not docstrings
    assert "SetValueEx" not in names  # no registry writes
    assert runner.count("guard(") >= 6 and "query_bin(\"C:\\\\\")" in runner
