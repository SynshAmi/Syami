"""Extractors added in S7b (D-058): spreadsheets (.xlsx family, .xls, .csv/.tsv, .ods), OpenDocument
text and presentations, EPUB, the Word and PowerPoint variants, and password-protected Office
files. Each success case is paired with its failure and limit cases. Fixtures: tests/format_fixtures.py.
"""
from datetime import date
from pathlib import Path
import zipfile

import pytest

from syami.application.search.planning import vocabulary
from syami.domain.document import (
    CONTENT_INDEXED_EXTENSIONS,
    EXTENSIONS_ADDED_IN_S7B,
    FORMAT_FAMILIES,
    LIMIT_REASONS,
    NoIndexableText,
)
from syami.infrastructure.documents import limits, odf, registry, spreadsheets
from syami.infrastructure.documents.registry import build_processors, extract_with
from tests import format_fixtures as F

PROCESSORS = build_processors()


def extract(path: Path):
    return extract_with(PROCESSORS, 1, str(path))


def units(path: Path) -> list[tuple[str, str]]:
    return [(unit.unit_type, unit.text) for unit in extract(path).units]


def texts(path: Path) -> list[str]:
    return [unit.text for unit in extract(path).units]


def reason(path: Path) -> str:
    with pytest.raises(NoIndexableText) as outcome:
        extract(path)
    return outcome.value.reason


def fails(path: Path) -> type[BaseException]:
    """A damaged file is a processing failure (retried under P-010), never a crash or no-text."""
    with pytest.raises(Exception) as outcome:
        extract(path)
    assert not isinstance(outcome.value, NoIndexableText)
    return outcome.type


BUDGET_ROWS = [
    ("sheet", "Budget 2024"),
    ("row", "Month | Rent | Groceries | Note"),
    ("row", "January | 1200 | 310.5 | zebrafinch deposit paid"),
    ("row", "February | 1200 | 295.25"),  # trailing empty cell dropped
    ("row", "Total | 1250 |  | Grüße und Café"),  # formula: its cached result; empty cell kept for alignment
    ("row", "Paid on | 2024-02-01 | TRUE"),
    ("sheet", "Notes"),  # the empty sheet between has no unit
    ("row", " |  | quokka reminder in column C"),
]


# --- registration -----------------------------------------------------------------------------------

def test_every_new_extension_has_a_processor_and_a_size_limit():
    assert EXTENSIONS_ADDED_IN_S7B <= CONTENT_INDEXED_EXTENSIONS == set(PROCESSORS)
    assert set(FORMAT_FAMILIES.values()) <= set(limits.MAX_FILE_BYTES)
    assert ".doc" not in CONTENT_INDEXED_EXTENSIONS and ".ppt" not in CONTENT_INDEXED_EXTENSIONS
    assert ".msg" not in CONTENT_INDEXED_EXTENSIONS and ".xlsb" not in CONTENT_INDEXED_EXTENSIONS
    assert "cell_limit" in LIMIT_REASONS


def test_the_planner_vocabulary_is_unchanged_by_new_extractors():
    # New words must not become type cues (D-058); listed extensions stay as they were.
    for word in ("org", "tf", "v", "s", "srt", "bib", "xlsm", "ppsx", "docm", "ott", "qmd"):
        assert word not in vocabulary.KNOWN_EXTENSIONS
    for word in ("xlsx", "xls", "csv", "tsv", "odt", "ods", "odp", "epub", "doc", "ppt", "msg", "py", "md"):
        assert word in vocabulary.KNOWN_EXTENSIONS
    assert len(vocabulary.KNOWN_EXTENSIONS) == 125
    assert vocabulary.SPREADSHEET == (".xlsx", ".xls", ".csv") and vocabulary.EXCEL == (".xlsx", ".xls")


# --- Excel 2007+ (.xlsx, .xlsm, .xltx, .xltm) ------------------------------------------------------

def test_xlsx_reads_every_sheet_as_rows_with_cached_values(tmp_path):
    document = extract(F.write_xlsx(tmp_path / "budget.xlsx"))
    assert document.document_type == "spreadsheet"
    assert [(u.unit_type, u.text) for u in document.units] == BUDGET_ROWS
    assert [u.unit_index for u in document.units if u.unit_type == "row"] == [1, 2, 3, 4, 5, 1]


