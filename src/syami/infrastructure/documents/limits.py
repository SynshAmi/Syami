"""Extraction safety limits (D-051; provisional values, docs/results.md P-012).

A file over a limit is not extracted: it stays findable by name and metadata with a clear reason
(`NoIndexableText`). Values live only here.
"""
import os
import zipfile

from syami.domain.document import FORMAT_FAMILIES, NoIndexableText

MIB = 1024 * 1024

# Largest file, per extractor family, that is opened at all.
MAX_FILE_BYTES = {
    "pdf": 200 * MIB,
    "docx": 200 * MIB,
    "pptx": 500 * MIB,  # presentations carry large media; only the XML parts are read
    "text": 20 * MIB,
    "html": 20 * MIB,
    "rtf": 50 * MIB,  # embedded pictures are hex-encoded in the file
    "notebook": 50 * MIB,  # outputs (images) are stored inline; they are skipped
    "email": 50 * MIB,  # attachments are inside the file; only their names are read
    # S7b (D-058). Spreadsheets are also bounded by MAX_SPREADSHEET_CELLS; ZIP formats by the
    # archive limits below.
    "xlsx": 200 * MIB,
    "xls": 100 * MIB,  # read into memory whole by xlrd
    "csv": 20 * MIB,  # as text files: beyond ~3 MB of text the text limit applies anyway
    "odf": 200 * MIB,
    "epub": 200 * MIB,
    "image": 50 * MIB,  # decoded for OCR (M8)  # images and fonts are inside; only the text documents are read
}

# Cells visited in one spreadsheet, counting empty cells inside rows (S7b, D-058). Bounds the work
# on huge or sparse sheets (one cell far to the right makes every row that wide). Over the limit
# the whole file is `cell_limit`: nothing is indexed partially.
MAX_SPREADSHEET_CELLS = 2_000_000

# Largest XML part (or EPUB chapter) parsed whole in memory (S7b, D-058). Streamed parts are not
# bounded by this; the archive limits below apply to everything.
MAX_XML_PART_BYTES = 64 * MIB

# Office files are ZIP archives. Checked before parsing, from the archive's directory.
MAX_ZIP_MEMBERS = 10_000
MAX_UNCOMPRESSED_BYTES = 1024 * MIB  # all members together
MAX_COMPRESSION_RATIO = 200  # per member larger than 1 MiB uncompressed
_RATIO_CHECK_FLOOR = MIB

# Longest extracted text indexed for one file (about 2,500 chunks).
MAX_EXTRACTED_CHARS = 3_000_000

# Longest one file may take to extract when extraction runs isolated (P-012).
EXTRACTION_TIMEOUT_SECONDS = 120.0
# Its second and last try, once no other file waits. Shorter than a claim's lease (lifecycle.LEASE_SECONDS).
LAST_TRY_SECONDS = 15 * 60.0


def check_file_size(path: str, extension: str) -> int:
    """Raise NoIndexableText('too_large') if the file is over its family's limit."""
    size = os.stat(path).st_size  # FileNotFoundError / PermissionError: the source is unavailable
    if size > MAX_FILE_BYTES[FORMAT_FAMILIES[extension.lower()]]:
        raise NoIndexableText("too_large")
    return size


def check_zip_archive(path: str) -> None:
    """Refuse an Office file whose contents would unpack beyond the limits (a "zip bomb").

    The declared sizes bound what Python's zipfile will actually inflate, so checking them is
    enough. A damaged archive is left to the parser, which reports it as a failure.
    """
    try:
        with zipfile.ZipFile(path) as archive:
            members = archive.infolist()
    except zipfile.BadZipFile:
        return
    if len(members) > MAX_ZIP_MEMBERS:
        raise NoIndexableText("decompression_limit")
    total = 0
    for member in members:
        total += member.file_size
        if member.file_size > _RATIO_CHECK_FLOOR and member.file_size > MAX_COMPRESSION_RATIO * max(
                1, member.compress_size):
            raise NoIndexableText("decompression_limit")
    if total > MAX_UNCOMPRESSED_BYTES:
        raise NoIndexableText("decompression_limit")
