# Syami Query Architecture

| | |
|---|---|
| Status | **Binding** behaviour contract for query interpretation, retrieval, ranking and results |
| Version | 2.1, 2026-12-03 (version 2 of 2026-11-30 amended by D-062, D-066 and D-068; changes listed in §23); notes of 2026-12-04 (D-088) in §18.2 and §20 |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |
| Evidence and decisions | [results.md](results.md); IDs such as D-007 or P-002 refer to entries there |
| Companion contract | [ASSISTANT_TASKS_MODELS.md](ASSISTANT_TASKS_MODELS.md): the assistant, file tasks, models, visual search and OCR |
| Implementation | [ROADMAP.md](ROADMAP.md); built in [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) S4–S7b |

Values marked **provisional** are in use until the named experiment decides them, and may not be presented as settled. As of 2026-11-30 no contract question is open.

---

## 1. Purpose

Syami is a **memory-oriented file retrieval system**. A search is treated as a fragment of what the user remembers about a file, not as a precise database query. The user may remember the name or path, an exact phrase, the subject, metadata such as type, folder, size or date, or a mixture; some of it may be wrong or uncertain.

Syami uses the evidence the user actually gives, never invents constraints the user did not express, and never lets an uncertain memory become a hard constraint (PRINCIPLES 6).

Search is one capability of the Syami assistant ([PRODUCT.md](PRODUCT.md)). This contract governs it however the query arrives: typed directly, through a command, or as search text the assistant produced from a conversation (ASSISTANT_TASKS_MODELS §5.4, D-062). Visual search of images is a separate capability with its own results (ASSISTANT_TASKS_MODELS §15); it does not change anything in this contract.

---

## 2. Evidence families

**Identity.** Exact normalised path, filename, stem, or identifier sequence. Identity is not a fusion channel. It sets a query-aware identity tier used in final ordering (§15.4).

**Topical.** Four channels:
1. filename BM25;
2. content BM25;
3. filename vector;
4. content vector.

Content channels work on chunks and are aggregated to documents with MaxP (§15.1). The filename-vector channel is kept until E11 decides.

**Metadata.** Type, created time, modified time, size and folder. Metadata is not a fusion channel. It acts as hard eligibility, as a strict-preferred lane and adjustment, or as a soft adjustment (§6, §14).

---

## 3. End-to-end flow

```mermaid
flowchart TD
    Q["Query"] --> N["Capture: raw + normalised + reference_time"]
    N --> P["Planner: immutable spans -> cues -> two-axis classification -> QueryPlan"]
    P --> V{"Validate plan"}
    V -- "invalid / exception" --> DG["Degraded plan: topic = normalised query, no constraints"]
    V --> C{"Material ambiguity? (§13)"}
    C -- "yes" --> ASK["clarification_required: question + options, no results"]
    ASK -. "user answers" .-> P
    C -- "no" --> M{"Plan kind"}
    DG --> M
    M -- "metadata-only / recent / identity-only" --> SQ["SQLite candidate retrieval"]
    M -- "topical" --> R["Retrieval: identity + 4 topical channels\nhard constraints as prefilters\nrelaxed lane + strict lane"]
    R --> QV["Hard-quote verification + current-content check (§14.5, §14.6)"]
    QV --> RK["Ranking: MaxP -> RRF -> metadata adjustment -> identity ordering"]
    SQ --> H
    RK --> G["Grouping: primary / alternative (§16)"]
    G --> H["Hydrate from SQLite"]
    H --> L["Structured labels + evidence (§17)"]
    L --> OUT{"Any results?"}
    OUT -- "no" --> OFFER["Offer broader search (opt-in only)"]
    OUT -- "yes" --> RES["Results"]
```

---

## 4. Responsibilities

| Layer | Owns | Never does |
|---|---|---|
| Planner (`application/search/planning`) | Normalisation, spans, cue detection, two-axis classification, enforcement, ambiguity records, topic text, validation | I/O; deciding which files win |
| Clarification policy | Deciding whether to ask, by comparing up to three readings internally (§13) | Re-parsing the raw query |
| Retrieval (`application/search/execution`, infrastructure) | Executing the plan literally: prefilters, lanes, channels | Adding, dropping or relaxing a constraint |
| Ranking (`application/search/ranking`, pure) | MaxP, fusion, adjustment, ordering, grouping | I/O |
| Interface (REPL) and assistant layer (ASSISTANT_TASKS_MODELS) | Rendering questions, results and labels; collecting the user's answers and opt-ins; producing search text from a conversation and showing it | Search logic; editing a QueryPlan; adding, dropping or relaxing a constraint |
| SQLite | Authoritative identity, metadata, lifecycle and content state | Ranking |
| LanceDB | Derived chunk and filename representations, plus copied filter columns | Being the source of displayed metadata |

