"""Planner v2 (S5): contract invariants, enforcement table, contrast pairs, dates, quotes,
operators, folders, identity and degradation (QUERY_ARCHITECTURE §5–§13)."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import random

import pytest

from syami.application.search import planning
from syami.application.search.planning import QueryPlanner, plan_query
from syami.application.search.planning import planner as planner_module
from syami.domain.query_plan import (
    DateRange,
    Enforcement,
    Field,
    IdentityKind,
    Interpretation,
    QueryMode,
    Restrictiveness,
    SizeBound,
    enforcement_for,
)

IST = timezone(timedelta(hours=5, minutes=30))
SATURDAY = datetime(2026, 9, 12, 12, 0, tzinfo=IST)  # the H-001 reference time
THURSDAY = datetime(2026, 11, 26, 12, 0, tzinfo=IST)  # the gold-plan reference time


def plan(query, reference=THURSDAY):
    return QueryPlanner(reference).plan(query)


def only(p, field):
    found = [c for c in p.constraints if c.field is field]
    assert len(found) == 1, (field, p.constraints)
    return found[0]


def topic_words(p):
    return p.topic.lexical_text.lower().split()


# --- contract (§5) -----------------------------------------------------------------------------------

def test_enforcement_table_matches_d004():
    E, D, V = Interpretation.EXPLICIT, Interpretation.DESCRIPTIVE, Interpretation.VAGUE
    R, P, H = Restrictiveness.RESTRICTIVE, Restrictiveness.PLAIN, Restrictiveness.HEDGED
    for interpretation in (E, D):
        assert enforcement_for(interpretation, R) is Enforcement.HARD
        assert enforcement_for(interpretation, P) is Enforcement.STRICT_PREFERRED
        assert enforcement_for(interpretation, H) is Enforcement.SOFT
    assert all(enforcement_for(V, r) is Enforcement.SOFT for r in (R, P, H))


QUERIES = [
    "only PDFs about kalman filters from last week", "presentation slides about system design",
    "I'm looking for my friend's notes on calculus", 'type:pdf,docx "write-ahead log" modified:2026-01..2026-03',
    "C:\\Users\\Alice Smith\\Documents\\Project Proposal.docx", "budget spreadsheets under financial records folder",
    "maybe a Word document about compiler optimization", "PDFs larger than 10MB in my Downloads",
]


@pytest.mark.parametrize("query", QUERIES)
def test_spans_are_in_bounds_and_roles_never_overlap(query):
    p = plan(query)
    planning.validate(p)  # raises on any violation
    assert not p.degraded


@pytest.mark.parametrize("query", QUERIES)
def test_same_input_and_reference_time_give_the_same_plan(query):
    assert plan(query) == plan(query)
    assert plan(query).to_dict() == plan(query).to_dict()
    json.dumps(plan(query).to_dict())


def test_arbitrary_quotes_and_symbols_never_crash_or_degrade():
    rng = random.Random(7)
    alphabet = "ab 'pdf\"\u201c\u201d\u2018\u2019:./\\-_ type: in: 2026 only maybe ..,?"
    for _ in range(400):
        query = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        p = plan(query)
        planning.validate(p)
        assert not p.degraded, query


def test_mixed_cues_operators_and_quotes_never_overlap():
    """Seeded fuzz over cue words: every plan validates, so no role span ever overlaps another."""
    words = ["only", "maybe", "pdf", "PDFs", "word", "document", "in", "the", "folder", "Downloads", "last", "week",
             "from", "march", "2024", "2026-03", "type:pdf", "folder:x", "size:>1mb", '"', "'", "it's", "notes",
             "about", "not", "recent", "files", "C:\\a\\b.pdf", "a/b", "x_y", ",", "?", "created", "modified",
             "recently", "large", "slides", "in:", "name:q", "-x", "OR", 'folder:"a b"', "'q r'", "since", "edited",
             "2026-01..2026-02", "created:2026", "most", "latest", "smaller than 5 MB", "newest first", "report.pdf"]
    rng = random.Random(11)
    for _ in range(3000):
        query = " ".join(rng.choice(words) for _ in range(rng.randint(1, 10)))
        if rng.random() < 0.3:
            query = query.replace(" ", "", rng.randint(0, 3))
        assert not plan(query).degraded, query


def test_planning_failure_gives_a_degraded_plan_with_no_constraints(monkeypatch):
    def broken(self):
        raise RuntimeError("bug")

    monkeypatch.setattr(planner_module._Planning, "types", broken)
    p = plan("only PDFs about kalman filters")
    assert p.degraded and p.constraints == () and p.topic.lexical_text == "only PDFs about kalman filters"
    assert p.warnings


def test_an_invalid_plan_is_degraded(monkeypatch):
    monkeypatch.setattr(planner_module, "validate", lambda p: (_ for _ in ()).throw(planning.PlanInvalid("x")))
    assert plan("PDFs about raft").degraded


def test_normalisation_folds_smart_quotes_and_whitespace():
    p = plan("find  \u201cKalman   filter\u201d\t notes")
    assert p.normalised == 'find "Kalman filter" notes' and [q.text for q in p.quoted_phrases] == ["Kalman filter"]


def test_naive_reference_time_is_made_time_zone_aware():
    assert plan("files from today", datetime(2026, 11, 26, 12)).reference_time.tzinfo is not None


# --- types and frames (§6, §10, D-005, D-012, D-029) --------------------------------------------------

@pytest.mark.parametrize("query, enforcement", [
    ("only PDFs about raft", Enforcement.HARD), ("PDFs about raft", Enforcement.STRICT_PREFERRED),
    ("raft consensus, probably a PDF", Enforcement.SOFT), ("raft, pdf? not sure", Enforcement.SOFT),
    ("raft consensus only Word documents", Enforcement.HARD), ("type:pdf raft", Enforcement.HARD),
])
def test_restrictiveness_sets_enforcement(query, enforcement):
    assert only(plan(query), Field.TYPE).enforcement is enforcement


@pytest.mark.parametrize("file_query, topic_query, word", [
    ("Word document about embeddings", "word embeddings tutorial", "word"),
    ("text files about classification", "text classification survey", "text"),
    ("slides about rehearsal", "presentation skills and rehearsal", "presentation"),
    ("PDF about Word document templates", "notes on PDF formatting and rendering", "pdf"),
    ("kalman steps, maybe a Markdown file", "Markdown syntax for headings", "markdown"),
])
def test_contrast_pairs_file_frame_vs_topic_frame(file_query, topic_query, word):
    assert any(c.field is Field.TYPE for c in plan(file_query).constraints)
    topical = plan(topic_query)
    assert not any(c.field is Field.TYPE for c in topical.constraints)
    assert any(word in a.span.text.lower() for a in topical.ambiguities)  # recorded, never a constraint
    assert word in topic_words(topical)  # the word stays in the topic (PRINCIPLES 6)


def test_type_vocabulary_and_descriptive_cues():
    assert only(plan("Word documents about raft"), Field.TYPE).value == (".docx", ".doc")  # D-029
    slides = only(plan("presentation slides about system design"), Field.TYPE)
    assert slides.value == (".pptx", ".ppt") and slides.interpretation is Interpretation.DESCRIPTIVE  # D-012
    assert only(plan("text file about spam"), Field.TYPE).value == (".txt",)
    assert only(plan("ext:md release checklist"), Field.TYPE).value == (".md",)
    assert only(plan("raft notes type:docx"), Field.TYPE).value == (".docx", ".doc")


def test_several_types_are_one_constraint_on_their_union():
    c = only(plan("PDFs or Word documents about raft"), Field.TYPE)
    assert set(c.value) == {".pdf", ".docx", ".doc"} and c.enforcement is Enforcement.STRICT_PREFERRED


def test_a_format_word_deep_in_a_topic_phrase_is_not_a_type():
    p = plan("word doc about parsing scanned pdfs with OCR")
    assert only(p, Field.TYPE).value == (".docx", ".doc")
    assert "pdfs" in topic_words(p)


def test_negated_type_is_kept_as_text_with_a_warning():
    p = plan("virtual memory paging, not the pdf")
    assert not p.constraints and "pdf" in topic_words(p) and any("can't be left out" in w for w in p.warnings)


# --- dates (§9, D-010, D-011, D-029) ------------------------------------------------------------------

def date_range(query, reference=THURSDAY):
    c = next(c for c in plan(query, reference).constraints if c.field in (Field.CREATED, Field.MODIFIED))
    return c.value


@pytest.mark.parametrize("query, expected", [
    ("files from today", (date(2026, 11, 26), date(2026, 11, 26))),
    ("files from yesterday", (date(2026, 11, 25), date(2026, 11, 25))),
    ("files from this week", (date(2026, 11, 23), date(2026, 11, 26))),  # Monday to today
    ("files from last week", (date(2026, 11, 16), date(2026, 11, 22))),  # previous Monday–Sunday
    ("files from in the last week", (date(2026, 11, 19), date(2026, 11, 26))),  # trailing seven days
    ("files from the past 3 months", (date(2026, 8, 26), date(2026, 11, 26))),
    ("files from last month", (date(2026, 10, 1), date(2026, 10, 31))),
    ("files from last year", (date(2025, 1, 1), date(2025, 12, 31))),
    ("files made in march", (date(2026, 3, 1), date(2026, 3, 31))),
    ("files created in March this year", (date(2026, 3, 1), date(2026, 3, 31))),
    ("files from March 2025", (date(2025, 3, 1), date(2025, 3, 31))),
    ("files from in 2024", (date(2024, 1, 1), date(2024, 12, 31))),
    ("files from 2026-03-14", (date(2026, 3, 14), date(2026, 3, 14))),
])
def test_calendar_and_trailing_phrases(query, expected):
    assert date_range(query) == DateRange(*expected)


def test_month_without_a_year_is_the_most_recent_past_one():
    january = datetime(2027, 1, 10, 9, 0, tzinfo=IST)
    assert date_range("notes from December", january) == DateRange(date(2026, 12, 1), date(2026, 12, 31))
    in_march = datetime(2026, 3, 15, 9, 0, tzinfo=IST)
    assert date_range("notes from March", in_march) == DateRange(date(2026, 3, 1), date(2026, 3, 15))


def test_week_month_and_year_edges():
    monday = datetime(2026, 11, 23, 0, 30, tzinfo=IST)
    assert date_range("files from last week", monday) == DateRange(date(2026, 11, 16), date(2026, 11, 22))
    assert date_range("files from this week", monday) == DateRange(date(2026, 11, 23), date(2026, 11, 23))
    new_year = datetime(2027, 1, 1, 8, 0, tzinfo=IST)
    assert date_range("files from last month", new_year) == DateRange(date(2026, 12, 1), date(2026, 12, 31))
    assert date_range("files from last year", new_year) == DateRange(date(2026, 1, 1), date(2026, 12, 31))
    assert date_range("files from this month", new_year) == DateRange(date(2027, 1, 1), date(2027, 1, 1))


def test_last_week_and_in_the_last_week_differ():
    assert date_range("notes from last week") != date_range("notes from in the last week")


def test_date_field_words_and_the_created_default():
    edited = plan("kalman file created over a year ago, edited last week")
    assert only(edited, Field.MODIFIED).field_stated and not any(c.field is Field.CREATED for c in edited.constraints)
    default = plan("virtual memory page tables from last week")
    c = only(default, Field.CREATED)
    assert c.field_stated is False  # D-011: created by default, both readings compared in S6
    assert any(a.reason == "date field not stated" and a.readings == ("created", "modified") for a in default.ambiguities)


def test_vague_dates_make_no_window():
    p = plan("physics lab notes from last semester")
    assert not p.constraints and "semester" in topic_words(p) and p.warnings
    recent = plan("budget file, updated recently")
    c = only(recent, Field.MODIFIED)
    assert c.value is None and c.interpretation is Interpretation.VAGUE and c.enforcement is Enforcement.SOFT


def test_recent_files_always_asks_and_latest_research_is_topic():
    recent = plan("show recent files")
    assert recent.mode is QueryMode.RECENT and any(a.ask for a in recent.ambiguities)
    research = plan("latest research on transformers")
    assert not research.constraints and "latest" in topic_words(research)
    assert not plan("recently modified files").ambiguities  # the field is stated: no question


def test_a_bare_year_in_the_topic_is_ambiguous_not_a_constraint():
    p = plan("history of 2024 presidential election")
    assert not p.constraints and "2024" in topic_words(p) and p.ambiguities


# --- quotes, operators, sizes, folders, identity -------------------------------------------------------

def test_apostrophes_inside_words_are_not_quotes():
    p = plan("I'm looking for my friend's notes on calculus")
    assert p.quoted_phrases == () and "friend's" in topic_words(p) and "calculus" in topic_words(p)


def test_single_quotes_at_word_boundaries_and_unbalanced_quotes():
    p = plan("guide with 'what is IOC in Spring' and it's fine")
    assert [q.text for q in p.quoted_phrases] == ["what is IOC in Spring"]
    unbalanced = plan('notes about "raft consensus')
    assert unbalanced.quoted_phrases == () and "raft" in topic_words(unbalanced) and unbalanced.warnings


def test_operators_are_hard_and_malformed_ones_stay_text():
    p = plan('folder:"college projects" size:>10MB created:2026-01..2026-02 raft')
    assert only(p, Field.FOLDER).value == "college projects"
    assert only(p, Field.SIZE).value == SizeBound(">", 10 * 1024 ** 2)
    assert only(p, Field.CREATED).value == DateRange(date(2026, 1, 1), date(2026, 2, 28))
    assert all(c.enforcement is Enforcement.HARD and c.evidence.source == "operator" for c in p.constraints)
    bad = plan("size:huge raft")
    assert not bad.constraints and "huge" in bad.topic.lexical_text and any("is not a filter" in w for w in bad.warnings)
    assert any("left out with a minus" in w for w in plan("before:2026 raft -draft").warnings)


def test_name_operator_follows_its_gate():
    assert only(plan("name:budget report"), Field.NAME).value == "budget"


@pytest.mark.parametrize("query, phrase", [
    ('"id: 42, name: Alpha, type: sensor reading"', "id: 42, name: Alpha, type: sensor reading"),
    ('"folder: archive size: 10MB"', "folder: archive size: 10MB"),
    ("'type:pdf summary'", "type:pdf summary"),
    ('notes with "created: yesterday" in them', "created: yesterday"),
])
def test_operator_words_inside_quotes_are_text(query, phrase):
    """D-127 (owner, 2026-12-15): inside a quoted phrase every word is text, operator words included."""
    p = plan(query)
    assert [q.text for q in p.quoted_phrases] == [phrase]
    assert not any(c.evidence.source == "operator" for c in p.constraints)
    assert not any("operator" in w for w in p.warnings)


def test_operators_outside_quotes_and_quoted_operator_values_still_work():
    p = plan('type:pdf "status: done, name: alpha" name:"quarterly report"')
    assert only(p, Field.NAME).value == "quarterly report"
    assert [c.evidence.source for c in p.constraints if c.field is Field.TYPE] == ["operator"]
    assert [q.text for q in p.quoted_phrases] == ["status: done, name: alpha"]
    assert only(plan('folder:"college projects" raft'), Field.FOLDER).value == "college projects"


def test_sizes_explicit_and_vague():
    assert only(plan("PDFs larger than 10MB"), Field.SIZE).value == SizeBound(">", 10 * 1024 ** 2)
    assert only(plan("text files smaller than 50KB"), Field.SIZE).value == SizeBound("<", 50 * 1024)
    vague = only(plan("large PDFs about machine learning"), Field.SIZE)
    assert vague.value is None and vague.enforcement is Enforcement.SOFT
    assert not any(c.field is Field.SIZE for c in plan("research paper on large language models").constraints)
    assert not plan("lecture model parameter size").constraints


@pytest.mark.parametrize("query, folder", [
    ("find notes on docker inside my devops folder", "devops"),
    ("clustered indexes in the DBMS folder", "dbms"),
    ("page faults in Operating Systems folder", "operating systems"),
    ("find scripts in the folder utility_tools", "utility_tools"),
    ("PDFs in my Downloads", "downloads"),
])
def test_named_folders_are_exact_segments(query, folder):
    c = only(plan(query), Field.FOLDER)
    assert c.value == folder and c.enforcement is Enforcement.STRICT_PREFERRED  # D-013


def test_folder_like_topics_are_not_folders():
    for query in ("notes about folder structure", "notes about caching in folder structure"):
        assert not plan(query).constraints
    assert only(plan("only in the Archive folder"), Field.FOLDER).enforcement is Enforcement.HARD


@pytest.mark.parametrize("query, kind", [
    ("src/parser.py", IdentityKind.PATH), ("C:\\data\\report_2024.csv", IdentityKind.PATH),
    ("papers/deep learning/attention is all you need.pdf", IdentityKind.PATH),
    ("Machine Learning Final Exam Solutions.pdf", IdentityKind.FILENAME), ("IAI_Endsem", IdentityKind.IDENTIFIER),
    (".env.local", IdentityKind.IDENTIFIER),
])
def test_identity_only_queries_have_no_topic(query, kind):
    p = plan(query)
    assert p.mode is QueryMode.IDENTITY and p.topic.lexical_text == "" and p.identity_probes[0].kind is kind
    assert p.identity_probes[0].raw == query


@pytest.mark.parametrize("query, raw, kind", [
    ('"Annual Budget 2024 Draft.xlsx"', "Annual Budget 2024 Draft.xlsx", IdentityKind.FILENAME),
    ("'Annual Budget 2024 Draft.xlsx'", "Annual Budget 2024 Draft.xlsx", IdentityKind.FILENAME),
    ("\u201cAnnual Budget 2024 Draft.xlsx\u201d", "Annual Budget 2024 Draft.xlsx", IdentityKind.FILENAME),
    ('" report.pdf "', "report.pdf", IdentityKind.FILENAME),
    ('"C:\\Users\\Alice Smith\\Documents\\Project Proposal.docx"',
     "C:\\Users\\Alice Smith\\Documents\\Project Proposal.docx", IdentityKind.PATH),
    ('"papers/deep learning/attention is all you need.pdf"', "papers/deep learning/attention is all you need.pdf",
     IdentityKind.PATH),
])
def test_a_query_that_is_only_a_quoted_filename_or_path_is_identity(query, raw, kind):
    """D-007 amendment (owner review of H11): the quotes delimit a name, so no must-contain phrase."""
    p = plan(query)
    assert p.mode is QueryMode.IDENTITY and p.quoted_phrases == () and p.topic.lexical_text == ""
    assert [(probe.kind, probe.raw) for probe in p.identity_probes] == [(kind, raw)] and not p.constraints


@pytest.mark.parametrize("query, phrase", [
    ('find "Annual Budget 2024 Draft.xlsx"', "Annual Budget 2024 Draft.xlsx"),  # longer query: §8 phrase
    ('budget totals in "Annual Budget 2024 Draft.xlsx"', "Annual Budget 2024 Draft.xlsx"),
    ('"notes about budget.xlsx"', "notes about budget.xlsx"),  # a sentence, not a filename
    ('".env.local"', ".env.local"),  # no known extension
    ('"IAI_Endsem"', "IAI_Endsem"),  # an identifier, not a filename or path
    ('"kalman filter"', "kalman filter"),
])
def test_other_quoted_text_stays_a_hard_phrase(query, phrase):
    p = plan(query)
    assert [q.text for q in p.quoted_phrases] == [phrase] and p.identity_probes == ()
    assert p.mode is QueryMode.TOPICAL


def test_a_slash_between_words_is_not_a_path():
    p = plan("notes on A/B testing")
    assert p.identity_probes == () and "a/b" in topic_words(p)


def test_acronyms_and_short_words_survive():
    assert topic_words(plan("IT policy for remote work")) == ["it", "policy", "remote", "work"]


def test_failure_bank_has_no_harmful_hard_constraint():
    """Every hard constraint the planner makes on the E2 failure bank is a hard constraint in gold."""
    bank = Path(__file__).resolve().parents[2] / "eval" / "data" / "failure_bank" / "failure_bank.jsonl"
    for line in bank.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        p = QueryPlanner(datetime.fromisoformat(record["reference_time"])).plan(record["query"])
        gold_hard = {(c["field"], json.dumps(c["value"])) for c in record["constraints"] if c["enforcement"] == "hard"}
        for c in p.constraints_by(Enforcement.HARD):
            value = list(c.value) if isinstance(c.value, tuple) else c.value
            assert (c.field.value, json.dumps(value)) in gold_hard, record["query"]
        assert [q.text.casefold() for q in p.quoted_phrases] == [q.casefold() for q in record["quoted_phrases"]]


# --- the version 1 planner's 27 tests, adapted (S5: each change cites its decision) ---------------------

@pytest.fixture
def v1():
    return QueryPlanner(SATURDAY)


def test_v1_empty_and_whitespace_queries(v1):
    for query in ("", "   \t\n  "):
        p = v1.plan(query)
        assert p.normalised == "" and p.topic.lexical_text == "" and p.mode is QueryMode.EMPTY


def test_v1_plain_topical_query(v1):
    p = v1.plan("Kalman filter algorithm")
    assert p.topic.lexical_text == "Kalman filter algorithm" and p.mode is QueryMode.TOPICAL
    assert not p.identity_probes and not p.constraints


def test_v1_exact_filename_query(v1):
    # §12: one filename probe on the indexed key; stems are derived at lookup, not probed separately.
    [probe] = v1.plan("Transformers Notes.pdf").identity_probes
    assert probe.kind is IdentityKind.FILENAME and probe.normalised == "transformers notes.pdf"


def test_v1_stem_like_identity_query(v1):
    [probe] = v1.plan("IAI_Endsem").identity_probes
    assert probe.kind is IdentityKind.IDENTIFIER and probe.normalised == "iai_endsem"


def test_v1_path_like_query(v1):
    [probe] = v1.plan("C:/projects/syami/notes.md").identity_probes
    assert probe.kind is IdentityKind.PATH and probe.normalised == "c:/projects/syami/notes.md"


def test_v1_quoted_phrases_extraction(v1):
    p = v1.plan('find documents containing "Kalman filter" and "state estimation"')
    assert [q.text for q in p.quoted_phrases] == ["Kalman filter", "state estimation"]


def test_v1_explicit_restrictive_type(v1):  # was "mandatory, high confidence" (D-004)
    p = v1.plan("only PDFs about robotics")
    c = only(p, Field.TYPE)
    assert c.value == (".pdf",) and c.interpretation is Interpretation.EXPLICIT and c.enforcement is Enforcement.HARD
    assert "robotics" in topic_words(p)


def test_v1_plain_type_is_strict_preferred(v1):  # D-005
    p = v1.plan("PDF about transformers")
    assert only(p, Field.TYPE).enforcement is Enforcement.STRICT_PREFERRED and "transformers" in topic_words(p)


def test_v1_hedged_type_is_soft(v1):  # D-004; Word covers .docx and .doc (D-029)
    c = only(v1.plan("I think it was a Word document about deep learning"), Field.TYPE)
    assert c.value == (".docx", ".doc") and c.restrictiveness is Restrictiveness.HEDGED and c.enforcement is Enforcement.SOFT


def test_v1_date_yesterday(v1):
    p = v1.plan("files modified yesterday")
    assert only(p, Field.MODIFIED).value == DateRange(date(2026, 9, 11), date(2026, 9, 11))
    assert p.mode is QueryMode.METADATA_ONLY  # ordered by the constrained date in S6 (D-029)


def test_v1_date_last_year(v1):
    p = v1.plan("files modified last year")
    c = only(p, Field.MODIFIED)
    assert c.value == DateRange(date(2025, 1, 1), date(2025, 12, 31)) and c.enforcement is Enforcement.STRICT_PREFERRED
    assert p.topic.lexical_text == "" and p.warnings == ()


def test_v1_unresolved_temporal_language(v1):  # D-010: no window, a visible warning, words kept
    p = v1.plan("exam notes from last semester")
    assert not p.constraints and any("last semester" in w for w in p.warnings) and "exam" in topic_words(p)


def test_v1_size(v1):
    assert only(v1.plan("PDFs larger than 10MB"), Field.SIZE).value == SizeBound(">", 10 * 1024 * 1024)


def test_v1_folder(v1):  # exact segment (D-013), not a path prefix
    assert only(v1.plan("the notes in my ML folder"), Field.FOLDER).value == "ml"


def test_v1_metadata_only_mode(v1):
    p = v1.plan("only PDFs")
    assert p.mode is QueryMode.METADATA_ONLY and p.topic.lexical_text == ""


def test_v1_recent_files_mode(v1):  # D-011: "recent files" asks which date
    assert v1.plan("show recent files").mode is QueryMode.RECENT


def test_v1_deterministic_output(v1):
    query = "find the Kalman filter PDF modified yesterday"
    assert v1.plan(query) == v1.plan(query)


def test_v1_req1_topic_plus_one_remembered_question(v1):
    p = v1.plan("distributed systems notes mentioning 'how does Paxos consensus work'")
    assert topic_words(p) == ["distributed", "systems"]
    assert [q.text for q in p.quoted_phrases] == ["how does Paxos consensus work"] and not p.constraints


def test_v1_req2_topic_plus_several_questions(v1):
    p = v1.plan("Machine learning guide with 'what is gradient descent' and 'explain backpropagation'")
    assert topic_words(p) == ["machine", "learning", "guide"]
    assert [q.text for q in p.quoted_phrases] == ["what is gradient descent", "explain backpropagation"]


def test_v1_req3_pdf_topic_and_clues(v1):
    p = v1.plan("PDF on database internals mentioning 'b-tree index' and 'write-ahead logging'")
    assert only(p, Field.TYPE).value == (".pdf",) and topic_words(p) == ["database", "internals"]
    assert [q.text for q in p.quoted_phrases] == ["b-tree index", "write-ahead logging"]


def test_v1_req4_pure_topical(v1):
    p = v1.plan("Kalman filter state estimation algorithm")
    assert p.topic.lexical_text == p.topic.dense_text == "Kalman filter state estimation algorithm"
    assert not p.constraints and not p.quoted_phrases


def test_v1_req5_only_quoted_questions(v1):  # §8: quotes are the topic when nothing else is
    p = v1.plan("Find documents containing 'what is IOC in Spring'")
    assert p.topic.lexical_text == "what is IOC in Spring" and [q.text for q in p.quoted_phrases] == ["what is IOC in Spring"]


def test_v1_req6_date_type_and_topic(v1):
    p = v1.plan("PDF modified yesterday about quantum computing")
    assert only(p, Field.TYPE).value == (".pdf",) and only(p, Field.MODIFIED).value.start == date(2026, 9, 11)
    assert topic_words(p) == ["quantum", "computing"]


def test_v1_req7_duplicate_quotes(v1):
    p = v1.plan("Python tutorial mentioning 'list comprehension' and 'list comprehension'")
    assert [q.text for q in p.quoted_phrases] == ["list comprehension"]
    assert "tutorial" in topic_words(p)  # "Python" is part of the topic here (ambiguous, §6.1)


def test_v1_req8_quote_dedup_folds_case_and_punctuation(v1):  # D-007
    p = v1.plan("Guide with 'What is Dependency Injection?' and 'what is dependency injection?'")
    assert [q.text for q in p.quoted_phrases] == ["What is Dependency Injection?"] and topic_words(p) == ["guide"]


def test_v1_req9_identity_only_has_no_topic(v1):
    for query in ("Transformers Notes.pdf", "C:/docs/report.pdf"):
        p = v1.plan(query)
        assert p.mode is QueryMode.IDENTITY and p.topic.lexical_text == "" and p.identity_probes


def test_v1_req10_java_interview_example(v1):  # quotes are hard and all must match (D-007)
    expected = ["what is IOC in Spring", "what is dependency injection", "what is the difference between JDK, JRE and JVM"]
    for open_, close in (("'", "'"), ("\u2018", "\u2019")):
        query = ("Find the PDF in which content was about Java top 50 interview questions. It had some questions about "
                 + ", ".join(f"{open_}{q}{close}" for q in expected[:2]) + f", and {open_}{expected[2]}{close}.")
        p = v1.plan(query)
        assert only(p, Field.TYPE).value == (".pdf",) and [q.text for q in p.quoted_phrases] == expected
        assert {"java", "top", "50", "interview", "questions"} <= set(topic_words(p))
        assert not p.identity_probes and p.mode is QueryMode.TOPICAL


def test_plan_query_function():
    assert plan_query("raft", THURSDAY).topic.lexical_text == "raft"


@pytest.mark.parametrize("query, folder", [
    ("show me all text files in the Syami_Walkthrough folder", "syami_walkthrough"),
    ("text files in the my_notes folder", "my_notes"),
    ("pdfs in folder my_notes", "my_notes"),
])
def test_an_underscore_folder_name_is_the_folder_not_a_file_identifier(query, folder):
    # readiness walkthrough 2026-12-07: the name became an identifier probe and the plan an identity lookup (0 results)
    p = plan(query)
    assert only(p, Field.FOLDER).value == folder
    assert not p.identity_probes and p.mode is QueryMode.METADATA_ONLY


def test_an_identifier_outside_the_folder_phrase_is_still_probed():
    p = plan("kalman_notes in the Reports folder")
    assert only(p, Field.FOLDER).value == "reports"
    assert [probe.raw for probe in p.identity_probes] == ["kalman_notes"]
