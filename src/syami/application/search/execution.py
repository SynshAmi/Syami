"""Search orchestration (S6; QUERY_ARCHITECTURE §11-§19).

`SearchCoordinator.search(raw_query, answers=None, broader=False) -> SearchResponse`:
1. the planner produces the QueryPlan; `answers` re-plan it with the chosen readings (§13.5);
2. fixed questions ("recent files", an unknown folder) are asked before anything runs (§13.3);
3. the plan's mode selects the retrieval path (§14.1):
   - identity: SQLite identity lookup;
   - metadata-only and recent: SQLite metadata candidates in a stated order (D-029, D-032);
   - topical: identity plus the four topical channels, under hard constraints and system eligibility
     (`U`), with a strict lane under `U ∧ H` for strict-preferred constraints (§14.3);
4. every candidate is admitted against SQLite: live version, current content, hard constraints on
   SQLite's values, quoted phrases verified in stored text (§14.2, §14.5, §14.6);
5. ranking.py orders the results and places them in groups (§15, §16);
6. material ambiguities are compared by top-10 membership; if they differ, a question is returned
   instead of results (D-009). A format word read as part of the topic is not compared: the topic
   reading is taken and the file-type reading is labelled with its syntax (D-009 amendment);
7. labels.py builds the per-result and per-response labels (§17).

Failures (§19): a failed channel is labelled and leaves the fusion denominator; an embedding
failure skips the vector channels; without LanceDB only SQLite identity and metadata retrieval run.
SQLite errors propagate: without the authority no result can be produced. Only the failure types
the stores and the embedder raise are caught; anything else is a bug and propagates.
"""
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime, time, timedelta
import logging
import os
import re
import sqlite3
from typing import Any
from types import MappingProxyType
import unicodedata

from syami.application.search import labels as L
from syami.application.search.admission import admit_chunks, admit_filenames
from syami.application.search.confidence import assess, only_common_words, query_terms
from syami.application.search.names import NameMatch, file_names, lift, match_names, words_of
from syami.application.search.planning import QueryPlanner
from syami.application.search.planning.vocabulary import VAGUE_SIZE_WORDS
from syami.application.search.ranking import Hit, Scored, fuse, maxp, merge_lanes, order_key, place, soft_adjustment
from syami.domain.phrases import contains_phrase
from syami.domain.query_plan import (
    DATE_FIELDS,
    Ambiguity,
    Constraint,
    Enforcement,
    Field,
    IdentityKind,
    IdentityProbe,
    QueryMode,
    QueryPlan,
    SizeBound,
)
from syami.domain.search import (
    Clarification,
    ClarificationOption,
    ClarificationQuestion,
    ConstraintLabel,
    Degradation,
    DocumentMetadata,
    IdentityTier,
    ResponseState,
    ResultGroup,
    RetrievalChannel,
    Satisfaction,
    SearchResponse,
    SearchResult,
    normalize_filename_key,
    normalize_path_key,
)
from syami.infrastructure.database.db import (
    Predicate,
    any_document_where,
    document_ids_where,
    get_connection,
    get_documents_by_filename_key,
    get_documents_by_ids,
    get_documents_by_path_key,
    get_documents_by_stem_key,
    metadata_documents,
    predicate_compare,
    predicate_extensions,
    predicate_folder,
    predicate_name,
)
from syami.infrastructure.vector.errors import VectorStoreError
from syami.infrastructure.vector.filters import Condition, holds

logger = logging.getLogger(__name__)

# Candidate budgets (P-005, provisional).
IDENTITY_BUDGET = 25
METADATA_BUDGET = 100
FILENAME_BUDGET = 50
CONTENT_BUDGET = 200
CONTENT_BUDGET_EXPANDED = 400
PHRASE_BUDGET = 400
# A content lane expands to CONTENT_BUDGET_EXPANDED when a full page of chunks covers fewer documents
# than this ("document diversity is low", §14.4; working decision, S6).
LOW_DIVERSITY_DOCUMENTS = 10
CLARIFICATION_TOP_K = 10  # D-009: top-10 membership decides materiality
MAX_READINGS = 3  # D-009: the default reading plus at most two alternatives

ANSWER_SYNTAX = ("Choose one option per question and search again, passing the chosen options' `answer` "
                 "entries together as `answers` ({span start: reading}).")

_REGISTRY = object()  # use the active index from the index registry
_EMBEDDING_ERRORS = (OSError, RuntimeError, ValueError, ImportError)
_VALUE_COLUMNS = ("extension", "size", "created_at", "modified_at")
_ABSOLUTE = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|~|/)")
_SORT_COLUMNS = {"created": "created_at", "modified": "modified_at", "size": "size", "name": "filename_key"}
_CONTENT = (RetrievalChannel.CONTENT_BM25, RetrievalChannel.CONTENT_VECTOR)
_SCORE_KEY = {RetrievalChannel.TITLE_BM25: ("_score", True), RetrievalChannel.CONTENT_BM25: ("_score", True),
              RetrievalChannel.TITLE_VECTOR: ("_distance", False), RetrievalChannel.CONTENT_VECTOR: ("_distance", False)}


# --- constraints resolved for one search -------------------------------------------------------------

@dataclass
class _Item:
    constraint: Constraint
    predicate: Predicate | None  # SQLite form; None for a vague signal ("recently", "large")
    conditions: tuple[Condition, ...]  # LanceDB prefilter and SQLite check (`filters.holds`)

    @property
    def enforcement(self) -> Enforcement:
        return self.constraint.enforcement

    @property
    def vague(self) -> bool:
        return self.predicate is None


def _date_bounds(constraint: Constraint, zone) -> tuple[float, float]:
    """Inclusive calendar dates in the plan's time zone as [start 00:00, the day after end 00:00)."""
    start = datetime.combine(constraint.value.start, time.min, tzinfo=zone).timestamp()
    end = datetime.combine(constraint.value.end + timedelta(days=1), time.min, tzinfo=zone).timestamp()
    return start, end


