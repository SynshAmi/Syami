"""LanceDB store contracts for S4 milestone 1 (D-016, D-028, D-048, D-049; invariants 3, 4, 5, 10).

- explicit schemas; no folder paths on chunk rows;
- new rows are written before old ones are retired;
- filters are whitelisted, typed and escaped, and always prefilter;
- retrieval channels (lexical and vector, chunks and filenames) with the real embedding model.
"""
import pyarrow as pa
import pytest

from syami.infrastructure.vector.errors import ChannelUnavailable, VectorSchemaMismatch
from syami.infrastructure.vector.filters import Condition, FilterError, MatchesNothing, render
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore
from syami.infrastructure.vector.schema import CHUNKS_SCHEMA, FILENAMES_SCHEMA, FTS_CONFIG, filename_text
from tests.vector_records import chunk_record, filename_record, random_vector

JAVA = ["What is IOC in Spring? Inversion of Control is a core principle in Spring framework.",
        "What is dependency injection? Dependency injection is a pattern implementing IOC.",
        "What is the difference between JDK, JRE and JVM in the Java virtual machine ecosystem?"]
PYTHON = ["NumPy arrays and Pandas data frames make tabular data manipulation easy.",
          "Python list comprehensions build lists from iterables."]


@pytest.fixture
def store(tmp_path):
    return LanceDBVectorStore(db_path=tmp_path / "lancedb", auto_optimize_threshold=0)


@pytest.fixture
def seeded(store, embedder):
    def write(document_id, filename, texts, extension, created_at):
        store.replace_document(
            document_id,
            filename_record(document_id, filename, embedder.embed_text(filename_text(filename)),
                            extension=extension, created_at=created_at),
            [chunk_record(document_id, i, text, embedder.embed_text(text), extension=extension, created_at=created_at)
             for i, text in enumerate(texts)],
        )
    write(1, "Java_top_50_interview_questions.pdf", JAVA, ".pdf", 100.0)
    write(2, "Python data handbook.docx", PYTHON, ".docx", 200.0)
    return store


# --- schema --------------------------------------------------------------------------------

def test_tables_have_the_explicit_schemas_and_fts_configuration(seeded):
    chunks, documents = seeded._get_table("chunks"), seeded._get_table("documents")
    assert chunks.schema == CHUNKS_SCHEMA and documents.schema == FILENAMES_SCHEMA
    details = seeded._fts_details(chunks, "text")
    assert all(details[key] == value for key, value in FTS_CONFIG.items())
    assert not {"source_path", "folder", "path", "title"} & set(CHUNKS_SCHEMA.names)  # D-016


def test_unknown_columns_are_refused(store):
    record = chunk_record(1, 0, "text")
    with pytest.raises(ValueError, match="source_path"):
        store.replace_document(1, None, [{**record, "source_path": "c:/folder/file.txt"}])


def test_a_table_with_an_older_layout_is_never_written_or_recreated(tmp_path):
    import lancedb

    path = tmp_path / "lancedb"
    lancedb.connect(str(path)).create_table("chunks", data=pa.table({"document_id": [1], "title": ["old"]}))
    store = LanceDBVectorStore(db_path=path)
    with pytest.raises(VectorSchemaMismatch):
        store.replace_document(1, None, [chunk_record(1, 0, "new")])
    with pytest.raises(ChannelUnavailable):
        store.search_chunks_lexical("old")
    assert lancedb.connect(str(path)).open_table("chunks").to_arrow().column("title").to_pylist() == ["old"]


# --- write path ------------------------------------------------------------------------------

def _rows(store, document_id):
    return store._get_table("chunks").search().where(f"document_id = {document_id}").limit(None).to_list()


def test_replacement_retires_only_older_versions(store):
    store.replace_document(1, filename_record(1, "a.txt"), [chunk_record(1, i, f"old {i}") for i in range(3)])
    store.replace_document(1, filename_record(1, "a.txt"), [chunk_record(1, 0, "new", content_hash="h2")])
    rows = _rows(store, 1)
    assert [(r["text"], r["content_hash"]) for r in rows] == [("new", "h2")]
    assert len(store._get_table("documents").to_arrow()) == 1


def test_a_failure_after_writing_the_new_rows_keeps_both_versions_never_neither(store, monkeypatch):
    store.replace_document(1, None, [chunk_record(1, 0, "old")])
    table = store._get_table("chunks")
    monkeypatch.setattr(type(table), "delete", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("crash")))
    with pytest.raises(Exception):
        store.replace_document(1, None, [chunk_record(1, 0, "new", content_hash="h2")])
    monkeypatch.undo()
    assert sorted(r["text"] for r in _rows(store, 1)) == ["new", "old"]  # the content-hash check picks (D-017)


