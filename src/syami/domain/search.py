from dataclasses import dataclass, field
from enum import Enum
import os
from pathlib import Path
import re
from typing import Any
import unicodedata

from syami.domain.query_plan import QueryPlan


class IdentityTier(str, Enum):
    NONE = "none"
    EXACT_PATH = "exact_path"
    EXACT_FILENAME = "exact_filename"
    EXACT_STEM = "exact_stem"
    IDENTIFIER = "identifier"


def normalize_filename_key(filename: str) -> str:
    if not filename:
        return ""
    normalized = unicodedata.normalize("NFKC", filename).casefold().strip()
    return re.sub(r"\s+", " ", normalized)


def normalize_stem_key(stem: str) -> str:
    if not stem:
        return ""
    normalized = unicodedata.normalize("NFKC", stem).casefold().strip()
    cleaned = re.sub(r"[\s_\-\.]+", "_", normalized)
    return cleaned.strip("_")


def normalize_path_key(path: str) -> str:
    if not path:
        return ""
    abs_norm = os.path.normcase(os.path.abspath(path))
    normalized = unicodedata.normalize("NFKC", abs_norm).strip()
    return normalized.replace("\\", "/")


def generate_identity_keys(file_path: str) -> tuple[str, str, str]:
    path_obj = Path(file_path)
    filename_key = normalize_filename_key(path_obj.name)
    stem_key = normalize_stem_key(path_obj.stem)
    path_key = normalize_path_key(file_path)
    return filename_key, stem_key, path_key


class RetrievalChannel(str, Enum):
    IDENTITY = "identity"
    TITLE_BM25 = "title_bm25"
    CONTENT_BM25 = "content_bm25"
    TITLE_VECTOR = "title_vector"
    CONTENT_VECTOR = "content_vector"
    METADATA = "metadata"


@dataclass
class RetrievalCandidate:
    document_id: int
    channel: RetrievalChannel
    score: float
    rank: int
    chunk_index: int | None = None
    chunk_text: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class EvidenceType(str, Enum):
    IDENTITY = "identity"
    TITLE_LEXICAL = "title_lexical"
    CONTENT_LEXICAL = "content_lexical"
    TITLE_SEMANTIC = "title_semantic"
    CONTENT_SEMANTIC = "content_semantic"
    METADATA = "metadata"
    QUOTE_MATCH = "quote_match"
    DEGRADATION = "degradation"


@dataclass
class EvidenceItem:
    evidence_type: EvidenceType
    description: str
    snippet: str | None = None
    confidence: float | None = None
    source_channel: RetrievalChannel | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PassageEvidence:
    chunk_index: int
    text: str
    score: float
    channel: RetrievalChannel
    unit_type: str | None = None


@dataclass
class DocumentMetadata:
    """Authoritative metadata, always hydrated from SQLite (D-016). `path` is the display path,
    in its original casing (§18.1)."""
    id: int
    path: str
    filename: str
    extension: str | None = None
    size: int = 0
    created_at: float = 0.0
    modified_at: float = 0.0
    content_hash: str | None = None
    processing_status: str | None = None
    content_state: str | None = None  # content_indexed | metadata_only | unsupported | stale_content (D-018)
    content_state_reason: str | None = None


class ResultGroup(str, Enum):
    """§16, §17 (D-014, D-031)."""
    PRIMARY = "primary"
    ALTERNATIVE = "alternative"
    BROADER = "broader"
    STALE_CONTENT = "stale_content"


class Satisfaction(str, Enum):
    SATISFIED = "satisfied"
    NOT_SATISFIED = "not_satisfied"
    UNKNOWN = "unknown"  # a vague signal ("recently", "large") has no value to check


@dataclass(frozen=True)
class ConstraintLabel:
    """One constraint as applied to a result or a response (§17): field, value, enforcement and,
    per result, whether the file satisfies it (from SQLite values)."""
    field: str
    value: Any
    enforcement: str
    span: str = ""
    status: Satisfaction | None = None


