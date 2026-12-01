"""Tier 1 formats beyond plain text (D-051): HTML, RTF, Jupyter notebooks and saved emails.

Each produces one unit per line of its readable text, so the chunker treats them like text files.
"""
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
import json
from pathlib import Path

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import ContentUnit, NoIndexableText, ProcessedDocument
from syami.infrastructure.documents.markup import declared_html_charset, html_to_text, rtf_to_text
from syami.infrastructure.documents.text_decoding import decode_text
from syami.infrastructure.documents.text_processor import line_units, read_bytes


def _document(document_id: int, path: Path, document_type: str, units: list[ContentUnit]) -> ProcessedDocument:
    return ProcessedDocument(document_id=document_id, source_path=str(path), document_type=document_type,
                             title=path.stem, units=units)


class HTMLProcessor(DocumentProcessor):
    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        data = read_bytes(path)
        text = html_to_text(decode_text(data, declared=declared_html_charset(data)))
        return _document(document_id, path, "html", line_units(text))


class RTFProcessor(DocumentProcessor):
    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        data = read_bytes(path)
        if not data.lstrip().startswith(b"{\\rtf"):
            raise NoIndexableText("undecodable")
        return _document(document_id, path, "rtf", line_units(rtf_to_text(data.decode("latin-1"))))


class NotebookProcessor(DocumentProcessor):
    """Markdown and code cells of a Jupyter notebook, one unit per cell. Outputs are skipped: they
    are generated, often large (images, tables) and repeat what the code says."""

    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        try:
            notebook = json.loads(decode_text(read_bytes(path)))
        except json.JSONDecodeError:
            raise NoIndexableText("undecodable") from None
        if not isinstance(notebook, dict):
            raise NoIndexableText("undecodable")
        cells = notebook.get("cells")
        if cells is None:  # nbformat 3 kept cells inside worksheets
            cells = [cell for sheet in notebook.get("worksheets", []) for cell in sheet.get("cells", [])]
        units = []
        for index, cell in enumerate(cells or [], start=1):
            if not isinstance(cell, dict) or cell.get("cell_type") not in ("markdown", "code", "raw"):
                continue
            source = cell.get("source", cell.get("input", ""))
            text = "".join(source) if isinstance(source, list) else str(source)
            if text.strip():
                units.append(ContentUnit(text=text.strip(), unit_type=f"{cell['cell_type']}_cell", unit_index=index))
        return _document(document_id, path, "notebook", units)


class EmailProcessor(DocumentProcessor):
    """A saved email (.eml): subject, sender, recipients and date, then the body text. An HTML-only
    body is converted to text. Attachments contribute their names only, never their content."""

    def process(self, document_id: int, source_path: str) -> ProcessedDocument:
        path = Path(source_path)
        message = BytesParser(policy=policy.default).parsebytes(read_bytes(path))
        assert isinstance(message, EmailMessage)
        lines = []
        for header in ("Subject", "From", "To", "Cc", "Date"):
            value = message.get(header)
            if value:
                lines.append(f"{header}: {value}")
        lines.extend(_body_lines(message))
        attachments = [part.get_filename() for part in message.iter_attachments() if part.get_filename()]
        if attachments:
            lines.append("Attachments: " + ", ".join(str(name) for name in attachments))
        return _document(document_id, path, "email", line_units("\n".join(lines)))


def _body_lines(message: EmailMessage) -> list[str]:
    body = message.get_body(preferencelist=("plain", "html"))
    if body is None:
        return []
    try:
        content = body.get_content()
    except (LookupError, UnicodeError):  # an unknown or wrong declared charset
        payload = body.get_payload(decode=True)
        content = decode_text(payload) if isinstance(payload, bytes) else ""
    if not isinstance(content, str):
        return []
    if body.get_content_subtype() == "html":
        content = html_to_text(content)
    return content.splitlines()
