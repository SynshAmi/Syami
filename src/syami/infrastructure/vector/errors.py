"""Typed vector-store failures (D-020, IMPLEMENTATION_PLAN invariants 3 and 10).

A failure to reach a table is never treated as "the table is empty" or "the
table does not exist", and never leads to recreating or overwriting it.
"""


class VectorStoreError(Exception):
    """Base class for vector-store failures."""


class VectorStoreUnavailable(VectorStoreError):
    """A table could not be listed or opened; its contents are unknown."""


class ChannelUnavailable(VectorStoreUnavailable):
    """A search could not run. Callers report the channel as degraded."""


class FullTextMissing(ChannelUnavailable):
    """A table's full-text index does not exist (its creation was interrupted, or it was dropped). A read-only
    store never creates it (G1.2): only the word-match channels on that table report degraded; vector and
    filename channels still serve, and the indexing owner creates the index at its next cycle."""


class StoragePressure(VectorStoreUnavailable):
    """A write was not started because it could take free space below Syami's reserve, or free space
    could not be measured, or the disk filled during the write (Group 0). Nothing of the refused write
    is live: the caller keeps its work pending and retries after a fresh space check. `verdict` is the
    disk_space.SpaceVerdict that refused it."""

    def __init__(self, verdict):
        super().__init__(verdict.describe())
        self.verdict = verdict


class VectorSchemaMismatch(VectorStoreUnavailable):
    """A table exists with an older schema or index configuration. It is neither written nor
    searched, and never silently recreated; rebuilding the index replaces it."""
