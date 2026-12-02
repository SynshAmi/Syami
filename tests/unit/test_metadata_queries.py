"""Planner-aligned SQLite metadata queries (S6 task 1; QUERY_ARCHITECTURE §10, §11, §14.1; D-013, D-029, D-032)."""
import pytest

from syami.infrastructure.database import db
from syami.infrastructure.database.db import get_connection, init_db

ROWS = [  # id, path, filename, extension, size, created, modified
    (1, r"C:\Users\A\Notes\kalman.pdf", "kalman.pdf", ".pdf", 100, 30.0, 300.0),
    (2, r"C:\Users\A\My Notes\raft.pdf", "raft.pdf", ".pdf", 5000, 20.0, 100.0),
    (3, r"C:\Users\A\Notes-old\Budget_50%.xlsx", "Budget_50%.xlsx", ".xlsx", 200, 10.0, 200.0),
    (4, r"D:\Archive\notes\b.docx", "b.docx", ".docx", 300, 40.0, 50.0),
    (5, r"D:\Archive\n_tes\c.docx", "c.docx", ".docx", 300, 40.0, 60.0),
]


@pytest.fixture
def connection(tmp_path):
    path = tmp_path / "s.db"
    init_db(path)
    conn = get_connection(path)
    for id_, path_, name, ext, size, created, modified in ROWS:
        from syami.domain.search import generate_identity_keys

        fk, sk, pk = generate_identity_keys(path_)
        conn.execute("INSERT INTO documents (id, path, filename, extension, size, created_at, modified_at, "
                     "filename_key, stem_key, path_key) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (id_, path_, name, ext, size, created, modified, fk, sk, pk))
    conn.execute("UPDATE documents SET deleted_at = 1 WHERE id = 5")
    conn.commit()
    yield conn
    conn.close()


def ids(rows):
    return [r["id"] for r in rows]


def test_a_folder_matches_whole_path_segments_in_any_case_and_every_folder_of_that_name(connection):
    assert db.document_ids_where(connection, db.predicate_folder("notes")) == {1, 4}  # D-029: both "notes" folders
    assert db.document_ids_where(connection, db.predicate_folder("NOTES")) == {1, 4}
    assert db.document_ids_where(connection, db.predicate_folder("my notes")) == {2}
    assert db.document_ids_where(connection, db.predicate_folder("note")) == set()
    assert db.document_ids_where(connection, db.predicate_folder("kalman.pdf")) == set()  # a file, not a folder


def test_like_wildcards_in_names_are_literal(connection):
    assert db.document_ids_where(connection, db.predicate_folder("n_tes")) == set()  # 5 is deleted; "_" is literal
    assert db.document_ids_where(connection, db.predicate_name("50%")) == {3}
    assert db.document_ids_where(connection, db.predicate_name("_")) == {3}
    assert db.document_ids_where(connection, db.predicate_name("BUDGET")) == {3}
    assert not db.any_document_where(connection, db.predicate_folder("missing"))


def test_metadata_documents_require_all_and_any_and_put_preferred_first(connection):
    pdf = db.predicate_extensions([".PDF"])
    notes = db.predicate_folder("notes")
    rows = db.metadata_documents(connection, any_of=[pdf, notes], preferred=[pdf, notes],
                                 order=[("created_at", True)])
    assert ids(rows) == [1, 4, 2]  # 1 meets both; then created newest first
    assert ids(db.metadata_documents(connection, required=[pdf], order=[("modified_at", True)])) == [1, 2]
    assert ids(db.metadata_documents(connection, required=[db.predicate_compare("size", ">", 250)],
                                     order=[("size", False)])) == [4, 2]


def test_ties_break_by_path_then_id_and_the_limit_applies_after_ordering(connection):
    connection.execute("UPDATE documents SET created_at = 1.0")
    assert ids(db.metadata_documents(connection, order=[("created_at", True)])) == [2, 3, 1, 4]  # "notes-old" < "notes/"
    assert ids(db.metadata_documents(connection, order=[("created_at", True)], limit=2)) == [2, 3]


def test_only_known_columns_and_operators_are_accepted(connection):
    with pytest.raises(ValueError):
        db.predicate_compare("path; DROP TABLE documents", ">", 1)
    with pytest.raises(ValueError):
        db.metadata_documents(connection, order=[("path; --", True)])


def test_identity_lookups_are_ordered_and_optionally_uncapped(connection):
    connection.execute("UPDATE documents SET filename_key = 'same.pdf' WHERE id IN (1, 2, 3, 4)")
    assert ids(db.get_documents_by_filename_key(connection, "same.pdf", limit=None)) == [1, 2, 3, 4]
    assert ids(db.get_documents_by_filename_key(connection, "same.pdf", limit=2)) == [1, 2]
