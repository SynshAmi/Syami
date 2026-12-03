"""E16 end-to-end retrieval baseline: helpers for scoring the full S6 search pipeline (results.md E16).

A gold record becomes a retrieval record (`query_id`, `query`, `stratum`, `target`, `relevance`,
`reference_time`), and a `SearchResponse` becomes a ranked list of corpus document ids, in the order
the results are shown (every group, as displayed).

Clarification policy (recorded with every run): when the pipeline asks, it is answered once with the
option whose reading matches the gold plan (for a date-field question, the gold constraint's date
field); when no option matches, the first option is taken. A second question is not answered:
the query then scores an empty ranking.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any

from syami_eval.corpus import CorpusDocument, relevance_for

CLARIFICATION_POLICY = (
    "answer once with the option whose reading matches the gold plan (date field for date questions); "
    "otherwise the first option; a further question scores an empty ranking"
)


def _key(relpath: str) -> str:
    return PurePosixPath(*PureWindowsPath(relpath).parts).as_posix().casefold()


def path_index(corpus_root: str, docs: Iterable[CorpusDocument]) -> dict[str, str]:
    """Absolute indexed path (normalised) -> corpus doc_id."""
    root = PureWindowsPath(corpus_root)
    return {_key(str(root / PureWindowsPath(d.relpath))): d.doc_id for d in docs}


def doc_id_for(path: str, index: Mapping[str, str]) -> str | None:
    return index.get(_key(path))


def retrieval_records(gold: Iterable[dict[str, Any]], docs: list[CorpusDocument]) -> list[dict[str, Any]]:
    by_id = {d.doc_id: d for d in docs}
    return [{
        "query_id": r["query_id"], "query": r["query"], "stratum": r["stratum"], "target": r["target"],
        "reference_time": r["reference_time"], "relevance": relevance_for(by_id[r["target"]], docs),
        "gold_constraints": r.get("constraints", []),
    } for r in gold]


def _gold_readings(record: Mapping[str, Any]) -> set[str]:
    readings = set()
    for constraint in record.get("gold_constraints", []):
        if constraint.get("field") in ("created", "modified"):
            readings.add(constraint["field"])
    return readings


def choose_answer(response: Any, record: Mapping[str, Any]) -> dict[int, str] | None:
    """The answers to send back under CLARIFICATION_POLICY, or None when there is nothing to answer."""
    clarification = getattr(response, "clarification", None)
    if clarification is None:
        return None
    wanted = _gold_readings(record)
    answers: dict[int, str] = {}
    for question in clarification.questions:
        if not question.options:
            return None  # a question without options (unknown folder) cannot be answered
        chosen = next((o for o in question.options if set(o.answer.values()) & wanted), question.options[0])
        answers.update(chosen.answer)
    return answers


def ranked_ids(response: Any, index: Mapping[str, str]) -> list[str]:
    """Corpus doc ids in display order; results outside the corpus (none expected) are skipped."""
    ranked = []
    for result in response.results:
        document = result.document
        doc_id = doc_id_for(document.path, index) if document is not None else None
        if doc_id is not None and doc_id not in ranked:
            ranked.append(doc_id)
    return ranked
