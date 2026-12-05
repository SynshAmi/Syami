"""E19 Recycle Bin margin experiment: the protocol's pure logic (docs/spikes/E19_MARGIN_PROTOCOL.md).

No I/O. The runner (run_e19_margin.py) produces `CallRecord`s from filesystem state; everything that decides
an outcome, a margin or the recommendation is here, so it can be tested without a disposable volume.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil

MB = 1024 * 1024
REPETITIONS = 5
PREFILL_FRACTIONS = (0.50, 0.80, 0.95)
BATCH_ITEMS = 5
MARKER_SUFFIX = ".syami-e19"  # every file the experiment creates carries it
MARKER_HEADER = b"SYAMI-E19-MARKER\n"


@dataclass(frozen=True)
class Configuration:
    role: str  # c1 .. c5 (identity.json volume role)
    description: str
    filesystem: str
    size_mb: int
    cluster: int  # allocation unit, bytes
    max_capacity_mb: int | None = None  # set by the runner (per-user, this test volume only); None = Windows default


CONFIGURATIONS = (
    Configuration("c1", "NTFS 1.5 GB, 4 KB clusters", "NTFS", 1536, 4096),
    Configuration("c2", "NTFS 4 GB, 4 KB clusters", "NTFS", 4096, 4096),
    Configuration("c3", "NTFS 1.5 GB, 64 KB clusters", "NTFS", 1536, 65536),
    Configuration("c4", "exFAT 1 GB", "exFAT", 1024, 32768),
    Configuration("c5", "NTFS 1.5 GB, bin shrunk to 50 MB", "NTFS", 1536, 4096, max_capacity_mb=50),
)

# The margin grid: (label, kind, value). kind: bytes | clusters | fraction.
GRID = (("0", "bytes", 0), ("1 cluster", "clusters", 1), ("1 MB", "bytes", MB), ("10 MB", "bytes", 10 * MB),
        ("2.5 %", "fraction", 0.025), ("5 %", "fraction", 0.05), ("10 %", "fraction", 0.10))


def grid_bytes(capacity: int, cluster: int) -> list[tuple[int, list[str]]]:
    """The grid in bytes for one configuration, ascending, duplicates merged (labels kept together)."""
    values: dict[int, list[str]] = {}
    for label, kind, value in GRID:
        nbytes = int(value) if kind == "bytes" else int(value) * cluster if kind == "clusters" else int(capacity * value)
        values.setdefault(nbytes, []).append(label)
    return sorted(values.items())


@dataclass(frozen=True)
class Case:
    case: str  # A | A+ | B | B+ | C | D
    margin: int | None  # bytes of room left after the call(s); None for controls and D
    margin_label: str
    prefill: float = 0.0  # fraction of capacity recycled before the measured call(s)
    items: int = 1
    positive_control: bool = False


def plan_cases(capacity: int, cluster: int) -> list[Case]:
    cases: list[Case] = []
    grid = grid_bytes(capacity, cluster)
    for margin, labels in grid:
        cases.append(Case("A", margin, "/".join(labels)))
    cases.append(Case("A+", None, "C + 1 MB", positive_control=True))
    for fraction in PREFILL_FRACTIONS:
        for margin, labels in grid:
            if fraction * capacity + margin < capacity:  # else no room for any item
                cases.append(Case("B", margin, "/".join(labels), prefill=fraction))
    cases.append(Case("B+", None, "C + 1 MB", prefill=0.80, positive_control=True))
    for margin, labels in grid:
        cases.append(Case("C", margin, "/".join(labels), items=BATCH_ITEMS))
    cases.append(Case("D", None, "accounting"))
    return cases


def item_sizes(case: Case, capacity: int, current: int) -> list[int]:
    """Logical sizes of the measured item(s), given the bin's size after any prefill. Empty = not applicable."""
    if case.case == "A+":
        return [capacity + MB]
    if case.case == "B+":
        return [capacity + MB - current] if capacity + MB > current else []
    if case.case == "D":
        return []
    assert case.margin is not None
    total = capacity - case.margin - current
    if total <= 0:
        return []
    if case.items == 1:
        return [total]
    share = total // case.items
    return [share] * (case.items - 1) + [total - share * (case.items - 1)]