---

## 5. QueryPlan contract

The planner emits one immutable, typed plan. Retrieval consumes the plan and never re-reads the raw text. Field names are illustrative; the exact schema was fixed in S5 in `src/syami/domain/query_plan.py` (D-055) and replaces `SearchQueryPlan`.

```text
QueryPlan
├── schema_version, planner_version
├── raw                  exact input
├── normalised           NFKC, smart quotes folded, whitespace collapsed
├── reference_time       timestamp + time zone used for relative dates
├── spans[]              [start, end) over `normalised`; no stage edits text
├── topic
│   ├── lexical_text     text for lexical channels
│   └── dense_text       text for the embedder (provisional: planner topic, P-001)
├── quoted_phrases[]     each a hard must-contain constraint (§8)
├── identity_probes[]    kind, raw value, normalised value, span
├── constraints[]
│   ├── field            type | created | modified | size | folder
│   ├── op, value        value may be a set (e.g. {.ppt, .pptx})
│   ├── interpretation   explicit | descriptive        (§6.1)
│   ├── restrictiveness  restrictive | plain | hedged   (§6.2)
│   ├── enforcement      hard | strict_preferred | soft (derived, §6.3)
│   └── evidence         span, rule id, source = operator | rule
├── ambiguities[]        span, readings[], default chosen, reason
├── sort                 explicit sort request, else null
├── warnings[]           e.g. malformed operator, unknown folder
└── degraded             true if planning failed safe
```

Invariants (contract tests):
- Every span lies inside `normalised`, and spans of different roles do not overlap.
- The same input and `reference_time` always produce the same plan.
- Ambiguous cues never produce a constraint.
- Words are removed from `lexical_text` only when they belong to an accepted constraint, an operator, or a command prefix.
- If any planning step fails, the plan is degraded: topic = normalised query, no constraints, `degraded = true`.

---

## 6. Constraint classification (D-004)

### 6.1 Interpretation certainty

How confident the planner is that the user expressed a constraint at all.

| Value | Examples |
|---|---|
| explicit | Operators; extension tokens (`pdf`, `.docx`); a format or app name in a file frame ("PDFs", "Word documents"); a date in a file frame ("files from last week"); a named folder in a location frame ("in my Downloads folder") |
| descriptive | Type nouns that suggest a format: "slides", "presentation", "deck", "spreadsheet" |
| ambiguous | Cues that are constraints only in some readings: "word" in "word embeddings"; "latest" in "latest research"; "presentation" in "presentation skills"; a bare year inside a topic ("2024 election") |

The planner decides each cue's scope: does it modify the *file* or the *topic*? File frames include file nouns ("files", "docs"), possessives with file nouns, location frames, and creation or editing verbs. Topic frames include "about/on/regarding X" complements and noun phrases with a topical head. A cue whose scope is unclear is ambiguous.

### 6.2 Restrictiveness

How strongly the user limits results.

| Value | Examples |
|---|---|
| restrictive | "only", "just", "strictly", any operator syntax |
| plain | An unhedged mention: "PDFs about RRF" |
| hedged | "I think it was a Word file", "maybe", "probably" |

### 6.3 Enforcement table

| Interpretation \ restrictiveness | restrictive | plain | hedged |
|---|---|---|---|
| explicit | **hard** | **strict-preferred** | **soft** |
| descriptive | **hard** | **strict-preferred** | **soft** |
| ambiguous | no constraint; ambiguity record; clarification only if material (§13). A format word in the topic is never asked about; its file-type reading is labelled (§13.1) | same | same |

| Enforcement | Retrieval effect |
|---|---|
| hard | A prefilter on every channel. A file that fails it never appears, in any group. |
| strict-preferred | A strict lane plus the relaxed lane (§14.3). Satisfying results are ordered first; meaningfully stronger failing results form the alternative group; other failing results follow, labelled (§16, D-031). Never removes a candidate. No score adjustment. |
| soft | Adjustment only. Never filters. |

The alternative "every explicit cue is hard" is evaluated in E3 (D-005).

---

## 7. Operators (D-008)

