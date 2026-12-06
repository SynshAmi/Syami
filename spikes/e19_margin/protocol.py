"""E19 Recycle Bin margin experiment, reduced protocol (docs/spikes/E19_MARGIN_PROTOCOL.md).

No I/O. The runner (run_e19_margin.py) produces `CallRecord`s from filesystem state; everything that decides
an outcome or the verdict is here, so it can be tested without a disposable volume.

One NTFS volume with Windows' default bin capacity C. Cases:
- A: empty bin, one item of size C - m;
- B: bin pre-filled to 50 % of C, one item bringing it to C - m;
- A+: positive control, one item of C + 1 MB (expected: permanent deletion, detected);
- B+: positive control, pre-filled to 80 %, one item bringing it to C + 1 MB (expected: eviction, detected).
m runs over a short grid from the capacity boundary (0) up to Syami's margin (P-013: max(5 % of C, 50 MB)).
"""
from __future__ import annotations

from dataclasses import dataclass, field

MB = 1024 * 1024
REPETITIONS = 3
PREFILL = 0.50
CONTROL_PREFILL = 0.80
MARKER_SUFFIX = ".syami-e19"  # every file the experiment creates carries it
MARKER_HEADER = b"SYAMI-E19-MARKER\n"
# Windows evicts older bin items *after* the recycle call returns (seen in run 2, 2026-12-06: B+ showed no
# eviction at once; the oldest marker vanished seconds later). The "after" state is therefore read only once the
# bin listing has been unchanged for SETTLE_STABLE seconds (at most SETTLE_MAX).
SETTLE_STABLE = 10.0
SETTLE_MAX = 120.0


def p013_margin(capacity: int) -> int:
    """Syami's provisional margin (recycle_bin.margin_for)."""
    return max(int(capacity * 0.05), 50 * MB)


def grid(capacity: int) -> list[tuple[int, str]]:
    """The margins tested, ascending: the boundary, two small steps, and P-013 itself."""
    values = {0: "0 (at capacity)", MB: "1 MB", 10 * MB: "10 MB"}
    values.setdefault(p013_margin(capacity), "P-013")
    return sorted(values.items())


@dataclass(frozen=True)
class Case:
    case: str  # A | B | A+ | B+
    margin: int | None  # bytes of room left after the call; None for the controls
    margin_label: str
    prefill: float = 0.0  # fraction of capacity recycled before the measured call
    positive_control: bool = False


def plan_cases(capacity: int) -> list[Case]:
    cases = [Case("A", m, label) for m, label in grid(capacity)]
    cases += [Case("B", m, label, prefill=PREFILL) for m, label in grid(capacity) if PREFILL * capacity + m < capacity]
    cases.append(Case("A+", None, "C + 1 MB", positive_control=True))
    cases.append(Case("B+", None, "C + 1 MB", prefill=CONTROL_PREFILL, positive_control=True))
    return cases


def item_size(case: Case, capacity: int, current: int) -> int | None:
    """Logical size of the measured item, given the bin's size after any prefill. None = not applicable."""
    if case.positive_control:
        size = capacity + MB - current
    else:
        assert case.margin is not None
        size = capacity - case.margin - current
    return size if size > 0 else None


# --- outcomes from filesystem state --------------------------------------------------------------------------

@dataclass(frozen=True)
class BinRecord:
    data_path: str  # $R
    original: str
    size: int
    data_present: bool = True  # False: the $I record exists but its $R data is missing (an incomplete pair)


@dataclass(frozen=True)
class BinState:
    bytes: int  # SHQueryRecycleBinW
    count: int
    records: tuple[BinRecord, ...] = ()  # every parsed $I record, complete or not

    def complete(self) -> list[BinRecord]:
        return [r for r in self.records if r.data_present]

    def incomplete(self) -> list[BinRecord]:
        return [r for r in self.records if not r.data_present]

    def originals(self) -> set[str]:
        """Originals held recoverably: a complete $I/$R pair names them."""
        return {r.original.lower() for r in self.complete()}


def settle(read, stable_for: float = SETTLE_STABLE, max_wait: float = SETTLE_MAX, clock=None, sleep=None,
           interval: float = 1.0):
    """Poll `read()` until it returns the same value for `stable_for` seconds. Returns (value, settled)."""
    import time

    clock, sleep = clock or time.monotonic, sleep or time.sleep
    start = clock()
    value = read()
    since = start
    while True:
        now = clock()
        if now - since >= stable_for:
            return value, True
        if now - start >= max_wait:
            return value, False
        sleep(interval)
        current = read()
        if current != value:
            value, since = current, clock()


