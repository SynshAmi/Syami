# Syami Results and Decision Log

This file is the authoritative record of Syami's decisions, provisional defaults, experiments and evidence (see [PRINCIPLES.md](PRINCIPLES.md) §1–2). Binding documents cite entries by ID. Entries are never silently rewritten: a changed decision gets a new entry, and the old one is marked superseded.

**Entry types**

| Prefix | Meaning |
|---|---|
| `D-` | Decision agreed with the project owner |
| `P-` | Provisional default: in use until the named experiment decides it |
| `E` | Pre-registered experiment: method and decision rule fixed before running |
| `H-` | Historical result, back-filled only after recomputation or independent verification |
| `O-` | Open question: no decision yet |

**Status values:** `decided`, `provisional`, `planned`, `running`, `complete`, `inconclusive`, `superseded`, `open`, `verified`.

---

## Index

| ID | Title | Status | Date |
|---|---|---|---|
| D-001 | Evidence-based decisions; this log | decided | 2026-11-30 |
| D-002 | Documentation hierarchy | decided | 2026-11-30 |
| D-003 | V1 goal and stage sequence | decided | 2026-11-30 |
| D-004 | Two-axis constraint model and enforcement table | decided | 2026-11-30 |
| D-005 | Plain explicit type mention is strict-preferred | decided | 2026-11-30 |
| D-006 | Metadata-only matches excluded from topical results | decided | 2026-11-30 |
| D-007 | Quoted phrases are hard; all must match | decided; amended (a query that is only a quoted filename or path is identity) | 2026-12-02 |
| D-008 | V1 operator set | decided | 2026-11-30 |
| D-009 | Clarification policy | decided; amended (a format word in the topic is labelled, not asked about) | 2026-12-02 |
| D-010 | Relative-date interpretation | decided | 2026-11-30 |
| D-011 | Created date is the default date | decided | 2026-11-30 |
| D-012 | Presentation formats | decided | 2026-11-30 |
| D-013 | Folder constraints | decided | 2026-11-30 |
| D-014 | Result groups and broader search | decided | 2026-11-30 |
| D-015 | Structured result labels | decided | 2026-11-30 |
| D-016 | Storage authority, filtering and synchronisation | decided | 2026-11-30 |
| D-017 | Changed content: `stale_content` | decided | 2026-11-30 |
| D-018 | Metadata rows for every file; content states | decided | 2026-11-30 |
| D-019 | File-format audit and legacy Office extraction | decided | 2026-11-30 |
| D-020 | Copies are distinct; safe failure | decided | 2026-11-28 |
| D-021 | V1 interface | decided | 2026-11-30 |
| D-022 | Data location | decided | 2026-11-30 |
| D-023 | Packaging out of scope | decided | 2026-11-30 |
| D-024 | Deterministic planner first; no LLM selected | decided | 2026-11-30 |
| D-025 | Evaluation query generation and privacy | decided | 2026-11-30 |
| D-026 | Git workflow | decided | 2026-11-30 |
| D-027 | Dependencies: no `dateparser`; `pytest` dev-only | decided | 2026-11-30 |
| D-028 | Known fixes in this sprint | decided | 2026-11-30 |
| D-029 | Confirmed behaviour details (Word family, month, trailing week, folders, metadata-only order) | decided | 2026-11-30 |
| D-030 | Coding rules adopted (adapted from VERITAS) | decided | 2026-11-30 |
| D-031 | Placement of results failing a strict-preferred constraint (closes O-015) | decided | 2026-11-30 |
| D-032 | Default order of metadata-only queries without a date constraint | decided | 2026-11-30 |
| D-033 | Provisional metadata-adjustment values and E14 method (closes O-013) | decided | 2026-11-30 |
| D-034 | Runtime dependency licence policy (closes O-002) | decided | 2026-11-30 |
| D-035 | Operator names and Advanced Query Syntax (closes O-011) | decided | 2026-11-30 |
| D-036 | `name:` operator gate (closes O-005) | decided | 2026-11-30 |
| D-037 | Closure of the remaining open questions | decided | 2026-11-30 |
| D-038 | Dependency lock reproduces the tested environment | decided | 2026-11-30 |
| D-039 | S2 lifecycle implementation choices | decided | 2026-11-30 |
| D-040 | Local-LLM query interpretation: evaluated by E15, post-V1 only | decided | 2026-11-30 |
| D-041 | Model weights under the licence policy; model downloads need approval | decided | 2026-11-30 |
| D-042 | E15 dataset size and gold-plan annotation | decided | 2026-11-30 |
| D-043 | Local-file testing and exclusion verification | decided | 2026-11-30 |
| D-044 | S3a working decisions (generation pack, handwritten queries, local-file scope, pushing) | decided | 2026-11-30 |
| D-045 | S3a milestone 4 data handling (validation, duplicates, reassignment, gold drafting) | decided | 2026-11-30 |
| D-046 | Gold review outcome and freeze (`s3a-m4-v1`, split hash `225c7e70…`) | decided | 2026-12-01 |
| D-047 | Scope rule for out-of-scope capabilities; evaluation is time-boxed | decided | 2026-12-01 |
| D-048 | Lexical engine: LanceDB full-text search (E6; P-002 confirmed) | decided | 2026-12-01 |
| D-049 | Metadata execution: copied type/size/dates, folders as SQLite id sets (E7; P-007 confirmed) | decided | 2026-12-01 |
| D-050 | Index updates: in-place reprocessing; separate-index rebuild only for model or schema changes | decided | 2026-12-01 |
| D-051 | File-type expansion order and extraction safety | decided; amended by D-058 (deferral list, default exclusions) | 2026-12-02 |
| D-052 | Live row versions: SQLite records which LanceDB version is valid | decided | 2026-12-01 |
| D-053 | Chunk-level embedding reuse | decided | 2026-12-01 |
| D-054 | A resource limit never replaces an unchanged file's valid content | decided | 2026-12-01 |
| D-055 | Planner v2 (S5): schema, working decisions and the E2 dev run | decided | 2026-12-01 |
| D-056 | Search execution (S6): implementation, working decisions and acceptance | decided | 2026-12-02 |
| D-057 | Offline model loading; the model download is an explicit setup step | decided | 2026-12-02 |
| D-058 | S7b format expansion: spreadsheets, OpenDocument, EPUB, Office variants; lock-file exclusion | decided at the owner's request; working decisions open to the owner's review; dependencies approved 2026-12-02 (odfpy not) | 2026-12-02 |
| P-001 | Dense input = planner topic text | provisional | 2026-11-30 |
| P-002 | Lexical engine = LanceDB full-text search | decided (D-048) | 2026-12-01 |
| P-003 | Metadata adjustment (normalisation, caps, weights) | provisional | 2026-11-30 |
| P-004 | RRF k = 60, equal channel weights | provisional | 2026-11-30 |
| P-005 | Candidate budgets | provisional | 2026-11-30 |
| P-006 | Embedding model `all-MiniLM-L6-v2` | provisional | 2026-11-30 |
| P-007 | Metadata execution: copy type/size/dates; folders via SQLite | decided (D-049) | 2026-12-01 |
| P-008 | Performance budgets | provisional | 2026-11-30 |
| P-009 | Alternative-group margin δ = 0.10, cap N = 2 | provisional | 2026-11-30 |
| P-010 | Processing lease and retry policy | provisional | 2026-11-30 |
| P-011 | LanceDB snapshot retention floor: 1 hour | provisional | 2026-12-01 |
| P-012 | Extraction safety limits and per-file time limit | provisional | 2026-12-02 |
| E1–E15 | Pre-registered experiments | planned | 2026-11-30 |
| H-001 | 60-query planner benchmark (Oct 2026) | verified | 2026-11-30 |
| H-002 | Current-planner defect reproductions | verified | 2026-11-30 |
| H-003 | Safety and file-time observations confirmed by tests | verified | 2026-11-30 |
| O-001 – O-015 | Former open questions, all resolved (see "Open questions") | resolved | 2026-11-30 |
| O-016, O-019 | Model download; S3a dataset and annotation | resolved (D-041, D-042) | 2026-11-30 |
| O-017, O-018 | E15 budgets and thresholds (after the E15a pilot) | open | 2026-11-30 |

---

## Entry template

```text
## <ID> <title>
Status · Date · Owner · Related: docs/sections, entries
Question
Alternatives
Setup            data version, code commit, hardware, configuration, seeds
Metrics and decision rule   (fixed before running)
Results          tables with confidence intervals; path to raw results
Decision and rationale      (or "inconclusive: stays open", with the missing evidence)
Trade-offs and limitations
Follow-up
```

---

## Decisions

### D-001 Evidence-based decisions; this log
Status: decided · 2026-11-30

Consequential choices require defined alternatives, metrics, test conditions and a decision rule fixed before running, with alternatives compared under the same conditions. Results, trade-offs, rationale, limitations and follow-up are recorded here. Inconclusive evidence keeps a decision open. This file lives in `docs/`. Historical measurements are back-filled only when they can be recomputed or independently verified; temporary-script measurements are re-run under the project harness instead of being treated as established.

### D-002 Documentation hierarchy
Status: decided · 2026-11-30

1. [PRINCIPLES.md](PRINCIPLES.md): governing principles.
2. [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md): behaviour contracts (binding).
3. [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md): stages, tasks, acceptance criteria (binding); [CODING_RULES.md](CODING_RULES.md): how work is done (binding; added by D-030).
4. results.md: evidence and decision records (authoritative for decisions).
5. Supporting, non-binding research: [SYAMI_ENGINEERING_ROADMAP.md](SYAMI_ENGINEERING_ROADMAP.md) (with status header and errata), [QUERY_PREPARATION_REPORT.md](QUERY_PREPARATION_REPORT.md) (renamed from `Syami — Query Understanding & Preparation Architecture.md`).

Historical: [QUERY_PLANNER_EVALUATION_HANDOFF.md](QUERY_PLANNER_EVALUATION_HANDOFF.md). Binding documents win over supporting ones. Changing a binding statement requires an entry here. Historical errata are added, not rewritten.

### D-003 V1 goal and stage sequence
Status: decided · 2026-11-30

A genuinely working, reliable V1 search with a deliberately narrow, evidence-backed feature set; not maximal functionality. Known correctness issues are fixed as part of the work, with refactoring where needed for correctness, consistency, reliability or maintainability; no unrelated scope. Stage sequence S0–S10 as in IMPLEMENTATION_PLAN.md §6.

### D-004 Two-axis constraint model and enforcement table
Status: decided · 2026-11-30 · Related: QUERY_ARCHITECTURE §6

Each candidate constraint records two independent properties:

- **Interpretation certainty**: `explicit` (extension token, format name in a file frame, named folder, operator), `descriptive` (type nouns that suggest a format: "slides", "presentation", "deck", "spreadsheet"), or `ambiguous` (a cue in only some readings: "word" in "word embeddings", "latest research").
- **Restrictiveness**: `restrictive` ("only", "just", "strictly", operator syntax), `plain`, or `hedged` ("I think", "maybe", "probably"). Hedging belongs only to this axis.

| Interpretation \ restrictiveness | restrictive | plain | hedged |
|---|---|---|---|
| explicit | hard | strict-preferred | soft |
| descriptive | hard | strict-preferred | soft |
| ambiguous | no constraint; ambiguity record; clarification only if material (D-009) | same | same |

The table is documented in the architecture and covered by tests. Supersedes the single confidence/enforcement classification in the previous QUERY_ARCHITECTURE §7–§8, which mixed interpretation certainty with user stance and listed "PDFs modified last week" as both HIGH (§7) and STRICT_PREFERRED (§8).

### D-005 Plain explicit type mention is strict-preferred
Status: decided · 2026-11-30 · Related: E3

"PDFs about RRF" is strict-preferred: preferred-format results come first, and relevant non-PDFs are not silently excluded. "only PDFs" and `type:pdf` are hard. The alternative, every explicit cue hard, is evaluated in E3 with metrics and criteria fixed before running.

### D-006 Metadata-only matches excluded from topical results
Status: decided · 2026-11-30

A file appears in results for a query with topical content only if it has topical evidence (content, title or identity). Matching only metadata (such as file type) is not enough. Metadata-only candidate retrieval is used only for metadata-only queries ("PDFs from March"). A separately labelled use of metadata-only candidates in topical queries would need a new decision.

### D-007 Quoted phrases are hard; all must match
Status: decided · 2026-11-30 · amended 2026-12-02 (owner, below) · Related: E4

Every quoted phrase is a hard must-contain constraint, and all quoted phrases in a query must match. Matching folds case and punctuation and does not stem. The lexical index may propose candidates; each candidate is verified against its stored text. E4 measures the risk of excluding relevant files when wording is imperfectly remembered.

Supersedes the previous IMPLEMENTATION_PLAN 2.6–2.7 treatment of quoted phrases as accumulating clues, including the canonical "Java top 50 interview questions" example, and the "partial clue matches" evaluation category in previous Plan 8.1. That category is now part of E4's exclusion-risk slice.

**Amendment (owner, 2026-12-02; D-042 review of failure-bank H11, `eval/data/gold/review_log.md`).**
- **Rule.** A query consisting entirely of one quoted filename with a known extension, or one quoted path, names a file. It is an identity probe (QUERY_ARCHITECTURE §12), not a must-contain phrase, and has no topic text.
- **Why.** Read as a phrase, `"Annual Budget 2024 Draft.xlsx"` would be a hard filter on file *text*, so a file whose text does not contain its own name would be excluded.
- **Narrow on purpose.** A quoted filename inside a longer query (`find "Annual Budget 2024 Draft.xlsx"`, `totals in "Annual Budget 2024 Draft.xlsx"`) is still a hard phrase under the rule above, for now. So is a quoted text that is not a filename with a known extension or a path (`".env.local"`, `"IAI_Endsem"`, `"notes about budget.xlsx"`).
- **Implementation.** `_Planning.quoted_identity` (planner 2.1); tests in `tests/unit/test_planner_v2.py`.

### D-008 V1 operator set
Status: decided · 2026-11-30 · Related: D-035, D-036

Supported: `type:` / `ext:`, `folder:` / `in:`, `created:`, `modified:`, `size:`, quoted phrases. Operators are explicit syntax: restrictive, so hard. A malformed operator is treated as literal text with a visible warning, never silently dropped.

Not in V1:
- fieldless `before:` / `after:`, which do not say which date is meant;
- `-term`, until evaluation shows exclusions work across both lexical and vector results;
- `OR`, `author:`, `tag:`, accessed-date operators, unless evidence justifies them.

`name:` is gated on a measurement (D-036). Operator names were checked against Microsoft Advanced Query Syntax; no compatibility is claimed (D-035).

### D-009 Clarification policy
Status: decided · 2026-11-30 · amended 2026-12-02 · Related: E9, D-056

- Ask only when plausible interpretations materially change results.
- At most two or three interpretations are compared internally.
- "Materially" means their top-10 result *membership* differs; ordering alone does not count.
- Ask before searching: no provisional results are shown while a material clarification is pending.
- Combine questions where practical, minimise burden, and do not ask questions unlikely to change the result.
- In non-interactive mode (`--json`), return a structured `clarification_required` response with the question and options and no results.

**Amendment (2026-12-02, owner decision after the S6 review; QUERY_ARCHITECTURE §13.1).** A format word the planner reads as part of the topic ("PDF parsing", "presentation skills", "Java interview") is no longer compared as "file type vs topic word":
- **Default:** the topic-word reading, with no question.
- **Label:** the response's `alternative_readings[]` shows the file-type reading and how to request it:
  - `syntax`: `type:<format>` (e.g. `type:pdf`); an operator keeps only that type (hard, D-004);
  - `answer`: passed as `answers`, re-plans the word as a file-type preference (§13.5).
  - No label when the word was answered, or when another cue in the query already applies that type.
- **Unchanged:** the top-10 comparison for created vs modified dates, and for year and recency cues; the fixed questions ("recent files", an unknown folder).
- **Rationale** (dev split only, S6 acceptance index):
  - the file-type reading removes the word from the topic and adds a preference; each alone changes the top 10 in most cases (73 and 71 of 86), so membership could not separate useful questions from useless ones;
  - 81 of the 85 questions were of this kind, and the owner-reviewed gold expects none;
  - in the 86 compared file-type readings, the target was in the topic reading's top 10 in 76 and in the file-type reading's in 47 (lost in 30, gained in 1).
- **Effect on the 261 gated dev queries:** 85 → 4 questions (32.6 % → 1.5 %), all 4 date-field questions gold expects; 0 unnecessary, 0 missed. This is a dev-set result, not a production guarantee.
- **Cost:** a user who meant the file type gets topical results until they use the label's syntax or answer. On dev, the file-type reading would have brought the target into the top 10 in 1 of the 86 compared readings.
- **Scope note:** the review's proposal also covered year and recency cues. The approved decision covers format words only, so those are still compared; on dev none was material.

### D-010 Relative-date interpretation
Status: decided · 2026-11-30

- **Calendar:** today, yesterday, this week/month/year, last week/month/year, "in March", "in 2024". "Last week" is the previous calendar week, Monday–Sunday; no trailing-7-day search is added.
- **Trailing windows** only for explicit phrases: "last 7 days", "in the past week", "past 3 months".
- **Vague phrases** ("recently", "a few days ago", "a while ago", "last semester"): no window is invented; soft recency, or clarification when material.
- **No dual date fallback in V1.**

Supersedes the 2026-11-30 earlier decision to search both last-week readings, which was withdrawn the same day.

### D-011 Created date is the default date
Status: decided · 2026-11-30 · Related: E9, QUERY_ARCHITECTURE §9

Date expressions refer to the created date unless the user says modified or changed. When the field is unspecified, both interpretations are compared internally; if top-10 membership differs, Syami asks before showing results. "Recent files" always asks which date is meant.