| Operator | Meaning | Validation |
|---|---|---|
| `type:` / `ext:` | Extension set, e.g. `type:pdf`, `ext:docx,pptx` | Values mapped to the canonical type vocabulary (§10). A type with no indexed files is still applied (hard), and the empty result follows §16.3. |
| `folder:` / `in:` | Exact folder path segment, e.g. `folder:Downloads`, `in:"college projects"` | Folder must exist in the index; otherwise ask (§11) |
| `created:` / `modified:` | Date, month, year, range, or a supported calendar phrase, e.g. `created:2026-03`, `modified:2026-01-01..2026-02-15`, or an open bound `<2024`, `<=2024-05`, `>2024`, `>=2024` (D-131) | Well-formed range |
| `size:` | Comparison with a unit, e.g. `size:>10MB`, `size:<500KB` | Parsed number and unit |
| `empty` | 0 bytes: the word alone, or before a file noun ("empty files", "empty text files") (D-131) | Not inside a topic ("empty set theory") |
| `"phrase"` | Must-contain phrase (§8) | Balanced quotes |

- Operators are restrictive, so every operator constraint is hard.
- A malformed operator is kept as literal text and reported in `warnings`; it is never silently dropped.

**Not supported in V1:**
- fieldless `before:` / `after:`;
- `-term`, until exclusion is shown to work across lexical and vector results (D-008);
- `OR`, `author:`, `tag:`, accessed-date operators.

`name:` (filename substring) is added in S5 only if it meets its measured latency gate (D-036). `ext:`, `size:`, `folder:` and `modified:` share names with Microsoft Advanced Query Syntax, but their semantics are Syami's; **no AQS compatibility is claimed**, and AQS-only keywords are not aliased (D-035). `ext:` accepts values with or without a leading dot.

---

## 8. Quoted phrases (D-007)

- **Delimiters.** A double quote delimits a phrase only when balanced. A single quote delimits only at a word boundary, and only when balanced. An apostrophe inside a word ("it's", "friend's") is part of the word. An unbalanced quote is literal text with a warning.
- **Operators inside quotes are text** (D-127, owner, 2026-12-15). Inside a quoted phrase every word is part of the phrase, operator words included: `"name: alpha, type: sensor"` is one phrase, not two operators. An operator whose own value is quoted (`folder:"college projects"`, `name:"quarterly report"`) is still an operator: the operator word stands outside the quotes. (Until planner 2.2 the operator stood and the quotes were dropped, D-055.)
- **Matching.** Every quoted phrase is a **hard** must-contain constraint, and **all** quoted phrases in a query must match. Comparison folds case and punctuation and does **not** stem.
- **Execution.** The lexical index proposes candidates; every candidate is verified against its stored chunk text (§14.5). A phrase is matched inside one chunk; consecutive lines or paragraphs merged into chunks do not overlap, so a phrase that runs across that boundary is not found (D-125; overlap deferred by the owner, D-127).
- **Topic text.** Quoted phrases do not become identity evidence. When a query has no other topical words, the quoted phrases also form the topic text.
- **Exception: a quoted filename or path as the whole query** (D-007 amendment, 2026-12-02). A query consisting entirely of one quoted filename with a known extension, or one quoted path, is an identity probe (§12), not a phrase, and has no topic text. A quoted filename inside a longer query remains a phrase.
- **Risk.** E4 measures the risk of excluding relevant files when wording is imperfectly remembered.

---

## 9. Dates (D-010, D-011)

### 9.1 Phrases

| Class | Phrases | Interpretation |
|---|---|---|
| Calendar | today, yesterday, this week / month / year, last week / month / year, "in March", "in March 2025", "in 2024" | Calendar periods in the user's local time zone. Weeks run Monday–Sunday. "Last week" is the previous Monday–Sunday. "In March" without a year means the most recent March that is not in the future (D-029). |
| Explicit trailing | "last 7 days", "past 3 months", "in the past week", "in the last week" | A window ending at `reference_time`. "In the last week" is the trailing seven days (D-029). |
| Vague | "recently", "a few days ago", "a while ago", "last semester", "back then" | No window is invented; soft recency signal, or clarification when material |

No dual date fallback in V1. The phrase grammar is covered by tests at period boundaries:
- week, month and year edges;
- year boundaries for month names ("in December" asked in January; "in March" asked during March);
- the difference between "last week" and "in the last week".

### 9.2 Which date

| Query says | Field |
|---|---|
| "modified", "changed", "edited", `modified:` | modified |
| "created", `created:` | created |
| A date with no field word | created by default; both fields compared internally (§13); ask if top-10 membership differs |
| "recent files", "latest files" | always ask which date is meant |

### 9.3 Meaning and limitations of created time

"Created" is when the file appeared on this disk (`st_birthtime` on Windows). Known behaviour, to be confirmed by fixture tests (D-028):

| Operation | Effect on created time |
|---|---|
| Copying (Explorer, `copy`, `Copy-Item`, `shutil.copy2`) | The copy gets a new created time; the modified time is usually preserved |
| Rename, or move within a volume | Created time preserved |
| Applications that save through a temporary file and replace | May give a new created time on every save |
| Deleting and recreating the same name within seconds | May inherit the old created time (NTFS tunnelling) |
| Download or extraction | Created time is the download or extraction time |

