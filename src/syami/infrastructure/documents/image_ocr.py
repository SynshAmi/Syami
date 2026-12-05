"""Text in images (screenshots, photos of documents) through Windows OCR (M8, D-105)."""
from pathlib import Path

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, NoIndexableText, ProcessedDocument


class ImageOCRProcessor(DocumentProcessor):
    """One `ocr` unit with the recognised text. No text, or no OCR on this computer, is NoIndexableText: the
    image keeps its metadata row (and visual search, M7)."""

    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        from syami.infrastructure.ocr.windows_ocr import OcrUnavailable, recognize_file

        path = Path(source_path)
        if not path.exists():
            raise FileNotFoundError(f"File does not exist: {path}")
        try:
            text = recognize_file(str(path))
        except OcrUnavailable:
            raise NoIndexableText("ocr_unavailable") from None
        except (OSError, ValueError, SyntaxError) as error:  # Pillow: not an image, truncated, decompression bomb
            if isinstance(error, (FileNotFoundError, PermissionError)):
                raise
            raise NoIndexableText("unreadable_image") from None
        if not text.strip():
            raise NoIndexableText("no_text_in_image")
        return ProcessedDocument(document_id=document_id, source_path=str(path), document_type="image", title=path.stem,
                                 units=[ContentUnit(text=text, unit_type="ocr", unit_index=1)])