"Created" means when the file appeared on this disk. Known platform and application limitations are documented and covered by Windows fixture tests (D-028). Supersedes the previous planner behaviour, which mapped every relative date to modified time.

### D-012 Presentation formats
Status: decided · 2026-11-30

"Slides" or "presentation" in a file frame is a descriptive cue for `{.ppt, .pptx}`: strict-preferred when plain, hard when restrictive (D-004). No PDF slide detection or other presentation formats unless evidence later supports expanding scope. A preferred-format request may still surface a meaningfully stronger non-presentation in the labelled alternative group (D-014).

### D-013 Folder constraints
Status: decided · 2026-11-30

Folder names match exact path segments. An explicitly named folder is strict-preferred (hard with operator syntax or restrictive wording). If the folder does not exist in the index, Syami asks the user to check or clarify it, and never substitutes another folder. Folder filters are resolved in SQLite (D-016).

### D-014 Result groups and broader search
Status: decided · 2026-11-30 · Related: E10, QUERY_ARCHITECTURE §16

**Primary group.** Candidates satisfying every hard constraint. Results that satisfy strict-preferred constraints come first.

**Alternative group.**
- A candidate that fails a strict-preferred type, folder or date constraint may appear here only when it is meaningfully stronger topically than the best preferred result.
- It is labelled with the reason it appears.
- This group never bypasses a hard constraint.
- The score margin and result cap are tuned on dev data (E10).
- A failing candidate that is *not* meaningfully stronger appears in normal results after the alternative group, labelled with the unmet preference (D-031).

**Zero results.** Hard constraints are never silently relaxed. Syami offers a separate, clearly labelled broader search and runs it only when the user opts in.

**Broader search.**
- Relaxes soft constraints first, then strict-preferred; never hard.
- Each relaxation is shown and explained.
- Stale-content matches (D-017) may appear only here, labelled as matching an earlier version of the file. They are never mixed with current-content matches or shown in normal results.

### D-015 Structured result labels
Status: decided · 2026-11-30 · Related: QUERY_ARCHITECTURE §17

Labels cover:
- result group;
- satisfaction of each constraint;
- relaxed constraints;
- date basis;
- content-indexing status and reason;
- evidence;
- clarification state;
- degraded channels.

Labels are a structured contract shared by the query pipeline and user-facing output.

### D-016 Storage authority, filtering and synchronisation
Status: decided · 2026-11-30 · Related: E6, E7, E8, P-002, P-007

- SQLite is authoritative for metadata.
- LanceDB full-text search and SQLite FTS5 are benchmarked under the same conditions before choosing (E6).
- LanceDB filter behaviour is configured explicitly (`prefilter=True`) and covered by tests; post-filtering and implicit defaults are not relied on.
- No Redis unless measurements demonstrate a need; an in-process cache is preferred first.
- SQLite-first filtering and LanceDB copied-column strategies are benchmarked (E7). Folder paths are not copied into chunk rows; folder filters resolve in SQLite.
- Writes go to SQLite first, then a best-effort LanceDB update, then reconciliation. Injected failures and stale copies are tested; no blind retries.
- Realistic scales and filter selectivity are benchmarked, and estimates are replaced by measurements of a real indexed corpus when available.
- Replacement writes new data before retiring old, and keeps a version-retention floor. This supersedes roadmap R2.2 and §9.3 item 4.

### D-017 Changed content: `stale_content`
Status: decided · 2026-11-30 · Related: E8

When a file's content changes, its old chunks are not returned as ordinary current results. They are retained for recovery, marked `stale_content`, and excluded from normal search until replacement succeeds.

Proposed mechanism, validated by E8:
1. Each chunk row records the content hash it was built from.
2. Normal search accepts a chunk only if that hash equals the file's current hash in SQLite. Exclusion therefore does not depend on a LanceDB write succeeding.
3. New chunks are written.
4. SQLite records the indexed hash.
5. The reconciler then removes the old chunks.

While reprocessing is pending or failing, the file stays findable by name and metadata, labelled with its state. If the file reverts to its earlier hash, the retained chunks become current again without re-embedding. Stale matches are reachable only through the opt-in broader search (D-014).

### D-018 Metadata rows for every file; content states
Status: decided · 2026-11-30

Every file in the selected folders gets a SQLite metadata row. Only supported formats receive content extraction. Results and documentation distinguish:

| State | Meaning |
|---|---|
| `content_indexed` | Text was extracted and indexed |
| `metadata_only` | Supported format, but no usable text: no text layer, encrypted, or extraction failed |
| `unsupported` | No extractor for the type |
| `stale_content` | D-017 |

### D-019 File-format audit and legacy Office extraction
Status: decided · 2026-11-30 · Related: E12, D-034, D-037

- `.doc` and `.ppt` do not default to metadata-only without investigation.
- Audit `.doc`, `.ppt` and other potentially valuable extensions for usefulness, local extraction options, Windows compatibility, extraction quality, dependencies, maintenance burden, security and V1 fit. Recommend a small, defensible set.
- `olefile` alone is a container reader, not a text extractor. No custom binary-format parser is committed to until its extraction quality, dependencies, security and maintenance cost are evaluated against fixtures.
- Extraction is local only. Public, permissively licensed fixtures may be added to tests with their licence notices.
- Proposed dependencies and limitations are reported before any substantial dependency or converter is added.
- Tests include malformed and unsupported files and graceful extraction failures.

### D-020 Copies are distinct; safe failure
Status: decided · 2026-11-28

- Copied files keep distinct records and identities; equal content hashes alone never merge copies or turn a copy into a move.
- A failed or incomplete scan, an inaccessible directory, a temporary filesystem error, or a failure to open the vector store is never treated as proof that files or data are absent.
- Valid records are never deleted, and existing data never overwritten, because of a transient failure. Confirmed deletion is distinguished from uncertainty, data is preserved, and failures are reported clearly.

This supersedes roadmap §10.6 and R10.6 (automatic rebuild on any open failure).

### D-021 V1 interface
Status: decided · 2026-11-30

An interactive CLI session plus one-shot `--json` mode. No local server in V1.

### D-022 Data location
Status: decided · 2026-11-30

`%LOCALAPPDATA%\Syami`, overridable (for tests and portable use). The existing repository `data/` directory is treated as disposable test data: the index is rebuilt rather than migrated. `data/` is not deleted or overwritten without explicit confirmation.

### D-023 Packaging out of scope
Status: decided · 2026-11-30

No installer in V1. In scope: `uv`-based setup, a no-network test, and privacy-conscious logging.

### D-024 Deterministic planner first; no LLM selected
Status: decided · 2026-11-30

Start with a deterministic, rules-based query handler evaluated on representative queries. A local LLM is considered only if measured results show the deterministic approach is insufficient. No model is selected. No LLM orchestration framework is adopted. Supersedes roadmap R9's named starting model.

### D-025 Evaluation query generation and privacy
Status: decided · 2026-11-30

Realistic queries are generated with at least two models, neither of which is a planner under test, from short file descriptions:
- External models receive **public-corpus** descriptions only.
- Private-corpus queries are handwritten or generated by a local model.
- Private file contents never leave the machine and are never committed.
- *Clarified 2026-11-30 (D-040):* generators must also not belong to the **model family** of any planner under test (e.g. no Qwen-family generator while a Qwen planner is evaluated).

Bias controls:
- Measure query–target word overlap and stratify results by it.
- A human reviews and edits a sample.
- Handwritten user queries are a separate slice.
- The test split is frozen before planner rules change.

### D-026 Git workflow
Status: decided · 2026-11-30 (branch name confirmed the same day, resolving O-014)

Work on the existing mainline branch, `master` (tracking `origin/master`), only. No feature branches, no other branches, and no branch rename. Milestone commits; changes kept reviewable and the working tree clean. The roadmap is committed as supporting, non-binding research with a status header and errata.

### D-027 Dependencies: no `dateparser`; `pytest` dev-only
Status: decided · 2026-11-30

No `dateparser`; a tested grammar handles the agreed date phrases (D-010). `pytest` is added as a development-only dependency. Runtime dependencies currently installed but undeclared (`lancedb`, `sentence-transformers`, `python-docx`, `python-pptx`, `numpy`) are declared in S1.

### D-028 Known fixes in this sprint
Status: decided · 2026-11-30

