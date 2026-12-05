"""Which extractor reads which file, with the safety limits applied around every extraction (D-051)."""
from pathlib import Path

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import FORMAT_FAMILIES, NoIndexableText, ProcessedDocument
from syami.infrastructure.documents.docx_processor import DOCXProcessor
from syami.infrastructure.documents.epub import EPUBProcessor
from syami.infrastructure.documents.image_ocr import ImageOCRProcessor
from syami.infrastructure.documents.limits import MAX_EXTRACTED_CHARS, check_file_size
from syami.infrastructure.documents.odf import ODFProcessor
from syami.infrastructure.documents.pdf_processor import PDFProcessor
from syami.infrastructure.documents.pptx_processor import PPTXProcessor
from syami.infrastructure.documents.spreadsheets import CSVProcessor, XLSProcessor, XLSXProcessor
from syami.infrastructure.documents.text_processor import TextProcessor
from syami.infrastructure.documents.tier1_processors import (
    EmailProcessor,
    HTMLProcessor,
    NotebookProcessor,
    RTFProcessor,
)


def build_processors() -> dict[str, DocumentProcessor]:
    """One processor per content-indexed extension."""
    by_family: dict[str, DocumentProcessor] = {
        "pdf": PDFProcessor(),
        "docx": DOCXProcessor(),
        "pptx": PPTXProcessor(),
        "text": TextProcessor(),
        "html": HTMLProcessor(),
        "rtf": RTFProcessor(),
        "notebook": NotebookProcessor(),
        "email": EmailProcessor(),
        "xlsx": XLSXProcessor(),
        "xls": XLSProcessor(),
        "csv": CSVProcessor(),
        "odf": ODFProcessor(),
        "epub": EPUBProcessor(),
        "image": ImageOCRProcessor(),
    }
    return {extension: by_family[family] for extension, family in FORMAT_FAMILIES.items()}


def extract_with(processors: dict[str, DocumentProcessor], document_id: int, source_path: str) -> ProcessedDocument:
    """Extract one file within the size and text limits.

    Raises NoIndexableText for files that have no indexable text (including any limit reached),
    FileNotFoundError / PermissionError when the source cannot be read, and anything else the
    extractor raises for a damaged file.
    """
    extension = Path(source_path).suffix.lower()
    check_file_size(source_path, extension)
    processed = processors[extension].process(document_id=document_id, source_path=source_path)
    if sum(len(unit.text) for unit in processed.units) > MAX_EXTRACTED_CHARS:
        raise NoIndexableText("text_limit")
    return processed


_processors: dict[str, DocumentProcessor] | None = None


def extract(document_id: int, source_path: str) -> ProcessedDocument:
    """Entry point of the isolated extraction process (isolation.py)."""
    global _processors
    if _processors is None:
        _processors = build_processors()
    return extract_with(_processors, document_id, source_path)