def _resolve(constraint: Constraint, connection: sqlite3.Connection, zone) -> _Item:
    value = constraint.value
    if value is None:
        return _Item(constraint, None, ())
    if constraint.field is Field.TYPE:
        return _Item(constraint, predicate_extensions(value), (Condition("extension", "in", tuple(value)),))
    if constraint.field is Field.SIZE:
        op = "gt" if value.op == ">" else "lt"
        return _Item(constraint, predicate_compare("size", value.op, value.bytes), (Condition("size", op, value.bytes),))
    if constraint.field in DATE_FIELDS:
        column = f"{constraint.field.value}_at"
        start, end = _date_bounds(constraint, zone)
        low, high = predicate_compare(column, ">=", start), predicate_compare(column, "<", end)
        return _Item(constraint, Predicate(f"({low.sql}) AND ({high.sql})", low.params + high.params),
                     (Condition(column, "ge", start), Condition(column, "lt", end)))
    # Folders and `name:` resolve to a SQLite id set (D-049); LanceDB receives `document_id IN (...)`.
    predicate = predicate_folder(value) if constraint.field is Field.FOLDER else predicate_name(value)
    ids = tuple(sorted(document_ids_where(connection, predicate)))
    return _Item(constraint, predicate, (Condition("document_id", "in", ids),))


@dataclass
class _ScopeItem:
    """The search scope (D-094): the active workspace's files. A hard restriction with no label: it is
    never relaxed, and a broader search never widens it."""
    predicate: Predicate
    conditions: tuple[Condition, ...]


def _scope_item(connection: sqlite3.Connection, workspace: Any, within: frozenset[int] | None = None) -> _ScopeItem | None:
    """`within`: only these files, of the workspace's."""
    from syami.application.workspaces import workspace_predicate

    if workspace is None and within is None:
        return None
    predicate = workspace_predicate(connection, workspace) if workspace is not None else Predicate("1 = 1")
    if within is not None:  # written out: they are numbers, and more than SQLite takes as parameters
        predicate = Predicate(f"({predicate.sql}) AND id IN ({','.join(str(int(i)) for i in sorted(within))})", predicate.params)
    ids = document_ids_where(connection, predicate)
    live = connection.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL").fetchone()[0]
    # The workspace covers every indexed file: no LanceDB prefilter is needed.
    conditions = () if len(ids) == live else (Condition("document_id", "in", tuple(sorted(ids))),)
    return _ScopeItem(predicate, conditions)


class _Constraints:
    """The plan's constraints, minus any relaxed by an opted-in broader search, plus the scope."""

    def __init__(self, plan: QueryPlan, connection: sqlite3.Connection, relaxed: frozenset[int] = frozenset(),
                 scope: _ScopeItem | None = None):
        zone = plan.reference_time.tzinfo
        self.items: list[_Item] = []
        self.relaxed: list[Constraint] = []
        for index, constraint in enumerate(plan.constraints):
            if index in relaxed:
                self.relaxed.append(constraint)
            else:
                self.items.append(_resolve(constraint, connection, zone))
        self.hard: list[_Item | _ScopeItem] = [i for i in self.items if i.enforcement is Enforcement.HARD]
        if scope is not None:
            self.hard.append(scope)
        self.preferred = [i for i in self.items if i.enforcement is Enforcement.STRICT_PREFERRED and not i.vague]
        self.soft = [i for i in self.items if i.enforcement is Enforcement.SOFT]

    @staticmethod
    def conditions(items: Sequence[_Item | _ScopeItem]) -> tuple[Condition, ...]:
        return tuple(c for item in items for c in item.conditions)

    @staticmethod
    def status(item: _Item, values: dict[str, Any]) -> Satisfaction:
        if item.vague:
            return Satisfaction.UNKNOWN
        return Satisfaction.SATISFIED if holds(item.conditions, values) else Satisfaction.NOT_SATISFIED

    def hard_hold(self, values: dict[str, Any]) -> bool:
        return holds(self.conditions(self.hard), values)

    def is_preferred(self, values: dict[str, Any]) -> bool:
        return all(self.status(i, values) is Satisfaction.SATISFIED for i in self.preferred)

    def may_be_alternative(self, values: dict[str, Any]) -> bool:
        """Only a missed type, folder or date preference qualifies for the alternative group (§16.2)."""
        missed = [i for i in self.preferred if self.status(i, values) is Satisfaction.NOT_SATISFIED]
        return bool(missed) and all(i.constraint.field.value in L.ALTERNATIVE_FIELDS for i in missed)

    def labels(self, values: dict[str, Any]) -> list[ConstraintLabel]:
        return [L.constraint_label(i.constraint, self.status(i, values)) for i in self.items]

    def relaxed_labels(self, values: dict[str, Any], connection: sqlite3.Connection, zone) -> list[ConstraintLabel]:
        """Every relaxed constraint with this file's status (§17)."""
        return [L.constraint_label(c, self.status(_resolve(c, connection, zone), values)) for c in self.relaxed]


def _values(row: Any) -> dict[str, Any]:  # a sqlite3.Row or a dict
    return {"document_id": int(row["id"]), **{key: row[key] for key in _VALUE_COLUMNS}}


def document_metadata(row: Any) -> DocumentMetadata:
    """Displayed metadata, from the SQLite row itself (D-016); the original-case path for display."""
    return DocumentMetadata(
        id=row["id"], path=row["display_path"] or row["path"], filename=row["filename"],
        extension=row["extension"], size=row["size"], created_at=row["created_at"],
        modified_at=row["modified_at"], content_hash=row["content_hash"],
        processing_status=row["processing_status"], content_state=row["content_state"],
        content_state_reason=row["content_state_reason"])


# --- one run of one plan -------------------------------------------------------------------------------

@dataclass
class _Outcome:
    results: list[SearchResult] = field(default_factory=list)
    degraded: list[Degradation] = field(default_factory=list)
    sort_basis: str | None = None
    warnings: list[str] = field(default_factory=list)
    confident_count: int | None = None
    name_has_all: bool = False  # some file's own name holds every word asked for

    def top_ids(self, k: int = CLARIFICATION_TOP_K) -> frozenset[int]:
        normal = [r for r in self.results if r.group in (ResultGroup.PRIMARY, ResultGroup.ALTERNATIVE)]
        return frozenset(r.document_id for r in normal[:k])