def test_records_must_belong_to_the_document_being_replaced(store):
    with pytest.raises(ValueError):
        store.replace_document(1, None, [chunk_record(2, 0, "other document")])


def test_metadata_update_changes_copied_columns_only(seeded):
    seeded.update_document_metadata(1, {"extension": ".md", "modified_at": 5.0})
    assert {r["extension"] for r in _rows(seeded, 1)} == {".md"}
    assert seeded.filename_texts(1) == ["Java top 50 interview questions pdf"]
    for refused in ({"source_path": "c:/x"}, {"filename_text": "renamed"}):  # a name changes only with its vector
        with pytest.raises(ValueError):
            seeded.update_document_metadata(1, refused)


def test_filename_text_and_vector_are_replaced_together(seeded):
    vector = random_vector()
    [live_chunks] = seeded.version_summary()[1]["chunks"]
    version = seeded.write_filename(1, filename_record(1, "renamed java.md", vector, extension=".md"))
    assert sorted(seeded.filename_texts(1)) == ["Java top 50 interview questions pdf", "renamed java md"]
    seeded.retire(1, live_chunks, version)
    assert seeded.filename_texts(1) == ["renamed java md"]
    [row] = seeded.search_filenames_vector(vector, limit=1)
    assert row["document_id"] == 1 and row["filename_text"] == "renamed java md"


def test_delete_removes_both_tables(seeded):
    seeded.delete_document(1)
    assert seeded.list_document_ids() == {2}


# --- filters -------------------------------------------------------------------------------

def test_filter_builder_whitelists_types_and_escapes():
    assert render([Condition("extension", "eq", "o'brien.md")]) == "extension = 'o''brien.md'"
    assert render([Condition("document_id", "in", [3, 1, 3]), Condition("created_at", "ge", 10)]) == \
        "document_id IN (3, 1) AND created_at >= 10.0"
    assert render([]) is None
    for bad in (Condition("source_path", "eq", "x"), Condition("size", "eq", "1; DROP"),
                Condition("size", "like", 1), Condition("created_at", "ge", float("nan")),
                Condition("size", "eq", True), Condition("document_id", "in", "123")):
        with pytest.raises(FilterError):
            render([bad])
    with pytest.raises(MatchesNothing):
        render([Condition("document_id", "in", [])])


def test_prefilter_contract_post_filtering_would_lose_matching_rows(store):
    """The 50 nearest rows are all .pdf; post-filtering to .md would return nothing (D-028 item 4)."""
    near, far = [1.0] + [0.0] * 383, [0.0, 1.0] + [0.0] * 382
    store.replace_document(1, None, [chunk_record(1, i, "pdf", near, extension=".pdf") for i in range(50)])
    store.replace_document(2, None, [chunk_record(2, i, "md", far, extension=".md") for i in range(5)])
    post = store._get_table("chunks").search(near).where("extension = '.md'", prefilter=False).limit(5).to_list()
    assert post == []
    hits = store.search_chunks_vector(near, limit=5, conditions=[Condition("extension", "eq", ".md")])
    assert len(hits) == 5 and {h["extension"] for h in hits} == {".md"}


def test_empty_id_set_returns_nothing_without_searching(seeded):
    assert seeded.search_chunks_lexical("IOC", conditions=[Condition("document_id", "in", [])]) == []


# --- retrieval channels ------------------------------------------------------------------------

def test_chunk_lexical_and_vector_channels(seeded, embedder):
    [first, *_] = seeded.search_chunks_lexical("dependency injection", limit=5)
    assert first["document_id"] == 1 and "vector" not in first
    hits = seeded.search_chunks_vector(embedder.embed_query("NumPy and Pandas tabular data"), limit=3)
    assert hits[0]["document_id"] == 2


def test_filename_channels(seeded, embedder):
    assert seeded.search_filenames_lexical("handbook")[0]["document_id"] == 2
    assert seeded.search_filenames_lexical("interview questions")[0]["document_id"] == 1
    hits = seeded.search_filenames_vector(embedder.embed_query("java interview"), limit=1)
    assert hits[0]["document_id"] == 1 and "filename_vector" not in hits[0]