These limitations are shown in the documentation and in the date-basis label (§17).

---

## 10. File types (D-012)

| Family | Extensions | Cue words (file frame) |
|---|---|---|
| PDF | `.pdf` | pdf, pdfs |
| Word (D-029) | `.docx`, `.doc` | word document(s), docx, doc |
| Presentation | `.pptx`, `.ppt` | slides, presentation(s), deck, powerpoint, pptx, ppt |
| Text | `.txt`, `.md` | text file(s), txt, markdown, md |

- "Slides" and "presentation" are **descriptive** cues for `{.ppt, .pptx}`. No PDF slide detection.
- Extensions without content extraction are still valid type constraints; their files are matched by name and metadata and labelled with their content state (§18). For example, a `.doc` file is labelled `content_indexed` only if its text was actually extracted (D-029).
- One canonical type vocabulary is used in SQLite and LanceDB (D-028).

**Content-indexed formats** (D-051, D-058; the full matrix with limitations is in [FORMAT_AUDIT.md](FORMAT_AUDIT.md)):

| Group | Extensions |
|---|---|
| PDF | `.pdf` |
| Word | `.docx`, `.docm`, `.dotx`, `.dotm` |
| PowerPoint | `.pptx`, `.pptm`, `.ppsx`, `.ppsm`, `.potx`, `.potm` |
| Spreadsheets | `.xlsx`, `.xlsm`, `.xltx`, `.xltm`, `.xls`, `.csv`, `.tsv`, `.ods`, `.ots` |
| OpenDocument text and presentations | `.odt`, `.ott`, `.odp`, `.otp` |
| E-books | `.epub` |
| Web, rich text, notebooks, email | `.html`, `.htm`, `.xhtml`, `.rtf`, `.ipynb`, `.eml` |
| Plain text | 105 extensions of notes, documentation, subtitles, references, source code and configuration (`domain/document.py` `TEXT_EXTENSIONS`) |

Not content-indexed (name and metadata only): legacy `.doc` and `.ppt`, `.msg`, `.xlsb`, Apple iWork files, images, archives and media (D-058 gives each reason). Text in images and scanned PDFs becomes searchable through OCR, planned for M8 (D-066); images become findable by what they show through visual search, planned for M7, in their own result group.

**Querying the formats by type.** The type vocabulary is unchanged by S7b (D-058): the planner's cue words and their families are as above, and "spreadsheet" means `.xlsx`, `.xls` and `.csv` (D-055). Every other extension is requested with `type:` or `ext:` (`type:xlsm`, `type:ods`, `type:ppsx`, `type:epub`). Exact-filename queries are recognised for the extensions the vocabulary lists; a newly supported variant (`deck.ppsx`) is found through its filename row instead.

**Planned change (M3, D-066):** an image type family (cue words such as images, photos, pictures, screenshots; extensions such as `.jpg`, `.jpeg`, `.png`, `.gif`, `.bmp`, `.webp`, `.tif`, `.tiff`, `.heic`) and age phrasing ("not modified since 2023"). This amends D-058's vocabulary freeze for these words only, and needs an E2 dev re-run with 0 harmful hard constraints on the failure bank before it is adopted. The exact word list is fixed in M3.

---

## 11. Folders (D-013)

- A folder name matches **exact path segments**, case-insensitively under Windows normalisation. "notes" matches `…\notes\…` but not `…\my notes\…` or `…\notes-old\…`.
- An explicitly named folder is **strict-preferred**; with `folder:` / `in:` or restrictive wording it is **hard**.
- If several folders share the name, all of them match, and results show their full paths (D-029).
- If no indexed folder has that name, Syami asks the user to check or clarify it. Another folder is never substituted.
- Folder constraints resolve in SQLite to a document-id set (D-016).

---

## 12. Identity

- Identity probes come from paths, filenames with known extensions, identifier sequences, and (D-122) a filename with any other extension when exactly that name is indexed: the search coordinator tells the planner which `name.ext` texts are indexed files' names, so a dot alone never makes a filename.
- A path probe requires a drive letter, a leading separator, or at least two separators, so "A/B testing" is not a path.
- Matching uses normalised equality on indexed keys (`filename_key`, `stem_key`, `path_key`); it is never arbitrary substring search.
- Identity priority is **query-aware**: a path query is path-oriented, a filename query filename-oriented. There is no fixed global `path > filename > stem` order.
- A query that is only a filename or path is identity-dominant: no topical text is derived from it. This includes one wrapped in quotes (§8 exception).

