"""Token-aware chunking (S4 task 7).

The embedding model reads at most 256 tokens (word pieces), two of which are its own start and end
markers; anything longer is cut off before embedding. Every chunk is therefore measured with the
model's own tokenizer and kept within `max_tokens`.

Grouping per format (unchanged from earlier versions for the formats indexed before S7b):
- presentations (PowerPoint, OpenDocument): one chunk per slide; PDFs: one chunk per page;
- Word and OpenDocument text documents, EPUB chapters: consecutive paragraphs merged up to `target_tokens`;
- text, Markdown and the other line-based formats: consecutive lines merged up to `target_tokens`;
- spreadsheets (S7b): rows merged per sheet, each chunk repeating the sheet name and header row.
A rule added for a document type that had no stored chunks changes no existing chunk, so it needs
no CHUNKER_VERSION bump (D-058).

A unit too long for one chunk is split at sentence boundaries, then at word boundaries, and only
for pathological input (one enormous "word") at character boundaries. Each piece after the first
repeats up to `overlap_tokens` of whole sentences or words from the end of the previous piece, so a
short phrase near a split point appears whole in at least one chunk. A tiny last piece is merged
into the one before it when they fit together.

Changing any rule here changes stored chunks: bump CHUNKER_VERSION (files are reprocessed in place, D-050).
"""
from collections.abc import Callable
from dataclasses import dataclass
import re
from typing import Any

from syami.domain.document import DocumentChunk, ProcessedDocument, says_something

CHUNKER_VERSION = 2  # 1: character-based (before S4); 2: token-aware
MAX_CHUNK_TOKENS = 254  # all-MiniLM-L6-v2 reads 256 tokens including its two special markers (P-006)

_PER_UNIT = {"pptx": "slide_index", "pdf": "page_index", "odp": "slide_index", "image": "image_index"}
_MERGED = {"docx": ("paragraph_index", "paragraph_group", "\n\n"), "text": ("line_index", "section", "\n"),
           "odt": ("paragraph_index", "paragraph_group", "\n\n"), "epub": ("paragraph_index", "paragraph_group", "\n")}
SPREADSHEET = "spreadsheet"
# A sheet's context (its name and first row) is repeated in each of its chunks only while it takes
# at most this share of the target size; a very wide header row is not repeated.
_CONTEXT_SHARE = 0.4
_SENTENCE = re.compile(r"\S.*?(?:[.?!]+(?=\s)|$)")


@dataclass(frozen=True)
class _Span:
    start: int
    end: int
    tokens: int


