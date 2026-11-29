from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ExtractionStatus(str, Enum):
    """Processing lifecycle state (`documents.processing_status`)."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    UNSUPPORTED = "unsupported"


class ContentState(str, Enum):
    """What a file's content contributes to search (D-017, D-018).

    Stored in `documents.content_state`; NULL means not processed yet.
    """

    CONTENT_INDEXED = "content_indexed"
    METADATA_ONLY = "metadata_only"
    UNSUPPORTED = "unsupported"
    STALE_CONTENT = "stale_content"


# Extensions that receive content extraction in V1 (QUERY_ARCHITECTURE §10,
# D-037). Every other file gets a metadata row only (D-018). Must match the
# processors registered in application/documents/processing.py.
CONTENT_INDEXED_EXTENSIONS = frozenset({".pdf", ".docx", ".pptx", ".txt", ".text", ".md"})


@dataclass
class ContentUnit:
    text: str
    unit_type: str
    unit_index: int


@dataclass
class ProcessedDocument:
    document_id: int
    source_path: str
    document_type: str
    title: str | None
    units: list[ContentUnit] = field(default_factory=list)


@dataclass
class DocumentChunk:
    document_id: int
    chunk_index: int
    text: str
    source_metadata: dict[str, Any] = field(default_factory=dict)