---

## 13. Clarification (D-009)

A clarification is asked **before** searching when plausible interpretations materially change results. No question is asked about a filter the user did not mention: a query without a date cue searches all dates. D-077 applies this rule to every assistant path (ASSISTANT_TASKS_MODELS §4.1).

1. **Readings.** At most three readings are compared internally:
   - for a created/modified ambiguity, the two fields;
   - for an ambiguous year or recency cue ("2024 election", "latest research"), "constraint" vs "topic word".

   **A format word the planner reads as part of the topic is not compared** ("PDF parsing", "presentation skills"; D-009 amendment, 2026-12-02):
   - the topic-word reading is taken, with no question;
   - the response labels the file-type reading (`alternative_readings[]`, §17) with two ways to request it:
     - the syntax `type:<format>` (e.g. `type:pdf`), which keeps only that type (an operator is hard, §6.3);
     - an `answer` that re-plans the word as a file-type preference (item 5);
   - no label is given when the word was answered, or when the query already keeps that type through another cue ("PowerPoint on presentation skills").

   Why: the constraint reading both removes the word from the topic and adds a preference, and either change alone alters the top 10 in most cases, so every such word counted as material. On the 261 gated dev queries, 81 of the 85 questions were of this kind and gold expects none. In the 86 compared file-type readings, the target was in the topic reading's top 10 in 76 and in the file-type reading's in 47. The 85 → 4 reduction is a dev-set result, not a production guarantee (results.md, D-009).
2. **Materiality.** Each reading is run internally. The question is asked only if the readings' **top-10 membership** differs. Ordering differences alone do not count. Internal results are never shown.
3. **Fixed questions.** An unknown folder (§11) and "recent files" (§9.2) always lead to a question.
4. **Batching.** Several ambiguities are combined into one concise question where practical. Questions unlikely to change results are not asked.
5. **Answers.** The answer becomes an explicit cue, and the query is re-planned deterministically. Clarification never changes ranking rules.
6. **Interactive mode.** The question is shown with its options; search runs after the answer.
7. **Non-interactive mode (`--json`).** The response is `clarification_required` with the question, the options and the syntax for answering, and **no results**.

Cost: one extra internal retrieval per alternative reading. Ask frequency is measured in E9; above 15 % on handwritten queries is a review trigger.

---

## 14. Retrieval

### 14.1 Query modes

| Mode | When | Retrieval |
|---|---|---|
| identity | Only identity probes | SQLite identity lookup |
| metadata-only | Constraints but no topical text or quotes | SQLite metadata candidates, ordered by an explicit sort; else by the constrained date field (D-029); else by created date, newest first, then path (D-032). Never by topical relevance. The sort basis is labelled. |
| recent | "recent files" etc. (after clarification) | SQLite, sorted by the chosen date |
| topical | Topical text or quoted phrases | Identity + four topical channels |

A file never appears in topical results through metadata alone (D-006).

### 14.2 Hard constraints

Hard constraints (type, created, modified, size, folder, quoted phrases) restrict candidates **before** scoring:
- Type, size and dates use copied LanceDB columns (provisional, P-007).
- Folders use a SQLite id set.
- Quotes use verification (§14.5).

LanceDB filters are always applied with `prefilter=True`, set explicitly. Post-filtering is never used, because it can silently drop matching rows (D-016, D-028).

### 14.3 Strict and relaxed lanes

Let `U` be the hard constraints and system eligibility, and `H` the strict-preferred constraints.
- The **relaxed lane** retrieves under `U`. It always runs; it is not a zero-result fallback.
- When `H` exists, the **strict lane** also retrieves under `U ∧ H`. It surfaces files that satisfy `H` but would rank too low in the relaxed lane.
- The lanes are merged per channel before fusion. The strict lane adds no extra fusion vote.

### 14.4 Channels and budgets

| Channel | Input | Engine | Budget (provisional, P-005) |
|---|---|---|---|
| identity | probes | SQLite | 25 |
| filename BM25 | `lexical_text` | LanceDB FTS (provisional, P-002; FTS5 alternative in E6) | 50 |
| content BM25 | `lexical_text` + quoted phrases | same | 200 chunks, expanding to 400 if document diversity is low |
| filename vector | `dense_text` | LanceDB | 50 |
| content vector | `dense_text` | LanceDB | 200 chunks, expanding to 400 |

Query embedding uses the same model as indexing (P-006, provisional).

### 14.5 Quote verification

Every candidate from every channel is checked: each quoted phrase must occur in the document's current chunk text after case and punctuation folding, without stemming. Candidates that fail are removed before ranking. Phrase precision must be 100 % (E4, E6).