class SearchCoordinator:

    def __init__(self, db_path=None, planner: QueryPlanner | None = None, *, store: Any = _REGISTRY,
                 embedder: Any = None, identity_budget: int = IDENTITY_BUDGET, metadata_budget: int = METADATA_BUDGET,
                 workspace: Any = None, within: Collection[int] | None = None):
        """`db_path` None means the configured data root (D-022). `store` defaults to the active index
        (index registry); None means no LanceDB index is available. `embedder` defaults to the
        indexing model (P-006), loaded on first use. `workspace` (application.workspaces.Workspace)
        limits every result to that workspace's files; None searches every indexed file (D-094). `within`: only these
        files (attached, selected or the list on screen), as hard as the workspace."""
        self._db_path = db_path
        self._within = frozenset(within) if within is not None else None
        self._workspace = workspace
        self._planner = planner or QueryPlanner()
        self._store_option = store
        self._embedder = embedder
        self._identity_budget = identity_budget
        self._metadata_budget = metadata_budget

    def _plan(self, raw_query: str, readings: Mapping[int, str]) -> QueryPlan:
        """The planner's reading, with the index telling it which `name.ext` texts are indexed files' exact names
        (D-122: any extension, but only an existing file's name)."""
        return self._planner.plan(raw_query, readings, indexed_filename=self._indexed_filename)

    def topic_evidence(self, line: str, response: SearchResponse):
        """Whether `response`'s results are genuinely about `line` (D-123, topic_evidence.py), with the search's own
        embedding model."""
        from syami.application.search.topic_evidence import topic_evidence

        if self._embedder is None:
            from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

            self._embedder = SentenceTransformerEmbedder()  # offline: the local cache only (D-057)
        return topic_evidence(line, response, self._embedder)

    def _indexed_filename(self, text: str) -> bool:
        """A live indexed file is named exactly `text` (the identity key: case and Unicode form folded). Any file in
        the index counts; the identity probe itself applies the workspace and the query's hard constraints."""
        key = normalize_filename_key(text)
        if not key:
            return False
        connection = get_connection(self._db_path)
        try:
            return bool(get_documents_by_filename_key(connection, key, limit=1))
        finally:
            connection.close()

    # --- public ------------------------------------------------------------------------------------

    def search(self, raw_query: str, answers: Mapping[int, str] | None = None, broader: bool = False) -> SearchResponse:
        answered = dict(answers or {})
        plan = self._plan(raw_query, answered)
        connection = get_connection(self._db_path)
        try:
            return replace(self._search(raw_query, plan, answered, broader, connection),
                           alternative_readings=L.alternative_readings(plan, answered))
        finally:
            connection.close()

    def asks_for_complete_set(self, raw_query: str, answers: Mapping[int, str] | None = None) -> bool:
        """A typed search that is a complete selection (D-100, amended by D-136 with the owner's approval): its
        membership is defined by exact file details only ("txt files in Portfolio_Site", "all images in Downloads",
        "pdf files modified in 2024"): no topic words, no vague signal ("large", "recent"). With or without
        "all"/"every". Cheap: plans the query, touches no index."""
        plan = self._plan(raw_query, dict(answers or {}))
        return (plan.mode is QueryMode.METADATA_ONLY
                and self._listable(plan) and not any(c.vague for c in plan.constraints))

    def _listable(self, plan: QueryPlan) -> bool:
        """Details that say which files, an order over files already given ("largest first" of these), or a number of
        files in an order ("the 3 largest files")."""
        return bool(plan.constraints) or plan.sort is not None and (self._within is not None or (_wanted(plan) or 0) > 1)

    def details(self, raw_query: str) -> QueryPlan:
        """The planner's reading of a line (D-136): a refinement checks it names file details only."""
        return self._plan(raw_query, {})

    def meeting(self, plan: QueryPlan, results: Sequence[SearchResult]) -> set[int]:
        """The ids of `results` that meet every one of `plan`'s file details (type, dates, size, folder), by the same
        tests a search applies (D-136): a refinement narrows results already shown, never searches again."""
        connection = get_connection(self._db_path)
        try:
            items = _Constraints(plan, connection).items
            return {r.document.id for r in results if r.document is not None
                    and all(holds(i.conditions, {"document_id": r.document.id, "extension": r.document.extension,
                                                 "size": r.document.size, "created_at": r.document.created_at,
                                                 "modified_at": r.document.modified_at}) for i in items)}
        finally:
            connection.close()

    def complete(self, raw_query: str, answers: Mapping[int, str] | None = None) -> SearchResponse | str:
        """A complete metadata selection (ASSISTANT_TASKS_MODELS §5.1, §8.1): every indexed file in the scope
        that satisfies **every** stated criterion, without the display cap. Only a plan whose membership is
        fully defined by deterministic criteria qualifies: no topic words or quoted phrases (relevance is
        never exhaustive), no vague signal ("recent", "large": §8.5), no open question. Otherwise returns
        the reason it is not a complete selection."""
        answered = dict(answers or {})
        plan = self._plan(raw_query, answered)
        if plan.mode is QueryMode.TOPICAL or plan.mode is QueryMode.IDENTITY:
            return ("it has topic words or a file name, so it is a ranked search (best matches first), not a "
                    "complete list")
        if plan.mode is not QueryMode.METADATA_ONLY or not self._listable(plan):
            return "it has no file details to list by (type, folder, dates, size)"
        connection = get_connection(self._db_path)
        try:
            questions = self._fixed_questions(plan, answered, connection)
            if questions:
                return self._clarification(plan, questions)
            scope = _scope_item(connection, self._workspace, self._within)
            constraints = _Constraints(plan, connection, frozenset(), scope)
            vague = [i.constraint.evidence.span.text for i in constraints.items if i.vague]
            if vague:
                return (f"'{vague[0]}' has no exact threshold; say exactly what you mean (e.g. modified:<2024, "
                        "size:>100mb)")
            required = [i.predicate for i in constraints.items if i.predicate is not None]
            if scope is not None:
                required.append(scope.predicate)
            order, sort_basis = _order(plan, constraints)
            rows = metadata_documents(connection, required, (), (), order, limit=_wanted(plan) or -1)  # -1: no limit
            outcome = _Outcome(warnings=list(plan.warnings))
            outcome.sort_basis = sort_basis
            for row in rows:
                result = self._result(row, constraints, plan)
                result.evidence, _ = L.evidence({}, None, [], self._satisfied(result))
                outcome.results.append(result)
            questions = self._material_questions(raw_query, plan, answered, outcome, connection)
            if questions:
                return self._clarification(plan, questions, outcome.degraded)
            return replace(self._response(plan, outcome), broader_search_available=None)  # nothing to relax
        finally:
            connection.close()

    def _search(self, raw_query: str, plan: QueryPlan, answered: Mapping[int, str], broader: bool,
                connection: sqlite3.Connection) -> SearchResponse:
        questions = self._fixed_questions(plan, answered, connection)
        if questions:
            return self._clarification(plan, questions)
        if broader:
            return self._broader(plan, connection)
        outcome = self._run(plan, connection)
        questions = self._material_questions(raw_query, plan, answered, outcome, connection)
        if questions:
            return self._clarification(plan, questions, outcome.degraded)
        return self._response(plan, outcome)

    def execute(self, plan: QueryPlan) -> SearchResponse:
        """Run one plan as it is: no clarification, no broader search."""
        connection = get_connection(self._db_path)
        try:
            return replace(self._response(plan, self._run(plan, connection)),
                           alternative_readings=L.alternative_readings(plan, {}))
        finally:
            connection.close()

    # --- modes -------------------------------------------------------------------------------------

    def _run(self, plan: QueryPlan, connection: sqlite3.Connection, relaxed: frozenset[int] = frozenset(),
             broader: bool = False) -> _Outcome:
        scope = _scope_item(connection, self._workspace, self._within)
        constraints = _Constraints(plan, connection, relaxed, scope)
        outcome = _Outcome(warnings=list(plan.warnings))
        if plan.degraded:
            outcome.degraded.append(Degradation("planning", "planning failed; the whole query was searched as "
                                                            "text, with no constraints"))
        mode = plan.mode
        if mode is QueryMode.IDENTITY:
            self._identity(plan, constraints, connection, outcome)
        elif mode in (QueryMode.METADATA_ONLY, QueryMode.RECENT):
            self._metadata_only(plan, constraints, connection, outcome)
        elif mode is QueryMode.TOPICAL:
            self._topical(plan, constraints, connection, outcome, broader)
        if constraints.relaxed:
            # Every result labels every constraint; `relaxed` lists the relaxed ones it misses (§17).
            zone = plan.reference_time.tzinfo
            for result in outcome.results:
                assert result.document is not None
                labels = constraints.relaxed_labels(
                    {"document_id": result.document_id, "extension": result.document.extension,
                     "size": result.document.size, "created_at": result.document.created_at,
                     "modified_at": result.document.modified_at}, connection, zone)
                result.constraints = sorted(result.constraints + labels,
                                            key=lambda l: next(i for i, c in enumerate(plan.constraints)
                                                               if c.field.value == l.field and c.evidence.span.text == l.span))
                result.relaxed = [l for l in labels if l.status is not Satisfaction.SATISFIED]
        if broader:
            for result in outcome.results:
                if result.group is not ResultGroup.STALE_CONTENT:
                    result.group = ResultGroup.BROADER
        return outcome

    def _result(self, row, constraints: _Constraints, plan: QueryPlan, **fields) -> SearchResult:
        values = _values(row)
        labels = constraints.labels(values)
        return SearchResult(document_id=int(row["id"]), document=document_metadata(row), constraints=labels,
                            date_basis=L.date_basis([i.constraint for i in constraints.items]), **fields)

    def _identity(self, plan: QueryPlan, constraints: _Constraints, connection: sqlite3.Connection,
                  outcome: _Outcome) -> None:
        matches = _identity_matches(connection, plan.identity_probes)
        eligible = {doc_id: m for doc_id, m in matches.items() if constraints.hard_hold(_values(m[0]))}
        items = [Scored(doc_id, tier=m[1]) for doc_id, m in eligible.items()]
        first, _, other = place(items, order_key, lambda s: constraints.is_preferred(_values(eligible[s.document_id][0])),
                                lambda s: False, lambda s: s.base)
        for rank, item in enumerate((first + other)[:self._identity_budget], start=1):
            row, tier, probe = eligible[item.document_id]
            result = self._result(row, constraints, plan, identity_tier=tier,
                                  channel_ranks={RetrievalChannel.IDENTITY.value: rank})
            result.evidence, _ = L.evidence({}, (tier, probe), [], self._satisfied(result))
            outcome.results.append(result)
        outcome.sort_basis = "identity"

    def _metadata_only(self, plan: QueryPlan, constraints: _Constraints, connection: sqlite3.Connection,
                       outcome: _Outcome) -> None:
        """Files matching the stated metadata, in a stated order, never by topical relevance (§14.1).
        Each listed file satisfies every hard constraint and at least one other stated criterion;
        files meeting every strict-preferred constraint come first (D-031). With only vague signals,
        every eligible file is listed in the order they ask for."""
        required = [i.predicate for i in constraints.hard if i.predicate is not None]
        criteria = [i.predicate for i in constraints.items
                    if i.predicate is not None and i.enforcement is not Enforcement.HARD]
        preferred = [i.predicate for i in constraints.preferred if i.predicate is not None]
        order, outcome.sort_basis = _order(plan, constraints)
        rows = metadata_documents(connection, required, criteria, preferred, order,
                                  min(self._metadata_budget, _wanted(plan) or self._metadata_budget))
        for row in rows:
            if not constraints.hard_hold(_values(row)):  # invariant 6, whatever the query said
                continue
            result = self._result(row, constraints, plan)
            result.evidence, _ = L.evidence({}, None, [], self._satisfied(result))
            outcome.results.append(result)

    def _topical(self, plan: QueryPlan, constraints: _Constraints, connection: sqlite3.Connection,
                 outcome: _Outcome, broader: bool) -> None:
        U = constraints.conditions(constraints.hard)
        H = constraints.conditions(constraints.preferred)
        phrases = [q.text for q in plan.quoted_phrases]
        store = self._resolve_store(outcome)

        # 1. Channels, each in its own lane pair; a failure affects only that channel.
        jobs = self._channel_jobs(plan, store, phrases, outcome)
        raw = self._run_channels(jobs, U, H if constraints.preferred else None, outcome)
        active = len(raw)

        # 2. Admission against SQLite, then MaxP and the lane merge per channel.
        current: dict[RetrievalChannel, list[Hit]] = {}
        stale: dict[RetrievalChannel, list[Hit]] = {}
        for channel, lanes in raw.items():
            key, higher = _SCORE_KEY[channel]
            merged_current, merged_stale = [], []
            for rows in lanes:
                if channel in _CONTENT:
                    admitted = admit_chunks(rows, connection, U).rows
                    merged_current.append(maxp(admitted, key, higher))
                    if broader:
                        live = {(r["document_id"], r["chunk_index"]) for r in admitted}
                        old = [r for r in admit_chunks(rows, connection, U, allow_stale=True).rows
                               if (r["document_id"], r["chunk_index"]) not in live]
                        merged_stale.append(maxp(old, key, higher))
                else:
                    merged_current.append(maxp(admit_filenames(rows, connection, U).rows, key, higher))
            current[channel] = merge_lanes(merged_current[0], merged_current[1] if len(merged_current) > 1 else [],
                                           higher)
            if broader and merged_stale:
                stale[channel] = merge_lanes(merged_stale[0], merged_stale[1] if len(merged_stale) > 1 else [], higher)

        # 2b. Names and folder names, compared in SQLite: joined words, capitals and digits don't matter (names.py).
        named = match_names(file_names(connection), plan.topic.lexical_text) if plan.topic.lexical_text.strip() else {}
        said = {stem for _, stem in words_of(plan.topic.lexical_text)}
        if named:
            by_name = self._named_hits(connection, constraints, named)
            outcome.name_has_all = len(said) > 1 and any(said <= named[h.document_id].in_name for h in by_name)
            known = {h.document_id for h in by_name}
            current[RetrievalChannel.TITLE_BM25] = by_name + [h for h in current.get(RetrievalChannel.TITLE_BM25, [])
                                                              if h.document_id not in known][:FILENAME_BUDGET]
            active = max(active, len(current))

        # 3. Identity channel (SQLite) under the same hard constraints.
        identity = {doc_id: m for doc_id, m in _identity_matches(connection, plan.identity_probes).items()
                    if constraints.hard_hold(_values(m[0]))}

        # 4. Quoted phrases: every candidate must contain every phrase in its current text (§14.5).
        candidates = set(identity) | {h.document_id for hits in current.values() for h in hits}
        if phrases:
            candidates = self._verified(store, connection, phrases, U, candidates, allow_stale=False, outcome=outcome)

        # 5. Hydrate from SQLite and re-check every hard constraint on its values (invariants 5, 6).
        documents = {doc_id: row for doc_id, row in get_documents_by_ids(connection, sorted(candidates)).items()
                     if constraints.hard_hold(_values(row))}

        # 6. Fusion over the topical channels (identity orders by tier, not by a fusion vote).
        rankings = {channel.value: [h.document_id for h in hits if h.document_id in documents]
                    for channel, hits in current.items()}
        fused = fuse(rankings, active)
        hits_by_doc: dict[int, dict[RetrievalChannel, Hit]] = {}
        ranks: dict[int, dict[str, int]] = {}
        for channel, hits in current.items():
            for rank, document_id in enumerate(rankings[channel.value], start=1):
                hits_by_doc.setdefault(document_id, {})[channel] = next(h for h in hits if h.document_id == document_id)
                ranks.setdefault(document_id, {})[channel.value] = rank
        scored = {}
        for document_id, row in documents.items():
            values = _values(row)
            base = fused.get(document_id, 0.0) + (lift(named.get(document_id), said) / active if active else 0.0)
            adjustment = soft_adjustment(constraints.status(i, values) for i in constraints.soft)
            tier = identity[document_id][1] if document_id in identity else IdentityTier.NONE
            best = min(ranks.get(document_id, {}).values(), default=None)
            scored[document_id] = Scored(document_id, tier, base + adjustment, base, best)

        key = order_key if plan.sort is None else _explicit_key(plan, documents)
        outcome.sort_basis = "relevance" if plan.sort is None else _sort_basis(plan)
        first, alternatives, other = place(
            list(scored.values()), key, lambda s: constraints.is_preferred(_values(documents[s.document_id])),
            lambda s: constraints.may_be_alternative(_values(documents[s.document_id])), lambda s: s.base)
        topic = plan.topic.lexical_text
        terms = query_terms(plan)
        outcome.confident_count = 0
        sections = []
        for group, items in ((ResultGroup.PRIMARY, first), (ResultGroup.ALTERNATIVE, alternatives),
                             (ResultGroup.PRIMARY, other)):
            section_start = len(outcome.results)
            for item in items:
                row = documents[item.document_id]
                result = self._result(row, constraints, plan, group=group, identity_tier=item.tier,
                                      final_score=item.adjusted, topical_score=item.base,
                                      metadata_adjustment=item.adjusted - item.base,
                                      channel_ranks=dict(ranks.get(item.document_id, {})),
                                      channel_scores={c.value: h.score for c, h in
                                                      hits_by_doc.get(item.document_id, {}).items()})
                if group is ResultGroup.ALTERNATIVE:
                    result.alternative_reason = L.alternative_reason(
                        L.unmet(result.constraints, Enforcement.STRICT_PREFERRED.value), topic)
                identity_evidence = identity[item.document_id][1:] if item.document_id in identity else None
                result.evidence, result.passages = L.evidence(hits_by_doc.get(item.document_id, {}),
                                                              identity_evidence, phrases, self._satisfied(result))
                outcome.results.append(result)
            sections.append(slice(section_start, len(outcome.results)))
        self._by_strength(terms, outcome, sections, by_relevance=plan.sort is None, named=named)

        if broader:
            self._stale_group(plan, constraints, connection, store, phrases, U, stale, documents, outcome)

    @staticmethod
    def _named_hits(connection: sqlite3.Connection, constraints: _Constraints, named: dict[int, NameMatch]) -> list[Hit]:
        """The best FILENAME_BUDGET files by name that meet every hard constraint, as a channel's hits."""
        order = sorted(named, key=lambda d: (-named[d].score, d))
        hits: list[Hit] = []
        for start in range(0, len(order), 200):
            part = order[start:start + 200]
            rows = get_documents_by_ids(connection, part)
            for document_id in part:
                if (row := rows.get(document_id)) is not None and constraints.hard_hold(_values(row)):
                    hits.append(Hit(document_id, named[document_id].score, {"filename_text": row["filename"]}))
                    if len(hits) == FILENAME_BUDGET:
                        return hits
        return hits

    @staticmethod
    def _by_strength(terms: list[str], outcome: _Outcome, sections: Sequence[slice], by_relevance: bool,
                     named: Mapping[int, NameMatch] = MappingProxyType({})) -> None:
        """D-131: within one section (preferred, alternatives, other matches: their order is an invariant), the
        confident results first in their ranked order, then the weaker ones (the nearest neighbours a dense channel
        always returns), each labelled with its evidence. Nothing is dropped; a search with no confident result
        says so (application/search/confidence.py, calibrated in eval/d131/calibrate.py).
        D-139: in a relevance order, confident results that only share words come after the other confident ones. One
        common word in a file's name wins both filename channels, and those votes outranked files about the topic."""
        strengths = [assess(result, terms, named.get(result.document_id)) for result in outcome.results]
        for i in only_common_words(strengths, terms):
            strengths[i] = replace(strengths[i], confident=False, label="weak", why=("only the more common words",))
        judged = list(zip(outcome.results, strengths))
        for section in sections:
            confident, words_only, weak = [], [], []  # in a relevance order "High" comes before "Medium": order and label agree
            for result, strength in judged[section]:
                result.strength, result.strength_why = strength.label, strength.why
                (weak if not strength.confident else words_only if by_relevance and strength.words_only
                 else confident).append(result)
            if by_relevance:
                confident.sort(key=lambda r: r.strength != "strong")
            outcome.results[section] = confident + words_only + weak
            outcome.confident_count = (outcome.confident_count or 0) + len(confident) + len(words_only)

    def _stale_group(self, plan, constraints, connection, store, phrases, U, stale, shown, outcome) -> None:
        """Matches of an earlier version of a file: opted-in broader search only, in their own
        labelled group, never mixed with current matches (§16.3, D-017)."""
        candidates = {h.document_id for hits in stale.values() for h in hits} - set(shown)
        if phrases and candidates:
            candidates = self._verified(store, connection, phrases, U, candidates, allow_stale=True, outcome=outcome)
        documents = {doc_id: row for doc_id, row in get_documents_by_ids(connection, sorted(candidates)).items()
                     if constraints.hard_hold(_values(row))}
        best: dict[int, tuple[int, dict[RetrievalChannel, Hit]]] = {}
        for channel, hits in stale.items():
            for rank, hit in enumerate((h for h in hits if h.document_id in documents), start=1):
                previous = best.get(hit.document_id, (1 << 30, {}))
                previous[1][channel] = hit
                best[hit.document_id] = (min(previous[0], rank), previous[1])
        for document_id in sorted(best, key=lambda d: (best[d][0], d)):
            row = documents[document_id]
            result = self._result(row, constraints, plan, group=ResultGroup.STALE_CONTENT)
            result.evidence, result.passages = L.evidence(best[document_id][1], None, phrases, self._satisfied(result))
            outcome.results.append(result)

    @staticmethod
    def _satisfied(result: SearchResult) -> list[ConstraintLabel]:
        return [label for label in result.constraints if label.status is Satisfaction.SATISFIED]

    # --- channels ----------------------------------------------------------------------------------

    def _resolve_store(self, outcome: _Outcome) -> Any:
        if self._store_option is not _REGISTRY:
            store = self._store_option
        else:
            from syami.application.index_registry import reader_store

            store = reader_store(self._db_path)  # searches never write LanceDB (G1.2)
        if store is None:
            outcome.degraded.append(Degradation("lancedb", "no active index (a rebuild may be in progress); only "
                                                           "filename and path lookup ran"))
        return store

    def _channel_jobs(self, plan: QueryPlan, store: Any, phrases: Sequence[str], outcome: _Outcome
                      ) -> dict[RetrievalChannel, Callable[[tuple[Condition, ...], int], list[dict[str, Any]]]]:
        if store is None:
            return {}
        lexical = plan.topic.lexical_text.strip()
        content_query = " ".join([lexical, *phrases]).strip()  # §14.4: lexical text + quoted phrases
        jobs: dict[RetrievalChannel, Callable] = {}
        if lexical:
            jobs[RetrievalChannel.TITLE_BM25] = lambda c, n: store.search_filenames_lexical(lexical, n, c)
        if content_query:
            jobs[RetrievalChannel.CONTENT_BM25] = lambda c, n: store.search_chunks_lexical(content_query, n, c)
        dense = plan.topic.dense_text.strip()
        if dense:
            vector = self._query_vector(store, dense, outcome)
            if vector is not None:
                jobs[RetrievalChannel.TITLE_VECTOR] = lambda c, n: store.search_filenames_vector(vector, n, c)
                jobs[RetrievalChannel.CONTENT_VECTOR] = lambda c, n: store.search_chunks_vector(vector, n, c)
        return jobs

    def _query_vector(self, store: Any, text: str, outcome: _Outcome) -> list[float] | None:
        index_model = getattr(store, "model_id", None)
        if self._embedder is None:
            from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

            self._embedder = SentenceTransformerEmbedder()  # offline: the local cache only (D-057)
        model = getattr(self._embedder, "model_id", None)
        effect = "vector channels skipped; filename and content word matches still ran"
        if index_model is not None and model is not None and index_model != model:
            outcome.degraded.append(Degradation("embedding", f"the index holds {index_model} vectors but the query "
                                                             f"model is {model}; {effect}"))
            return None
        try:
            return list(self._embedder.embed_query(text))
        except _EMBEDDING_ERRORS as error:
            outcome.degraded.append(Degradation("embedding", f"query embedding failed ({type(error).__name__}); {effect}"))
            return None

    @staticmethod
    def _run_channels(jobs, U: tuple[Condition, ...], H: tuple[Condition, ...] | None, outcome: _Outcome
                      ) -> dict[RetrievalChannel, list[list[dict[str, Any]]]]:
        """Each channel's relaxed lane under U and, when there are strict-preferred constraints, its
        strict lane under U ∧ H; channels run concurrently. Returns only healthy channels."""
        def run(channel, fetch):
            lanes = [U] if H is None else [U, U + H]
            results = []
            for conditions in lanes:
                if channel in _CONTENT:
                    rows = _top(channel, fetch, conditions, CONTENT_BUDGET)
                    if len(rows) >= CONTENT_BUDGET and len({r["document_id"] for r in rows}) < LOW_DIVERSITY_DOCUMENTS:
                        rows = _top(channel, fetch, conditions, CONTENT_BUDGET_EXPANDED)
                else:
                    rows = _top(channel, fetch, conditions, FILENAME_BUDGET)
                results.append(rows)
            return results

        healthy: dict[RetrievalChannel, list[list[dict[str, Any]]]] = {}
        if not jobs:
            return healthy
        with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
            futures = {channel: pool.submit(run, channel, fetch) for channel, fetch in jobs.items()}
            for channel in sorted(futures, key=lambda c: c.value):
                try:
                    healthy[channel] = futures[channel].result()
                except VectorStoreError as error:
                    logger.warning("Search channel %s failed (%s).", channel.value, type(error).__name__)
                    outcome.degraded.append(Degradation(channel.value, f"failed ({type(error).__name__}); left out of "
                                                                       "fusion, the other channels still ran"))
        return dict(sorted(healthy.items(), key=lambda kv: kv[0].value))

    def _verified(self, store, connection, phrases, U, candidates: set[int], allow_stale: bool,
                  outcome: _Outcome) -> set[int]:
        """The candidates whose stored text contains every quoted phrase (D-007). The phrase index
        proposes documents; a candidate it did not list (the list was cut at its budget) is checked
        against its own stored chunks. If the check cannot run, no candidate passes: an unverified
        file never appears (invariant 6)."""
        if not candidates:
            return set()
        if store is None:
            outcome.degraded.append(Degradation("quote_verification", "quoted phrases could not be checked without "
                                                                      "the index, so no file is shown"))
            return set()
        try:
            remaining = set(candidates)
            for phrase in phrases:
                hits = store.search_chunks_phrase(phrase, PHRASE_BUDGET, U)
                found = {int(r["document_id"]) for r in admit_chunks(hits.rows, connection, U, allow_stale).rows}
                unlisted = remaining - found if hits.truncated else set()
                found |= {d for d in unlisted if self._contains(store, connection, d, phrase, allow_stale)}
                remaining &= found
            return remaining
        except VectorStoreError as error:
            outcome.degraded.append(Degradation("quote_verification", f"failed ({type(error).__name__}); no file "
                                                                      "can be shown without that check"))
            return set()

    @staticmethod
    def _contains(store, connection, document_id: int, phrase: str, allow_stale: bool) -> bool:
        row = connection.execute("SELECT indexed_chunk_version FROM documents WHERE id = ?", (document_id,)).fetchone()
        if row is None or row["indexed_chunk_version"] is None:
            return False
        chunks = admit_chunks(store.chunk_rows(document_id, int(row["indexed_chunk_version"])), connection,
                              allow_stale=allow_stale).rows
        return any(contains_phrase(c["text"] or "", phrase) for c in chunks)

    # --- broader search ----------------------------------------------------------------------------

    def _broader(self, plan: QueryPlan, connection: sqlite3.Connection) -> SearchResponse:
        """Opted-in broader search (§16.3, D-014): soft constraints are relaxed first, then
        strict-preferred ones; hard constraints and quoted phrases never. Stale-content matches
        appear only here, in their own group."""
        soft = frozenset(i for i, c in enumerate(plan.constraints) if c.enforcement is Enforcement.SOFT)
        preferred = frozenset(i for i, c in enumerate(plan.constraints) if c.enforcement is Enforcement.STRICT_PREFERRED)
        outcome = self._run(plan, connection, soft, broader=True)
        if not [r for r in outcome.results if r.group is ResultGroup.BROADER] and preferred:
            outcome = self._run(plan, connection, soft | preferred, broader=True)
        return self._response(plan, outcome, broader=True)

    # --- clarification -----------------------------------------------------------------------------

    def _fixed_questions(self, plan: QueryPlan, answers: Mapping[int, str], connection: sqlite3.Connection
                         ) -> list[ClarificationQuestion]:
        """Asked whatever the results (§13.3): "recent files" without a date field, and a folder no
        indexed file is in (§11; another folder is never substituted)."""
        questions = []
        for ambiguity in plan.ambiguities:
            if ambiguity.ask and ambiguity.span.start not in answers:
                questions.append(_question(ambiguity))
        for constraint in plan.constraints:
            if constraint.field is Field.FOLDER and not any_document_where(connection, predicate_folder(constraint.value)):
                questions.append(ClarificationQuestion(
                    f"No indexed folder is named '{constraint.value}'. Check the folder name, or search without it.",
                    "unknown_folder"))
        return questions

    def _material_questions(self, raw_query: str, plan: QueryPlan, answers: Mapping[int, str],
                            outcome: _Outcome, connection: sqlite3.Connection) -> list[ClarificationQuestion]:
        """D-009: at most two alternative readings, each changing one ambiguity, are run internally;
        a question is asked only for those whose top-10 membership differs from the default's.

        A format word read as part of the topic is not compared (D-009 amendment, 2026-12-02): its
        topic reading is taken, and the file-type reading is shown as a label (`alternative_readings`)."""
        pending = [a for a in plan.ambiguities
                   if not a.ask and a.span.start not in answers and not L.is_type_cue(a)]
        if any("created=year" in a.readings for a in pending) and outcome.name_has_all:
            pending = [a for a in pending if "created=year" not in a.readings]  # "budget 2025" is budget-2025.xlsx
        questions = []
        for ambiguity in pending[:MAX_READINGS - 1]:
            alternative = next(r for r in ambiguity.readings if r != ambiguity.chosen)
            reading = self._plan(raw_query, {**answers, ambiguity.span.start: alternative})
            if reading == plan:
                continue
            if self._run(reading, connection).top_ids() != outcome.top_ids():
                questions.append(_question(ambiguity))
        return questions

    def _clarification(self, plan: QueryPlan, questions: Sequence[ClarificationQuestion],
                       degraded: Sequence[Degradation] = ()) -> SearchResponse:
        return SearchResponse(plan=plan, state=ResponseState.CLARIFICATION_REQUIRED,
                              clarification=Clarification(tuple(questions), ANSWER_SYNTAX),
                              interpretation=L.interpretation(plan.constraints), degraded=tuple(degraded),
                              warnings=tuple(plan.warnings))

    # --- response ----------------------------------------------------------------------------------

    def _response(self, plan: QueryPlan, outcome: _Outcome, broader: bool = False) -> SearchResponse:
        results = tuple(outcome.results)
        offer = None
        if not results and not broader:
            order = sorted(plan.constraints, key=lambda c: c.enforcement is not Enforcement.SOFT)
            offer = tuple(L.constraint_label(c) for c in order if c.enforcement is not Enforcement.HARD)
        return SearchResponse(
            plan=plan, state=ResponseState.RESULTS if results else ResponseState.NO_RESULTS, results=results,
            interpretation=L.interpretation(plan.constraints), sort_basis=outcome.sort_basis,
            broader_search_available=offer, degraded=tuple(outcome.degraded), warnings=tuple(outcome.warnings),
            confident_count=outcome.confident_count)


