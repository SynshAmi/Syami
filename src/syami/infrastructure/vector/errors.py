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


class VectorSchemaMismatch(VectorStoreUnavailable):
    """A table exists with an older schema or index configuration. It is neither written nor
    searched, and never silently recreated; rebuilding the index replaces it."""
