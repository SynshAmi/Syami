"""E19 Recycle Bin margin experiment runner, reduced protocol (docs/spikes/E19_MARGIN_PROTOCOL.md).

Runs UNELEVATED, between the elevated `vhd_setup_e19.ps1` and `vhd_teardown_e19.ps1`:

    .venv\\Scripts\\python spikes\\e19_margin\\run_e19_margin.py <root>\\identity.json   # the experiment
    .venv\\Scripts\\python spikes\\e19_margin\\run_e19_margin.py --plan                 # list the cases only

Safety boundaries:
- Every path it creates, recycles, restores or deletes is checked by `Guard` first: inside `X:\\syami_e19_x\\` or
  that volume's `$Recycle.Bin\\<SID>\\` folder, with the letter still resolving to the recorded volume GUID on the
  recorded test disk (never disk 0).
- It only creates files named `*.syami-e19` beginning with a marker header. Emptying the test bin restores and
  then deletes **only** records whose original path is inside the test folder; any other record aborts the run.
  `SHEmptyRecycleBin` is never called.
- The C: Recycle Bin is only read (size and count), before and after, to show it was untouched.
- Registry: none written. Windows creates the test volume's per-user `BitBucket\\Volume\\{GUID}` key on first
  use; if it did not exist before, the runner deletes it at the end.
Outputs: `<root>\\e19_calls.jsonl` (one record per recycle call) and `<root>\\e19_summary.json`.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "src"))

from spikes.e19_margin import protocol as P  # noqa: E402

TEST_DIR = "syami_e19_x"
ROLE = "c1"
NOMINAL_CAPACITY = 153 * P.MB  # M1 round 2: Windows' default on a 1.5 GB NTFS volume (for --plan only)


class Abort(RuntimeError):
    """Something not created by this experiment was found, or a volume check failed: stop, touch nothing more."""


def write_marker(path: Path, size: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pattern = (P.MARKER_HEADER * (1 << 16))[:1 << 20]
    with open(path, "xb") as handle:
        handle.write(P.MARKER_HEADER[:size])
        remaining = size - min(size, len(P.MARKER_HEADER))
        while remaining > 0:
            chunk = pattern[:min(len(pattern), remaining)]
            handle.write(chunk)
            remaining -= len(chunk)
        handle.flush()
        os.fsync(handle.fileno())


class Volume:
    def __init__(self, guard):
        from syami.infrastructure.filesystem import recycle_bin as rb

        self.rb = rb
        self.guard = guard
        self.letter = guard.letter(ROLE)
        self.root = f"{self.letter}:\\"
        self.test = Path(f"{self.letter}:\\{TEST_DIR}")
        self.sequence = 0
        self.late_losses: list[str] = []  # bin items found missing at clean-up, after their call was measured

    def bin_folder(self) -> str:
        return self.rb.bin_folder(self.root)

    def state(self) -> P.BinState:
        size, count = self.rb.query_bin(self.root)
        records = []
        folder = self.bin_folder()
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                if name.startswith("$I"):
                    try:
                        entry = self.rb.parse_info_file(os.path.join(folder, name))
                    except FileNotFoundError:  # removed by Windows since the listing; the next read sees it gone
                        continue
                    records.append(P.BinRecord(entry.data_path, entry.original_path, entry.size,
                                               data_present=os.path.lexists(entry.data_path)))
        return P.BinState(size, count, tuple(records))

    def capacity(self) -> int:
        settings = self.rb.bin_settings(self.root)
        if settings.capacity is None or settings.disabled:
            raise Abort("Recycle Bin capacity unreadable or bin disabled on the test volume")
        return settings.capacity

    def marker(self, case: str, size: int) -> Path:
        self.sequence += 1
        path = self.test / case / f"m{self.sequence:06d}{P.MARKER_SUFFIX}"
        self.guard(path)
        write_marker(path, size)
        return path

    def recycle(self, path: Path):
        self.guard(path)
        return self.rb.WindowsRecycleBin().recycle(str(path))

    def clear(self) -> None:
        """Restore and delete only this experiment's records; verify the bin is empty."""
        folder = self.bin_folder()
        prefix = os.path.normcase(str(self.test) + os.sep)
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                if not name.startswith("$I"):
                    continue
                info = os.path.join(folder, name)
                try:
                    entry = self.rb.parse_info_file(info)
                except FileNotFoundError:  # Windows removed the whole record since the listing (deferred eviction)
                    self.late_losses.append(f"{name} (record removed by Windows during clean-up)")
                    continue
                if not os.path.normcase(entry.original_path).startswith(prefix):
                    raise Abort("a Recycle Bin record not made by this experiment: refusing to continue")
                self.guard(info)
                self.guard(entry.data_path)
                self.guard(entry.original_path)
                restored = False
                if os.path.lexists(entry.data_path):
                    os.makedirs(os.path.dirname(entry.original_path), exist_ok=True)
                    from syami.infrastructure.filesystem.operations import move_no_replace

                    try:
                        move_no_replace(entry.data_path, entry.original_path)
                        restored = True
                    except FileNotFoundError:  # the $R vanished between the check and the move
                        pass
                if not restored:  # never hidden: a loss after measurement invalidates the run
                    self.late_losses.append(f"{entry.original_path} ($R missing at clean-up)")
                if os.path.lexists(info):
                    os.remove(info)
        if self.test.exists():
            for child in self.test.iterdir():
                self.guard(child)
                if child.is_dir():
                    shutil.rmtree(child)
                elif child.name.endswith(P.MARKER_SUFFIX):
                    child.unlink()
                else:
                    raise Abort(f"an unexpected file in the test folder: {child.name}")
        if self.state().count != 0:
            raise Abort("the test bin is not empty after clearing")