@pytest.mark.parametrize("extension", [".xlsm", ".xltx", ".xltm"])
def test_xlsx_variants_are_read_like_xlsx(tmp_path, extension):
    base = F.write_xlsx(tmp_path / "base.xlsx")
    assert units(F.retype(base, tmp_path / f"budget{extension}")) == BUDGET_ROWS


def test_xlsx_hidden_sheets_are_read(tmp_path):
    path = F.write_xlsx(tmp_path / "h.xlsx", {"Shown": [["visible"]], "Secret": [["hidden okapiword"]]}, hidden=("Secret",))
    assert ("row", "hidden okapiword") in units(path)


def test_xlsx_formula_without_a_cached_value_contributes_nothing(tmp_path):
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["label", "=1+1"])  # openpyxl stores the formula only, no result
    workbook.save(tmp_path / "f.xlsx")
    assert texts(tmp_path / "f.xlsx") == ["Sheet", "label"]


def test_xlsx_with_only_empty_sheets_has_no_text(tmp_path):
    path = F.write_xlsx(tmp_path / "empty.xlsx", {"A": [], "B": [[None, None]]})
    assert texts(path) == []


def test_xlsx_cell_text_normalises_whitespace_and_values():
    assert spreadsheets.cell_text("two\nlines\tand  tabs") == "two lines and tabs"
    assert spreadsheets.cell_text(3.0) == "3" and spreadsheets.cell_text(0.1) == "0.1"
    assert spreadsheets.cell_text(float("nan")) == "nan" and spreadsheets.cell_text(1e20) == "1e+20"
    assert spreadsheets.cell_text(date(2024, 5, 6)) == "2024-05-06" and spreadsheets.cell_text(False) == "FALSE"


def test_xlsx_over_the_cell_limit_is_not_indexed_at_all(tmp_path, monkeypatch):
    path = F.write_xlsx(tmp_path / "big.xlsx", {"S": [[f"r{r}c{c}" for c in range(10)] for r in range(30)]})
    monkeypatch.setattr(spreadsheets, "MAX_SPREADSHEET_CELLS", 100)
    assert reason(path) == "cell_limit"


def test_xlsx_one_far_cell_counts_its_whole_row_and_a_forged_dimension_is_ignored(tmp_path, monkeypatch):
    path = F.write_xlsx(tmp_path / "sparse.xlsx", {"S": [["a"]]})
    # Forge the declared size (A1:XFD1048576): with it, every row would be padded to 16,384 cells.
    forged = tmp_path / "forged.xlsx"
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(forged, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b'<dimension ref="A1"/>', b'<dimension ref="A1:XFD1048576"/>')
                assert b"XFD1048576" in data
            zout.writestr(item, data)
    monkeypatch.setattr(spreadsheets, "MAX_SPREADSHEET_CELLS", 50)
    assert texts(forged) == ["S", "a"]
    wide = F.write_xlsx(tmp_path / "wide.xlsx", {"S": [["a"] + [None] * 98 + ["far right"]]})
    assert reason(wide) == "cell_limit"  # 100 cells in the row


def test_xlsx_text_limit_and_size_limit(tmp_path, monkeypatch):
    path = F.write_xlsx(tmp_path / "t.xlsx")
    monkeypatch.setattr(registry, "MAX_EXTRACTED_CHARS", 20)
    assert reason(path) == "text_limit"
    monkeypatch.setitem(limits.MAX_FILE_BYTES, "xlsx", 100)
    assert reason(path) == "too_large"


def test_xlsx_zip_bomb_is_refused_before_parsing(tmp_path, monkeypatch):
    path = F.write_xlsx(tmp_path / "b.xlsx")
    monkeypatch.setattr(limits, "MAX_UNCOMPRESSED_BYTES", 1000)
    assert reason(path) == "decompression_limit"


@pytest.mark.parametrize("name", ["password_protected.xlsx", "password_protected.docx", "password_protected.pptx"])
def test_password_protected_office_files_are_encrypted(tmp_path, name):
    source = F.ENCRYPTED / name
    assert reason(source) == "encrypted"
    for extension in {".xlsx": (".xlsm",), ".docx": (".docm",), ".pptx": (".pptm", ".ppsx")}[source.suffix]:
        copy = tmp_path / f"copy{extension}"
        copy.write_bytes(source.read_bytes())
        assert reason(copy) == "encrypted"


