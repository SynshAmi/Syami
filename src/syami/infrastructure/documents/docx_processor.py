from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, ProcessedDocument
from syami.infrastructure.documents.limits import check_zip_archive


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

        if path.suffix.lower() != ".docx":
            raise ValueError(f"Expected a DOCX file: {path}")

        check_zip_archive(str(path))
        document = Document(str(path))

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
