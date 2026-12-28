"""The QueryPlan contract (QUERY_ARCHITECTURE §5; S5 task 1). Replaces `SearchQueryPlan`.

The planner emits one immutable plan. Retrieval consumes it and never re-reads the raw text.
Every span is a [start, end) range over `normalised`; no planning stage edits text.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any

SCHEMA_VERSION = 1


class Interpretation(str, Enum):
    """How confident the planner is that a constraint was expressed at all (§6.1). Ambiguous cues
    never become constraints; they are recorded as `Ambiguity` instead."""
    EXPLICIT = "explicit"
    DESCRIPTIVE = "descriptive"
    VAGUE = "vague"  # recency or size without a value ("recently", "large"): a soft signal only


class Restrictiveness(str, Enum):
    """How strongly the user limits results (§6.2)."""
    RESTRICTIVE = "restrictive"
    PLAIN = "plain"
    HEDGED = "hedged"


class Enforcement(str, Enum):
    HARD = "hard"
    STRICT_PREFERRED = "strict_preferred"
    SOFT = "soft"


class Field(str, Enum):
    TYPE = "type"
    CREATED = "created"
    MODIFIED = "modified"
    SIZE = "size"
    FOLDER = "folder"
    NAME = "name"  # `name:` operator (D-036)


DATE_FIELDS = frozenset({Field.CREATED, Field.MODIFIED})


def enforcement_for(interpretation: Interpretation, restrictiveness: Restrictiveness) -> Enforcement:
    """The D-004 enforcement table. A vague signal has no value to filter on, so it is soft."""
    if interpretation is Interpretation.VAGUE:
        return Enforcement.SOFT
    return {
        Restrictiveness.RESTRICTIVE: Enforcement.HARD,
        Restrictiveness.PLAIN: Enforcement.STRICT_PREFERRED,
        Restrictiveness.HEDGED: Enforcement.SOFT,
    }[restrictiveness]


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Evidence:
    span: Span
    rule: str  # the rule or operator that produced the constraint
    source: str  # "operator" | "rule"


@dataclass(frozen=True)
class DateRange:
    """Inclusive calendar dates in the reference time zone."""
    start: date
    end: date


@dataclass(frozen=True)
class SizeBound:
    op: str  # ">" | "<"
    bytes: int


@dataclass(frozen=True)
class Constraint:
    field: Field
    # type: tuple of extensions; created/modified: DateRange (None when vague); size: SizeBound (None
    # when vague); folder: one exact path-segment name, lower case; name: a filename substring.
    value: Any
    interpretation: Interpretation
    restrictiveness: Restrictiveness
    evidence: Evidence
    field_stated: bool | None = None  # dates: whether the query named the field (D-011)
    vague: str | None = None  # the vague word, e.g. "recently"

    @property
    def enforcement(self) -> Enforcement:
        return enforcement_for(self.interpretation, self.restrictiveness)


@dataclass(frozen=True)
class QuotedPhrase:
    text: str
    span: Span


class IdentityKind(str, Enum):
    PATH = "path"
    FILENAME = "filename"
    IDENTIFIER = "identifier"


@dataclass(frozen=True)
class IdentityProbe:
    kind: IdentityKind
    raw: str
    normalised: str  # the indexed key form (filename_key, path_key or stem_key)
    span: Span


@dataclass(frozen=True)
class Ambiguity:
    """A cue that is a constraint in only some readings (§6.1), or a date whose field is unstated.
    `ask` marks the fixed questions of §13 ("recent files"), asked whatever the results."""
    span: Span
    readings: tuple[str, ...]
    chosen: str
    reason: str
    ask: bool = False


@dataclass(frozen=True)
class Sort:
    field: str  # created | modified | size | name
    descending: bool
    said: str = field(default="", compare=False)  # the word asked with ("largest"), for the answer's own words
    count: int | None = field(default=None, compare=False)  # "top 5": that many; 1: the one file at the top was asked for


@dataclass(frozen=True)
class Topic:
    lexical_text: str  # for the lexical channels
    dense_text: str  # for the embedder (P-001: the planner topic)


@dataclass(frozen=True)
class RoleSpan:
    """Which role a stretch of the query played: constraint, operator, quote, identity, command."""
    role: str
    start: int
    end: int


class QueryMode(str, Enum):
    """Which retrieval the plan needs (§14.1)."""
    IDENTITY = "identity"
    METADATA_ONLY = "metadata_only"
    RECENT = "recent"
    TOPICAL = "topical"
    EMPTY = "empty"


@dataclass(frozen=True)
class QueryPlan:
    planner_version: str
    raw: str
    normalised: str
    reference_time: datetime  # time-zone aware
    topic: Topic
    spans: tuple[RoleSpan, ...] = ()
    quoted_phrases: tuple[QuotedPhrase, ...] = ()
    identity_probes: tuple[IdentityProbe, ...] = ()
    constraints: tuple[Constraint, ...] = ()
    ambiguities: tuple[Ambiguity, ...] = ()
    sort: Sort | None = None
    warnings: tuple[str, ...] = ()
    degraded: bool = False
    schema_version: int = SCHEMA_VERSION

    @property
    def mode(self) -> QueryMode:
        if self.topic.lexical_text or self.quoted_phrases:
            return QueryMode.TOPICAL
        if self.identity_probes:
            return QueryMode.IDENTITY
        if any(a.ask and a.reason == "recent_files" for a in self.ambiguities):
            return QueryMode.RECENT
        if self.constraints or self.sort is not None:  # "largest files": every file, in that order
            return QueryMode.METADATA_ONLY
        return QueryMode.EMPTY

    def constraints_by(self, enforcement: Enforcement) -> tuple[Constraint, ...]:
        return tuple(c for c in self.constraints if c.enforcement is enforcement)

    def to_dict(self) -> dict[str, Any]:
        """JSON-ready form; constraint values use the gold-plan shapes (eval/LABELLING_GUIDE.md)."""
        return {
            "schema_version": self.schema_version,
            "planner_version": self.planner_version,
            "raw": self.raw,
            "normalised": self.normalised,
            "reference_time": self.reference_time.isoformat(),
            "mode": self.mode.value,
            "topic": {"lexical_text": self.topic.lexical_text, "dense_text": self.topic.dense_text},
            "quoted_phrases": [q.text for q in self.quoted_phrases],
            "identity": [{"kind": p.kind.value, "raw": p.raw, "normalised": p.normalised} for p in self.identity_probes],
            "constraints": [_constraint_dict(c) for c in self.constraints],
            "ambiguities": [{"span": a.span.text, "readings": list(a.readings), "chosen": a.chosen,
                             "reason": a.reason, "ask": a.ask} for a in self.ambiguities],
            "sort": None if self.sort is None else {"field": self.sort.field, "descending": self.sort.descending},
            "warnings": list(self.warnings),
            "degraded": self.degraded,
            "spans": [{"role": s.role, "start": s.start, "end": s.end} for s in self.spans],
        }


def constraint_value_json(constraint: Constraint) -> Any:
    value = constraint.value
    if isinstance(value, DateRange):
        return [value.start.isoformat(), value.end.isoformat()]
    if isinstance(value, SizeBound):
        return {"op": value.op, "bytes": value.bytes}
    if isinstance(value, tuple):
        return list(value)
    return value


def _constraint_dict(constraint: Constraint) -> dict[str, Any]:
    out: dict[str, Any] = {
        "field": constraint.field.value,
        "value": constraint_value_json(constraint),
        "span": constraint.evidence.span.text,
        "interpretation": constraint.interpretation.value,
        "restrictiveness": constraint.restrictiveness.value,
        "enforcement": constraint.enforcement.value,
        "rule": constraint.evidence.rule,
        "source": constraint.evidence.source,
    }
    if constraint.field_stated is not None:
        out["field_stated"] = constraint.field_stated
    if constraint.vague is not None:
        out["vague"] = constraint.vague
    return out
