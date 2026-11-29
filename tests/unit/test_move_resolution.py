"""Unit tests for end-of-scan move resolution (D-020): file identity first;
content hash only for confirmed-absent rows with a unique match on both sides."""
from syami.application.indexing import NewFile, VanishedRow, resolve_moves


def new(path, file_id=None, content_hash=None):
    return NewFile(path=path, file_id=file_id, content_hash=content_hash, metadata=None)


def gone(document_id, file_id=None, content_hash=None):
    return VanishedRow(id=document_id, path=f"c:\\old\\{document_id}", file_id=file_id, content_hash=content_hash)


def test_file_identity_match_is_a_move():
    moves, unmatched_new, unmatched_old = resolve_moves([new("c:\\x", file_id="1:a")], [gone(7, file_id="1:a")])
    assert [(m.document_id, m.new_file.path) for m in moves] == [(7, "c:\\x")]
    assert unmatched_new == [] and unmatched_old == []


def test_unique_hash_match_is_a_move():
    moves, _, _ = resolve_moves([new("c:\\x", content_hash="h")], [gone(7, content_hash="h")])
    assert [m.document_id for m in moves] == [7]


def test_hash_match_with_two_new_files_is_ambiguous():
    moves, unmatched_new, unmatched_old = resolve_moves(
        [new("c:\\x", content_hash="h"), new("c:\\y", content_hash="h")],
        [gone(7, content_hash="h")],
    )
    assert moves == []
    assert len(unmatched_new) == 2 and [r.id for r in unmatched_old] == [7]


def test_hash_match_with_two_vanished_rows_is_ambiguous():
    moves, _, unmatched_old = resolve_moves(
        [new("c:\\x", content_hash="h")],
        [gone(7, content_hash="h"), gone(8, content_hash="h")],
    )
    assert moves == []
    assert sorted(r.id for r in unmatched_old) == [7, 8]


def test_file_identity_wins_over_hash():
    moves, unmatched_new, _ = resolve_moves(
        [new("c:\\x", file_id="1:a", content_hash="other"), new("c:\\y", content_hash="h")],
        [gone(7, file_id="1:a", content_hash="h")],
    )
    assert [(m.document_id, m.new_file.path) for m in moves] == [(7, "c:\\x")]
    assert [n.path for n in unmatched_new] == ["c:\\y"]


def test_missing_hashes_never_match():
    moves, _, _ = resolve_moves([new("c:\\x")], [gone(7)])
    assert moves == []