### 14.6 Current-content check (D-017)

- A chunk is a valid candidate only if its recorded content hash equals the file's current hash in SQLite.
- Chunks that fail this check are `stale_content`. They never enter normal results. They are reachable only through the opt-in broader search (§16.3).

---

## 15. Ranking

### 15.1 MaxP

For each content channel:
1. Group chunks by document.
2. The document's channel rank and score come from its best chunk.
3. That chunk is kept as evidence.

Several chunks of one document never give it several fusion votes.

### 15.2 Fusion

Reciprocal Rank Fusion of the four topical document lists, with k = 60 and equal weights (provisional, P-004).
- A healthy channel that returns nothing still counts as active.
- A failed channel is excluded from the denominator and reported as degraded.
- Raw BM25 and vector scores are never added together.

### 15.3 Metadata adjustment

**This whole subsection is provisional** (P-003, D-033; tuned by E14).

The fused score is normalised to [0, 1] by the maximum attainable for the active channels. Soft constraints (hedged wording only) then add a bounded adjustment:
- +0.05 for a match;
- −0.02 for a contradiction;
- several soft constraints are summed, with the total capped at +0.05 / −0.02.

Strict-preferred constraints receive no adjustment; they act through ordering (§16, D-031).

A metadata match can never outrank a much stronger topical match by itself, and metadata is never a hidden fusion channel.

### 15.4 Identity ordering and ties

Final order within a group:
1. query-aware identity tier;
2. adjusted score;
3. base topical score;
4. best channel rank;
5. document id.

Ordering is deterministic.

### 15.5 Evidence strength (D-131)

After ranking, each topical result gets a strength from its own evidence:

- *strong*: an exact name or a verified phrase; or a best passage with cosine ≥ 0.50; or all of the query's words
  together with either the name or a passage ≥ 0.40;
- *good*: at least half of the query's words in its best passages or name, or a best passage ≥ 0.40;
- *weak*: neither.

Strong and good are **confident**. Inside each section (preferred, alternatives, other: §16, unchanged) confident results
come first in their ranked order, then weak ones. Nothing is dropped; `SearchResponse.confident_count` = 0 means the
search abstains ("No confident match"). The thresholds come from `eval/d131/calibrate.py` on development data only.

---

## 16. Result groups (D-014)

### 16.1 Primary group

Every hard constraint holds for every result. Normal results are ordered in three sections (D-031):

1. **Preferred:** results satisfying every strict-preferred constraint (`group = primary`).
2. **Alternative group:** failing results that are meaningfully stronger (§16.2; `group = alternative`).
3. **Other matches:** all remaining failing results, labelled with the unmet preference (`group = primary`, constraint `not_satisfied`).

Each result appears once. Within a section, ranking follows §15. A query without strict-preferred constraints has only section 1.

### 16.2 Alternative group

- A candidate that fails a strict-preferred **type, folder or date** constraint appears here only when its topical score exceeds the best preferred result's topical score by a margin **δ**.
- At most **N** items.
- δ and N are tuned on dev data in E10. Provisional values: δ = 0.10 of the normalised fused-score range, N = 2 (P-009).
- Each item states which preference it does not meet and why it is shown. Example: "PDF, not a presentation; shown because it matches *system design* more strongly than any presentation."
- The alternative group never contains a file that fails a hard constraint.

### 16.3 Zero results and broader search

- If no result satisfies the hard constraints, Syami says so and **offers** a broader search. It never runs it automatically and never relaxes a hard constraint.
- If the user opts in:
  - soft constraints are relaxed first, then strict-preferred ones;
  - hard constraints and quoted phrases are never relaxed;
  - each relaxed constraint is listed in the labels.
- Stale-content matches (§14.6) may appear only in an opted-in broader search, in their own labelled group ("matches an earlier version of this file"). They are never mixed with current-content matches.

---

## 17. Structured result labels (D-015)

Per response:

```text
state                     results | clarification_required | no_results
clarification             question, options[], answer_syntax        (if required)
interpretation[]          applied constraints: field, value, enforcement, source span
alternative_readings[]    file-type readings not taken (§13.1): span, reading, text,
                          syntax (e.g. type:pdf), answer
sort_basis                relevance | created_desc | modified_desc | explicit sort (D-032)
broader_search_available  constraints that would be relaxed, in order (if no results)
degraded[]                failed channels and their effect
warnings[]                e.g. malformed operator
```

Per result:

```text
group                    primary | alternative | broader | stale_content
constraints[]            field, value, enforcement, satisfied | not_satisfied | unknown
relaxed[]                constraints relaxed to include this result (broader search only)
alternative_reason       why an alternative is shown (alternative group only)
date_basis               created | modified (when a date constraint applied)
content_state            content_indexed | metadata_only | unsupported | stale_content
content_state_reason     e.g. no_text_layer, encrypted, extraction_failed, no_extractor
evidence[]               identity | title_lexical | content_lexical | title_semantic |
                         content_semantic | metadata | quote_match, with passages
```

- Labels come from the plan and retrieval data only; evidence is never fabricated.
- The user-facing text is generated from these fields.
- Raw fusion scores are not the primary explanation.

---

## 18. Authority and content states

### 18.1 SQLite is authoritative (D-016)

SQLite holds identity, path (with original casing for display), filename, extension, size, created and modified times, content hash, processing and content state, and identity keys. Displayed metadata is always hydrated from SQLite.

### 18.2 LanceDB holds derived representations

LanceDB holds chunk text and vectors, filename text and vectors, the content hash each chunk was built from, and copied filter columns (type, size, created, modified; provisional, P-007).
- **Text vector space:** one specification: model `all-MiniLM-L6-v2`, 384 dimensions, normalised (P-006); the index registry records its model id and schema version. Image vectors (visual search) are a separate space with their own specification (ASSISTANT_TASKS_MODELS §15) and never share this space (D-088).
- Folder paths are **not** copied to chunk rows.
- LanceDB can always be rebuilt from SQLite and the files.

### 18.3 Synchronisation

- SQLite is written first; LanceDB is updated afterwards on a best-effort basis.
- A failed LanceDB update marks the document's copy as stale. Queries then check its filter fields against SQLite, so a stale copy can never violate a hard constraint.
- A reconciler repairs stale copies. Failures are not retried blindly.
- On rename, the filename text and filename vector are both recomputed (D-028).

### 18.4 Content states (D-018)

| State | Meaning | Searchable by |
|---|---|---|
| `content_indexed` | Text extracted and indexed | content, name, metadata |
| `metadata_only` | Supported format without usable text (no text layer, encrypted, extraction failed), or over a safety limit (`too_large`, `decompression_limit`, `text_limit`, `cell_limit`) | name, metadata |
| `unsupported` | No extractor for the type | name, metadata |
| `stale_content` | Content changed; replacement pending or failed (D-017) | name and metadata normally; old content only in opted-in broader search |

Every file in a selected folder has a SQLite row.

**Extraction is all or nothing** (D-058). A file over a limit is `metadata_only` with the limit as its reason; no part of it is indexed, so `content_indexed` always means the whole extractable text. The one exception is D-054: an unchanged, already-indexed file that stops at a limit when reprocessed keeps its earlier complete extraction, with the limit recorded as the reason. Content a format's extractor does not read (charts, comments, images, macros; listed per format in FORMAT_AUDIT.md) is a documented scope, not a partial extraction.

---

## 19. Failure and degradation

| Failure | Behaviour |
|---|---|
| Planning error | Degraded plan (§5); labelled |
| Embedding failure | Vector channels skipped; labelled degraded |
| A lexical or vector channel fails | Other channels continue; the failed channel leaves the fusion denominator; labelled. A failure is never reported as an empty result. |
| LanceDB unavailable | SQLite identity and metadata retrieval only; labelled. No table is ever recreated or overwritten because it failed to open. |
| SQLite unavailable | Search stops with an error; no authoritative results can be produced |
| Stale copy in LanceDB | Filter fields checked against SQLite |
| Content changed, reprocessing pending | `stale_content` handling (§14.6) |
| No candidates | Truthful no-results response plus the broader-search offer (§16.3) |

Evidence is never fabricated.

---

## 20. Scope and non-goals

*Amended 2026-12-03 (D-062). The V1 list of version 2 is kept below the amendment, as history.*

**In scope:**
- the deterministic planner, which stays the only producer of retrieval plans (D-024, D-062);
- the operators in §7;
- clarification as in §13;
- identity plus four-channel hybrid retrieval;
- the result groups and labels;
- an interactive session plus one-shot `--json` (D-021, D-068);
- **conversational refinement** of a visible search: the assistant may produce new search text from a follow-up ("only the ones from last year"); the text is shown to the user and planned by the planner like any query (ASSISTANT_TASKS_MODELS §5.4).