@pytest.mark.parametrize("extension", [".xlsx", ".xlsm", ".docx", ".pptx", ".ppsx"])
def test_damaged_office_files_fail_without_crashing(tmp_path, extension):
    zero = tmp_path / f"zero{extension}"
    zero.write_bytes(b"")
    fails(zero)
    base = F.write_xlsx(tmp_path / "b.xlsx") if extension.startswith(".xl") else \
        F.write_docx(tmp_path / "b.docx") if extension == ".docx" else F.write_pptx(tmp_path / "b.pptx")
    truncated = tmp_path / f"truncated{extension}"
    truncated.write_bytes(base.read_bytes()[: base.stat().st_size // 2])
    fails(truncated)


# --- Excel 97-2003 (.xls) ----------------------------------------------------------------------------

def test_xls_reads_sheets_dates_and_booleans(tmp_path):
    rows = units(F.write_xls(tmp_path / "budget.xls"))
    # xlwt writes no cached formula results, so the Total row has only its label and note.
    expected = [r for r in BUDGET_ROWS]
    expected[4] = ("row", "Total |  |  | Grüße und Café")
    assert rows == expected


def test_xls_that_is_really_an_xlsx_or_an_html_table_is_still_read(tmp_path):
    renamed = tmp_path / "renamed.xls"
    renamed.write_bytes(F.write_xlsx(tmp_path / "b.xlsx").read_bytes())
    assert units(renamed) == BUDGET_ROWS
    html = tmp_path / "export.xls"
    markup = ("<html><body><table><tr><th>Name</th><th>Score</th></tr><tr><td>wombatexport</td><td>9</td></tr>"
              "</table></body></html>")
    html.write_text(markup, encoding="utf-8")
    from syami.infrastructure.documents.markup import html_to_text

    assert texts(html) == html_to_text(markup).splitlines()  # read exactly as an .html file is
    assert extract(html).document_type == "html" and "wombatexport | 9" in texts(html)[-1]


def test_xls_unreadable_cases(tmp_path, monkeypatch):
    junk = tmp_path / "junk.xls"
    junk.write_bytes(b"\x00\x01binary\x02" * 50)
    assert reason(junk) == "undecodable"
    zero = tmp_path / "zero.xls"
    zero.write_bytes(b"")
    assert texts(zero) == []
    damaged = tmp_path / "damaged.xls"
    data = F.write_xls(tmp_path / "ok.xls").read_bytes()
    damaged.write_bytes(data[:600])
    fails(damaged)


def test_xls_encrypted_workbook_maps_to_encrypted(tmp_path, monkeypatch):
    # xlrd reports a FILEPASS record as XLRDError("Workbook is encrypted"); no permissive tool writes
    # an encrypted .xls, so the mapping is tested by raising that error from the reader.
    import xlrd
    from xlrd.biffh import XLRDError

    path = F.write_xls(tmp_path / "e.xls")

    def encrypted(*args, **kwargs):
        raise XLRDError("Workbook is encrypted")

    monkeypatch.setattr(xlrd, "open_workbook", encrypted)
    assert reason(path) == "encrypted"


def test_xls_cell_limit(tmp_path, monkeypatch):
    path = F.write_xls(tmp_path / "b.xls")
    monkeypatch.setattr(spreadsheets, "MAX_SPREADSHEET_CELLS", 10)
    assert reason(path) == "cell_limit"


# --- delimited text (.csv, .tsv) -----------------------------------------------------------------------

def test_csv_and_tsv_rows_with_detected_delimiters_and_quoted_newlines(tmp_path):
    comma = F.write_csv(tmp_path / "a.csv", [["name", "note"], ["kiwi", "line one\nline two"], ["", "x"]])
    assert units(comma) == [("row", "name | note"), ("row", "kiwi | line one line two"), ("row", " | x")]
    semicolon = F.write_csv(tmp_path / "b.csv", [["Datum", "Betrag"], ["01.02.2024", "12,50"]], delimiter=";")
    assert texts(semicolon) == ["Datum | Betrag", "01.02.2024 | 12,50"]
    tab = F.write_csv(tmp_path / "c.tsv", [["h1", "h2"], ["a,b", "c"]], delimiter="\t")
    assert texts(tab) == ["h1 | h2", "a,b | c"]
    assert extract(tab).document_type == "spreadsheet"


def test_csv_encodings_and_binary_content(tmp_path):
    utf16 = F.write_csv(tmp_path / "u.csv", [["Stadt", "Größe"], ["Zürich", "groß"]], encoding="utf-16")
    assert texts(utf16) == ["Stadt | Größe", "Zürich | groß"]
    binary = tmp_path / "b.csv"
    binary.write_bytes(b"a,b\x00\x00\x01\x02" * 100)
    assert reason(binary) == "undecodable"
    empty = tmp_path / "e.csv"
    empty.write_bytes(b"")
    assert texts(empty) == []


def test_csv_limits_and_unparseable_csv(tmp_path, monkeypatch):
    path = F.write_csv(tmp_path / "big.csv", [[f"v{r}{c}" for c in range(5)] for r in range(10)])
    monkeypatch.setattr(spreadsheets, "MAX_SPREADSHEET_CELLS", 20)
    assert reason(path) == "cell_limit"
    monkeypatch.setitem(limits.MAX_FILE_BYTES, "csv", 10)
    assert reason(path) == "too_large"
    monkeypatch.undo()
    huge_field = tmp_path / "field.csv"
    huge_field.write_text('a,"' + "x" * 200_000 + '"\nnext,line\n', encoding="utf-8")  # over csv's field limit
    document = extract(huge_field)
    assert document.document_type == "text" and document.units[-1].text == "next,line"


# --- OpenDocument spreadsheets (.ods, .ots) ------------------------------------------------------------

def test_ods_reads_displayed_cell_text(tmp_path):
    rows = units(F.write_ods(tmp_path / "budget.ods"))
    expected = list(BUDGET_ROWS)
    expected[4] = ("row", "Total | 2400 |  | Grüße und Café")  # the fixture's stored formula result
    assert rows == expected
    assert extract(tmp_path / "budget.ods").document_type == "spreadsheet"


def _ods_with_content(tmp_path: Path, name: str, table_xml: str) -> Path:
    source = F.write_ods(tmp_path / "base.ods", {"S": [["x"]]})
    target = tmp_path / name
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "content.xml":
                start = data.index(b"<table:table ")
                end = data.index(b"</table:table>") + len(b"</table:table>")
                data = data[:start] + table_xml.encode() + data[end:]
            zout.writestr(item, data)
    return target


def test_ods_repeated_cells_and_rows(tmp_path, monkeypatch):
    table = ('<table:table table:name="R">'
             '<table:table-row><table:table-cell><text:p>a</text:p></table:table-cell>'
             '<table:table-cell table:number-columns-repeated="2"/>'
             '<table:table-cell table:number-columns-repeated="2"><text:p>same</text:p></table:table-cell>'
             '<table:table-cell table:number-columns-repeated="16000"/></table:table-row>'
             '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
             '<table:table-row table:number-rows-repeated="2"><table:table-cell><text:p>twice</text:p></table:table-cell></table:table-row>'
             '</table:table>')
    path = _ods_with_content(tmp_path, "r.ods", table)
    document = extract(path)
    assert [(u.unit_type, u.text, u.unit_index) for u in document.units] == [
        ("sheet", "R", 1), ("row", "a |  |  | same | same", 1),
        ("row", "twice", 1048002), ("row", "twice", 1048003)]
    monkeypatch.setattr(odf, "MAX_SPREADSHEET_CELLS", 1000)
    monkeypatch.setattr(spreadsheets, "MAX_SPREADSHEET_CELLS", 1000)
    huge = ('<table:table table:name="H"><table:table-row table:number-rows-repeated="5000">'
            '<table:table-cell><text:p>v</text:p></table:table-cell></table:table-row></table:table>')
    assert reason(_ods_with_content(tmp_path, "h.ods", huge)) == "cell_limit"
    wide = ('<table:table table:name="W"><table:table-row><table:table-cell table:number-columns-repeated="5000">'
            '<text:p>v</text:p></table:table-cell></table:table-row></table:table>')
    assert reason(_ods_with_content(tmp_path, "w.ods", wide)) == "cell_limit"


def test_ods_template_is_read(tmp_path):
    source = F.write_ods(tmp_path / "t.ods", {"S": [["template cell"]]})
    template = tmp_path / "t.ots"
    template.write_bytes(source.read_bytes())
    assert texts(template) == ["S", "template cell"]


# --- OpenDocument text and presentations --------------------------------------------------------------

ODT_UNITS = [
    ("heading", "Kalman filter notes"),
    ("paragraph", "The narwhalgain controls how much we trust measurements."),
    ("note", "footnote about covariance"),  # after the paragraph that cites it; the comment is not read
    ("paragraph", "predict step"), ("paragraph", "update step"),
    ("table_row", "Metric | Value"), ("table_row", "RMSE | 0.42"),
    ("paragraph", "Pünktlich: ελληνικά and 日本語 text"),
    ("header", "Confidential odt header"), ("footer", "odt page footer"),
]


@pytest.mark.parametrize("extension", [".odt", ".ott"])
def test_odt_reads_text_in_order_with_notes_tables_headers_and_footers(tmp_path, extension):
    source = F.write_odt(tmp_path / "notes.odt")
    path = tmp_path / f"copy{extension}"
    path.write_bytes(source.read_bytes())
    document = extract(path)
    assert document.document_type == "odt" and [(u.unit_type, u.text) for u in document.units] == ODT_UNITS
    assert "reviewer comment" not in " ".join(texts(path))


def test_odt_skips_tracked_deletions_and_tables_of_contents(tmp_path):
    source = F.write_odt(tmp_path / "n.odt")
    path = tmp_path / "tracked.odt"
    extra = (b'<text:tracked-changes><text:changed-region text:id="c1"><text:deletion><text:p>deleted ghostword</text:p>'
             b'</text:deletion></text:changed-region></text:tracked-changes>'
             b'<text:table-of-content text:name="TOC"><text:index-body><text:p>Kalman filter notes 1</text:p>'
             b'</text:index-body></text:table-of-content>')
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(path, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "content.xml":
                data = data.replace(b"<office:text>", b"<office:text>" + extra, 1)
                assert extra in data
            zout.writestr(item, data)
    joined = " ".join(texts(path))
    assert "ghostword" not in joined and "Kalman filter notes 1" not in joined


@pytest.mark.parametrize("extension", [".odp", ".otp"])
def test_odp_reads_one_unit_per_slide_and_its_notes(tmp_path, extension):
    source = F.write_odp(tmp_path / "talk.odp")
    path = tmp_path / f"copy{extension}"
    path.write_bytes(source.read_bytes())
    document = extract(path)
    assert document.document_type == "odp"
    assert [(u.unit_type, u.unit_index, u.text) for u in document.units] == [
        ("slide", 1, "Raft consensus\nleader election with quolltimeout"),
        ("notes", 1, "speaker notes about terms"),
        ("slide", 2, "Second slide\nlog replication")]


def _rewrite_member(source: Path, target: Path, member: str, change) -> Path:
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            zout.writestr(item, change(data) if item.filename == member else data)
    return target


def test_odf_encrypted_entity_bomb_and_damaged_files(tmp_path, monkeypatch):
    source = F.write_odt(tmp_path / "n.odt")
    # A password-protected ODF file keeps its manifest readable and lists encryption data per entry.
    entry = (b'<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml">'
             b'<manifest:encryption-data manifest:checksum-type="SHA1/1K" manifest:checksum="x"/>'
             b'</manifest:file-entry></manifest:manifest>')
    encrypted = _rewrite_member(source, tmp_path / "enc.odt", "META-INF/manifest.xml",
                                lambda d: d.replace(b"</manifest:manifest>", entry, 1))
    assert reason(encrypted) == "encrypted"
    bomb = _rewrite_member(source, tmp_path / "bomb.odt", "content.xml", lambda d: d.replace(
        b"<office:document-content", b'<!DOCTYPE d [<!ENTITY a "aaaaaaaaaa"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;">]>'
        b"<office:document-content", 1))
    fails(bomb)  # defusedxml refuses entity declarations
    for name, data in (("zero.odt", b""), ("trunc.odt", source.read_bytes()[:300])):
        (tmp_path / name).write_bytes(data)
        fails(tmp_path / name)
    monkeypatch.setattr(limits, "MAX_COMPRESSION_RATIO", 1)
    monkeypatch.setattr(limits, "_RATIO_CHECK_FLOOR", 0)
    assert reason(source) == "decompression_limit"


def test_odf_parts_parsed_in_memory_are_bounded(tmp_path, monkeypatch):
    path = F.write_odt(tmp_path / "n.odt")
    monkeypatch.setattr(limits, "MAX_XML_PART_BYTES", 100)
    assert reason(path) == "decompression_limit"
    assert reason(F.write_epub(tmp_path / "b.epub")) == "decompression_limit"


# --- EPUB ------------------------------------------------------------------------------------------

def test_epub_reads_metadata_then_chapters_in_spine_order(tmp_path):
    document = extract(F.write_epub(tmp_path / "owls.epub"))
    assert document.document_type == "epub" and document.title == "Field Guide to Owls"
    assert [(u.unit_type, u.text) for u in document.units] == [
        ("title", "Field Guide to Owls — A. Writer"),
        ("paragraph", "Barn owls"), ("paragraph", "The barn owl hunts by sound, a tawnyquill trait."),
        ("paragraph", "Snowy owls"), ("paragraph", "Snowy owls nest on the tundra."),
        ("paragraph", "Café notes: ünïcode")]


def test_epub_drm_and_font_obfuscation(tmp_path):
    assert reason(F.write_epub(tmp_path / "r.epub", rights=True)) == "encrypted"
    assert reason(F.write_epub(tmp_path / "e.epub", encrypt_chapter=True)) == "encrypted"
    assert "Snowy owls nest on the tundra." in texts(F.write_epub(tmp_path / "f.epub", obfuscate_font=True))


def test_epub_damaged_and_empty_books(tmp_path):
    fails(F.write_epub(tmp_path / "m.epub", missing_chapter=True))  # never indexed with a chapter missing
    assert texts(F.write_epub(tmp_path / "t.epub", chapters=[("Empty", "<p> </p>")])) == []  # a title alone is no text
    (tmp_path / "zero.epub").write_bytes(b"")
    fails(tmp_path / "zero.epub")
    no_container = tmp_path / "nc.epub"
    with zipfile.ZipFile(no_container, "w") as archive:
        archive.writestr("mimetype", "application/epub+zip")
    fails(no_container)


# --- Word and PowerPoint variants ----------------------------------------------------------------------

@pytest.mark.parametrize("extension", [".docm", ".dotx", ".dotm"])
def test_word_variants_are_read_like_docx(tmp_path, extension):
    path = F.retype(F.write_docx(tmp_path / "b.docx"), tmp_path / f"v{extension}")
    assert texts(path) == ["Word variant body with gorillaword"] and extract(path).document_type == "docx"


@pytest.mark.parametrize("extension", [".pptm", ".ppsx", ".ppsm", ".potx", ".potm"])
def test_powerpoint_variants_are_read_like_pptx(tmp_path, extension):
    path = F.retype(F.write_pptx(tmp_path / "b.pptx"), tmp_path / f"v{extension}")
    assert units(path) == [("slide", "Slide variant with lemurword"), ("notes", "variant speaker notes")]


def test_a_word_file_named_as_a_presentation_is_a_failure_not_a_misread(tmp_path):
    path = tmp_path / "wrong.pptx"
    path.write_bytes(F.write_docx(tmp_path / "b.docx").read_bytes())
    fails(path)


# --- text extensions added in S7b -----------------------------------------------------------------------

@pytest.mark.parametrize("extension", [".srt", ".vtt", ".bib", ".rmd", ".qmd", ".org", ".cu", ".tf", ".proto", ".sol"])
def test_new_plain_text_extensions_are_read_as_text(tmp_path, extension):
    path = tmp_path / f"file{extension}"
    path.write_text("first line\nplatypusword second line\n", encoding="utf-8")
    document = extract(path)
    assert document.document_type == "text" and texts(path) == ["first line", "platypusword second line"]
