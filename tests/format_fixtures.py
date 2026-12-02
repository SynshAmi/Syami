"""Fixture builders for the S7b formats (D-058). Most files are written by a tool independent of
the extractor that reads it: XlsxWriter (.xlsx), xlwt (.xls), python-docx and python-pptx (Word
and PowerPoint variants) and the csv module. OpenDocument (.odt/.ods/.odp) and EPUB files are
assembled here from their specifications (ODF 1.2, EPUB 3), so they test the readers against this
file's reading of those specifications rather than against another implementation's output. No
third-party files are used. The password-protected Office files are committed in
tests/fixtures/encrypted (see its README).
"""
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape
import zipfile

ENCRYPTED = Path(__file__).parent / "fixtures" / "encrypted"

# Main-part content types of the Office variants that share a reader with .docx/.pptx/.xlsx.
_WORD_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_PRESENTATION_MAIN = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
_WORKBOOK_MAIN = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
VARIANT_TYPES = {
    ".docm": (_WORD_MAIN, "application/vnd.ms-word.document.macroEnabled.main+xml"),
    ".dotx": (_WORD_MAIN, "application/vnd.openxmlformats-officedocument.wordprocessingml.template.main+xml"),
    ".dotm": (_WORD_MAIN, "application/vnd.ms-word.template.macroEnabledTemplate.main+xml"),
    ".pptm": (_PRESENTATION_MAIN, "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml"),
    ".ppsx": (_PRESENTATION_MAIN, "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml"),
    ".ppsm": (_PRESENTATION_MAIN, "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml"),
    ".potx": (_PRESENTATION_MAIN, "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml"),
    ".potm": (_PRESENTATION_MAIN, "application/vnd.ms-powerpoint.template.macroEnabled.main+xml"),
    ".xlsm": (_WORKBOOK_MAIN, "application/vnd.ms-excel.sheet.macroEnabled.main+xml"),
    ".xltx": (_WORKBOOK_MAIN, "application/vnd.openxmlformats-officedocument.spreadsheetml.template.main+xml"),
    ".xltm": (_WORKBOOK_MAIN, "application/vnd.ms-excel.template.macroEnabled.main+xml"),
}


def retype(source: Path, target: Path) -> Path:
    """A copy of an Office file with its main part's content type changed to `target`'s variant.
    Office's own variants differ from the base format in this content type (and macro-enabled files
    also carry a vbaProject part, which Syami never reads)."""
    old, new = VARIANT_TYPES[target.suffix.lower()]
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                assert old.encode() in data, "base file has an unexpected main content type"
                data = data.replace(old.encode(), new.encode())
            zout.writestr(item, data)
    return target


# --- spreadsheets ------------------------------------------------------------------------------

def write_xlsx(path: Path, sheets: dict[str, list[list]] | None = None, hidden: tuple[str, ...] = ()) -> Path:
    import xlsxwriter

    sheets = sheets if sheets is not None else BUDGET
    workbook = xlsxwriter.Workbook(str(path))
    date_format = workbook.add_format({"num_format": "yyyy-mm-dd"})
    for name, rows in sheets.items():
        sheet = workbook.add_worksheet(name)
        if name in hidden:
            sheet.hide()
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if value is None:
                    continue
                if isinstance(value, (date, datetime)):
                    sheet.write_datetime(r, c, value if isinstance(value, datetime) else datetime(value.year, value.month, value.day), date_format)
                elif isinstance(value, str) and value.startswith("="):
                    sheet.write_formula(r, c, value, None, 1250)  # cached result, as Excel stores one
                else:
                    sheet.write(r, c, value)
    workbook.close()
    return path


def write_xls(path: Path, sheets: dict[str, list[list]] | None = None) -> Path:
    import xlwt

    sheets = sheets if sheets is not None else BUDGET
    book = xlwt.Workbook(encoding="utf-8")
    date_style = xlwt.easyxf(num_format_str="YYYY-MM-DD")
    for name, rows in sheets.items():
        sheet = book.add_sheet(name)
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if value is None or (isinstance(value, str) and value.startswith("=")):
                    continue  # xlwt stores no cached formula results
                if isinstance(value, (date, datetime)):
                    sheet.write(r, c, value, date_style)
                else:
                    sheet.write(r, c, value)
    book.save(str(path))
    return path


