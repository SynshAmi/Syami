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


@dataclass(frozen=True)
class BinState:
    bytes: int  # SHQueryRecycleBinW
    count: int
    records: tuple[BinRecord, ...] = ()  # parsed $I records whose $R exists

    def originals(self) -> set[str]:
        return {r.original.lower() for r in self.records}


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
        """Older items present before the call and gone after it (from the $I/$R listing)."""
        after = {r.data_path.lower() for r in self.after.records}
        return [r.original for r in self.before.records if r.data_path.lower() not in after]

    @property
    def permanently_deleted(self) -> bool:
        """The source is gone and no $I record in the bin names it."""
        return not self.source_exists_after and self.source.lower() not in self.after.originals()

    @property
    def accounting_error(self) -> int | None:
        """E = |SHQueryRecycleBinW byte delta - logical size|, for a call that recycled cleanly."""
        if self.permanently_deleted or self.evicted or self.source_exists_after:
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
    valid: bool  # both positive controls detected in every repetition
    capacity: int
    p013: int
    smallest_clean: int | None  # the smallest margin at and above which no call evicted or deleted
    max_accounting_error: int
    supported: bool  # P-013 holds with at least one clean grid step below it
    reason: str


def verdict(capacity: int, records: list[CallRecord]) -> Verdict:
    """The pre-registered rule (protocol §2):
    1. valid only if every positive control was detected (otherwise the run proves nothing);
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
    if {r.case for r in controls} != {"A+", "B+"} or not all(control_passed(r) for r in controls):
        return Verdict(False, capacity, p013, smallest_clean, max_error, False,
                       "a positive control failed or is missing: the run proves nothing")
    below = [m for m in margins if m < p013]
    step = below[-1] if below else None
    if step is None or smallest_clean is None or smallest_clean > step:
        return Verdict(True, capacity, p013, smallest_clean, max_error, False,
                       "an eviction or permanent deletion at P-013 or one step below it")
    if max_error >= step:
        return Verdict(True, capacity, p013, smallest_clean, max_error, False,
                       "accounting error as large as the headroom below P-013")
    return Verdict(True, capacity, p013, smallest_clean, max_error, True, "ok")
