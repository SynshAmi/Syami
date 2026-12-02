"""Spreadsheets and delimited text (S7b, D-058): `.xlsx`/`.xlsm`/`.xltx`/`.xltm` (openpyxl),
`.xls` (xlrd), `.csv`/`.tsv` (standard library). OpenDocument spreadsheets use the same units
(odf.py).

Every format produces the same units, which the chunker groups per sheet (chunker.py):
- `sheet`: the sheet's name; unit_index is the sheet's position. Emitted only for a sheet that has
  at least one non-empty row, so an empty workbook has no text (`no_text`).
- `row`: one non-empty row, its cells joined by " | " (the Word-table convention of D-051);
  unit_index is the row's number in the sheet. Empty cells inside a row are kept, so columns stay
  aligned with the header row; trailing empty cells are dropped.

Values are the ones stored in the file. Formulas are never evaluated: a formula cell contributes
its cached result, and nothing if the file holds none. Number formats (currency, percentages) are
not applied: 0.25 stays 0.25. Dates are written as ISO dates. Hidden sheets are read, as part of
the file. Charts, images, comments and macros are not read.

Every visited cell, including empty cells inside rows, counts towards MAX_SPREADSHEET_CELLS. Over
it the file is `cell_limit` and nothing is indexed: extraction never stops part-way.
"""
import csv
from datetime import date, datetime, time, timedelta
import io
import math
from pathlib import Path
import warnings

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, NoIndexableText, ProcessedDocument
from syami.infrastructure.documents.containers import check_ooxml, is_ole, is_zip
from syami.infrastructure.documents.limits import MAX_SPREADSHEET_CELLS
from syami.infrastructure.documents.markup import declared_html_charset, html_to_text
from syami.infrastructure.documents.text_decoding import decode_text
from syami.infrastructure.documents.text_processor import line_units, read_bytes

DOCUMENT_TYPE = "spreadsheet"