class DocumentChunker:

    def __init__(
        self,
        count_tokens: Callable[[str], int],
        max_tokens: int = MAX_CHUNK_TOKENS,
        target_tokens: int = 200,
        overlap_tokens: int = 40,
        min_tokens: int = 32,
    ):
        if not 0 < min_tokens <= target_tokens <= max_tokens or not 0 <= overlap_tokens < target_tokens:
            raise ValueError("chunk sizes must satisfy 0 < min <= target <= max and 0 <= overlap < target")
        self._count = count_tokens
        self._max = max_tokens
        self._target = target_tokens
        self._overlap = overlap_tokens
        self._min = min_tokens

    def chunk(self, document: ProcessedDocument) -> list[DocumentChunk]:
        doc_type = document.document_type.lower()
        if doc_type == SPREADSHEET:
            pieces = self._sheets(document)
        elif doc_type in _PER_UNIT:
            pieces = self._per_unit(document, _PER_UNIT[doc_type])
        else:
            pieces = self._merged(document, *_MERGED.get(doc_type, _MERGED["text"]))
        return [
            DocumentChunk(document_id=document.document_id, chunk_index=index, text=text, source_metadata=metadata)
            for index, (text, metadata) in enumerate((p for p in pieces if says_something(p[0])), start=1)
        ]

    # --- grouping per format --------------------------------------------------------------------

    def _per_unit(self, document: ProcessedDocument, locator: str) -> list[tuple[str, dict[str, Any]]]:
        results = []
        for unit in document.units:
            metadata = {"unit_type": unit.unit_type, locator: unit.unit_index}
            results.extend((piece, metadata) for piece in self.split(unit.text))
        return results

    def _merged(self, document: ProcessedDocument, locator: str, group_type: str,
                joiner: str) -> list[tuple[str, dict[str, Any]]]:
        results: list[tuple[str, dict[str, Any]]] = []
        group: list[str] = []
        group_tokens = 0
        group_start = None

        def flush() -> None:
            nonlocal group, group_tokens, group_start
            if group:
                results.append((joiner.join(group), {"unit_type": group_type, locator: group_start}))
            group, group_tokens, group_start = [], 0, None

        for unit in document.units:
            text = unit.text.strip()
            if not text:
                continue
            tokens = self._count(text)
            if tokens > self._target:
                flush()
                metadata = {"unit_type": unit.unit_type, locator: unit.unit_index}
                results.extend((piece, metadata) for piece in self.split(text))
                continue
            if group and group_tokens + tokens > self._target:
                flush()
            if group_start is None:
                group_start = unit.unit_index
            group.append(text)
            group_tokens += tokens
        flush()
        # Tokens are counted per unit; a joined group is re-checked and split if the sum misled.
        checked = []
        for text, metadata in results:
            checked.extend((piece, metadata) for piece in self.split(text))
        return checked

    def _sheets(self, document: ProcessedDocument) -> list[tuple[str, dict[str, Any]]]:
        """Spreadsheets (S7b, D-058). Units are `sheet` markers and `row`s (spreadsheets.py).

        Rows of one sheet are merged up to `target_tokens`; a chunk never spans two sheets. Every
        chunk starts with the sheet's context: its name and its first row (usually the column
        headers), so a chunk from the middle of a long table still says what its numbers are. The
        first chunk of a sheet already starts with that row. A row too long for one chunk is split
        like any long text, each piece after the sheet name.
        Locator: the sheet's position (`sheet_index`) and the chunk's first row (`row_index`).
        """
        results: list[tuple[str, dict[str, Any]]] = []
        sheet_index, name_lines, header_lines, header_index = 0, [], [], None
        name_tokens = header_tokens = 0
        group: list[str] = []
        group_tokens, group_start = 0, None

        def context(starts_with_header: bool) -> list[str]:
            return name_lines + ([] if starts_with_header else header_lines)

        def flush() -> None:
            nonlocal group, group_tokens, group_start
            if group:
                lines = context(group_start == header_index) + group
                results.append(("\n".join(lines), {"unit_type": "rows", "sheet_index": sheet_index,
                                                    "row_index": group_start}))
            group, group_tokens, group_start = [], 0, None

        for unit in document.units:
            text = unit.text.strip()
            if unit.unit_type == "sheet":
                flush()
                sheet_index, name_lines, header_lines, header_index = unit.unit_index, [text] if text else [], [], None
                name_tokens, header_tokens = self._count(text) if text else 0, 0
                continue
            if not text:
                continue
            tokens = self._count(text)
            if header_index is None:
                header_index = unit.unit_index
                if name_tokens + tokens <= self._target * _CONTEXT_SHARE:
                    header_lines, header_tokens = [text], tokens
            context_tokens = name_tokens + header_tokens
            if tokens > self._target - context_tokens:
                flush()
                metadata = {"unit_type": "rows", "sheet_index": sheet_index, "row_index": unit.unit_index}
                results.extend(("\n".join(name_lines + [piece]), metadata) for piece in self.split(text))
                continue
            if group and context_tokens + group_tokens + tokens > self._target:
                flush()
            if group_start is None:
                group_start = unit.unit_index
            group.append(text)
            group_tokens += tokens
        flush()
        # Tokens are counted per line; a joined chunk is re-checked and split if the sum misled.
        checked = []
        for text, metadata in results:
            checked.extend((piece, metadata) for piece in self.split(text))
        return checked

    # --- splitting one text ---------------------------------------------------------------------

    def split(self, text: str) -> list[str]:
        """Pieces of `text`, each within `max_tokens`, overlapping by whole sentences or words."""
        text = text.strip()
        if not text:
            return []
        if self._count(text) <= self._max:
            return [text]
        spans = self._segments(text)
        ranges = self._pack(spans)
        pieces = [text[spans[a].start:spans[b - 1].end] for a, b in ranges]
        if len(ranges) > 1 and self._count(pieces[-1]) < self._min:
            a, _ = ranges[-2]
            combined = text[spans[a].start:spans[ranges[-1][1] - 1].end]
            if self._count(combined) <= self._max:
                pieces[-2:] = [combined]
        return [p for piece in pieces for p in self._guard(piece)]

    def _segments(self, text: str) -> list[_Span]:
        """Sentence spans, each within max_tokens (long sentences become word or character spans)."""
        spans: list[_Span] = []
        for line in re.finditer(r"[^\n]+", text):
            for sentence in _SENTENCE.finditer(line.group(0)):
                start, end = line.start() + sentence.start(), line.start() + sentence.end()
                spans.extend(self._fit(text, start, end, words=True))
        return spans

    def _fit(self, text: str, start: int, end: int, words: bool) -> list[_Span]:
        tokens = self._count(text[start:end])
        if tokens <= self._max:
            return [_Span(start, end, tokens)]
        if words and len(re.findall(r"\S+", text[start:end])) > 1:
            result = []
            for word in re.finditer(r"\S+", text[start:end]):
                result.extend(self._fit(text, start + word.start(), start + word.end(), words=False))
            return result
        # One enormous word: split by characters into pieces that fit.
        result, cursor = [], start
        while cursor < end:
            size = max(1, (end - cursor) * self._max // max(1, self._count(text[cursor:end])))
            while size > 1 and self._count(text[cursor:cursor + size]) > self._max:
                size = size * 3 // 4
            piece_end = min(end, cursor + size)
            result.append(_Span(cursor, piece_end, self._count(text[cursor:piece_end])))
            cursor = piece_end
        return result

    def _pack(self, spans: list[_Span]) -> list[tuple[int, int]]:
        """Greedy ranges of spans up to target_tokens; each range after the first starts with an overlap."""
        ranges: list[tuple[int, int]] = []
        start, first_new = 0, 0
        while first_new < len(spans):
            end, total = start, 0
            while end < len(spans) and (end <= first_new or total + spans[end].tokens <= self._target):
                if total + spans[end].tokens > self._max:
                    break
                total += spans[end].tokens
                end += 1
            end = max(end, first_new + 1)  # always progress
            ranges.append((start, end))
            if end >= len(spans):
                break
            overlap_start, overlap = end, 0
            while overlap_start - 1 > start and overlap + spans[overlap_start - 1].tokens <= self._overlap:
                overlap_start -= 1
                overlap += spans[overlap_start].tokens
            if overlap + spans[end].tokens > self._max:
                overlap_start = end
            start, first_new = overlap_start, end
        return ranges

    def _guard(self, piece: str) -> list[str]:
        """Safety net: token counts of joined spans are sums, which a tokenizer may not honour exactly."""
        if self._count(piece) <= self._max:
            return [piece]
        words = piece.split()
        if len(words) < 2:
            middle = max(1, len(piece) // 2)
            return self._guard(piece[:middle]) + self._guard(piece[middle:])
        middle = len(words) // 2
        return self._guard(" ".join(words[:middle])) + self._guard(" ".join(words[middle:]))
