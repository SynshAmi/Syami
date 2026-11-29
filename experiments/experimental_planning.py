from datetime import datetime, timedelta
import os
from pathlib import Path
import re
from typing import Any
import unicodedata

from syami.application.search.planning import QueryPlanner
from syami.domain.search import (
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


class ExperimentalQueryPlanner(QueryPlanner):
    """
    Experimental deterministic query planner evaluating targeted fixes:
    A. Multiword filenames and Windows paths with spaces.
    B. Natural-language folder references ('inside my college projects folder').
    C. Conversational scaffolding stripping ('Can you find...', 'in which I studied...', 'I used...').
    D. Qualitative size language ('large PDFs' -> soft size predicate, without misclassifying 'large language models').

    This planner is strictly isolated for evaluation and does not modify production QueryPlanner.
    """

    EXTENDED_COMMAND_PREFIXES = [
        r"^(?:can\s+you\s+(?:please\s+)?|could\s+you\s+(?:please\s+)?|please\s+|help\s+me\s+(?:to\s+)?|i(?:'m|\s+am)\s+looking\s+for\s+)?(?:find\s+(?:me\s+)?|search\s+(?:for\s+)?|look\s+(?:for\s+)?|show\s+(?:me\s+)?|locate\s+|get\s+(?:me\s+)?|where\s+is\s+|open\s+)",
    ]

    # Multiword patterns placed before single-token patterns to prevent premature token stripping
    EXTENDED_CONVERSATIONAL_SCAFFOLDING = [
        r"\bin\s+which\s+(?:the\s+)?content\s+was\s+about\b",
        r"\bwhere\s+(?:the\s+)?content\s+was\s+about\b",
        r"\b(?:the\s+)?content\s+was\s+about\b",
        r"\b(?:the\s+)?content\s+is\s+about\b",
        r"\b(?:it\s+)?had\s+some\s+questions\s+about\b",
        r"\b(?:it\s+)?had\s+questions\s+about\b",
        r"\b(?:it\s+)?has\s+some\s+questions\s+about\b",
        r"\b(?:it\s+)?has\s+questions\s+about\b",
        r"\bsome\s+questions\s+about\b",
        r"\bquestions\s+about\b",
        r"\bquestions\s+like\b",
        r"\btopics\s+like\b",
        r"\b(?:it\s+)?mentions\b",
        r"\b(?:it\s+)?discusses\b",
        r"\b(?:it\s+)?talks\s+about\b",
        r"\bthe\s+one\s+(?:containing|about|with|discussing|mentioning)\b",
        r"\b(?:in\s+which|where)\s+(?:i|we)\s+(?:studied|worked\s+on|learned|wrote|read\s+about|looked\s+at)\b",
        r"\b(?:that|which)?\s*(?:i|we)\s+(?:used|studied|wrote|created|worked\s+on|learned)\b",
        r"\b(?:a\s+|the\s+)?section\s+about\b",
        r"\bwhich\s+contains\b",
        r"\bwhich\s+has\b",
        r"\bcontaining\b",
        r"\bwith\s+questions\b",
    ]

    EXTENDED_SCAFFOLDING_WORDS = [
        r"\babout\b",
        r"\bon\b",
        r"\bregarding\b",
        r"\bdiscussing\b",
        r"\brelated\s+to\b",
        r"\bmentioning\b",
        r"\bcontaining\b",
        r"\bwith\b",
        r"\bfor\b",
        r"\bthe\b",
        r"\ba\b",
        r"\ban\b",
        r"\bmy\b",
        r"\bour\b",
        r"\bfile\b",
        r"\bfiles\b",
        r"\bdocument\b",
        r"\bdocuments\b",
        r"\bnotes\b",
        r"\bwhich\b",
        r"\bhad\b",
        r"\bhas\b",
        r"\bhave\b",
        r"\bsome\b",
        r"\bit\b",
        r"\bwas\b",
        r"\bis\b",
        r"\band\b",
        r"\bor\b",
        r"\bwhere\b",
        r"\bfrom\b",
        r"\bcontent\b",
        # Conversational pronouns and scaffolding tokens
        r"\bi\b",
        r"\bme\b",
        r"\byou\b",
        r"\bwe\b",
        r"\bcan\b",
        r"\bcould\b",
        r"\bplease\b",
        r"\bnamed\b",
        r"\bcalled\b",
    ]

    BOUNDARY_WORDS = {
        "about", "on", "for", "in", "under", "inside", "with", "from",
        "regarding", "concerning", "and", "or", "but", "the", "a", "an",
        "my", "our", "this", "that", "file", "document", "notes",
        "find", "search", "locate", "show", "get", "open", "named", "called",
        "can", "you", "please", "help", "me", "where", "is", "which", "one",
    }

    def _extract_identity_probes(
        self,
        text: str,
        probes: list[IdentityProbe],
    ) -> str:
        ext_alternatives = "|".join(re.escape(ext) for ext in self.KNOWN_EXTENSIONS.keys())

        # 1. Windows path with spaces ending in known extension
        # e.g. C:\Users\Student\Documents\Java Notes.pdf
        win_path_ext_pattern = rf'([a-zA-Z]:[\\/][^<>:"|?*,\r\n]+?\.(?:{ext_alternatives}))\b'
        for match in list(re.finditer(win_path_ext_pattern, text, re.IGNORECASE)):
            raw_path = match.group(1).strip()
            norm_path = normalize_path_key(raw_path)
            probes.append(
                IdentityProbe(
                    raw_value=raw_path,
                    normalized_value=norm_path,
                    kind=IdentityKind.PATH,
                    source_span=match.span(1),
                    specificity=1.0,
                    origin="windows_path_with_spaces",
                )
            )
            p_obj = Path(raw_path)
            if p_obj.suffix:
                fn_key = normalize_filename_key(p_obj.name)
                stem_key = normalize_stem_key(p_obj.stem)
                probes.append(
                    IdentityProbe(
                        raw_value=p_obj.name,
                        normalized_value=fn_key,
                        kind=IdentityKind.FILENAME,
                        source_span=match.span(1),
                        specificity=0.95,
                        origin="windows_path_filename",
                    )
                )
                probes.append(
                    IdentityProbe(
                        raw_value=p_obj.stem,
                        normalized_value=stem_key,
                        kind=IdentityKind.STEM,
                        source_span=match.span(1),
                        specificity=0.9,
                        origin="windows_path_stem",
                    )
                )
            text = text[: match.start(1)] + " " + text[match.end(1) :]

        # 2. Standard paths without spaces (e.g. C:/path/file.pdf or folder/sub/file.txt)
        path_pattern = (
            r'(?:[a-zA-Z]:[\\/][^\s",\']+|[a-zA-Z0-9_.\-]+[\\/][a-zA-Z0-9_.\-\\/]+)'
        )
        for match in list(re.finditer(path_pattern, text)):
            raw_path = match.group(0)
            norm_path = normalize_path_key(raw_path)
            if not any(p.kind == IdentityKind.PATH and p.normalized_value == norm_path for p in probes):
                probes.append(
                    IdentityProbe(
                        raw_value=raw_path,
                        normalized_value=norm_path,
                        kind=IdentityKind.PATH,
                        source_span=match.span(),
                        specificity=1.0,
                        origin="path_token",
                    )
                )
                p_obj = Path(raw_path)
                if p_obj.suffix:
                    fn_key = normalize_filename_key(p_obj.name)
                    stem_key = normalize_stem_key(p_obj.stem)
                    probes.append(
                        IdentityProbe(
                            raw_value=p_obj.name,
                            normalized_value=fn_key,
                            kind=IdentityKind.FILENAME,
                            source_span=match.span(),
                            specificity=0.95,
                            origin="path_filename",
                        )
                    )
                    probes.append(
                        IdentityProbe(
                            raw_value=p_obj.stem,
                            normalized_value=stem_key,
                            kind=IdentityKind.STEM,
                            source_span=match.span(),
                            specificity=0.9,
                            origin="path_stem",
                        )
                    )
                text = text[: match.start()] + " " + text[match.end() :]

        # 3. Explicit filename marker: 'named <filename>' or 'file named <filename>'
        # e.g. 'Find the file named Sonique Backend Architecture.md'
        named_fn_pattern = (
            rf'\b(?:the\s+)?(?:file|document|script)\s+(?:named|called)\s+["\']?([a-zA-Z0-9_\- ]+?\.(?:{ext_alternatives}))["\']?\b|'
            rf'\b(?:named|called)\s+["\']?([a-zA-Z0-9_\- ]+?\.(?:{ext_alternatives}))["\']?\b'
        )
        for match in list(re.finditer(named_fn_pattern, text, re.IGNORECASE)):
            raw_fn = (match.group(1) or match.group(2)).strip()
            p_obj = Path(raw_fn)
            fn_key = normalize_filename_key(raw_fn)
            stem_key = normalize_stem_key(p_obj.stem)
            if not any(p.kind == IdentityKind.FILENAME and p.normalized_value == fn_key for p in probes):
                probes.append(
                    IdentityProbe(
                        raw_value=raw_fn,
                        normalized_value=fn_key,
                        kind=IdentityKind.FILENAME,
                        source_span=match.span(),
                        specificity=1.0,
                        origin="named_filename",
                    )
                )
                probes.append(
                    IdentityProbe(
                        raw_value=p_obj.stem,
                        normalized_value=stem_key,
                        kind=IdentityKind.STEM,
                        source_span=match.span(),
                        specificity=0.95,
                        origin="named_stem",
                    )
                )
            text = text[: match.start()] + " " + text[match.end() :]

        # 4. Whole-query Filename with spaces (e.g. "Transformers Notes.pdf" when not a path)
        trimmed_after_path = text.strip()
        if not ("/" in trimmed_after_path or "\\" in trimmed_after_path or (len(trimmed_after_path) > 1 and trimmed_after_path[1] == ":")):
            p_obj = Path(trimmed_after_path)
            if p_obj.suffix.lower().lstrip(".") in self.KNOWN_EXTENSIONS:
                words = trimmed_after_path.split()
                # If there are multiple words and any word before the filename token is a boundary/command word,
                # do NOT treat the entire sentence as a single filename. Defer to token-level extraction.
                has_sentence_boundary = len(words) > 1 and any(
                    w.strip(".,;:?!\"'").lower() in self.BOUNDARY_WORDS for w in words[:-1]
                )
                if not has_sentence_boundary:
                    fn_norm = normalize_filename_key(trimmed_after_path)
                    stem_norm = normalize_stem_key(p_obj.stem)
                    if not any(p.normalized_value == fn_norm for p in probes):
                        probes.append(
                            IdentityProbe(
                                raw_value=trimmed_after_path,
                                normalized_value=fn_norm,
                                kind=IdentityKind.FILENAME,
                                source_span=(0, len(trimmed_after_path)),
                                specificity=1.0,
                                origin="full_filename_query",
                            )
                        )
                    if not any(p.normalized_value == stem_norm for p in probes):
                        probes.append(
                            IdentityProbe(
                                raw_value=p_obj.stem,
                                normalized_value=stem_norm,
                                kind=IdentityKind.STEM,
                                source_span=(0, len(p_obj.stem)),
                                specificity=0.95,
                                origin="full_stem_query",
                            )
                        )
                    return ""

        # 5. Multiword / Embedded filename with spaces bounded by structural delimiters
        # e.g. 'Find Transformers Notes.pdf, the one containing...'
        fn_match_pattern = rf'(?:\b|\s)([a-zA-Z0-9_\- ]+?\.(?:{ext_alternatives}))\b'
        for match in list(re.finditer(fn_match_pattern, text, re.IGNORECASE)):
            candidate_span = match.group(1).strip()
            tokens = candidate_span.split()
            clean_tokens = []
            for tok in reversed(tokens):
                tok_clean = tok.strip(".,;:?!\"'")
                tok_lower = tok_clean.lower()
                if clean_tokens:
                    if tok_lower in self.BOUNDARY_WORDS:
                        break
                    # Preceding token in an unquoted multiword filename must be Title Case or ID/numeric
                    is_title_or_id = bool(tok_clean and (tok_clean[0].isupper() or tok_clean[0].isdigit()))
                    if not is_title_or_id:
                        break
                clean_tokens.insert(0, tok_clean)

            if clean_tokens:
                extracted_fn = " ".join(clean_tokens).strip()
                p_obj = Path(extracted_fn)
                if p_obj.suffix.lower().lstrip(".") in self.KNOWN_EXTENSIONS and len(p_obj.stem.strip()) > 0:
                    fn_key = normalize_filename_key(extracted_fn)
                    stem_key = normalize_stem_key(p_obj.stem)
                    if not any(p.kind == IdentityKind.FILENAME and p.normalized_value == fn_key for p in probes):
                        probes.append(
                            IdentityProbe(
                                raw_value=extracted_fn,
                                normalized_value=fn_key,
                                kind=IdentityKind.FILENAME,
                                source_span=match.span(1),
                                specificity=0.95,
                                origin="multiword_filename_token",
                            )
                        )
                        probes.append(
                            IdentityProbe(
                                raw_value=p_obj.stem,
                                normalized_value=stem_key,
                                kind=IdentityKind.STEM,
                                source_span=match.span(1),
                                specificity=0.9,
                                origin="multiword_filename_stem",
                            )
                        )
                    start_idx = text.find(extracted_fn, match.start(1))
                    if start_idx != -1:
                        end_idx = start_idx + len(extracted_fn)
                        text = text[:start_idx] + " " + text[end_idx:]

        # 6. Single-token identifier sequences / Stem-like tokens (e.g. IAI_Endsem, CS601_A1, RFC2616)
        id_pattern = r"\b([a-zA-Z0-9]+[_\-][a-zA-Z0-9_\-]+)\b"
        for match in list(re.finditer(id_pattern, text)):
            raw_id = match.group(1)
            norm_stem = normalize_stem_key(raw_id)
            if not any(p.normalized_value == norm_stem for p in probes):
                probes.append(
                    IdentityProbe(
                        raw_value=raw_id,
                        normalized_value=norm_stem,
                        kind=IdentityKind.STEM,
                        source_span=match.span(1),
                        specificity=0.85,
                        origin="identifier_token",
                    )
                )

        return text

    def _extract_metadata_predicates(
        self,
        text: str,
        predicates: list[MetadataPredicate],
        is_hedged_query: bool,
        diagnostics: list[str],
    ) -> str:
        type_names_sorted = sorted(self.TYPE_NAME_MAP.keys(), key=len, reverse=True)
        type_pattern_str = "|".join(re.escape(t) for t in type_names_sorted)

        # 1. Natural Language Folder references (Multiword & variations)
        # Form A: 'inside my college projects folder', 'in college projects directory'
        folder_pattern1 = (
            rf"\b(?:in|inside|under)\s+(?:the\s+|my\s+|our\s+)?[\"']?"
            rf"([a-zA-Z0-9_\-]+(?:\s+[a-zA-Z0-9_\-]+){{0,3}})[\"']?\s+(?:folder|directory)\b"
        )
        for match in list(re.finditer(folder_pattern1, text, re.IGNORECASE)):
            folder_name = match.group(1).strip()
            folder_norm = folder_name.lower()
            if folder_norm not in {"the", "my", "our", "a", "an", "this", "that", "folder", "directory"}:
                if not any(p.field == "path_prefix" and p.canonical_value == folder_norm for p in predicates):
                    predicates.append(
                        MetadataPredicate(
                            field="path_prefix",
                            operator="contains",
                            canonical_value=folder_norm,
                            source_span=match.span(),
                            confidence=MetadataConfidence.MEDIUM,
                            enforcement=MetadataEnforcement.STRICT_PREFERRED,
                            precision=MetadataPrecision.FUZZY,
                            raw_text=match.group(0),
                        )
                    )
                text = text[: match.start()] + " " + text[match.end() :]

        # Form B: 'inside folder college projects', 'in directory "college projects"'
        folder_pattern2 = (
            rf"\b(?:in|inside|under)\s+(?:the\s+|my\s+|our\s+)?(?:folder|directory)\s+[\"']?"
            rf"([a-zA-Z0-9_\-]+(?:\s+[a-zA-Z0-9_\-]+){{0,3}})[\"']?"
        )
        for match in list(re.finditer(folder_pattern2, text, re.IGNORECASE)):
            folder_name = match.group(1).strip()
            folder_norm = folder_name.lower()
            if folder_norm not in {"the", "my", "our", "a", "an", "this", "that", "folder", "directory"}:
                if not any(p.field == "path_prefix" and p.canonical_value == folder_norm for p in predicates):
                    predicates.append(
                        MetadataPredicate(
                            field="path_prefix",
                            operator="contains",
                            canonical_value=folder_norm,
                            source_span=match.span(),
                            confidence=MetadataConfidence.MEDIUM,
                            enforcement=MetadataEnforcement.STRICT_PREFERRED,
                            precision=MetadataPrecision.FUZZY,
                            raw_text=match.group(0),
                        )
                    )
                text = text[: match.start()] + " " + text[match.end() :]

        # 2. Qualitative size language attached to containers or file types
        # e.g. 'large PDFs', 'big files', 'small documents', 'tiny presentations'
        # Crucial: Does NOT match 'large language models' because 'language models' is not in container/type list
        large_pattern = rf"\b(large|big)\s+(?:files?|documents?|({type_pattern_str}))\b"
        for match in list(re.finditer(large_pattern, text, re.IGNORECASE)):
            predicates.append(
                MetadataPredicate(
                    field="size",
                    operator="gte",
                    canonical_value=5 * 1024 * 1024,
                    source_span=match.span(),
                    confidence=MetadataConfidence.LOW,
                    enforcement=MetadataEnforcement.SOFT_ONLY,
                    precision=MetadataPrecision.RANGE,
                    raw_text=match.group(0),
                )
            )
            # Remove only the adjective so that the file type word remains for file_type extraction
            start_adj = match.start(1)
            end_adj = match.end(1)
            text = text[:start_adj] + " " + text[end_adj:]

        small_pattern = rf"\b(small|tiny)\s+(?:files?|documents?|({type_pattern_str}))\b"
        for match in list(re.finditer(small_pattern, text, re.IGNORECASE)):
            predicates.append(
                MetadataPredicate(
                    field="size",
                    operator="lte",
                    canonical_value=100 * 1024,
                    source_span=match.span(),
                    confidence=MetadataConfidence.LOW,
                    enforcement=MetadataEnforcement.SOFT_ONLY,
                    precision=MetadataPrecision.RANGE,
                    raw_text=match.group(0),
                )
            )
            start_adj = match.start(1)
            end_adj = match.end(1)
            text = text[:start_adj] + " " + text[end_adj:]

        # Run inherited metadata extraction for explicit size, types, dates, etc.
        return super()._extract_metadata_predicates(text, predicates, is_hedged_query, diagnostics)

    def _extract_topical_text(
        self,
        text: str,
        quoted_phrases: list[str],
    ) -> tuple[str | None, str | None]:
        cleaned = text

        # 1. Extended Command prefixes
        for pat in self.EXTENDED_COMMAND_PREFIXES:
            cleaned = re.sub(pat, " ", cleaned, flags=re.IGNORECASE)

        # 2. Extended Conversational scaffolding (applied before single word cleanups)
        for pat in self.EXTENDED_CONVERSATIONAL_SCAFFOLDING:
            cleaned = re.sub(pat, " ", cleaned, flags=re.IGNORECASE)

        # 3. Inherited Hedging patterns
        for pat in self.HEDGING_PATTERNS:
            cleaned = re.sub(pat, " ", cleaned, flags=re.IGNORECASE)

        # 4. Extended scaffolding words cleanup
        topical_candidate = cleaned
        for pat in self.EXTENDED_SCAFFOLDING_WORDS:
            topical_candidate = re.sub(pat, " ", topical_candidate, flags=re.IGNORECASE)

        # Clean punctuation and extra spaces
        topical_candidate = re.sub(r'["\']', '', topical_candidate).strip()
        topical_candidate = re.sub(r'[\.\,\;\:\?\!\-\_]', ' ', topical_candidate)
        topical_candidate = re.sub(r'\s+', ' ', topical_candidate).strip()

        # Check if remaining words are purely generic filler
        topical_words = set(topical_candidate.lower().split()) if topical_candidate else set()
        has_informative_words = bool(
            topical_candidate
            and len(topical_candidate) >= 2
            and not topical_words.issubset(self.GENERIC_ENTITIES)
        )

        if has_informative_words:
            topical_text = topical_candidate
            semantic_text = topical_candidate
            return topical_text, semantic_text

        if quoted_phrases:
            combined_clues = " ".join(quoted_phrases)
            return combined_clues, combined_clues

        return None, None


def plan_query_experimental(raw_query: str, reference_time: float | None = None) -> SearchQueryPlan:
    """Convenience entry point for experimental query planning."""
    planner = ExperimentalQueryPlanner(reference_time=reference_time)
    return planner.plan(raw_query)