def test_filtered_channels(seeded, embedder):
    pdf_only = [Condition("extension", "eq", ".pdf")]
    assert seeded.search_filenames_lexical("handbook", conditions=pdf_only) == []
    later = [Condition("created_at", "ge", 150.0)]
    hits = seeded.search_chunks_vector(embedder.embed_query("Spring IOC"), limit=5, conditions=later)
    assert hits and {h["document_id"] for h in hits} == {2}
    ids = [Condition("document_id", "in", [1])]
    assert {h["document_id"] for h in seeded.search_chunks_lexical("data", conditions=ids)} <= {1}


def test_phrase_words_stay_searchable_with_stop_words_kept(seeded):
    # "is" and "the" are kept (D-048), so phrase candidates can use them in S4 milestone 2.
    assert seeded.search_chunks_lexical("the", limit=5)


def test_random_vectors_helper_has_the_schema_dimension():
    assert len(random_vector()) == 384


# --- quoted phrases (D-007, D-048) ---------------------------------------------------------------

PHRASE_TEXTS = ["Résumé TIPS 2026 edition", "Running bridges were built", "the category of cats",
                "Crème brûlée recipe card", "I don't panic about e-mail", "The crimson bridge principle holds."]


@pytest.fixture
def phrase_store(store):
    store.replace_document(1, None, [chunk_record(1, i, t, extension=".md" if i % 2 else ".pdf")
                                     for i, t in enumerate(PHRASE_TEXTS)])
    return store


@pytest.mark.parametrize("phrase, expected", [
    ("resume tips 2026", [0]), ("résumé tips", [0]), ("creme brulee", [3]), ("don't panic", [4]),
    ("e mail", [4]), ("crimson bridge principle", [5]),
    ("run bridge", []), ("cat", []), ("bridge crimson", []),  # near misses removed by verification
])
def test_phrase_hits_are_verified(phrase_store, phrase, expected):
    hits = phrase_store.search_chunks_phrase(phrase)
    assert sorted(r["chunk_index"] for r in hits.rows) == expected and not hits.truncated


def test_phrase_search_applies_filters_and_reports_truncation(store):
    store.replace_document(1, None, [chunk_record(1, i, f"the golden harbor rule {i}", extension=".md" if i % 2 else ".pdf")
                                     for i in range(10)])
    pdf = store.search_chunks_phrase("golden harbor rule", conditions=[Condition("extension", "eq", ".pdf")])
    assert len(pdf.rows) == 5 and {r["extension"] for r in pdf.rows} == {".pdf"}
    capped = store.search_chunks_phrase("golden harbor rule", limit=3)
    assert capped.truncated and len(capped.rows) == 3


def test_every_planted_phrase_is_found(store):
    phrases = [f"the {a} {b} rule" for a in ("quiet", "amber", "golden", "frozen") for b in ("harbor", "meadow", "lantern")]
    store.replace_document(1, None, [chunk_record(1, i, f"Some notes. {p.title()}, as remembered. More text.")
                                     for i, p in enumerate(phrases)])
    for i, phrase in enumerate(phrases):
        assert [r["chunk_index"] for r in store.search_chunks_phrase(phrase).rows] == [i]


def test_phrase_search_sees_rows_written_since_the_last_reindex(store):
    store.replace_document(1, None, [chunk_record(1, 0, "the crimson bridge principle")])
    store.optimize()  # document 1 indexed
    store.replace_document(2, None, [chunk_record(2, 0, "a crimson bridge, newly written"),
                                     chunk_record(2, 1, "bridge of crimson")])  # waiting for the next re-index
    assert store._unindexed_rows("chunks", "text") > 0
    hits = store.search_chunks_phrase("crimson bridge")
    assert sorted((r["document_id"], r["chunk_index"]) for r in hits.rows) == [(1, 0), (2, 0)]
    store.optimize()
    assert store._unindexed_rows("chunks", "text") == 0
    assert sorted((r["document_id"], r["chunk_index"]) for r in store.search_chunks_phrase("crimson bridge").rows) == \
        [(1, 0), (2, 0)]


def test_holds_evaluates_conditions_like_render():
    from syami.infrastructure.vector.filters import holds

    values = {"document_id": 3, "extension": ".MD", "size": 10, "created_at": 5.0, "modified_at": 9.0}
    assert holds([Condition("extension", "eq", ".md"), Condition("size", "le", 10)], values)
    assert holds([Condition("document_id", "in", [1, 3]), Condition("modified_at", "gt", 8)], values)
    assert not holds([Condition("created_at", "ge", 6.0)], values)
    assert not holds([Condition("extension", "in", [".pdf"])], values)
    assert not holds([Condition("size", "eq", 10)], {**values, "size": None})
