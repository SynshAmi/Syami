"""Container checks shared by the ZIP- and OLE-based formats (D-051, D-058).

- Office Open XML files (`.docx`, `.xlsx`, `.pptx` and their variants) are ZIP archives. A
  password-protected one is instead an OLE2 compound file holding an `EncryptedPackage` stream:
  it is reported as `encrypted`, never parsed.
- OpenDocument and EPUB files are ZIP archives; every archive passes `check_zip_archive` (member
  count, unpacked size, compression ratio) before anything is inflated.
- XML from inside a file is parsed with defusedxml: entity declarations and external references
  are refused, so an "entity expansion" file cannot exhaust memory.
"""
from pathlib import Path
import zipfile

from defusedxml import ElementTree as SafeElementTree

from syami.domain.document import NoIndexableText
from syami.infrastructure.documents import limits
from syami.infrastructure.documents.limits import check_zip_archive

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06")
_ENCRYPTED_PACKAGE = "EncryptedPackage".encode("utf-16-le")
_SCAN_BLOCK = 1024 * 1024


def leading_bytes(path: str | Path, size: int = 8) -> bytes:
    with open(path, "rb") as handle:
        return handle.read(size)


def is_ole(path: str | Path) -> bool:
    return leading_bytes(path) == OLE_MAGIC


def is_zip(path: str | Path) -> bool:
    return leading_bytes(path, 4) in ZIP_MAGICS


def ole_holds_encrypted_package(path: str | Path) -> bool:
    """Whether an OLE2 file names an `EncryptedPackage` stream (directory entries are UTF-16)."""
    tail = b""
    with open(path, "rb") as handle:
        while block := handle.read(_SCAN_BLOCK):
            if _ENCRYPTED_PACKAGE in tail + block:
                return True
            tail = block[-len(_ENCRYPTED_PACKAGE):]
    return False


def check_ooxml(path: str | Path) -> None:
    """Before an Office Open XML file is parsed: `encrypted` for a password-protected file, then the
    archive limits. Anything else that is not a ZIP is left to the parser, which reports a failure."""
    if is_ole(path) and ole_holds_encrypted_package(path):
        raise NoIndexableText("encrypted")
    check_zip_archive(str(path))


def read_member(archive: zipfile.ZipFile, name: str, limit: int | None = None) -> bytes:
    """One archive member, refused (`decompression_limit`) if it unpacks beyond `limit` (default
    MAX_XML_PART_BYTES). Members read whole are parsed in memory, so they get a tighter bound than
    the archive as a whole."""
    limit = limits.MAX_XML_PART_BYTES if limit is None else limit
    info = archive.getinfo(name)
    if info.file_size > limit:
        raise NoIndexableText("decompression_limit")
    with archive.open(info) as member:
        data = member.read(limit + 1)
    if len(data) > limit:  # a member whose declared size understates its content
        raise NoIndexableText("decompression_limit")
    return data


def parse_xml(data: bytes):
    """An element tree from untrusted XML: entity declarations and external references are refused."""
    return SafeElementTree.fromstring(data, forbid_dtd=False, forbid_entities=True, forbid_external=True)


def iterparse_xml(source, events=("start", "end")):
    """Streaming parse of untrusted XML, with the same protections as `parse_xml`."""
    return SafeElementTree.iterparse(source, events=events, forbid_dtd=False, forbid_entities=True,
                                     forbid_external=True)
