"""`syami search --json`: one search response as JSON (D-021, D-009; QUERY_ARCHITECTURE §17).

The document is versioned (`schema`). Every response state has the same top-level keys, so a script
can rely on them: results, clarification, interpretation, alternative readings, broader-search
offer, degradation and warnings. Values are plain JSON: dates as ISO strings, sizes in bytes.
"""
from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any

from syami.domain.query_plan import DateRange, SizeBound
from syami.domain.search import ConstraintLabel, SearchResponse, SearchResult

SCHEMA = "syami.search/1"


def _value(value: Any) -> Any:
    if isinstance(value, DateRange):
        return {"start": value.start.isoformat(), "end": value.end.isoformat()}
    if isinstance(value, SizeBound):
        return {"op": value.op, "bytes": value.bytes}
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (tuple, list, set, frozenset)):
        return [_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _value(v) for k, v in value.items()}
    return value


def _label(label: ConstraintLabel) -> dict[str, Any]:
    return {"field": label.field, "value": _value(label.value), "enforcement": label.enforcement,
            "span": label.span, "status": label.status.value if label.status else None}


def _timestamp(seconds: float) -> str | None:
    return datetime.fromtimestamp(seconds).astimezone().isoformat() if seconds else None


def _result(rank: int, result: SearchResult) -> dict[str, Any]:
    document = result.document
    return {
        "rank": rank,
        "document_id": result.document_id,
        "group": result.group.value,
        "path": document.path if document else None,
        "filename": document.filename if document else None,
        "extension": document.extension if document else None,
        "size": document.size if document else None,
        "created": _timestamp(document.created_at) if document else None,
        "modified": _timestamp(document.modified_at) if document else None,
        "content_state": document.content_state if document else None,
        "content_state_reason": document.content_state_reason if document else None,
        "score": result.final_score,
        "identity": result.identity_tier.value,
        "date_basis": result.date_basis,
        "constraints": [_label(c) for c in result.constraints],
        "relaxed": [_label(c) for c in result.relaxed],
        "alternative_reason": result.alternative_reason,
        "evidence": [{"type": e.evidence_type.value, "description": e.description, "snippet": e.snippet}
                     for e in result.evidence],
        "passages": [{"chunk": p.chunk_index, "text": p.text, "channel": p.channel.value} for p in result.passages],
    }


def response_to_dict(response: SearchResponse, handle: str | None = None) -> dict[str, Any]:
    clarification = None
    if response.clarification is not None:
        clarification = {
            "questions": [{"text": q.text, "reason": q.reason,
                           "options": [{"number": i, "label": o.label, "answer": {str(k): v for k, v in o.answer.items()}}
                                       for i, o in enumerate(q.options, 1)]}
                          for q in response.clarification.questions],
            "answer_syntax": response.clarification.answer_syntax,
        }
    broader = response.broader_search_available
    return {
        "schema": SCHEMA,
        "handle": handle,
        "state": response.state.value,
        "query": response.plan.raw,
        "plan": response.plan.to_dict(),
        "results": [_result(rank, r) for rank, r in enumerate(response.results, 1)],
        "clarification": clarification,
        "interpretation": [_label(c) for c in response.interpretation],
        "alternative_readings": [{"span": a.span, "reading": a.reading, "text": a.text, "syntax": a.syntax,
                                  "answer": {str(k): v for k, v in a.answer.items()}}
                                 for a in response.alternative_readings],
        "sort_basis": response.sort_basis,
        "broader_search_available": None if broader is None else [_label(c) for c in broader],
        "degraded": [{"component": d.component, "effect": d.effect} for d in response.degraded],
        "warnings": list(response.warnings),
    }