BUDGET = {
    "Budget 2024": [
        ["Month", "Rent", "Groceries", "Note"],
        ["January", 1200, 310.5, "zebrafinch deposit paid"],
        ["February", 1200, 295.25, None],
        ["Total", "=SUM(B2:B3)", None, "Grüße und Café"],
        ["Paid on", date(2024, 2, 1), True, None],
    ],
    "Empty": [],
    "Notes": [[None, None, "quokka reminder in column C"]],
}


def _ods_cell(value) -> str:
    """One spreadsheet cell: its typed value and the text a spreadsheet application displays."""
    if value is None:
        return "<table:table-cell/>"
    if isinstance(value, bool):
        attributes, shown = f'office:value-type="boolean" office:boolean-value="{str(value).lower()}"', str(value).upper()
    elif isinstance(value, (int, float)):
        attributes, shown = f'office:value-type="float" office:value="{value}"', str(value)
    elif isinstance(value, date):
        attributes, shown = f'office:value-type="date" office:date-value="{value.isoformat()}"', value.isoformat()
    elif value.startswith("="):
        # A formula and the result an application stores beside it (2400); the reader never evaluates formulas.
        attributes, shown = f'table:formula="of:{_xml(value)}" office:value-type="float" office:value="2400"', "2400"
    else:
        attributes, shown = 'office:value-type="string"', value
    return f"<table:table-cell {attributes}><text:p>{_xml(shown)}</text:p></table:table-cell>"


def write_ods(path: Path, sheets: dict[str, list[list]] | None = None) -> Path:
    sheets = sheets if sheets is not None else BUDGET
    tables = []
    for name, rows in sheets.items():
        rows = rows or [[None]]  # a table holds at least one row (ODF 1.2, 9.1.2)
        columns = max(1, *(len(row) for row in rows))
        tables.append(f'<table:table table:name="{_xml(name)}">'
                      f'<table:table-column table:number-columns-repeated="{columns}"/>'
                      + "".join("<table:table-row>" + "".join(_ods_cell(value) for value in row) + "</table:table-row>"
                                for row in rows)
                      + "</table:table>")
    return _write_odf(path, "spreadsheet", "".join(tables))


def write_csv(path: Path, rows: list[list], delimiter: str = ",", encoding: str = "utf-8") -> Path:
    import csv

    with open(path, "w", encoding=encoding, newline="") as handle:
        csv.writer(handle, delimiter=delimiter).writerows(rows)
    return path


# --- OpenDocument ---------------------------------------------------------------------------------
# The .ods/.odt/.odp fixtures are ODF 1.2 packages written here from the OASIS OpenDocument 1.2
# specification (Part 1: the XML; Part 3: the package): a stored `mimetype` member first, then
# content.xml, styles.xml and META-INF/manifest.xml. No ODF library is used (D-058: odfpy was not
# approved, its licence differing by file), so these files are not independent of the reader's
# understanding of the specification; the same holds for the EPUB fixtures below.

_ODF_NAMESPACES = " ".join(f'xmlns:{prefix}="{uri}"' for prefix, uri in (
    ("office", "urn:oasis:names:tc:opendocument:xmlns:office:1.0"),
    ("style", "urn:oasis:names:tc:opendocument:xmlns:style:1.0"),
    ("text", "urn:oasis:names:tc:opendocument:xmlns:text:1.0"),
    ("table", "urn:oasis:names:tc:opendocument:xmlns:table:1.0"),
    ("draw", "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"),
    ("fo", "urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"),
    ("svg", "urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"),
    ("presentation", "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0"),
    ("dc", "http://purl.org/dc/elements/1.1/"),
))
_ODF_MIMETYPES = {
    "text": "application/vnd.oasis.opendocument.text",
    "spreadsheet": "application/vnd.oasis.opendocument.spreadsheet",
    "presentation": "application/vnd.oasis.opendocument.presentation",
}
_XML_DECLARATION = '<?xml version="1.0" encoding="UTF-8"?>'


