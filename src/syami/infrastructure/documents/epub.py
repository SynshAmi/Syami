"""EPUB e-books (S7b, D-058), with the standard library's ZIP reader, defusedxml and the existing
HTML extractor (markup.py). No e-book library is used (ebooklib is AGPL, D-034).

- `META-INF/container.xml` names the package document; its spine lists the chapters in reading
  order. Each chapter (XHTML or HTML) is converted like an HTML file, without its `<title>`.
- The first unit is the book's title and authors from the package metadata.
- DRM: a book with `META-INF/rights.xml`, or whose `encryption.xml` encrypts a chapter, is
  `encrypted`. Font obfuscation (which `encryption.xml` also describes) does not stop extraction.
- A chapter the spine names but the archive lacks makes the file malformed (a failure, retried
  under P-010): a book is never indexed with chapters missing.
"""
import posixpath
from pathlib import Path
from urllib.parse import unquote
import zipfile

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, NoIndexableText, ProcessedDocument
from syami.infrastructure.documents.containers import parse_xml, read_member
from syami.infrastructure.documents.limits import check_zip_archive
from syami.infrastructure.documents.markup import declared_html_charset, html_to_text
from syami.infrastructure.documents.text_decoding import decode_text

_CONTAINER = "{urn:oasis:names:tc:opendocument:xmlns:container}"
_OPF = "{http://www.idpf.org/2007/opf}"
_DC = "{http://purl.org/dc/elements/1.1/}"
_XMLENC = "{http://www.w3.org/2001/04/xmlenc#}"
_CHAPTER_TYPES = {"application/xhtml+xml", "text/html", "application/x-dtbook+xml"}


def _resolve(base: str, href: str) -> str:
    return posixpath.normpath(posixpath.join(base, unquote(href.split("#", 1)[0])))


def _encrypted_paths(archive: zipfile.ZipFile) -> set[str]:
    try:
        encryption = parse_xml(read_member(archive, "META-INF/encryption.xml"))
    except KeyError:
        return set()
    return {_resolve("", reference.get("URI", "")) for reference in encryption.iter(f"{_XMLENC}CipherReference")}


class EPUBProcessor(DocumentProcessor):
    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        if not path.exists():
            raise FileNotFoundError(f"File does not exist: {path}")
        check_zip_archive(str(path))
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if "META-INF/rights.xml" in names:
                raise NoIndexableText("encrypted")
            container = parse_xml(read_member(archive, "META-INF/container.xml"))
            rootfile = container.find(f".//{_CONTAINER}rootfile")
            if rootfile is None or not rootfile.get("full-path"):
                raise ValueError("EPUB container names no package document")
            package_path = rootfile.get("full-path", "")
            package = parse_xml(read_member(archive, package_path))
            base = posixpath.dirname(package_path)

            manifest = {item.get("id"): item for item in package.iter(f"{_OPF}item")}
            chapters = []
            for reference in package.iter(f"{_OPF}itemref"):
                item = manifest.get(reference.get("idref"))
                if item is None or item.get("media-type") not in _CHAPTER_TYPES:
                    continue
                chapters.append(_resolve(base, item.get("href", "")))
            if set(chapters) & _encrypted_paths(archive):
                raise NoIndexableText("encrypted")

            units: list[ContentUnit] = []
            title = " ".join(" ".join((element.text or "").split()) for element in package.iter(f"{_DC}title")).strip()
            authors = ", ".join(" ".join((element.text or "").split()) for element in package.iter(f"{_DC}creator"))
            heading = " — ".join(part for part in (title, authors) if part)
            if heading:
                units.append(ContentUnit(text=heading, unit_type="title", unit_index=0))
            index = 0
            for chapter in dict.fromkeys(chapters):
                if chapter not in names:
                    raise ValueError(f"EPUB chapter missing from the archive: {chapter}")
                data = read_member(archive, chapter)
                text = html_to_text(decode_text(data, declared=declared_html_charset(data)), with_title=False)
                for line in text.splitlines():
                    if line.strip():
                        index += 1
                        units.append(ContentUnit(text=line.strip(), unit_type="paragraph", unit_index=index))
        if not any(unit.unit_type == "paragraph" for unit in units):
            units = []  # a title alone is not the book's text
        return ProcessedDocument(document_id=document_id, source_path=str(path), document_type="epub",
                                 title=title or path.stem, units=units)
