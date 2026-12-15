"""Pure assembly of structured result labels and evidence (QUERY_ARCHITECTURE §17; D-015).

Labels are built from the plan and from retrieval data only; evidence is never invented. The
user-facing text (S8) is generated from these fields.
"""
from collections.abc import Mapping, Sequence
from datetime import timedelta

from syami.application.search.planning.vocabulary import EXTENSION_VALUES, FAMILY_NAMES
from syami.application.search.ranking import Hit
from syami.domain.query_plan import DATE_FIELDS, Ambiguity, Constraint, DateRange, Field, QueryPlan, SizeBound
from syami.domain.search import (
    AlternativeReading,
    ConstraintLabel,
    EvidenceItem,
    EvidenceType,
    IdentityTier,
    PassageEvidence,
    RetrievalChannel,
    Satisfaction,
)

_CHANNEL_EVIDENCE = {
    RetrievalChannel.TITLE_BM25: (EvidenceType.TITLE_LEXICAL, "the filename matches the query words"),
    RetrievalChannel.TITLE_VECTOR: (EvidenceType.TITLE_SEMANTIC, "the filename is close in meaning to the query"),
    RetrievalChannel.CONTENT_BM25: (EvidenceType.CONTENT_LEXICAL, "a passage matches the query words"),
    RetrievalChannel.CONTENT_VECTOR: (EvidenceType.CONTENT_SEMANTIC, "a passage is close in meaning to the query"),
}
_TIER_TEXT = {IdentityTier.EXACT_PATH: "exact path", IdentityTier.EXACT_FILENAME: "exact filename",
              IdentityTier.EXACT_STEM: "exact name without extension", IdentityTier.IDENTIFIER: "identifier"}


def constraint_label(constraint: Constraint, status: Satisfaction | None = None) -> ConstraintLabel:
    return ConstraintLabel(field=constraint.field.value, value=constraint.value,
                           enforcement=constraint.enforcement.value, span=constraint.evidence.span.text,
                           status=status)


def interpretation(constraints: Sequence[Constraint]) -> tuple[ConstraintLabel, ...]:
    """The constraints applied to a search, with the words they came from."""
    return tuple(constraint_label(c) for c in constraints)


_TYPE_READING = "type="


def is_type_cue(ambiguity: Ambiguity) -> bool:
    """A format word read as part of the topic, whose other reading is a file type (§6.1)."""
    return ambiguity.chosen == "topic" and any(r.startswith(_TYPE_READING) for r in ambiguity.readings)


def alternative_readings(plan: QueryPlan, answers: Mapping[int, str]) -> tuple[AlternativeReading, ...]:
    """The file-type readings not taken (D-009 amendment): never compared or asked about, but shown
    with the syntax that requests them. Omitted when the words were answered, or when the query
    already keeps that type."""
    applied = {e for c in plan.constraints if c.field is Field.TYPE for e in c.value}
    readings = []
    for ambiguity in plan.ambiguities:
        if not is_type_cue(ambiguity) or ambiguity.span.start in answers:
            continue
        reading = next(r for r in ambiguity.readings if r.startswith(_TYPE_READING))
        family = reading[len(_TYPE_READING):]
        extensions = _FAMILY_EXTENSIONS.get(family, (f".{family}",))
        if set(extensions) <= applied:
            continue
        # The family name when `type:` reads it as these extensions ("type:pdf"), else the
        # extensions themselves ("notebook" -> "type:ipynb").
        value = family if EXTENSION_VALUES.get(family) == extensions else ",".join(e.lstrip(".") for e in extensions)
        span = ambiguity.span.text
        readings.append(AlternativeReading(
            span=span, reading=reading, syntax=f"type:{value}", answer={ambiguity.span.start: reading},
            text=f"'{span}' was read as part of what the file is about, not as a file type. "
                 f"To search only {family} files, add type:{value}."))
    return tuple(readings)


