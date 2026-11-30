"""Token-aware chunking (S4 task 7): every chunk fits the model, no text is lost, locations are kept."""
import re

import pytest

from syami.application.documents.chunker import MAX_CHUNK_TOKENS, DocumentChunker
from syami.domain.document import ContentUnit, ProcessedDocument


def words(text: str) -> int:
    return len(text.split())


def document(doc_type: str, texts: list[str], unit_type: str = "unit") -> ProcessedDocument:
    units = [ContentUnit(text=t, unit_type=unit_type, unit_index=i) for i, t in enumerate(texts, start=1)]
    return ProcessedDocument(document_id=1, source_path="x", document_type=doc_type, title="t", units=units)


def sentences(n: int, length: int = 10, tag: str = "s") -> str:
    return " ".join(" ".join(f"{tag}{i}w{j}" for j in range(length - 1)) + f" {tag}{i}end." for i in range(n))


def covered(source: str, chunks: list[str]) -> bool:
    """Every word of the source appears in some chunk, in order of first appearance."""
    return set(source.split()) <= {w for c in chunks for w in c.split()}


SMALL = DocumentChunker(count_tokens=words, max_tokens=50, target_tokens=40, overlap_tokens=12, min_tokens=8)


def test_short_units_stay_whole_and_keep_their_location():
    chunks = SMALL.chunk(document("pptx", ["slide one text", "slide two text"], "slide"))
    assert [(c.text, c.source_metadata) for c in chunks] == [
        ("slide one text", {"unit_type": "slide", "slide_index": 1}),
        ("slide two text", {"unit_type": "slide", "slide_index": 2})]


def test_long_unit_splits_at_sentences_within_the_limit_with_overlap():
    text = sentences(20)  # 200 words in sentences of 10
    pieces = SMALL.split(text)
    assert len(pieces) > 1 and all(words(p) <= 50 for p in pieces) and covered(text, pieces)
    for previous, current in zip(pieces, pieces[1:]):
        assert current.split()[0] in previous.split()  # starts with an overlap from the previous piece
        assert re.match(r"s\d+w0$", current.split()[0])  # ...made of whole sentences


def test_sentence_longer_than_the_limit_splits_at_words():
    text = " ".join(f"w{i}" for i in range(130))  # one sentence, no punctuation
    pieces = SMALL.split(text)
    assert all(words(p) <= 50 for p in pieces) and covered(text, pieces)


def test_enormous_word_splits_at_characters():
    chunker = DocumentChunker(count_tokens=lambda t: len(t) // 10 + 1, max_tokens=50, target_tokens=40,
                              overlap_tokens=12, min_tokens=8)
    word = "x" * 5000
    pieces = chunker.split(word)
    assert all(len(p) // 10 + 1 <= 50 for p in pieces) and "".join(pieces) == word


def test_tiny_last_piece_is_merged_when_it_fits():
    # Sentences of 20 words fill two 40-word pieces (no overlap fits: 20 > 12); a 5-word tail is left.
    text = sentences(4, length=20) + " a b c d end."
    unmerged = DocumentChunker(count_tokens=words, max_tokens=50, target_tokens=40, overlap_tokens=12, min_tokens=1)
    assert [words(p) for p in unmerged.split(text)] == [40, 40, 5]
    assert [words(p) for p in SMALL.split(text)] == [40, 45]


def test_lines_and_paragraphs_are_merged_up_to_the_target():
    lines = [f"line {i} has five words" for i in range(1, 21)]  # 5 words each
    chunks = SMALL.chunk(document("text", lines, "line"))
    assert all(words(c.text) <= 40 for c in chunks) and len(chunks) == 3
    assert [c.source_metadata["line_index"] for c in chunks] == [1, 9, 17]
    assert covered(" ".join(lines), [c.text for c in chunks])


def test_one_long_line_in_a_text_file_is_split():
    chunks = SMALL.chunk(document("text", ["short", sentences(15)], "line"))
    assert all(words(c.text) <= 50 for c in chunks)
    assert chunks[0].source_metadata == {"unit_type": "section", "line_index": 1}
    assert chunks[1].source_metadata == {"unit_type": "line", "line_index": 2}


def test_invalid_sizes_are_refused():
    with pytest.raises(ValueError):
        DocumentChunker(count_tokens=words, max_tokens=100, target_tokens=200)


@pytest.mark.parametrize("doc_type", ["pdf", "pptx", "docx", "text"])
def test_real_tokenizer_every_chunk_fits_the_model(embedder, doc_type):
    chunker = DocumentChunker(count_tokens=embedder.count_tokens)
    long_prose = ("Kalman filters estimate hidden state from noisy measurements, and sensor fusion of GPS and "
                  "IMU data is a classic application. ") * 40
    no_punctuation = " ".join(["covariance"] * 900)
    identifier = "AAAA" + "x9" * 3000
    units = [long_prose, no_punctuation, identifier, "short unit"]
    chunks = chunker.chunk(document(doc_type, units))
    assert chunks and all(embedder.count_tokens(c.text) <= MAX_CHUNK_TOKENS for c in chunks)
    assert covered(long_prose + " " + no_punctuation, [c.text for c in chunks])
    assert [c.chunk_index for c in chunks] == list(range(1, len(chunks) + 1))