def allocated(size: int, cluster: int) -> int:
    return ceil(size / cluster) * cluster if size else 0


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
    configuration: str
    case: str
    repetition: int
    margin: int | None
    margin_label: str
    positive_control: bool
    call_index: int  # within a batch
    source: str
    logical: int
    allocated: int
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


# --- margins and the recommendation -----------------------------------------------------------------------------

@dataclass(frozen=True)
class ConfigurationResult:
    configuration: str
    capacity: int
    m_star: int | None
    next_step: int | None
    max_accounting_error: int
    defensible: bool
    reason: str

    @property
    def next_fraction(self) -> float | None:
        return self.next_step / self.capacity if self.next_step is not None else None


def configuration_result(configuration: str, capacity: int, cluster: int, records: list[CallRecord]) -> ConfigurationResult:
    grid = [value for value, _ in grid_bytes(capacity, cluster)]
    measured = [r for r in records if r.margin is not None]
    bad_margins = {r.margin for r in measured if r.margin is not None and (r.evicted or r.permanently_deleted)}
    errors = [e for r in records if (e := r.accounting_error) is not None]
    max_error = max(errors) if errors else 0
    m_star = next((m for m in grid if all(b < m for b in bad_margins) and max_error < m
                   and any(r.margin == m for r in measured)), None)
    ten_percent = int(capacity * 0.10)
    if any(m >= ten_percent for m in bad_margins):
        return ConfigurationResult(configuration, capacity, m_star, None, max_error, False,
                                   "an eviction or permanent deletion at a margin of 10 % or more")
    if m_star is None:
        return ConfigurationResult(configuration, capacity, None, None, max_error, False,
                                   "no tested margin was free of evictions, deletions and accounting error")
    later = [m for m in grid if m > m_star]
    if not later:
        return ConfigurationResult(configuration, capacity, m_star, None, max_error, False,
                                   "m* is the largest grid value: no step of headroom")
    return ConfigurationResult(configuration, capacity, m_star, later[0], max_error, True, "ok")


@dataclass(frozen=True)
class Recommendation:
    valid: bool
    fraction: float | None
    floor: int
    fraction_set_by: str | None
    floor_set_by: str | None
    refuse_on: tuple[str, ...]
    reason: str

    def margin(self, capacity: int) -> int | None:
        if not self.valid or self.fraction is None:
            return None
        return max(int(self.fraction * capacity), self.floor)


def recommend(results: list[ConfigurationResult], controls: list[CallRecord]) -> Recommendation:
    """The pre-registered rule. Invalid (P-013 stays provisional) unless every positive control passed, and
    there is at least one of each kind."""
    kinds = {r.case for r in controls}
    if kinds != {"A+", "B+"} or not all(control_passed(r) for r in controls):
        return Recommendation(False, None, 0, None, None, (), "a positive control failed or is missing: the run "
                                                               "proves nothing")
    refuse = tuple(r.configuration for r in results if not r.defensible)
    usable = [r for r in results if r.defensible]
    if not usable:
        return Recommendation(True, None, 0, None, None, refuse, "no configuration has a defensible margin")
    top = max(usable, key=lambda r: r.next_fraction or 0)
    fraction = top.next_fraction or 0.0
    short = [r for r in usable if fraction * r.capacity < (r.next_step or 0)]
    floor_from = max(short, key=lambda r: r.next_step or 0) if short else None
    return Recommendation(True, fraction, floor_from.next_step or 0 if floor_from else 0, top.configuration,
                          floor_from.configuration if floor_from else None, refuse,
                          "margin(C) = max(f x C, floor)" + (f"; refuse recycling on {', '.join(refuse)}" if refuse else ""))
