from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, ProcessedDocument
from syami.infrastructure.documents.limits import check_zip_archive


def _shape_texts(shapes, depth: int = 0) -> list[str]:
    """Text of every shape, including shapes inside groups and the cells of tables."""
    texts = []
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP and depth < 10:
            texts.extend(_shape_texts(shape.shapes, depth + 1))
        elif getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                if any(cells):
                    texts.append(" | ".join(cells))
        elif getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            text = shape.text_frame.text.strip()
            if text:
                texts.append(text)
    return texts


class PPTXProcessor(DocumentProcessor):
    """One unit per slide (text boxes, grouped shapes and tables), plus one for its speaker notes."""

    def process(
        self,
        document_id: int,
        source_path: str,
    ) -> ProcessedDocument:

        path = Path(source_path)

        if not path.exists():
            raise FileNotFoundError(f"File does not exist: {path}")

        if path.suffix.lower() != ".pptx":
            raise ValueError(f"Expected a PPTX file: {path}")

        check_zip_archive(str(path))
        presentation = Presentation(str(path))

        units = []
        for slide_index, slide in enumerate(presentation.slides, start=1):
            slide_text = "\n".join(_shape_texts(slide.shapes))
            if slide_text:
                units.append(ContentUnit(text=slide_text, unit_type="slide", unit_index=slide_index))
            if slide.has_notes_slide:
                frame = slide.notes_slide.notes_text_frame
                notes = frame.text.strip() if frame is not None else ""
                if notes:
                    units.append(ContentUnit(text=notes, unit_type="notes", unit_index=slide_index))

        return ProcessedDocument(
            document_id=document_id,
            source_path=str(path),
            document_type="pptx",
            title=path.stem,
            units=units,
        )
