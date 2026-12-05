"""Windows' built-in OCR engine (M8, D-105) through the pywinrt bindings (winrt-* packages, MIT).

No model download: Windows.Media.Ocr uses the recognisers of the installed Windows language packs. Images are
decoded with Pillow (limits as in visual search), scaled to the engine's maximum dimension, re-encoded as PNG
in memory and handed to the engine. Runs inside the isolated extraction process like every other extractor.
If the bindings or a recogniser are missing, `available()` is False and images stay metadata-only.
"""
from __future__ import annotations

import asyncio
import io

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_PIXELS = 80_000_000
MIN_SIDE = 40  # smaller images hold no readable text


class OcrUnavailable(RuntimeError):
    pass


def _engine():
    try:
        from winrt.windows.media.ocr import OcrEngine
    except ImportError as error:
        raise OcrUnavailable("the Windows OCR bindings are not installed") from error
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise OcrUnavailable("no OCR language is installed in Windows")
    return engine


def available() -> bool:
    try:
        _engine()
        return True
    except Exception:
        return False


def _png_bytes(image) -> bytes | None:
    from PIL import Image

    from winrt.windows.media.ocr import OcrEngine

    if min(image.size) < MIN_SIDE:
        return None
    limit = OcrEngine.max_image_dimension
    if max(image.size) > limit:
        image.thumbnail((limit, limit), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


async def _recognize(engine, png: bytes) -> str:
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(png)
    await writer.store_async()
    await writer.flush_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await engine.recognize_async(bitmap)
    return "\n".join(line.text for line in result.lines)


def recognize_images(images) -> list[str]:
    """OCR text for each PIL image (empty string when none). Raises OcrUnavailable."""
    engine = _engine()
    out = []
    for image in images:
        png = _png_bytes(image)
        out.append(asyncio.run(_recognize(engine, png)).strip() if png else "")
    return out


def recognize_file(path: str) -> str:
    from pathlib import Path

    from PIL import Image

    if Path(path).stat().st_size > MAX_FILE_BYTES:
        return ""
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with Image.open(path) as image:
        image.load()
        return recognize_images([image.copy()])[0]
