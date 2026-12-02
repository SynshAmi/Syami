"""S6 acceptance: IMPLEMENTATION_PLAN invariants 5-10 checked on search responses.

The checks re-derive every fact from SQLite and the stored chunk text with their own code, never
by calling the search code they check:
  5  displayed metadata equals the SQLite row;
  6  every result in every group satisfies every hard constraint, quoted phrases included;
  7  a result that misses a strict-preferred constraint is labelled `not_satisfied` and never comes
     before a result that meets every preference (normal results);
  8  no passage in normal results comes from stale content;
  9  (by the caller) the same query twice gives the same results;
  10 (by the caller) an injected channel failure is labelled degraded, never silent.
"""
from datetime import datetime, time, timedelta
import os
import sqlite3
from typing import Any
import unicodedata

from syami.domain.phrases import contains_phrase
from syami.domain.query_plan import DATE_FIELDS, Enforcement, Field
from syami.domain.search import ResultGroup, Satisfaction, SearchResponse

NORMAL = (ResultGroup.PRIMARY, ResultGroup.ALTERNATIVE)


def _segments(path_key: str) -> list[str]:
    return path_key.split("/")[:-1]


def _folder_key(name: str) -> str:
    return unicodedata.normalize("NFKC", os.path.normcase(name)).strip()


def satisfies(constraint, row: dict[str, Any], zone) -> bool | None:
    """Whether a SQLite row satisfies a constraint; None for a vague signal."""
    value = constraint.value
    if value is None:
        return None
    if constraint.field is Field.TYPE:
        return (row["extension"] or "").lower() in {v.lower() for v in value}
    if constraint.field is Field.SIZE:
        return row["size"] > value.bytes if value.op == ">" else row["size"] < value.bytes
    if constraint.field in DATE_FIELDS:
        start = datetime.combine(value.start, time.min, tzinfo=zone).timestamp()
        end = datetime.combine(value.end + timedelta(days=1), time.min, tzinfo=zone).timestamp()
        return start <= row[f"{constraint.field.value}_at"] < end
    if constraint.field is Field.FOLDER:
        return _folder_key(value) in _segments(row["path_key"])
    if constraint.field is Field.NAME:
        return unicodedata.normalize("NFKC", value).casefold() in (row["filename_key"] or "")
    raise AssertionError(f"unknown field {constraint.field}")


def _chunks(store: Any, row: dict[str, Any], current_only: bool) -> list[dict[str, Any]]:
    if store is None or row["indexed_chunk_version"] is None:
        return []
    chunks = store.chunk_rows(row["id"], int(row["indexed_chunk_version"]))
    if current_only:
        if row["content_state"] != "content_indexed":
            return []
        chunks = [c for c in chunks if c["content_hash"] == row["content_hash"]]
    return chunks


def violations(response: SearchResponse, connection: sqlite3.Connection, store: Any) -> list[str]:
    plan = response.plan
    zone = plan.reference_time.tzinfo
    problems: list[str] = []
    failing_seen = False
    for position, result in enumerate(response.results):
        found = connection.execute("SELECT * FROM documents WHERE id = ?", (result.document_id,)).fetchone()
        where = f"result {position} (document {result.document_id})"
        if found is None or found["deleted_at"] is not None:
            problems.append(f"{where}: not a live SQLite document")
            continue
        row = dict(found)
        doc = result.document
        # 5: SQLite is authoritative for what is shown.
        if doc is None or (doc.path, doc.filename, doc.extension, doc.size, doc.created_at, doc.modified_at,
                           doc.content_state) != (row["display_path"] or row["path"], row["filename"], row["extension"],
                                                  row["size"], row["created_at"], row["modified_at"], row["content_state"]):
            problems.append(f"{where}: displayed metadata differs from SQLite")
        relaxed = {(label.field, label.span) for label in result.relaxed}
        # 6: hard constraints, in every group.
        for constraint in plan.constraints:
            if constraint.enforcement is Enforcement.HARD and not satisfies(constraint, row, zone):
                problems.append(f"{where}: violates hard {constraint.field.value} {constraint.value!r}")
        if plan.quoted_phrases:
            texts = [c["text"] or "" for c in _chunks(store, row, current_only=result.group is not ResultGroup.STALE_CONTENT)]
            for phrase in plan.quoted_phrases:
                if not any(contains_phrase(t, phrase.text) for t in texts):
                    problems.append(f"{where}: does not contain the quoted phrase {phrase.text!r}")
        # 7: preferences are labelled truthfully, and preferred results come first.
        labels = {(label.field, label.span): label for label in result.constraints}
        meets_all = True
        for constraint in plan.constraints:
            key = (constraint.field.value, constraint.evidence.span.text)
            actual = satisfies(constraint, row, zone)
            if key in relaxed and actual:
                problems.append(f"{where}: lists a relaxed constraint it satisfies")
            label = labels.get(key)
            if label is None:
                problems.append(f"{where}: no label for {constraint.field.value}")
                continue
            expected = Satisfaction.UNKNOWN if actual is None else (Satisfaction.SATISFIED if actual else Satisfaction.NOT_SATISFIED)
            if label.status is not expected:
                problems.append(f"{where}: {constraint.field.value} labelled {label.status} but is {expected}")
            if constraint.enforcement is Enforcement.STRICT_PREFERRED and actual is False:
                meets_all = False
        if result.group is ResultGroup.PRIMARY:
            if meets_all and failing_seen:
                problems.append(f"{where}: meets every preference but follows a result that does not")
            failing_seen = failing_seen or not meets_all
        elif result.group is ResultGroup.ALTERNATIVE:
            failing_seen = True
            if meets_all or not result.alternative_reason:
                problems.append(f"{where}: alternative without a missed preference or a reason")
        # 8: passages in normal results come from current content.
        if result.group in NORMAL and result.passages:
            current = {c["text"] for c in _chunks(store, row, current_only=True)}
            if any(p.text not in current for p in result.passages):
                problems.append(f"{where}: shows a passage that is not current content")
    return problems


def same_results(a: SearchResponse, b: SearchResponse) -> bool:
    """Invariant 9: the same query on the same snapshot gives the same response."""
    def view(response: SearchResponse):
        return (response.state, [(r.document_id, r.group, round(r.final_score, 12), r.channel_ranks,
                                  [(l.field, l.status) for l in r.constraints]) for r in response.results],
                response.clarification)
    return view(a) == view(b)
