"""Version 1 plan types (`SearchQueryPlan` and its parts), replaced in production by
syami.domain.query_plan in S5. Kept so the B1 planner (E2 baseline) and the H-001 experiments stay
runnable."""
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from syami.domain.search import (  # noqa: F401  (re-exported for the experiments)
    generate_identity_keys,
    normalize_filename_key,
    normalize_path_key,
    normalize_stem_key,
)


class IdentityKind(str, Enum):
    PATH = "path"
    FILENAME = "filename"
    STEM = "stem"
    IDENTIFIER_SEQUENCE = "identifier_sequence"


@dataclass
class IdentityProbe:
    raw_value: str
    normalized_value: str
    kind: IdentityKind
    source_span: tuple[int, int] | None = None
    specificity: float = 1.0
    origin: str = "query"


class MetadataConfidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class MetadataEnforcement(str, Enum):
    MANDATORY = "mandatory"
    STRICT_PREFERRED = "strict_preferred"
    SOFT_ONLY = "soft_only"


class MetadataPrecision(str, Enum):
    EXACT = "exact"
    RANGE = "range"
    FUZZY = "fuzzy"
    SET = "set"


@dataclass
class MetadataPredicate:
    field: str
    operator: str
    canonical_value: Any
    source_span: tuple[int, int] | None = None
    confidence: MetadataConfidence = MetadataConfidence.MEDIUM
    enforcement: MetadataEnforcement = MetadataEnforcement.SOFT_ONLY
    precision: MetadataPrecision = MetadataPrecision.EXACT
    raw_text: str | None = None


class SearchMode(str, Enum):
    STANDARD = "standard"
    METADATA_DOMINANT = "metadata_dominant"
    IDENTITY_DOMINANT = "identity_dominant"
    RECENT = "recent"


class ImpliedSort(str, Enum):
    RELEVANCE = "relevance"
    RECENCY = "recency"
    SIZE = "size"


@dataclass
class SearchQueryPlan:
    original_text: str
    normalized_text: str
    topical_text: str | None = None
    semantic_text: str | None = None
    quoted_phrases: list[str] = field(default_factory=list)
    identity_probes: list[IdentityProbe] = field(default_factory=list)
    metadata_predicates: list[MetadataPredicate] = field(default_factory=list)
    mode: SearchMode = SearchMode.STANDARD
    implied_sort: ImpliedSort | None = None
    diagnostics: list[str] = field(default_factory=list)
