from pathlib import Path

from syami.application.documents.processor import DocumentProcessor
from syami.domain.document import FORMAT_FAMILIES, ContentUnit, NoIndexableText, ProcessedDocument
from syami.infrastructure.documents.text_decoding import decode_text


def line_units(text: str, unit_type: str = "line") -> list[ContentUnit]:
    """One unit per non-empty line, numbered by line (the chunker merges consecutive lines)."""
    return [
        ContentUnit(text=line.strip(), unit_type=unit_type, unit_index=index)
        for index, line in enumerate(text.splitlines(), start=1)
        if line.strip()
    ]


PACKED = frozenset({".js", ".mjs", ".cjs", ".css"})


def is_packed(text: str) -> bool:
    """Code packed by a build tool: nearly all of it in very long lines. Reading it costs minutes and helps no search."""
    if len(text) < 50_000:
        return False
    return sum(len(line) for line in text.splitlines() if len(line) > 500) > 0.8 * len(text)


def read_bytes(path: Path) -> bytes:
    if not path.exists():
        raise FileNotFoundError(f"File does not exist: {path}")
    return path.read_bytes()


class TextProcessor(DocumentProcessor):
    """Plain text: notes, documentation, source code and configuration (D-051), in any common
    encoding (`decode_text`)."""

    def process(
        self,
        document_id: int,
        source_path: str,
    ) -> ProcessedDocument:

        path = Path(source_path)
        if FORMAT_FAMILIES.get(path.suffix.lower()) != "text":
            raise ValueError(f"Expected a text file: {path}")

        text = decode_text(read_bytes(path))
        if path.suffix.lower() in PACKED and is_packed(text):
            raise NoIndexableText("machine_made")
        return ProcessedDocument(
            document_id=document_id,
            source_path=str(path),
            document_type="text",
            title=path.stem,
            units=line_units(text),
        )
