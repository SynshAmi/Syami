"""OpenDocument (S7b, D-058): text (`.odt`, `.ott`), spreadsheets (`.ods`, `.ots`) and
presentations (`.odp`, `.otp`), with the standard library's ZIP reader and defusedxml. No ODF
library is used.

- The kind comes from the archive's `mimetype` member (the extension decides only if it is missing).
- A password-protected file (its manifest lists `encryption-data`) is `encrypted`.
- Text documents: headings, paragraphs, lists, sections, text boxes and tables (one line per row,
  cells joined by " | "), in document order; footnote and endnote bodies after the paragraph that
  cites them; then headers and footers, each distinct text once (as for Word, D-051). Not read:
  comments (annotations), tracked deletions, tables of contents and other generated indexes.
- Spreadsheets: the same `sheet` and `row` units as the other spreadsheet formats (spreadsheets.py),
  streamed. A cell's text is what the file displays (ODF stores it), so number formats are kept.
  Repeated cells and rows (`number-columns-repeated`, `number-rows-repeated`) are expanded only
  when they hold text, and every expanded cell counts towards the cell limit; repeated empty cells
  at the end of a row (LibreOffice writes thousands) cost nothing.
- Presentations: one unit per slide (text boxes, shapes, tables), plus one for its speaker notes,
  as for PowerPoint.
"""
from pathlib import Path
import zipfile

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, NoIndexableText, ProcessedDocument
from syami.infrastructure.documents.containers import iterparse_xml, parse_xml, read_member
from syami.infrastructure.documents.limits import MAX_SPREADSHEET_CELLS, check_zip_archive
from syami.infrastructure.documents.spreadsheets import DOCUMENT_TYPE as SPREADSHEET, SheetUnits

OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
DRAW = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
PRESENTATION = "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"
STYLE = "urn:oasis:names:tc:opendocument:xmlns:style:1.0"
MANIFEST = "urn:oasis:names:tc:opendocument:xmlns:manifest:1.0"


def _q(namespace: str, name: str) -> str:
    return f"{{{namespace}}}{name}"


_P, _H = _q(TEXT, "p"), _q(TEXT, "h")
_SPACE, _TAB, _BREAK = _q(TEXT, "s"), _q(TEXT, "tab"), _q(TEXT, "line-break")
_NOTE, _NOTE_BODY = _q(TEXT, "note"), _q(TEXT, "note-body")
_FRAME = _q(DRAW, "frame")
_TABLE, _ROW, _CELL, _COVERED = _q(TABLE, "table"), _q(TABLE, "table-row"), _q(TABLE, "table-cell"), _q(TABLE, "covered-table-cell")
_COLUMNS_REPEATED, _ROWS_REPEATED = _q(TABLE, "number-columns-repeated"), _q(TABLE, "number-rows-repeated")
_PAGE, _NOTES = _q(DRAW, "page"), _q(PRESENTATION, "notes")
# Content that is not the document's text.
_SKIPPED = {
    _q(OFFICE, "annotation"), _q(OFFICE, "annotation-end"), _q(TEXT, "tracked-changes"), _q(TEXT, "note-citation"),
    _q(TEXT, "table-of-content"), _q(TEXT, "alphabetical-index"), _q(TEXT, "illustration-index"),
    _q(TEXT, "table-index"), _q(TEXT, "object-index"), _q(TEXT, "user-index"), _q(TEXT, "bibliography"),
    _q(TEXT, "sequence-decls"), _q(TEXT, "variable-decls"), _q(TEXT, "user-field-decls"), _q(OFFICE, "forms"),
    _q(TABLE, "table-columns"), _q(TABLE, "table-column"), _q(TABLE, "named-expressions"),
    _q(OFFICE, "event-listeners"), _q(DRAW, "image"), _q(OFFICE, "binary-data"),
}
_MAX_REPEAT_SPACES = 64

_KINDS = {
    "application/vnd.oasis.opendocument.text": "text",
    "application/vnd.oasis.opendocument.text-template": "text",
    "application/vnd.oasis.opendocument.spreadsheet": "spreadsheet",
    "application/vnd.oasis.opendocument.spreadsheet-template": "spreadsheet",
    "application/vnd.oasis.opendocument.presentation": "presentation",
    "application/vnd.oasis.opendocument.presentation-template": "presentation",
}
_KIND_BY_EXTENSION = {".odt": "text", ".ott": "text", ".ods": "spreadsheet", ".ots": "spreadsheet",
                      ".odp": "presentation", ".otp": "presentation"}


