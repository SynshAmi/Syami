"""Spreadsheet chunking (S7b, D-058): rows merged per sheet, every chunk repeating the sheet's name
and header row, never spanning two sheets; the other formats' chunks are unchanged."""
from syami.application.documents.chunker import CHUNKER_VERSION, DocumentChunker
from syami.domain.document import ContentUnit, ProcessedDocument


def count(text: str) -> int:
    return len(text.split())


def sheet_document(*sheets: tuple[str | None, list[str]], document_type: str = "spreadsheet") -> ProcessedDocument:
    units = []
    for number, (name, rows) in enumerate(sheets, start=1):
        if name is not None:
            units.append(ContentUnit(text=name, unit_type="sheet", unit_index=number))
        units.extend(ContentUnit(text=row, unit_type="row", unit_index=i) for i, row in enumerate(rows, start=1))
    return ProcessedDocument(document_id=1, source_path="x", document_type=document_type, title="t", units=units)


def chunker(target: int = 20) -> DocumentChunker:
    return DocumentChunker(count_tokens=count, max_tokens=30, target_tokens=target, overlap_tokens=2, min_tokens=1)


def test_every_chunk_of_a_sheet_repeats_its_name_and_header_row():
    rows = ["Month | Rent | Food"] + [f"m{i} | {i} | {i * 2}" for i in range(1, 9)]
    chunks = chunker().chunk(sheet_document(("Budget", rows)))
    assert len(chunks) > 2
    first, *rest = chunks
    assert first.text.splitlines()[:2] == ["Budget", "Month | Rent | Food"]
    assert first.text.count("Month | Rent | Food") == 1  # the header is not repeated in its own chunk
    for chunk in rest:
        assert chunk.text.splitlines()[:2] == ["Budget", "Month | Rent | Food"]
    assert [c.source_metadata for c in chunks][:2] == [
        {"unit_type": "rows", "sheet_index": 1, "row_index": 1},
        {"unit_type": "rows", "sheet_index": 1, "row_index": int(rest[0].text.splitlines()[2].split()[0][1:]) + 1}]
    assert all(count(c.text) <= 30 for c in chunks)
    body = [line for c in chunks for line in c.text.splitlines()[2 if c is not first else 1:]]
    assert body == rows  # every row exactly once, in order


def test_a_chunk_never_spans_two_sheets():
    # Both sheets would fit in one chunk; they are kept apart.
    chunks = chunker(target=30).chunk(sheet_document(("One", ["a | b", "1 | 2"]), ("Two", ["c | d", "3 | 4"])))
    assert [c.text for c in chunks] == ["One\na | b\n1 | 2", "Two\nc | d\n3 | 4"]
    assert [c.source_metadata["sheet_index"] for c in chunks] == [1, 2]


def test_a_wide_header_is_not_repeated_and_a_long_row_is_split_after_the_sheet_name():
    wide = " | ".join(f"col{i}" for i in range(12))  # 23 tokens: over 40 % of the target
    long_row = " ".join(f"w{i}" for i in range(50))
    chunks = chunker().chunk(sheet_document(("S", [wide, "x | y", long_row])))
    assert not any(c.text.startswith("S\n" + wide) for c in chunks[1:])
    long_pieces = [c for c in chunks if c.source_metadata["row_index"] == 3]
    assert len(long_pieces) > 1 and all(c.text.startswith("S\n") for c in long_pieces)
    assert all(count(c.text) <= 30 for c in chunks)


def test_delimited_text_has_no_sheet_name_but_repeats_its_header():
    rows = ["id | name"] + [f"{i} | n{i}" for i in range(20)]
    chunks = chunker().chunk(sheet_document((None, rows)))
    assert chunks[0].text.startswith("id | name\n0 | n0")
    assert all(c.text.startswith("id | name\n") for c in chunks)
    assert {c.source_metadata["sheet_index"] for c in chunks} == {0}


def test_a_workbook_with_only_sheet_names_has_no_chunks():
    document = ProcessedDocument(document_id=1, source_path="x", document_type="spreadsheet", title="t",
                                 units=[])
    assert chunker().chunk(document) == []


def test_existing_formats_chunk_as_before_and_the_chunker_version_is_unchanged():
    assert CHUNKER_VERSION == 2  # rules were added for new document types only
    lines = [f"line {i} with words" for i in range(10)]
    text = ProcessedDocument(document_id=1, source_path="x", document_type="text", title="t",
                             units=[ContentUnit(text=t, unit_type="line", unit_index=i) for i, t in enumerate(lines, 1)])
    chunks = chunker().chunk(text)
    assert [c.source_metadata for c in chunks] == [{"unit_type": "section", "line_index": 1},
                                                   {"unit_type": "section", "line_index": 6}]
    assert "\n".join(c.text for c in chunks) == "\n".join(lines)
    slides = ProcessedDocument(document_id=1, source_path="x", document_type="odp", title="t",
                               units=[ContentUnit(text="slide one", unit_type="slide", unit_index=1),
                                      ContentUnit(text="its notes", unit_type="notes", unit_index=1)])
    assert [(c.text, c.source_metadata) for c in chunker().chunk(slides)] == [
        ("slide one", {"unit_type": "slide", "slide_index": 1}), ("its notes", {"unit_type": "notes", "slide_index": 1})]
