"""Experiment-only local-LLM planner adapter for E15 (S3a task 10). Not product code.

- Talks to a local Ollama at 127.0.0.1 (the 'localhost' name resolution delay
  seen during review is avoided).
- Compact, enum-constrained JSON schema; temperature 0, fixed seed, thinking off.
- Every constraint must cite a span of the query; constraints whose span is not
  in the query are dropped and counted (gate). Enforcement is derived by the
  D-004 table, the same gate the deterministic planner uses. `apply_gate=False`
  gives the L1-raw ablation (every proposed constraint taken as hard).
- `adjudicate` answers one closed question about an ambiguity record (arm H1).
Invalid output raises ValueError; the planner harness then falls back.
"""
from datetime import datetime
import json
import re
from typing import Any
import urllib.request

PROMPT_VERSION = "e15-l1-v1"
FIELDS = ["type", "created", "modified", "size", "folder"]

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "topic_words": {"type": "array", "items": {"type": "string"}},
        "quoted_phrases": {"type": "array", "items": {"type": "string"}},
        "constraints": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "field": {"type": "string", "enum": FIELDS},
                "value": {"type": "string"},
                "span": {"type": "string"},
                "interpretation": {"type": "string", "enum": ["explicit", "descriptive"]},
                "restrictiveness": {"type": "string", "enum": ["restrictive", "plain", "hedged"]},
            },
            "required": ["field", "value", "span", "interpretation", "restrictiveness"],
        }},
        "ambiguities": {"type": "array", "items": {
            "type": "object",
            "properties": {"span": {"type": "string"}, "readings": {"type": "array", "items": {"type": "string"}}},
            "required": ["span", "readings"],
        }},
    },
    "required": ["topic_words", "quoted_phrases", "constraints", "ambiguities"],
}

SYSTEM_PROMPT = """You interpret search queries for a local file-search tool.
Return JSON only. Copy words from the query; never invent details.
- topic_words: the subject words to search for.
- quoted_phrases: phrases the user put in quotation marks.
- constraints: only conditions the user stated about the FILE itself:
  field type (file format), created, modified, size, or folder.
  span = the exact words of the query that state it.
  interpretation: explicit (extension, format name, date, folder, operator) or
  descriptive ("slides", "presentation", "deck").
  restrictiveness: restrictive ("only", "just", operator syntax), plain, or hedged ("I think", "maybe").
- A file-type or time word that is part of the subject (e.g. "word embeddings",
  "PDF parsing", "latest research") is NOT a constraint: put it in ambiguities
  with its possible readings, and keep it in topic_words.
"""

ENFORCEMENT = {"restrictive": "hard", "plain": "strict_preferred", "hedged": "soft"}


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold()).strip()


class OllamaPlannerAdapter:
    def __init__(self, model: str = "qwen3.5:4b", endpoint: str = "http://127.0.0.1:11434",
                 timeout_s: float = 30.0, seed: int = 42, cpu_only: bool = False,
                 apply_gate: bool = True, name: str | None = None):
        self.model, self.endpoint, self.timeout_s = model, endpoint.rstrip("/"), timeout_s
        self.seed, self.cpu_only, self.apply_gate = seed, cpu_only, apply_gate
        self.name = name or ("L1" if apply_gate else "L1-raw")
        self.pins = {"model": model, "digest": self._digest(), "endpoint": self.endpoint,
                     "prompt_version": PROMPT_VERSION, "seed": seed, "cpu_only": cpu_only,
                     "temperature": 0, "think": False, "gate": apply_gate}

    def _digest(self) -> str | None:
        try:
            with urllib.request.urlopen(f"{self.endpoint}/api/tags", timeout=5) as response:
                for entry in json.loads(response.read()).get("models", []):
                    if entry.get("name") == self.model:
                        return entry.get("digest")
        except (OSError, ValueError):
            return None
        return None

    def _chat(self, system: str, user: str, schema: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        options: dict[str, Any] = {"temperature": 0, "seed": self.seed, "num_ctx": 4096}
        if self.cpu_only:
            options["num_gpu"] = 0
        payload = {"model": self.model, "stream": False, "think": False, "format": schema,
                   "options": options, "keep_alive": "10m",
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        request = urllib.request.Request(f"{self.endpoint}/api/chat", data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
            body = json.loads(response.read())
        try:
            content = json.loads(body["message"]["content"])
        except (KeyError, TypeError, json.JSONDecodeError) as error:
            raise ValueError(f"invalid model output: {error}") from error
        meta = {k: body.get(k) for k in ("total_duration", "load_duration", "prompt_eval_count",
                                         "prompt_eval_duration", "eval_count", "eval_duration")}
        return content, meta

    def plan(self, query: str, reference_time: datetime) -> dict[str, Any]:
        content, meta = self._chat(SYSTEM_PROMPT, f"Reference date: {reference_time.date()}\nQuery: {query}",
                                   PLAN_SCHEMA)
        if not isinstance(content, dict) or not all(k in content for k in PLAN_SCHEMA["required"]):
            raise ValueError("model output misses required fields")
        normalised_query = _normalise(query)
        constraints, dropped = [], 0
        for item in content.get("constraints", []):
            span = _normalise(str(item.get("span", "")))
            grounded = bool(span) and span in normalised_query
            if self.apply_gate:
                if not grounded or item.get("field") not in FIELDS:
                    dropped += 1
                    continue
                enforcement = ENFORCEMENT.get(item.get("restrictiveness"), "soft")
            else:
                enforcement = "hard"  # L1-raw: what an ungated self-query planner would do
            constraints.append({**item, "enforcement": enforcement, "grounded": grounded})
        quoted = [q for q in content.get("quoted_phrases", []) if _normalise(q) in normalised_query]
        return {
            "topic_tokens": [w.casefold() for w in content.get("topic_words", [])],
            "quoted_phrases": quoted,
            "constraints": constraints,
            "ambiguities": content.get("ambiguities", []),
            "unsupported_constraints_dropped": dropped,
            "_meta": meta,
        }

    def adjudicate(self, query: str, span: str, readings: list[str]) -> str:
        """H1: choose one reading for one ambiguous span, or 'unclear'."""
        options = list(readings) + ["unclear"]
        schema = {"type": "object", "properties": {"answer": {"type": "string", "enum": options}},
                  "required": ["answer"]}
        question = (f"Query: {query}\nIn this query, what does \"{span}\" mean? "
                    f"Answer with one of: {', '.join(options)}.")
        content, _ = self._chat("Answer with JSON only.", question, schema)
        answer = content.get("answer") if isinstance(content, dict) else None
        if answer not in options:
            raise ValueError(f"answer {answer!r} not in {options}")
        return answer