@dataclass
class SearchResult:
    document_id: int
    document: DocumentMetadata | None = None
    final_score: float = 0.0
    identity_tier: IdentityTier = IdentityTier.NONE
    topical_score: float = 0.0
    metadata_adjustment: float = 0.0
    evidence: list[EvidenceItem] = field(default_factory=list)
    passages: list[PassageEvidence] = field(default_factory=list)
    channel_ranks: dict[str, int] = field(default_factory=dict)
    channel_scores: dict[str, float] = field(default_factory=dict)
    # §17 per-result labels (D-015).
    group: ResultGroup = ResultGroup.PRIMARY
    constraints: list[ConstraintLabel] = field(default_factory=list)
    relaxed: list[ConstraintLabel] = field(default_factory=list)  # broader search only
    alternative_reason: str | None = None  # alternative group only
    date_basis: str | None = None  # created | modified, when a date constraint applied
    # D-131: evidence strength of a ranked (topical) result: "strong" | "good" | "weak", and why in plain words.
    # None for results that are not ranked by relevance (file-detail lists, identity lookups).
    strength: str | None = None
    strength_why: tuple[str, ...] = ()


class ResponseState(str, Enum):
    """§17 response states."""
    RESULTS = "results"
    CLARIFICATION_REQUIRED = "clarification_required"
    NO_RESULTS = "no_results"


@dataclass(frozen=True)
class ClarificationOption:
    """One reading of one ambiguity. Passing `answer` back as `answers` re-plans the query with
    that reading (§13.5)."""
    label: str
    answer: dict[int, str]


@dataclass(frozen=True)
class ClarificationQuestion:
    text: str
    reason: str  # date_field | recent_files | ambiguous_cue | unknown_folder
    options: tuple[ClarificationOption, ...] = ()


@dataclass(frozen=True)
class Clarification:
    """Asked before any result is shown (D-009). Several questions are batched into one request."""
    questions: tuple[ClarificationQuestion, ...]
    answer_syntax: str


@dataclass(frozen=True)
class AlternativeReading:
    """A reading Syami did not take and does not ask about (D-009 amendment, 2026-12-02): a format
    word in the topic ("PDF parsing") is read as a topic word, and this label shows the file-type
    reading and how to request it explicitly."""
    span: str  # the words, e.g. "PDF"
    reading: str  # the reading not taken, e.g. "type=pdf"
    text: str  # user-facing explanation
    syntax: str  # add to the query to keep only that type (hard, D-004), e.g. "type:pdf"
    answer: dict[int, str]  # pass as `answers` to re-plan the words as a type preference instead (§13.5)


@dataclass(frozen=True)
class Degradation:
    """A component that failed or was skipped, and what that means for the results (§19)."""
    component: str  # planning | embedding | lancedb | quote_verification | a RetrievalChannel value
    effect: str


@dataclass(frozen=True)
class SearchResponse:
    """One search (§17): the plan it ran, its state, its ordered results and its labels."""
    plan: QueryPlan
    state: ResponseState
    results: tuple[SearchResult, ...] = ()
    clarification: Clarification | None = None
    interpretation: tuple[ConstraintLabel, ...] = ()  # the constraints applied, with their spans
    alternative_readings: tuple[AlternativeReading, ...] = ()  # file-type readings not taken (D-009)
    sort_basis: str | None = None  # relevance | created_desc | modified_desc | <field>_<asc|desc> (D-032)
    broader_search_available: tuple[ConstraintLabel, ...] | None = None  # constraints it would relax, in order
    degraded: tuple[Degradation, ...] = ()
    warnings: tuple[str, ...] = ()
    # D-131: how many results are confident (evidence-backed); in each section they come before the weaker ones.
    # None when the results are not a relevance ranking (file-detail lists, identity lookups).
    confident_count: int | None = None
