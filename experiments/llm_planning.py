from dataclasses import asdict
from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import re
import time
from typing import Any
import unicodedata
import urllib.error
import urllib.request

from experiments.legacy_plan import (
    IdentityKind,
    IdentityProbe,
    ImpliedSort,
    MetadataConfidence,
    MetadataEnforcement,
    MetadataPrecision,
    MetadataPredicate,
    SearchMode,
    SearchQueryPlan,
    normalize_filename_key,
    normalize_path_key,
    normalize_stem_key,
)

logger = logging.getLogger(__name__)

# Abstract, dense, grounded system prompt without specific filename/date examples
LLM_PLANNER_SYSTEM_PROMPT = """You are Syami's query planner. Syami is a local-first file retrieval system.
Convert natural-language memory queries into a structured SearchQueryPlan JSON.
Downstream retrieval uses deterministic SQL and vector matching.

CRITICAL GROUNDING RULES:
1. TOPICAL AND SEMANTIC TEXT:
   - Extract core topic keywords into topical_text.
   - STRIP command prefixes ("find", "search for", "can you find", "locate", "show me") and conversational scaffolding ("the document in which I studied", "notes about", "explaining how", "in which content was about").
   - Do NOT include quoted phrases in topical_text unless there are no other topic keywords.
   - semantic_text MUST match topical_text, EXCEPT for pure identity queries where both topical_text and semantic_text must be null.

2. QUOTED PHRASES:
   - Extract words enclosed in literal quotation marks ONLY. Strip the quotes.
   - If the query has NO quotation marks, quoted_phrases MUST be empty [].

3. IDENTITY PROBES:
   - Extract ONLY if the user explicitly names a specific filename with extension, a file path, or distinctive identifier code.
   - Probe values MUST be exact substrings from the user query.
   - If the user names a filename (e.g. ending in .pdf, .docx, .md, .txt), extract kind="filename". Do NOT include commands like "Find the file named".
   - If the user gives a file path with slashes/colons, extract kind="path".
   - NEVER extract ordinary topic words (e.g. "transformers", "multithreading", "deadlocks") as identity probes.
   - NEVER extract quoted content phrases as identity probes.
   - If no specific filename or path is mentioned, identity_probes MUST be empty [].

4. METADATA PREDICATES:
   - NEVER GUESS METADATA. Only extract metadata explicitly stated in the query.
   - "extension": ONLY if the user stated a file-type container for the document itself (e.g. "PDFs about Java", "Word document", "only PDFs"). If a file-type word is part of the topic being discussed (e.g. "notes about PDF formatting", "document about PDF parsing"), keep it in topical_text and NEVER add an extension predicate! NEVER assume "notes" means .pdf or any extension!
   - "modified_at" / "created_at": ONLY if the user stated date or relative time clues (e.g. "yesterday", "last week", "today"). NEVER invent dates!
   - "size": ONLY if the user stated size clues (e.g. "large", "small", "MB", "KB").
   - "path_prefix": ONLY if the user stated an explicit folder/directory (e.g. "in folder X", "inside directory Y"). NEVER treat ordinary words like "notes" or "document" as a path_prefix!
   - Confidence/Enforcement:
     * "high" / "mandatory": strictly stated ("only PDFs", "strictly docx").
     * "medium" / "strict_preferred": standard unhedged mention ("PDF about topic").
     * "low" / "soft_only": hedged or uncertain ("I think it was a Word document").

5. MODE & IMPLIED SORT:
   - mode="identity_dominant": query is purely a filename or path with no separate topic. topical_text and semantic_text MUST be null.
   - mode="metadata_dominant": query has only metadata predicates with no topic or quotes.
   - mode="recent": explicit recent browsing ("recent files").
   - mode="standard": normal search.
   - implied_sort: "relevance" (standard), "recency" (recent/date queries), "size" (size queries), or null.

6. DIAGNOSTICS:
   - If relative time cannot be resolved (e.g. "last semester", "a while ago"), record: "Unresolved temporal reference: '<phrase>'". Do not invent date bounds.
   - If query is empty, record: "Empty search query" and set topical_text=null, semantic_text=null.
   - Otherwise leave diagnostics empty [].
"""

