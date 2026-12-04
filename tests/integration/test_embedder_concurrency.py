"""One embedder is shared by search and the background lane: concurrent use must never fail (the
fast tokenizer raised "RuntimeError: Already borrowed" before every use was serialised; D-095 live check)."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor


def test_search_and_processing_can_embed_at_the_same_time(embedder):
    errors: Counter = Counter()

    def work(i):
        try:
            if i % 3 == 0:
                embedder.count_tokens("kalman filter notes " * 50)
            elif i % 3 == 1:
                embedder.embed_chunks(["kalman filter notes predict update " * 20] * 8)
            else:
                embedder.embed_query("only the ones from 2023")
        except Exception as error:  # noqa: BLE001 - any failure is the bug
            errors[type(error).__name__] += 1

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(work, range(300)))
    assert not errors