_FAMILY_EXTENSIONS = {name: extensions for extensions, name in FAMILY_NAMES.items()}


def date_basis(constraints: Sequence[Constraint]) -> str | None:
    """Which date a date constraint used (created or modified), when one applied."""
    return next((c.field.value for c in constraints if c.field in DATE_FIELDS), None)


def describe_value(field: str, value) -> str:
    if value is None:
        return "unspecified"
    if isinstance(value, DateRange):
        if value.start.year <= 1601:  # an open start: "not modified since X" (D-098)
            return f"before {(value.end + timedelta(days=1)).isoformat()}"
        return f"{value.start.isoformat()} to {value.end.isoformat()}"
    if isinstance(value, SizeBound):
        if value.op == "<" and value.bytes <= 1:
            return "empty (0 bytes)"
        return f"{'over' if value.op == '>' else 'under'} {value.bytes} bytes"
    if isinstance(value, (tuple, list)):
        return ", ".join(str(v) for v in value)
    return str(value)


def alternative_reason(unmet: Sequence[ConstraintLabel], topic: str) -> str:
    """Why a result that misses a preference is shown in the alternative group (§16.2)."""
    missed = "; ".join(f"not {label.field} {describe_value(label.field, label.value)}" for label in unmet)
    about = f" '{topic}'" if topic else " the query"
    return f"{missed}; shown because it matches{about} more strongly than any result that meets every preference"


def evidence(hits: Mapping[RetrievalChannel, Hit], identity: tuple[IdentityTier, str] | None,
             quotes: Sequence[str], satisfied: Sequence[ConstraintLabel]
             ) -> tuple[list[EvidenceItem], list[PassageEvidence]]:
    """Evidence for one result: identity match, each channel that found it, verified quoted
    phrases and the constraints it satisfies. Passages are the best chunk of each content channel."""
    items: list[EvidenceItem] = []
    passages: list[PassageEvidence] = []
    if identity is not None:
        tier, probe = identity
        items.append(EvidenceItem(EvidenceType.IDENTITY, f"{_TIER_TEXT.get(tier, tier.value)} match for '{probe}'",
                                  snippet=probe, source_channel=RetrievalChannel.IDENTITY))
    for channel in (RetrievalChannel.TITLE_BM25, RetrievalChannel.TITLE_VECTOR, RetrievalChannel.CONTENT_BM25,
                    RetrievalChannel.CONTENT_VECTOR):
        hit = hits.get(channel)
        if hit is None:
            continue
        kind, description = _CHANNEL_EVIDENCE[channel]
        content = channel in (RetrievalChannel.CONTENT_BM25, RetrievalChannel.CONTENT_VECTOR)
        snippet = hit.row.get("text") if content else hit.row.get("filename_text")
        items.append(EvidenceItem(kind, description, snippet=snippet, source_channel=channel,
                                  metadata={"chunk_index": hit.row.get("chunk_index")} if content else {}))
        if content:
            passages.append(PassageEvidence(chunk_index=int(hit.row.get("chunk_index") or 0), text=snippet or "",
                                            score=hit.score, channel=channel, unit_type=hit.row.get("unit_type")))
    for phrase in quotes:
        items.append(EvidenceItem(EvidenceType.QUOTE_MATCH, f"contains the phrase '{phrase}'", snippet=phrase))
    if satisfied:
        fields = ", ".join(dict.fromkeys(label.field for label in satisfied))
        items.append(EvidenceItem(EvidenceType.METADATA, f"matches {fields}",
                                  metadata={label.field: label.value for label in satisfied}))
    return items, passages


def unmet(labels: Sequence[ConstraintLabel], enforcement: str) -> list[ConstraintLabel]:
    return [label for label in labels if label.enforcement == enforcement and label.status is Satisfaction.NOT_SATISFIED]


ALTERNATIVE_FIELDS = frozenset({Field.TYPE.value, Field.FOLDER.value, Field.CREATED.value, Field.MODIFIED.value})
