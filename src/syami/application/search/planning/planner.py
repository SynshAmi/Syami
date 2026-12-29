"""Planner v2 (QUERY_ARCHITECTURE §5–§13; S5). Deterministic, pure, no I/O.

Stages, each reading the normalised text and the spans already taken, never editing text:
1. command prefix ("find me", "where did I save");
2. operators (`type:`, `folder:`, `created:`, ...) and malformed-operator warnings;
3. quoted phrases (balanced delimiters; apostrophes inside words are not quotes), except that a
   query consisting only of a quoted filename or path is an identity probe (D-007 amendment);
4. identity probes (paths, filenames with known extensions, identifier sequences);
5. sort requests, dates, sizes, folders and type cues; each cue is classified on two axes
   (interpretation and restrictiveness) and enforcement follows the D-004 table;
6. the overlap resolver: a later stage never takes text an earlier stage took;
7. topic text: every word outside the taken spans, less closed-class words.
Any exception gives a degraded plan: topic = normalised query, no constraints.
"""
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
import logging
import re
import unicodedata

from syami.application.search.planning import vocabulary as V
from syami.application.search.planning.dates import find_dates, parse_date_value
from syami.domain.query_plan import (
    DATE_FIELDS,
    Ambiguity,
    Constraint,
    DateRange,
    Enforcement,
    Evidence,
    Field,
    IdentityKind,
    IdentityProbe,
    Interpretation,
    QueryPlan,
    QuotedPhrase,
    Restrictiveness,
    RoleSpan,
    SizeBound,
    Sort,
    Span,
    Topic,
)
from syami.domain.search import normalize_filename_key, normalize_stem_key

EARLIEST_DATE = date(1601, 1, 1)  # the Windows file-time epoch: an open start for "before X"

logger = logging.getLogger(__name__)

PLANNER_VERSION = "2.4"  # 2.4: orders ("largest file", "top 5 biggest pdfs"), videos and songs as types; 2.3: open date bounds, `empty`, a bare type word after a command (D-131); 2.1: a query that is only a quoted filename or path is identity (D-007); 2.2: operator
                         # words inside quotes are text (D-127)

# D-036: `name:` is supported only if a filename substring query over 100,000 rows measures p95
# <= 50 ms (eval/measure_name_operator.py; results.md D-055).
NAME_OPERATOR_ENABLED = True

_QUOTE_FOLDS = str.maketrans({
    "“": '"', "”": '"', "„": '"', "‟": '"', "«": '"', "»": '"', "″": '"',
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "`": "'", "´": "'", "′": "'",
})
_WORD = re.compile(r"\w+(?:['\-./+]\w+)*\+*")
_CLAUSE_BREAK = re.compile(r"[,;:?!]|\.(?=\s|$)|\s(?:but|although|though)\s", re.IGNORECASE)
_OPERATOR = re.compile(r"(?<![\w-])(type|ext|folder|in|created|modified|size|name)\s*:\s*"
                       r"(\"[^\"]*\"|'[^']*'|[^\s\"']+)?", re.IGNORECASE)
_UNSUPPORTED_OPERATOR = re.compile(r"(?<![\w-])(before|after|author|tag|kind|datemodified|datecreated|path|"
                                   r"under|accessed|fileext)\s*:\s*\S+", re.IGNORECASE)
_EXCLUSION = re.compile(r"(?:(?<=\s)|^)-(?=\w)")
_EXT = "|".join(sorted(V.KNOWN_EXTENSIONS, key=len, reverse=True))
_PATH_TOKEN = re.compile(
    r"(?<!\S)(?:[A-Za-z]:[\\/][^\s\"]*|\\\\[^\s\"]+|~?/[^\s\"]+|[\w.-]+(?:[\\/][\w.-]+){2,}[\\/]?"
    rf"|[\w.-]+[\\/][\w.-]+\.(?:{_EXT}))(?=$|[\s,;?!)])", re.IGNORECASE)
_FILENAME_TOKEN = re.compile(rf"(?<![\w.\\/-])(\w[\w.-]*\.(?:{_EXT}))(?![\w.])", re.IGNORECASE)
# Any "name.ext" word, whatever the extension: an exact filename only when a file with that name is indexed (D-122).
_ANY_FILENAME_TOKEN = re.compile(r"(?<![\w.\\/-])(\w[\w.-]*\.\w+)(?![\w.])")
_ANY_EXTENSION = re.compile(r"[^\s./\\]\.\w+$")  # "report (1).psd" too, as for known extensions
_SORT = re.compile(r"\b(?:(newest|latest|most\s+recent|oldest|largest|biggest|smallest)\s+first"
                   r"|sort(?:ed)?\s+by\s+(date|size|name|created|modified)(?:\s+(asc|desc)\w*)?)\b", re.IGNORECASE)
# "largest file", "top 5 biggest pdfs", "what takes the most space": an order, when nothing is left to be about.
_NUMBER = r"\d{1,3}|two|three|four|five|six|seven|eight|nine|ten|twelve"
_SUPERLATIVE = re.compile(
    rf"\b(?:top\s+(?P<top>{_NUMBER})\s+)?(?:(?P<before>{_NUMBER})\s+)?"
    r"(?P<word>largest|biggest|heaviest|smallest|lightest|tiniest|oldest|longest|shortest)\b"
    rf"(?:\s+(?P<after>{_NUMBER})\b)?|\btop\s+(?P<by_count>{_NUMBER})\b(?=.*\bby\s+size\b)|"
    r"\b(?P<space>(?:tak(?:es?|ing)|us(?:es?|ing)|eat(?:s|ing)?)\s+(?:up\s+)?(?:the\s+)?most\s+(?:disk\s+|storage\s+)?(?:space|storage|room))\b",
    re.IGNORECASE)
_SMALLEST_FIRST = frozenset({"smallest", "lightest", "tiniest", "oldest", "shortest"})
_SIZE_UNITS = "|".join(sorted(V.SIZE_UNITS, key=len, reverse=True))
# D-131: "empty" as a file detail (0 bytes): "empty files", "empty text files", "find empty documents", or the
# word alone as a filter. Not inside a topic ("empty set theory notes" has no file noun right after it).
_EMPTY = re.compile(r"(?<![\w:-])empty(?=(?:\s+[a-z]+){0,2}?\s+(?:files?|documents?|docs)\b|\s*$)",
                    re.IGNORECASE)