1. Rename sync leaves `title_vector` stale, because the title text changes but the vector is not recomputed ([indexing.py:327-334](../src/syami/application/indexing.py#L327-L334), [processing.py:117-118](../src/syami/application/documents/processing.py#L117-L118)). Re-embed the name vector on rename. The previous plan's "no re-embedding on rename" applies to content embeddings only.
2. `document_type` drifts (processing writes `text`; rename sync writes `md`/`txt`). Use one type vocabulary across SQLite and LanceDB.
3. Windows creation-time fixture tests (copy, move, rename, atomic save, delete-and-recreate).
4. LanceDB filter behaviour configured explicitly and tested (`prefilter=True`; no post-filtering).
5. Structured result labels (D-015).
6. The data-safety defects listed under "Unverified observations" below are fixed with regression tests in S1–S2.

### D-029 Confirmed behaviour details
Status: decided · 2026-11-30 · Related: QUERY_ARCHITECTURE §9–§11, §14.1

Proposed during S0 drafting and confirmed by the owner:

1. "Word documents" covers `.docx` and `.doc`. Result labels state accurately whether each file's content was indexed (`content_state`).
2. "In March" without a year means the most recent March that is not in the future. Year-boundary tests are required (e.g. "in December" asked in January; "in March" asked during March).
3. "In the last week" means the trailing seven days. "Last week" means the previous Monday–Sunday calendar week.
4. A folder name may match several exact path segments; all of them match, and results show full paths.
5. Metadata-only queries are ordered by the date field they constrain, not by topical relevance.

### D-030 Coding rules adopted
Status: decided · 2026-11-30

[CODING_RULES.md](CODING_RULES.md) is adapted from the VERITAS `CODING_RULES.md` (supplied by the owner). It joins the binding documents, alongside IMPLEMENTATION_PLAN.md (D-002), and replaces the plan's former §5 rule list.

- **Kept:** inspection and scope, no silent inventions, escalation, testing discipline, user control, dependency discipline, explicit errors and provenance, reporting.
- **Added for Syami:** privacy and local-first operation, SQLite authority, retrieval semantics, index consistency and recovery, data protection, no unsupported claims.
- **Not transferred (VERITAS-specific):** ground-truth/telemetry isolation, physical constants, actuation fail-closed rules, the VERITAS technology stack.
- **Owner direction (2026-11-30):** routine reversible choices are made and documented without approval; only genuine blockers are escalated.

The VERITAS file at the repository root is the owner's reference copy. It is not part of Syami's documentation.

### D-031 Placement of results failing a strict-preferred constraint
Status: decided · 2026-11-30 · Closes O-015 · Related: QUERY_ARCHITECTURE §6.3, §16

**Question.** Where does a candidate appear when it satisfies every hard constraint, fails a strict-preferred constraint, and is not meaningfully stronger than the best preferred result?

**Options.** (A) In normal results, below the preferred results, labelled. (B) Not in normal results.

**Decision: A.** Normal results are ordered in three sections:
1. results satisfying every strict-preferred constraint;
2. the alternative group: failing results that are meaningfully stronger (margin δ, cap N; E10);
3. all other failing results, labelled with the unmet preference.

A result appears once. Strict-preferred constraints act through this ordering and the strict lane, not through a score adjustment.

**Rationale.**
- D-005 states that plain wording must "not silently exclude relevant non-PDF documents"; B would do exactly that whenever a non-preferred file is relevant but not dominant.
- PRINCIPLES 6 (no silent relaxation or reinterpretation) is satisfied by labelling, not hiding.
- A is consistent with "keep preferred-format results first" (D-014) and with the alternative group's purpose of surfacing strong exceptions above the rest.
- Because the ordering already puts preferred results first, an extra score adjustment for strict-preferred constraints would have no effect, so none is used (simplicity, PRINCIPLES 11).

**Evidence that would change this:** E3 and E10 results showing that section 3 is mostly irrelevant noise (low precision with no recall contribution).

### D-032 Default order of metadata-only queries without a date constraint
Status: decided · 2026-11-30 · Related: QUERY_ARCHITECTURE §14.1

A metadata-only query with no date constraint and no explicit sort ("PDFs in Downloads") is ordered by created date, newest first, then by path. The response labels the sort basis.

**Rationale.**
- Created is Syami's default date meaning (D-011), so the order uses the same basis users are told about.
- Newest-first is the conventional listing default, and date was the most used sort order in the Stuff I've Seen desktop-search study (cited in QUERY_PREPARATION_REPORT §1, talk slides; supporting evidence only).
- It is deterministic.

Ordering never filters, so no clarification is asked (D-009 applies to result membership, not order). The user can request another order explicitly.

### D-033 Provisional metadata-adjustment values and E14 method
Status: decided (values provisional) · 2026-11-30 · Closes O-013 · Related: P-003, E14

After D-031, the adjustment applies only to **soft** constraints, which arise only from hedged wording (D-004). On the fused score normalised to [0, 1]:

| Case | Adjustment (provisional) |
|---|---|
| Soft constraint matches | +0.05 |
| Soft constraint contradicted | −0.02 |
| Several soft constraints | Summed, capped at +0.05 / −0.02 in total |

**Rationale.**
- Hedged clues should only reorder near-ties, so the maximum effect is 5 % of the normalised range.
- The 5:2 ratio keeps version 1's intent (a match helps more than a contradiction hurts; +0.08 / −0.03) while fixing its scale error (P-003).
- These are starting values, not findings.

**E14 method.**
- **Data:** dev queries containing hedged metadata.
- **Grid:** match cap ∈ {0.02, 0.05, 0.10}, contradiction cap ∈ {0.01, 0.02, 0.05}.
- **Metric:** nDCG@10 on the hedged slice.
- **Constraint:** no significant loss (paired CI) on all other queries.
- **Choice:** the grid point with the best hedged-slice nDCG@10; ties go to the smaller caps. Scored once on test.
- **Fallback:** with fewer than 20 hedged dev queries, the values stay provisional.

### D-034 Runtime dependency licence policy
Status: decided · 2026-11-30 · Closes O-002

Runtime dependencies must be under permissive licences (MIT, BSD, Apache-2.0, PSF, or MPL-2.0, which is file-level). GPL and AGPL tools (e.g. antiword, catdoc) are excluded from the runtime dependency set.

**Rationale.**
- Syami's licence and distribution intent are not yet chosen. A permissive-only set keeps every future licensing option open.
- The cost is limited to the S7a choice of legacy-Office routes.

Revisit if the owner adopts a licence that permits copyleft dependencies.

### D-035 Operator names and Advanced Query Syntax
Status: decided · 2026-11-30 · Closes O-011

**Check performed.** The Microsoft Advanced Query Syntax reference ([learn.microsoft.com](https://learn.microsoft.com/en-us/windows/win32/lwef/-search-2x-wds-aqsreference)) lists `ext:`/`fileext:`, `size:`, `folder:`/`under:`/`path:`, `kind:` and `modified:`/`datemodified:` (checked 2026-11-30). No created-date keyword was confirmed.

**Decision.**
- Syami keeps its own operator set (D-008) and does **not** claim AQS compatibility.
- `ext:`, `size:`, `folder:` and `modified:` share AQS names, but their semantics are Syami's. Example: `folder:` matches exact path segments (D-013), and size units must be explicit.
- AQS-only keywords (`kind:`, `datemodified:`, `under:`, `path:`) are not aliased in V1.
- `ext:` accepts values with or without a leading dot.

### D-036 `name:` operator gate
Status: decided · 2026-11-30 · Closes O-005

`name:` (filename substring match, case-insensitive) is implemented in S5 only if a SQLite filename substring query over 100,000 file rows measures p95 ≤ 50 ms on the reference machine. Otherwise it is left out of V1 and documented as unsupported.

**Rationale.** 50 ms is one-eighth of the provisional warm-search budget (P-008), leaving headroom for the other channels. The measurement and the outcome are recorded as a results entry in S5.

### D-037 Closure of the remaining open questions
Status: decided · 2026-11-30

| Former question | Resolution |
|---|---|
| O-001 E12 reference text | **Method decided:** paired fixtures, where the same content is saved in the legacy and modern format, and the modern file's text, extracted with the trusted `python-docx`/`python-pptx` readers, is the reference. Public paired fixtures are used when available; otherwise S7b asks the owner to create two to four pairs in local Office, which is the only step needing the owner. Unpaired public fixtures test graceful failure only. |
| O-003 E10 floor value | **Method decided** (E10). The value is an output of E10. Stability criterion adopted: 95 % CI half-width ≤ 0.10. Until E10 completes, or if it reports "insufficient", the alternative group uses the provisional δ = 0.10 of the normalised fused-score range and N = 2 (P-009; the middle of the E10 grid). |
| O-004 Performance budgets | Governed by E13; P-008 stays provisional until then. |
| O-006 `-term` | Out of V1 (D-008). Reconsider only after V1 evaluation. |
| O-007 Lexical engine | Governed by E6; P-002 until then. |
| O-008 Metadata execution | Governed by E7; P-007 until then. |
| O-009 Dense input | Governed by E5; P-001 until then. |
| O-010 Filename-vector channel | Governed by E11; kept until then. |
| O-012 Content-indexed formats | An S7a deliverable. The V1 baseline is PDF, DOCX, PPTX, TXT and MD; `.doc`, `.ppt` and other audited formats are added only if they pass E12 and D-034. **Since extended** by D-051 (Tier 1) and D-058 (S7b); `.doc` and `.ppt` remain deferred (D-058). |
| O-014 Branch | Resolved by D-026. |

### D-039 S2 lifecycle implementation choices
Status: decided · 2026-11-30 (S2) · Related: D-016, D-017, D-018, D-020

Routine choices made while implementing S2, recorded because they set behaviour:

1. **Exclusion is a confirmed removal.** A file that still exists, but is now excluded (a new user exclusion or a default exclusion), is removed from the index. Excluding a folder is how a user removes it (PRINCIPLES 7).
2. **Scan status.** A scan that finished with read errors is recorded as `failed` with an `error_count`. Deletion and move reconciliation still run outside the uncertain paths. An aborted scan, such as a missing root, is recorded as `failed` instead of staying `running`.
3. **Without a vector store**, `index_directory` deletes confirmed-gone rows directly. Leftover vectors are removed by the reconciler's orphan check.
4. **Search-time exclusion of stale chunks** (D-017 step 2) needs the chunk-level content hash added in S4 and the current-content check in S6. S2 implements the SQLite side: the new hash is recorded at detection, old chunks are kept, `content_state = stale_content`, and replacement happens on reprocessing.
5. **Lease** uses the existing `processing_started_at` column; no separate lease column was added.
6. **Rename sync** still writes the LanceDB `title` and `document_type` as before. Vocabulary unification and filename-vector re-embedding remain S4 work (D-028).

### D-040 Local-LLM query interpretation: evaluated by E15, post-V1 only
Status: decided · 2026-11-30 · Related: D-024, E15, QUERY_ARCHITECTURE §20

D-024 ("a local LLM is considered only if measured results show the deterministic approach is insufficient") had no measurement behind it. E15 is that measurement.

- E15a, a dev-only pilot after S3a, sizes the possible benefit and measures resource cost.
- E15b, in S9 after S6, measures downstream retrieval on the frozen test split.
- **A positive E15 result informs a post-V1 decision only. It does not add an LLM to V1**; the V1 exclusion in QUERY_ARCHITECTURE §20 stays intact.
- E15's thresholds and budgets are provisional until approved (O-017, O-018).
- An LLM runtime would conflict with CODING_RULES §7 (no daemons or local servers); that conflict is resolved only if a post-V1 decision adopts one.

### D-041 Model weights under the licence policy; model downloads need approval
Status: decided · 2026-11-30 · Related: D-034, CODING_RULES §6

D-034's permissive-licence rule applies to model weights as well as code. Downloading a model is a user-controlled operation: the exact variant, size, licence and the decision it informs are reported first, and the download needs separate approval.

**Verified 2026-11-30, without downloading any model:**

| Ollama tag | Status | Parameters | Quantization | Download size | Licence |
|---|---|---|---|---|---|
| `qwen3.5:4b` | installed (digest `d8b0f5e9760c`) | 4.2B | Q4_K_M | 3.32 GB (2.65 model + 0.68 vision projector) | Apache-2.0, read from the installed model's licence layer |
| `qwen3.5:2b` | not downloaded | 1.9B | Q8_0 | 2.68 GB (2.01 model + 0.67 projector) | same licence layer digest (`sha256:50cbab8a892c`) as the installed model |
| `qwen3.5:0.8b` | not downloaded | 0.75B | Q8_0 | 1.32 GB (0.81 model + 0.21 projector + 0.30 draft model) | same licence layer digest |

Method: registry manifests and config blobs from `registry.ollama.ai` (a few KB each), and `ollama show` on the installed model. The Hugging Face card for `Qwen/Qwen3.5-2B` also lists Apache-2.0; the 0.8B card was not checked directly. The installed 4B tag still matches the registry's current model layer.

**Approval (2026-11-30, resolves O-016):** downloading `qwen3.5:0.8b` (1.32 GB) is approved **for local experimentation only** (E15a and E15b). This is not approval for public deployment or distribution. The download happens at E15a, recorded with the model digest.

### D-042 E15 dataset size and gold-plan annotation
Status: decided · 2026-11-30 · Resolves O-019 · Related: E15, results "Datasets"

**(a) Size.** Use the base allocation: 230 test queries, of which 80 are in the three LLM-relevant strata (descriptive 25, ambiguous/contrast 30, paraphrase 25).

*Limitation, stated with every E15 result:* at this size, small gains may be **inconclusive** (see the E15 resolution table). An inconclusive result is reported as inconclusive. It is never described as evidence that the approaches are equivalent.

**(b) Annotation.**
- The implementer drafts all gold plans from the labelling guide **before** writing or tuning any planner rules, and the drafts are frozen with the split.
- The owner reviews a sample of at least 20 %, stratified so every stratum is represented; unclear or disputed cases are resolved together.
- Corrections are applied to the whole set where the same pattern recurs.
- The review is kept practical: disagreements are logged with their resolution, without formal agreement statistics.

*Limitation:* the same party drafts the labels and later writes the planner rules. Freezing the drafts before rule work, and the owner's review, are the mitigations.

### D-043 Local-file testing and exclusion verification
Status: decided · 2026-11-30 · Related: D-018, D-020, D-025, D-039, PRINCIPLES 7

**Local files.**
- Realistic retrieval is also evaluated end to end on the owner's local files.
- Only explicitly configured test roots are indexed; the machine is never indexed indiscriminately.
- The current configured root is `Syami_TestWorkspace` (beside the repository; 16 files, 92 MB on 2026-11-30). Further roots are added only by the owner.
- Local configuration (roots, exclusions, handwritten queries, judgments) lives in a git-ignored folder, `eval/local/`.
- The local index uses its own data root, separate from the product's.
- Files, contents, queries and per-file results never leave the machine and are never committed or sent to external services. Only aggregate metrics are recorded here.

**Exclusions.**
- Exclusions are configurable per folder.
- Defaults cover only development and system folders (unchanged from `ExclusionPolicy`). Broad folders such as Documents or Downloads are not excluded unless the user excludes them.

**Exclusion verification.** Two cases, each with recognisable dummy marker files (unique marker tokens in `.txt` and `.md` content and in filenames):
- an explicitly excluded folder;
- an excluded folder nested inside an included folder.

An included control folder must be found. The checks, each required to hold for every excluded marker file:

1. **Metadata:** no SQLite row for any path under an excluded folder.
2. **No processing:** instrumented extractor, chunker and embedder wrappers record every path and text they receive. No excluded path, and no marker token, ever reaches them.
3. **Index:** no LanceDB row whose `source_path` lies under an excluded folder; a full-text search for each marker token returns nothing; and a scan of the stored chunk text finds no marker token.
4. **Search results** (once S6 exists): queries for the marker tokens and the marker filenames never return an excluded file.
5. **Exclusion added later:** excluding a previously indexed folder removes its rows and vectors (D-039 item 1).
6. **Logs:** no excluded path appears in logs at INFO level.

**Where the markers live.**
- *Committed automated test:* the markers exist only in temporary directories.
- *Local-file run:* the harness creates the marker fixture as a clearly named subfolder, `_syami_exclusion_check/`, inside the configured test root, containing dummy content only. It is not deleted afterwards without the owner's instruction.
- The owner's real folders (e.g. `Excluded/`) can additionally be configured as exclusions. They are verified by path only; their contents are never read for the check.

### D-044 S3a working decisions
Status: decided · 2026-11-30 · Related: D-025, D-042, D-043

1. **Pushing:** completed S3a milestones are pushed to GitHub as they finish. `eval/local/` (private files, local queries, judgments, local index, reports) stays git-ignored and out of commits.
2. **Query generation (option A):** the implementer prepares a generation pack built from **synthetic document descriptions only**. The owner runs it through two external models that are neither a planner under test nor of its family. The implementer writes no generated queries.
3. **Gold plans:** drafted by the implementer before any planner rule work; the owner reviews a reasonable sample (D-042), kept proportional to a personal project.
4. **Handwritten queries:** not a blocker for S3a or for freezing the synthetic test split. The owner expects to contribute about 15–20, possibly with friends, and to add more during real use.
   - *Limitation:* E1 prevalence estimates and E3's wrong-memory weights rest on this slice. With 15–20 queries they are rough, and E3 stays open unless at least 10 queries mention a file type (E3 rule).
5. **`Syami_TestWorkspace`** is a temporary fixture for automated and exclusion tests, **not** the real-world evaluation corpus.
6. **Realistic local-file evaluation:**
   - uses the laptop's intended drive and root scope;
   - the proposed scope and exclusions are shown to the owner and confirmed **before** any broad scan;
   - no whole-laptop scan happens without that confirmation;
   - this runs separately from the synthetic corpus work and does not block it.

### D-045 S3a milestone 4 data handling
Status: decided · 2026-11-30 · Related: D-025, D-042, D-044; report: `eval/data/gold/VALIDATION_REPORT.md`

**Inputs and validation.**
- Raw generator outputs (`astra_response/`, `opus_response/`) are preserved unchanged; byte-identical copies, SHA-256 verified, are used from `eval/data/generated_queries/`.
- The existing structural validator passed both sets (279 of 279 each).
- Guidance compliance was checked separately: 0 non-compliant ChatGPT queries, 4 non-compliant Claude queries.

**Routine choices made:**
- **No query text is edited.**
- **Exact cross-model duplicates** (21) are kept in the files but counted once (`duplicate_of`).
- **Non-compliant queries are reassigned to the stratum they actually represent** (3 clarification-needed → temporal; 1 explicit-restrictive → out-of-scope) rather than dropped. The requested stratum is kept as `requested_stratum`.
- **Gold plans are drafted** with an evaluation-only aid (`eval/syami_eval/gold_drafts.py`) from each request's cues and the query's words. Uncertain and consequential cases are flagged. Drafts stay provisional until the owner's review; the split is not frozen or hashed before approval.

**Limitations:**
- high query–target word overlap, including in paraphrase queries;
- the implementer drafting the gold plans shares Claude's model family with one generator.

### D-046 Gold review outcome and freeze (dataset `s3a-m4-v1`)
Status: decided · 2026-12-01 · Related: D-009, D-010, D-011, D-042, D-045; manifest: `eval/data/gold/FROZEN.json`

**Review rules applied** (owner decisions, made consistent across the set; `eval/LABELLING_GUIDE.md`; per-record verdicts in `eval/data/gold/review_verdicts.json`):
- **Vague recency** ("recently", "latest") is a soft recency signal on its field with no window. With a field word it is not a clarification.
- **Filenames** are recorded whole, spaces included. A filename-only query has no topic text (QUERY_ARCHITECTURE §12).
- **Quote-only queries** use the quoted words as topic text (§8).
- **A type phrase naming the container** ("text file") is a constraint.
- **Unfielded dates are provisional.** D-009 decides clarification by the two readings' top-10 membership, which needs a retrieval run. Records whose date field is unstated keep their drafted labels but are excluded from gated metrics unless the owner decided them. They are resolved by running both readings once retrieval exists (S6), as a new dataset version.
- **Last-opened time** ("I was looking at recently", claude-R0255) is deferred post-V1 (D-047 rule). No last-access time is stored. Windows access-time updates are often disabled or lag by up to an hour. Syami's own content reads would overwrite the time, and preserving it would need write access to user files. The record is excluded from gated metrics.

**Freeze.**
- **Command:** `.venv\Scripts\python eval\freeze_gold.py`.
- **Split hash:** `225c7e7079571d697d17e1255bbccb0a85843c44acc4471c725a4d9e243e2ef4`. It covers the corpus document split and every query's split, target, stratum and gated status.
- **File hashes:** SHA-256 with CRLF normalised to LF, for 27 files.
  - `gold_drafts.jsonl`: `cc03bf0c98794cf8f15f0b4de6bd3c3785aa92e6dca3c8ae67152587623b00a2`
  - `review_verdicts.json`: `719ffdeba3a32d876c44d73de1f5e7591a164c85b52dd487c160e1adb29e1d31`
  - the generated queries and generation pack (listed in the manifest).
- **Loading:** `syami_eval.frozen_gold.load_gold` verifies every hash before returning records. By default it returns only gated records (no duplicates, no provisional records). Regenerating the drafts is refused once frozen.
- **Counts:**
  - 558 records, 21 duplicates and 537 kept (ChatGPT 279, Claude 258);
  - **506 gated, 31 excluded:** clarification-needed 11 dev / 15 test; temporal 1 dev / 4 test.
  - **Gated dev/test by stratum:**
    - ambiguous 35/35;
    - clarification-needed 4/3;
    - descriptive 29/30;
    - explicit-restrictive 18/17;
    - folder 18/17;
    - hedged 24/18;
    - out-of-scope 12/13;
    - paraphrase 30/30;
    - plain-explicit 30/29;
    - pure-topical 24/23;
    - quotes/identity 17/16;
    - temporal 20/14.
  - LLM-relevant test queries (descriptive, ambiguous, paraphrase): **95**, all gated.
- **Validation:** `.venv\Scripts\python eval\validate_generated_queries.py` exits 0 with no problems (279 of 279 per model).
- **Tests:** `.venv\Scripts\python -m pytest -q`, covering `tests`, `experiments/tests` and `eval/tests`: 206 passed.
- **Known gap:** gated clarification-needed (3 test) and temporal (14 test) are below their base allocation of 15 until the provisional records are resolved. Neither stratum gates E2 or E15.

### D-047 Scope rule for out-of-scope capabilities
Status: decided · 2026-12-01 · Owner

If a currently out-of-scope capability can be added with minimal, low-risk work, implement it. If it needs meaningful architectural change, creates risk, or expands scope substantially, defer it explicitly, with the reason and an estimated scope. A capability is never rejected only because it is currently out of scope. Evaluation work supports Syami development and is time-boxed. It is not a project in itself.

### D-048 Lexical engine: LanceDB full-text search
Status: decided · 2026-12-01 · amended 2026-12-01 (S4 M2, below) · Related: E6 (result under E6), P-002, D-007, D-017

LanceDB FTS is the lexical engine for chunk text and filenames. SQLite FTS5 is not used.

**Implementation in S4:**
- **Index configuration:** with positions, stop words kept, lower case and ASCII folding. English stemming was in the original decision and is switched off by the amendment below. The configuration is recorded in `meta` as part of `vector_schema_version`; a change rebuilds the index.
- **Quoted phrases:** a positional phrase query proposes candidates. Every candidate is then verified against the stored chunk text (case and punctuation folded, no stemming; D-007), because the stemmed index can over-match.
- **Re-indexing:** rows written after the last re-index are still searched, so re-indexing is batched (auto-optimise threshold) and never blocks a write.

**Amendment (S4 M2, 2026-12-01).** Two findings from implementing phrase candidates change the configuration:
1. **Stemming is off.** With stemming on, the index stems a word before folding its accents. As a result, "resume tips" never matched "Résumé TIPS", and "creme brulee" never matched "Crème brûlée", which would silently exclude files under a hard phrase constraint. Without stemming, accent folding is consistent.
   - **Measured on the frozen gated dev queries** (`s3a-m4-v1`, 261 queries; LanceDB lexical only; unstemmed minus stemmed):
     - nDCG@10 −0.006 [−0.015, +0.005];
     - MRR@10 −0.017 [−0.056, +0.021];
     - Recall@50 −0.001 [−0.003, +0.0002].
   - **Decision rule** (fixed before the run): switch if there is no significant loss. No CI excludes zero, so stemming is switched off.
   - **Limitation:** the dev queries are synthetic. They were generated by LLMs from descriptions of the synthetic corpus, and they share much of their wording with their target documents (D-045). Exact word overlap makes stemming matter less, so this check may understate what stemming adds for real queries. The decision is revisited if S9 or the handwritten queries show a lexical recall shortfall. Word-form variation ("filter" and "filters") is also covered by the dense channel.
2. **Phrase queries do not see rows written since the last re-index.** Plain full-text queries do. When the chunks index has rows waiting for re-indexing, phrase search also runs an all-words query, which scans those rows, and verifies its candidates too. The statement above about re-indexing therefore holds for phrase search as well.

### D-049 Metadata execution: copied type, size and dates; folders as SQLite id sets
Status: decided · 2026-12-01 · Related: E7 (result under E7), P-007, D-016, D-017

**Implementation in S4:**
- **Copied columns:** chunk rows carry `extension`, `size`, `created_at` and `modified_at`. They do not carry folder paths, `source_path` or `title`; the title lives on the documents table.
- **Folder filters** resolve in SQLite to a document-id set, passed as `document_id IN (...)`.
- **Prefiltering:** every filtered vector or FTS query passes `prefilter=True` explicitly. The vector query builder's default is unset.
- **Keeping copies current:** a metadata change without a content change (a rename that changes the type, a modified-time change) updates the copied columns. This is best-effort, with `vector_sync_pending` and the reconciler.
- **Hard constraints are re-checked against SQLite at query time (S6),** so a stale copy can never return a file that violates a hard constraint. A stale copy that hides a file is repaired by the reconciler.
- **Retrieve-then-check is not used.**
- **Recorded uncertainty:** id sets above 2,501 ids and 250k chunks are unmeasured. At 100k chunks the flat vector search costs about 80-115 ms p95. Whether an ANN index is needed at larger scales is a question for E13/S9.

### D-050 Index updates: in-place reprocessing; separate-index rebuild only when required
Status: decided · 2026-12-01 · Owner · Related: D-016, D-020, D-052

Rebuilds are rare: changes to chunking, extraction, the embedding model or the index layout arrive through app updates.

1. **Compatible changes** (chunking or extractor improvements, with the same model and layout) are applied by **reprocessing files in place, one at a time**. Each file's previous rows stay live until its new rows are recorded (D-052). A file that fails keeps its previous content.
2. **Embedding-model or index-schema changes** use a **separate index**. The current index stays active until the new one passes validation and is switched to.
3. **After a switch,** the previous index is kept until the owner explicitly discards it.
4. **No old text is carried over.** Old extracted text is not automatically carried into a new index. If any file would lose content search at a switch, the files are reported and the owner decides.
5. **During a schema-change rebuild,** search falls back to name and metadata. No read-only readers for previous layouts are maintained.
6. **One-time migration:** none is needed. No user index predates the S4 layout. The git-ignored test index in `eval/local/` is regenerated.

**Implementation (S4 M3b, 2026-12-01).**
- **In-place reprocessing:**
  - `documents.indexed_pipeline` records the chunker and extractor versions behind each file's rows (`pipeline_version`, `EXTRACTOR_VERSIONS` in `application/documents/processing.py`). Each cycle, `queue_outdated` queues completed files with an outdated value.
  - Content state, hash and live versions are left untouched, so the old rows stay searchable until the new ones are recorded (D-052).
  - A failed reprocess of an unchanged file keeps its content. Content becomes stale only when the file's hash changed.
- **Registry** (`application/index_registry.py`, migration 4): `vector_indexes` lists each index's folder (next to the SQLite file), layout version, embedding model and state.
  - Stores are opened through it, every scheduler cycle.
  - On first use, the existing `lancedb` folder is registered as active if its layout is current or it doesn't exist. Otherwise it is registered as previous: kept, never rewritten.
- **Separate-index rebuild** (`application/index_rebuild.py`):
  - It starts when the active index's model or layout differs from the code's, or when no index is active.
  - Per-file progress is kept in `rebuild_items`. Files changed, renamed or deleted during the build are rebuilt or dropped before validation can pass.
  - An unavailable source file waits without using attempts.
  - **Validation:** no file waiting; every file built from its current state; no orphan or leftover rows; built rows present; a phrase smoke test on up to 20 files.
  - **Switch:** one SQLite transaction. The registry flips, and each file's state is copied from its build record.
  - If files would lose content search, `maintain_indexes` reports `awaiting_decision`, and `switch_to_build(accept_content_loss=[ids])` is the owner's explicit choice (amended below).
  - Only `discard_previous` deletes the previous index.
- **During a build, normal content processing pauses.** Scans continue. With a model change, processing would otherwise write new-model vectors into the old index. Processing also refuses to write into an index whose model differs from its embedder's.
- **Limitations, not built:**
  - There is no rollback after a switch. The previous index is kept, but restoring it needs a future command.
  - There is no free-disk-space check before a build.
  - Query-time model selection belongs to S6. During a model-change build, the active index's vector channel must be reported as degraded if the loaded model differs from the index's (`model_id` in the registry). The lexical and phrase channels need no model.
  - New and changed files become content-searchable only after the switch.

**Amendment (2026-12-01): unavailable files and the content-loss decision.** Before this amendment, a file whose source could not be read (an unplugged drive, a locked file) blocked a switch indefinitely.
- **The decision covers failed and unavailable files.** A file that is searchable now and would not be after the switch is reported with a reason, which `ValidationReport.describe_loss()` and `maintain_indexes` spell out:
  - `failed`: its build failed on every attempt;
  - `unavailable`: its source could not be read;
  - `no_text`: the new build found no text.
- **The decision names files.** `switch_to_build(accept_content_loss=[ids])` takes the document ids the owner saw. If any other file would lose content search at switch time (for example, one that became unavailable after the owner looked), the switch is refused. A boolean is rejected.
- **Unavailable files are never treated as built:**
  - In the build, they are retried every step without using attempts. If the drive returns before the switch, the file is built normally and nothing is lost.
  - At an accepted switch, they become `metadata_only` with reason `rebuild_unavailable`, with no live versions, hash or pipeline recorded, and are queued for normal processing.
  - An unavailable file that has nothing searchable to lose (already metadata-only, stale or unprocessed) does not block the switch. It takes the same `rebuild_unavailable` state.
- **Normal processing** also treats an unreadable source (`FileNotFoundError`, `PermissionError`) as unavailable, not as a failed attempt. It is retried hourly (`UNAVAILABLE_RETRY_SECONDS`) without using attempts, with reason `source_unavailable` if it was never indexed. Before this, such a file gave up after five attempts (about 75 minutes) and never recovered when the drive returned.
- **Safety is unchanged.** The decision and the per-file states are written in the switch's single SQLite transaction. The old index stays active until that commit, and is kept as `previous` afterwards.
- **Automatic switching is unchanged.** When validation passes and no file would lose content search, the switch happens without a decision.

### D-051 File-type expansion and extraction safety
Status: decided · 2026-12-01 · Owner · Related: D-019, D-034, E12

**Order of work:**
1. Fix gaps in the supported formats:
   - Word tables, headers and footers;
   - PowerPoint tables, grouped shapes and speaker notes;
   - text-file encodings;
   - clear states for locked and scanned PDFs.
2. Add Tier 1:
   - plain-text code, documentation and configuration files;
   - HTML;
   - Jupyter notebooks;
   - RTF;
   - saved emails (`.eml`).
3. Spreadsheets follow in S7. (Done in S7b, D-058.)

**Deferred, with reasons:** OCR, legacy `.doc`/`.ppt`, `.msg`, archives, OpenDocument, EPUB and media (assessment of 2026-12-01). **Amended by D-058 (2026-12-02):** OpenDocument and EPUB are now content-indexed; the others stay deferred, each with the reason given there.

**Default exclusions** cover development folders, generated files and secrets. The folders Syami scans are never silently broadened.

**Extraction safety:**
- size and decompression limits;
- per-file time limits or isolation if they can be kept contained; otherwise the specific reason is reported and the work deferred.

Extraction stays local, and runtime dependencies stay permissive (D-034).

**Implementation (S4 M3c, 2026-12-01).** Stdlib only: no new runtime dependency.
- **Gaps in the current formats** (extractor family versions bumped to 2, so existing files are reprocessed in place, D-050):
  - **Word:** body paragraphs and tables in document order, one line per row with cells joined by ` | `. Merged cells are read once; nested tables follow their row. Headers and footers come after the body, each distinct text once. Not read: text boxes and content controls.
  - **PowerPoint:** grouped shapes (recursively) and tables. Speaker notes become their own unit (`unit_type = notes`) on the slide's locator.
  - **Text encodings** (`text_decoding.py`), tried in order:
    1. a byte-order mark (UTF-8, UTF-16, UTF-32);
    2. UTF-16 without a mark, recognised by its NUL pattern;
    3. strict UTF-8;
    4. Windows-1252, with its five undefined bytes read as Latin-1.

    NUL bytes or more than 1% control characters mean binary content: reason `undecodable`.
  - **PDF:**
    - an empty user password is tried first, as viewers do; otherwise the file is `encrypted`. AES-encrypted files are also `encrypted`, because pypdf needs a cryptography package Syami does not ship;
    - pages that draw images but have no text: `no_text_layer` (scans; OCR is not in V1);
    - no text and no images: `no_text`;
    - pypdf's own limit errors: `decompression_limit`.
- **Tier 1** (`domain/document.py` `FORMAT_FAMILIES`, `TEXT_EXTENSIONS`):
  - **Plain text:** documentation (`.md`, `.rst`, `.adoc`, `.tex`, ...), about 60 source-code extensions, and configuration (`.json`, `.yaml`, `.toml`, `.ini`, `.xml`, ...).
  - **HTML:** visible text and the title. Scripts, styles and `<head>` are dropped; `alt` text is kept; a declared `<meta charset>` is honoured.
  - **RTF:** a small converter. It skips font and colour tables, pictures, field instructions, `\*` destinations, headers and footers. It honours `\ansicpg`, `\'hh` and `\uN` with `\ucN`.
  - **Jupyter notebooks:** markdown, code and raw cells, one unit per cell. Outputs are skipped (generated and often large).
  - **`.eml`:** Subject, From, To, Cc and Date headers, then the plain body (or the HTML body converted). Attachments contribute their names only.
  - **Deferred:** spreadsheets and `.csv`/`.tsv` (S7). Done in S7b (D-058).
- **No-text states:** a file with no indexable text is `completed` and `metadata_only`, with a reason from `NO_TEXT_REASONS`: `no_text`, `no_text_layer`, `encrypted`, `undecodable`, `too_large`, `decompression_limit` or `text_limit`.
  - These outcomes are not retried. The filename row is written, so the file stays findable by name and metadata.
  - Exception (D-054): an unchanged, already-indexed file that stops at a limit keeps its earlier content.
  - A missing or locked source is instead `source_unavailable` (D-050 amendment).
- **Newly supported types:** a file recorded as unsupported (no hash) is hashed and queued at the next scan, with no change needed on disk.
- **Extractor fixes reach failed files:** `documents.attempted_pipeline` (migration 5) records the pipeline of the latest attempt (of a failed one until D-054). `queue_outdated` gives a failed file a fresh set of attempts when its extractor version has changed since.
- **Default exclusions** (`application/exclusion/policy.py` `DEFAULT_RULES`):
  - **Named rules:** version control; Python environments (any folder containing `pyvenv.cfg` or `conda-meta`); Python caches; JavaScript dependencies; IDE folders; `build`/`dist` next to a project file; `target` next to `Cargo.toml`/`pom.xml`; `bin`/`obj` next to a .NET project; lock, minified and source-map files; credential folders (`.ssh`, `.aws`, `.kube`, ...); secret files (`.env*`, private keys, `*.pem`, `*.pfx`, `*.kdbx`, `.npmrc`, `credentials.json`, ...); Windows system folders and files; application-data folders.
  - **Ambiguous names need evidence.** Folder names such as `build`, `venv`, `bin` or `target` are excluded only with evidence of generated output. A user's own `build` or `venv` folder is scanned. `*.key` is not excluded, because it is also Apple Keynote's extension.
  - **Visible and configurable:** `exclusion_rules()` lists every rule with its state. `set_default_rule_enabled()` switches one, stored in `default_exclusion_settings` (migration 5). Each scan reports per-rule counts in `ScanReport.excluded`, logged as rule ids without paths.
  - **Selected roots are unchanged:** only paths inside a selected folder are tested; a selected folder itself is never excluded.
- **Safety limits (P-012):** file size per family; Office ZIP member count, total unpacked size and compression ratio, checked from the archive directory before parsing; extracted-text length.
- **Isolation:** the scheduler's processing service extracts in one long-lived child process (`IsolatedExtractor`).
  - The time limit is per file. A timeout or crash kills the child, a fresh one serves the next file, and the file is retried under P-010 with reason `timeout` or `extractor_crashed` once attempts run out.
  - Exceptions keep their type across the process boundary, so an unavailable source is still recognised.
  - Tests and tools use in-process extraction, where the same limits apply but there is no time limit.
- **Not built:**
  - **Memory limit for the extraction process:** this needs a Windows job object; the input limits bound memory instead.
  - **OCR, legacy `.doc`/`.ppt`, `.msg`, archives, OpenDocument, EPUB:** deferred, as decided. OpenDocument and EPUB were added in S7b (D-058).
  - **The owner's exclusion choices are not yet exposed in a user interface:** this is S8 (CLI); the functions exist.

### D-052 Live row versions
Status: decided · 2026-12-01 · Related: D-016, D-017, D-050; invariants 4, 5, 8

**Problem.** A replacement wrote new rows, deleted the old ones, then updated SQLite. A crash between the first two steps left both versions in LanceDB. When only the pipeline had changed (D-050), both versions carried the same content hash, so nothing could tell them apart.

**Decision.** SQLite records each document's live chunk version and live filename version (migration 3).
- **Write order:**
  1. add the new rows;
  2. record their version in SQLite, in the same transaction as the indexed hash and content state;
  3. retire the other versions. This is best-effort; the reconciler finishes it.
- **Search admission** (`application/search/admission.py`) admits a row only if:
  - its version is live;
  - for chunks, its content hash equals the file's current hash and the content state is `content_indexed`;
  - every hard condition holds on SQLite's values.

  At every crash point exactly one version is valid, and a stale LanceDB copy can never satisfy a hard constraint.
- **Processing re-hashes the file after extracting it.** If the file changed since the scan, nothing is written, and the file is retried under P-010 after the next scan records its new hash.

### D-053 Chunk-level embedding reuse
Status: decided · 2026-12-01 · Owner (requested in the S4 M3c work package) · Related: D-050, D-052

**Problem.** Editing a large file re-embedded every chunk, even when most chunk texts were unchanged. Embedding is the dominant processing cost (about 15 ms per 200-token chunk on the development laptop).

**Decision.** When a file is processed again, a chunk whose text is identical to a chunk already stored for the same file takes the stored vector; only new or changed texts are embedded, each distinct text once. The filename vector is reused the same way when the filename text is unchanged.

**Safety conditions** (`DocumentProcessingService._reusable`, `prepare(reuse=...)`):
- **The same index and the same model.** Vectors come only from the live rows (D-052) of the same document, in the index the new rows are written to.
  - That index's model and the embedder's model must both be known and equal.
  - During a rebuild, a file built again reuses only vectors from its earlier build in the new index, never from the old index.
  - Any change to how vectors are computed must change `EMBEDDING_MODEL_ID`, which forces a separate index (D-050) and so also prevents reuse.
- **Matched by exact text, never by position.** A vector depends only on its text and the model. Position, locator, unit type, content hash and copied metadata always come from the new chunk, so identical chunks at several positions share one vector and each keeps its own metadata.
- **Stored vectors are checked.** One with the wrong length or a non-finite value is embedded again.
- **A failed read never blocks processing.** If stored vectors cannot be read, everything is embedded, as before.
- **Crash safety is unchanged.** Reuse only changes where a vector comes from; the write order of D-052 is untouched.

**Measurement** (`eval/measure_embedding_reuse.py`; synthetic documents; real `all-MiniLM-L6-v2` on the development laptop's CPU).
- Each row averages ten edits at different places in one document.
- "Embedded" counts the texts sent to the model, including the filename when it changed; "reused" counts reused chunk texts plus the filename.
- Times are to prepare the file: extract, chunk and embed, with and without reuse.

| Format | Edit | Chunks | Embedded | Reused | With reuse | Without |
|---|---|---|---|---|---|---|
| Markdown (120 paragraphs) | word replaced | 54 | 1.0 | 54.0 | 0.14 s | 0.79 s |
| Markdown | sentence added (~10 tokens) | 55 | 1.9 | 53.7 | 0.16 s | 0.79 s |
| Markdown | passage added (~60 tokens) | 58 | 2.6 | 56.5 | 0.16 s | 0.84 s |
| Word (120 paragraphs) | word replaced | 54 | 1.0 | 54.0 | 0.16 s | 0.80 s |
| Word | sentence added | 55 | 1.9 | 53.7 | 0.16 s | 0.80 s |
| Word | passage added | 58 | 2.6 | 56.5 | 0.17 s | 0.89 s |
| PowerPoint (60 slides) | any of the three | 60 | 1.0 | 60.0 | 0.10–0.11 s | 0.49–0.66 s |

- **Edit cost.** Per-slide and per-page formats re-embed only the edited chunk. Formats that merge paragraphs into chunks (Markdown, text, Word) re-embed one to three chunks: a length change moves the next chunk boundaries, and greedy packing realigns within one or two chunks.
- **Reprocessing.** A reprocess with unchanged output (an extractor version bump that changes nothing for a file, D-050) embeds nothing.
- **Limitations:**
  - Reuse is within one document only; identical text in a copied file is embedded again.
  - The chunker is unchanged. Content-defined chunk boundaries could reduce the merged formats' one to three chunks further, but would need a chunker version bump; not worth it at these numbers.

### D-054 A resource limit never replaces an unchanged file's valid content
Status: decided · 2026-12-01 · Owner (clarification requested after S4 M3c) · Related: D-050, D-051, D-052, P-012

**Problem.** A limit outcome (`too_large`, `decompression_limit`, `text_limit`) was treated like any no-text outcome: the file was written as `metadata_only` and its earlier chunk rows were retired. When an unchanged file was reprocessed in place after an extractor version change (D-050), a newer extractor that reads more (D-051: tables, notes, headers) or a newly added limit could remove content that was still a correct description of the file's bytes.

**Decision.** The three limit reasons (`LIMIT_REASONS`) describe a safeguard, not the file. If processing stops at one of them, and all of the following hold, nothing is written and the earlier rows stay live:
- the file's current hash equals its indexed hash;
- it is `content_indexed`;
- it has a live chunk version.

In that case:
- **What is recorded:**
  - `processing_status = completed`;
  - the content state stays `content_indexed`, with the limit as `content_state_reason`;
  - live versions and `indexed_pipeline` are unchanged, so the rows are known to come from the older pipeline;
  - `attempted_pipeline` is the current pipeline.
- **No retry loop.** `queue_outdated` skips a completed file whose current pipeline was already attempted. The same bytes under the same pipeline give the same outcome. A content change or the next extractor version tries again.
- **The safeguards are not weakened.** The over-limit extraction is still refused; only the decision about the old rows changes.

**Unchanged behaviour, stated for clarity:**

| Situation | Size, unpack or text limit | Timeout or crash (isolated extraction) |
|---|---|---|
| Unchanged file, reprocessed after an extractor change | Earlier content stays searchable; reason recorded (this decision) | Failure, retried under P-010; earlier content stays searchable throughout, also after the last attempt (D-050) |
| Content changed since it was indexed | `metadata_only` with the reason; old rows retired, as they describe old bytes. Between the scan and processing they are `stale_content` and hidden (D-017) | Failure, retried; `stale_content` (hidden) meanwhile |
| Never indexed | `metadata_only` with the reason; never recorded as indexed | Failure, retried; `metadata_only` with reason `timeout` or `extractor_crashed` |

- **A content verdict is not a limit.** `no_text`, `no_text_layer`, `encrypted` and `undecodable` describe the file. A newer extractor's verdict replaces earlier rows: for example, binary data an older extractor indexed as text.
- **A rebuild (D-050) cannot keep old rows:** they hold vectors from another model. A file that newly hits a limit there is content loss, which needs the owner's named decision before the switch.
- **Limitation.** Raising a limit in P-012 does not by itself requeue files that hit it. They are tried again at their next content change or extractor version. A limit change that should reach existing files needs an extractor version bump.

### D-055 Planner v2 (S5): schema, working decisions and the E2 dev run
Status: decided (working decisions open to the owner's review) · 2026-12-01 · Related: D-004–D-013, D-029, D-036, D-042, D-047, E2

**What was built.**
- **`QueryPlan`** (`src/syami/domain/query_plan.py`) replaces `SearchQueryPlan`. It is immutable and typed, and carries:
  - spans over the normalised text, each with a role;
  - the topic (lexical and dense text), quoted phrases and identity probes;
  - constraints, each with interpretation, restrictiveness, enforcement (derived from the D-004 table by one pure function) and evidence;
  - ambiguities, sort, warnings, `degraded`, and the schema and planner versions.

  `to_dict()` writes constraint values in the gold-plan shapes.
- **Planner v2** (`src/syami/application/search/planning/`) is deterministic and pure: no I/O and no LLM (D-024).
  - **Stages:** command prefix → operators → quotes → identity → sort → dates → recency words → sizes → folders → types.
  - **Overlap resolver:** a stage never takes text an earlier stage took, and no stage edits text.
  - **Validation:** a plan whose spans are out of bounds or overlapping, or whose evidence does not match the text, becomes a degraded plan. So does any exception: topic = normalised query, no constraints.
- **Version 1 code removed from the product** (S5 task 11). The B1 planner and its plan types moved to `experiments/b1_planning.py` and `experiments/legacy_plan.py`, as E2's baseline. Its 27 tests moved with it. They were also ported to v2 (`tests/unit/test_planner_v2.py`, `test_v1_*`), each changed expectation citing its decision.
- **E2 failure bank** (S3a task 1, not built in S3a): `eval/data/failure_bank/failure_bank.jsonl`.
  - **Contents:** 69 gold plans, H-002's 9 reproductions plus the 60 H-001 queries.
  - **Labelling:** from the labelling guide, committed (`6574d32`) before any v2 rule was written.
  - **Owner review (D-042), 2026-12-02:** 14 of 69 entries (20.3 %), one per category. H11 corrected to filename identity (D-007 amendment); the other 13 accepted in this review. Logged in `eval/data/gold/review_log.md`.
  - **SHA-256 (LF):** `970a2d1dfd3dfa54be2aad170cda3c6fe4a7815d4dd04fef4b63728a2af0ae71` (after the H11 correction; before it, `4be6a2a1ed2f795ad9797eabe93cb73a551135f8b587d640c1597ec315c83bef`).
- **E2 scoring** (`eval/syami_eval/plan_scoring.py`, `eval/run_e2.py`): the E2 metrics and the McNemar and bootstrap screen. The runner refuses the test split, which is scored once, in S9.

**Working decisions** (made without the owner, low risk; each is a small change if reversed):
1. **Topic text.**
   - It keeps every word outside the taken spans except a fixed list of closed-class words: articles, pronouns, auxiliaries, prepositions, request verbs, hedges and generic file nouns (`file`, `notes`, ...).
   - All-capitals words (`IT`, `AI`) are always kept.
   - This is how the §5 invariant ("words are removed only when they belong to a constraint, an operator or a command prefix") is read: no topic word is ever on the list.
   - Words of a cue read as part of the topic ("about Word document templates") are always kept.
   - A vague date's words stay in the topic, because no constraint was made from them.
2. **Identity in mixed queries.** Path and filename probes are removed from the topic; identifier tokens (`CS601_A1`) stay in it. A query that is only an identity has no topic (§12).
3. **Type vocabulary** (`vocabulary.py`):
   - Word = `.docx` + `.doc` (D-029); presentation = `.pptx` + `.ppt` (D-012);
   - "text file" = `.txt` and "markdown" = `.md` (gold convention);
   - spreadsheet (descriptive) = `.xlsx`, `.xls` and `.csv`; Excel = `.xlsx` and `.xls`;
   - "python scripts" = `.py`;
   - `type:docx` stands for the Word family.
   - Bare `doc`/`docs` is a generic noun, not Word: "the design doc" must not become a type.
   - A bare extension token that is also a word (`java`) needs a file frame like any weak word.
4. **Frames.**
   - **Strong format words** (PDF, pptx, PowerPoint, plural slides) name the file. Exceptions: after a topic preposition, inside an "about …" phrase, or at the start of the topic before another topic word ("PDF parsing").
   - **Weak words** (word, text, markdown, presentation, deck) need a file noun ("Word document"), a frame word after them ("presentation about"), or a determiner or hedge before them at the end of a clause ("maybe a Markdown").
   - **Several type cues** are one constraint on the union of their types, enforced as the weakest of them.
5. **Restrictiveness.**
   - A hedge earlier in the clause, or within three words after the cue ("pdf? not sure"), makes the cue hedged.
   - A restrictive word just before the cue (determiners and file nouns may stand between) makes it restrictive.
   - Hedged wins.
6. **Dates.**
   - A trailing window covers [reference − N units, reference] in whole dates ("in the last week" = 8 calendar dates).
   - A current period ends today.
   - "since March" runs from 1 March to today.
   - A date with no field word is `created` with `field_stated = false`, plus an ambiguity record. Whether to ask is decided in S6 by top-10 membership (D-009, D-046).
   - "recent files" without a field word is a fixed question (`ask`).
   - "recently" with a field word is a soft signal only.
7. **Folders.**
   - "in/inside/under/within/from … folder|directory" and "in the folder X" are folder cues. "in folder structure" (no article, plain lower-case name) is not.
   - Known Windows folders (Downloads, Desktop, Documents in capitals, ...) count after in/inside/under/from, but not after "on". The gold labels do not treat "on my Desktop" as a folder.
   - Whether the folder exists is checked in S6, against the index (§11).
8. **Edge cases.**
   - Quotes around an operator are kept as text with a warning; the operator stands.
   - A negated cue ("not the pdf") is kept as text with a warning (D-008).

**`name:` operator gate (D-036).**
- **Measurement:** `eval/measure_name_operator.py`. It ran a `filename_key LIKE '%term%'` query over 100,000 rows with the real schema, 300 queries, on the development laptop.
- **Result:** p50 27.3 ms, **p95 35.7 ms**, maximum 40.0 ms, against a gate of 50 ms.
- **Outcome:** `name:` is supported (`NAME_OPERATOR_ENABLED`). It is hard and matches a case-insensitive filename substring; execution is S6.

**E2, dev split and failure bank** (`eval/run_e2.py`; dataset `s3a-m4-v1`, 261 gated dev queries; planner pins in the report). B1 → D1:

| Slice | Harmful hard | Missed explicit | Enforcement correct | Ambiguity flagged | Topic recall |
|---|---|---|---|---|---|
| Failure bank (69) | 2.9 % → **0** | 18.8 % → 0 | 71.0 % → 100 % | 0 → 100 % (11) | 0.841 → 1.000 |
| Dev, all (261) | 2.3 % → **0** | 32.6 % → 2.7 % | 44.1 % → 95.4 % | 0 → 91.2 % (68) | 0.911 → 0.986 |
| Explicit (48) | 12.5 % → 0 | 52.1 % → 0 | 35.4 % → 95.8 % | 0 → 83.3 % (12) | 0.899 → 0.977 |
| Descriptive (29) | 0 → 0 | 93.1 % → 13.8 % | 3.4 % → 79.3 % | 0 → 60 % (5) | 0.924 → 0.984 |
| Ambiguous (35) | 0 → 0 | 0 → 0 | 0 → 100 % | 0 → 100 % (35) | 0.781 → 0.994 |
| Pure topic (24) | 0 → 0 | 0 → 0 | 91.7 % → 100 % | 0 → 100 % (2) | 0.958 → 1.000 |

- **Failure-bank row re-run 2026-12-02** after the H11 correction (planner 2.1). D1 is unchanged. B1's harmful rate rose from 1.4 % to 2.9 % because B1 also reads H11 as a hard quoted phrase. Its topic recall moved from 0.844 to 0.841 because H11 now has no topic tokens (52 queries scored instead of 53). The dev rows are unchanged: no dev query is only a quoted filename or path.
- **Other figures:** date field correct 16.7 % → 100 % (24 dev queries with a date). p95 planning latency 0.29 ms (B1) and 0.22 ms (D1).
- **Hard gate:** 0 harmful hard constraints on the failure bank. **Passed.**
- **Regression screen** (exact McNemar per stratum and metric; bootstrap CI on the topic-recall difference): no stratum has a signal against D1.
  - B1 is better on 1 query (descriptive, enforcement) against 23 the other way.
  - Every topic-recall CI lies above −0.04, and none has an upper bound below 0.
  - With 5 metrics × 4 E2 strata, about one false signal would be expected at α = 0.05.
- **Tuning on dev** (allowed by E2). After the first dev run, six general fixes were made: "write" removed from the non-topic list; a weak format word at a clause end needs a determiner or hedge ("per slide"); the month-pattern order ("in March this year"); format words deep in an "about …" phrase; hedges after "?"; no folder after "on".
  - Remaining dev misses were left where gold relies on knowing the target document. Example: "that deck about rehearsing aloud" is gold-ambiguous because the target is about presentation skills.
- **Fuzzing:** a seeded sweep of 300,000 generated queries produced no degraded plan. Seven overlap bugs found on the way were fixed, each now covered by the committed fuzz tests.

**Limitations.**
- The failure bank and the planner were both written by the implementer, so passing the bank is necessary but weak evidence. The owner reviewed 14 of the 69 labels on 2026-12-02 (D-042 asks for at least 20 %); one was corrected (H11). The other 55 were not reviewed individually.
- Test-split scoring, the confirmed-regression check and E2's final status wait for S9.
- Clarification (whether to ask), unknown-folder questions and query execution are S6.
- **Follow-up (potential issue, found 2026-12-02; to assess in the D-055 review or S6, not an approved change).**
  - **Example.** The unquoted query `Notes about Budget.xlsx` becomes a filename lookup for `Budget.xlsx`. The other words are dropped ("notes" and "about" are non-topic words), so the topic is empty and the mode is identity.
  - **Risk.**
    - Identity uses exact normalised equality (§12), so the lookup may miss a file named exactly `Notes about Budget.xlsx`.
    - With no topic, no content search runs, so notes that discuss `Budget.xlsx` would also be missed.
  - **Possible fix.** When other words surround a filename, keep a content-search reading alongside the filename lookup. This would revise part of working decision 2 (filename probes are removed from the topic).
  - **Scope.** The quoted form, and the D-007 amendment for a query that is only a quoted filename, are not affected.

### D-056 Search execution (S6): implementation, working decisions and acceptance
Status: decided (working decisions open to the owner's review) · 2026-12-02 · Related: D-005-D-017, D-029, D-031, D-032, D-043, D-049, D-055, P-003-P-005, P-009

**Implementation** (IMPLEMENTATION_PLAN S6 tasks 1-9):
- `application/search/execution.py` (`SearchCoordinator`): modes, channels, lanes, admission, quote and current-content checks, groups, clarification, broader search, degradation.
- `application/search/ranking.py` (pure): MaxP, lane merge, normalised RRF (k = 60), soft adjustment, the §15.4 order, the D-031 sections.
- `application/search/labels.py` (pure): §17 labels and evidence.
- `infrastructure/database/db.py`: planner-aligned predicates (exact folder segments, escaped `LIKE`, type sets, created and modified, `name:`), id sets, `metadata_documents`; identity lookups now ordered by id.
- `domain/search.py`: result groups, constraint labels, clarification, degradation and the full `SearchResponse`.
- Planner: `plan(query, readings)` re-plans with answered readings (§13.5); default plans are unchanged.
- LanceDB store: `chunk_rows` (quote verification beyond the phrase budget); searches select `_score` / `_distance` explicitly.
- Clarification policy lives in `execution.py`, not a separate `clarification.py`. The boundary is unchanged: it is orchestration over pure planner and ranking code.

**Working decisions** (low risk; each is a small change if reversed):
1. **Answers** are readings keyed by the ambiguity's span start (`answers={11: "modified"}`); the planner re-plans with them. An answered ambiguity is never asked again.
2. **Metadata-only candidates.** Every listed file satisfies every hard constraint and at least one other non-vague stated criterion. Files meeting every strict-preferred constraint come first (D-031). A query with only vague signals lists every eligible file. Without this, a strict-preferred-only query ("PDFs in Downloads") would list the whole index after its matches.
3. **Vague signals** ("recently", "large") have no value to match, so they get no score adjustment (§15.3 defines it for hedged constraints with a value) and are labelled `unknown`. In metadata-only mode they set the order: recency by its date field, newest first; "large"/"small" by size.
4. **Lane merge.** The strict and relaxed lanes of one channel ran the same query, so a document keeps its better raw score from either; no extra vote (§14.3).
5. **Low diversity** (§14.4): a full page of 200 chunks covering fewer than 10 documents is fetched again at 400.
6. **Deterministic budget cut** (invariant 9). LanceDB breaks score ties arbitrarily; the acceptance run found a query whose 200th BM25 score was shared by 4 chunks. Each channel now fetches twice its budget, sorts by score, document and chunk, and cuts at the budget. A tie that may continue past the fetched page is dropped whole.
7. **Alternative group with no preferred result:** the margin δ is measured from 0.
8. **Relative paths** (S6.1): equality on the filename key, then the stored path must end with the whole relative path at a segment boundary. With several roots, every matching file is returned (as D-029 does for folders). Absolute paths use exact `path_key` equality.
9. **Folder segments** are matched over the whole absolute path, so a folder name above a scan root matches every file below it (e.g. "Documents" when the root is inside Documents).
10. **Material questions** (D-009): the first two pending ambiguities, in span order, are each flipped once and run internally; questions for those whose top-10 membership differs are batched into one request. Since the D-009 amendment (2026-12-02), format words in the topic are not among them, so the two comparisons go to date, year and recency ambiguities.
11. **Unknown folder**: a fixed question with no options ("check the name, or search without it"); another folder is never substituted (§11).
12. **Broader search**: soft constraints relaxed first; only if that finds nothing, strict-preferred too. Every result labels every constraint; `relaxed[]` lists the relaxed ones it misses. The stale-content group excludes files already shown.
13. **Explicit sort in a topical query** orders results within each section; relevance breaks ties.
14. **Search loads the embedding model from the local cache only** (`local_files_only`, invariant 11). A missing model is an embedding degradation. Indexing keeps its existing loading (open item below).

**Acceptance** (`eval/run_s6_acceptance.py`; synthetic corpus, 311 files, real `all-MiniLM-L6-v2`; 261 gated dev queries; the test split is not used). Each query ran normally and again, with every clarification answer, as a broader search, and with the content-vector channel failing. Invariants 5-8 are re-derived from SQLite and stored chunk text by `syami_eval/s6_acceptance.py`.
- 963 responses, 81,429 results: **no violations** of invariants 5, 6, 7, 8, 9 or 10 (after working decision 6).
- Exclusion check 4 (D-043) passes, and its negative control fails as it should.
- Warm search latency on this corpus, including clarification's internal runs: p50 49 ms, p95 120 ms, maximum 252 ms. Not comparable with P-008's 50k-chunk budget.

**Limitations and open items.**
- ~~**Ask rate (owner decision, E9).** 85 of 261 dev queries (33 %) returned a question: 86 ambiguous-cue questions and 4 date-field questions. Gold expects 4.~~ **Resolved by the D-009 amendment** (2026-12-02): 4 of 261 (1.5 %), matching gold. The S6 acceptance re-run after the amendment found no violations: 791 responses, 75,297 results. There are fewer responses than before because only 4 queries now have answers to re-run.
- **Unsupported files have no LanceDB filename row**, so they are found by exact name and by `name:` (a SQLite substring match), not by plain words in a topical query. §18.4 says "searchable by name". The fix is an S4 change, proposed below and not implemented. Since D-058 (S7b), the 52 newly content-indexed extensions have filename rows; the limitation remains for types that are still unsupported.
- ~~Indexing contacts the model hub when it loads the embedding model.~~ **Resolved by D-057** (2026-12-02): model loading is offline everywhere; the download is an explicit setup command.

**Review of the open items (2026-12-02, owner request; nothing below changes behaviour).**

*1. Clarification rate.* Method: `SearchCoordinator` on the S6 acceptance index (synthetic corpus, real model), all 261 gated dev queries; the test split was not used.
- **Every one of the 86 ambiguous-cue questions is a type cue:** presentation 27, Word 14, Markdown 12, PDF 12, Java 11, text 10. No year or recency cue was material.
- **Why they are material: the rule cannot tell them apart.** The constraint reading does two things, and each alone changes the top 10 in most cases:
  - removing the word from the topic changes it in 73 of 86;
  - adding the strict-preferred type changes it in 71 of 86, because a preference is designed to reorder.
  
  The default and constraint readings share a median of 3 of their top 10. A relevance-based check (E9's gold definition) would not help either: the relevant files in the top 10 differ in 83 of 90 compared readings.
- **The default reading is usually right.**
  - In the 86 compared file-type readings, the target file is in the default top 10 in 76, but in the constraint reading's top 10 in only 47.
  - The constraint reading loses the target in 30 cases and gains it in 1.
  - (Corrected 2026-12-02: the first version, "79 of 90 against 51, gains 2", mixed in the 5 compared date readings.)
  - Examples:
    - "presentation skills keeping one idea per slide": `presentation` → presentation files; the target is lost.
    - "Markdown links footnotes and diagrams": `Markdown` → `.md`; the target is lost.
    - "PDF parsing reading order in multiple columns": `PDF` → `.pdf`; 4 of 10 shared.
- **Some ambiguity records are spurious.** For 24 of the 86 questioned cues, the owner-reviewed gold records no ambiguity:
  - `Java` (11), e.g. "Java interview slides…";
  - `presentation` (9);
  - `Word` (3);
  - `text` (1).

  This is a planner precision issue for the D-055 review.
- **Gold:** the 4 date-field questions are exactly the 4 dev queries gold expects to ask. Gold expects no ambiguous-cue question (D-046 froze these labels after owner review).
- **Proposal (approved 2026-12-02 for format words only, and implemented as the D-009 amendment; year and recency cues stay compared).** Stop comparing "constraint vs topic word" readings of type, year and recency cues the planner reads as part of the topic. Instead:
  - show the reading taken as a non-blocking interpretation label, with the explicit syntax for the other reading (`type:pdf`);
  - keep the top-10 comparison for created vs modified dates, and the fixed questions.
- **Expected dev effect:**
  - 85 → 4 questions (1.5 %): necessary 4, unnecessary 0, missed 0 against gold (now 81 unnecessary);
  - one fewer internal retrieval per ambiguous query.
- **Cost:** a user who meant the file type gets topical results, with the type not preferred, until they rephrase or use the label's syntax. On dev, that reading would have brought the target into the top 10 in 1 case.
- **Narrower variants considered and rejected:**
  - a membership-overlap threshold has no principled value (the overlaps spread from 0 to 9);
  - a relevance-based check cannot run at query time.

*2. Unsupported files and name search.* A full fix touches several S4 mechanisms, so it is proposed, not implemented:
- the scan's queue rule for unsupported types (D-051: recorded without a hash, never queued);
- processing (write a filename-only row with an embedded filename);
- the rebuild work list and validation (D-050 builds only content-indexed types);
- the reconciler's requeue of a missing filename row.

Each consistency and admission check already works per `indexed_filename_version` and would need no change.
- **Cost:** one short filename embedding per unsupported file, and rebuilds include them.
- **Until then:** exact names and `name:` find every file, including unsupported ones (`tests/integration/test_unsupported_names.py` pins both, and the remaining gap).
- The D-055 follow-up (`Notes about Budget.xlsx`) is unchanged.
- Date ranges use the query time's fixed UTC offset; a range crossing a daylight-saving change can be an hour off at one end (no effect in India).
- Folder id sets above 2,501 ids remain unmeasured (D-049).
- δ, N, the soft adjustment, budgets and RRF k stay provisional (P-003-P-005, P-009; E10, E14).
- The CLI and `--json` (S8) are not built; `answers` is the API the CLI will use.

### D-057 Offline model loading; the model download is an explicit setup step
Status: decided · 2026-12-02 · Owner request (S6 review) · Related: D-023, D-056, invariant 11, P-006

**Problem.** `SentenceTransformer(name)` asks the model hub for updates even when the model is cached, so indexing (and search, until D-056) contacted the network, against invariant 11. A first run also downloaded the model implicitly.

**Decision.**
- **Offline by default.** `SentenceTransformerEmbedder` loads with `local_files_only=True` everywhere (processing, the scheduler, the reconciler, rebuilds, search, eval tools). The hub is never contacted.
- **Missing model.** `EmbeddingModelUnavailable` (an `OSError`) says the model is not installed and gives the setup command.
  - Processing: the file uses **no attempt**, its reason is `embedding_model_unavailable`, and it is retried every `UNAVAILABLE_RETRY_SECONDS`, as for an unreachable source. Rebuilds treat it the same way.
  - Search: the vector channels are skipped and labelled degraded (§19).
- **The download is a setup step the user runs** (the only network use, D-023):
  - `.venv\Scripts\python -m syami.infrastructure.embedding --download`
  - `--check` reports, without network, whether the model loads.
- **Setup on a new computer:** `uv sync`, then the download command once. Indexing before the download records each file as waiting for the model, and nothing is lost.

**Tests** (`tests/integration/test_offline_model.py`): every socket call blocked and recorded:
- the installed model loads and embeds with no network attempt;
- indexing and search end to end make no network attempt;
- a missing model raises the actionable error without a download attempt;
- indexing with a missing model records the reason and uses no attempt;
- only `download_model` loads with `local_files_only=False`;
- the setup check reports a missing model.

### D-058 S7b format expansion: spreadsheets, OpenDocument, EPUB, Office variants; lock-file exclusion
Status: decided at the owner's request (S7b: "broad file-format support for V1"); working decisions open to the owner's review (below); dependencies approved by the owner on 2026-12-02 (CODING_RULES §7), odfpy not · 2026-12-02 · Related: D-012, D-018, D-019, D-034, D-037, D-038, D-050, D-051, D-054, D-055, E12, P-012; audit and matrix: [FORMAT_AUDIT.md](FORMAT_AUDIT.md)

**Decision.** Content extraction for 52 more extensions, through the existing lifecycle (scan, isolated extraction, chunking, embedding, rebuild, reconciliation). No format has its own indexing path.

**What is decided and what is not.**
- **Set by the owner (S7b request):** broad format support for V1 within the existing architecture; local, offline extraction only, with no cloud services, Office automation or external services; spreadsheets first; partial extraction never presented as complete; a precise, tested rule for Office lock files; the spreadsheet type vocabulary kept; planner semantics unchanged.
- **Working decisions** (made during implementation; open to the owner's review, each a small change if reversed):
  1. the readers: openpyxl and xlrd rather than python-calamine; the standard library for OpenDocument and EPUB;
  2. spreadsheet units and chunking: one line per row, the sheet name and first row repeated in each chunk, the 40 % share above which a header row is not repeated;
  3. limit values: 2,000,000 cells, 64 MiB per XML part, the new file-size limits (also provisional under P-012);
  4. all-or-nothing extraction (no partial content state) as the way to keep partial content from being presented as complete;
  5. password-protected Office files as `encrypted`, and the Word and PowerPoint extractor versions bumped to 3, which reprocesses every existing Word and PowerPoint file once;
  6. reading a `.xls` by its content (BIFF, ZIP workbook or HTML table); reading an unparseable CSV as plain lines;
  7. an EPUB with a missing chapter is a failure; font obfuscation alone does not block extraction;
  8. the lock-file patterns (the Office and OpenDocument extensions covered, and LibreOffice's `.~lock.*#`);
  9. keeping planner semantics by deriving `KNOWN_EXTENSIONS` from the extensions indexed before S7b;
  10. which plain-text extensions were added, and which formats are deferred, with the reasons below.
- **Approved by the owner (2026-12-02):** the runtime dependencies openpyxl, et-xmlfile, xlrd and defusedxml, and the dev-only fixture writer xlwt (CODING_RULES §7). odfpy was not approved and is not used (below).

| Family (extractor version) | Extensions | Reader |
|---|---|---|
| `xlsx` (1) | `.xlsx`, `.xlsm`, `.xltx`, `.xltm` | openpyxl, read-only streaming, cached values |
| `xls` (1) | `.xls` | xlrd; a `.xls` that is really a ZIP workbook or an HTML table is read as one |
| `csv` (1) | `.csv`, `.tsv` | standard library; existing text decoding |
| `odf` (1) | `.odt`, `.ott`, `.ods`, `.ots`, `.odp`, `.otp` | standard library ZIP + defusedxml |
| `epub` (1) | `.epub` | standard library ZIP + defusedxml + the existing HTML extractor |
| `docx` (2 → 3) | adds `.docm`, `.dotx`, `.dotm` | python-docx, with the variants' content types registered |
| `pptx` (2 → 3) | adds `.pptm`, `.ppsx`, `.ppsm`, `.potx`, `.potm` | python-pptx, likewise |
| `text` (2) | adds 30 plain-text extensions: `.rmd`, `.qmd`, `.org`, `.mdx`, `.bib`, `.sty`, `.cls`, `.srt`, `.vtt` and source-code types | existing text extractor; output for existing files unchanged |

**Dependencies** (runtime; all pure Python, permissive, D-034; pinned per D-038; approved by the owner on 2026-12-02, CODING_RULES §7):
- `openpyxl` 3.1.5 (MIT) and its dependency `et-xmlfile` 2.0.0 (MIT);
- `xlrd` 2.0.2 (BSD);
- `defusedxml` 0.7.1 (PSF): hardened XML parsing for OpenDocument and EPUB. openpyxl uses it automatically when it is installed.

**Dev-only fixture writer** (approved by the owner on 2026-12-02, CODING_RULES §7): `xlwt` 1.3.0 (BSD) writes the `.xls` test files, so those fixtures don't share the extractor's assumptions. The `.xlsx` fixtures use XlsxWriter, which python-pptx (approved stack) already installs; it is not a new dependency.

**OpenDocument fixtures are written by hand; odfpy is not used.** odfpy 1.4.1 was proposed as the `.ods`/`.odt`/`.odp` fixture writer and was not approved. Its licensing, checked in the pinned distribution:
- no licence file and no licence field; the package metadata lists Apache, GPL and LGPL classifiers without saying what each covers;
- the file headers grant different terms: 29 of its 34 modules are LGPL-2.1-or-later only, including every module the fixtures loaded except the package's `__init__.py`; `__init__.py` and `userfield.py` are Apache or GPL-2.0-or-later; `teletype.py` and `easyliststyle.py` are GPL-2.0-or-later only; `thumbnail.py` embeds an image under CC BY-SA 3.0.

The package-level licence is therefore ambiguous, and the parts used are not permissive, so odfpy was replaced, as the owner directed for that case. `tests/format_fixtures.py` now assembles ODF 1.2 packages from the specification with the standard library. Before the switch, the reader produced identical units from the odfpy-built and the hand-written files in six cases: the default, small, template and multi-sheet spreadsheets, the text document and the presentation.
- **Trade-off:** hand-written fixtures are not independent of the reader. Both rest on the same reading of the ODF specification, so a misreading shared by both would not be caught, and they do not show that files written by other software (LibreOffice, Microsoft Office) are read correctly. That evidence belongs to the open real-file E12 run (S9). The EPUB fixtures were already written this way.

Password-protected Office fixtures were generated once with msoffcrypto-tool (MIT) and committed in `tests/fixtures/encrypted/`. The tool is not a dependency: its `cryptography` dependency would let pypdf open AES-encrypted PDFs, which would change D-051's behaviour.

**Spreadsheets.**
- **Units:**
  - a `sheet` unit (the sheet's name) for each sheet with at least one non-empty row;
  - then one `row` unit per non-empty row, cells joined by ` | `.

  Empty cells inside a row are kept, so columns line up with the header; trailing empty cells are dropped. Whitespace inside a cell becomes single spaces.
- **Values:** what the file stores.
  - Formulas are never evaluated: a formula contributes its cached result, or nothing.
  - Number formats are not applied in `.xlsx`/`.xls` (0.25 stays 0.25). `.ods` stores display text, which is used.
  - Dates are ISO dates.
  - Hidden sheets are read. Not read: charts, images, comments, macros.
- **Chunking** (a new rule for the new `spreadsheet` document type):
  - rows are merged per sheet up to the target size, and a chunk never spans sheets;
  - every chunk starts with the sheet name and the sheet's first row (usually the headers), unless that row would take over 40 % of the target;
  - a row too long for one chunk is split, each piece after the sheet name;
  - locator: `sheet_index`, `row_index`. CSV has no sheet name.

  Rules were added only for document types that had no stored chunks, so `CHUNKER_VERSION` is unchanged and no existing chunk changes.
- **Cell limit:** at most 2,000,000 visited cells per file. Empty cells inside rows count, and a forged sheet dimension is ignored. Over the limit, the file is `metadata_only` with the new reason `cell_limit`, a limit reason for D-054.

**No partial extraction.** Every limit stops the whole file: nothing is indexed and the reason is recorded. `content_indexed` therefore always means the file's complete extractable text.
- A `.ods` repeat attribute is expanded only for cells with text, and counts towards the cell limit.
- An EPUB whose spine names a missing chapter is a failure, never a book indexed without that chapter.

**Encryption and damaged files.**
- **Password-protected Office files** (`.docx`, `.xlsx`, `.pptx` and variants) are OLE2 files with an `EncryptedPackage` stream. They are now `encrypted`.
  - **This changes existing behaviour:** they used to be extraction failures, retried five times.
  - The `docx` and `pptx` extractor versions were bumped to 3, so existing Word and PowerPoint files are reprocessed in place (D-050).
  - Unchanged output embeds nothing (D-053). Failed encrypted files get fresh attempts and reach `encrypted`.
- **Other encrypted formats** also become `encrypted`:
  - `.xls`: xlrd's "Workbook is encrypted";
  - OpenDocument: `encryption-data` in the manifest;
  - EPUB: `rights.xml`, or `encryption.xml` covering a chapter. Font obfuscation alone does not stop extraction.
- **Damaged files:**
  - Damaged, truncated or zero-byte ZIP formats are failures retried under P-010, and are listed as `metadata_only` (`extraction_failed`) meanwhile. PDF, Word and PowerPoint already behaved this way.
  - A zero-byte `.xls` or `.csv` has no text (`no_text`); a binary `.csv` is `undecodable`.
  - A CSV the csv module cannot parse is read as plain lines.
- **XML safety:**
  - XML with entity declarations is refused (defusedxml).
  - XML parts read whole (OpenDocument text and presentations, EPUB chapters) are bounded at 64 MiB each; spreadsheets stream.

**Office lock files** (amends D-051's default exclusions). New default rule `office_lock_files`, in category `generated` and switchable like the others. It matches:
- `~$*.<ext>` for the Word, Excel, PowerPoint and OpenDocument extensions;
- LibreOffice's `.~lock.*#`.

Before the rule, the owner file Office writes next to an open `.docx`/`.pptx` (`~$name.docx`, about 160 bytes) was queued as a document, failed extraction and used retry attempts (reproduced in `test_s7b_lifecycle.py`). Now these files are:
- excluded and counted per scan;
- removed at the next scan if already indexed (D-039).

A real file whose name starts with `~$` but has another extension (`~$notes.txt`) is still scanned.

**Planner unchanged** (no change to D-055).
- The planner's `KNOWN_EXTENSIONS` is no longer derived from every content-indexed extension. It is built from the extensions indexed before S7b plus its fixed list, verified identical (125 entries).
- Otherwise extraction would have turned words such as "org", "tf", "v" or "s" into type cues.

Consequences:
- **Type families are unchanged:** "spreadsheet" is `.xlsx`/`.xls`/`.csv`, Excel `.xlsx`/`.xls`, presentation `.pptx`/`.ppt` (D-012), Word `.docx`/`.doc`.
- **Other extensions are queried with `type:` or `ext:`** (`type:xlsm`, `type:ods`, `type:ppsx`). `type:xls` names the Excel family (an existing convention).
- **Exact-filename queries** are recognised only for listed extensions. `deck.ppsx` is found through its filename row instead.
- **Filename rows:** newly content-indexed files get one, which ends the D-056 name limitation for these types.

**Deferred, with reasons** (amends D-051, and closes D-019's investigation for now):
- **`.doc`, `.ppt`:** no permissive, maintained, local reader exists.
  - antiword and catdoc are GPL (D-034).
  - LibreOffice and Apache Tika are external installs; Tika's client downloads a server.
  - Office automation is excluded.
  - A custom OLE parser (D-019) could only be validated against files saved by Office, which needs the owner's paired fixtures (D-037). Fixtures made by the parser's own author would share its assumptions.

  These files stay findable by name and metadata.
- **`.msg`:** extract-msg is GPL, and a custom MAPI parser has the same validation problem.
- **`.xlsb`:** the only readers are LGPL (pyxlsb) or native (python-calamine), for a rare format.
- **Apple `.pages`/`.key`/`.numbers`:** no maintained permissive reader (protobuf inside ZIP).
- **OCR, archives, media:** out of V1 (D-051).
- **`.log` and other generated text:** not added; usually large, generated and noisy.

**Validation.**
- **Tests:** `tests/unit/test_formats_s7b.py`, `tests/unit/test_spreadsheet_chunks.py`, `tests/integration/test_s7b_lifecycle.py` and `tests/integration/test_s7b_search.py`. They cover, per format, success, failures and limits, plus encryption, chunking, rebuild, reconciliation, isolated extraction, lock files, offline operation and search.
- **Real pipeline** (`eval/run_format_check.py`): one file per extension through isolated extraction, the real model loaded offline, and search. 43 of 43 checks passed:
  - every format's unique word returned its file first;
  - encrypted, damaged, binary and lock files ended in the expected states.
- **E12 status: partial.** Extraction matched the expected text exactly on generated fixtures (100 % token recall on those), and every damaged, encrypted, empty or binary fixture failed gracefully. That does not satisfy E12: its representative files were not measured, and no real files were read. The real-file run is open (results.md E12; IMPLEMENTATION_PLAN S9).

**Limitations.**
- Fixtures for the Office variants differ from their base format only in the main content type, as Office's own do (plus a macro part Syami never reads). Files saved by Office itself were not tested.
- Not read from `.xlsx`/`.xls`: number formats, charts, comments, text boxes in sheets, pivot caches.
- Extraction cost: every existing Word and PowerPoint file is reprocessed once after the version bump.

### D-038 Dependency lock reproduces the tested environment
Status: decided · 2026-11-30 (S1) · Related: D-027, PRINCIPLES 12

**Problem.** An unconstrained `uv lock` of the declared dependencies, followed by sync, would have upgraded the environment the project was developed and measured with:
- `torch` 2.13.0 → 2.15.0, a large download;
- `sentence-transformers` 5.7.0 → 6.3.0, a major version that could change embeddings;
- `python-dateutil` 2 → 4;
- and it would have removed `pyrefly`, the configured type checker.

**Decision.** `pyproject.toml` pins every resolved package to its installed, tested version through `[tool.uv] constraint-dependencies`, and declares `pyrefly==1.2.0` in the dev group. After this, `uv sync` installs only `pytest` and its two dependencies. Upgrading a pinned package is a deliberate change with its own entry here.

---

## Provisional defaults

Each is used until the named experiment decides it. Code and documents mark these values as provisional.

| ID | Default | Decided by | Notes |
|---|---|---|---|
| P-001 | Dense-retrieval input is the planner topic text | E5 | Original query is the alternative |
| P-002 | Lexical engine is LanceDB full-text search | E6 | **Decided by D-048 (2026-12-01).** SQLite FTS5 was the alternative |
| P-003 | The whole metadata-adjustment behaviour (QUERY_ARCHITECTURE §15.3): normalise the fused score to [0, 1]; soft-constraint match +0.05 and contradiction −0.02, total capped at those values (D-033) | E14 | Context: the previous absolute caps (+0.08 / −0.03) exceed the maximum four-channel RRF score of 4/61 ≈ 0.066 if added directly, and the previous documents never stated whether they were additive. |
| P-004 | RRF with k = 60 and equal channel weights | not scheduled in V1 | Pre-existing; never evaluated on Syami data |
| P-005 | Candidate budgets: identity 25, metadata 100, filename BM25 50, content BM25 200 (expand to 400), filename vector 50, content vector 200 (expand to 400) | not scheduled in V1 | Pre-existing |
| P-006 | Embedding model `all-MiniLM-L6-v2`, 384-d, normalised | not scheduled in V1 | Changed only if S9 results show a dense-retrieval shortfall |
| P-007 | Type, size, created and modified are copied to LanceDB rows; folder filters resolve to an id set in SQLite | E7 | **Decided by D-049 (2026-12-01).** Folder paths are never copied to chunk rows (D-016, decided) |
| P-008 | Warm search p95 ≤ 400 ms at 50k chunks; ≤ 800 MB resident memory with the model loaded | E13 | Kept provisional until comparable baseline and corpus measurements exist |
| P-009 | Alternative-group margin δ = 0.10 of the normalised fused-score range; cap N = 2 | E10 | The middle of the E10 grid; D-031, D-037 |
| P-010 | Processing lease 30 min; at most 5 attempts; retry delay 5 min × 2^(attempt − 1), capped at 24 h | not scheduled in V1 | Engineering defaults in `application/documents/lifecycle.py`; revisit if real indexing shows long-running documents or frequent transient failures |
| P-011 | LanceDB table snapshots younger than 1 hour are kept; older ones are removed by the reconciler's maintenance step | not scheduled in V1 | D-016's version-retention floor (`SNAPSHOT_RETENTION` in `application/reconciliation.py`). It protects searches in progress and gives a short recovery window without unbounded disk growth |
| P-012 | Largest file opened: PDF, Word, Excel 2007+, OpenDocument and EPUB 200 MiB, PowerPoint 500 MiB, Excel 97-2003 100 MiB, RTF, notebooks and email 50 MiB, text, code, HTML, CSV and TSV 20 MiB. At most 2,000,000 spreadsheet cells visited per file (empty cells inside rows count). XML parts and EPUB chapters parsed whole: at most 64 MiB each (D-058). Office archives: at most 10,000 members, 1 GiB unpacked, ratio 200:1 for members over 1 MiB. At most 3,000,000 extracted characters per file. 120 s per file when extraction is isolated | not scheduled in V1 | Engineering defaults in `infrastructure/documents/limits.py` (D-051). pypdf's own per-stream limits (75 MB) also apply. Revisit if real folders show useful files over a limit |

---

## Pre-registered experiments

Shared rules:

- Thresholds and methods are fixed here before a run.
- 95 % confidence intervals come from a paired bootstrap over queries (10,000 resamples, recorded seed) unless an entry says otherwise.
- Tuning uses the dev split only. The test split is scored once, and its hash is recorded at freeze.
- A zero rate in N queries is reported with its approximate 95 % upper bound (3/N). This describes uncertainty; it is not an acceptance threshold.
- Each result entry records data version, commit, hardware and configuration.

**Datasets (built in S3a)**

- **Corpus:** a synthetic public corpus of about 300 documents across 20–30 topics. It contains planted collisions, identical copies, created/modified divergence and week-boundary dates.
  - Every document records its topic label and collision group.
  - Graded relevance is derived by construction (the query's target = 2, other documents of the same topic = 1) and validated by human review of a 10 % sample.
- **Split:** group-aware. Corpus documents (with their collision groups) are assigned to dev or test, and every query follows its target document. Contrast pairs and perturbation families stay together. The split hash is recorded at freeze, before any planner rule or prompt work.
- **Strata:** each query has one primary stratum (secondary tags are allowed).

  Base allocation of reviewed queries:

  | Primary stratum | Dev | Test | Minimum it serves |
  |---|---|---|---|
  | Explicit, restrictive (operators, "only") | 15 | 15 | E2 "explicit" (with the plain-explicit stratum) |
  | Plain explicit ("PDFs about RRF") | 25 | 25 | E2, E3; E10 dev |
  | Descriptive ("slides about …") | 25 | 25 | E2, E15 (≥ 20 test); E10 dev |
  | Ambiguous / contrast pairs | 30 | 30 | E2, E15 (≥ 20 test); pairs kept whole |
  | Paraphrase / conversational | 25 | 25 | E15 (≥ 20 test) |
  | Pure topical | 25 | 25 | E2 (≥ 20 test) |
  | Hedged | 20 | 15 | E14 (≥ 20 dev) |
  | Temporal (calendar, trailing, vague, created/modified, boundaries) | 15 | 15 | D-010, D-011 coverage |
  | Folder (multi-word, unknown, "A/B") | 15 | 15 | D-013 coverage; E10 dev |
  | Quotes and identity | 15 | 15 | D-007, §12 coverage |
  | Clarification-needed | 15 | 15 | E9 |
  | Out-of-scope probes (negation, typos) | 10 | 10 | harm only |
  | **Total** | **235** | **230** | |

  About 15 % more queries are generated than kept, to allow for review removals.
- **Evaluation-only slices** (never used for tuning):
  - handwritten queries (E1 prevalence, E3 weights): about 15–20 initially, more added during real use; not a blocker (D-044);
  - the E4 imperfect-wording slice: 40 quoted phrases × 5 perturbation types, plus the 40 exact originals (240 queries, labels derived automatically).
- **Development-only:** the failure bank (H-002 plus the 60 re-labelled H-001 queries, about 69; must always pass).
- **Private corpus:** owner-written queries, kept local only.
- **Size:** about 824 public queries in total (base allocation, D-042). About 584 need gold plans, drafted by the implementer before planner rule work and sample-reviewed by the owner; the 240 E4 queries are labelled automatically. The synthetic corpus stays a modest controlled set and is not expanded beyond what E15 needs.
- **Local-file evaluation** (D-043, D-044): the laptop's intended scope, confirmed by the owner before any broad scan, with owner-written queries and judgments in git-ignored `eval/local/`. `Syami_TestWorkspace` is only a test fixture. Aggregate metrics only are recorded here.

| ID | Question | Status |
|---|---|---|
| E1 | How often do queries contain type, date, folder or quote cues? | planned |
| E2 | Planner v2 vs current planner (plan level) | dev run done (D-055); test scored in S9 |
| E3 | Restrictive-only vs every-explicit-cue-hard | planned |
| E4 | Exclusion risk of hard quoted phrases | planned |
| E5 | Dense input: original query vs planner topic | planned |
| E6 | Lexical engine: LanceDB FTS vs SQLite FTS5 | planned |
| E7 | Metadata execution strategy | planned |
| E8 | Synchronisation under injected failures | planned |
| E9 | Clarification rate and necessity | planned |
| E10 | Alternative-group margin and cap | planned |
| E11 | Filename-vector channel ablation | planned |
| E12 | Format extraction quality, per format | partial: generated fixtures only (D-058); real-file run open (S9) |
| E13 | Performance at scale | planned |
| E14 | Metadata adjustment parameters | planned |
| E15 | Local-LLM query interpretation (E15a pilot, E15b decision run) | planned |

### E1 Cue frequency
Handwritten slice; share of queries containing each cue kind (type, date, folder, quote, operator). Informational; sizes E3, E4 and E9. No decision rule.

### E2 Planner v2 vs current planner
- **Alternatives:** current `QueryPlanner` (B1) vs planner v2.
- **Metrics, per stratum** (explicit, descriptive, ambiguous, pure topic): harmful hard constraint, missed explicit constraint, enforcement correct, topic-token recall, ambiguity flagged, date field correct, p95 planning latency.
- **Hard gate:** 0 harmful hard constraints on the failure bank.
- **Regression screen:**
  - *Binary metrics:* exact McNemar test per stratum, two-sided, α = 0.05.
  - *Topic-token recall:* paired-bootstrap CI on the mean difference; a signal when the upper bound is below 0.
  - *Minimum sample:* a stratum is screened only with ≥ 20 test queries. An exact McNemar test needs at least 6 one-directional disagreements to reach p < 0.05 (p ≈ 0.031; 5 gives p ≈ 0.063). Smaller strata are reported as "insufficient sample, not screened".
- **Multiple comparisons:**
  - Uncorrected, because the screen is a do-no-harm check and correction would reduce its sensitivity to regressions.
  - The report states the number of comparisons. With about 4 strata × 6 metrics, roughly one false signal is expected at α = 0.05 even if nothing changed.
- **Interpretation:** a significant result is an *exploratory signal*. It is a *confirmed regression* only if all three hold:
  1. it is significant on test;
  2. the same direction appears on dev;
  3. the failing queries are inspected and attributed to a specific rule change.

  Confirmed regressions block adoption; exploratory signals are reported and investigated.
- **Limitation:** small strata have low power, so absence of a signal is not evidence of no regression.
- **Dev result (S5, 2026-12-01):** hard gate passed (0 harmful hard constraints on the 69-query failure bank); no regression signal on dev. Figures in D-055. The test split is scored once in S9.

### E3 Restrictive-only vs every-explicit-cue-hard
- **Alternatives:** R (D-005) vs E (every explicit cue hard).
- **Metrics:**
  - nDCG@10 and P@10 on queries where the remembered type is correct;
  - excluded-relevant rate on queries where it is wrong, with every excluded case listed;
  - weighted nDCG@10, weighting the two slices by the share of wrong type memories in the handwritten slice. The bootstrap resamples both queries and that share.
- **Decision rule:** adopt E only if the weighted nDCG@10 gain has a 95 % CI excluding 0; otherwise keep R. The excluded-relevant rate is reported prominently in either case. If fewer than 10 handwritten queries mention a file type, the weight is unreliable and the decision stays open.

### E4 Exclusion risk of hard quoted phrases
- **Slice:** known phrases perturbed by word substitution, reordered words, an omitted word, an inflection change (e.g. "injection" vs "injections"), and punctuation variants; plus handwritten recalled quotes and the former "partial clue match" cases.
- **Metrics:**
  - every excluded relevant file, listed;
  - exclusion rate per perturbation type;
  - Success@1 on exact quotes;
  - phrase precision, which must be 100 %: every returned file contains every phrase after case and punctuation folding.
- **Decision rule:** none automatic. Results go to review; D-007 stands unless changed by a new decision.

### E5 Dense-retrieval input
- **Alternatives:** original normalised query vs planner topic text.
- **Metrics:** nDCG@10 and Recall@50 per stratum.
- **Decision rule:** adopt the alternative with a significant gain (95 % CI of the paired difference excluding 0). If inconclusive, P-001 stays provisional.

### E6 Lexical engine
- **Alternatives:** LanceDB FTS vs SQLite FTS5, with matched tokenization, stemming, stop-word handling and positions.
- **Metrics:**
  - lexical-only nDCG@10, MRR@10, Recall@50;
  - phrase candidate recall;
  - phrase precision after verification, which must be 100 %;
  - query latency p50/p95 at 10k, 50k, 100k and 250k chunks;
  - build and incremental-update cost;
  - index size;
  - consistency obligations.
- **Decision rule:** choose the engine with no significant quality loss (paired CI) that meets P-008. Tie-breaker: fewer cross-store consistency obligations.

**Run (S3b, 2026-12-01; time-boxed under D-047).**
- **Command:** `.venv\Scripts\python eval\run_storage_experiments.py`. The full report is in `eval/data/generated/s3b/report.json` (git-ignored, regenerable).
- **Data:** synthetic corpus plus the frozen gated dev queries (`s3a-m4-v1`, 261 queries). Scale data at 10k, 50k and 100k chunks, seed 7.
- **Run details:** code at commit `b4b14f8`. Intel 64 Family 6 Model 183, 16 logical CPUs, Windows 11. LanceDB 0.37.1, SQLite 3.49.1. Wall clock 63 s.
- **Effort cap (fixed before the run):**
  - 250k chunks dropped;
  - flat (exact) vector search, the product's current configuration, with no ANN index;
  - one matched tokenizer configuration: lower case, folding, stop words kept, positions, English stemming;
  - the test split not scored.
- **E6 results.**
  - **Quality** (lexical only, MaxP over chunks; FTS5 minus LanceDB, paired bootstrap):
    - nDCG@10 -0.008 [-0.016, +0.001];
    - MRR@10 -0.026 [-0.061, +0.009];
    - Recall@50 +0.002 [-0.0001, +0.004].
    - No significant difference on any metric. The LanceDB point estimates are slightly higher on nDCG@10 and MRR@10.
  - **Phrases:** of 260 planted phrases, both engines reached every chunk that contains one (candidate recall 1.0), with no non-matching candidates; precision after verification is 100 %.
  - **Latency** (query p95 / phrase p95, ms):

    | Chunks | LanceDB FTS | SQLite FTS5 |
    |---|---|---|
    | 10k | 5.2 / 3.7 | 8.9 / 0.6 |
    | 50k | 3.5 / 3.9 | 39.5 / 2.7 |
    | 100k | 5.7 / 6.3 | 81.5 / 4.3 |

    Both are far inside P-008.
  - **Cost at 100k:**
    - build: LanceDB 0.7 s, FTS5 0.9 s;
    - index size: LanceDB 12.9 MB, FTS5 8.8 MB;
    - one-document update: LanceDB 9 ms write plus a 0.86 s re-index, which can be deferred because unindexed rows are still searched; FTS5 3 ms, transactional.
  - **Consistency obligations:**
    - LanceDB FTS shares the vector store's rows: one derived store, one write, and one content-hash check (D-017) covers both channels.
    - FTS5 would put chunk text in a second derived store with its own stale-content handling.
- **E6 decision** (D-048): both engines meet the rule (no significant quality loss, within P-008). The tie-breaker, fewer cross-store obligations, selects **LanceDB FTS**.
  - **Uncertainty:** the CIs are on a synthetic corpus with high query-document overlap. The engines' stemmers differ slightly (Snowball English vs Porter).

### E7 Metadata execution strategy
- **Alternatives:**
  - copied columns with LanceDB prefilter;
  - SQLite id set passed as a `document_id IN (...)` prefilter;
  - retrieve-then-check in SQLite (soft and strict-preferred only);
  - the P-007 hybrid.
- **Conditions:** 10k / 50k / 100k / 250k chunks; filter selectivity 50 %, 10 %, 1 % and 0.1 %; id sets of 10–10,000; a rename and move workload.
- **Metrics:**
  - hard-constraint satisfaction, which must be 100 %;
  - recall against an exact filtered ground truth;
  - latency p50/p95;
  - write cost per rename or move;
  - storage.
- **Decision rule:** the simplest alternative with 100 % hard-constraint satisfaction that meets P-008.

- **E7 results.**
  - **Hard-constraint satisfaction:** 100 % for copied-column prefilters, id-set prefilters and the hybrid, at every scale and selectivity.
  - **Recall** against an exact filtered ground truth:
    - id-set prefilter: 1.000 everywhere;
    - retrieve-then-check with 4x over-fetch: 1.0 at 50 % selectivity, about 0.35-0.40 at 10 %, and <= 0.05 at 1 % and 0.1 %.
  - **Latency** (vector p95 at 100k chunks, 5,000 documents, ms):
    - copied columns 82-115;
    - id set 84-157, slowest with 2,501 ids;
    - hybrid (type copied plus a folder id set) 93;
    - at 50k chunks, every strategy is <= 80.
    - Flat vector search dominates the cost.
  - **Write cost:**
    - a rename that changes the type updates one document's chunk rows in 20-25 ms;
    - a move needs no LanceDB write, because folders are not copied;
    - the copied columns take 3.1 MB per 100k chunks.
- **E7 decision** (D-049): keep **P-007**, the documented default, under the rule "simplest alternative with 100 % hard satisfaction that meets P-008".
  - Retrieve-then-check is rejected for every constraint class, because its recall collapses at low selectivity.
  - An id set for every filter would avoid copied-column sync, but sets above 2,501 ids and 250k chunks are unmeasured within the cap. That uncertainty is recorded rather than extended.

### E8 Synchronisation under injected failures
Failures injected at each write step of the scan, processing, rename, delete and `stale_content` (D-017) flows.
- **Gates:**
  - 0 unrecovered inconsistencies after reconciliation;
  - 0 results violating a hard constraint because of a stale copy;
  - 0 stale chunks returned in normal search.

**Result (S4 M3a, 2026-12-01):** all gates pass on the implemented flows (`tests/integration/test_e8_failures.py`, 11 scenarios). The scenarios use the real scan, processing, reconciliation and LanceDB, with failures injected before and after LanceDB writes, at retirement, at the SQLite commit, during rename re-embedding, during metadata updates and vector deletes, and with a file edited during extraction. Each scenario checks three things:
- in the failure window, every admitted chunk is live, current and contained in the file's present text;
- stale type and date copies never satisfy hard constraints;
- after a normal cycle, `find_inconsistencies` is empty and current content is found.

Four deliberately broken variants are each detected by at least one scenario:
- no version check;
- no hard-condition check;
- no stale-content check;
- no leftover retirement.

The rebuild flow (D-050) is tested when it is implemented.

### E9 Clarification rate and necessity
- **Gold:** annotators mark a query *materially ambiguous* when its plausible readings yield different relevant top-10 sets.
- **Reported separately:**
  - ask rate per stratum;
  - necessary-ask rate;
  - unnecessary-ask rate;
  - missed-clarification rate;
  - added latency of the internal comparison.
- **Review trigger, not a failure:** ask rate above 15 % on handwritten queries. Context: copies and atomic saves get new creation times (to be confirmed by the D-028 fixtures), which may make created/modified divergence frequent.

### E10 Alternative-group margin and cap
- **Group precision:** share of shown alternatives judged relevant (grade ≥ 1).
- **Floor (method decided, D-037; the value is an output of this experiment):**
  - The precision of primary-group results at ranks 6–10 on dev queries with a strict-preferred constraint. An alternative competes with the lower half of the first screen.
  - Computed and frozen before tuning, reported with a bootstrap 95 % CI.
  - Valid only with ≥ 30 such dev queries (including wrong-memory cases) and ≥ 150 judged items at ranks 6–10.
  - Stability criterion: CI half-width ≤ 0.10 (D-037).
  - If the sample is insufficient or the floor unstable, E10 reports "insufficient", no threshold is forced, and the provisional δ = 0.10 and N = 2 remain in use.
- **Tuning on dev only:**
  - Grid: margin δ ∈ {0.05, 0.10, 0.20, 0.30} of the normalised fused-score range × cap N ∈ {1, 2, 3}.
  - Maximise Recall@10 including the group, subject to group precision ≥ floor.
  - Ties go to smaller N, then larger δ.
  - Scored once on test.

### E11 Filename-vector channel
- **Alternatives:** with vs without the filename (title) vector channel.
- **Metrics:** MRR@10, Success@1.
- **Decision rule:** keep only with a significant gain.

### E12 Format extraction quality
Gated per format.
- **Gates:**
  - ≥ 95 % token-level text recall against reference text on representative fixtures;
  - 100 % graceful failure: no crash, status recorded, file still listed as metadata-only.
- **Reference text:** paired legacy/modern fixtures (D-037).
- **Fixture coverage:** tables, headers and footers, speaker notes (presentations), non-ASCII text, multiple sections, embedded objects, password-protected, truncated, corrupt and zero-byte files.
- **Also recorded:** throughput, dependencies, licence, security notes and maintenance assessment.

**Status (2026-12-02): partial; the real-file run is open.**
- **Done (D-058):** every content-indexed format passed both gates on generated fixtures: the expected text was extracted exactly, and every damaged, encrypted, empty or binary fixture failed gracefully. The reference text there is the text the fixture generator wrote, not the D-037 method; generated fixtures do not satisfy this experiment.
- **Open:** the run on representative real files.
  - **Stage and owner:** S9 (evaluation runs). The owner chooses the files; the run is local, and only aggregate results are recorded (D-043).
  - **Criterion:** the gates above, unchanged: ≥ 95 % token-level recall against reference text, and 100 % graceful failure.
  - **Choices to settle with the owner before the run** (this entry does not define them):
    1. the reference text for formats that have no legacy/modern pair: D-037 defines the reference only for legacy formats (the modern file's text, read by python-docx/python-pptx);
    2. what counts as representative: which files, and how many per format;
    3. whether recall is required per file or aggregated per format;
    4. the token definition for token-level recall.
  - Legacy `.doc`/`.ppt` stay deferred (D-058); their pairs (D-037) are needed only if legacy support is taken up.

### E13 Performance at scale
- **Conditions:** 10k / 50k / 100k / 250k chunks, then the real indexed corpus.
- **Metrics:** per-stage latency p50/p95, resident memory, index size, scan time.
- **Decision rule:** confirm or revise P-008. Budgets stay provisional until comparable baseline and corpus measurements exist.

### E14 Metadata adjustment parameters
Caps for the soft-constraint adjustment (P-003). The adjustment changes result order, which is binding behaviour (QUERY_ARCHITECTURE §15.3). Method and decision rule: D-033. Values stay provisional until E14 completes.


### E15 Local-LLM query interpretation
Status: planned · Related: D-024, D-040, D-041, E1, E2, E9

**Question.** Does a local LLM interpret file-search queries better than the deterministic planner, by enough to justify its cost, for a post-V1 decision (D-040)?

**Arms** (retrieval identical for all; only the plan differs):

| Arm | Description |
|---|---|
| B0 | No planner: normalised query, topic-only retrieval |
| D1 | Current production planner |
| D2 | Planner v2 (S5): the deterministic candidate |
| L1 | LLM full planner: plan fields under JSON-schema-constrained decoding; every constraint must cite a query span; the output passes the same validator and D-004 enforcement gate as D2 |
| L1-raw | L1 without the gate (ablation: what the gate prevents) |
| H1 | Hybrid: D2 runs; the model answers closed enum questions only about D2's ambiguity records, and can never create a constraint without a D2 span |
| O | Gold plan (oracle upper bound) |

**Model and constraints.**
- `qwen3.5:4b` (installed; Ollama 0.40.16; pinned by digest; Q4_K_M).
- Second variant `qwen3.5:0.8b`, download approved for local experimentation only (D-041); downloaded at E15a.
- Settings: temperature 0, fixed seed, thinking disabled, context 4096, endpoint `127.0.0.1`, versioned prompts.
- Few-shot examples come from dev only, after a near-duplicate check against test.
- Local only.
- Invalid output, timeouts and empty output fall back to D2's plan and are counted.
- Each run records the model hash, prompt version and decoding settings.
- Runs on the GPU and CPU-only (GPU disabled).

**Strata.** As listed under "Datasets", plus the failure bank (regression gate) and out-of-scope probes (harm only).

**Metrics.**
- *Plan level:* harmful hard-constraint rate; unsupported-constraint rate (no query span); missed explicit constraints; enforcement accuracy; topic-token recall; ambiguity-flag recall and precision; date-field accuracy; schema-valid rate.
- *Retrieval level (primary):* nDCG@10, Recall@10 and @50, Success@1 and MRR per stratum; excluded-relevant rate; harmful-change rate and beneficial-change rate against D2 (target crosses the top-10 boundary).
- *Clarification:* ask rate; necessary and unnecessary asks.
- *Cost:* planning latency p50/p95, warm and cold (including model load), GPU and CPU-only; peak RAM and VRAM; model disk size; H1 invocation rate; fallback and timeout rate; determinism (share of identical plans over 5 repeats).
- *Real-world weighting:* stratum results weighted by stratum prevalence in the handwritten slice (E1), giving a prevalence-weighted overall gain with a CI.

**Bias and leakage controls.**
- Test frozen (hash) before any rule or prompt work; dev-only tuning; test scored once per arm.
- Equal, pre-fixed dev iteration budgets for D2 rules and LLM prompts.
- Generators are neither a planner under test nor of its model family (D-025, clarified).
- Results must hold on the handwritten slice; query–target word overlap is reported.
- Gold plans are written from the labelling guide without seeing any system output (O-019 covers who annotates).
- Relevance pooling covers every arm.
- H-001 queries are dev and failure bank only.

**Phases.**
- **E15a (dev only, after S3a; alongside S3b–S5):**
  - D1 vs L1 at plan level (D2 added as it matures);
  - the E1 cue-frequency audit;
  - GPU and CPU-only resource profile;
  - the variance of per-query differences, used to re-estimate E15b's resolution.

  Outputs: latency and RAM budget proposals for O-017, and a go/no-go for the LLM arms in E15b. If paraphrase and ambiguous queries are rare (E1) and L1 shows no plan-level gain on dev contrast pairs, the LLM arms are dropped from E15b and the result is recorded.
- **E15b (test, in S9, after S6):** all arms at retrieval level. This is the decision run.

**Decision rule (provisional; O-018 approves the thresholds before E15b).**

Each comparison is classified with its 95 % CI against a threshold τ:
- **above** if the CI's lower bound exceeds τ;
- **below** if its upper bound is below τ;
- **inconclusive** otherwise.

| Outcome | Requires |
|---|---|
| Ruled out for the post-V1 decision | No LLM arm *above* τ on retrieval in the ambiguous, descriptive or paraphrase strata; or its harmful-change rate higher than D2's; or cost outside the approved budgets |
| Optional / conditional candidate (H1, off by default) | *Above* τ on at least one of those strata; harmful-change rate not higher than D2's; H1 invocation rate ≤ 15 % of handwritten queries; within the approved budgets; determinism ≥ 99 % |
| Default candidate | Prevalence-weighted overall gain *above* τ; harmful-change rate not higher than D2's; CPU-only latency within budget; determinism ≥ 99 %. Adoption would still need a decision reversing CODING_RULES §7 |
| Inconclusive | No adoption; the result and the missing resolution are recorded. An inconclusive result is never reported as evidence of equivalence (D-042). |

**Sensitivity.** Every outcome is reported at τ ∈ {0, 0.005, 0.01, 0.02, 0.03} nDCG@10, showing where the decision changes.

Resolution is the 95 % CI half-width ≈ 1.96 · SD / √n. SD is the per-query SD of the nDCG@10 difference, an assumption until E15a measures it:

| n (test queries) | SD = 0.15 | SD = 0.25 | SD = 0.35 |
|---|---|---|---|
| 80 (base allocation: 25 + 30 + 25; chosen, D-042) | 0.033 | 0.055 | 0.077 |
| 150 (3 × 50; extended option, not chosen) | 0.024 | 0.040 | 0.056 |
| 230 (whole test) | 0.019 | 0.032 | 0.045 |

So with any feasible test size, a threshold of 0.01 is below the experiment's resolution: a small true gain will read as *inconclusive*, not *below*. The proposed 0.01 "negligible" bound can therefore only rule an LLM out through harm or cost, not by showing the gain is small.

**Budgets.** Latency and RAM budgets are proposed after E15a from measured GPU and CPU-only results, alongside E13 search latency (O-017). No example budget is a requirement.

---

## Historical results

### H-001 60-query planner benchmark (October 2026)
Status: verified · Verified 2026-11-30 by recomputation from stored results at commit `2e45aff`.

- **Data:** `scratch/held_out_benchmark_dataset.json` (sha256 prefix `e590fe449f30fd30`). Results: `scratch/held_out_benchmark_results.json` (sha256 prefix `1c9da73beb910535`). Runner: `scratch/run_held_out_benchmark.py`.
- **Planners:** A = production `QueryPlanner`, B = `ExperimentalQueryPlanner`, C = `qwen3.5:4b` through Ollama with `GroundingValidator`.

| Planner | Plans scored correct | Wilson 95 % CI | Flagged harmful |
|---|---|---|---|
| A | 41 / 60 | 55.8–78.7 % | 6 |
| B | 47 / 60 | 66.4–86.9 % | 6 |
| C | 45 / 60 | 62.8–84.2 % | 1 |

**Paired comparisons (exact McNemar test, two-sided):**

| Pair | Queries only the first got right | Queries only the second got right | p |
|---|---|---|---|
| B vs C | 8 | 6 | 0.791 |
| A vs B | 0 | 6 | 0.031 |
| A vs C | 7 | 11 | 0.481 |

C needed grounding corrections on 28 of 60 queries. Stored LLM latency: median 6,303.7 ms, maximum 7,787.8 ms. Latency was measured once; its conditions are not independently verifiable now.

**Limitations (verified by reading the scorer and per-query records):**
- Topical text is checked only for being null and for seven fixed phrases, so corrupted topics are scored correct (e.g. H29 `slides abou em design`, H57 `Wo emplates`).
- "Harmful" counts strict-preferred predicates, which under the documented design do not filter.
- Enforcement level is not compared when the field matches.
- Labels are inconsistent (H13 vs H15; H11).
- Ten of the 60 queries are adversarial by construction.

**Use:** the accuracy figures are not a basis for decisions. The only statistically supported difference is B over A.

### H-002 Current-planner defect reproductions
Status: verified · Verified 2026-11-30 by running `QueryPlanner` (deterministic) at commit `2e45aff`, reference time 2026-11-30 12:00.

| Query | Observed plan | Defect |
|---|---|---|
| presentation slides about system design | topic `slides abou em design`; `.pptx` strict-preferred | Text corrupted by substring deletion with stale offsets |
| PDF about Word document templates | topic `Wo emplates`; `.pdf` and `.docx` both strict-preferred | Same; conflicting type predicates |
| I'm looking for my friend's notes on calculus | quoted phrase `m looking for my friend`; topic `I s calculus` | Apostrophes treated as quotes |
| word embeddings tutorial | `.docx` strict-preferred; topic `embeddings tutorial` | Topic word read as a file type |
| text classification survey | `.txt` strict-preferred; topic `classification survey` | Same |
| latest research on transformers | mode `recent` | Recency read from a topical modifier |
| notes on A/B testing | path probe `A/B`; topic `testing` | Slash read as a path |
| files created last month | no predicate; topic `created last month` | "last month" and `created` unsupported |
| IT policy for remote work | topic `policy remote work` | Over-stripping of short words |

These cases seed the E2 failure bank.

### H-003 Safety and file-time observations confirmed by tests
Status: verified · 2026-11-30, by committed tests run under pytest.

| Former unverified observation | Now verified by |
|---|---|
| Unreadable subdirectory led to deletion of records for existing files (fixed in S1) | `tests/integration/test_scan_safety.py` (failed before the fix) |
| Failed table open recreated the table; failed search returned `[]` (fixed in S1) | `tests/integration/test_lancedb_safety.py` |
| A copy sorting before the original took its identity (fixed in S2) | `tests/integration/test_scan_lifecycle.py::test_copy_never_takes_the_originals_identity` |
| One unreadable file blocked all genuine deletions (fixed in S2) | `test_scan_lifecycle.py::test_unreadable_file_protects_only_itself` |
| NTFS creation time: new on copy and atomic save; preserved on rename, same-volume move and delete-then-recreate (tunnelling) | `tests/unit/test_windows_creation_time.py` (Python 3.12.10, NTFS) |

### Unverified observations (not evidence)
Observed during the 2026-11-11 to 2026-11-30 review with temporary scripts outside the repository. They define regression tests and experiments, but their numbers are **not** recorded as evidence. Each is re-measured under the project harness at the stage shown.

| Observation (qualitative) | Re-measured in |
|---|---|
| A copy whose name sorts before the original takes over the original's id, status and vectors; the original is re-inserted as pending | S2 regression test |
| A rescan with an unreadable subdirectory completes "clean" and deletes records and vectors of files still on disk | S1 regression test |
| One unreadable file marks the scan failed and blocks all genuine deletions | S2 regression test |
| One failed LanceDB table open during a write causes the table to be recreated with only the written document | S1 regression test |
| A search during a table-open failure returns an empty list, indistinguishable from no matches | S1/S4 contract test |
| Vector `where()` without a `prefilter` argument behaved as prefilter in LanceDB 0.37.1; `prefilter=False` lost matching rows | S4 contract test (D-028) |
| On NTFS, copies (`shutil.copy2`, `cmd copy`, PowerShell `Copy-Item`) and atomic saves got a new creation time; rename and same-volume move preserved it; delete-and-recreate within seconds preserved it (tunnelling) | S2 fixture tests (D-028) |
| The existing per-document LanceDB write pattern grew storage far beyond the data size until versions were cleaned up | S4 / E13 |
| Planner, embedding, vector, full-text and LLM latency figures in the roadmap | E13 |
| The owner's profile folders hold roughly 1.4k supported documents; Documents holds about 65k files of all types | E13 (real corpus) |

---

## Open questions

None open as of 2026-11-30. Former questions and where each was resolved:

| ID | Question | Resolved by |
|---|---|---|
| O-001 | E12 reference-text method | D-037 |
| O-002 | Licence and redistribution intent | D-034 (permissive-only runtime dependencies) |
| O-003 | E10 precision floor and stability criterion | D-037 (method; the value is an E10 output) |
| O-004 | Final performance budgets | D-037 (E13; P-008 provisional) |
| O-005 | `name:` operator | D-036 |
| O-006 | `-term` | D-037 (out of V1) |
| O-007 | Lexical engine | D-037 (E6; P-002 provisional) |
| O-008 | Metadata execution strategy | D-037 (E7; P-007 provisional) |
| O-009 | Dense-retrieval input | D-037 (E5; P-001 provisional) |
| O-010 | Filename-vector channel | D-037 (E11) |
| O-011 | Operator names vs Advanced Query Syntax | D-035 |
| O-012 | Content-indexed formats | D-037 (S7a deliverable) |
| O-013 | Metadata-adjustment values and E14 method | D-033 |
| O-014 | Branch name | D-026 |
| O-015 | Placement of results failing a strict-preferred constraint | D-031 |

**Owner approvals (2026-11-30); O-017 and O-018 remain open:**

| ID | Question | Needed before |
|---|---|---|
| O-016 | ~~Approve downloading `qwen3.5:0.8b`~~. **Resolved 2026-11-30 (D-041):** approved for local experimentation only. | — |
| O-017 | Latency and RAM budgets for an LLM planner, proposed from E15a's measured GPU and CPU-only results | E15b |
| O-018 | E15 decision thresholds, including τ (sensitivity reported at 0–0.03) | E15b |
| O-019 | ~~S3a dataset size and annotation responsibility~~. **Resolved 2026-11-30 (D-042):** base allocation; implementer drafts, owner reviews ≥ 20 %. | — |

New questions are added here only when they genuinely block implementation or need information only the owner can provide (CODING_RULES §3).
