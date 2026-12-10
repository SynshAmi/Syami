"""Independent reader for the S0 baseline: a separate process that searches like `syami search`.

Usage (started by e2e_baseline.py):
    python reader_probe.py <queries.json> <out.jsonl> <stop-file>

SYAMI_HOME selects the data folder. The process keeps one SessionCoordinator(background=False) for its
whole life, as a long-running second window would, so stale LanceDB/SQLite handles would show up here as
late (or missing) first-found times. A query counts as found only when a returned result is the expected
file AND carries a content-channel passage containing the phrase: filename-only hits never count.
After the stop file appears it runs a few idle rounds (search latency with no indexing), then exits.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def main() -> None:
    queries = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = Path(sys.argv[2]).open("a", encoding="utf-8")
    stop = Path(sys.argv[3])
    root = norm(queries["root"])

    from syami.application.session.coordinator import SessionCoordinator

    coordinator = SessionCoordinator(background=False)
    coordinator.start()
    found: set[int] = set()
    idle_rounds = 0

    def emit(**record) -> None:
        out.write(json.dumps({"t": time.time(), **record}) + "\n")
        out.flush()

    emit(event="ready")
    while True:
        stopping = stop.exists()
        for index, item in enumerate(queries["queries"]):
            if index in found and not stopping:
                continue
            start = time.perf_counter()
            try:
                outcome = coordinator.search(item["query"], everywhere=True)
                results = outcome.result_set.response.results
                error = None
            except Exception as exc:  # a failed search is recorded, never hidden
                results, error = [], f"{type(exc).__name__}: {exc}"
            latency = time.perf_counter() - start
            expected = norm(os.path.join(root, item["relpath"]))
            hit_rank = None
            content_hit = False
            for rank, result in enumerate(results, 1):
                document = result.document
                if document is None or norm(document.path) != expected:
                    continue
                hit_rank = rank
                content_hit = any(p.channel.value.startswith("content")
                                  and item["query"].split()[0].lower() in p.text.lower() for p in result.passages)
                break
            emit(event="search", query=index, position=item["position"], latency=latency, results=len(results),
                 rank=hit_rank, content_hit=content_hit, idle=stopping, error=error)
            if content_hit:
                found.add(index)
        if stopping:
            idle_rounds += 1
            if idle_rounds >= 5:
                break
        time.sleep(0.5)
    emit(event="done")


if __name__ == "__main__":
    main()
