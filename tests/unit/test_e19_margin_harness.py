"""The E19 margin experiment harness (spikes/e19_margin), without a disposable volume: protocol arithmetic,
outcome detection from filesystem state, positive controls, the decision rule, the guard's path boundary and
static checks of the scripts. Nothing here creates, attaches or recycles anything."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from spikes.e19_margin import protocol as P

ROOT = Path(__file__).resolve().parents[2]
CAP = 153 * P.MB


def state(bytes_, records=()):
    return P.BinState(bytes_, len(records), tuple(P.BinRecord(f"X:\\$R{i}", o, s) for i, (o, s) in enumerate(records)))


def call(case="A", margin=10 * P.MB, before=None, after=None, exists=False, source="X:\\syami_e19_x\\A\\m1.syami-e19",
         logical=100 * P.MB, control=False, reported="X:\\$Rnew"):
    return P.CallRecord("c1", case, 1, margin, "x", control, 0, source, logical, logical, before or state(0),
                        after or state(logical, [(source, logical)]), exists, reported)


# --- grid and cases -------------------------------------------------------------------------------------------

def test_grid_is_ascending_in_bytes_and_merges_duplicates():
    grid = P.grid_bytes(CAP, 4096)
    values = [v for v, _ in grid]
    assert values == sorted(values) and len(values) == len(set(values)) == 7
    assert grid[1] == (4096, ["1 cluster"]) and (int(CAP * 0.05), ["5 %"]) in grid
    merged = P.grid_bytes(400 * P.MB, P.MB)  # 1 cluster == 1 MB here
    assert (P.MB, ["1 cluster", "1 MB"]) in merged


def test_cases_cover_the_protocol():
    cases = P.plan_cases(CAP, 4096)
    kinds = [c.case for c in cases]
    assert kinds.count("A") == 7 and kinds.count("C") == 7 and kinds.count("D") == 1
    assert {c.case for c in cases if c.positive_control} == {"A+", "B+"}
    assert all(c.prefill * CAP + (c.margin or 0) < CAP for c in cases if c.case == "B")
    assert not [c for c in cases if c.case == "B" and c.prefill == 0.95 and c.margin == int(CAP * 0.10)]  # no room


def test_item_sizes_leave_exactly_the_margin():
    a = P.Case("A", 10 * P.MB, "10 MB")
    assert P.item_sizes(a, CAP, 0) == [CAP - 10 * P.MB]
    batch = P.item_sizes(P.Case("C", P.MB, "1 MB", items=5), CAP, 0)
    assert len(batch) == 5 and sum(batch) == CAP - P.MB
    assert P.item_sizes(P.Case("B", P.MB, "1 MB", prefill=0.5), CAP, CAP // 2) == [CAP - P.MB - CAP // 2]
    assert P.item_sizes(P.Case("A+", None, "C + 1 MB", positive_control=True), CAP, 0) == [CAP + P.MB]
    assert P.item_sizes(P.Case("B+", None, "C + 1 MB", prefill=0.8, positive_control=True), CAP, 100) == [CAP + P.MB - 100]
    assert P.item_sizes(a, CAP, CAP) == []  # no room: not applicable


# --- outcomes from filesystem state -------------------------------------------------------------------------------

def test_clean_call_and_absolute_accounting_error():
    record = call(after=state(100 * P.MB - 4096, [("X:\\syami_e19_x\\A\\m1.syami-e19", 100 * P.MB)]))
    assert not record.evicted and not record.permanently_deleted
    assert record.accounting_error == 4096  # |delta - logical|, delta below logical
    over = call(after=state(100 * P.MB + 8192, [("X:\\syami_e19_x\\A\\m1.syami-e19", 100 * P.MB)]))
    assert over.accounting_error == 8192


def test_eviction_is_an_older_record_missing_after_the_call():
    old = ("X:\\syami_e19_x\\prefill\\m0.syami-e19", 50 * P.MB)
    before = state(50 * P.MB, [old])
    after = P.BinState(100 * P.MB, 1, (P.BinRecord("X:\\$Rnew", "X:\\syami_e19_x\\A\\m1.syami-e19", 100 * P.MB),))
    record = call(before=before, after=after)
    assert record.evicted == [old[0]] and record.accounting_error is None


def test_permanent_deletion_ignores_what_the_api_reported():
    gone = call(after=state(0), reported="X:\\$Rclaimed")  # the shell claimed a bin item; the bin has none
    assert gone.permanently_deleted
    kept = call(after=state(0), exists=True, reported=None)
    assert not kept.permanently_deleted


def test_positive_controls_are_verified_from_the_filesystem():
    oversized = call("A+", None, after=state(0), control=True, reported="X:\\$Rclaimed")
    assert P.control_passed(oversized)
    recycled_after_all = call("A+", None, control=True)  # an $I record names it: not a permanent deletion
    assert not P.control_passed(recycled_after_all)
    old = ("X:\\syami_e19_x\\prefill\\m0.syami-e19", 50 * P.MB)
    evicted = call("B+", None, before=state(50 * P.MB, [old]),
                   after=P.BinState(CAP, 1, (P.BinRecord("X:\\$Rnew", "X:\\syami_e19_x\\B+\\m1.syami-e19", CAP),)),
                   control=True)
    assert P.control_passed(evicted)
    no_eviction = call("B+", None, before=state(50 * P.MB, [old]),
                       after=state(CAP, [old, ("X:\\syami_e19_x\\B+\\m1.syami-e19", 10)]), control=True)
    assert not P.control_passed(no_eviction)


# --- margins and recommendation ------------------------------------------------------------------------------------

def _records(margins_bad: set[int], error: int = 0, capacity: int = CAP, cluster: int = 4096):
    out = []
    for margin, _ in P.grid_bytes(capacity, cluster):
        if margin in margins_bad:
            out.append(call(margin=margin, after=state(0)))  # permanently deleted
        else:
            out.append(call(margin=margin, after=state(100 * P.MB + error, [("X:\\syami_e19_x\\A\\m1.syami-e19", 1)])))
    return out


def test_m_star_and_next_step():
    grid = [v for v, _ in P.grid_bytes(CAP, 4096)]
    result = P.configuration_result("c1", CAP, 4096, _records({0, 4096}))
    assert result.m_star == grid[2] and result.next_step == grid[3] and result.defensible
    assert result.next_fraction == pytest.approx(grid[3] / CAP)


def test_accounting_error_raises_m_star():
    grid = [v for v, _ in P.grid_bytes(CAP, 4096)]
    result = P.configuration_result("c1", CAP, 4096, _records(set(), error=2 * P.MB))
    assert result.m_star == next(v for v in grid if v > 2 * P.MB)


def test_eviction_at_ten_percent_means_no_defensible_margin():
    result = P.configuration_result("c1", CAP, 4096, _records({int(CAP * 0.10)}))
    assert not result.defensible and "10 %" in result.reason


def test_recommendation_formula_with_floor():
    small = P.ConfigurationResult("c5", 50 * P.MB, 10 * P.MB, int(50 * P.MB * 0.025) + 20 * P.MB, 0, True, "ok")
    large = P.ConfigurationResult("c2", 400 * P.MB, P.MB, int(400 * P.MB * 0.05), 0, True, "ok")
    controls = [call("A+", None, after=state(0), control=True),
                call("B+", None, before=state(1, [("X:\\syami_e19_x\\p\\m.syami-e19", 1)]),
                     after=state(2, []), control=True)]
    rec = P.recommend([small, large], controls)
    f = max(small.next_fraction or 0, large.next_fraction or 0)
    assert rec.valid and rec.fraction == pytest.approx(f)
    for result in (small, large):
        assert (rec.margin(result.capacity) or 0) >= (result.next_step or 0)  # every configuration covered


def test_recommendation_invalid_without_passing_controls():
    ok = P.ConfigurationResult("c1", CAP, P.MB, 10 * P.MB, 0, True, "ok")
    assert not P.recommend([ok], []).valid
    failed = [call("A+", None, control=True), call("B+", None, control=True)]
    assert not P.recommend([ok], failed).valid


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


def test_scripts_keep_the_identity_safeguards():
    setup = (ROOT / "spikes" / "e19_margin" / "vhd_setup_e19.ps1").read_text(encoding="utf-8")
    teardown = (ROOT / "spikes" / "e19_margin" / "vhd_teardown_e19.ps1").read_text(encoding="utf-8")
    runner = (ROOT / "spikes" / "e19_margin" / "run_e19_margin.py").read_text(encoding="utf-8")
    for needle in ("Get-DiskImage -ImagePath $vhdx | Get-Disk", "File Backed Virtual", "$d.Number -eq 0",
                   "Assert-SameDisk", "'syami_e19_vhd'", "SYAMI_E19_C5", "-AllocationUnitSize"):
        assert needle in setup, needle
    assert setup.count("Assert-SameDisk") >= 3  # re-verified before every partition and format
    for needle in ("syami_e19_vhd", "$identity.disk.guid", "Dismount-DiskImage", "after_teardown.json"):
        assert needle in teardown, needle
    import ast

    names = {n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(ast.parse(runner))
             if isinstance(n, (ast.Attribute, ast.Name))}
    assert not {"SHEmptyRecycleBinW", "SHEmptyRecycleBin", "EmptyRecycleBin"} & names  # code, not docstrings
    assert runner.count("guard(") >= 7 and "query_bin(\"C:\\\\\")" in runner