# --- inline text and blocks ---------------------------------------------------------------------

def _inline(element, parts: list[str], deferred: list[tuple[str, str]]) -> None:
    """The text of a paragraph. Notes and frames anchored in it become separate blocks after it."""
    if element.text:
        parts.append(element.text)
    for child in element:
        tag = child.tag
        if tag == _SPACE:
            parts.append(" " * min(_MAX_REPEAT_SPACES, _count(child.get(_q(TEXT, "c")))))
        elif tag in (_TAB, _BREAK):
            parts.append(" ")
        elif tag == _NOTE:
            for body in child.iter(_NOTE_BODY):
                deferred.extend(("note", text) for _, text in _blocks(body))
        elif tag == _FRAME:
            deferred.extend(_blocks(child))
        elif tag not in _SKIPPED:
            _inline(child, parts, deferred)
        if child.tail:
            parts.append(child.tail)


def _count(value: str | None) -> int:
    try:
        return max(1, int(value or 1))
    except ValueError:
        return 1


def _paragraph(element) -> tuple[str, list[tuple[str, str]]]:
    parts: list[str] = []
    deferred: list[tuple[str, str]] = []
    _inline(element, parts, deferred)
    return " ".join("".join(parts).split()), deferred


def _blocks(element, depth: int = 0) -> list[tuple[str, str]]:
    """(unit type, text) for every paragraph-level block under `element`, in document order."""
    blocks: list[tuple[str, str]] = []
    for child in element:
        tag = child.tag
        if tag in (_P, _H):
            text, deferred = _paragraph(child)
            if text:
                blocks.append(("heading" if tag == _H else "paragraph", text))
            blocks.extend(deferred)
        elif tag == _TABLE:
            blocks.extend(("table_row", line) for line in _table_rows(child, depth))
        elif tag not in _SKIPPED and depth < 50:
            blocks.extend(_blocks(child, depth + 1))
    return blocks


_ROW_GROUPS = {_q(TABLE, "table-header-rows"), _q(TABLE, "table-rows"), _q(TABLE, "table-row-group")}


def _own_rows(table):
    """The table's rows, including those in row groups, but not the rows of nested tables."""
    for child in table:
        if child.tag == _ROW:
            yield child
        elif child.tag in _ROW_GROUPS:
            yield from _own_rows(child)


def _table_rows(table, depth: int) -> list[str]:
    """One line per row of a table in a text document or a slide. Nested tables follow their row."""
    lines: list[str] = []
    for row in _own_rows(table):
        cells, nested = [], []
        for cell in row:
            if cell.tag not in (_CELL, _COVERED):
                continue
            parts = []
            for unit_type, text in _blocks(cell, depth + 1):
                (nested if unit_type == "table_row" else parts).append(text)
            cells.append(" ".join(parts))
        while cells and not cells[-1]:
            cells.pop()
        if any(cells):
            lines.append(" | ".join(cells))
        lines.extend(nested)
    return lines


# --- the archive ----------------------------------------------------------------------------------

def _kind(archive: zipfile.ZipFile, path: Path) -> str:
    try:
        mimetype = read_member(archive, "mimetype", 1024).decode("ascii", "ignore").strip()
    except KeyError:
        mimetype = ""
    kind = _KINDS.get(mimetype) or _KIND_BY_EXTENSION.get(path.suffix.lower())
    if kind is None:
        raise ValueError(f"not an OpenDocument text, spreadsheet or presentation: {mimetype!r}")
    return kind


def _check_not_encrypted(archive: zipfile.ZipFile) -> None:
    try:
        manifest = parse_xml(read_member(archive, "META-INF/manifest.xml"))
    except KeyError:
        return
    if manifest.find(f".//{_q(MANIFEST, 'encryption-data')}") is not None:
        raise NoIndexableText("encrypted")