_SIZE = re.compile(
    r"\b(?:(larger|bigger|greater|more|over|above|at\s+least)|(smaller|less|under|below|at\s+most))"
    rf"(?:\s+than)?\s+(\d+(?:\.\d+)?)\s*({_SIZE_UNITS})\b|(>=?|<=?)\s*(\d+(?:\.\d+)?)\s*({_SIZE_UNITS})\b",
    re.IGNORECASE)
_NOT_NAME = r"(?!(?:in|inside|under|within|from|the|my|our|about|on|of|and|with|for|a|an)\b)"
_FOLDER_NAMED_BEFORE = re.compile(
    rf"\b(in|inside|under|within|from)\s+(?:(?:the|my|our)\s+)?((?:{_NOT_NAME}[\w'&.+-]+\s+){{0,3}}{_NOT_NAME}[\w'&.+-]+)"
    r"\s+(?:folder|directory|dir)\b", re.IGNORECASE)
_FOLDER_NAMED_AFTER = re.compile(
    r"\b(in|inside|under|within)\s+(the\s+|my\s+|our\s+)?(?:folder|directory)\s+(\"[^\"]+\"|'[^']+'|[\w.&+-]+)",
    re.IGNORECASE)
_KNOWN_FOLDER = re.compile(r"\b(in|inside|under|from)\s+(?:my\s+|the\s+)?(" + "|".join(V.KNOWN_FOLDERS) + r")\b",
                           re.IGNORECASE)


def normalise(raw: str) -> str:
    """NFKC, smart quotes folded, whitespace collapsed (§5)."""
    text = unicodedata.normalize("NFKC", raw).translate(_QUOTE_FOLDS)
    return re.sub(r"\s+", " ", text).strip()


class QueryPlanner:
    """`plan(query) -> QueryPlan`. `reference_time` fixes relative dates; it is made time-zone aware
    in the local zone when naive."""

    def __init__(self, reference_time: datetime | None = None):
        self._reference_time = reference_time

    def plan(self, raw_query: str, readings: Mapping[int, str] | None = None, *,
             indexed_filename: Callable[[str], bool] | None = None) -> QueryPlan:
        """`readings` chooses a reading for an ambiguity, keyed by its span start, e.g. {12: "modified"}
        or {0: "type=pdf"} (an answer to a clarification, §13.5). Unknown keys or readings are ignored,
        so an answer never changes how the rest of the query is read.

        `indexed_filename(text)` (the search coordinator's, D-122): whether a file with exactly that name is
        indexed. With it, a query that is a filename with an extension outside the vocabulary (`.psd`, `.dmg`,
        ...), or such a `name.ext` word inside a longer query, is an exact filename too, but only when that file
        exists: a dot alone ("version 2.5", "node.js") never makes a filename. Without it, only the vocabulary's
        extensions are recognised (the planner touches no index)."""
        reference = self._reference_time or datetime.now().astimezone()
        if reference.tzinfo is None:
            reference = reference.astimezone()
        raw = raw_query or ""
        normalised = normalise(raw)
        try:
            plan = _Planning(raw, normalised, reference, dict(readings or {}), indexed_filename).run()
            validate(plan)
            return plan
        except Exception as error:  # fail safe: never a constraint the planner is unsure of (§5)
            logger.warning("Query planning failed (%s); using a degraded plan.", type(error).__name__)
            return QueryPlan(planner_version=PLANNER_VERSION, raw=raw, normalised=normalised,
                             reference_time=reference, topic=Topic(normalised, normalised),
                             warnings=(f"planning failed ({type(error).__name__}); searching the whole query",),
                             degraded=True)


def plan_query(raw_query: str, reference_time: datetime | None = None,
               readings: Mapping[int, str] | None = None) -> QueryPlan:
    return QueryPlanner(reference_time).plan(raw_query, readings)


class PlanInvalid(ValueError):
    pass


def validate(plan: QueryPlan) -> None:
    """The §5 contract invariants that do not hold by construction alone."""
    length = len(plan.normalised)
    previous_end = -1
    for span in sorted(plan.spans, key=lambda s: s.start):
        if not 0 <= span.start < span.end <= length:
            raise PlanInvalid(f"span out of bounds: {span}")
        if span.start < previous_end:
            raise PlanInvalid(f"overlapping spans at {span.start}")
        previous_end = span.end
    for constraint in plan.constraints:
        span = constraint.evidence.span
        if plan.normalised[span.start:span.end] != span.text:
            raise PlanInvalid("evidence span does not match the text")
        if constraint.field in DATE_FIELDS and constraint.value is None and constraint.interpretation is not Interpretation.VAGUE:
            raise PlanInvalid("a date constraint without a range must be vague")
    for ambiguity in plan.ambiguities:
        a = ambiguity.span
        if plan.normalised[a.start:a.end] != a.text:
            raise PlanInvalid("ambiguity span does not match the text")


@dataclass
class _Token:
    start: int
    end: int
    text: str

    @property
    def lower(self) -> str:
        return self.text.lower()


_DOTTED = re.compile(r"(?<!\S)\.([a-z][a-z0-9]{0,9})\s+files?\b", re.I)


