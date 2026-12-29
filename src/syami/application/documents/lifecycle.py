"""Processing lease and retry policy (IMPLEMENTATION_PLAN S2.6).

Values are provisional (docs/results.md P-010) and live only here.
"""

# A document left in 'processing' longer than this is assumed abandoned by a
# crashed process and may be claimed again.
LEASE_SECONDS = 30 * 60

# A failed document is retried at most this many times in total.
MAX_ATTEMPTS = 5

# A file that takes longer than the time limit is tried this often: the second time after every other file and with
# far more time (limits.LAST_TRY_SECONDS), then no more: the same bytes would take as long again.
TIMEOUT_ATTEMPTS = 2

# Delay before the next attempt: BASE * 2**(attempt - 1), capped at MAX.
RETRY_BASE_SECONDS = 5 * 60
RETRY_MAX_SECONDS = 24 * 60 * 60


# A file whose source cannot be read (unplugged drive, locked file) is retried this often without
# using an attempt: being unreachable says nothing about whether the file can be processed.
UNAVAILABLE_RETRY_SECONDS = 60 * 60


def is_source_unavailable(error: BaseException) -> bool:
    """The file could not be opened at all, as opposed to failing to process. A cloud-only file is not
    opened on purpose (D-094); it is retried, without using an attempt, until it is local."""
    from syami.infrastructure.filesystem.cloud import CloudOnlyFile

    return isinstance(error, (FileNotFoundError, PermissionError, CloudOnlyFile))


def is_embedding_model_missing(error: BaseException) -> bool:
    """The embedding model is not installed (D-057). Nothing is wrong with the file."""
    from syami.infrastructure.embedding.embedder import EmbeddingModelUnavailable

    return isinstance(error, EmbeddingModelUnavailable)


def uses_no_attempt(error: BaseException) -> bool:
    """Failures that say nothing about the file: its source is unreachable, or the embedding model
    is not installed. They are retried every UNAVAILABLE_RETRY_SECONDS without using an attempt, so
    the file recovers once the drive returns or the model is downloaded."""
    return is_source_unavailable(error) or is_embedding_model_missing(error)


def retry_delay_seconds(attempt_count: int) -> float:
    """Delay after the given number of failed attempts (attempt_count >= 1)."""
    exponent = max(0, attempt_count - 1)
    return float(min(RETRY_BASE_SECONDS * 2**exponent, RETRY_MAX_SECONDS))