def _body(archive: zipfile.ZipFile, kind: str):
    root = parse_xml(read_member(archive, "content.xml"))
    body = root.find(_q(OFFICE, "body"))
    part = body.find(_q(OFFICE, kind)) if body is not None else None
    if part is None:
        raise ValueError(f"content.xml has no office:{kind} body")
    return part


def _text_units(archive: zipfile.ZipFile) -> list[ContentUnit]:
    blocks = _blocks(_body(archive, "text"))
    try:
        styles = parse_xml(read_member(archive, "styles.xml"))
    except KeyError:
        styles = None
    if styles is not None:
        seen: set[str] = set()
        for master in styles.iter(_q(STYLE, "master-page")):
            for child in master:
                kind = child.tag.rsplit("}", 1)[-1]  # header, footer, header-left, footer-first, ...
                if not kind.startswith(("header", "footer")) or kind.endswith("-style"):
                    continue
                for _, text in _blocks(child):
                    if text not in seen:
                        seen.add(text)
                        blocks.append(("header" if kind.startswith("header") else "footer", text))
    return [ContentUnit(text=text, unit_type=unit_type, unit_index=index)
            for index, (unit_type, text) in enumerate(blocks, start=1)]


def _presentation_units(archive: zipfile.ZipFile) -> list[ContentUnit]:
    units: list[ContentUnit] = []
    for number, page in enumerate(_body(archive, "presentation").iter(_PAGE), start=1):
        notes = [child for child in page if child.tag == _NOTES]
        for child in notes:
            page.remove(child)
        slide = "\n".join(text for _, text in _blocks(page))
        if slide:
            units.append(ContentUnit(text=slide, unit_type="slide", unit_index=number))
        note_text = "\n".join(text for child in notes for _, text in _blocks(child))
        if note_text:
            units.append(ContentUnit(text=note_text, unit_type="notes", unit_index=number))
    return units


def _spreadsheet_units(archive: zipfile.ZipFile) -> list[ContentUnit]:
    """Streams content.xml: each row is read when it ends, then removed from the tree."""
    sheets = SheetUnits()
    stack: list = []
    row_number = 0
    with archive.open("content.xml") as source:
        for event, element in iterparse_xml(source):
            if event == "start":
                stack.append(element)
                if element.tag == _TABLE:
                    sheets.sheet(element.get(_q(TABLE, "name")) or "")
                    row_number = 0
                continue
            stack.pop()
            if element.tag != _ROW:
                continue
            values = _row_values(element, sheets)
            repeat = _count(element.get(_ROWS_REPEATED))
            if values:
                for _ in range(repeat):
                    row_number += 1
                    sheets.row(row_number, values)
            else:
                row_number += repeat
                sheets.row(row_number, [])  # an empty row still costs a step
            if stack:
                stack[-1].remove(element)
    return sheets.units


def _row_values(row, sheets: SheetUnits) -> list[str]:
    values: list[str] = []
    pending_empty = 0
    for cell in row:
        if cell.tag not in (_CELL, _COVERED):
            continue
        repeat = _count(cell.get(_COLUMNS_REPEATED))
        text = " ".join(text for _, text in _blocks(cell))
        if not text:
            pending_empty += repeat
            if pending_empty > MAX_SPREADSHEET_CELLS:
                raise NoIndexableText("cell_limit")
            continue
        if len(values) + pending_empty + repeat + sheets.cells > MAX_SPREADSHEET_CELLS:
            raise NoIndexableText("cell_limit")
        values.extend([""] * pending_empty)
        values.extend([text] * repeat)
        pending_empty = 0
    return values


class ODFProcessor(DocumentProcessor):
    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        if not path.exists():
            raise FileNotFoundError(f"File does not exist: {path}")
        check_zip_archive(str(path))
        with zipfile.ZipFile(path) as archive:
            kind = _kind(archive, path)
            _check_not_encrypted(archive)
            if kind == "text":
                units, document_type = _text_units(archive), "odt"
            elif kind == "presentation":
                units, document_type = _presentation_units(archive), "odp"
            else:
                units, document_type = _spreadsheet_units(archive), SPREADSHEET
        return ProcessedDocument(document_id=document_id, source_path=str(path), document_type=document_type,
                                 title=path.stem, units=units)
