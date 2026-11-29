"""Processing lease and retry policy (IMPLEMENTATION_PLAN S2.6).

Values are provisional (docs/results.md P-010) and live only here.
"""

# A document left in 'processing' longer than this is assumed abandoned by a
# crashed process and may be claimed again.
LEASE_SECONDS = 30 * 60

# A failed document is retried at most this many times in total.
MAX_ATTEMPTS = 5

# Delay before the next attempt: BASE * 2**(attempt - 1), capped at MAX.
RETRY_BASE_SECONDS = 5 * 60
RETRY_MAX_SECONDS = 24 * 60 * 60


def retry_delay_seconds(attempt_count: int) -> float:
    """Delay after the given number of failed attempts (attempt_count >= 1)."""
    exponent = max(0, attempt_count - 1)
    return float(min(RETRY_BASE_SECONDS * 2**exponent, RETRY_MAX_SECONDS))