def cell_text(value) -> str:
    """One cell as text. Whitespace inside a cell (line breaks, tabs) becomes single spaces, so a
    row stays one line."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return repr(value)
    if isinstance(value, datetime):
        if value.time() == time(0, 0):
            return value.date().isoformat()
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    return " ".join(str(value).split())


class SheetUnits:
    """Collects `sheet` and `row` units and enforces the cell limit."""

    def __init__(self) -> None:
        self.units: list[ContentUnit] = []
        self.cells = 0
        self._sheet_number = 0
        self._pending: str | None = None

    def sheet(self, name: str) -> None:
        self._sheet_number += 1
        self._pending = " ".join(name.split()) or f"Sheet {self._sheet_number}"

    def row(self, number: int, values) -> None:
        values = list(values)
        self.cells += max(1, len(values))  # an empty row still costs a step
        if self.cells > MAX_SPREADSHEET_CELLS:
            raise NoIndexableText("cell_limit")
        texts = [cell_text(value) for value in values]
        while texts and not texts[-1]:
            texts.pop()
        if not texts:
            return
        if self._pending is not None:
            self.units.append(ContentUnit(text=self._pending, unit_type="sheet", unit_index=self._sheet_number))
            self._pending = None
        self.units.append(ContentUnit(text=" | ".join(texts), unit_type="row", unit_index=number))


def _document(document_id: int, path: Path, units: list[ContentUnit], document_type: str = DOCUMENT_TYPE
              ) -> ProcessedDocument:
    return ProcessedDocument(document_id=document_id, source_path=str(path), document_type=document_type,
                             title=path.stem, units=units)


# --- Excel 2007+ ----------------------------------------------------------------------------------

def _xlsx_units(source) -> list[ContentUnit]:
    """Rows of every worksheet of an Office Open XML workbook, streamed (read-only mode)."""
    from openpyxl import load_workbook

    sheets = SheetUnits()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # unsupported extensions (data validation, ...) are not text
        # A file object, so openpyxl does not judge the format by the file's extension.
        workbook = load_workbook(source, read_only=True, data_only=True, keep_links=False)
        try:
            for worksheet in workbook.worksheets:
                sheets.sheet(worksheet.title)
                # Ignore the declared sheet size: a forged dimension would pad every row.
                worksheet.reset_dimensions()
                for number, row in enumerate(worksheet.iter_rows(values_only=True), start=1):
                    sheets.row(number, row)
        finally:
            workbook.close()
    return sheets.units


class XLSXProcessor(DocumentProcessor):
    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        check_ooxml(path)
        with open(path, "rb") as handle:
            return _document(document_id, path, _xlsx_units(handle))


# --- Excel 97-2003 --------------------------------------------------------------------------------

def _xls_units(path: Path) -> list[ContentUnit]:
    import xlrd
    from xlrd.biffh import XLRDError

    try:
        book = xlrd.open_workbook(str(path), on_demand=True, logfile=io.StringIO(), verbosity=0)
    except XLRDError as error:
        if "encrypted" in str(error).lower():
            raise NoIndexableText("encrypted") from None
        raise
    sheets = SheetUnits()
    try:
        for index in range(book.nsheets):
            sheet = book.sheet_by_index(index)
            sheets.sheet(sheet.name)
            for number in range(sheet.nrows):
                sheets.row(number + 1, [_xls_value(book, sheet.cell(number, column))
                                        for column in range(sheet.row_len(number))])
            book.unload_sheet(index)
    finally:
        book.release_resources()
    return sheets.units


def _xls_value(book, cell):
    import xlrd

    if cell.ctype == xlrd.XL_CELL_DATE:
        try:
            return xlrd.xldate.xldate_as_datetime(cell.value, book.datemode)
        except (xlrd.xldate.XLDateError, OverflowError, ValueError):
            return cell.value
    if cell.ctype == xlrd.XL_CELL_BOOLEAN:
        return bool(cell.value)
    if cell.ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(cell.value, "#ERROR")
    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return None
    return cell.value


def _looks_like_html(data: bytes) -> bool:
    head = data[:2048].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith((b"<!doctype html", b"<html", b"<table", b"<?xml")) and b"<table" in data[:1_000_000].lower()


class XLSProcessor(DocumentProcessor):
    """Excel 97-2003 workbooks. Many ".xls" files are not BIFF workbooks: web applications export
    HTML tables, and some files are renamed `.xlsx` workbooks. The content decides the reader."""

    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        if is_ole(path):
            return _document(document_id, path, _xls_units(path))
        if is_zip(path):
            check_ooxml(path)
            with open(path, "rb") as handle:
                return _document(document_id, path, _xlsx_units(handle))
        data = read_bytes(path)
        if _looks_like_html(data):
            text = html_to_text(decode_text(data, declared=declared_html_charset(data)))
            return _document(document_id, path, line_units(text), document_type="html")
        if not data:
            return _document(document_id, path, [])
        raise NoIndexableText("undecodable")


# --- delimited text -------------------------------------------------------------------------------

_DELIMITERS = ",;\t|"


def _delimiter(sample: str, extension: str) -> str:
    if extension == ".tsv":
        return "\t"
    try:
        return csv.Sniffer().sniff(sample, delimiters=_DELIMITERS).delimiter
    except csv.Error:
        return ","


class CSVProcessor(DocumentProcessor):
    """Comma- or tab-separated text. Decoded like text files (text_decoding.py: binary content is
    `undecodable`); the delimiter of a `.csv` is detected among `,` `;` tab `|`. A file the csv
    module cannot parse (e.g. a field over its size limit) is read as plain lines instead."""

    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        text = decode_text(read_bytes(path))
        delimiter = _delimiter(text[:65536], path.suffix.lower())
        sheets = SheetUnits()
        try:
            for number, row in enumerate(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), start=1):
                sheets.row(number, row)
        except csv.Error:
            return _document(document_id, path, line_units(text), document_type="text")
        return _document(document_id, path, sheets.units)

