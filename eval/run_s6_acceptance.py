"""S6 acceptance on the synthetic corpus (IMPLEMENTATION_PLAN S6: "all invariants pass on the synthetic
corpus"; invariants 5-10).

Indexes eval/data/generated/corpus (built by eval/build_corpus.py) with the real embedding model
into eval/local/s6_acceptance/, then runs every gated dev query of the frozen gold set:
- each query normally, and once more to compare (invariant 9);
- each clarification with every offered answer;
- each query as an opted-in broader search;
- each query with the content-vector channel failing (invariant 10);
and checks invariants 5-8 on every response (syami_eval.s6_acceptance). The test split is not used.
Only aggregate counts are printed and written to eval/local/reports/ (git-ignored).

Run from the repository root:  .venv\\Scripts\\python eval\\run_s6_acceptance.py
"""
from collections import Counter
from datetime import datetime
import itertools
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from syami.application.documents.processing import DocumentProcessingService  # noqa: E402
from syami.application.documents.worker import DocumentProcessingWorker  # noqa: E402
from syami.application.index_registry import active_store, ensure_registry  # noqa: E402
from syami.application.indexing import index_directory  # noqa: E402
from syami.application.search.execution import SearchCoordinator  # noqa: E402
from syami.application.search.planning import QueryPlanner  # noqa: E402
from syami.domain.search import ResponseState  # noqa: E402
from syami.infrastructure.database.db import get_connection  # noqa: E402
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder  # noqa: E402
from syami.infrastructure.vector.errors import ChannelUnavailable  # noqa: E402
from syami_eval.frozen_gold import load_gold  # noqa: E402
from syami_eval.s6_acceptance import same_results, violations  # noqa: E402

CORPUS = HERE / "data" / "generated" / "corpus"
WORK = HERE / "local" / "s6_acceptance"
REPORTS = HERE / "local" / "reports"


class FailingVectorChannel:
    def __init__(self, store):
        self._store = store
        self.model_id = store.model_id

    def search_chunks_vector(self, *args, **kwargs):
        raise ChannelUnavailable("injected for invariant 10")

    def __getattr__(self, name):
        return getattr(self._store, name)


def index(db: Path, embedder) -> None:
    if db.exists():
        return
    WORK.mkdir(parents=True, exist_ok=True)
    ensure_registry(db)
    index_directory(str(CORPUS), db_path=db, vector_store=active_store(db))
    service = DocumentProcessingService(embedder=embedder, db_path=db)
    worker = DocumentProcessingWorker(processing_service=service, db_path=db)
    while worker.run(batch_size=100)["claimed"]:
        pass
    store = active_store(db)
    assert store is not None
    store.optimize()


def main() -> int:
    if not (CORPUS / "manifest.json").exists():
        print("Build the corpus first: .venv\\Scripts\\python eval\\build_corpus.py")
        return 2
    embedder = SentenceTransformerEmbedder()
    db = WORK / "syami.db"
    started = time.perf_counter()
    index(db, embedder)
    store = active_store(db)
    records = load_gold(HERE, split="dev")
    counts: Counter = Counter()
    problems: Counter = Counter()
    connection = get_connection(db)
    try:
        for record in records:
            planner = QueryPlanner(datetime.fromisoformat(record["reference_time"]))
            search = SearchCoordinator(db, planner, store=store, embedder=embedder)
            failing = SearchCoordinator(db, planner, store=FailingVectorChannel(store), embedder=embedder)
            query = record["query"]
            first = search.search(query)
            responses = [first, search.search(query, broader=True)]
            counts[f"state: {first.state.value}"] += 1
            if not same_results(first, search.search(query)):
                problems["9 determinism"] += 1
            if first.state is ResponseState.CLARIFICATION_REQUIRED and first.clarification:
                for combo in itertools.product(*[q.options for q in first.clarification.questions if q.options]):
                    answers = {k: v for option in combo for k, v in option.answer.items()}
                    responses.append(search.search(query, answers=answers))
                    counts["answered"] += 1
            degraded = failing.search(query)
            if degraded.plan.mode.value == "topical" and degraded.plan.topic.dense_text and \
                    degraded.state is not ResponseState.CLARIFICATION_REQUIRED:
                counts["failure injected"] += 1
                if "content_vector" not in [d.component for d in degraded.degraded]:
                    problems["10 failure not labelled"] += 1
            responses.append(degraded)
            for response in responses:
                counts["responses"] += 1
                counts["results"] += len(response.results)
                for problem in violations(response, connection, store):
                    problems[problem.split(": ", 1)[1].split(" '")[0]] += 1  # kind only: no query text
    finally:
        connection.close()
    summary = {"generated": datetime.now().isoformat(timespec="seconds"), "queries": len(records),
               "counts": dict(counts), "violations": dict(problems), "passed": not problems,
               "seconds": round(time.perf_counter() - started, 1)}
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"s6_acceptance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Report: {out}")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