# Abstract correction prompt without specific filename/date examples to prevent prompt leakage
LLM_CORRECTION_SYSTEM_PROMPT = """You are Syami's query plan reviewer.
Review the preliminary deterministic plan against the user query.

GROUNDING & REVIEW RULES:
1. Grounding Invariant: Every probe, phrase, and metadata filter MUST be explicitly supported by the user query text.
   - NEVER invent file extensions if the user didn't mention a file type. If the proposal has an extension not in the query, remove it!
   - NEVER invent dates if the user didn't mention time. If the proposal has dates not in the query, remove it!
   - NEVER invent filenames or paths not in the user query!
2. Fix broken filenames or paths: If a filename with extension or path contains spaces, ensure the identity probe captures the complete name without leading command words.
3. Fix conversational filler: Strip conversational phrases like "Can you find the document in which I studied" from topical_text.
4. Quoted phrases: Must contain only phrases enclosed in literal quotation marks in the query. Do NOT treat content quotes as filenames.
5. Mode consistency: If pure filename/path, mode="identity_dominant" and topical_text=null, semantic_text=null.
Return the complete, corrected SearchQueryPlan JSON.
"""

PLAN_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "original_text": {"type": "string"},
        "normalized_text": {"type": "string"},
        "topical_text": {"type": ["string", "null"]},
        "semantic_text": {"type": ["string", "null"]},
        "quoted_phrases": {
            "type": "array",
            "items": {"type": "string"}
        },
        "identity_probes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "raw_value": {"type": "string"},
                    "normalized_value": {"type": "string"},
                    "kind": {
                        "type": "string",
                        "enum": ["path", "filename", "stem", "identifier_sequence"]
                    },
                    "specificity": {"type": "number"},
                    "origin": {"type": "string"}
                },
                "required": ["raw_value", "kind"]
            }
        },
        "metadata_predicates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "field": {
                        "type": "string",
                        "enum": ["extension", "modified_at", "created_at", "size", "path_prefix"]
                    },
                    "operator": {
                        "type": "string",
                        "enum": ["eq", "gte", "lte", "between", "contains"]
                    },
                    "canonical_value": {
                        "type": ["string", "number", "array"]
                    },
                    "confidence": {
                        "type": "string",
                        "enum": ["high", "medium", "low"]
                    },
                    "enforcement": {
                        "type": "string",
                        "enum": ["mandatory", "strict_preferred", "soft_only"]
                    },
                    "precision": {
                        "type": "string",
                        "enum": ["exact", "range", "fuzzy", "set"]
                    },
                    "raw_text": {"type": ["string", "null"]}
                },
                "required": ["field", "operator", "canonical_value", "confidence", "enforcement"]
            }
        },
        "mode": {
            "type": "string",
            "enum": ["standard", "identity_dominant", "metadata_dominant", "recent"]
        },
        "implied_sort": {
            "type": ["string", "null"],
            "enum": ["relevance", "recency", "size", None]
        },
        "diagnostics": {
            "type": "array",
            "items": {"type": "string"}
        }
    },
    "required": [
        "original_text",
        "normalized_text",
        "topical_text",
        "semantic_text",
        "quoted_phrases",
        "identity_probes",
        "metadata_predicates",
        "mode",
        "implied_sort",
        "diagnostics"
    ]
}


