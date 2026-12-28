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


# Plain-text formats read by the text extractor (D-051 Tier 1, extended in S7b): documentation,
# source code and configuration. Delimited data (.csv, .tsv) has its own extractor. Files that
# usually hold secrets (.env, keys) are excluded by default exclusion rules, not listed here.
TEXT_EXTENSIONS = frozenset({
    # documentation and notes
    ".txt", ".text", ".md", ".markdown", ".rst", ".adoc", ".tex",
    # source code
    ".py", ".pyw", ".pyi", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".java", ".kt", ".kts", ".scala",
    ".groovy", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".cs", ".fs", ".vb", ".go", ".rs", ".swift",
    ".m", ".mm", ".rb", ".php", ".pl", ".pm", ".lua", ".r", ".jl", ".dart", ".sql", ".sh", ".bash", ".zsh",
    ".ps1", ".psm1", ".bat", ".cmd", ".css", ".scss", ".sass", ".less", ".vue", ".svelte", ".hs", ".ex",
    ".exs", ".erl", ".clj", ".elm", ".f90",
    # configuration
    ".json", ".jsonc", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".properties", ".xml",
    # S7b (D-058): notes, subtitles, references and more source code
    ".rmd", ".qmd", ".org", ".mdx", ".bib", ".sty", ".cls", ".srt", ".vtt",
    ".cu", ".cuh", ".ino", ".zig", ".nim", ".sol", ".ml", ".mli", ".asm", ".s", ".v", ".sv", ".vhd", ".vhdl",
    ".proto", ".graphql", ".gql", ".tf", ".hcl", ".cmake", ".gradle",
})

# Extension -> extractor family. One extractor per family; each family has its own version in
# application/documents/processing.py (EXTRACTOR_VERSIONS).
FORMAT_FAMILIES: dict[str, str] = {
    ".pdf": "pdf",
    # Word and PowerPoint: macro-enabled, template and slideshow variants share the reader (D-058).
    ".docx": "docx", ".docm": "docx", ".dotx": "docx", ".dotm": "docx",
    ".pptx": "pptx", ".pptm": "pptx", ".ppsx": "pptx", ".ppsm": "pptx", ".potx": "pptx", ".potm": "pptx",
    **{extension: "text" for extension in TEXT_EXTENSIONS},
    ".html": "html", ".htm": "html", ".xhtml": "html",
    ".ipynb": "notebook",
    ".rtf": "rtf",
    ".eml": "email",
    # S7b (D-058)
    ".xlsx": "xlsx", ".xlsm": "xlsx", ".xltx": "xlsx", ".xltm": "xlsx",
    ".xls": "xls",
    ".csv": "csv", ".tsv": "csv",
    ".odt": "odf", ".ott": "odf", ".ods": "odf", ".ots": "odf", ".odp": "odf", ".otp": "odf",
    ".epub": "epub",
    # M8 (D-105): text in images through Windows OCR
    **{extension: "image" for extension in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")},
}

# Extensions that receive content extraction (QUERY_ARCHITECTURE §10, D-037, D-051, D-058). Every
# other file gets a metadata row only (D-018).
CONTENT_INDEXED_EXTENSIONS = frozenset(FORMAT_FAMILIES)

# Extensions that gained an extractor in S7b. The query planner's type vocabulary is not derived
# from them (D-058): adding extraction must not turn a new word ("org", "tf") into a type cue.
EXTENSIONS_ADDED_IN_S7B = frozenset({
    ".rmd", ".qmd", ".org", ".mdx", ".bib", ".sty", ".cls", ".srt", ".vtt",
    ".cu", ".cuh", ".ino", ".zig", ".nim", ".sol", ".ml", ".mli", ".asm", ".s", ".v", ".sv", ".vhd", ".vhdl",
    ".proto", ".graphql", ".gql", ".tf", ".hcl", ".cmake", ".gradle",
    ".docm", ".dotx", ".dotm", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm",
    ".xlsx", ".xlsm", ".xltx", ".xltm", ".xls", ".csv", ".tsv",
    ".odt", ".ott", ".ods", ".ots", ".odp", ".otp", ".epub",
})

# Why a processed file has no searchable content (`documents.content_state_reason` with
# content_state = metadata_only). The file stays findable by name and metadata (D-018).
NO_TEXT_REASONS: dict[str, str] = {
    "no_text": "the file contains no extractable text",
    "no_text_layer": "the PDF's pages are images without a text layer (e.g. a scan) and OCR found no text in them",
    "no_text_in_image": "OCR found no text in the image",
    "unreadable_image": "the image could not be decoded, so its text was not read",
    "ocr_unavailable": "Windows OCR is not available on this computer (no OCR language installed), so its text was not read",
    "encrypted": "the file is password-protected",
    "undecodable": "the content is not text in a recognised encoding (e.g. binary data)",
    "too_large": "the file is larger than the size limit for its type",
    "decompression_limit": "its compressed contents unpack beyond the safety limit",
    "text_limit": "its extracted text is longer than the safety limit",
    "cell_limit": "the spreadsheet has more cells than the safety limit",
    "machine_made": "it is packed code made by a program, so only its name is searched",
    "damaged": "the file is damaged or isn't what its type says",
    "skipped": "you chose to skip reading it",
    "cloud_only": "the file is only in the cloud (e.g. OneDrive); its content is indexed once it is on this device",
}

# Reasons that come from a resource safeguard rather than from the file's content. When an
# unchanged, already-indexed file is reprocessed and stops at one of these, its earlier extraction
# stays searchable (content_state stays content_indexed, with this reason recorded; D-054).
# A limit never leaves part of a file indexed: extraction is all or nothing (D-058).
LIMIT_REASONS = frozenset({"too_large", "decompression_limit", "text_limit", "cell_limit"})


class NoIndexableText(Exception):
    """Extraction finished, but the file has no text that may be indexed. Not retried: the same
    file gives the same outcome. `reason` is a NO_TEXT_REASONS key."""

    def __init__(self, reason: str):
        if reason not in NO_TEXT_REASONS:
            raise ValueError(f"unknown reason: {reason}")
        super().__init__(reason)
        self.reason = reason

    def __str__(self) -> str:
        return NO_TEXT_REASONS[self.reason]


def says_something(text: str) -> bool:
    """Whether a passage holds anything to search for. A PDF font without usable letters gives only replacement marks, and
    a lone "." or "o" is close in meaning to any odd word: "haha" found such passages with High (2026-12-28)."""
    letters = sum(ch.isalnum() for ch in text)
    if not letters or text.count("\ufffd") > letters:
        return False
    return letters > 1 or not text.isascii()  # one Chinese or Japanese character is a word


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