def check_start(state: BinState, expected: list[str], target: int) -> list[str]:
    """Problems with the bin before a measured call: exactly the `expected` markers, each a complete pair, no
    other record, and occupancy within 5 % (at least 1 MB) of `target`. Empty list = a valid starting state."""
    problems = [f"incomplete $I/$R pair for {r.original}" for r in state.incomplete()]
    held = {r.original.lower() for r in state.complete()}
    want = {path.lower() for path in expected}
    problems += [f"marker not in the bin: {path}" for path in sorted(want - held)]
    problems += [f"unexpected record: {path}" for path in sorted(held - want)]
    if state.count != len(expected):
        problems.append(f"bin count {state.count}, expected {len(expected)}")
    if abs(state.bytes - target) > max(MB, target // 20):
        problems.append(f"bin holds {state.bytes} bytes, expected about {target}")
    return problems


@dataclass
class CallRecord:
    case: str
    repetition: int
    margin: int | None
    margin_label: str
    positive_control: bool
    source: str
    logical: int
    before: BinState
    after: BinState
    source_exists_after: bool
    reported_bin_item: str | None  # recorded, never used to decide
    hresult: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def evicted(self) -> list[str]:
        """Older items held before the call and not held after it: the pair is gone or now incomplete (a lost
        $R counts as a loss even if its $I record remains)."""
        after = {r.data_path.lower() for r in self.after.complete()}
        return [r.original for r in self.before.records if r.data_path.lower() not in after]

    @property
    def permanently_deleted(self) -> bool:
        """The source is gone and no complete $I/$R pair holds it (an $I record alone is not a recycle)."""
        return not self.source_exists_after and self.source.lower() not in self.after.originals()

    @property
    def accounting_error(self) -> int | None:
        """E = |SHQueryRecycleBinW byte delta - logical size|, for a call that recycled cleanly."""
        if self.permanently_deleted or self.evicted or self.source_exists_after or self.after.incomplete():
            return None
        return abs((self.after.bytes - self.before.bytes) - self.logical)


def control_passed(record: CallRecord) -> bool:
    """A positive control, verified through filesystem state only."""
    if record.case == "A+":
        new_items = {r.data_path.lower() for r in record.after.records} - {r.data_path.lower() for r in record.before.records}
        return record.permanently_deleted and not new_items
    if record.case == "B+":
        return bool(record.evicted)
    raise ValueError(f"{record.case} is not a positive control")


# --- the verdict -------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Verdict:
    valid: bool  # complete run, controls detected in every repetition, host bin unchanged
    capacity: int
    p013: int
    smallest_clean: int | None  # the smallest margin at and above which no call evicted or deleted
    max_accounting_error: int
    supported: bool  # P-013 holds with at least one clean grid step below it
    reason: str


def missing_calls(capacity: int, records: list[CallRecord], repetitions: int = REPETITIONS) -> list[str]:
    """Planned (case, margin, repetition) calls absent from `records`, or present more than once."""
    seen: dict[tuple, int] = {}
    for r in records:
        key = (r.case, r.margin, r.repetition)
        seen[key] = seen.get(key, 0) + 1
    problems = []
    for case in plan_cases(capacity):
        for repetition in range(1, repetitions + 1):
            count = seen.pop((case.case, case.margin, repetition), 0)
            if count != 1:
                problems.append(f"{case.case} {case.margin_label} repetition {repetition}: {count} calls")
    problems += [f"unplanned call {key}" for key in seen]
    return problems


def verdict(capacity: int, records: list[CallRecord], *, host_unchanged: bool,
            repetitions: int = REPETITIONS, late_losses: tuple[str, ...] = ()) -> Verdict:
    """The pre-registered rule (protocol §2):
    1. valid only if every planned call ran exactly once per repetition, every positive control was detected
       in every repetition, the host C: Recycle Bin is unchanged, and no item disappeared after its call was
       measured (`late_losses`: a loss the settled snapshot missed cannot be attributed to a call); otherwise
       the run proves nothing;
    2. P-013 is supported if no call at the P-013 margin or at the grid step below it evicted or deleted
       anything, and the largest accounting error is below that lower step;
    3. otherwise it is not supported, and recycling stays off."""
    p013 = p013_margin(capacity)
    controls = [r for r in records if r.positive_control]
    errors = [e for r in records if (e := r.accounting_error) is not None]
    max_error = max(errors) if errors else 0
    measured = [r for r in records if r.margin is not None]
    bad = {r.margin for r in measured if r.margin is not None and (r.evicted or r.permanently_deleted)}
    margins = sorted({r.margin for r in measured if r.margin is not None})
    smallest_clean = next((m for m in margins if all(b < m for b in bad)), None)
    if not host_unchanged:
        return Verdict(False, capacity, p013, smallest_clean, max_error, False,
                       "INVALID: the C: Recycle Bin changed during the run, so the result cannot be accepted")
    if late_losses:
        return Verdict(False, capacity, p013, smallest_clean, max_error, False,
                       f"INVALID: {len(late_losses)} item(s) disappeared from the bin after their call was measured: "
                       + "; ".join(late_losses[:3]))
    missing = missing_calls(capacity, records, repetitions)
    if repetitions < REPETITIONS or missing:
        return Verdict(False, capacity, p013, smallest_clean, max_error, False,
                       "INVALID: incomplete run (" + ("; ".join(missing[:5]) or f"{repetitions} repetitions") + ")")
    if not all(control_passed(r) for r in controls):
        return Verdict(False, capacity, p013, smallest_clean, max_error, False,
                       "INVALID: a positive control failed: the run proves nothing")
    below = [m for m in margins if m < p013]
    step = below[-1] if below else None
    if step is None or smallest_clean is None or smallest_clean > step:
        return Verdict(True, capacity, p013, smallest_clean, max_error, False,
                       "an eviction or permanent deletion at P-013 or one step below it")
    if max_error >= step:
        return Verdict(True, capacity, p013, smallest_clean, max_error, False,
                       "accounting error as large as the headroom below P-013")
    return Verdict(True, capacity, p013, smallest_clean, max_error, True, "ok")


def exit_status(result: Verdict) -> int:
    """0 = valid and P-013 supported; 1 = valid, not supported; 2 = invalid (the run proves nothing)."""
    if not result.valid:
        return 2
    return 0 if result.supported else 1