# --- helpers ---------------------------------------------------------------------------------------------

def _top(channel: RetrievalChannel, fetch: Callable, conditions: tuple[Condition, ...], budget: int
         ) -> list[dict[str, Any]]:
    """The channel's best `budget` rows, the same on every run (invariant 9).

    The engine breaks score ties arbitrarily, so a tie at the budget boundary would change which rows
    are kept. Twice the budget is fetched and sorted by score, document and chunk, then cut at the
    budget. If the tied score at the cut also ends the fetched page, more rows with that score may
    exist unseen, so every row with that score is dropped instead."""
    key, higher = _SCORE_KEY[channel]
    page = 2 * budget
    rows = fetch(conditions, page)
    rows = sorted(rows, key=lambda r: (-float(r[key]) if higher else float(r[key]), int(r["document_id"]),
                                       int(r.get("chunk_index") or 0)))
    if len(rows) <= budget:
        return rows
    cut = float(rows[budget - 1][key])
    if len(rows) >= page and float(rows[-1][key]) == cut:
        return [r for r in rows if float(r[key]) != cut][:budget]
    return rows[:budget]


_READING_TEXT = {"created": "when the file was created on this disk", "modified": "when the file was last modified",
                 "topic": "part of what the file is about", "recency": "the most recent files",
                 "created=year": "the year the file was created"}


