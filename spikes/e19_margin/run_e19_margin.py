"""E19 Recycle Bin margin experiment runner (docs/spikes/E19_MARGIN_PROTOCOL.md). NOT RUN YET.

Runs UNELEVATED, between the elevated `vhd_setup_e19.ps1` and `vhd_teardown_e19.ps1`:

    .venv\\Scripts\\python spikes\\e19_margin\\run_e19_margin.py <root>\\identity.json            # the experiment
    .venv\\Scripts\\python spikes\\e19_margin\\run_e19_margin.py --plan                          # list the cases only

Safety boundaries:
- Every path it creates, recycles, restores or deletes is checked by `Guard` first: inside `X:\\syami_e19_x\\` or
  that volume's `$Recycle.Bin\\<SID>\\` folder, with the letter still resolving to the recorded volume GUID on the
  recorded test disk (never disk 0).
- It only creates files named `*.syami-e19` beginning with a marker header. Emptying a test bin restores and
  then deletes **only** records whose original path is inside the test folder; any other record aborts the run.
  `SHEmptyRecycleBin` is never called.
- The C: Recycle Bin is only read (size and count), before and after, to show it was untouched.
- The only registry writes are the per-user `BitBucket\\Volume\\{GUID}` keys of the test volumes (C5's
  `MaxCapacity`); keys that did not exist before the run are deleted at the end.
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
    def __init__(self, guard, role: str, configuration: P.Configuration):
        from syami.infrastructure.filesystem import recycle_bin as rb

        self.rb = rb
        self.guard = guard
        self.role = role
        self.configuration = configuration
        self.letter = guard.letter(role)
        self.root = f"{self.letter}:\\"
        self.test = Path(f"{self.letter}:\\{TEST_DIR}")
        self.sequence = 0

    # --- state --------------------------------------------------------------------------------------------

    def bin_folder(self) -> str:
        return self.rb.bin_folder(self.root)

    def state(self) -> P.BinState:
        size, count = self.rb.query_bin(self.root)
        records = []
        folder = self.bin_folder()
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                if name.startswith("$I"):
                    entry = self.rb.parse_info_file(os.path.join(folder, name))
                    if os.path.lexists(entry.data_path):
                        records.append(P.BinRecord(entry.data_path, entry.original_path, entry.size))
        return P.BinState(size, count, tuple(records))

    def capacity(self) -> int:
        settings = self.rb.bin_settings(self.root)
        if settings.capacity is None or settings.disabled:
            raise Abort(f"{self.role}: Recycle Bin capacity unreadable or bin disabled")
        return settings.capacity

    # --- markers ----------------------------------------------------------------------------------------------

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
                entry = self.rb.parse_info_file(info)
                if not os.path.normcase(entry.original_path).startswith(prefix):
                    raise Abort(f"{self.role}: a Recycle Bin record not made by this experiment: refusing to continue")
                self.guard(info)
                self.guard(entry.data_path)
                self.guard(entry.original_path)
                if os.path.lexists(entry.data_path):
                    os.makedirs(os.path.dirname(entry.original_path), exist_ok=True)
                    from syami.infrastructure.filesystem.operations import move_no_replace

                    move_no_replace(entry.data_path, entry.original_path)
                os.remove(info)
        if self.test.exists():
            for child in self.test.iterdir():
                self.guard(child)
                if child.is_dir():
                    shutil.rmtree(child)
                elif child.name.endswith(P.MARKER_SUFFIX):
                    child.unlink()
                else:
                    raise Abort(f"{self.role}: an unexpected file in the test folder: {child.name}")
        if self.state().count != 0:
            raise Abort(f"{self.role}: the test bin is not empty after clearing")


def cluster_size(root: str) -> int:
    import ctypes
    from ctypes import wintypes as wt

    sectors, bytes_per_sector, free, total = wt.DWORD(), wt.DWORD(), wt.DWORD(), wt.DWORD()
    if not ctypes.windll.kernel32.GetDiskFreeSpaceW(root, ctypes.byref(sectors), ctypes.byref(bytes_per_sector),
                                                    ctypes.byref(free), ctypes.byref(total)):
        raise Abort(f"cannot read the cluster size of {root}")
    return sectors.value * bytes_per_sector.value


def bitbucket_key(volume) -> str:
    from syami.infrastructure.filesystem.operations import volume_guid

    guid = volume_guid(volume.root)
    if not guid:
        raise Abort(f"{volume.role}: no volume GUID")
    return rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{guid}"


def run_call(volume: Volume, case: P.Case, repetition: int, index: int, path: Path, logical: int, cluster: int,
             writer) -> P.CallRecord:
    before = volume.state()
    outcome = volume.recycle(path)
    after = volume.state()
    record = P.CallRecord(volume.role, case.case, repetition, case.margin, case.margin_label, case.positive_control,
                          index, str(path), logical, P.allocated(logical, cluster), before, after,
                          os.path.lexists(path), outcome.bin_item, outcome.detail or None)
    writer.write(json.dumps({**asdict(record), "evicted": record.evicted,
                             "permanently_deleted": record.permanently_deleted,
                             "accounting_error": record.accounting_error}) + "\n")
    writer.flush()
    return record


def run(identity: Path, repetitions: int, only: set[str] | None) -> int:
    from spikes.m1.xdrive.volguard import Guard
    from syami.infrastructure.filesystem import recycle_bin as rb
    import winreg

    guard = Guard(identity, rb.current_user_sid(), test_dir=TEST_DIR)
    root = identity.parent
    host_before = rb.query_bin("C:\\")
    created_keys: list[str] = []
    records: list[P.CallRecord] = []
    results: list[P.ConfigurationResult] = []
    try:
        with open(root / "e19_calls.jsonl", "w", encoding="utf-8") as writer:
            for configuration in P.CONFIGURATIONS:
                if only and configuration.role not in only:
                    continue
                volume = Volume(guard, configuration.role, configuration)
                guard.verify_volume(volume.letter)
                key = bitbucket_key(volume)
                try:
                    winreg.OpenKey(winreg.HKEY_CURRENT_USER, key).Close()
                except OSError:
                    created_keys.append(key)
                    volume.recycle(volume.marker("prime", 4096))  # Windows creates the volume's key on first use
                volume.clear()
                if configuration.max_capacity_mb is not None:
                    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
                        winreg.SetValueEx(handle, "MaxCapacity", 0, winreg.REG_DWORD, configuration.max_capacity_mb)
                capacity, cluster = volume.capacity(), cluster_size(volume.root)
                mine: list[P.CallRecord] = []
                for case in P.plan_cases(capacity, cluster):
                    for repetition in range(1, repetitions + 1):
                        volume.clear()
                        if case.case == "D":
                            folder = volume.test / "D" / f"tree{repetition}"
                            for i in range(2000):
                                volume.guard(folder / f"f{i:04d}{P.MARKER_SUFFIX}")
                                write_marker(folder / f"f{i:04d}{P.MARKER_SUFFIX}", 1024)
                            mine.append(run_call(volume, case, repetition, 0, folder, 2000 * 1024, cluster, writer))
                            single = volume.marker("D", 2000 * 1024)
                            mine.append(run_call(volume, case, repetition, 1, single, 2000 * 1024, cluster, writer))
                            continue
                        if case.prefill:
                            target, piece = int(case.prefill * capacity), int(case.prefill * capacity) // 4
                            for i in range(4):
                                size = piece if i < 3 else target - 3 * piece
                                volume.recycle(volume.marker("prefill", size))
                                time.sleep(2)  # distinct deletion times, so the oldest is identifiable
                        sizes = P.item_sizes(case, capacity, volume.state().bytes)
                        for index, size in enumerate(sizes):
                            path = volume.marker(case.case, size)
                            mine.append(run_call(volume, case, repetition, index, path, size, cluster, writer))
                volume.clear()
                records += mine
                results.append(P.configuration_result(configuration.role, capacity, cluster, mine))
    finally:
        for key in created_keys:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except OSError:
                pass
    host_after = rb.query_bin("C:\\")
    controls = [r for r in records if r.positive_control]
    recommendation = P.recommend(results, controls)
    summary = {"results": [asdict(r) | {"next_fraction": r.next_fraction} for r in results],
               "recommendation": asdict(recommendation),
               "controls": [{"configuration": r.configuration, "case": r.case, "repetition": r.repetition,
                             "passed": P.control_passed(r)} for r in controls],
               "host_bin_unchanged": host_before == host_after, "host_bin": [host_before, host_after],
               "volume_checks": guard.checks, "repetitions": repetitions}
    (root / "e19_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary["recommendation"], indent=1))
    return 0


def show_plan() -> int:
    for configuration in P.CONFIGURATIONS:
        nominal = (configuration.max_capacity_mb * P.MB if configuration.max_capacity_mb
                   else configuration.size_mb * P.MB // 10)  # Windows' default: ~10 % of a small volume
        cases = P.plan_cases(nominal, configuration.cluster)
        print(f"{configuration.role} {configuration.description}: nominal capacity {nominal // P.MB} MB, "
              f"{len(cases)} cases x {P.REPETITIONS} repetitions")
        for case in cases:
            print(f"   {case.case:3} {case.margin_label:22} prefill {case.prefill:.0%} items {case.items}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="E19 Recycle Bin margin experiment (disposable VHDX only)")
    parser.add_argument("identity", nargs="?", help="identity.json written by vhd_setup_e19.ps1")
    parser.add_argument("--plan", action="store_true", help="list the cases; touch nothing")
    parser.add_argument("--repetitions", type=int, default=P.REPETITIONS)
    parser.add_argument("--only", nargs="*", help="configurations to run (c1 .. c5)")
    args = parser.parse_args(argv)
    if args.plan:
        return show_plan()
    if not args.identity:
        parser.error("identity.json is required (or --plan)")
    identity = Path(args.identity)
    if identity.parent.name != "syami_e19_vhd":
        raise SystemExit("Refusing: identity.json must be in the dedicated syami_e19_vhd folder")
    try:
        return run(identity, args.repetitions, set(args.only) if args.only else None)
    except Abort as error:
        print(f"ABORTED: {error}. Nothing outside the test volumes was touched; run the teardown.")
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