def _xml(text: str) -> str:
    return escape(text, {'"': "&quot;"})


def _write_odf(path: Path, kind: str, body: str, automatic_styles: str = "", master_styles: str = "") -> Path:
    mimetype = _ODF_MIMETYPES[kind]
    content = (f'{_XML_DECLARATION}<office:document-content {_ODF_NAMESPACES} office:version="1.2">'
               f"<office:body><office:{kind}>{body}</office:{kind}></office:body></office:document-content>")
    styles = (f'{_XML_DECLARATION}<office:document-styles {_ODF_NAMESPACES} office:version="1.2">'
              f"<office:automatic-styles>{automatic_styles}</office:automatic-styles>"
              f"<office:master-styles>{master_styles}</office:master-styles></office:document-styles>")
    manifest = (f'{_XML_DECLARATION}<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" '
                'manifest:version="1.2">'
                f'<manifest:file-entry manifest:full-path="/" manifest:version="1.2" manifest:media-type="{mimetype}"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>'
                '<manifest:file-entry manifest:full-path="styles.xml" manifest:media-type="text/xml"/>'
                "</manifest:manifest>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), mimetype)  # first and stored (Part 3, 3.3)
        archive.writestr("content.xml", content)
        archive.writestr("styles.xml", styles)
        archive.writestr("META-INF/manifest.xml", manifest)
    return path


def _p(text: str) -> str:
    return f"<text:p>{_xml(text)}</text:p>"


def write_odt(path: Path) -> Path:
    note = ('<text:note text:id="n1" text:note-class="footnote"><text:note-citation>1</text:note-citation>'
            f"<text:note-body>{_p('footnote about covariance')}</text:note-body></text:note>")
    comment = f"<office:annotation><dc:creator>Reviewer</dc:creator>{_p('reviewer comment never indexed')}</office:annotation>"
    items = "".join(f"<text:list-item>{_p(text)}</text:list-item>" for text in ("predict step", "update step"))
    rows = "".join("<table:table-row>" + "".join(f'<table:table-cell office:value-type="string">{_p(value)}'
                                                 "</table:table-cell>" for value in row) + "</table:table-row>"
                   for row in (["Metric", "Value"], ["RMSE", "0.42"]))
    body = ('<text:h text:outline-level="1">Kalman filter notes</text:h>'
            f"<text:p>The narwhalgain controls <text:span>how much</text:span> we trust measurements.{note}{comment}</text:p>"
            f"<text:list>{items}</text:list>"
            f'<table:table table:name="Results"><table:table-column table:number-columns-repeated="2"/>{rows}</table:table>'
            + _p("Pünktlich: ελληνικά and 日本語 text"))
    master = ('<style:master-page style:name="Standard" style:page-layout-name="Layout">'
              f"<style:header>{_p('Confidential odt header')}</style:header>"
              f"<style:footer>{_p('odt page footer')}</style:footer></style:master-page>")
    return _write_odf(path, "text", body, '<style:page-layout style:name="Layout"/>', master)


def write_odp(path: Path) -> Path:
    def frame(text: str) -> str:
        return (f'<draw:frame svg:width="20cm" svg:height="3cm" svg:x="1cm" svg:y="1cm">'
                f"<draw:text-box>{_p(text)}</draw:text-box></draw:frame>")

    pages = []
    for number, (title, body, notes) in enumerate([
            ("Raft consensus", "leader election with quolltimeout", "speaker notes about terms"),
            ("Second slide", "log replication", None)], start=1):
        speaker_notes = f"<presentation:notes>{frame(notes)}</presentation:notes>" if notes else ""
        pages.append(f'<draw:page draw:name="page{number}" draw:master-page-name="Default">'
                     f"{frame(title)}{frame(body)}{speaker_notes}</draw:page>")
    return _write_odf(path, "presentation", "".join(pages), '<style:page-layout style:name="Layout"/>',
                      '<style:master-page style:name="Default" style:page-layout-name="Layout"/>')


# --- EPUB ---------------------------------------------------------------------------------------

def write_epub(path: Path, chapters: list[tuple[str, str]] | None = None, title: str = "Field Guide to Owls",
               author: str = "A. Writer", rights: bool = False, encrypt_chapter: bool = False,
               obfuscate_font: bool = False, missing_chapter: bool = False) -> Path:
    chapters = chapters if chapters is not None else [
        ("Barn owls", "<h1>Barn owls</h1><p>The barn owl hunts by sound, a tawnyquill trait.</p>"),
        ("Snowy owls", "<h1>Snowy owls</h1><p>Snowy owls nest on the tundra.</p><p>Café notes: ünïcode</p>"),
    ]
    manifest = "".join(f'<item id="c{i}" href="text/chapter%20{i}.xhtml" media-type="application/xhtml+xml"/>'
                       for i in range(len(chapters)))
    manifest += '<item id="font" href="fonts/f.otf" media-type="font/otf"/>'
    spine = "".join(f'<itemref idref="c{i}"/>' for i in range(len(chapters)))
    package = (f'<?xml version="1.0" encoding="UTF-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
               f'unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">'
               f'urn:uuid:1</dc:identifier><dc:title>{title}</dc:title><dc:creator>{author}</dc:creator>'
               f'<dc:language>en</dc:language></metadata><manifest>{manifest}</manifest><spine>{spine}</spine></package>')
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip")  # stored, first
        archive.writestr("META-INF/container.xml",
                         '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:'
                         'container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/'
                         'oebps-package+xml"/></rootfiles></container>')
        archive.writestr("OEBPS/content.opf", package, zipfile.ZIP_DEFLATED)
        for i, (heading, body) in enumerate(chapters):
            if missing_chapter and i == len(chapters) - 1:
                continue
            archive.writestr(f"OEBPS/text/chapter {i}.xhtml",
                             f'<?xml version="1.0" encoding="UTF-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head>'
                             f'<title>{title}</title><style>p {{ color: red }}</style></head><body>{body}</body></html>',
                             zipfile.ZIP_DEFLATED)
        archive.writestr("OEBPS/fonts/f.otf", b"\x00font")
        if rights:
            archive.writestr("META-INF/rights.xml", "<rights/>")
        encrypted = []
        if encrypt_chapter:
            encrypted.append(("http://www.w3.org/2001/04/xmlenc#aes128-cbc", "OEBPS/text/chapter%200.xhtml"))
        if obfuscate_font:
            encrypted.append(("http://www.idpf.org/2008/embedding", "OEBPS/fonts/f.otf"))
        if encrypted:
            entries = "".join(f'<enc:EncryptedData><enc:EncryptionMethod Algorithm="{algorithm}"/><enc:CipherData>'
                              f'<enc:CipherReference URI="{uri}"/></enc:CipherData></enc:EncryptedData>'
                              for algorithm, uri in encrypted)
            archive.writestr("META-INF/encryption.xml",
                             '<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
                             f'xmlns:enc="http://www.w3.org/2001/04/xmlenc#">{entries}</encryption>')
    return path


# --- Word and PowerPoint ---------------------------------------------------------------------------

def write_docx(path: Path, text: str = "Word variant body with gorillaword") -> Path:
    import docx

    document = docx.Document()
    document.add_paragraph(text)
    document.save(str(path))
    return path


def write_pptx(path: Path, text: str = "Slide variant with lemurword") -> Path:
    import pptx

    presentation = pptx.Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    title, notes = slide.shapes.title, slide.notes_slide.notes_text_frame
    assert title is not None and notes is not None
    title.text = text
    notes.text = "variant speaker notes"
    presentation.save(str(path))
    return path