def _question(ambiguity: Ambiguity) -> ClarificationQuestion:
    span = ambiguity.span.text
    if ambiguity.readings == ("created", "modified"):
        reason = "recent_files" if ambiguity.reason == "recent_files" else "date_field"
        text = f"Does '{span}' mean when files were created on this disk, or when they were last modified?"
    else:
        reason = "ambiguous_cue"
        text = f"Is '{span}' part of what the file is about, or a condition on the file?"
    options = tuple(ClarificationOption(_READING_TEXT.get(r, r.replace("type=", "a ") + " file" if r.startswith("type=")
                                                          else r), {ambiguity.span.start: r})
                    for r in ambiguity.readings)
    return ClarificationQuestion(text, reason, options)


def _order(plan: QueryPlan, constraints: _Constraints) -> tuple[list[tuple[str, bool]], str]:
    """Metadata-only order (§14.1): an explicit sort; else the constrained date field, newest first
    (D-029); else a vague size word's direction; else created, newest first (D-032)."""
    if plan.sort is not None:
        return [(_SORT_COLUMNS[plan.sort.field], plan.sort.descending)], _sort_basis(plan)
    for item in constraints.items:  # "above 100 MB": the largest first
        if isinstance(item.constraint.value, SizeBound) and item.constraint.value.op == ">":
            return [("size", True)], "size_desc"
    for item in constraints.items:
        if item.constraint.field in DATE_FIELDS:
            return [(f"{item.constraint.field.value}_at", True)], f"{item.constraint.field.value}_desc"
    for item in constraints.items:
        if item.constraint.field is Field.SIZE and item.vague:
            descending = VAGUE_SIZE_WORDS.get(item.constraint.vague or "", ">") == ">"
            return [("size", descending)], f"size_{'desc' if descending else 'asc'}"
    return [("created_at", True)], "created_desc"