def bitbucket_key(volume) -> str:
    from syami.infrastructure.filesystem.operations import volume_guid

    guid = volume_guid(volume.root)
    if not guid:
        raise Abort("no volume GUID for the test volume")
    return rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{guid}"


def run_call(volume: Volume, case: P.Case, repetition: int, path: Path, logical: int, writer) -> P.CallRecord:
    before = volume.state()
    outcome = volume.recycle(path)
    after, settled = P.settle(volume.state)  # deferred eviction: wait until the bin stops changing
    if not settled:
        raise Abort(f"the test bin was still changing {P.SETTLE_MAX:.0f} s after {case.case} {case.margin_label}")
    record = P.CallRecord(case.case, repetition, case.margin, case.margin_label, case.positive_control, str(path),
                          logical, before, after, os.path.lexists(path), outcome.bin_item, outcome.detail or None)
    writer.write(json.dumps({**asdict(record), "evicted": record.evicted,
                             "permanently_deleted": record.permanently_deleted,
                             "accounting_error": record.accounting_error}) + "\n")
    writer.flush()
    return record


def prefill(volume: Volume, target: int) -> list[str]:
    """Four oldest-first markers totalling `target`, 2 s apart so eviction order is identifiable."""
    piece = target // 4
    paths = []
    for i in range(4):
        path = volume.marker("prefill", piece if i < 3 else target - 3 * piece)
        volume.recycle(path)
        paths.append(str(path))
        time.sleep(2)
    return paths


def ready(volume: Volume, case: P.Case, capacity: int) -> P.BinState:
    """Prefill if the case needs it, then verify the starting state from the filesystem; abort if invalid."""
    target = int(case.prefill * capacity) if case.prefill else 0
    markers = prefill(volume, target) if target else []
    state = volume.state()
    problems = P.check_start(state, markers, target)
    if problems:
        raise Abort(f"invalid starting state for {case.case} {case.margin_label}: " + "; ".join(problems))
    return state


