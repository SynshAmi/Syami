from pathlib import Path

from pypdf import PasswordType, PdfReader
from pypdf.errors import DependencyError, FileNotDecryptedError, LimitReachedError

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, NoIndexableText, ProcessedDocument


def _has_images(page) -> bool:
    """Whether a page draws images (directly or through one level of form XObjects)."""
    try:
        resources = page.get("/Resources")
        resources = resources.get_object() if resources is not None else None
        xobjects = resources.get("/XObject") if resources is not None else None
        if xobjects is None:
            return False
        for reference in xobjects.get_object().values():
            obj = reference.get_object()
            subtype = obj.get("/Subtype")
            if subtype == "/Image":
                return True
            if subtype == "/Form":
                inner = obj.get("/Resources")
                inner_x = inner.get_object().get("/XObject") if inner is not None else None
                if inner_x is not None and any(
                        x.get_object().get("/Subtype") == "/Image" for x in inner_x.get_object().values()):
                    return True
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    return False


OCR_PAGES = 50


def _ocr_pages(reader) -> list[ContentUnit]:
    """Text read by Windows OCR from each page's embedded images (a scan is one image per page)."""
    try:
        from syami.infrastructure.ocr.windows_ocr import OcrUnavailable, recognize_images
    except ImportError:
        return []
    units = []
    for index, page in enumerate(reader.pages[:OCR_PAGES], start=1):
        try:
            images = [image.image for image in page.images if image.image is not None]
            texts = recognize_images(images) if images else []
        except OcrUnavailable:
            return []
        except Exception:  # an image pypdf cannot decode: that page is skipped
            continue
        text = "\n".join(t for t in texts if t)
        if text.strip():
            units.append(ContentUnit(text=text, unit_type="ocr_page", unit_index=index))
    return units


class PDFProcessor(DocumentProcessor):
    """Text per page. A password-protected PDF is reported as `encrypted` (an empty user password
    is tried first, as viewers do). A PDF with images but no text layer, such as a scan, is reported
    as `no_text_layer` unless Windows OCR reads text from its page images (M8, D-105; up to OCR_PAGES pages,
    the images pypdf extracts: no renderer)."""

    def process(
        self,
        document_id: int,
        source_path: str,
    ) -> ProcessedDocument:

        path = Path(source_path)

        if not path.exists():
            raise FileNotFoundError(f"File does not exist: {path}")

        if path.suffix.lower() != ".pdf":
            raise ValueError(f"Expected a PDF file: {path}")

        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                try:
                    if reader.decrypt("") == PasswordType.NOT_DECRYPTED:
                        raise NoIndexableText("encrypted")
                except DependencyError:  # AES needs a cryptography package Syami does not ship
                    raise NoIndexableText("encrypted") from None

            units = []
            image_pages = 0
            for index, page in enumerate(reader.pages, start=1):
                text = page.extract_text()
                if text and text.strip():
                    units.append(ContentUnit(text=text, unit_type="page", unit_index=index))
                elif _has_images(page):
                    image_pages += 1
        except FileNotDecryptedError:
            raise NoIndexableText("encrypted") from None
        except LimitReachedError:  # pypdf's own decompression and size limits
            raise NoIndexableText("decompression_limit") from None

        if not units and image_pages:
            units = _ocr_pages(reader)
            if not units:
                raise NoIndexableText("no_text_layer")

        return ProcessedDocument(
            document_id=document_id,
            source_path=str(path),
            document_type="pdf",
            title=path.stem,
            units=units,
        )