class _Planning:

    def __init__(self, raw: str, text: str, reference: datetime, readings: dict[int, str] | None = None,
                 indexed_filename: Callable[[str], bool] | None = None):
        self.raw, self.text, self.reference = raw, text, reference
        self.indexed_filename = indexed_filename
        self.readings = readings or {}
        self.tokens = [_Token(m.start(), m.end(), m.group(0)) for m in _WORD.finditer(text)]
        self.taken: list[RoleSpan] = []
        self.constraints: list[Constraint] = []
        self.ambiguities: list[Ambiguity] = []
        self.warnings: list[str] = []
        self.quotes: list[QuotedPhrase] = []
        self.identity: list[IdentityProbe] = []
        self.sort: Sort | None = None
        self.identity_only = False
        self.clause_breaks = [m.start() for m in _CLAUSE_BREAK.finditer(text)]

    # --- helpers -------------------------------------------------------------------------------------

    def span(self, start: int, end: int) -> Span:
        return Span(start, end, self.text[start:end])

    def free(self, start: int, end: int) -> bool:
        return not any(start < s.end and s.start < end for s in self.taken)

    def take(self, start: int, end: int, role: str) -> None:
        self.taken.append(RoleSpan(role, start, end))

    def index_at(self, offset: int) -> int:
        """Index of the first token starting at or after `offset`."""
        for i, token in enumerate(self.tokens):
            if token.start >= offset:
                return i
        return len(self.tokens)

    def clause_start(self, offset: int) -> int:
        return max([b for b in self.clause_breaks if b < offset], default=-1)

    def clause_end(self, offset: int) -> int:
        return min([b for b in self.clause_breaks if b >= offset], default=len(self.text))

    def restrictiveness(self, start: int, end: int) -> Restrictiveness:
        """Hedged if a hedge stands earlier in the clause or just after the cue; restrictive if a
        restrictive word stands just before it (determiners and file nouns may intervene) or "only"
        just after. Hedging wins: an unsure memory never becomes hard (PRINCIPLES 6)."""
        first = self.index_at(start)
        last = self.index_at(end)  # first token after the cue
        clause_from = self.clause_start(start)
        clause_to = self.clause_end(end)
        lowers = [t.lower for t in self.tokens]
        for i in range(first):
            if self.tokens[i].start > clause_from and self._hedge_at(lowers, i):
                return Restrictiveness.HEDGED
        for i in range(last, min(last + 3, len(self.tokens))):  # "a PDF, I think" / "pdf? not sure"
            if self._hedge_at(lowers, i):
                return Restrictiveness.HEDGED
        i = first - 1
        while i >= 0 and self.tokens[i].start > clause_from:
            word = lowers[i]
            if word in V.RESTRICTIVE_WORDS:
                return Restrictiveness.RESTRICTIVE
            if word not in V.RESTRICTIVE_GAP:
                break
            i -= 1
        if last < len(self.tokens) and lowers[last] in ("only", "exclusively") and self.tokens[last].start < clause_to:
            return Restrictiveness.RESTRICTIVE
        return Restrictiveness.PLAIN

    @staticmethod
    def _hedge_at(lowers: list[str], i: int) -> bool:
        return any(tuple(lowers[i:i + len(phrase)]) == phrase for phrase in V.HEDGE_PHRASES)

    def negated(self, start: int) -> bool:
        first = self.index_at(start)
        clause_from = self.clause_start(start)
        return any(self.tokens[i].lower in V.NEGATIONS for i in range(max(0, first - 3), first)
                   if self.tokens[i].start > clause_from)

    def add(self, field: Field, value, interpretation: Interpretation, start: int, end: int, rule: str,
            source: str = "rule", restrictiveness: Restrictiveness | None = None, take_from: int | None = None,
            **extra) -> Constraint:
        constraint = Constraint(field, value, interpretation, restrictiveness or self.restrictiveness(start, end),
                                Evidence(self.span(start, end), rule, source), **extra)
        self.constraints.append(constraint)
        self.take(start if take_from is None else take_from, end, "operator" if source == "operator" else "constraint")
        return constraint

    # --- stages --------------------------------------------------------------------------------------

    def run(self) -> QueryPlan:
        if self.text:
            self.command_prefix()
            self.operators()
            if not self.quoted_identity():
                self.quoted_phrases()
                self.identity_probes()
            self.sort_request()
            self.dates()
            self.recency_adjectives()
            self.sizes()
            self.folders()
            self.superlatives()
            self.types()
        constraints = self.merged_types()
        topic = self.topic()
        return QueryPlan(
            planner_version=PLANNER_VERSION, raw=self.raw, normalised=self.text, reference_time=self.reference,
            topic=topic, spans=tuple(sorted(self.taken, key=lambda s: s.start)), quoted_phrases=tuple(self.quotes),
            identity_probes=tuple(self.identity), constraints=tuple(constraints),
            ambiguities=tuple(sorted(self.ambiguities, key=lambda a: a.span.start)), sort=self.sort,
            warnings=tuple(self.warnings))

    def command_prefix(self) -> None:
        match = re.match(V.COMMAND_PREFIX, self.text, re.IGNORECASE)
        end = 0
        if match and match.end() > 0:
            self.take(0, match.end(), "command")
            end = match.end()
        quantifier = re.compile(V.QUANTIFIER, re.IGNORECASE).match(self.text, end)
        if quantifier and quantifier.end() < len(self.text.rstrip()):  # "all" alone stays a word
            self.take(end, quantifier.end(), "quantifier")

    def operators(self) -> None:
        quoted = self.quote_candidates()
        for match in _OPERATOR.finditer(self.text):
            if any(a < match.start() < b for a, b in quoted):
                continue  # inside a quoted phrase the words are text, operators included (D-127)
            name, value = match.group(1).lower(), (match.group(2) or "")
            if name == "name" and not NAME_OPERATOR_ENABLED:
                self.warnings.append("operator 'name:' is not supported in V1 (D-036); kept as text")
                continue
            parsed = self._operator_value(name, value.strip("\"'"))
            if parsed is None:
                self.warnings.append(f"malformed operator '{match.group(0)}' kept as text")
                continue
            field, constraint_value = parsed
            self.add(field, constraint_value, Interpretation.EXPLICIT, match.start(), match.end(),
                     f"operator:{name}", source="operator", restrictiveness=Restrictiveness.RESTRICTIVE,
                     **({"field_stated": True} if field in DATE_FIELDS else {}))
        for match in _UNSUPPORTED_OPERATOR.finditer(self.text):
            self.warnings.append(f"operator '{match.group(1).lower()}:' is not supported in V1 (D-008); kept as text")
        if _EXCLUSION.search(self.text):
            self.warnings.append("exclusion (-term) is not supported in V1 (D-008); kept as text")
        if re.search(r"\s(?:OR|NOT)\s", self.text):
            self.warnings.append("OR and NOT are not supported in V1 (D-008); kept as text")

    def _operator_value(self, name: str, value: str):
        if not value:
            return None
        if name in ("type", "ext"):
            extensions: list[str] = []
            for part in value.lower().split(","):
                part = part.strip().lstrip(".")
                if part in V.EXTENSION_VALUES:
                    extensions.extend(V.EXTENSION_VALUES[part])
                elif re.fullmatch(r"[a-z0-9]{1,8}", part):
                    extensions.append("." + part)
                else:
                    return None
            return Field.TYPE, tuple(dict.fromkeys(extensions))
        if name in ("folder", "in"):
            folder = normalise(value).lower().strip("\\/ ")
            return (Field.FOLDER, folder) if folder and not re.search(r"[\\/]", folder) else None
        if name in ("created", "modified"):
            date_range = parse_date_value(value, self.reference)
            return (Field(name), date_range) if date_range else None
        if name == "size":
            m = re.fullmatch(rf"(>=?|<=?)\s*(\d+(?:\.\d+)?)\s*({_SIZE_UNITS})", value.lower())
            if not m:
                return None
            return Field.SIZE, SizeBound(">" if m.group(1).startswith(">") else "<",
                                         int(float(m.group(2)) * V.SIZE_UNITS[m.group(3)]))
        if name == "name":
            return Field.NAME, normalise(value).casefold()
        return None

    def quoted_identity(self) -> bool:
        """A query that is entirely one quoted filename with a known extension, or one quoted path,
        names a file: an identity probe, not a must-contain phrase (D-007 amendment, §8). A quoted
        filename inside a longer query stays a phrase."""
        text = self.text
        if len(text) < 3 or text[0] not in "\"'" or text[-1] != text[0] or text[0] in text[1:-1]:
            return False
        inner = text[1:-1]
        stripped = inner.strip()
        if not stripped or not self.free(0, len(text)):
            return False
        kind = self._whole_query_identity(stripped)
        if kind not in (IdentityKind.FILENAME, IdentityKind.PATH):
            return False
        offset = 1 + inner.index(stripped)
        self._probe(kind, offset, offset + len(stripped))
        self.take(0, len(text), "identity")
        self.identity_only = True
        return True

    def quote_candidates(self) -> list[tuple[int, int]]:
        """Balanced quote pairs (opening, closing index) under §8's delimiter rules, among the free text."""
        candidates: list[tuple[int, int]] = []
        doubles = [i for i, ch in enumerate(self.text) if ch == '"' and self.free(i, i + 1)]
        for a, b in zip(doubles[0::2], doubles[1::2]):
            candidates.append((a, b))
        opening = None
        for i, ch in enumerate(self.text):
            if ch != "'" or not self.free(i, i + 1) or any(a < i < b for a, b in candidates):
                continue
            before = self.text[i - 1] if i else " "
            after = self.text[i + 1] if i + 1 < len(self.text) else " "
            if opening is None and not (before.isalnum() or before == "_") and (after.isalnum() or after in "\"("):
                opening = i
            elif opening is not None and not (after.isalnum() or after == "_") and not before.isspace():
                if not any(opening < a < i for a, _ in candidates):  # never around another quote
                    candidates.append((opening, i))
                opening = None
        return candidates

    def quoted_phrases(self) -> None:
        candidates = self.quote_candidates()
        if sum(1 for i, ch in enumerate(self.text) if ch == '"' and self.free(i, i + 1)) % 2:
            self.warnings.append("unbalanced double quote kept as text")
        seen: set[str] = set()
        for a, b in sorted(candidates):
            if not self.free(a, b + 1):  # around text an earlier stage took (a command prefix): the quotes are text
                self.warnings.append("quotes around a command kept as text")
                continue
            inner = self.text[a + 1:b]
            stripped = inner.strip()
            self.take(a, b + 1, "quote")
            if not stripped:
                continue
            key = re.sub(r"[^\w\s]", "", stripped.casefold())
            key = re.sub(r"\s+", " ", key).strip()
            if key in seen:
                continue
            seen.add(key)
            offset = a + 1 + inner.index(stripped)
            self.quotes.append(QuotedPhrase(stripped, self.span(offset, offset + len(stripped))))

    def identity_probes(self) -> None:
        rest_start = max([s.end for s in self.taken if s.role == "command"], default=0)
        rest = self.text[rest_start:]
        lead = len(rest) - len(rest.lstrip())
        rest_start += lead
        rest = rest.strip().rstrip("?!")
        if rest and self.free(rest_start, rest_start + len(rest)):
            kind = self._whole_query_identity(rest)
            if kind is not None:
                self._probe(kind, rest_start, rest_start + len(rest))
                self.take(rest_start, rest_start + len(rest), "identity")
                self.identity_only = True
                return
        for match in _PATH_TOKEN.finditer(self.text):
            if self.free(match.start(), match.end()) and not re.fullmatch(r"\w+/\w+", match.group(0)):
                self._probe(IdentityKind.PATH, match.start(), match.end())
                self.take(match.start(), match.end(), "identity")
        for match in _FILENAME_TOKEN.finditer(self.text):
            if self.free(match.start(1), match.end(1)):
                self._probe(IdentityKind.FILENAME, match.start(1), match.end(1))
                self.take(match.start(1), match.end(1), "identity")
        if self.indexed_filename is not None:  # other extensions: only an indexed file's exact name (D-122)
            for match in _ANY_FILENAME_TOKEN.finditer(self.text):
                if self.free(match.start(1), match.end(1)) and self._is_indexed(match.group(1)):
                    self._probe(IdentityKind.FILENAME, match.start(1), match.end(1))
                    self.take(match.start(1), match.end(1), "identity")
        for token in self.tokens:
            if "_" in token.text.strip("_") and self.free(token.start, token.end):
                self._probe(IdentityKind.IDENTIFIER, token.start, token.end)  # stays in the topic too

    def _whole_query_identity(self, rest: str) -> IdentityKind | None:
        separators = len(re.findall(r"[\\/]", rest))
        words = rest.split()
        last = words[-1].lower() if words else ""
        ends_with_extension = bool(re.search(rf"\.(?:{_EXT})$", last))
        if re.match(r"(?:[A-Za-z]:[\\/]|\\\\|~?/)", rest) or (separators >= 2 and (ends_with_extension or rest[-1] in "\\/")) \
                or (separators == 1 and ends_with_extension):
            return IdentityKind.PATH
        lowered = {w.lower().strip(",") for w in words}
        frame_words = {"about", "regarding", "concerning", "discussing", "mentioning", "containing", "from",
                       "created", "modified", "edited", "updated", "changed", "named", "called", "titled", "with",
                       "only", "maybe", "probably", "last", "this", "yesterday", "today", "folder"}
        if re.fullmatch(rf"\.(?:{_EXT})", last) and len(words) == 1:
            return None  # ".java": the type, not a file of that name
        if ends_with_extension and len(words) <= 10 and not lowered & frame_words:
            return IdentityKind.FILENAME
        # An extension outside the vocabulary: a filename only if exactly this name is indexed (D-122).
        if (not ends_with_extension and _ANY_EXTENSION.search(last) and len(words) <= 10
                and not lowered & frame_words and self._is_indexed(rest)):
            return IdentityKind.FILENAME
        if len(words) == 1 and re.search(r"\w", rest) and ("_" in rest or "." in rest.strip(".")
                                                         or rest.startswith(".")):
            return IdentityKind.IDENTIFIER
        return None

    def _is_indexed(self, text: str) -> bool:
        if self.indexed_filename is None:
            return False
        try:
            return bool(self.indexed_filename(text))
        except Exception as error:  # a failed lookup never makes a filename; the query is read as before
            logger.warning("Filename lookup failed (%s); the query is read without it.", type(error).__name__)
            return False

    def _probe(self, kind: IdentityKind, start: int, end: int) -> None:
        raw = self.text[start:end]
        if kind is IdentityKind.PATH:
            key = unicodedata.normalize("NFKC", raw).casefold().replace("\\", "/")
        elif kind is IdentityKind.FILENAME:
            key = normalize_filename_key(raw)
        else:
            key = normalize_stem_key(raw)
        self.identity.append(IdentityProbe(kind, raw, key, self.span(start, end)))

    def sort_request(self) -> None:
        for match in _SORT.finditer(self.text):
            if not self.free(match.start(), match.end()):
                continue
            first, by, direction = (match.group(1) or "").lower(), (match.group(2) or "").lower(), match.group(3)
            if first:
                field = "size" if first in ("largest", "biggest", "smallest") else "created"
                self.sort = Sort(field, first not in ("oldest", "smallest"))
            else:
                self.sort = Sort("created" if by == "date" else by,
                                 not (direction or "").lower().startswith("asc") if by != "name" else
                                 (direction or "").lower().startswith("desc"))
            self.take(match.start(), match.end(), "sort")

    def superlatives(self) -> None:
        """"largest file here" is an order; "largest element in an array" and "biggest loser" are about something. The
        words around it settle it: only file words, places and other details, or a file word followed by its topic
        ("largest files about physics")."""
        if self.sort is not None:
            return
        for match in _SUPERLATIVE.finditer(self.text):
            if not self.free(match.start(), match.end()):
                continue
            rest = [t for t in self.tokens if self.free(t.start, t.end) and not match.start() <= t.start < match.end()]
            after = [t.lower for t in rest if t.start >= match.end()]
            names_files = bool(after) and (after[0] in V.GENERIC_FILE_NOUNS or V.type_family(after[0]) is not None
                                           and after[0].endswith("s"))
            if any(not self._file_word(t) for t in rest) and not (
                    names_files and len(after) > 1 and after[1] in V.TOPIC_PREPOSITIONS
                    and all(self._file_word(t) for t in rest if t.start < match.start())):
                continue
            word = (match.group("word") or "largest").lower()
            number = next((g for g in match.group("top", "before", "after", "by_count") if g), None)
            count = None if number is None else V.NUMBER_WORDS.get(number.lower()) or int(number)
            if count is None and not match.group("space") and self._one_file(after):
                count = 1
            self.sort = Sort("created" if word == "oldest" else "size", word not in _SMALLEST_FIRST, word, count)
            if word in ("longest", "shortest"):
                self.warnings.append("how long a video, a recording or a document is isn't known; ordered by size")
            self.take(match.start(), match.end(), "sort")
            for token in rest:
                if token.lower in V.ORDER_WORDS:
                    self.take(token.start, token.end, "sort")
            return

    @staticmethod
    def _file_word(token: _Token) -> bool:
        word = token.lower
        return word in V.NON_TOPIC_WORDS or word in V.FILE_NOUNS or word in V.ORDER_WORDS or V.type_family(word) is not None

    @staticmethod
    def _one_file(after: list[str]) -> bool:
        """"the biggest pdf", "largest file here", "which is the largest": one file is asked for."""
        noun = None
        for word in after:  # "excel files": the last of the words that name them
            if word in V.FILE_NOUNS or word in V.GENERIC_FILE_NOUNS or V.type_family(word) is not None:
                noun = word
            elif noun is not None:
                break
        return noun is None or not noun.endswith("s") or noun in ("xls",)

    def _date_field(self, start: int, end: int) -> tuple[Field | None, int]:
        """The field word governing a date phrase: nearest within four words before it in the same
        clause, or right after it ("recently modified"). Returns the field and where its words begin."""
        first, last = self.index_at(start), self.index_at(end)
        clause_from, clause_to = self.clause_start(start), self.clause_end(end)
        for i in range(first - 1, max(-1, first - 5), -1):
            token = self.tokens[i]
            if token.start <= clause_from or not self.free(token.start, token.end):
                break
            if token.lower in V.MODIFIED_WORDS:
                return Field.MODIFIED, token.start
            if token.lower in V.CREATED_WORDS:
                return Field.CREATED, token.start
        if last < len(self.tokens) and self.tokens[last].start < clause_to \
                and self.free(self.tokens[last].start, self.tokens[last].end):
            word = self.tokens[last].lower
            if word in V.MODIFIED_WORDS:
                return Field.MODIFIED, -self.tokens[last].end
            if word in V.CREATED_WORDS:
                return Field.CREATED, -self.tokens[last].end
        return None, start

    def _not_since(self, cue) -> bool:
        """"not modified since 2023" (M3, D-098): files whose last modification is before the start of the
        named period, a deterministic condition on the modified date. "haven't opened / used / accessed since"
        asks about access history, which Windows does not record reliably (access times are often disabled or
        delayed): no condition is made and the plan says so, rather than inventing one. Returns True when
        it handled the cue."""
        if cue.kind != "range" or cue.value is None:
            return False
        before_text = self.text[max(0, cue.start - 8):cue.start]
        if not (re.match(r"since\b", self.text[cue.start:cue.end], re.I) or re.search(r"\bsince\s+$", before_text, re.I)):
            return False
        first = self.index_at(cue.start)
        clause_from = self.clause_start(cue.start)
        window = [i for i in range(max(0, first - 6), first) if self.tokens[i].start >= clause_from]
        negation = next((i for i in window if self.tokens[i].lower in V.NEGATIONS | V.NEGATED_AUXILIARIES), None)
        if negation is None:
            return False
        verbs = [self.tokens[i].lower for i in window if i > negation]
        span_from = self.tokens[negation].start
        if any(v in V.MODIFIED_WORDS or v in V.MODIFIED_VERB_FORMS for v in verbs):
            cutoff = cue.value.start - timedelta(days=1)
            constraint = Constraint(Field.MODIFIED, DateRange(EARLIEST_DATE, cutoff), Interpretation.EXPLICIT,
                                    self.restrictiveness(cue.start, cue.end),
                                    Evidence(self.span(span_from, cue.end), "date:not_modified_since", "rule"),
                                    field_stated=True)
            self.constraints.append(constraint)
            if self.free(span_from, cue.end):
                self.take(span_from, cue.end, "constraint")
            return True
        if any(v in V.ACCESS_WORDS for v in verbs):
            self.warnings.append(f"'{self.text[span_from:cue.end]}' is not used as a filter: Windows does not reliably "
                                 "record when files were opened or used. 'not modified since' finds files unchanged "
                                 "since then")
            if self.free(span_from, cue.end):
                self.take(span_from, cue.end, "constraint")
            return True
        return False

    def _turned(self, cue) -> tuple[int, DateRange] | None:
        """"not older than a year", "not modified after 2024": the other side of the same day, and where the "not" starts. None when
        the "not" may be about something else ("not about cars older than a year")."""
        first = self.index_at(cue.start)
        at = next((i for i in range(first - 1, max(-1, first - 4), -1) if self.tokens[i].lower in V.NEGATIONS), None)
        if at is None or any(t.lower not in V.MODIFIED_WORDS | V.CREATED_WORDS | {"any", "been", "from"} for t in self.tokens[at + 1:first]):
            return None
        today = self.reference.date()
        if cue.value.start == EARLIEST_DATE:
            start = cue.value.end + timedelta(days=1)
            return (self.tokens[at].start, DateRange(start, today)) if start <= today else None
        return self.tokens[at].start, DateRange(EARLIEST_DATE, cue.value.start - timedelta(days=1))

    def dates(self) -> None:
        for cue in find_dates(self.text, self.reference, [(s.start, s.end) for s in self.taken]):
            if cue.kind == "vague":
                self.warnings.append(f"vague date '{self.text[cue.start:cue.end]}' is not used as a filter (D-010)")
                continue
            if cue.kind == "bare_year":
                year = re.search(r"(?:19|20)\d{2}", self.text[cue.start:cue.end])
                if self.readings.get(cue.start) != "created=year" or year is None:
                    self.ambiguities.append(Ambiguity(self.span(cue.start, cue.end), ("topic", "created=year"),
                                                      "topic", "a year without a date frame"))
                    continue
                cue = replace(cue, value=parse_date_value(year.group(0), self.reference), kind="range")
            open_start = cue.rule in ("age", "side") and cue.value is not None and cue.value.start == EARLIEST_DATE
            if not open_start and self._not_since(cue):
                continue
            turned = self._turned(cue) if cue.rule in ("age", "side") and self.negated(cue.start) else None
            if turned is not None:
                cue = replace(cue, value=turned[1])
            elif self.negated(cue.start):
                self.warnings.append(f"negated date '{self.text[cue.start:cue.end]}' kept as text (D-008)")
                continue
            field, field_at = self._date_field(cue.start, cue.end)
            take_from, take_to = cue.start, cue.end
            if field_at < 0:
                take_to = -field_at
            elif field is not None:
                take_from = field_at
            if turned is not None:
                take_from = min(take_from, turned[0])
            preposition = re.search(r"\b(?:from|during|since|on|in)\s+$", self.text[max(0, take_from - 8):take_from])
            if preposition and self.free(take_from - len(preposition.group(0)), take_from):
                take_from -= len(preposition.group(0))
            stated = field is not None
            answered = self.readings.get(cue.start)
            if not stated and answered in ("created", "modified"):
                field, stated = Field(answered), True
            if not stated and cue.rule == "age":  # how old a file is: by its last change, the date the lists show
                field, stated = Field.MODIFIED, True
            field = field or Field.CREATED  # D-011: created is the default date
            interpretation = Interpretation.VAGUE if cue.kind == "recency" else Interpretation.EXPLICIT
            constraint = Constraint(field, cue.value, interpretation, self.restrictiveness(cue.start, cue.end),
                                    Evidence(self.span(cue.start, cue.end), f"date:{cue.rule}", "rule"),
                                    field_stated=stated,
                                    vague=self.text[cue.start:cue.end].lower() if cue.kind == "recency" else None)
            self.constraints.append(constraint)
            if not self.free(take_from, take_to):  # the field word or preposition lies past other evidence
                take_from, take_to = cue.start, cue.end
            self.take(take_from, take_to, "constraint")
            if not stated:
                self.ambiguities.append(Ambiguity(self.span(cue.start, cue.end), ("created", "modified"), "created",
                                                  "date field not stated"))

    def recency_adjectives(self) -> None:
        """"recent files" asks which date (§9.2); "latest research" is a topic word (§6.1)."""
        for i, token in enumerate(self.tokens):
            if token.lower not in V.RECENCY_ADJECTIVES or not self.free(token.start, token.end):
                continue
            start = token.start
            if token.lower == "recent" and i and self.tokens[i - 1].lower == "most" \
                    and not self.text[self.tokens[i - 1].end:token.start].strip() \
                    and self.free(self.tokens[i - 1].start, token.start):
                start = self.tokens[i - 1].start
            following = self.tokens[i + 1] if i + 1 < len(self.tokens) else None
            nxt = following.lower if following else None
            names_files = nxt is None or nxt in V.GENERIC_FILE_NOUNS or nxt in V.FILE_NOUNS \
                or nxt in V.STRONG_FORMAT_WORDS or nxt in V.WEAK_FORMAT_WORDS
            if not names_files and self.readings.get(start) != "recency":
                if token.lower != "new":
                    self.ambiguities.append(Ambiguity(self.span(start, token.end), ("topic", "recency"), "topic",
                                                      "modifies the topic"))
                continue
            field, field_at = self._date_field(start, token.end)
            if field is None and self.readings.get(start) in ("created", "modified"):
                field, field_at = Field(self.readings[start]), start
            constraint = Constraint(field or Field.CREATED, None, Interpretation.VAGUE, self.restrictiveness(start, token.end),
                                    Evidence(self.span(start, token.end), "date:recency", "rule"),
                                    field_stated=field is not None, vague=token.lower)
            self.constraints.append(constraint)
            take_from = start if field is None or field_at < 0 else field_at
            take_to = -field_at if field_at < 0 else token.end
            if not self.free(take_from, take_to):
                take_from, take_to = start, token.end
            self.take(take_from, take_to, "constraint")
            if field is None:
                self.ambiguities.append(Ambiguity(self.span(start, token.end), ("created", "modified"), "created",
                                                  "recent_files", ask=True))

    def sizes(self) -> None:
        for match in _EMPTY.finditer(self.text):
            if self.free(match.start(), match.end()):
                self.add(Field.SIZE, SizeBound("<", 1), Interpretation.EXPLICIT, match.start(), match.end(), "size:empty")
        for match in _SIZE.finditer(self.text):
            if not self.free(match.start(), match.end()):
                continue
            if match.group(5):
                op, number, unit = (">" if match.group(5).startswith(">") else "<"), match.group(6), match.group(7)
            else:
                op, number, unit = (">" if match.group(1) else "<"), match.group(3), match.group(4)
            value = SizeBound(op, int(float(number) * V.SIZE_UNITS[unit.lower()]))
            self.add(Field.SIZE, value, Interpretation.EXPLICIT, match.start(), match.end(), "size:comparison")
        for i, token in enumerate(self.tokens[:-1]):
            nxt = self.tokens[i + 1].lower
            if token.lower in V.VAGUE_SIZE_WORDS and self.free(token.start, token.end) and (
                    nxt in V.GENERIC_FILE_NOUNS or nxt in V.STRONG_FORMAT_WORDS or nxt in ("pdf", "presentations")):
                self.add(Field.SIZE, None, Interpretation.VAGUE, token.start, token.end, "size:vague", vague=token.lower)

    def folders(self) -> None:
        for pattern, rule in ((_FOLDER_NAMED_BEFORE, "folder:named_before"), (_FOLDER_NAMED_AFTER, "folder:named_after")):
            for match in pattern.finditer(self.text):
                if not self.free(match.start(), match.end()):
                    continue
                if rule == "folder:named_after":
                    article, name = match.group(2), match.group(3)
                    quoted = name[0] in "\"'"
                    name = name.strip("\"'")
                    if not (article or quoted or re.search(r"[_\d.]", name) or name[:1].isupper()):
                        continue  # "in folder structure": a topic, not a folder (§11)
                else:
                    name = match.group(2)
                if self.negated(match.start()):
                    self.warnings.append(f"negated folder '{match.group(0)}' kept as text (D-008)")
                    continue
                self.add(Field.FOLDER, normalise(name).lower(), Interpretation.EXPLICIT, match.start(), match.end(), rule)
                # "in the my_notes folder": the underscore name is the folder's, not a file identifier to look up
                # (identifier probes do not take their span, so without this the plan became an identity lookup)
                self.identity = [p for p in self.identity if not (p.kind is IdentityKind.IDENTIFIER
                                 and match.start() <= p.span.start and p.span.end <= match.end())]
        for match in _KNOWN_FOLDER.finditer(self.text):
            name = match.group(2)
            if not self.free(match.start(), match.end()) or (name.lower() == "documents" and not name[0].isupper()):
                continue
            self.add(Field.FOLDER, name.lower(), Interpretation.EXPLICIT, match.start(), match.end(), "folder:known")

    def types(self) -> None:
        for match in _DOTTED.finditer(self.text):  # ".dll files": any ending written with its dot is a type, known or not
            if match.group(1).lower() not in V.KNOWN_EXTENSIONS and self.free(match.start(), match.end()):
                self.add(Field.TYPE, (f".{match.group(1).lower()}",), Interpretation.EXPLICIT, match.start(), match.end(), "type:ending")
        tokens, i = self.tokens, 0
        while i < len(tokens):
            token = tokens[i]
            word = token.lower
            entry = V.STRONG_FORMAT_WORDS.get(word) or V.WEAK_FORMAT_WORDS.get(word)
            if entry is None and word in V.PLAYED_WORDS:
                entry = (V.MEDIA_WORDS[word], "descriptive")  # "videos", "my songs": weak, "music theory" is a topic
            if entry is None and word in V.KNOWN_EXTENSIONS and word not in V.NON_TOPIC_WORDS and len(word) >= 2 \
                    and word not in ("key", "pages", "numbers", "doc"):
                entry = ((f".{word}",), "explicit")  # a bare extension token: "mp4", "zip"; read as a weak word
            if entry is None and word in V.SUBJECT_TOO and word in V.EXTENSION_VALUES and i + 1 < len(tokens) \
                    and tokens[i + 1].lower in ("file", "files", "script", "scripts", "code", "source"):
                entry = (V.EXTENSION_VALUES[word], "explicit")  # "ruby files" (.rb), never "rust" alone
            if entry is None or not self.free(token.start, token.end):
                i += 1
                continue
            first, last = i, i
            extensions, interpretation = entry
            strong = word in V.STRONG_FORMAT_WORDS
            if first and (tokens[first - 1].lower in ("ms", "microsoft", "jupyter")
                          or tokens[first - 1].lower == "plain" and word in ("text", "txt")) \
                    and self.free(tokens[first - 1].start, token.end):
                first -= 1
            has_noun = word in V.STRONG_FORMAT_WORDS and word.endswith("s") and word not in ("xls",)
            if word in V.SUBJECT_TOO and last + 2 < len(tokens) and tokens[last + 1].lower in ("code", "source") \
                    and tokens[last + 2].lower in V.FILE_NOUNS and self.free(tokens[last + 1].start, tokens[last + 2].end):
                last += 1  # "java code files"
            if last + 1 < len(tokens) and (tokens[last + 1].lower in (V.FILE_NOUNS | {"file", "files"})
                                           or word in V.NOTE_FORMAT_WORDS and tokens[last + 1].lower in ("notes", "note")) \
                    and self.free(tokens[last + 1].start, tokens[last + 1].end) \
                    and not self.text[tokens[last].end:tokens[last + 1].start].strip():
                follower = tokens[last + 1].lower
                if interpretation == "descriptive" and follower in V.STRONG_FORMAT_WORDS:
                    interpretation = V.STRONG_FORMAT_WORDS[follower][1]
                elif follower in V.STRONG_FORMAT_WORDS and V.STRONG_FORMAT_WORDS[follower][1] == "explicit":
                    interpretation = "explicit"
                last += 1
                has_noun = True
            start, end = tokens[first].start, tokens[last].end
            i = last + 1
            frame = self._type_frame(first, last, strong, has_noun)
            family = V.FAMILY_NAMES.get(extensions, word)
            if frame == "topic" and self.readings.get(start) != f"type={family}":
                self.ambiguities.append(Ambiguity(self.span(start, end), ("topic", f"type={family}"), "topic",
                                                  "part of the topic"))
                continue
            if self.negated(start):
                self.warnings.append(f"negated type '{self.text[start:end]}' kept as text (negation unsupported, D-008)")
                continue
            self.add(Field.TYPE, extensions, Interpretation(interpretation), start, end, f"type:{word}")

    def _clause_break_between(self, a: int, b: int) -> bool:
        return any(a <= x < b for x in self.clause_breaks)

    def _type_frame(self, first: int, last: int, strong: bool, has_noun: bool) -> str:
        """"file" when the cue names the file, "topic" when it is part of the topic (§6.1)."""
        tokens = self.tokens
        start, end = tokens[first].start, tokens[last].end
        prev = tokens[first - 1].lower if first and not self._clause_break_between(tokens[first - 1].end, start) else None
        nxt_token = tokens[last + 1] if last + 1 < len(tokens) else None
        nxt = nxt_token.lower if nxt_token and not self._clause_break_between(end, nxt_token.start) else None
        if self._inside_topic_phrase(first) or nxt == "of" and tokens[last].lower in ("picture", "pictures"):
            return "topic"  # "pictures of the eiffel tower"
        if prev is not None and any(s.role == "sort" and s.end == tokens[first - 1].end for s in self.taken):
            return "file"  # "the smallest images"
        if has_noun or (nxt_token is not None and nxt is not None and not self.free(nxt_token.start, nxt_token.end)):
            return "file"
        if not has_noun and tokens[last].lower in V.SUBJECT_TOO and self.text[start - 1:start] != "." \
                and prev not in V.RESTRICTIVE_WORDS and prev not in ("all", "every", "each") \
                and not any(self.free(t.start, t.end) and t.lower not in V.NON_TOPIC_WORDS for t in tokens[:first] + tokens[last + 1:]):
            return "topic"  # "java", "python in Downloads": what is about it, files of the type among them
        if nxt is None and all(not self.free(t.start, t.end) for t in tokens[:first]):
            return "file"  # D-131: "find images", "all images": only command words before it, nothing else to be about
        if nxt is None:  # end of the clause: "..., probably a PDF", "notes, markdown maybe", not "per slide"
            return "file" if strong or prev is None or prev in V.PRE_FILE_WORDS else "topic"
        if strong:
            if nxt in V.STRONG_FRAME_FOLLOWERS or prev in V.DETERMINERS or prev in V.RESTRICTIVE_WORDS:
                return "file"
            # Mid-query after topic words ("home network PDF mesh router") it names the file; at the
            # start of the topic ("PDF parsing") it is part of it.
            before = [t for t in tokens[:first] if self.free(t.start, t.end) and t.lower not in V.NON_TOPIC_WORDS]
            return "file" if before else "topic"
        return "file" if nxt in V.FRAME_FOLLOWERS else "topic"

    def _inside_topic_phrase(self, first: int) -> bool:
        """The cue follows a topic preposition, directly or through topic words: "notes about PDF
        parsing", "a guide about parsing scanned PDFs" (§6.1)."""
        clause_from = self.clause_start(self.tokens[first].start)
        for i in range(first - 1, -1, -1):
            token = self.tokens[i]
            if token.start <= clause_from or not self.free(token.start, token.end):
                return False
            if token.lower in V.TOPIC_PREPOSITIONS:
                return True
            if token.lower in V.NON_TOPIC_WORDS or token.lower in V.STRONG_FORMAT_WORDS or token.lower in V.FILE_NOUNS:
                return False
        return False

    def merged_types(self) -> list[Constraint]:
        """Several type cues ("PDFs or Word documents") are one constraint on the union of their types,
        enforced as the weakest of them."""
        types = [c for c in self.constraints if c.field is Field.TYPE]
        others = [c for c in self.constraints if c.field is not Field.TYPE]
        if len(types) <= 1:
            return sorted(self.constraints, key=lambda c: c.evidence.span.start)
        extensions = tuple(dict.fromkeys(e for c in types for e in c.value))
        order = [Restrictiveness.HEDGED, Restrictiveness.PLAIN, Restrictiveness.RESTRICTIVE]
        restrictiveness = min((c.restrictiveness for c in types), key=order.index)
        interpretation = Interpretation.EXPLICIT if any(c.interpretation is Interpretation.EXPLICIT for c in types) \
            else Interpretation.DESCRIPTIVE
        merged = Constraint(Field.TYPE, extensions, interpretation, restrictiveness, types[0].evidence)
        return sorted(others + [merged], key=lambda c: c.evidence.span.start)

    def topic(self) -> Topic:
        if self.identity_only:
            return Topic("", "")
        # The words of a cue read as part of the topic ("about Word document templates") are kept whole.
        kept = [(a.span.start, a.span.end) for a in self.ambiguities if a.chosen == "topic"]
        words = []
        for token in self.tokens:
            if not self.free(token.start, token.end):
                continue
            text = token.text
            if any(s <= token.start and token.end <= e for s, e in kept):
                words.append(text)
                continue
            acronym = len(text) >= 2 and text.isupper() and text.isalpha() and text not in ("OR", "AND", "NOT")
            if not acronym and text.lower() in V.NON_TOPIC_WORDS:
                continue
            if text in ("OR", "AND", "NOT"):
                continue
            words.append(text)
        if not words and self.quotes:
            words = [q.text for q in self.quotes]
        text = " ".join(words)
        return Topic(text, text)


__all__ = ["PLANNER_VERSION", "QueryPlanner", "plan_query", "normalise", "validate"]