def run(identity: Path, repetitions: int) -> int:
    from spikes.m1.xdrive.volguard import Guard
    from syami.infrastructure.filesystem import recycle_bin as rb
    import winreg

    guard = Guard(identity, rb.current_user_sid(), test_dir=TEST_DIR)
    root = identity.parent
    host_before = rb.query_bin("C:\\")
    records: list[P.CallRecord] = []
    volume = Volume(guard)
    guard.verify_volume(volume.letter)
    key = bitbucket_key(volume)
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, key).Close()
        created_key = False
    except OSError:
        created_key = True
    try:
        with open(root / "e19_calls.jsonl", "w", encoding="utf-8") as writer:
            volume.recycle(volume.marker("prime", 4096))  # Windows initialises the volume's bin on first use
            volume.clear()
            capacity = volume.capacity()
            for case in P.plan_cases(capacity):
                for repetition in range(1, repetitions + 1):
                    volume.clear()
                    size = P.item_size(case, capacity, ready(volume, case, capacity).bytes)
                    if size is None:
                        raise Abort(f"no room for {case.case} {case.margin_label}: a planned case cannot run")
                    records.append(run_call(volume, case, repetition, volume.marker(case.case, size), size, writer))
            volume.clear()
    finally:
        if created_key:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass
    host_after = rb.query_bin("C:\\")
    result = P.verdict(capacity, records, host_unchanged=host_before == host_after, repetitions=repetitions,
                       late_losses=tuple(volume.late_losses))
    summary = {"verdict": asdict(result),
               "calls": [{"case": r.case, "margin": r.margin_label, "repetition": r.repetition,
                          "evicted": len(r.evicted), "permanently_deleted": r.permanently_deleted,
                          "accounting_error": r.accounting_error} for r in records],
               "controls": [{"case": r.case, "repetition": r.repetition, "passed": P.control_passed(r)}
                            for r in records if r.positive_control],
               "host_bin_unchanged": host_before == host_after, "host_bin": [host_before, host_after],
               "volume_checks": guard.checks, "repetitions": repetitions,
               "missing_calls": P.missing_calls(capacity, records, repetitions),
               "late_losses": volume.late_losses, "settle_seconds": [P.SETTLE_STABLE, P.SETTLE_MAX]}
    (root / "e19_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary["verdict"], indent=1))
    print(f"host_bin_unchanged: {summary['host_bin_unchanged']}")
    status = P.exit_status(result)
    print({0: "E19 VALID: P-013 SUPPORTED", 1: "E19 VALID: P-013 NOT SUPPORTED",
           2: "E19 INVALID: the result cannot be accepted"}[status])
    return status


def show_plan() -> int:
    cases = P.plan_cases(NOMINAL_CAPACITY)
    print(f"{ROLE}: NTFS 1.5 GB, nominal bin capacity {NOMINAL_CAPACITY // P.MB} MB, "
          f"{len(cases)} cases x {P.REPETITIONS} repetitions = {len(cases) * P.REPETITIONS} measured calls")
    for case in cases:
        print(f"   {case.case:3} margin {case.margin_label:16} prefill {case.prefill:.0%}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E19 Recycle Bin margin experiment (disposable VHDX only)")
    parser.add_argument("identity", nargs="?", help="identity.json written by vhd_setup_e19.ps1")
    parser.add_argument("--plan", action="store_true", help="list the cases; touch nothing")
    parser.add_argument("--repetitions", type=int, default=P.REPETITIONS)
    args = parser.parse_args(argv)
    if args.plan:
        return show_plan()
    if not args.identity:
        parser.error("identity.json is required (or --plan)")
    identity = Path(args.identity)
    if identity.parent.name != "syami_e19_vhd":
        raise SystemExit("Refusing: identity.json must be in the dedicated syami_e19_vhd folder")
    try:
        return run(identity, args.repetitions)
    except Abort as error:
        print(f"ABORTED: {error}. Nothing outside the test volume was touched; run the teardown.")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
