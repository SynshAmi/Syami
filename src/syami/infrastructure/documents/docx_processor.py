from pathlib import Path

from docx.opc.constants import CONTENT_TYPE as CT
from docx.opc.part import PartFactory
from docx.package import Package
from docx.parts.document import DocumentPart
from docx.table import Table
from docx.text.paragraph import Paragraph

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import FORMAT_FAMILIES, ContentUnit, NoIndexableText, ProcessedDocument
from syami.infrastructure.documents.containers import check_ooxml

# Macro-enabled documents and templates have the same structure as a .docx; only the main part's
# content type differs. python-docx knows the .docx type only, so the others are registered with
# the same part class, and opening checks the type itself (D-058).
WORD_MAIN_TYPES = (
    CT.WML_DOCUMENT_MAIN,
    "application/vnd.ms-word.document.macroEnabled.main+xml",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml",
    "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
)
for _content_type in WORD_MAIN_TYPES:
    PartFactory.part_type_for.setdefault(_content_type, DocumentPart)


def open_word(path: Path):
    try:
        part = Package.open(str(path)).main_document_part
    except KeyError:  # a ZIP without a Word document in it: trying again gives the same
        raise NoIndexableText("damaged") from None
    if part.content_type not in WORD_MAIN_TYPES or not isinstance(part, DocumentPart):
        raise ValueError(f"not a Word document: {path} ({part.content_type})")
    return part.document


def _table_rows(table: Table, depth: int = 0) -> list[str]:
    """One line per table row, cells separated by " | ". Merged cells are read once; a table
    nested in a cell follows its row."""
    lines = []
    for row in table.rows:
        cells, nested, seen = [], [], set()
        for cell in row.cells:
            if id(cell._tc) in seen:  # a merged cell is returned once per grid column it spans
                continue
            seen.add(id(cell._tc))
            parts = []
            for block in cell.iter_inner_content():
                if isinstance(block, Paragraph):
                    if block.text.strip():
                        parts.append(block.text.strip())
                elif depth < 5:
                    nested.extend(_table_rows(block, depth + 1))
            cells.append(" ".join(parts))
        if any(cells):
            lines.append(" | ".join(cells))
        lines.extend(nested)
    return lines


def _blocks(container) -> list[tuple[str, str]]:
    """(unit type, text) for paragraphs and table rows, in document order."""
    blocks = []
    for block in container.iter_inner_content():
        if isinstance(block, Paragraph):
            if block.text.strip():
                blocks.append(("paragraph", block.text.strip()))
        else:
            blocks.extend(("table_row", line) for line in _table_rows(block))
    return blocks


class DOCXProcessor(DocumentProcessor):
    """Body paragraphs and tables in document order, then headers and footers (each distinct text
    once: they usually repeat on every page)."""

    def process(
        self,
        document_id: int,
        source_path: str,
    ) -> ProcessedDocument:

        path = Path(source_path)

        if not path.exists():
            raise FileNotFoundError(f"File does not exist: {path}")

        if FORMAT_FAMILIES.get(path.suffix.lower()) != "docx":
            raise ValueError(f"Expected a Word document: {path}")

        check_ooxml(path)  # a password-protected file is `encrypted`
        document = open_word(path)

        blocks = _blocks(document)
        seen: set[str] = set()
        for section in document.sections:
            for kind, parts in (("header", (section.header, section.first_page_header, section.even_page_header)),
                                ("footer", (section.footer, section.first_page_footer, section.even_page_footer))):
                for part in parts:
                    if part.is_linked_to_previous:
                        continue
                    for _, text in _blocks(part):
                        if text not in seen:
                            seen.add(text)
                            blocks.append((kind, text))

        units = [ContentUnit(text=text, unit_type=unit_type, unit_index=index)
                 for index, (unit_type, text) in enumerate(blocks, start=1)]
        return ProcessedDocument(
            document_id=document_id,
            source_path=str(path),
            document_type="docx",
            title=path.stem,
            units=units,
        )
