"""Extractors for the current formats' gaps and the Tier 1 formats, with their no-text states and
safety limits (D-051). Fixtures are generated here; no third-party files are used."""
import codecs
import json
from pathlib import Path
import zipfile

import pytest

from syami.domain.document import CONTENT_INDEXED_EXTENSIONS, NoIndexableText
from syami.infrastructure.documents import limits
from syami.infrastructure.documents.markup import html_to_text, rtf_to_text
from syami.infrastructure.documents.registry import build_processors, extract_with
from syami.infrastructure.documents.text_decoding import decode_text
from syami_eval.corpus import write_pdf

PROCESSORS = build_processors()


def extract(path: Path):
    return extract_with(PROCESSORS, 1, str(path))


def text_of(path: Path) -> str:
    return "\n".join(unit.text for unit in extract(path).units)


def reason(path: Path) -> str:
    with pytest.raises(NoIndexableText) as outcome:
        extract(path)
    return outcome.value.reason


def test_every_content_indexed_extension_has_a_processor():
    assert set(PROCESSORS) == CONTENT_INDEXED_EXTENSIONS
    assert {".py", ".json", ".yaml", ".html", ".ipynb", ".rtf", ".eml"} <= CONTENT_INDEXED_EXTENSIONS
    assert {".csv", ".xlsx", ".odt", ".epub"} <= CONTENT_INDEXED_EXTENSIONS  # S7b (D-058)
    assert not {".env", ".pem", ".doc", ".ppt", ".msg"} & CONTENT_INDEXED_EXTENSIONS


# --- Word ------------------------------------------------------------------------------------------

def test_docx_reads_tables_in_order_and_headers_and_footers_once(tmp_path):
    from docx import Document

    document = Document()
    document.add_paragraph("Opening paragraph")
    table = document.add_table(rows=2, cols=3)
    header, footer = document.sections[0].header, document.sections[0].footer
    table.cell(0, 0).text, table.cell(0, 1).text, table.cell(0, 2).text = "Quarter", "Revenue", "Owner"
    table.cell(1, 0).text, table.cell(1, 1).text = "Q3", "zebracount 42"
    table.cell(1, 1).merge(table.cell(1, 2))
    inner = table.cell(1, 0).add_table(rows=1, cols=1)
    inner.cell(0, 0).text = "nested cell text"
    document.add_paragraph("Closing paragraph")
    header.paragraphs[0].text = "Confidential header"
    footer.paragraphs[0].text = "Page footer text"
    document.add_section()  # the second section's header is linked to the first: read once
    path = tmp_path / "report.docx"
    document.save(str(path))

    units = extract(path).units
    texts = [unit.text for unit in units]
    assert texts[0] == "Opening paragraph" and texts[1] == "Quarter | Revenue | Owner"
    assert texts[2] == "Q3 | zebracount 42" and "nested cell text" in texts[3]  # merged cell once
    assert texts.index("Closing paragraph") > texts.index("Q3 | zebracount 42")
    assert texts.count("Confidential header") == 1 and texts.count("Page footer text") == 1
    assert {unit.unit_type for unit in units} == {"paragraph", "table_row", "header", "footer"}


# --- PowerPoint ------------------------------------------------------------------------------------

def test_pptx_reads_grouped_shapes_tables_and_speaker_notes(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches

    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    title = slide.shapes.title
    assert title is not None
    title.text = "Roadmap"
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(Inches(1), Inches(1), Inches(2), Inches(1)).text_frame.text = "grouped quokka label"
    inner = group.shapes.add_group_shape()
    inner.shapes.add_textbox(Inches(1), Inches(2), Inches(2), Inches(1)).text_frame.text = "deeply grouped"
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(3), Inches(4), Inches(1)).table
    table.cell(0, 0).text, table.cell(0, 1).text = "Milestone", "Date"
    table.cell(1, 0).text, table.cell(1, 1).text = "Beta", "March"
    notes_frame = slide.notes_slide.notes_text_frame
    assert notes_frame is not None
    notes_frame.text = "Remember the pelican anecdote"
    deck.slides.add_slide(deck.slide_layouts[6])  # blank slide: no units
    path = tmp_path / "deck.pptx"
    deck.save(str(path))

    units = extract(path).units
    slide_text = units[0].text
    assert units[0].unit_type == "slide" and units[0].unit_index == 1
    for expected in ("Roadmap", "grouped quokka label", "deeply grouped", "Milestone | Date", "Beta | March"):
        assert expected in slide_text
    assert (units[1].unit_type, units[1].unit_index, units[1].text) == ("notes", 1, "Remember the pelican anecdote")
    assert len(units) == 2


# --- PDF -------------------------------------------------------------------------------------------

def test_pdf_with_text_is_extracted(tmp_path):
    path = tmp_path / "a.pdf"
    write_pdf(path, "Title", ["the walrus protocol is described here"])
    assert "walrus protocol" in text_of(path)