class GroundingValidator:
    """
    Deterministic validator that guarantees the LLM plan is strictly grounded
    in the user query, preventing speculative hallucinations from becoming hard filters.
    """

    EXTENSION_CUES = {
        ".pdf": r"\b(?:pdfs?|\.pdf)\b",
        ".docx": r"\b(?:docx?|\.docx?|word(?:\s+documents?|\s+docs?)?)\b",
        ".pptx": r"\b(?:pptx?|\.pptx?|powerpoint|presentations?|slides?)\b",
        ".txt": r"\b(?:txt|\.txt|text(?:\s+files?)?)\b",
        ".md": r"\b(?:md|\.md|markdown)\b",
        ".py": r"\b(?:py|\.py|python(?:\s+files?|\s+scripts?)?)\b",
        ".xlsx": r"\b(?:xlsx?|\.xlsx?|excel|spreadsheets?|sheets?)\b",
        ".csv": r"\b(?:csv|\.csv)\b",
        ".html": r"\b(?:html?|\.html?|webpages?)\b",
        ".json": r"\b(?:json|\.json)\b",
        ".zip": r"\b(?:zip|\.zip)\b",
    }

    RESOLVABLE_TEMPORAL_CUES = re.compile(
        r"\b(?:today|yesterday|this\s+week|last\s+week|this\s+month|last\s+year|this\s+year|202\d)\b",
        re.IGNORECASE,
    )

    UNRESOLVED_TEMPORAL_PATTERNS = [
        r"\blast\s+semester\b",
        r"\bthis\s+semester\b",
        r"\ba\s+while\s+ago\b",
        r"\bback\s+then\b",
        r"\bwhen\s+i\s+was\s+in\s+[a-zA-Z0-9_\s]+\b",
        r"\bfew\s+(?:days|weeks|months|years)\s+back\b",
        r"\bsome\s+time\s+ago\b",
        r"\bearlier\b",
    ]

    SIZE_CUES = re.compile(
        r"\b(?:size|large|big|small|tiny|huge|kb|mb|gb|bytes?|>|<|>=|<=)\b",
        re.IGNORECASE,
    )

    FOLDER_CUES = re.compile(
        r"\b(?:folder|directory|dir|in|inside|under)\b",
        re.IGNORECASE,
    )

    HEDGING_PATTERNS = [
        r"\bi\s+think(?:\s+it\s+was)?\b",
        r"\bmaybe\b",
        r"\bprobably\b",
        r"\bperhaps\b",
        r"\bmight\s+be\b",
        r"\bcould\s+be\b",
        r"\bsomething\s+like\b",
        r"\bsomething\s+about\b",
        r"\baround\b",
    ]

    MANDATORY_PATTERNS = [
        r"\b(?:only|strictly|just)\b",
    ]

    GENERIC_FOLDER_WORDS = {
        "folder", "directory", "dir", "documents", "document", "notes", "file", "files", "path"
    }

    GENERIC_ENTITIES = {
        "file", "files", "document", "documents", "notes", "all", "any",
        "show", "find", "search", "get", "locate", "item", "items", "and", "or",
        "containing", "about", "which", "content"
    }

    COMMAND_PREFIX_PATTERN = re.compile(
        r"^(?:find\s+(?:me\s+)?|search\s+(?:for\s+)?|look\s+(?:for\s+)?|show\s+(?:me\s+)?|locate\s+|get\s+(?:me\s+)?|where\s+is\s+|can\s+you\s+find\s+(?:the\s+)?)",
        re.IGNORECASE,
    )

    KNOWN_EXTENSIONS = {
        ".pdf", ".docx", ".doc", ".pptx", ".ppt", ".txt", ".md", ".py", ".csv", ".xlsx", ".json", ".html", ".zip"
    }

    TOPICAL_PRECEDING = re.compile(
        r"\b(?:about|regarding|discussing|explaining|on|studying|learning|covering|into)\s+(?:[\w\-]+\s+){0,2}$",
        re.IGNORECASE,
    )

    TOPICAL_FOLLOWING = re.compile(
        r"^\s+(?:formatting|parsing|parser|readers?|generation|generating|creation|tools?|manipulation|viewers?|editors?|converters?|conversion|libraries|library|specs?|specification|standards?|development|code|programming|apis?|design|skills?|syntax)\b",
        re.IGNORECASE,
    )

    @classmethod
    def validate_plan(
        cls,
        raw_query: str,
        plan: SearchQueryPlan,
    ) -> tuple[SearchQueryPlan, list[str]]:
        """
        Filters out any probe, predicate, or mode assumption that is ungrounded in raw_query.
        Returns the validated plan and a list of applied corrections/diagnostics.
        """
        corrections: list[str] = []

        # Normalize smart quotes for consistent regex matching
        q_norm = unicodedata.normalize("NFKC", raw_query)
        for ch in ('\u201c', '\u201d', '\u201e', '\u201f', '\u00ab', '\u00bb'):
            q_norm = q_norm.replace(ch, '"')
        for ch in ('\u2018', '\u2019', '\u201a', '\u201b', '`', '\u00b4'):
            q_norm = q_norm.replace(ch, "'")
        q_lower = q_norm.lower()

        # Check for unresolved temporal references
        unresolved_temporal = []
        for pat in cls.UNRESOLVED_TEMPORAL_PATTERNS:
            match = re.search(pat, q_lower)
            if match:
                ref_text = match.group(0)
                unresolved_temporal.append(ref_text)
                corrections.append(f"Unresolved temporal reference: '{ref_text}'")

        # Check hedging and mandatory phrasing
        is_hedged_query = any(re.search(pat, q_lower) for pat in cls.HEDGING_PATTERNS)
        is_explicitly_mandatory = any(re.search(pat, q_lower) for pat in cls.MANDATORY_PATTERNS)

        # 1. Ground metadata predicates
        validated_predicates: list[MetadataPredicate] = []
        for pred in plan.metadata_predicates:
            field = pred.field
            val = pred.canonical_value

            if field == "extension":
                ext_str = str(val).lower() if val else ""
                dotted_ext = ext_str if ext_str.startswith(".") else f".{ext_str}"
                pattern = cls.EXTENSION_CUES.get(dotted_ext) or cls.EXTENSION_CUES.get(ext_str)

                has_cue = False
                matched_span = None
                if pattern:
                    m = re.search(pattern, q_lower)
                    if m:
                        has_cue = True
                        matched_span = m.span()
                elif dotted_ext in cls.KNOWN_EXTENSIONS:
                    raw_ext = ext_str.lstrip(".")
                    m = re.search(rf"\b(?:{re.escape(dotted_ext)}|{re.escape(raw_ext)})\b", q_lower)
                    if m:
                        has_cue = True
                        matched_span = m.span()

                # Disambiguate file-type words used as topic from container requests
                if has_cue and matched_span:
                    start, end = matched_span
                    preceding = q_lower[:start]
                    following = q_lower[end:]

                    is_preceded_by_topic_marker = bool(cls.TOPICAL_PRECEDING.search(preceding))
                    is_followed_by_topic_modifier = bool(cls.TOPICAL_FOLLOWING.search(following))

                    # 1. Preceded by about/on/regarding AND followed by topic noun/gerund (e.g. "about PDF formatting")
                    if is_preceded_by_topic_marker and is_followed_by_topic_modifier:
                        msg = f"Dropped topical mention of '{val}' incorrectly labeled as extension predicate"
                        corrections.append(msg)
                        logger.warning(msg)
                        continue

                    # 2. Conflicting secondary extension when primary container already identified (e.g. Word doc about PDF parsing)
                    has_prior_container = any(
                        p.field == "extension" and p.canonical_value != dotted_ext for p in validated_predicates
                    )
                    if has_prior_container and is_preceded_by_topic_marker:
                        msg = f"Dropped topical mention of '{val}' conflicting with container extension"
                        corrections.append(msg)
                        logger.warning(msg)
                        continue

                if has_cue:
                    if dotted_ext in cls.KNOWN_EXTENSIONS:
                        pred.canonical_value = dotted_ext
                    validated_predicates.append(pred)
                else:
                    msg = f"Dropped ungrounded extension predicate: '{val}' (not in query or invalid file extension)"
                    corrections.append(msg)
                    logger.warning(msg)

            elif field in {"modified_at", "created_at"}:
                if unresolved_temporal:
                    msg = f"Dropped ungrounded date predicate on field '{field}' (unresolved temporal reference in query)"
                    corrections.append(msg)
                    logger.warning(msg)
                elif cls.RESOLVABLE_TEMPORAL_CUES.search(q_lower):
                    validated_predicates.append(pred)
                else:
                    msg = f"Dropped ungrounded date predicate on field '{field}' (no temporal cues in query)"
                    corrections.append(msg)
                    logger.warning(msg)

            elif field == "size":
                if cls.SIZE_CUES.search(q_lower):
                    validated_predicates.append(pred)
                else:
                    msg = f"Dropped ungrounded size predicate '{pred.operator} {val}' (no size cues in query)"
                    corrections.append(msg)
                    logger.warning(msg)

            elif field == "path_prefix":
                folder_val = str(val).strip().strip("'\"").lower() if val else ""
                if not folder_val or folder_val in cls.GENERIC_FOLDER_WORDS or len(folder_val) < 2:
                    msg = f"Dropped generic folder word '{val}' incorrectly used as path_prefix"
                    corrections.append(msg)
                    logger.warning(msg)
                    continue

                has_separator = any(s in folder_val for s in ["/", "\\"])
                has_folder_context = bool(
                    re.search(rf"\b(?:in|inside|under|folder|directory|dir)\s+(?:\w+\s+){{0,3}}{re.escape(folder_val)}\b", q_lower)
                    or re.search(rf"\b{re.escape(folder_val)}\s+(?:folder|directory|dir)\b", q_lower)
                )
                if has_separator or has_folder_context:
                    validated_predicates.append(pred)
                else:
                    msg = f"Dropped ungrounded folder predicate '{val}' (no folder context in query)"
                    corrections.append(msg)
                    logger.warning(msg)
            else:
                validated_predicates.append(pred)

        # Calibrate confidence and enforcement to prevent unsupported restrictive filters
        for pred in validated_predicates:
            if is_hedged_query:
                pred.confidence = MetadataConfidence.LOW
                pred.enforcement = MetadataEnforcement.SOFT_ONLY
            elif pred.enforcement == MetadataEnforcement.MANDATORY and not is_explicitly_mandatory:
                pred.enforcement = MetadataEnforcement.STRICT_PREFERRED

        # 2. Ground identity probes
        validated_probes: list[IdentityProbe] = []
        for probe in plan.identity_probes:
            raw_val = probe.raw_value.strip().strip("'\"")
            raw_val_lower = raw_val.lower()

            # A. Must appear in query text
            if raw_val_lower not in q_lower:
                msg = f"Dropped hallucinated identity probe '{raw_val}' (not in query text)"
                corrections.append(msg)
                logger.warning(msg)
                continue

            p_suffix = Path(raw_val).suffix.lower()

            # B. Common generic words without extension must NOT be identity probes
            if raw_val_lower in cls.GENERIC_ENTITIES and p_suffix not in cls.KNOWN_EXTENSIONS:
                msg = f"Dropped generic entity '{raw_val}' incorrectly labeled as identity probe"
                corrections.append(msg)
                logger.warning(msg)
                continue

            # C. Quoted content clues must NOT be converted to filenames unless they have file extension
            if any(raw_val_lower == qp.lower() for qp in plan.quoted_phrases):
                if p_suffix not in cls.KNOWN_EXTENSIONS and not any(sep in raw_val for sep in ["/", "\\"]):
                    msg = f"Dropped quoted content phrase '{raw_val}' from identity probes (belongs in quoted_phrases)"
                    corrections.append(msg)
                    logger.warning(msg)
                    continue

            # D. Filename probe must have extension or explicit file naming wording
            if probe.kind == IdentityKind.FILENAME:
                has_file_wording = bool(re.search(rf"\b(?:file|named|called)\s+[\"']?{re.escape(raw_val)}\b", raw_query, re.IGNORECASE))
                if p_suffix not in cls.KNOWN_EXTENSIONS and not has_file_wording:
                    msg = f"Dropped generic word '{raw_val}' incorrectly labeled as filename probe"
                    corrections.append(msg)
                    logger.warning(msg)
                    continue

            # E. Path probe must contain path separators
            if probe.kind == IdentityKind.PATH:
                if not any(sep in raw_val for sep in ["/", "\\", ":"]):
                    msg = f"Dropped path probe '{raw_val}' lacking path separators"
                    corrections.append(msg)
                    logger.warning(msg)
                    continue

            # F. Stem probe must not be a generic common topic word
            if probe.kind == IdentityKind.STEM:
                has_valid_fn_or_path = any(
                    vp.kind in {IdentityKind.FILENAME, IdentityKind.PATH}
                    for vp in validated_probes
                )
                is_distinctive = bool(re.search(r"[_\-0-9]", raw_val))
                if not has_valid_fn_or_path and not is_distinctive:
                    msg = f"Dropped generic word '{raw_val}' incorrectly labeled as stem probe"
                    corrections.append(msg)
                    logger.warning(msg)
                    continue

            validated_probes.append(probe)

        # 3. Ground quoted phrases (must be enclosed in quotation marks in normalized query)
        validated_quoted: list[str] = []
        raw_quotes = re.findall(r'["\']([^"\']+)["\']', q_norm)
        raw_quotes_lower = {q.strip().lower() for q in raw_quotes}
        for qp in plan.quoted_phrases:
            if qp.strip().lower() in raw_quotes_lower:
                validated_quoted.append(qp)
            else:
                msg = f"Dropped ungrounded quoted_phrase '{qp}' (not enclosed in quotation marks in user query)"
                corrections.append(msg)
                logger.warning(msg)

        # 4. Ground mode consistency
        mode = plan.mode
        topical = plan.topical_text
        semantic = plan.semantic_text

        if mode == SearchMode.IDENTITY_DOMINANT:
            if not validated_probes:
                mode = SearchMode.STANDARD
                corrections.append("Reverted mode from identity_dominant to standard (no valid identity probes)")
            else:
                topical = None
                semantic = None

        if mode == SearchMode.METADATA_DOMINANT:
            if not validated_predicates:
                mode = SearchMode.STANDARD
                corrections.append("Reverted mode from metadata_dominant to standard (no valid metadata predicates)")

        if mode == SearchMode.RECENT:
            has_recency = bool(re.search(r"\b(?:recent|latest|recently)\b", q_lower))
            if not has_recency:
                mode = SearchMode.STANDARD
                corrections.append("Reverted mode from recent to standard (no recency cues in query)")

        # 5. Ground implied sort consistency
        implied_sort = plan.implied_sort
        if implied_sort == ImpliedSort.SIZE and not cls.SIZE_CUES.search(q_lower):
            implied_sort = ImpliedSort.RELEVANCE
            corrections.append("Reverted implied_sort from size to relevance (no size cues in query)")
        elif implied_sort == ImpliedSort.RECENCY:
            has_recency = bool(cls.RESOLVABLE_TEMPORAL_CUES.search(q_lower) or re.search(r"\b(?:recent|latest|recently)\b", q_lower))
            if not has_recency:
                implied_sort = ImpliedSort.RELEVANCE
                corrections.append("Reverted implied_sort from recency to relevance (no recency cues in query)")

        # 6. Ensure topic extraction does not leave the query completely empty
        if mode == SearchMode.STANDARD:
            if not topical or not str(topical).strip():
                if not validated_probes and not validated_quoted:
                    # Fallback: strip command prefixes and use clean query text
                    cleaned = cls.COMMAND_PREFIX_PATTERN.sub("", raw_query).strip()
                    topical = cleaned if cleaned else raw_query.strip()
                    semantic = topical
                    corrections.append(f"Restored fallback topical_text '{topical}' to prevent empty query")

        all_diagnostics = list(plan.diagnostics)
        all_diagnostics.extend(corrections)

        validated_plan = SearchQueryPlan(
            original_text=raw_query,
            normalized_text=unicodedata.normalize("NFKC", raw_query).strip(),
            topical_text=topical,
            semantic_text=semantic,
            quoted_phrases=validated_quoted,
            identity_probes=validated_probes,
            metadata_predicates=validated_predicates,
            mode=mode,
            implied_sort=implied_sort,
            diagnostics=all_diagnostics,
        )

        return validated_plan, corrections


