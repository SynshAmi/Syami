from dataclasses import dataclass, field
from enum import Enum
import os
from pathlib import Path
import re
from typing import Any
import unicodedata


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
    id: int
    path: str
    filename: str
    extension: str | None = None
    size: int = 0
    created_at: float = 0.0
    modified_at: float = 0.0
    content_hash: str | None = None
    processing_status: str | None = None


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