**Not in scope:**
- an LLM producing or editing a QueryPlan, ranking, reranking, expanding or rewriting queries behind the user's back. The local LLM's role is defined in ASSISTANT_TASKS_MODELS §3 (D-060); for search it may only produce visible search text;
- cross-encoder reranking, learned ranking;
- automatic synonym expansion, raw score addition across channels, hard intersection of lexical and semantic results;
- a global recency boost, MMR diversification;
- dual date fallback, PDF slide detection;
- `-term`, `OR`, author, tag and accessed-date operators. More generally, no result or label claims anything based on access time ("last opened", "files I haven't opened") unless its reliability is established by a recorded experiment (D-088);
- mixing visual-search results into document results (ASSISTANT_TASKS_MODELS §15);
- a resident local server for search (D-021); the LLM runtime is the one allowed exception, a session-scoped, loopback-only, authenticated child process (D-072; CODING_RULES §7);
- cloud services, Redis.

Each can be reconsidered only with evidence recorded in results.md.

**Version 2 text (2026-11-30), superseded by the amendment above:** "Not in V1: an LLM in the query path, LLM query expansion or rewriting (an LLM planner is evaluated by E15 for a post-V1 decision only; D-040) … a local server, conversational multi-turn search". The LLM-planner evaluation (E15) is superseded by E18 (D-069).

---

## 21. Evaluation

Behaviour is evaluated with the pre-registered experiments E1–E14 and E16 in results.md, on a fixed, versioned dataset ([EVALUATION.md](EVALUATION.md)). E16 records the end-to-end retrieval baseline on the dev split before any search change in this cycle; later changes to search must not regress it. Planner evaluation scores both plans and retrieved files:
- harmful hard-constraint rate and excluded-relevant rate are the primary safety metrics;
- nDCG@10, Recall@10/50, MRR and Success@1 per query stratum are the primary quality metrics.

Comparisons are made against a no-planner baseline and a gold-plan oracle.

---

## 22. Open items affecting this contract

No contract question is open for retrieval itself (results.md, "Open questions"). The image and age vocabulary of §10 is planned for M3. The owner's reviews of D-055's and D-058's working decisions are still open (ROADMAP M3).

Provisional values, each decided by a named experiment:
- P-001 (dense input, E5);
- P-002 (lexical engine, E6);
- P-003 (§15.3 metadata adjustment, E14);
- P-004 (RRF);
- P-005 (candidate budgets);
- P-006 (embedding model);
- P-007 (metadata execution, E7);
- P-009 (alternative-group δ and N, E10).

---

## 23. Changes

### Version 2.1 (2026-12-03)

| Version 2 statement | Version 2.1 | Record |
|---|---|---|
| §20: no LLM in the query path; no conversational multi-turn search | The planner is still the only producer of plans; the assistant may produce visible search text from a conversation; the LLM never plans, ranks or expands | D-062 |
| §20: E15 evaluates an LLM planner for a post-V1 decision | E15 superseded by E18 (intent interpretation) | D-069 |
| §10: images not content-indexed (no OCR) | OCR (M8) and visual search (M7) planned; image and age vocabulary planned (M3) | D-066 |
| §4: interface is a CLI | An interactive REPL and the assistant layer, with the same limits | D-068 |

### Changes from version 1

| Version 1 statement | Version 2 | Record |
|---|---|---|
| §7–§8: confidence HIGH/MEDIUM/LOW with MANDATORY/STRICT_PREFERRED/SOFT_ONLY ("PDFs modified last week" listed as both HIGH and STRICT_PREFERRED) | Two independent axes and an enforcement table (§6) | D-004 |
| §11: quoted phrases "may improve exact lexical matching" | Quoted phrases are hard; all must match; no stemming (§8) | D-007 |
| Date predicates implied modified time | Created time is the default; created vs modified clarification (§9) | D-011 |
| §19: metadata-dominant queries; candidate pool use undefined for topical queries | Metadata-only matches never appear in topical results (§14.1) | D-006 |
| §17: metadata caps +0.08 / −0.03 | Normalised adjustment for soft constraints only; provisional +0.05 / −0.02 | P-003, D-033 |
| §23: "no candidates → truthful no-results response" | Plus an opt-in broader search that never relaxes hard constraints (§16.3) | D-014 |
| No result groups or structured labels | Primary / alternative / broader / stale groups and labels (§16–§17) | D-014, D-015 |
| No clarification behaviour | Ask-first clarification (§13) | D-009 |
| No operators | V1 operator set (§7) | D-008 |
| §22: projections include source path on all rows | Folder paths are not copied to chunk rows; folders resolve in SQLite (§18.2) | D-016 |
| No content states | Content-indexed / metadata-only / unsupported / stale (§18.4) | D-017, D-018 |
| §24 non-goals | Extended (§20) | D-024, D-021 |

Unchanged in substance:
- the memory-oriented purpose;
- identity outside fusion, with query-aware tiers;
- four topical channels with MaxP and RRF;
- the strict and relaxed lanes;
- SQLite authority with hydration;
- channel-level degradation;
- the rule that uncertain memory never becomes a hard constraint.