class LLMQueryPlanner:
    """
    Experimental LLM Query Planner using local Ollama (e.g. Qwen3.5 4B).
    Supports LLM-only planning and deterministic-proposal correction with
    strict GroundingValidator enforcement.
    """

    def __init__(
        self,
        model: str = "qwen3.5:4b",
        endpoint: str = "http://localhost:11434",
        timeout: float = 40.0,
        reference_time: float | None = None,
    ):
        self.model = model
        self.endpoint = endpoint.rstrip("/")
        self.timeout = timeout
        self.reference_time = reference_time

    def check_health(self) -> dict[str, Any]:
        """Check if Ollama server is running and the target model is available."""
        try:
            url = f"{self.endpoint}/api/tags"
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name") for m in data.get("models", [])]
                is_available = any(self.model in m for m in models)
                return {
                    "healthy": True,
                    "available_models": models,
                    "target_model_available": is_available,
                }
        except Exception as e:
            return {
                "healthy": False,
                "error": str(e),
                "target_model_available": False,
            }

    def _call_ollama(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        """Call Ollama chat API statelessly with thinking disabled and schema constraint."""
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "think": False,
            "format": PLAN_JSON_SCHEMA,
            "options": {
                "temperature": 0.0,
            },
        }

        url = f"{self.endpoint}/api/chat"
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )

        start_time = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw_bytes = resp.read()
                elapsed = time.perf_counter() - start_time
                res = json.loads(raw_bytes.decode("utf-8"))

                content = res.get("message", {}).get("content", "")
                parsed_json = json.loads(content)

                metrics = {
                    "latency_sec": elapsed,
                    "latency_ms": elapsed * 1000,
                    "total_duration_ms": res.get("total_duration", 0) / 1e6,
                    "load_duration_ms": res.get("load_duration", 0) / 1e6,
                    "prompt_eval_count": res.get("prompt_eval_count", 0),
                    "eval_count": res.get("eval_count", 0),
                    "eval_duration_ms": res.get("eval_duration", 0) / 1e6,
                    "raw_content": content,
                    "success": True,
                    "error": None,
                }
                return parsed_json, metrics
        except Exception as e:
            elapsed = time.perf_counter() - start_time
            return None, {
                "latency_sec": elapsed,
                "latency_ms": elapsed * 1000,
                "success": False,
                "error": f"{type(e).__name__}: {str(e)}",
            }

    def validate_and_hydrate(
        self,
        data: dict[str, Any],
        raw_query: str,
        apply_grounding: bool = True,
    ) -> tuple[SearchQueryPlan, list[str]]:
        """
        Validate and convert the LLM dictionary into a domain SearchQueryPlan,
        and optionally run GroundingValidator.
        """
        probes: list[IdentityProbe] = []
        for p in data.get("identity_probes", []):
            try:
                kind = IdentityKind(p.get("kind", "stem"))
            except ValueError:
                kind = IdentityKind.STEM

            raw_val = p.get("raw_value", "").strip()
            norm_val = p.get("normalized_value", "").strip()
            if not norm_val and raw_val:
                if kind == IdentityKind.PATH:
                    norm_val = normalize_path_key(raw_val)
                elif kind == IdentityKind.FILENAME:
                    norm_val = normalize_filename_key(raw_val)
                else:
                    norm_val = normalize_stem_key(raw_val)

            if raw_val:
                probes.append(
                    IdentityProbe(
                        raw_value=raw_val,
                        normalized_value=norm_val,
                        kind=kind,
                        specificity=float(p.get("specificity", 1.0)),
                        origin=p.get("origin", "llm_planner"),
                    )
                )

        predicates: list[MetadataPredicate] = []
        for mp in data.get("metadata_predicates", []):
            field_name = mp.get("field")
            if field_name not in {"extension", "modified_at", "created_at", "size", "path_prefix"}:
                continue

            op = mp.get("operator", "eq")
            canon_val = mp.get("canonical_value")

            try:
                conf = MetadataConfidence(mp.get("confidence", "medium"))
            except ValueError:
                conf = MetadataConfidence.MEDIUM

            try:
                enf = MetadataEnforcement(mp.get("enforcement", "strict_preferred"))
            except ValueError:
                enf = MetadataEnforcement.STRICT_PREFERRED

            try:
                prec = MetadataPrecision(mp.get("precision", "exact"))
            except ValueError:
                prec = MetadataPrecision.EXACT

            predicates.append(
                MetadataPredicate(
                    field=field_name,
                    operator=op,
                    canonical_value=canon_val,
                    confidence=conf,
                    enforcement=enf,
                    precision=prec,
                    raw_text=mp.get("raw_text"),
                )
            )

        quoted = []
        seen = set()
        for q in data.get("quoted_phrases", []):
            q_clean = q.strip().strip("'\"")
            if q_clean and q_clean.casefold() not in seen:
                seen.add(q_clean.casefold())
                quoted.append(q_clean)

        try:
            mode = SearchMode(data.get("mode", "standard"))
        except ValueError:
            mode = SearchMode.STANDARD

        implied_sort = None
        sort_str = data.get("implied_sort")
        if sort_str:
            try:
                implied_sort = ImpliedSort(sort_str)
            except ValueError:
                implied_sort = None

        topical = data.get("topical_text")
        semantic = data.get("semantic_text")
        if mode == SearchMode.IDENTITY_DOMINANT:
            topical = None
            semantic = None

        initial_plan = SearchQueryPlan(
            original_text=raw_query,
            normalized_text=data.get("normalized_text", raw_query),
            topical_text=topical,
            semantic_text=semantic,
            quoted_phrases=quoted,
            identity_probes=probes,
            metadata_predicates=predicates,
            mode=mode,
            implied_sort=implied_sort,
            diagnostics=data.get("diagnostics", []),
        )

        if apply_grounding:
            return GroundingValidator.validate_plan(raw_query, initial_plan)
        return initial_plan, []

    def plan_llm_only(
        self,
        raw_query: str,
        apply_grounding: bool = True,
    ) -> tuple[SearchQueryPlan | None, dict[str, Any]]:
        """Approach B: Grounded LLM-only planning from raw query."""
        user_prompt = f"User query:\n{raw_query}"
        data, metrics = self._call_ollama(LLM_PLANNER_SYSTEM_PROMPT, user_prompt)
        if not data:
            return None, metrics

        try:
            plan, corrections = self.validate_and_hydrate(data, raw_query, apply_grounding=apply_grounding)
            metrics["validation_passed"] = True
            metrics["grounding_corrections"] = corrections
            return plan, metrics
        except Exception as e:
            metrics["validation_passed"] = False
            metrics["error"] = f"Validation failed: {str(e)}"
            return None, metrics

    def plan_correction(
        self,
        raw_query: str,
        proposal: SearchQueryPlan,
        apply_grounding: bool = True,
    ) -> tuple[SearchQueryPlan | None, dict[str, Any]]:
        """Approach C: Grounded review and correction of deterministic proposal."""
        proposal_dict = {
            "topical_text": proposal.topical_text,
            "semantic_text": proposal.semantic_text,
            "quoted_phrases": proposal.quoted_phrases,
            "identity_probes": [
                {
                    "raw_value": ip.raw_value,
                    "kind": ip.kind.value,
                }
                for ip in proposal.identity_probes
            ],
            "metadata_predicates": [
                {
                    "field": mp.field,
                    "operator": mp.operator,
                    "canonical_value": mp.canonical_value,
                    "confidence": mp.confidence.value,
                    "enforcement": mp.enforcement.value,
                }
                for mp in proposal.metadata_predicates
            ],
            "mode": proposal.mode.value,
            "diagnostics": proposal.diagnostics,
        }

        user_prompt = (
            f"User query:\n{raw_query}\n\n"
            f"Preliminary deterministic proposal:\n"
            f"{json.dumps(proposal_dict, indent=2)}\n\n"
            f"Review against the user query. Remove any ungrounded fields, fix truncated names with spaces, and output the final SearchQueryPlan JSON."
        )

        data, metrics = self._call_ollama(LLM_CORRECTION_SYSTEM_PROMPT, user_prompt)
        if not data:
            return None, metrics

        try:
            plan, corrections = self.validate_and_hydrate(data, raw_query, apply_grounding=apply_grounding)
            metrics["validation_passed"] = True
            metrics["grounding_corrections"] = corrections
            return plan, metrics
        except Exception as e:
            metrics["validation_passed"] = False
            metrics["error"] = f"Validation failed: {str(e)}"
            return None, metrics
