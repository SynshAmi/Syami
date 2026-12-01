"""Decode a text file's bytes without knowing its encoding (D-051).

Order: a byte-order mark (UTF-8, UTF-16, UTF-32); UTF-16 without a mark when the NUL-byte pattern
shows it; strict UTF-8; then Windows-1252, the usual encoding of older Windows text files (bytes it
leaves undefined are read as Latin-1). Content that is not text, recognised by NUL bytes or many
control characters, raises NoIndexableText('undecodable') instead of indexing garbage.
"""
import codecs
import re

from syami.domain.document import NoIndexableText

_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),  # before UTF-16 LE: its mark starts with the same two bytes
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)
# Control characters that do not occur in text. Tab, line breaks, form feed and the old DOS
# end-of-file marker (\x1a) are allowed.
_CONTROL = re.compile("[\x00-\x08\x0e-\x19\x1b-\x1f]")
MAX_CONTROL_RATIO = 0.01


def decode_text(data: bytes, declared: str | None = None) -> str:
    """The text in `data`. `declared` (e.g. from an HTML meta tag) is tried after a byte-order mark."""
    for bom, encoding in _BOMS:
        if data.startswith(bom):
            return _checked(_strict(data[len(bom):], encoding))
    if declared:
        try:
            codecs.lookup(declared)
            text = _strict(data, declared)
            if text is not None and "\x00" not in text:
                return _checked(text)
        except LookupError:
            pass
    if b"\x00" in data:
        utf16 = _utf16_without_bom(data)
        if utf16 is None:
            raise NoIndexableText("undecodable")
        return _checked(utf16)
    text = _strict(data, "utf-8")
    if text is None:
        text = data.decode("cp1252", errors=_LATIN1_FALLBACK)
    return _checked(text)


def _strict(data: bytes, encoding: str) -> str | None:
    try:
        return data.decode(encoding)
    except UnicodeDecodeError:
        return None


def _utf16_without_bom(data: bytes) -> str | None:
    """UTF-16 text in mostly Latin script has a NUL in every other byte."""
    sample = data[:4096]
    if len(sample) < 4:
        return None
    even = sample[0::2].count(0) / len(sample[0::2])
    odd = sample[1::2].count(0) / len(sample[1::2])
    for share, encoding in ((odd, "utf-16-le"), (even, "utf-16-be")):
        if share > 0.3:
            text = _strict(data[: len(data) - len(data) % 2], encoding)
            if text is not None and "\x00" not in text:
                return text
    return None


# Windows-1252 leaves five bytes undefined; they are kept as their Latin-1 characters so a stray
# byte never makes a whole file unreadable.
_LATIN1_FALLBACK = "syami-latin1-fallback"
codecs.register_error(_LATIN1_FALLBACK, lambda error: (
    error.object[error.start:error.end].decode("latin-1"), error.end))  # type: ignore[union-attr]


def _checked(text: str | None) -> str:
    if text is None:
        raise NoIndexableText("undecodable")
    if text:
        controls = sum(1 for _ in _CONTROL.finditer(text))
        if "\x00" in text or controls / len(text) > MAX_CONTROL_RATIO:
            raise NoIndexableText("undecodable")
    return text
