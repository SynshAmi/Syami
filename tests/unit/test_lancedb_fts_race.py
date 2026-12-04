"""A full-text index created by another writer at the same moment (D-094 live check: the first search
while the first folder was being indexed crashed with a LanceDB commit conflict)."""
import pytest

from syami.infrastructure.vector.errors import VectorStoreUnavailable
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore


class Index:
    def __init__(self, column):
        self.columns, self.index_type, self.index_details = [column], "FTS", {}


class RacingTable:
    """create_index loses to a concurrent writer; the index exists once the table is refreshed."""

    def __init__(self, other_writer_succeeded: bool):
        self.other_writer_succeeded = other_writer_succeeded
        self.refreshed = False

    def create_index(self, column, config=None, replace=False):
        raise RuntimeError("lance error: Retryable commit conflict: preempted by concurrent transaction CreateIndex")

    def checkout_latest(self):
        self.refreshed = True

    def list_indices(self):
        return [Index("text")] if self.refreshed and self.other_writer_succeeded else []


def test_an_index_the_other_writer_created_is_accepted():
    table = RacingTable(other_writer_succeeded=True)
    LanceDBVectorStore._create_fts(table, "text")
    assert table.refreshed


def test_a_real_failure_is_reported_as_unavailable_not_a_crash():
    with pytest.raises(VectorStoreUnavailable):
        LanceDBVectorStore._create_fts(RacingTable(other_writer_succeeded=False), "text")
