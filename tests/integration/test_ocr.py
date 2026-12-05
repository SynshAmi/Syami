# pyrefly: ignore-errors
"""M8 OCR (D-105): text in screenshots and scanned PDFs through Windows OCR, flowing through the ordinary
extraction → chunk → index → search lifecycle, labelled as OCR evidence. Uses the real Windows OCR engine;
skipped where it is unavailable (no bindings or no OCR language). Fallbacks are tested without it."""
from __future__ import annotations

import io

import pytest
from PIL import Image, ImageDraw, ImageFont

from syami.domain.document import NoIndexableText
from syami.infrastructure.documents import image_ocr, pdf_processor
from syami.infrastructure.ocr import windows_ocr

needs_ocr = pytest.mark.skipif(not windows_ocr.available(), reason="Windows OCR is not available on this computer")


def text_image(lines, size=(1000, 260)) -> Image.Image:
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("arial.ttf", 40)
    for i, line in enumerate(lines):
        draw.text((30, 30 + 80 * i), line, fill="black", font=font)
    return image


@needs_ocr
def test_screenshot_text_is_extracted(tmp_path):
    path = tmp_path / "screenshot.png"
    text_image(["Error 0x80070005: Access is denied", "Contact helpdesk"]).save(path)
    processed = image_ocr.ImageOCRProcessor().process(1, str(path))
    assert processed.units[0].unit_type == "ocr"
    assert "Access is denied" in processed.units[0].text and "helpdesk" in processed.units[0].text


@needs_ocr
def test_an_image_without_text_is_metadata_only(tmp_path):
    path = tmp_path / "blank.jpg"
    Image.new("RGB", (400, 300), (30, 120, 200)).save(path)
    with pytest.raises(NoIndexableText) as error:
        image_ocr.ImageOCRProcessor().process(1, str(path))
    assert error.value.reason == "no_text_in_image"


@needs_ocr
def test_a_scanned_pdf_is_read_page_by_page(tmp_path):
    path = tmp_path / "scan.pdf"
    pages = [text_image(["Lease agreement for flat 12B"]), text_image(["Monthly rent 900 pounds"])]
    pages[0].save(path, save_all=True, append_images=pages[1:])  # image-only pages: no text layer
    processed = pdf_processor.PDFProcessor().process(1, str(path))
    assert [u.unit_type for u in processed.units] == ["ocr_page", "ocr_page"]
    assert "Lease agreement" in processed.units[0].text and processed.units[1].unit_index == 2


def test_without_ocr_images_and_scans_degrade_honestly(tmp_path, monkeypatch):
    def unavailable():
        raise windows_ocr.OcrUnavailable("no OCR language is installed in Windows")

    monkeypatch.setattr(windows_ocr, "_engine", unavailable)
    image = tmp_path / "shot.png"
    text_image(["anything"]).save(image)
    with pytest.raises(NoIndexableText) as error:
        image_ocr.ImageOCRProcessor().process(1, str(image))
    assert error.value.reason == "ocr_unavailable"
    scan = tmp_path / "scan.pdf"
    text_image(["anything"]).save(scan)
    with pytest.raises(NoIndexableText) as error:
        pdf_processor.PDFProcessor().process(1, str(scan))
    assert error.value.reason == "no_text_layer"


@needs_ocr
def test_screenshots_and_scans_are_found_by_their_words(tmp_path, syami_home):
    from syami.application.session.coordinator import SearchOutcome, SessionCoordinator
    from syami.interface.console import make_console
    from syami.interface.render import render
    from tests.search_env import SearchEnv

    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    buffer = io.BytesIO()
    text_image(["Boarding pass Gate 42 Flight AI 101"]).save(buffer, format="PNG")
    env.write("Screens/IMG_2031.png", buffer.getvalue())
    buffer = io.BytesIO()
    text_image(["Warranty certificate Zephyr washing machine"]).save(buffer, format="PDF")
    env.write("Scans/doc0001.pdf", buffer.getvalue())
    env.write("Notes/other.txt", "nothing relevant here")
    env.index()
    session = SessionCoordinator(env.db, embedder=env.embedder, background=False, vision=None)
    session.start()
    try:
        for query, name in (("boarding pass gate", "IMG_2031.png"), ("zephyr warranty", "doc0001.pdf")):
            outcome = session.handle(session.route(query))
            assert isinstance(outcome, SearchOutcome)
            assert outcome.result_set.items and outcome.result_set.items[0].document.filename == name, query
        out = io.StringIO()
        render(make_console(file=out, width=120), session.handle(session.route("details 1")))
        assert "Passage (OCR)" in out.getvalue()
    finally:
        session.shutdown()
