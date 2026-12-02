"""Text from HTML and RTF with the standard library only (D-051; no new dependencies, D-034)."""
from html.parser import HTMLParser
import re

# --- HTML -----------------------------------------------------------------------------------------

_SKIPPED = {"script", "style", "noscript", "template", "svg", "math", "head"}
_BLOCK = {
    "address", "article", "aside", "blockquote", "br", "caption", "dd", "details", "div", "dl", "dt",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li",
    "main", "nav", "ol", "p", "pre", "section", "summary", "table", "tr", "ul",
}
_CELL = {"td", "th"}
_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.IGNORECASE)


def declared_html_charset(data: bytes) -> str | None:
    """The charset an HTML file declares in a meta tag near its start, if any."""
    match = _META_CHARSET.search(data[:4096])
    return match.group(1).decode("ascii", "ignore") if match else None


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title: list[str] = []
        self._skip_depth = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag in _SKIPPED:
            self._skip_depth += 1
        elif tag in _BLOCK:
            self.parts.append("\n")
        elif tag in _CELL:
            self.parts.append(" | ")
        elif tag == "img":
            alt = dict(attrs).get("alt")
            if alt and not self._skip_depth:
                self.parts.append(f" {alt} ")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in _SKIPPED:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if self._in_title:
            self.title.append(data)
        elif not self._skip_depth:
            self.parts.append(data)


def html_to_text(html: str, with_title: bool = True) -> str:
    """Visible text of an HTML document: the title, then the body, one block per line. Scripts,
    styles and other non-visible content are dropped; image alt text is kept. `with_title=False`
    leaves the title out (an EPUB chapter's title usually repeats the book's)."""
    parser = _HTMLText()
    parser.feed(html)
    parser.close()
    lines = [" ".join(line.split()) for line in "".join(parser.parts).split("\n")]
    title = " ".join("".join(parser.title).split()) if with_title else ""
    return "\n".join(([title] if title else []) + [line for line in lines if line.strip(" |")])


# --- RTF ------------------------------------------------------------------------------------------

_RTF_TOKEN = re.compile(r"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
# Destinations whose content is not document text.
_RTF_SKIP = {
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "fldinst", "themedata", "colorschememapping",
    "datastore", "latentstyles", "listtable", "listoverridetable", "rsidtbl", "generator", "xmlnstbl",
    "mmathPr", "filetbl", "revtbl", "listtext", "pntext", "pntxta", "pntxtb", "bkmkstart", "bkmkend", "objdata",
    "blipuid", "datafield", "header", "footer", "headerl", "headerr", "headerf", "footerl", "footerr", "footerf",
    "nonshppict", "shppict", "sp", "shpinst", "userprops", "docvar", "template", "operator", "author", "title",
}
_RTF_SYMBOLS = {
    "par": "\n", "line": "\n", "sect": "\n", "page": "\n", "row": "\n", "tab": "\t", "cell": " | ",
    "emdash": "\u2014", "endash": "\u2013", "lquote": "\u2018", "rquote": "\u2019", "ldblquote": "\u201c",
    "rdblquote": "\u201d", "bullet": "\u2022", "emspace": " ", "enspace": " ", "qmspace": " ",
}
_RTF_ESCAPES = {"\\": "\\", "{": "{", "}": "}", "~": "\u00a0", "_": "-", "-": "", "\n": "\n", "\r": "\n"}


def rtf_to_text(rtf: str) -> str:
    """Plain text of an RTF document (RTF is 7-bit; read the file as Latin-1).

    Handles groups, skipped destinations (font tables, pictures, field instructions, `\\*`
    destinations), `\\'hh` bytes in the document's ANSI code page, and `\\uN` characters with
    their `\\ucN` fallback skipping. Headers and footers are skipped: their text repeats on every
    page and is not part of the body.
    """
    codepage = "cp1252"
    out: list[str] = []
    pending_bytes = bytearray()
    stack: list[tuple[bool, int]] = []
    skipping, uc = False, 1  # in an ignored destination; characters to skip after \uN
    to_skip = 0
    first_in_group = False
    star = False

    def flush_bytes() -> None:
        if pending_bytes:
            try:
                out.append(pending_bytes.decode(codepage, errors="replace"))
            except LookupError:  # a code page Python does not know
                out.append(pending_bytes.decode("latin-1"))
            pending_bytes.clear()

    for match in _RTF_TOKEN.finditer(rtf):
        word, arg, hexbyte, symbol, brace, text = match.groups()
        if brace == "{":
            flush_bytes()
            stack.append((skipping, uc))
            first_in_group, star = True, False
            continue
        if brace == "}":
            flush_bytes()
            skipping, uc = stack.pop() if stack else (False, 1)
            first_in_group, star, to_skip = False, False, 0
            continue
        if word is None and symbol is None and hexbyte is None and text is None:
            continue  # raw line breaks are not text in RTF
        if symbol == "*":
            star = True
            continue
        if word is not None:
            if first_in_group and (star or word in _RTF_SKIP):
                skipping = True
            first_in_group = False
            if word == "ansicpg" and arg:
                codepage = f"cp{arg}"
            elif word == "uc" and arg:
                uc = int(arg)
            elif skipping:
                continue
            elif word == "u" and arg:
                flush_bytes()
                code = int(arg)
                out.append(chr(code + 65536 if code < 0 else code))
                to_skip = uc
            elif word in _RTF_SYMBOLS:
                flush_bytes()
                out.append(_RTF_SYMBOLS[word])
            continue
        first_in_group = False
        if skipping:
            continue
        if hexbyte is not None:
            if to_skip:
                to_skip -= 1
            else:
                pending_bytes.append(int(hexbyte, 16))
            continue
        flush_bytes()
        if symbol is not None:
            if to_skip:
                to_skip -= 1
            else:
                out.append(_RTF_ESCAPES.get(symbol, ""))
            continue
        if text:
            if to_skip:
                skip = min(to_skip, len(text))
                text, to_skip = text[skip:], to_skip - skip
            out.append(text)
    flush_bytes()
    lines = [" ".join(line.replace("\t", " ").split()) for line in "".join(out).split("\n")]
    return "\n".join(line for line in lines if line.strip(" |"))
