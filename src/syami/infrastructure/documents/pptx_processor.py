from pathlib import Path

from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.opc.package import PartFactory
from pptx.package import Package
from pptx.parts.presentation import PresentationPart

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import FORMAT_FAMILIES, ContentUnit, ProcessedDocument
from syami.infrastructure.documents.containers import check_ooxml

# Presentations, macro-enabled presentations, slideshows and templates share one structure; only
# the main part's content type differs. python-pptx registers four of the six types; the two
# macro-enabled slideshow and template types are registered with the same part class (D-058).
PRESENTATION_MAIN_TYPES = (
    CT.PML_PRESENTATION_MAIN, CT.PML_PRES_MACRO_MAIN, CT.PML_SLIDESHOW_MAIN, CT.PML_TEMPLATE_MAIN,
    "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml",
    "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
)
for _content_type in PRESENTATION_MAIN_TYPES:
    PartFactory.part_type_for.setdefault(_content_type, PresentationPart)


def open_presentation(path: Path):
    part = Package.open(str(path)).main_document_part
    if part.content_type not in PRESENTATION_MAIN_TYPES or not isinstance(part, PresentationPart):
        raise ValueError(f"not a PowerPoint presentation: {path} ({part.content_type})")
    return part.presentation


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

        if FORMAT_FAMILIES.get(path.suffix.lower()) != "pptx":
            raise ValueError(f"Expected a PowerPoint presentation: {path}")

        check_ooxml(path)  # a password-protected file is `encrypted`
        presentation = open_presentation(path)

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