def test_password_protected_pdf_is_reported_as_encrypted(tmp_path):
    from pypdf import PdfReader, PdfWriter

    source = tmp_path / "plain.pdf"
    write_pdf(source, "Title", ["secret walrus text"])
    writer = PdfWriter(clone_from=PdfReader(source))
    writer.encrypt(user_password="hunter2", owner_password="owner", algorithm="RC4-128")
    locked = tmp_path / "locked.pdf"
    writer.write(locked)
    assert reason(locked) == "encrypted"


def test_pdf_with_only_an_owner_password_is_read_like_a_viewer_would(tmp_path):
    from pypdf import PdfReader, PdfWriter

    source = tmp_path / "plain.pdf"
    write_pdf(source, "Title", ["open walrus text"])
    writer = PdfWriter(clone_from=PdfReader(source))
    writer.encrypt(user_password="", owner_password="owner", algorithm="RC4-128")
    restricted = tmp_path / "restricted.pdf"
    writer.write(restricted)
    assert "open walrus text" in text_of(restricted)


def test_scanned_pdf_is_reported_as_having_no_text_layer(tmp_path):
    from PIL import Image

    path = tmp_path / "scan.pdf"
    Image.new("L", (200, 100), color=128).save(path)
    assert reason(path) == "no_text_layer"


def test_pdf_without_text_or_images_has_no_units(tmp_path):
    path = tmp_path / "blank.pdf"
    write_pdf(path, "", [])
    assert extract(path).units == []


# --- text encodings --------------------------------------------------------------------------------

@pytest.mark.parametrize("data", [
    "Café Zürich naïve".encode("utf-8"),
    codecs.BOM_UTF8 + "Café Zürich naïve".encode("utf-8"),
    codecs.BOM_UTF16_LE + "Café Zürich naïve".encode("utf-16-le"),
    codecs.BOM_UTF16_BE + "Café Zürich naïve".encode("utf-16-be"),
    "Café Zürich naïve".encode("utf-16-le"),  # no byte-order mark (e.g. some Windows tools)
    codecs.BOM_UTF32_LE + "Café Zürich naïve".encode("utf-32-le"),
    "Café Zürich naïve".encode("cp1252"),  # older Windows text
])
def test_text_is_decoded_whatever_its_encoding(data):
    assert decode_text(data) == "Café Zürich naïve"


def test_cp1252_with_undefined_bytes_still_decodes():
    assert decode_text(b"price \x80 5 \x81 end") == "price € 5 \x81 end"


