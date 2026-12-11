"""Whether a search's results are genuinely about the line's topic (D-123), for the session's guard: a line the router
read as a search, which the model read as chat or off-topic, is searched instead when the user's files are about it.

Word overlap is not evidence: a file that shares common words with an off-topic line ("Capital expenditure plan France
office" for "what is the capital of France?") is found first by every word channel. Fused scores are rank-based, so
they are not comparable across queries either. The evidence is semantic, on the top results' best matching passages,
measured with the search's own embedding model:
- the planner's topic text against the passage (what the search ranked on), and
- the whole line, question words included, against the same passage. A question about something else ("what is the
  capital of France?") stays far from a passage about capital expenditure even where the topic words meet.
Both must clear their floor on the same passage. Only read content counts: a file found by its name alone is not
evidence that the user's files are about the topic.

The floors are provisional (P-014): calibrated on the frozen dev searches and on chat and off-topic lines against an
index with deliberately matching documents (results.md D-123).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

TOPIC_FLOOR = 0.45  # P-014, provisional
LINE_FLOOR = 0.52   # P-014, provisional
TOP_RESULTS = 3


@dataclass(frozen=True)
class TopicEvidence:
    topic_similarity: float  # of the passage with the best line similarity
    line_similarity: float
    document_id: int | None

    @property
    def matches(self) -> bool:
        return self.topic_similarity >= TOPIC_FLOOR and self.line_similarity >= LINE_FLOOR


NO_EVIDENCE = TopicEvidence(0.0, 0.0, None)


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def topic_evidence(line: str, response: Any, embedder: Any, top: int = TOP_RESULTS) -> TopicEvidence:
    """The strongest evidence among the first `top` results' best passages (read content only). Each passage is
    embedded here (at most 2 x `top` short calls), only on the guard's path."""
    topic = response.plan.topic.dense_text.strip()
    passages = [(result.document_id, passage.text) for result in response.results[:top]
                for passage in result.passages[:2] if passage.text.strip()]  # its best word and meaning chunks
    if not topic or not passages or not line.strip():
        return NO_EVIDENCE
    topic_vector = embedder.embed_query(topic)
    line_vector = embedder.embed_query(line)
    best = NO_EVIDENCE
    for document_id, text in passages:
        vector = embedder.embed_text(text)
        evidence = TopicEvidence(_cosine(topic_vector, vector), _cosine(line_vector, vector), document_id)
        if (evidence.matches, evidence.line_similarity) > (best.matches, best.line_similarity):
            best = evidence
    return best