def _wanted(plan: QueryPlan) -> int | None:
    """"top 5": that many files. "The largest" is answered by name, with the files after it still listed."""
    return plan.sort.count if plan.sort is not None and (plan.sort.count or 0) > 1 else None


def _sort_basis(plan: QueryPlan) -> str:
    assert plan.sort is not None
    return f"{plan.sort.field}_{'desc' if plan.sort.descending else 'asc'}"


def _explicit_key(plan: QueryPlan, documents: Mapping[int, Any]) -> Callable[[Scored], tuple]:
    """An explicit sort request orders results within each section; relevance breaks ties."""
    assert plan.sort is not None
    column, descending = _SORT_COLUMNS[plan.sort.field], plan.sort.descending

    def key(item: Scored) -> tuple:
        value = documents[item.document_id][column]
        if isinstance(value, str):
            value = tuple(-ord(ch) for ch in value) if descending else value
        elif descending:
            value = -value
        return (value, *order_key(item))
    return key


def _identity_matches(connection: sqlite3.Connection, probes: Sequence[IdentityProbe]
                      ) -> dict[int, tuple[sqlite3.Row, IdentityTier, str]]:
    """Every live document an identity probe names, by normalised equality on the indexed keys
    (§12; never substring search), with the best tier per document and the probe that gave it.
    No budget is applied here, so hard constraints are checked before it."""
    best: dict[int, tuple[sqlite3.Row, IdentityTier, str]] = {}

    def offer(rows: Sequence[sqlite3.Row], tier: IdentityTier, probe: IdentityProbe) -> None:
        from syami.application.search.ranking import TIER_ORDER

        for row in rows:
            current = best.get(row["id"])
            if current is None or TIER_ORDER[tier] < TIER_ORDER[current[1]]:
                best[row["id"]] = (row, tier, probe.raw)

    for probe in probes:
        if probe.kind is IdentityKind.PATH:
            if _ABSOLUTE.match(probe.raw):
                key = normalize_path_key(os.path.expanduser(probe.raw))
                offer(get_documents_by_path_key(connection, key, limit=None), IdentityTier.EXACT_PATH, probe)
            else:
                # A relative path names the file by its last segments: equality on the filename key,
                # then the stored path must end with the whole relative path at a segment boundary
                # ("reports/budget.xlsx" never matches ".../old_reports/budget.xlsx").
                suffix = _relative_path_key(probe.raw)
                name = suffix.rsplit("/", 1)[-1]
                rows = get_documents_by_filename_key(connection, normalize_filename_key(name), limit=None)
                offer([r for r in rows if r["path_key"].endswith("/" + suffix)], IdentityTier.EXACT_PATH, probe)
        elif probe.kind is IdentityKind.FILENAME:
            offer(get_documents_by_filename_key(connection, probe.normalised, limit=None),
                  IdentityTier.EXACT_FILENAME, probe)
        else:
            # An identifier may be a whole filename without a known extension ("Makefile.v2") or a
            # stem ("IAI_Endsem" for "IAI Endsem.pdf").
            offer(get_documents_by_filename_key(connection, normalize_filename_key(probe.raw), limit=None),
                  IdentityTier.EXACT_FILENAME, probe)
            offer(get_documents_by_stem_key(connection, probe.normalised, limit=None), IdentityTier.IDENTIFIER, probe)
    return best


def _relative_path_key(raw: str) -> str:
    """A relative path in the form of `path_key` (domain.search.normalize_path_key), without
    resolving it against the working directory."""
    text = os.path.normcase(os.path.normpath(raw))
    return unicodedata.normalize("NFKC", text).strip().replace("\\", "/").strip("/")