@pytest.mark.parametrize("data", [bytes(range(256)) * 4, bytes(range(1, 256)) * 4,  # with and without NULs
                                  bytes([3, 7, 18, 200, 5, 25, 31, 2, 150, 66] * 40),
b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" * 50,
                                  b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff"])
def test_binary_content_is_reported_as_undecodable(data):
    with pytest.raises(NoIndexableText) as outcome:
        decode_text(data)
    assert outcome.value.reason == "undecodable"


def test_binary_file_with_a_text_extension_is_metadata_only(tmp_path):
    path = tmp_path / "data.txt"
    path.write_bytes(bytes(range(256)) * 10)
    assert reason(path) == "undecodable"


# --- Tier 1 ----------------------------------------------------------------------------------------

def test_code_and_configuration_are_read_as_text(tmp_path):
    (tmp_path / "tool.py").write_text("def frobnicate():\n    return 'quasar'\n", encoding="utf-8")
    (tmp_path / "settings.yaml").write_text("retries: 3\nendpoint: orbital\n", encoding="utf-8")
    assert "def frobnicate():" in text_of(tmp_path / "tool.py")
    assert "endpoint: orbital" in text_of(tmp_path / "settings.yaml")


def test_html_keeps_visible_text_and_drops_scripts_and_styles(tmp_path):
    html = """<html><head><title>Garden plan</title><style>p {color: red}</style>
    <script>var hidden = 'scriptword';</script></head>
    <body><h1>Tomatoes</h1><p>Plant the <b>heirloom</b> seeds &amp; water daily.</p>
    <table><tr><td>Bed</td><td>North</td></tr></table><img src=x alt="trellis photo">
    <noscript>noscriptword</noscript></body></html>"""
    path = tmp_path / "plan.html"
    path.write_text(html, encoding="utf-8")
    text = text_of(path)
    assert text.splitlines()[0] == "Garden plan"
    assert "Plant the heirloom seeds & water daily." in text and "Bed | North" in text and "trellis photo" in text
    assert "scriptword" not in text and "color" not in text and "noscriptword" not in text


def test_html_declared_charset_is_honoured(tmp_path):
    path = tmp_path / "old.htm"
    path.write_bytes('<meta charset="windows-1251"><p>Привет мир</p>'.encode("cp1251"))
    assert "Привет мир" in text_of(path)


def test_rtf_text_with_code_page_unicode_and_skipped_destinations():
    backslash = chr(92)
    unicode_words = f"Unicode {backslash}u8364? euro and {backslash}u-3913?"  # euro sign; a negative code point
    rtf = (r"{\rtf1\ansi\ansicpg1252\deff0{\fonttbl{\f0 Arial;}}{\colortbl;\red0\green0\blue0;}"
           r"{\*\generator Riched20;}{\info{\title Hidden title}}{\header Running header}"
           r"\pard Caf\'e9 meeting\par Second line with \b bold\b0  text\par "
           + unicode_words + r"{\field{\*\fldinst HYPERLINK x}{\fldrslt link text}}\par" "\n"
           r"Escaped \{braces\} and back\\slash\tab tabbed}")
    text = rtf_to_text(rtf)
    assert text.splitlines() == ["Caf" + chr(0xE9) + " meeting", "Second line with bold text",
                                 "Unicode " + chr(0x20AC) + " euro and " + chr(0xF0B7) + "link text",
                                 "Escaped {braces} and back" + backslash + "slash tabbed"]
    assert "Arial" not in text and "Hidden title" not in text and "Riched20" not in text and "header" not in text


def test_rtf_file_and_a_fake_rtf(tmp_path):
    good = tmp_path / "letter.rtf"
    good.write_bytes(rb"{\rtf1\ansi Dear committee\par Regards}")
    assert text_of(good) == "Dear committee\nRegards"
    fake = tmp_path / "fake.rtf"
    fake.write_bytes(b"not rtf at all")
    assert reason(fake) == "undecodable"


def test_notebook_reads_markdown_and_code_cells_but_not_outputs(tmp_path):
    notebook = {"nbformat": 4, "cells": [
        {"cell_type": "markdown", "source": ["# Analysis of ", "penguin colonies"]},
        {"cell_type": "code", "source": "colonies = load()\n", "outputs": [
            {"output_type": "stream", "text": ["outputword 12345"]}]},
        {"cell_type": "code", "source": []},
    ]}
    path = tmp_path / "analysis.ipynb"
    path.write_text(json.dumps(notebook), encoding="utf-8")
    units = extract(path).units
    assert [(u.unit_type, u.unit_index, u.text) for u in units] == [
        ("markdown_cell", 1, "# Analysis of penguin colonies"), ("code_cell", 2, "colonies = load()")]
    broken = tmp_path / "broken.ipynb"
    broken.write_text("{not json", encoding="utf-8")
    assert reason(broken) == "undecodable"


def test_email_reads_headers_and_body_and_names_attachments_only(tmp_path):
    from email.message import EmailMessage

    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = "Budget review", "ana@example.com", "team@example.com"
    message.set_content("Hi team,\nThe narwhal budget is attached.\n")
    message.add_alternative("<p>Hi team, the <b>narwhal</b> budget</p>", subtype="html")
    message.add_attachment(b"attachmentsecretword", maintype="application", subtype="octet-stream",
                           filename="budget.xlsx")
    path = tmp_path / "mail.eml"
    path.write_bytes(bytes(message))
    text = text_of(path)
    assert "Subject: Budget review" in text and "From: ana@example.com" in text
    assert "The narwhal budget is attached." in text and "Attachments: budget.xlsx" in text
    assert "attachmentsecretword" not in text


def test_html_only_email_body_is_converted(tmp_path):
    from email.message import EmailMessage

    message = EmailMessage()
    message["Subject"] = "Notice"
    message.set_content("<html><body><p>Library closes <i>early</i></p><script>x()</script></body></html>",
                        subtype="html")
    path = tmp_path / "notice.eml"
    path.write_bytes(bytes(message))
    assert "Library closes early" in text_of(path) and "x()" not in text_of(path)


def test_html_to_text_handles_unclosed_tags():
    assert html_to_text("<p>one<p>two<br>three<li>four") == "one\ntwo\nthree\nfour"


# --- safety limits ---------------------------------------------------------------------------------

def test_file_over_its_size_limit_is_not_opened(tmp_path, monkeypatch):
    monkeypatch.setitem(limits.MAX_FILE_BYTES, "text", 100)
    path = tmp_path / "big.txt"
    path.write_text("x" * 101, encoding="utf-8")
    assert reason(path) == "too_large"


def test_extracted_text_over_the_limit_is_not_indexed(tmp_path, monkeypatch):
    from syami.infrastructure.documents import registry

    monkeypatch.setattr(registry, "MAX_EXTRACTED_CHARS", 50)
    path = tmp_path / "long.md"
    path.write_text("word " * 20, encoding="utf-8")
    assert reason(path) == "text_limit"


def test_office_zip_bomb_is_refused_before_parsing(tmp_path):
    path = tmp_path / "bomb.docx"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", b"\0" * (8 * 1024 * 1024))  # compresses about 1000:1
    assert reason(path) == "decompression_limit"


def test_office_file_unpacking_beyond_the_total_limit_is_refused(tmp_path, monkeypatch):
    from docx import Document

    path = tmp_path / "ok.docx"
    Document().save(str(path))
    assert extract(path).units == []
    monkeypatch.setattr(limits, "MAX_UNCOMPRESSED_BYTES", 1000)
    assert reason(path) == "decompression_limit"


def test_missing_source_is_reported_as_unavailable_not_as_no_text(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract(tmp_path / "gone.txt")
