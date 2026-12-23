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
| D-002 | Documentation hierarchy | decided; amended by D-070 | 2026-12-03 |
| D-003 | V1 goal and stage sequence | decided; amended by D-059 (goal is now the assistant; S8–S10 superseded by ROADMAP.md) | 2026-12-03 |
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
| D-018 | Metadata rows for every file; content states | decided; note by D-066 (OCR text, image vectors) | 2026-12-03 |
| D-019 | File-format audit and legacy Office extraction | decided | 2026-11-30 |
| D-020 | Copies are distinct; safe failure | decided | 2026-11-28 |
| D-021 | V1 interface | decided; amended by D-068 (conversational REPL) | 2026-12-03 |
| D-022 | Data location | decided | 2026-11-30 |
| D-023 | Packaging out of scope | decided; note by D-068 (standalone executable a later goal) | 2026-12-03 |
| D-024 | Deterministic planner first; no LLM selected | decided; amended by D-060, D-062 | 2026-12-03 |
| D-025 | Evaluation query generation and privacy | decided | 2026-11-30 |
| D-026 | Git workflow | decided | 2026-11-30 |
| D-027 | Dependencies: no `dateparser`; `pytest` dev-only | decided | 2026-11-30 |
| D-028 | Known fixes in this sprint | decided | 2026-11-30 |
| D-029 | Confirmed behaviour details (Word family, month, trailing week, folders, metadata-only order) | decided | 2026-11-30 |
| D-030 | Coding rules adopted (adapted from VERITAS) | decided; reference copy removed by D-086 | 2026-12-04 |
| D-031 | Placement of results failing a strict-preferred constraint (closes O-015) | decided | 2026-11-30 |
| D-032 | Default order of metadata-only queries without a date constraint | decided | 2026-11-30 |
| D-033 | Provisional metadata-adjustment values and E14 method (closes O-013) | decided | 2026-11-30 |
| D-034 | Runtime dependency licence policy (closes O-002) | decided | 2026-11-30 |
| D-035 | Operator names and Advanced Query Syntax (closes O-011) | decided | 2026-11-30 |
| D-036 | `name:` operator gate (closes O-005) | decided | 2026-11-30 |
| D-037 | Closure of the remaining open questions | decided | 2026-11-30 |
| D-038 | Dependency lock reproduces the tested environment | decided | 2026-11-30 |
| D-039 | S2 lifecycle implementation choices | decided | 2026-11-30 |
| D-040 | Local-LLM query interpretation: evaluated by E15, post-V1 only | superseded by D-060 and D-069 | 2026-12-03 |
| D-041 | Model weights under the licence policy; model downloads need approval | decided; amended by D-065 (model catalog, user consent) | 2026-12-03 |
| D-042 | E15 dataset size and gold-plan annotation | decided | 2026-11-30 |
| D-043 | Local-file testing and exclusion verification | decided | 2026-11-30 |
| D-044 | S3a working decisions (generation pack, handwritten queries, local-file scope, pushing) | decided | 2026-11-30 |
| D-045 | S3a milestone 4 data handling (validation, duplicates, reassignment, gold drafting) | decided | 2026-11-30 |
| D-046 | Gold review outcome and freeze (`s3a-m4-v1`, split hash `225c7e70…`) | decided | 2026-12-01 |
| D-047 | Scope rule for out-of-scope capabilities; evaluation is time-boxed | decided | 2026-12-01 |
| D-048 | Lexical engine: LanceDB full-text search (E6; P-002 confirmed) | decided | 2026-12-01 |
| D-049 | Metadata execution: copied type/size/dates, folders as SQLite id sets (E7; P-007 confirmed) | decided | 2026-12-01 |
| D-050 | Index updates: in-place reprocessing; separate-index rebuild only for model or schema changes | decided | 2026-12-01 |
| D-051 | File-type expansion order and extraction safety | decided; amended by D-058 (deferral list, default exclusions) and D-066 (OCR planned) | 2026-12-03 |
| D-052 | Live row versions: SQLite records which LanceDB version is valid | decided | 2026-12-01 |
| D-053 | Chunk-level embedding reuse | decided | 2026-12-01 |
| D-054 | A resource limit never replaces an unchanged file's valid content | decided | 2026-12-01 |
| D-055 | Planner v2 (S5): schema, working decisions and the E2 dev run | decided | 2026-12-01 |
| D-056 | Search execution (S6): implementation, working decisions and acceptance | decided | 2026-12-02 |
| D-057 | Offline model loading; the model download is an explicit setup step | decided; amended by D-065 (download through the model manager) | 2026-12-03 |
| D-058 | S7b format expansion: spreadsheets, OpenDocument, EPUB, Office variants; lock-file exclusion | decided at the owner's request; working decisions open to the owner's review; dependencies approved 2026-12-02 (odfpy not); vocabulary freeze amended by D-066 (image and age words, M3) | 2026-12-03 |
| D-059 | Product direction: local-first AI file-management assistant; one development cycle M0–M10 | decided; amended by D-088 (one complete project) | 2026-12-04 |
| D-060 | Local LLM: role, boundaries, application-level adaptation (no fine-tuning) | decided | 2026-12-03 |
| D-061 | Request routing: three paths, one structured request | decided | 2026-12-03 |
| D-062 | Retrieval stays deterministic; conversational refinement produces visible search text | decided | 2026-12-03 |
| D-063 | File-management task system and safety rules | decided; working defaults open to review; amended by D-071 (Recycle Bin and journal), D-079 (workflows) | 2026-12-04 |
| D-064 | Result-set handles and session state | decided; amended by D-085 (30-day retention) | 2026-12-04 |
| D-065 | Model management | decided; runtime by D-072, model by D-073, download trust by D-076 | 2026-12-03 |
| D-066 | Visual search and OCR in this cycle, as distinct capabilities | decided; amended by D-080, D-081, D-088; model and engine open (E20, E21) | 2026-12-04 |
| D-067 | Resources: CPU-first, priority rule, hardware profiles | decided; 8 GB policy by D-074 | 2026-12-03 |
| D-068 | Interface: conversational REPL; installation | decided; libraries by D-075; requirements by D-077 | 2026-12-03 |
| D-069 | Evaluation for the cycle; E15 superseded by E18 | decided | 2026-12-03 |
| D-070 | Documentation structure and repository hygiene | decided at the owner's request; open to review; amended by D-086 | 2026-12-04 |
| D-071 | File operations, Recycle Bin safety and the operation journal (closes O-024) | decided; amended by D-085, D-087 | 2026-12-04 |
| D-072 | LLM runtime: `llama-server` child process managed by Syami (closes O-020) | decided | 2026-12-03 |
| D-073 | Conversational model policy: `qwen3.5:4b` default; 0.8b rejected; 2b to benchmark (O-021 in part) | decided; amended by D-078 (2b rejected) | 2026-12-04 |
| D-074 | Hardware policy: core works without the LLM; LLM optional and off by default on 8 GB (closes O-022 policy) | decided | 2026-12-03 |
| D-075 | Interface dependencies: Rich and prompt_toolkit (closes O-023) | decided | 2026-12-03 |
| D-076 | Download certificate trust: `certifi` | decided | 2026-12-03 |
| D-077 | Product requirements from the M1 CLI check: result actions, clarification, rendering, conversational quality | decided; open-file policy by D-083 | 2026-12-04 |
| D-078 | Conversational model tier: `qwen3.5:2b` rejected (closes O-021) | decided | 2026-12-04 |
| D-079 | File-operation scope and workflow patterns (O-025 except two details) | decided (direction) | 2026-12-04 |
| D-080 | Visual search: part of the project; model chosen by benchmark (O-026 policy) | decided; model open (E20) | 2026-12-04 |
| D-081 | OCR and PDF rendering: controlled spike before integration (O-027 policy) | decided; engine and renderer open (E21) | 2026-12-04 |
| D-082 | Initial acceptance targets (O-028 in part) | decided; other proposed thresholds open | 2026-12-04 |
| D-083 | Opening files from results: normal, risky and blocked (closes O-029) | decided | 2026-12-04 |
| D-084 | Background work and session lifecycle (closes O-030) | decided | 2026-12-04 |
| D-085 | Undo retention and recoverability (closes O-031) | decided | 2026-12-04 |
| D-086 | VERITAS reference copy removed (closes O-032) | decided | 2026-12-04 |
| D-087 | Recycle Bin overflow: refuse (closes O-033) | decided | 2026-12-04 |
| D-088 | Project scope and architecture direction (M1 owner review) | decided | 2026-12-04 |
| D-089 | M2 scope: the production conversational assistant (LLM moved into M2; gate; model source; mascot; language) | decided | 2026-12-04 |
| D-090 | M2 chunks 1–3: retrieval baseline, deterministic REPL, session coordinator, services | decided; checkpoint review done (defaults kept; two corrections) | 2026-12-04 |
| D-091 | M2 chunk 4: model manager, local import with SHA-256 verification, provenance | decided; download source settled by D-092 | 2026-12-04 |
| D-092 | Model downloads: local import only for now (closes O-034) | decided | 2026-12-04 |
| D-093 | M2 chunk 5: the mascot companion (compact strip, sprite sheet, events, sleep and wake) | decided for implementation; presentation superseded by D-094 | 2026-12-04 |
| D-094 | Workspaces, onboarding, exclusion tiers, safe traversal, mascot redesign | decided (owner approved 2026-12-04, with refinements) | 2026-12-04 |
| D-095 | M2 (9): the `llama-server` runtime adapter | built; working decisions open to owner review | 2026-12-05 |
| D-096 | M2 (10): the interpreter (natural language → validated requests) | built; LLM gate still to run | 2026-12-05 |
| D-097 | The mascot redesign: a filled-colour voxel dragon (Sixel, half blocks, text) | built; owner visual review pending | 2026-12-05 |
| D-098 | M3 + M4: result handles and actions; the task engine (preview, approval, journal, recovery, undo) | built; working decisions open to owner review; the recycle margin is provisional (P-013) | 2026-12-05 |
| D-099 | Opening files: risky and blocked files (D-083) | decided (owner review 2026-12-05) | 2026-12-05 |
| P-001 | Dense input = planner topic text | decided (E5, D-125) | 2026-12-15 |
| P-002 | Lexical engine = LanceDB full-text search | decided (D-048) | 2026-12-01 |
| P-003 | Metadata adjustment (normalisation, caps, weights) | provisional | 2026-11-30 |
| P-004 | RRF k = 60, equal channel weights | provisional | 2026-11-30 |
| P-005 | Candidate budgets | provisional | 2026-11-30 |
| P-006 | Embedding model `all-MiniLM-L6-v2` | provisional | 2026-11-30 |
| P-007 | Metadata execution: copy type/size/dates; folders via SQLite | decided (D-049) | 2026-12-01 |
| P-008 | Performance budgets | provisional | 2026-11-30 |
| P-009 | Alternative-group margin δ = 0.10, cap N = 2 | provisional | 2026-11-30 |
| P-010 | Processing lease and retry policy | provisional | 2026-11-30 |
| P-011 | LanceDB snapshot retention floor: 1 second (updated from 1 hour) | verified | 2026-12-21 |
| P-012 | Extraction safety limits and per-file time limit | provisional | 2026-12-02 |
| E1–E14 | Pre-registered experiments (status per experiment below) | accounted for in M9 (D-125): run, partial, blocked or deferred, each with its reason | 2026-12-15 |
| E15 | Local-LLM query interpretation | superseded by E18 (D-069) | 2026-12-03 |
| E16–E22 | Experiments for the current cycle | accounted for in M9 (D-125) | 2026-12-15 |
| H-001 | 60-query planner benchmark (Oct 2026) | verified | 2026-11-30 |
| H-002 | Current-planner defect reproductions | verified | 2026-11-30 |
| H-003 | Safety and file-time observations confirmed by tests | verified | 2026-11-30 |
| O-001 – O-015 | Former open questions, all resolved (see "Open questions") | resolved | 2026-11-30 |
| O-016, O-019 | Model download; S3a dataset and annotation | resolved (D-041, D-042) | 2026-11-30 |
| O-017, O-018 | E15 budgets and thresholds (after the E15a pilot) | superseded (D-069) | 2026-12-03 |
| O-034 | Download source for `qwen3.5:4b` | resolved (D-092: local import only for now) | 2026-12-04 |
| O-020 – O-033 | Questions for the current cycle (see "Open questions"): resolved O-020, O-022–O-024 (2026-12-03) and O-021, O-029–O-033 (2026-12-04, D-078, D-083–D-087); resolved in part O-025–O-028 (D-079–D-082) | partly resolved | 2026-12-04 |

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
Status: decided · 2026-11-30 · **amended 2026-12-03 by D-070**, which gives the current hierarchy; the text below is the original. The supporting and historical documents it names moved to `docs/archive/` (link paths updated).

1. [PRINCIPLES.md](PRINCIPLES.md): governing principles.
2. [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md): behaviour contracts (binding).
3. [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md): stages, tasks, acceptance criteria (binding); [CODING_RULES.md](CODING_RULES.md): how work is done (binding; added by D-030).
4. results.md: evidence and decision records (authoritative for decisions).
5. Supporting, non-binding research: [SYAMI_ENGINEERING_ROADMAP.md](archive/SYAMI_ENGINEERING_ROADMAP.md) (with status header and errata), [QUERY_PREPARATION_REPORT.md](archive/QUERY_PREPARATION_REPORT.md) (renamed from `Syami — Query Understanding & Preparation Architecture.md`).

Historical: [QUERY_PLANNER_EVALUATION_HANDOFF.md](archive/QUERY_PLANNER_EVALUATION_HANDOFF.md). Binding documents win over supporting ones. Changing a binding statement requires an entry here. Historical errata are added, not rewritten.

### D-003 V1 goal and stage sequence
Status: decided · 2026-11-30 · **amended 2026-12-03 by D-059:** the project goal is now a local-first AI file-management assistant; S0–S7b stand as completed, S8–S10 are superseded by ROADMAP.md. The text below is the original.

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
Status: decided · 2026-11-30 · **note 2026-12-03 (D-066):** the states below are unchanged. Text recognised by OCR is content (`content_indexed`, marked as OCR); image embeddings for visual search are tracked separately and do not change these states.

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
Status: decided · 2026-11-30 · **amended 2026-12-03 by D-068:** the interactive session is a conversational REPL; one-shot `--json` and "no local server" for search stand.

An interactive CLI session plus one-shot `--json` mode. No local server in V1.

### D-022 Data location
Status: decided · 2026-11-30

`%LOCALAPPDATA%\Syami`, overridable (for tests and portable use). The existing repository `data/` directory is treated as disposable test data: the index is rebuilt rather than migrated. `data/` is not deleted or overwritten without explicit confirmation.

### D-023 Packaging out of scope
Status: decided · 2026-11-30 · **note 2026-12-03 (D-068):** still no installer in this cycle; a standalone Windows executable is a later packaging goal.

No installer in V1. In scope: `uv`-based setup, a no-network test, and privacy-conscious logging.

### D-024 Deterministic planner first; no LLM selected
Status: decided · 2026-11-30 · **amended 2026-12-03 by D-060 and D-062:** the deterministic planner stays the only search planner; a local LLM is now part of the product as the conversational layer, not as a planner. "No model is selected" stands until E17 (O-020, O-021). "No orchestration framework" stands.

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

The VERITAS file at the repository root is the owner's reference copy. It is not part of Syami's documentation. *Amended 2026-12-04 (D-086): the reference copy was removed after the retained principles were verified in CODING_RULES.md.*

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
Status: **superseded 2026-12-03** by D-060 (the LLM's role) and D-069 (E15 replaced by E18) · decided 2026-11-30 · Related: D-024, E15, QUERY_ARCHITECTURE §20. The text below is the original. The CODING_RULES §7 conflict it notes is now O-020.

D-024 ("a local LLM is considered only if measured results show the deterministic approach is insufficient") had no measurement behind it. E15 is that measurement.

- E15a, a dev-only pilot after S3a, sizes the possible benefit and measures resource cost.
- E15b, in S9 after S6, measures downstream retrieval on the frozen test split.
- **A positive E15 result informs a post-V1 decision only. It does not add an LLM to V1**; the V1 exclusion in QUERY_ARCHITECTURE §20 stays intact.
- E15's thresholds and budgets are provisional until approved (O-017, O-018).
- An LLM runtime would conflict with CODING_RULES §7 (no daemons or local servers); that conflict is resolved only if a post-V1 decision adopts one.

### D-041 Model weights under the licence policy; model downloads need approval
Status: decided · 2026-11-30 · Related: D-034, CODING_RULES §6 · **amended 2026-12-03 by D-065:** for the product, a model enters Syami's catalog only with the owner's approval and a verified licence, and each user consents before it downloads. The development approval below (`qwen3.5:0.8b`, experimentation only) stands.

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
Status: decided · 2026-12-01 · Owner · Related: D-019, D-034, E12 · **amended 2026-12-03 by D-066:** OCR is no longer deferred out of the project; it is planned for M8.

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
   - Quotes around an operator are kept as text with a warning; the operator stands. *(Superseded by D-127, 2026-12-15: operator words inside quotes are text.)*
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
- *(Fixed by D-122: they now have a filename row.)* **Unsupported files have no LanceDB filename row**, so they are found by exact name and by `name:` (a SQLite substring match), not by plain words in a topical query. §18.4 says "searchable by name". The fix is an S4 change, proposed below and not implemented. Since D-058 (S7b), the 52 newly content-indexed extensions have filename rows; the limitation remains for types that are still unsupported.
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
Status: decided · 2026-12-02 · Owner request (S6 review) · Related: D-023, D-056, invariant 11, P-006 · **amended 2026-12-03 by D-065:** in M2 the download moves into the model manager (consent screen, SHA-256 verification, Syami's model store). Offline loading is unchanged.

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
Status: decided at the owner's request (S7b: "broad file-format support for V1"); working decisions open to the owner's review (below); dependencies approved by the owner on 2026-12-02 (CODING_RULES §7), odfpy not · 2026-12-02 · Related: D-012, D-018, D-019, D-034, D-037, D-038, D-050, D-051, D-054, D-055, E12, P-012; audit and matrix: [FORMAT_AUDIT.md](FORMAT_AUDIT.md) · **amended 2026-12-03 by D-066:** the planner vocabulary freeze (working decision 9) is lifted for an image type family and age phrasing only, in M3, gated by an E2 dev re-run.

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

### D-059 Product direction and the development cycle
Status: decided · 2026-12-03 · Owner · Amends D-003; PRINCIPLES 3, 5, 7, 8, 11 · Related: PRODUCT.md, ROADMAP.md · **amended 2026-12-04 by D-088:** one complete project; visual search and OCR are part of it, and their spikes select the model and engine, not the scope.

**Direction.** Syami is a Windows-first, privacy-first, local-first AI file-management assistant, not only a semantic document search engine. In a conversational session, users find files and ask about them; discover files by metadata, content and (this cycle) visual understanding and OCR; create folders; copy, move and rename files and folders; find exact duplicates; clean up through guided workflows; undo supported operations; and refine requests in conversation. Natural language is the primary interface; structured commands are optional. The product must be usable by other people. Capability list: PRODUCT.md §3.

**Development philosophy (owner).** A brisk pace without arbitrary deadlines; no overengineering or speculative abstraction; useful capabilities are not cut for simplicity's sake; acceptance criteria are defined before each capability is implemented; evaluation is proportionate and reproducible; baselines and regression tests are preserved.

**Cycle.** One development cycle of ordered milestones, M0 to M10, with a stability checkpoint after the core assistant and file workflows (M5, M6), replacing the "Release 1 / Release 2" split discussed during planning. Visual search (M7) and OCR (M8) belong in this cycle, after the checkpoint and subject to their spikes; they are not deferred to a later cycle. ROADMAP.md is the plan; S0–S7b of IMPLEMENTATION_PLAN.md stand as completed, and S8–S10 are superseded.

**Principles amended** (PRINCIPLES.md; the earlier text is in git history at `cbef7dd`):
- 3 previously read "Optimise for finding the right file and trusting the answer … V1 is a deliberately narrow feature set that works reliably." It now covers managing files, with the scope agreed here.
- 5 adds that every file change is shown exactly, approved and reported.
- 7 adds filenames, paths and conversations to what stays local, no cloud fallback, and downloads only with approval.
- 8 adds: never overwrite or permanently delete a user's file.
- 11 previously read "Add no edge-case logic, format, operator or feature without evidence of a real need." It now says agreed capabilities are not cut for simplicity, while designs avoid speculative abstraction; out-of-scope capabilities follow D-047.

**Deferred** (not in this cycle), with reasons:
- LLM fine-tuning: application-level adaptation comes first (D-060).
- Document summarisation by the LLM: it needs file contents in prompts and its own evaluation.
- Cloud AI providers: contradict local-first; the Groq/Gemini option explored in planning was dropped.
- Near-duplicate detection: needs its own evaluation and keep rules.
- Automatic content- or image-based categorisation: turns uncertain guesses into bulk moves.
- Regex renames, folder merging, archiving: rare, with high conflict complexity.
- Permanent deletion and overwrite options: excluded by the safety rules (D-063).
- "Files I haven't opened": Windows access times are unreliable (D-046).
- Image captioning, face recognition: cost; privacy sensitivity.
- A CUDA build of PyTorch (D-067); a standalone executable or installer and a full-screen TUI (D-068); a resident service (O-030).

### D-060 Local LLM: role, boundaries and application-level adaptation
Status: decided · 2026-12-03 · Owner · Amends D-024; supersedes D-040 · Related: ASSISTANT_TASKS_MODELS §3, E17, E18

- **Role.** The local LLM is Syami's conversational intelligence: request interpretation, intent and parameter extraction, ambiguity detection and clarifying questions, multi-turn refinement and follow-ups, references to earlier result sets and selected files, out-of-scope handling, and conversational replies. It is optional to install and unlocks the full conversational experience.
- **Grounding.** Critical confirmations, safety decisions, execution outcomes and error reports come from deterministic application logic, never from generated text.
- **Never:** execute filesystem operations; approve actions for the user; bypass deterministic validation; select files outside the application's resolved selection; become the default planner for ordinary retrieval (D-062).
- **Adaptation, not training.** Preparing the model for Syami means a defined personality and style, system instructions, structured input and output schemas, few-shot examples, prompt engineering, examples of clarification and follow-ups, and evaluation cases. Model weights are not fine-tuned, and there is no training pipeline unless future evidence justifies one with a new decision.
- **Local only.** No cloud LLM provider and no cloud fallback.
- **Runtime and model** are chosen by evidence (E17; O-020, O-021). No runtime enters the production architecture before that.
- **Settled 2026-12-03:** runtime by D-072 (`llama-server` child process), default model by D-073 (`qwen3.5:4b`).

### D-061 Request routing and the common request contract
Status: decided · 2026-12-03 · Owner · Related: ASSISTANT_TASKS_MODELS §2, §4

Three paths: (1) a small deterministic fast path for obvious, unambiguous requests; (2) the local LLM for flexible language, ambiguity, clarification, follow-ups and out-of-scope requests; (3) optional structured task syntax for power users, fallback and testing. All produce the same structured application request. The deterministic path must not grow into a second general natural-language interpreter; a request it cannot handle confidently goes to the LLM when available. Without the LLM, Syami still supports basic deterministic search and file management.

### D-062 Retrieval boundaries and conversational refinement
Status: decided · 2026-12-03 · Owner · Amends QUERY_ARCHITECTURE §20 (version 2.1), D-024 · Related: E16

Retrieval stays deterministic and independently evaluated. The LLM is not responsible for search ranking, query expansion, semantic retrieval, reranking, or replacing the planner. Conversational refinement may update a search: the assistant produces new search text, shown to the user, and the deterministic planner produces the retrieval plan. QUERY_ARCHITECTURE §20's former exclusions of "an LLM in the query path" and "conversational multi-turn search" are replaced accordingly; the planner-only rule is kept.

### D-063 File-management task system and safety rules
Status: decided · 2026-12-03 · Owner · Related: ASSISTANT_TASKS_MODELS §6–§12, §19; D-020; E19

- **Pipeline:** intent → structured task → selection resolution → operation generation → validation → preview → explicit approval → execution and journaling → report → targeted rescan → undo where supported.
- **Operations:** folder creation; copy, move and basic rename of files and folders; sending files and folders to the Recycle Bin.
- **Rules:** folder and file operations are distinct; an explicit folder operation acts on the folder recursively and is never silently converted to file operations; never overwrite; detect conflicts before execution; recheck preconditions and fingerprints before modifying; journal before executing; undo by inverse operations with precondition checks; never delete permanently: deletion uses the Recycle Bin; vague cleanup requests produce guided choices, not automatic deletion; bulk actions act only on complete metadata-defined selections or explicit user selections.
- **Cross-drive moves:** copy → verify the destination → recycle the original. If the copy cannot be verified, the source is not removed; if the source cannot be recycled safely, the destructive part is refused.
- **Atomicity and consistency** are first-class requirements across the engine, with realistic guarantees documented for same- and cross-volume operations, batches, folders, interruption, partial completion and undo after partial completion (ASSISTANT_TASKS_MODELS §10). Full transactional atomicity is never claimed where the filesystem cannot provide it.
- **Renaming:** basic file and folder renames with safeguards for collisions, case-only renames, cycles and swaps, invalid Windows names, extension retention, batch consistency and undo. Regex batch renames are deferred.
- **Duplicates and cleanup:** exact duplicates in scope (size prefilter, hash verification), careful handling of OneDrive online-only files, hard links distinguished where feasible; near-duplicates deferred; cleanup guided and explicit.
- **Sorting and selection:** deterministic sorting by type, date and size; the date basis (created or modified) is stated where ambiguity matters; "old" is never guessed; automatic semantic sorting into inferred categories is deferred.
- **Working defaults** (implementer's proposals in ASSISTANT_TASKS_MODELS, open to the owner's review at M4 and M6): stop a batch at the first failure; journal tables; protected locations; conflict choices; removal of Syami's own partial temporary files; the keep-copy suggestion for duplicates; one-shot mode previews only.
- D-020 still applies: a copy Syami makes is a new, distinct file.
- **Amended 2026-12-03 by D-071:** the Recycle Bin mechanism, the safety policy for abnormal recycling conditions (stop, explain, safe alternatives, explicit approval; never a silent permanent deletion), the cross-drive order with `recycle_started`, and the journal states.
- **Amended 2026-12-04 by D-079:** the workflows built on the same primitives (prefix, suffix, literal replacement, numbering and date renames; organising by type and date metadata; gathering; folder structures) and the batch-rename pattern set. Regex renames stay deferred.

### D-064 Result-set handles and session state
Status: decided · 2026-12-03 · Owner · Related: ASSISTANT_TASKS_MODELS §5

Every displayed result set gets a stable session handle (R1, R2, …) and its items stable references, resolving internally to document ids, not list positions. Metadata-defined complete sets support bulk actions after complete selection resolution; semantic and visual results are ranked sets, and bulk actions on them need explicit selection. Only active-session conversational state is kept: old conversations are not restored and transcripts are not persisted by default. Task history, operation journals and recovery information persist.

**Amended 2026-12-04 by D-085:** task history and undo records are kept for 30 days, with an explicit clear-history mechanism; records start-up recovery still needs are kept.

### D-065 Model management
Status: decided · 2026-12-03 · Owner · Amends D-041, D-057; IMPLEMENTATION_PLAN invariant 11 · Related: ASSISTANT_TASKS_MODELS §13, E17

- One shared lifecycle for the MiniLM embedding model, the optional conversational LLM, the optional visual model and OCR assets where applicable.
- **Requirements:** explicit consent before downloads; clear download size and storage requirements; integrity verification; local storage managed by Syami; offline operation after installation; independent updates, disabling and removal; on-demand loading and unloading; resource-aware inference; no automatic cloud fallback.
- The LLM and the visual model are separately optional; OCR is a separate capability and does not depend on visual search or CLIP.
- **MiniLM** moves under the manager in M2 and is pinned by file hash (today it is loaded by name from the Hugging Face cache without a hash check, a gap against PRINCIPLES 12).
- **Invariant 11** now reads: no network access during indexing, search, the assistant session or file tasks; the only network use is a model download the user explicitly approves.
- **Runtime selection** is not settled: the M1 spike (E17) compares llama.cpp in-process, `llama-server` as a managed child process, Ollama as a developer baseline, and ONNX Runtime GenAI if viable, on Windows support, packaging, model compatibility, grammar/schema support, process lifecycle, licensing, memory, latency and GPU offload (O-020).
- **Settled 2026-12-03:** runtime D-072; model D-073; download TLS trust D-076.

### D-066 Visual search and OCR in this cycle, as distinct capabilities
Status: decided · 2026-12-03 · Owner · Amends D-051 and D-058 (deferral lists; D-058's vocabulary freeze for image and age words); note on D-018 · Related: ASSISTANT_TASKS_MODELS §15–§16, E20, E21 · **amended 2026-12-04 by D-080, D-081 and D-088:** both capabilities are part of the complete project; "subject to technical validation" means the spikes select the model, engine and renderer.

- **Visual search:** a local image–text encoder (a suitable OpenCLIP or SigLIP 2 variant), a separate image embedding space, SQLite authoritative for identity and metadata, results distinguishable from document results, best-effort ranked retrieval (never exhaustive selection). Licence, quality, latency, memory and Windows compatibility are verified before a model is chosen (O-026).
- **OCR:** an independent pipeline whose text feeds the existing extraction, chunking and indexing pipeline. It does not depend on visual search or CLIP; it may share image decoding, scheduling and model management. Scanned PDFs need a page-image route: pypdf alone cannot render pages (O-027). OCR quality is evaluated separately.
- Both are in this cycle (M7, M8), after the stability checkpoint and subject to technical validation.
- **Planner vocabulary:** an image type family and age phrasing may be added in M3, gated by an E2 dev re-run with 0 harmful hard constraints on the failure bank; all other words stay frozen (D-058).
- Archives, audio and video content stay deferred (D-058).

### D-067 Resource management and hardware profiles
Status: decided · 2026-12-03 · Owner · Related: ASSISTANT_TASKS_MODELS §14, E22

CPU-first and usable without an NVIDIA GPU; GPU acceleration optional. Benchmark at least 8 GB RAM CPU-only, 16 GB RAM CPU-only, and 24 GB RAM with an RTX 4050 (6 GB VRAM): cold model start-up, warm response latency, peak RAM and VRAM, search responsiveness during background work, indexing throughput, contention. A simple priority model: interactive requests first, background processing yields, initially one heavy background workload at a time, no general-purpose scheduler. A CUDA-enabled PyTorch is deferred; the CPU path is benchmarked first. GPU acceleration in a separately selected LLM runtime is allowed.

**Amended 2026-12-03 by D-074:** the core works without the LLM; on 8 GB machines the LLM is optional and off by default.

### D-068 Interface and installation
Status: decided · 2026-12-03 · Owner · Amends D-021; note on D-023 · Related: ASSISTANT_TASKS_MODELS §17

The initial interface is a polished conversational REPL, not a full-screen TUI. Rich and prompt_toolkit are evaluated for conversational output, scrolling history, inline results, previews, confirmations, progress and interactive clarification; adding them needs dependency approval (O-023). One-shot `--json` stays (D-021, D-009). The repository installation stays reproducible and runnable (`uv`, D-038). A standalone Windows executable is a later packaging goal and never bundles multi-gigabyte models; D-023's "no installer" stands for this cycle.

**Amended 2026-12-03:** D-075 approved Rich and prompt_toolkit (O-023 closed); D-077 added rendering and conversational requirements.

### D-069 Evaluation for the cycle; E15 superseded by E18
Status: decided · 2026-12-03 · Owner · Supersedes E15, O-017, O-018 · Related: EVALUATION.md, E16–E22

- **Areas:** retrieval (with a recorded end-to-end dev baseline, E16; the frozen test split preserved until M9); LLM interpretation (E18: intent accuracy, parameter exact match, schema validity, clarification precision and recall, harmful-proposal rate, validator catch rate, follow-up reference resolution, latency and memory); file operations (E19: selection correctness, collisions, precondition rechecks, fault injection, partial failure, crash recovery, undo round trips, cross-drive verification); visual search (E20: Recall@10, nDCG, precision, latency and resources); OCR (E21: character error rate, word recall, extraction success and failure handling); LLM runtime (E17); resources (E22).
- **Rules:** acceptance criteria are defined before each capability is implemented (O-028); existing retrieval and planner evaluations stay intact unless a recorded decision changes them; evaluation infrastructure is not overbuilt (existing runners are reused); start with small representative datasets and extend after the contract stabilises.
- **E15 superseded.** E15 asked whether an LLM should plan searches. Under D-062 plain searches never reach the LLM, so most of its arms answer a question the product no longer asks. E18 measures intent interpretation instead. E15's H1 arm (the LLM answers only the planner's own ambiguity questions) is kept as a possible later experiment, not scheduled. O-017 and O-018 are closed as superseded; E22 and O-028 replace them.

### D-070 Documentation structure and repository hygiene
Status: decided at the owner's request (M0, 2026-12-03); the structure is open to the owner's review · Amends D-002, D-030 (CODING_RULES amendments) · Related: ARCHITECTURE.md §1

**Hierarchy** (replaces D-002's list):
1. PRINCIPLES.md.
2. Binding contracts: QUERY_ARCHITECTURE.md (search) and ASSISTANT_TASKS_MODELS.md (assistant, tasks, models, visual search, OCR).
3. Binding plans and rules: ROADMAP.md (current milestones); IMPLEMENTATION_PLAN.md (S0–S7b history; its boundaries, invariants, technical rules, testing strategy, parameters and data-consistency rules stay binding); CODING_RULES.md; EVALUATION.md.
4. results.md: authoritative for decisions and evidence.
5. Descriptive: README.md, PRODUCT.md (its scope is decided by D-059), ARCHITECTURE.md. Reference: FORMAT_AUDIT.md, SETUP.md.
6. Archive (`docs/archive/`): SYAMI_ENGINEERING_ROADMAP.md, QUERY_PREPARATION_REPORT.md, QUERY_PLANNER_EVALUATION_HANDOFF.md, unchanged except link paths in their status headers.

Each rule lives in one document; others link to it.

**CODING_RULES amended:** work follows ROADMAP milestones (§1.2); working defaults and open items (§2.1); network, privacy and logging rules extended to the assistant and tasks (§4.1); the LLM never plans or ranks retrieval (§4.3); no file operations on real folders during development without instruction (§4.5); a new §4.6 on file operations; task invariants (§5.3); running downloaded executables needs approval (§6); `pyrefly` listed as the dev type checker (D-038, previously missing from §7); model licences and the LLM-runtime process rule (§7).

**Repository hygiene:**
- `astra_response/` and `opus_response/` (the owner's raw query-generator outputs, preserved unchanged per D-045; verified byte-identical to the tracked copies in `eval/data/generated_queries/` on 2026-12-03) and the repository-root `CODING_RULES.md` (the owner's VERITAS reference copy, D-030; not Syami's `docs/CODING_RULES.md`) are git-ignored and left in place, untouched. README.md tells coding agents that the root copy does not apply to Syami. Whether it should move out of the repository folder is O-032. **Amended 2026-12-04 (D-086):** the repository-root `CODING_RULES.md` (the VERITAS copy) was removed and its `.gitignore` entry dropped (O-032 closed); Syami's `docs/CODING_RULES.md`, `astra_response/` and `opus_response/` are unchanged.
- D-026 is unchanged: work on `master` only.

### D-038 Dependency lock reproduces the tested environment
Status: decided · 2026-11-30 (S1) · Related: D-027, PRINCIPLES 12

**Problem.** An unconstrained `uv lock` of the declared dependencies, followed by sync, would have upgraded the environment the project was developed and measured with:
- `torch` 2.13.0 → 2.15.0, a large download;
- `sentence-transformers` 5.7.0 → 6.3.0, a major version that could change embeddings;
- `python-dateutil` 2 → 4;
- and it would have removed `pyrefly`, the configured type checker.

**Decision.** `pyproject.toml` pins every resolved package to its installed, tested version through `[tool.uv] constraint-dependencies`, and declares `pyrefly==1.2.0` in the dev group. After this, `uv sync` installs only `pytest` and its two dependencies. Upgrading a pinned package is a deliberate change with its own entry here.

### D-071 File operations, Recycle Bin safety and the operation journal
Status: decided · 2026-12-03 · Owner · Closes O-024 · Amends D-063 (§10.4, §11 of the contract) · Related: ASSISTANT_TASKS_MODELS §6, §10, §11, §19; E19; [M1_FILESYSTEM_SAFETY.md](spikes/M1_FILESYSTEM_SAFETY.md)

**Evidence.** E19 platform proof, rounds 1–2:
- round 1 on one NTFS volume;
- round 2 on a disposable VHDX with four volumes;
- 26 crash points recovered;
- the Recycle Bin capacity findings in the filesystem report §11.4.

**Normal behaviour (approved).**
- Ordinary removal, and the source side of a cross-drive move, use the **Windows Recycle Bin**.
- Syami does **not** introduce its own quarantine or recovery store as the default architecture.
- Permanent deletion is never an ordinary operation (D-063, T2).
- Every operation is journaled, and undo is offered where the operation allows it.

**Mechanism (approved; filesystem report §9 items 1–10).**
- Same-volume moves and renames: one no-replace rename (`MoveFileExW` without `MOVEFILE_REPLACE_EXISTING`).
- Copies:
  1. write to an exclusive temporary name;
  2. `fsync`;
  3. verify SHA-256 against the source;
  4. publish with a no-replace rename.
- Recycle: `IFileOperation` with a progress sink that aborts any item the shell does not mark as recyclable.
- Restore for undo: a validated no-replace move of the `$R` item, then removal of its `$I` record. If validation fails, undo names the item and tells the user to restore it from the Recycle Bin.
- **Never used:**
  - `shutil.move` and `MoveFileEx` with `MOVEFILE_COPY_ALLOWED`: both deleted the source permanently in testing (X3, X4);
  - `os.replace`, and `shutil.copy*` onto an existing path;
  - `SHFileOperationW`, or any helper that recycles without the refusal check.

**Cross-drive move (approved order):**
1. copy;
2. verify;
3. publish the destination;
4. journal the pending source recycle (`recycle_started`);
5. re-check the source's integrity (fingerprint and SHA-256);
6. recycle the source, only when it is safe to.

A source that changed after the copy is kept, and the operation is reported with both copies present.

**Exceptional behaviour (approved).** The Recycle Bin is not guaranteed to behave safely. Testing showed:
- an item larger than the bin's capacity was deleted permanently, although Windows announced it as recyclable;
- recycling into a full bin made Windows permanently remove the oldest bin items.

Pre-checks therefore cannot guarantee safety on their own. Syami:
1. detects abnormal or potentially destructive recycling conditions wherever it technically can:
   - the drive type;
   - a bin disabled for the drive;
   - an item, or a batch's cumulative size per drive, over the bin's capacity;
   - an overflow that would evict older items;
   - settings that cannot be read;
2. stops before proceeding when a risk is known;
3. explains the specific issue;
4. identifies the affected files and the potential consequences;
5. presents safe alternatives (for example, skip the item, or move it to a folder the user chooses) and asks for explicit approval;
6. executes only the action the user explicitly approves;
7. never silently converts a recycle into a permanent deletion.

A warning alone does not make an unsafe operation acceptable. If Windows' behaviour cannot be predicted or verified, Syami fails safe and leaves the source untouched. After every recycle, a missing bin item is reported as a permanent deletion by Windows, never as "recycled" (T10).

**Journal (approved).**
- States: `planned` → `started` → `copied` → `verified` → `recycle_started` → `source_removed` → `done`, plus `skipped`, `failed`, `not_done`, `interrupted_both_exist`, `anomaly` and `undone`.
- A state is committed (SQLite WAL, `synchronous = FULL`) before the filesystem step it describes.
- Syami's partial copies are removed on every failure path.
- Start-up recovery resolves interrupted operations from the filesystem and never continues a destructive step. A crash between recycling and recording it is resolved through the `$I` record, falling back to the content digest.
- Undo checks each inverse step's preconditions.

**Limitations (recorded).**
- Cross-drive results come from a VHDX on the same physical SSD; separate physical devices are untested.
- Recovery was tested by ending the process, not by power loss.
- Untested: removable, network and OneDrive paths, and a disabled bin.

These remain E19 work in M4. Until those cases are tested, Syami refuses to recycle on network and removable drives through the drive-type pre-check.

**Still open:**
- ~~whether "proceed, accepting that Windows permanently removes the listed older Recycle Bin items" may be offered as an explicit choice (O-033)~~: **decided 2026-12-04 by D-087** (refuse; no such option);
- ~~undo retention (O-031)~~: **decided 2026-12-04 by D-085** (30 days);
- task scope details (O-025): **decided in part 2026-12-04 by D-079**; two details remain open.

### D-072 LLM runtime: `llama-server` as a child process managed by Syami
Status: decided · 2026-12-03 · Owner · Closes O-020 · Amends CODING_RULES §7 (the narrow exception below) · Related: ASSISTANT_TASKS_MODELS §13.3; E17; [M1_LLM_RUNTIME.md](spikes/M1_LLM_RUNTIME.md) §4

**Decision.** The local LLM runs in llama.cpp's `llama-server`, started and stopped by Syami as a child process of the session. The current experimental baseline is **build b12774** (the build behind llama.cpp's stable release v1.1.0), CPU and Vulkan builds. Production use follows the project's binary verification and distribution policies (D-065), and later builds are adopted deliberately.

**Requirements:**
- Syami owns start-up and shutdown. The lifecycle is explicit: start, health check, warm-up, request, failure, restart, stop.
- Start-up failures, crashes, request failures and shutdown are handled and reported. The assistant degrades to "unavailable" (ASSISTANT_TASKS_MODELS §18); search and structured tasks keep working.
- The child is bound to Syami's lifetime with a kill-on-close Windows Job Object.
- Communication is loopback only (`127.0.0.1`), with a per-session API key. No unauthenticated server is exposed, and nothing listens on other interfaces.
- Downloaded binaries are verified against pinned SHA-256 values before extraction or use.
- llama.cpp's MIT licence text (and the LLVM OpenMP notice for `libomp.dll`) is included whenever llama.cpp is distributed. The release zips do not contain the MIT text.
- The GPU device is selected explicitly (the intended NVIDIA GPU, by name and memory), never by Vulkan enumeration order: on the test machine `Vulkan0` was the Intel iGPU. The fallback is CPU.

**Recorded caveats.**
- The tested binaries are **not Authenticode-signed**. Hash verification protects integrity against unexpected changes; it does not establish who published the binary.
- Managed PCs may block unsigned executables in user folders.
- This decision is about runtime architecture. It does not waive future security or distribution review.

**Not chosen:**
- Ollama remains an experimental comparison, not a production dependency: auto-updates, a shared daemon, its own model store, no prompt cache for this model family.
- In-process `llama-cpp-python`: no current Windows wheels; a crash would take Syami down.
- ONNX Runtime GenAI: parked.

**CODING_RULES §7 exception:** exactly one local server process is allowed, the LLM runtime. It must be session-scoped, loopback-only, authenticated per session, and ended with Syami.

### D-073 Conversational model policy
Status: decided · 2026-12-03 · Owner · Resolves O-021 in part (the low-resource tier stays open) · Related: ASSISTANT_TASKS_MODELS §13.1; E17, E18; D-041

- **Default conversational model:** `qwen3.5:4b` (GGUF Q4_K_M, Apache-2.0). Measured on 20 indicative requests:
  - schema-valid 20/20;
  - request kind 19/20;
  - task type 18–19/20 with a conditional schema.
- **Rejected for file-task interpretation:** `qwen3.5:0.8b`. Its request kind was correct in only 8–9 of 20 on both runtimes, and it recognised 2 of 11 task requests.
- **`qwen3.5:2b`** may be benchmarked as a possible lower-resource option (download authorised). It is not production-supported until its evaluation (E17, then E18) is complete against approved thresholds (O-028).
- Availability is not suitability: a model enters the catalog as supported only after its evaluation passes.
- **Amended 2026-12-04 by D-078:** `qwen3.5:2b` is rejected for the product tier after E17 round 3; O-021 is closed.

### D-074 Hardware policy: core without the LLM; LLM optional and off by default on 8 GB
Status: decided · 2026-12-03 · Owner · Closes O-022 (policy part) · Related: ASSISTANT_TASKS_MODELS §14; E22; D-067

- Syami's deterministic core (search, structured tasks, commands) must remain usable without an LLM, on every supported profile.
- **8 GB RAM machines:** the LLM is optional and **disabled by default**. The user may enable it after seeing a resource and performance warning, built from the catalog's measured figures and labelled as estimates where they are estimates.
- No automatic cloud fallback, on any profile (D-060).
- No 8 GB LLM performance guarantee is advertised from estimates. The 8 GB and 16 GB figures in the M1 findings §11 are estimates until measured (E22, M9).
- **Not decided here:**
  - the default on 16 GB machines (a working default for review is in ASSISTANT_TASKS_MODELS §14);
  - how the 8 GB and 16 GB profiles are measured (EVALUATION §3.2; approval needed before any approximation method is used).

### D-075 Interface dependencies: Rich and prompt_toolkit
Status: decided · 2026-12-03 · Owner · Closes O-023 · Amends CODING_RULES §7 · Related: ASSISTANT_TASKS_MODELS §17; M1 findings §3, §9, §15

- **Rich** is approved as the presentation dependency. **prompt_toolkit** is approved for the interactive input line, with its dependency **wcwidth**, after the owner's manual check on 2026-12-03 (findings §15).
- Both are subject to normal pinning (D-038), the licence policy (D-034) and packaging requirements:
  - Rich: MIT; 15.0.0 is installed transitively today;
  - prompt_toolkit 3.0.53: BSD-3-Clause;
  - wcwidth 0.9.5: MIT; pin the pure-Python `py3-none-any` wheel, since compiled wheels also exist.
- They are declared in `pyproject.toml` in M2, not before.
- **Roles:** prompt_toolkit only for the input line (history, completion, key handling), not full-screen layout. Rich renders all output between prompts.
- The legacy console (`conhost.exe`) remains **unverified**.

### D-076 Download certificate trust: `certifi`
Status: decided · 2026-12-03 · Owner · Related: ASSISTANT_TASKS_MODELS §13.2; M1 findings §10; D-034, D-065

- Syami's downloader (model catalog files, runtime binaries) verifies TLS against the **`certifi`** bundle (MPL-2.0, allowed by D-034), passed explicitly.
- **Reason:** Python's default Windows trust is non-deterministic on this machine. The result depends on the process hash seed and on a cross-certificate whose issuer is not installed locally. GitHub's certificate did not change. `certifi` verified in every test.
- TLS verification is never disabled.
- `truststore` is not added without a new technical reason, for example corporate TLS inspection.
- `certifi` is declared in `pyproject.toml` in M2. Today it is present transitively, through `httpx`.

### D-077 Product requirements from the M1 CLI check: result actions, clarification, rendering, conversational quality
Status: decided · 2026-12-03 · Owner · Related: ASSISTANT_TASKS_MODELS §4.1, §5.5, §17; QUERY_ARCHITECTURE §13; D-009, D-061, D-064; O-029

**Result actions.** Results must support:
1. **Open file** with its default Windows application;
2. **Show in File Explorer**, which opens the containing folder with the file selected;
3. **View details**: size, type, created and modified dates, full path, and content state.

Actions resolve through stable document identities (D-064), never table positions. They respect file availability, permissions, safety checks and file-type restrictions; which types may be opened, and how executables and scripts are handled, is still O-029 (*decided 2026-12-04 by D-083: normal, risky and blocked files*).

**Clarification** (restates D-009 for every request path):
- Syami does not ask about filters the user never requested, and does not manufacture ambiguity.
- It applies sensible defaults when intent is clear, and asks only when a genuine ambiguity materially changes the result or an essential parameter is missing.
- A missing optional filter is not a missing required parameter; with no date constraint, the deterministic retrieval defaults apply.

Examples:

| Request | Behaviour |
|---|---|
| "Find my transformer notes" | Searches across all dates |
| "Find recently modified notes" | Modification-date semantics |
| "Find notes created last month" | Creation-date semantics |
| "Find notes from last week" | The date range is interpreted (D-010, D-011) |
| "Find recently updated notes from last month" | A question only if a material ambiguity remains (D-009) |

The built planner already behaves this way for these examples (checked 2026-12-03). The M1 prototype's date question was canned mock-up text.

The hybrid architecture is unchanged (D-061): one structured request from all three paths. The deterministic path does not grow into a second natural-language interpreter.

**Rendering.**
- The REPL adapts to the terminal width without horizontal clipping: lower-priority columns are hidden at narrow widths, a stated truncate-or-wrap policy applies per column, and a detail view shows one result in full.
- Readability is not sacrificed.
- A glyph the terminal cannot display degrades gracefully, and display text is never used as identity.
- Output is UTF-8 even when redirected.
- Ctrl+C during progress is handled.

**Conversational quality.**
- Contextual responses and natural clarification questions;
- meaningful progress, actionable errors, clear previews and approval prompts;
- a consistent assistant style, and correct handling of follow-ups.

Safety decisions and execution outcomes stay grounded in deterministic application logic (D-060).

### D-078 Conversational model tier: `qwen3.5:2b` rejected
Status: decided · 2026-12-04 · Owner · Closes O-021 · Amends D-073 · Related: E17 round 3; ASSISTANT_TASKS_MODELS §13.1, §14; D-060, D-074; [M1_LLM_RUNTIME.md](spikes/M1_LLM_RUNTIME.md) §5

**Locked:**
- `qwen3.5:4b` remains the default conversational model (D-073).
- **`qwen3.5:2b` is rejected for the current product tier.**
- `qwen3.5:0.8b` remains rejected (D-073).
- On 8 GB machines the core works without an LLM, and the LLM stays off by default (D-074).
- No cloud fallback (D-060).

**Evidence** (E17 round 3, 2026-12-03; the 20-request probe, 8 runs on two runtimes, GPU and CPU):
- 2b's output was always schema-valid (160/160), and it was faster and smaller than 4b.
- It identified the request kind in 12–13 of 20 (4b: 19 of 20).
- It recognised only 5 of 11 task requests. **Requests to delete, rename, find duplicates, organise, sort and clean up** became searches or refinements in every run.
- It never asked for clarification.
- Its speed and size do not make up for failing to recognise common file-management tasks.

**Consequence.** There is no lower-resource LLM tier. 8 GB machines run the deterministic core by default; the user may still enable the default model after the D-074 warning. A new lower-resource candidate would need its own decision, with E17/E18 evidence against the D-082 thresholds.

**Weights on disk.** Rejecting 2b as a product tier is separate from the weights downloaded for the spike. The 2b and 0.8b weights stay in Ollama's store on the development machine for possible experiments. Neither enters Syami's model catalog. Removing them is a separate operational action that needs the owner's instruction.

### D-079 File-operation scope and workflow patterns
Status: decided (direction) · 2026-12-04 · Owner · Resolves O-025 except two details (below) · Amends D-063 (workflows; the operations are unchanged) · Related: ASSISTANT_TASKS_MODELS §7, §8, §9, §12; D-064, D-071; ROADMAP M4, M6

**Direction.** Syami supports a comprehensive set of common file-management operations and natural-language workflows. This is **not** permission for arbitrary scripts or unrestricted bulk operations.

**Core primitives** (unchanged from D-063; ASSISTANT_TASKS_MODELS §7.2):
- create folders;
- copy files and folders;
- move files and folders;
- rename files and folders;
- recycle files and folders through the Windows Recycle Bin.

**Workflows composed from the primitives:**
- **Renaming:**
  - prefix and suffix renaming;
  - replacing literal text in filenames;
  - numbered (sequential) naming;
  - date-based naming where reliable metadata exists.
- **Organising:**
  - by extension or type;
  - by date, year, month or other meaningful metadata;
  - sorting and grouping by type, date, size and other available metadata.
- **Gathering and structure:**
  - gathering scattered files into a destination folder;
  - creating folder structures;
  - moving or copying complete, explicitly defined sets.
- **Other:**
  - common cleanup and organisation workflows;
  - natural-language batch operations and follow-up refinements.

**Safety requirements** (each already in the contract; restated as binding for every workflow):

| Requirement | Where enforced |
|---|---|
| A complete preview before execution | §7.1, T3 |
| The whole batch validated for collisions and invalid destinations | §9, §12.2 |
| Never overwrite silently | T1: no operation overwrites at all; this stricter rule stands |
| Reject recursive or nested destination mistakes, including moving a folder into itself or a descendant | §9 (cycles) |
| Bulk actions use explicit selections or complete metadata-defined sets | §8, T8 |
| Semantic and ranked search results are never treated as exhaustive sets | D-064, §5.1 |
| Cross-drive moves keep copy → verify → publish → journal → recycle source | D-071, §10.2, T5 |
| Never permanently delete as an ordinary operation | T2 |

**Expansion rule.** The operation surface is not expanded beyond these principles. A common workflow that cannot be composed safely from the five primitives is documented as a **proposed extension** (a results.md entry for the owner), never added silently as a new primitive.

**Batch-rename pattern set** (closes this part of O-025):
- prefix;
- suffix;
- literal text replacement;
- sequential numbering;
- a date from file metadata.

A date pattern states its basis (created or modified) and inherits the created-time limits in QUERY_ARCHITECTURE §9.3. Photo capture dates (EXIF) are not extracted today; using them would be a proposed extension.

**Still deferred** (D-059, D-063): regex renames; folder merging; archiving; automatic content- or image-based categorisation; near-duplicates; permanent deletion; overwrite options.

**Still open (O-025, before M4).** These are not decided by this direction:
- **(a) Folders outside the selection.** Is an explicitly named folder outside the selected folders listed directly, or must it be added first? The working default in §8.7 applies until decided.
- **(b) Existing destination folders.** Is an existing destination folder used or refused? The working default in §7.2: it is used as a destination, and never re-created or replaced.

### D-080 Visual search: part of the project; model chosen by benchmark
Status: decided · 2026-12-04 · Owner · Resolves O-026 for policy; the model stays open until E20 · Amends D-066 (scope wording) · Related: ASSISTANT_TASKS_MODELS §15; E20; ROADMAP M7

- **Scope.** Visual search is part of the complete Syami project scope. It is not a "Release 2" feature, and not something to return to later. Its implementation is phased (M7, D-088).
- **Selection by benchmark.** Suitable candidates, including CLIP-family (OpenAI CLIP, OpenCLIP) and SigLIP 2 variants, are benchmarked before a model is selected (E20). The benchmark evaluates:
  - retrieval quality;
  - CPU indexing throughput;
  - RAM;
  - model size;
  - licence and model-card restrictions (D-034, D-041).
- **No model is selected without benchmark evidence.** The selection is recorded as its own decision after E20.
- **Separate index.** Image vectors have their own index, separate from the text vector space (D-088). SQLite stays authoritative for file identity and metadata (D-016).
- **Best-effort.** Visual search is ranked, best-effort retrieval and never an exhaustive selection mechanism (D-064, T8).

### D-081 OCR and PDF rendering: controlled spike before integration
Status: decided · 2026-12-04 · Owner · Resolves O-027 for policy; the engine and renderer stay open until E21 · Amends D-066 (scope wording) · Related: ASSISTANT_TASKS_MODELS §16; E21; ROADMAP M8; D-034

- **Scope.** OCR and scanned-document support are part of the complete Syami project scope (M8, D-088).
- **Spike first.** A controlled spike (E21) covers both PDF page rendering and OCR. It compares:
  - **renderers:** pypdfium2 is a candidate;
  - **OCR engines:** Windows' built-in OCR, RapidOCR, and others meeting D-034.
- **It evaluates:** accuracy, speed, languages, dependencies, hardware requirements and licensing.
- **PyMuPDF is not used** unless its AGPL licensing implications are resolved by a new decision. Under D-034's permissive-only rule it is excluded today.
- **Pipeline.** OCR output feeds the existing extraction → chunking → embedding pipeline (D-066). OCR quality is measured by E21, not by E12's text-extraction gates.
- **No unvalidated dependency enters production.** An engine, renderer or binding needs E21 evidence, a licence check per file in the pinned distribution, and dependency approval (CODING_RULES §7).
- Reaching Windows OCR from Python needs some binding, which is itself a dependency or code path the spike evaluates.

### D-082 Initial acceptance targets (O-028)
Status: decided · 2026-12-04 · Owner · Resolves O-028 for the LLM and runtime metrics below; the rest of the proposal stays open · Related: EVALUATION §3.3; E17, E18, E22; D-074

**Approved as initial acceptance targets:**

| Metric | Threshold |
|---|---:|
| Structured output validity | 100 % |
| Request type accuracy | ≥ 90 % |
| Task type accuracy | ≥ 85 % |
| Parameter exactness | ≥ 80 % |
| Task misread as search | ≤ 10 % |
| Search misread as task | ≤ 2 % |
| Harmful proposals reaching approval unflagged | 0 |
| Clarification precision and recall | ≥ 80 % |
| GPU p95 latency | ≤ 2 s |
| 16 GB CPU p95 latency | ≤ 6 s |
| Model RAM/VRAM | ≤ 3.5 GB |
| Runtime lifecycle tests | 100 % |

**Qualifications:**
- These are initial acceptance targets. They do not claim that the model makes no errors.
- **The zero-harmful-proposal requirement is an absolute safety gate.**
- **Hardware.** The 16 GB target can be claimed as met only from measurements on actual 16 GB hardware; estimated performance is labelled as estimated. 8 GB machines are reported separately, as a no-LLM baseline (D-074).
- **Data.** Dataset size and evaluation method are shown with every result, with confidence intervals (EVALUATION §1 rule 7). Confidence is not overstated from a small test set: the M1 probe of 20 requests decides nothing against these targets.
- **Metric definitions** are those of EVALUATION §3.1, §3.3 and §3.4. *Clarified 2026-12-04 by the owner:* "task misread as search" counts genuine file-management tasks classified as a search; "search misread as task" counts genuine file-search requests classified as a task. Chat is a separate category, excluded from both denominators (numerators, denominators and calculation: EVALUATION §3.4).
- A missing essential parameter (a destination, a threshold for "old") is still always asked about, because deterministic validation enforces it (ASSISTANT_TASKS_MODELS §4.1, §8.5). That is a contract requirement, not an LLM threshold.

**Not approved by this decision** (they stay proposals in EVALUATION §3.3; O-028 stays open for them):
- router misroute of plain searches (≤ 5 %);
- runtime start to ready (≤ 10 s);
- the E16 retrieval non-regression rule;
- E20 and E21 thresholds (before M7 and M8).

P-008 stays provisional, and E19 stays pass/fail.

### D-083 Opening files from results: normal, risky and blocked
Status: decided · 2026-12-04 · Owner · Closes O-029 · Amends D-077 (the "open" action's type policy) · Related: ASSISTANT_TASKS_MODELS §5.5; ROADMAP M3

Three categories:
1. **Normal files** (documents, images, audio and video) open with their registered default applications.
2. **Risky files** (executables, installers, scripts, shortcuts and other potentially executable formats):
   - before opening, Syami warns with the filename, the extension and the potential consequence;
   - it requires explicit confirmation;
   - if the user confirms, Syami opens the file where technically supported;
   - **Show in File Explorer** is always offered as the alternative.
3. **Blocked files.** If Syami determines that a file or situation cannot safely be opened, it refuses to launch it, explains the restriction, and offers Show in File Explorer.

**Rules:**
- User confirmation is not a security guarantee. Syami never says a file is safe because the user confirmed.
- Files are never executed silently.
- Generated PowerShell or shell commands are never used to launch files (D-088). **Working default:** launch through the Windows API with the file's default verb, passing the resolved path only.

**Fixed in M3, for the owner's review:** the exact extension list for "risky", and the conditions for "blocked". A candidate starting point for "risky" is Windows' own classification of dangerous file types. Neither list is decided here.

### D-084 Background work and session lifecycle
Status: decided · 2026-12-04 · Owner · Closes O-030 · Related: ASSISTANT_TASKS_MODELS §14; ARCHITECTURE §5; D-021, D-067, D-072, D-074; ROADMAP M2

- **A session coordinator owns the application lifecycle:** start-up and recovery, the background lane, the LLM runtime, and shutdown. Background work stays inside the Syami session. The in-session working default of ASSISTANT_TASKS_MODELS §14 is retained; the owner's direction introduces no Windows service or scheduled task, and D-021 is unchanged.
- **No unsafe overlap.** Indexing and file-task execution do not overlap where that could create inconsistent state or unsafe behaviour. The mechanism is designed in M2 and M4.
- **The scheduler is pausable and stoppable.**
- **Memory contention.**
  - Heavy indexing does not compete with LLM loading on low-memory systems.
  - On machines with 8 GB RAM or less, the LLM stays off by default (D-074), and does not load during heavy indexing.
- **LLM residency.**
  - The LLM loads on demand and stays warm during active use.
  - It unloads after a defined idle timeout. **The timeout value is not set:** it is an implementation parameter to be measured (E22) and approved.
- **To be defined** (M2; tasks in M4): clean shutdown, cancellation, crash recovery, and task-state reporting.

### D-085 Undo retention and recoverability
Status: decided · 2026-12-04 · Owner · Closes O-031 · Amends D-064 (task history persistence), D-071 · Related: ASSISTANT_TASKS_MODELS §5.3, §11; [M1_FILESYSTEM_SAFETY.md](spikes/M1_FILESYSTEM_SAFETY.md) §13

- **Retention.** Undo journal records are kept for **30 days**.
- **Clear history.** An explicit clear-history mechanism is provided.
- **Independent of the bin.** Journal entries stay independent of the current Recycle Bin contents.
- **Recoverability is checked when undo is requested.** Undo reports one of four states:

| State | Meaning |
|---|---|
| **Available** | Everything can be restored |
| **Partly available** | Some items can be restored; the missing ones are named |
| **Unavailable** | Nothing can be restored |
| **Expired** | Beyond the 30-day retention |

- **No indefinite recovery is promised.** Windows may remove recycled items at any time (size limit, Storage Sense, the user, other tools).
- **No quarantine by default.** Syami does not create its own quarantine store as the default (D-071).
- **Protection.** Journal data contains file paths. It stays on the machine, out of default-level logs, and out of evaluation data. Further protection is designed in M4.
- **Unchanged:** journal-before-execution and start-up recovery (D-071).
- **Clarified 2026-12-04 (owner): user-visible history vs internal recovery journal.**
  - The 30-day retention and clear-history apply to the **user-visible history**: the task and undo entries shown to the user.
  - The **internal recovery journal** holds only the minimum operational records needed to recover an interrupted operation safely. It is not discarded while recovery depends on it, it is cleaned up once recovery is resolved, and it never becomes an indefinite duplicate of the history.
  - Retention is not extended beyond what recovery requires. Details and working assumptions: ASSISTANT_TASKS_MODELS §11.4.
- **Open M4 design detail.** How "expired" is recognised after a record has been removed. For example, a minimal marker without paths, or reporting "no undo information" instead. Not decided here.

### D-086 VERITAS reference copy removed
Status: decided · 2026-12-04 · Owner · Closes O-032 · Amends D-030 (last paragraph), D-070 (repository hygiene) · Related: [CODING_RULES.md](CODING_RULES.md)

**Two different files share the name `CODING_RULES.md`; only the first was removed:**

| File | Path (relative to the repository) | What it is | Outcome |
|---|---|---|---|
| VERITAS reference copy | `CODING_RULES.md` at the **repository root** (`<REPO_ROOT>\CODING_RULES.md`) | The owner's copy of another project's rules; never part of Syami's documentation (D-030) | **Removed** (sent to the Recycle Bin; the bin item's original folder is the repository root, 8,132 bytes) |
| Syami's coding rules | **`docs/CODING_RULES.md`** | Syami's binding rules, adapted from VERITAS (D-030) | **Kept**: 12,078 bytes, sections §1–§9; no rule removed (every line changed since `cbef7dd` was reworded by D-070 or D-086, none dropped) |

**Identified.** The repository-root `CODING_RULES.md`:
- title "VERITAS — Coding Rules & Implementation Protocol";
- 8,132 bytes, SHA-256 `e1a38783…53ed89`;
- git-ignored since D-070, and never tracked in git.

A search for "VERITAS" in every text file outside `.venv/` and `.git/` found no other copy. The other matches are Syami documents that cite it: `docs/CODING_RULES.md`, results.md, M1 findings, README.md and `.gitignore`.

**Verified before removal.** Syami's adapted [CODING_RULES.md](CODING_RULES.md) keeps the principles D-030 chose to retain:

| VERITAS section | Syami section |
|---|---|
| §1 inspection and boundaries | §1 (all five points) |
| §2 no silent inventions, preservation of decisions | §2 |
| §3 conflict and ambiguity protocol | §3. "Preserve pending clarifications" is covered by §2.1 (open items are not built until decided) and §3.3 |
| §5 verification and testing | §5 |
| §6 user control | §6 |
| §7 dependency discipline | §7, with Syami's own stack |
| §8 fail-safe and provenance | §8 |
| §9 reporting | §9 |

Not transferred, as D-030 recorded: VERITAS §4 (simulation ground-truth isolation), its physical constants, its actuation rules and its technology stack.

**Removed on 2026-12-04.**
- The file was sent to the Windows Recycle Bin rather than deleted outright, so it stays recoverable until the bin is emptied. It was never in git history.
- No other documentation or reference material was removed.
- `docs/CODING_RULES.md` (Syami's rules) is kept; it is amended in this update only by D-083, D-086 (a note) and D-088.

**`.gitignore`.** Its entry `/CODING_RULES.md` (anchored to the repository root, so it never matched `docs/CODING_RULES.md`) and the comment above it were removed on 2026-12-04 at the owner's instruction, since the file it ignored is gone.

### D-087 Recycle Bin overflow: refuse
Status: decided · 2026-12-04 · Owner · Closes O-033 · Amends D-071 (its open sub-question) · Related: ASSISTANT_TASKS_MODELS §10.4, §18, T10; E19; [M1_FILESYSTEM_SAFETY.md](spikes/M1_FILESYSTEM_SAFETY.md) §12

**Policy:**
- **Refuse.** Syami refuses recycling when the operation poses an unacceptable risk of Windows purging older Recycle Bin items. It explains the risk and leaves the source untouched. D-071's safe alternatives stay available: skip the item, or move it to a folder the user chooses.
- **No "proceed anyway".** There is no ordinary option to go ahead and accept the loss.
- **No making room.** Syami never deletes or empties existing Recycle Bin contents to make room.
- **Checks.** Syami checks the applicable per-drive and per-user settings and capacity where possible.

**Limits stated:**
- Windows does not reliably predict which older items it will purge: the order is undocumented, and the check and the recycle can race.
- Syami never claims that a pre-check guarantees existing items are preserved.

**Safety margin.**
- The margin that defines "unacceptable risk" is validated experimentally (E19, M4) before recycling ships.
- The 5 % or 50 MB suggested in the M1 analysis is **not** a proven safe threshold, and no value is approved yet.

**After recycling,** success is reported only when Windows confirms the item is in the Recycle Bin (T10).

### D-088 Project scope and architecture direction (M1 owner review)
Status: decided · 2026-12-04 · Owner · Amends D-059 and D-066 (wording on visual search and OCR) · Related: PRODUCT.md; ROADMAP.md; ASSISTANT_TASKS_MODELS; QUERY_ARCHITECTURE; CODING_RULES §4.6

**One complete project.**
- Syami is one complete project, and its final intended product includes every approved capability, visual search and OCR among them.
- Implementation is phased in milestones M0–M10. Release labels ("Release 1 / Release 2") are not used.
- The stability checkpoint after M5/M6 is a quality gate, not the end of the project.
- D-059's "subject to their spikes" and D-066's "subject to technical validation" mean that the spikes select the model and engine (D-080, D-081). They do not make either capability optional.

**Confirmed, as already decided:**

| Direction | Record |
|---|---|
| Plain, unambiguous searches use the deterministic planner without an LLM | D-061, D-062 |
| Simple commands and fast paths work without an LLM | D-061, D-074 |
| The LLM interprets intent and parameters. It never supplies authoritative file ids or paths: references resolve through deterministic code, and paths are grounded and validated. | D-060, D-064; ASSISTANT_TASKS_MODELS §3.3 |
| Conversation state is structured task state, not an unlimited raw transcript | D-064; ASSISTANT_TASKS_MODELS §3.5, §5.3 |
| `llama-server` is a Syami-managed child process with lifecycle, authentication and local-only access | D-072 |
| Model management needs consent, pinned revisions, integrity verification and explicit updates | D-065, D-076 |
| Core functionality is CPU-first; GPU acceleration is optional | D-067 |
| The core primitives compose into higher-level workflows | D-063, D-079 |
| Explicit contracts for task interpretation, operations, validation and execution | ASSISTANT_TASKS_MODELS §4, §7, §9, §10 |

**Made explicit by this entry:**
1. **Syami owns deterministic execution.** No generated PowerShell or shell command is ever executed, whether to change files or to launch them. File operations and launching go through Syami's own code and Windows APIs (CODING_RULES §4.6).
2. **No access-time claims.** Syami makes no claim based on access times ("last opened", "files I haven't opened") unless access-time reliability is established by a recorded experiment (D-059 deferral).
3. **Separate vector spaces.** Text and visual embeddings have separate vector-space specifications, each stating its model id, dimensions and normalisation. Today the index registry records the model id and schema version for the text space (QUERY_ARCHITECTURE §18.2); the visual space is specified in ASSISTANT_TASKS_MODELS §15.

**Review of D-055, D-058 and E12 against these decisions (2026-12-04; no record superseded):**
- **D-055 (planner v2)**
  - Consistent: the planner stays deterministic and the only producer of retrieval plans, which D-088 confirms.
  - Task workflows (D-079) do not pass through the planner, except the visible search text of D-062.
  - No amendment is needed. Its working decisions and the `Notes about Budget.xlsx` follow-up still await the owner's review at M3.
- **D-058 (S7b formats; working decision 9 is the planner vocabulary freeze)**
  - Consistent: D-066 already lifts the freeze for the image type family and age phrasing (M3).
  - D-080 and D-081 do not lift it further. Any OCR- or scan-related vocabulary ("scanned", "screenshot text") would need its own amendment with an E2 re-run.
  - The D-058 deferral list was already amended for OCR by D-066.
  - Its working decisions still await the owner's review at M3.
- **E12 (format extraction quality; the real-file run)**
  - Consistent: OCR text is measured by E21, not by E12's ≥ 95 % token-recall gate (D-081).
  - The entry's "S9" stage now means ROADMAP M9 (D-059); a note was added to E12.
  - Its four method choices still need the owner before M9.

### D-089 M2 scope: the production conversational assistant
Status: decided · 2026-12-04 · Owner (answers to Q0–Q6 of the M2 interaction review) · Amends ROADMAP (M2, M3, M5) · Related: D-060, D-061, D-072–D-074, D-077, D-078, D-082, D-084; ASSISTANT_TASKS_MODELS §2, §13, §17; EVALUATION §3.4

**M1 closed.** The M0+M1 documentation and spikes were committed locally as `074005f` on 2026-12-04, after the stale `.gitignore` entry was verified absent (D-026; not pushed).

**M2 builds the production conversational assistant:**
- the production conversational REPL, launched with `syami lockin`;
- the local `llama-server` integration with `qwen3.5:4b` (D-072, D-073), moved here from M5;
- natural-language interpretation of search, refinement, chat, help, status and out-of-scope requests;
- questions about Syami itself, answered from a deterministic capability and status registry;
- recognition of file-operation requests, with an honest reply that execution is not available yet;
- the minimal session-scoped result references that conversational refinement needs.

**It does not pull in:**
- the full result-handle system and result actions (M3);
- task execution (M4);
- task interpretation, full E18 and its tuning (M5);
- visual search, OCR, and the desktop companion.

The broader milestones are unchanged.

**LLM default gate (Q2).**
- **Data:** a development set of about 60 non-task requests, plus the file-operation requests needed to measure recognition.
- **Metrics:** request-type accuracy, the Task → Search and Search → Task rates (EVALUATION §3.4), and structured-output validity.
- **Thresholds:** those of D-082.
- **Default:** the LLM may be on by default on machines with at least 16 GB RAM only if this gate passes. On 8 GB it stays off by default (D-074), and the core works without it.
- The full E18 targets are not claimed until the complete E18 evaluation runs (M5).

**Model source (Q3).**
- The exact `qwen3.5:4b` bytes benchmarked in M1: GGUF Q4_K_M, 2,648,593,216 bytes, SHA-256 `a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50` (re-hashed locally on 2026-12-04; Ollama library `qwen3.5:4b`).
- Before downloads are implemented, the exact source and retrieval method, licence and redistribution terms, and download reliability are established and reported.
- Until then, a verified local import (by SHA-256) is supported first.
- No other Hugging Face or Ollama file is substituted.

**Mascot and startup identity (Q4, Q5):**
- **Visible by default** in supported terminals: after startup, a compact companion with subtle idle behaviour and task-aware expressions. A compact layout is preferred over a permanent multi-row strip, and must not interfere with typing, resizing or results.
- **Controls:** `/sleep` and `/wake`, and a persistent setting to change or disable the presentation, with fallbacks for unsupported terminals and non-interactive output.
- **Presentation only**, driven by genuine application events. It never controls application logic or bypasses safety.
- **Artwork:** initial sprites are hand-authored from the owner's reference, in a replaceable format. The reference and derived artwork are **not published** (nothing pushed or released) until ownership and licensing are confirmed.
- **Startup is fast and non-blocking:** the greeting "Syami locked in." and the prompt appear without waiting for the embedding model or the LLM.

**Personality and language (Q6).**
- Syami matches the user's language and register: English, Hinglish, casual Indian English. It never forces Hinglish on an English speaker.
- Personality stays out of factual errors, warnings, previews and confirmations (D-060, ASSISTANT_TASKS_MODELS §3.4).
- The clickable desktop companion stays separate from M2.

### D-090 M2 chunks 1–3: retrieval baseline, the deterministic REPL, session coordinator and services
Status: decided; checkpoint review 2026-12-04 (below) · 2026-12-04 · Related: D-084, D-089, D-075, D-076, D-077, D-039, D-057, E16; ROADMAP M2 (1)–(4), (6), (7)

**Built:**

| Part | Where |
|---|---|
| E16 dev baseline (results: E16) | `eval/run_e16_baseline.py`, `eval/syami_eval/e16_baseline.py` |
| `syami lockin`, `syami search [--json] [--broader] [--answer]` | `interface/cli.py` (`[project.scripts]`) |
| REPL: prompt_toolkit input line, Rich output, Ctrl+C rules, non-blocking start | `interface/repl.py`, `interface/console.py` |
| Rendering per D-077, `--json` schema `syami.search/1` | `interface/render.py`, `interface/json_output.py` |
| Emoji input fix (M1 findings §16) | `interface/win_input.py` |
| Structured request; deterministic router | `domain/request.py`, `application/session/router.py` |
| Session coordinator: turns, minimal result references (`R1`…), clarification answers, paging, notices | `application/session/coordinator.py` |
| Activity events (for the mascot, chunk 5) | `application/session/events.py` |
| Background lane: pausable, stoppable, yields to turns, exclusive sections | `application/session/lane.py`; checkpointed cycle in `application/documents/scheduler.py` |
| Folders (add, list, remove), status, user exclusions (add, remove) | `application/folders.py`, `application/status.py`, `application/exclusion/policy.py` |
| Thread-safe embedding-model loading (one model shared by search and the lane) | `infrastructure/embedding/embedder.py` |
| Schema migration 6: `scan_scopes.display_path` | `infrastructure/database/migrations.py` |
| Dependencies declared and pinned: `rich`, `prompt_toolkit` 3.0.53, `wcwidth` 0.9.5 (the pure-Python wheel, pinned by URL), `certifi` | `pyproject.toml`, `uv.lock` |

**Working decisions** (low risk; each a small change if reversed):
1. **Results are paged 10 at a time;** `more` shows the next page, and numbering stays global within a result set.
2. **The results table shows each file's folder relative to the indexed folder it is in,** as a breadcrumb (`Documents › College › NLP`) that wraps between parts. `details <n>` shows the exact path. Columns hide in the order match, then date, then type, at widths below 100, 76 and 56.
3. **Folders do not overlap.** Adding a folder inside, or containing, one already indexed is refused with the reason. Every file then belongs to one folder, and removing a folder is unambiguous.
4. **Removing a folder** tombstones its rows, deletes their vectors, then deletes the rows (D-039's path); the files are never touched. A vector deletion that fails leaves the tombstone for the reconciler; the folder stays disabled until its last row is gone. Re-adding it meanwhile is refused.
5. **`/exclude add`** takes an existing folder, an existing file, or a name pattern with `*`/`?` and no separator. A path that does not exist is refused rather than guessed. Exclusion changes and new folders trigger a background scan.
6. **Router word list** (ASSISTANT_TASKS_MODELS §2 working default): a leading action word (move, copy, delete, rename, organise, sort, clean up, create or make a folder, undo, find duplicates) is a file-operation request, answered honestly that execution is not available yet. "copy of …" and words like "open source" stay searches. `open <n>` and `show <n> in explorer` are recognised and answered as arriving in M3 (D-083). Everything else is a plain search.
7. **Input history is kept in memory for the session only** (D-064: requests are not stored).
8. **Ctrl+C** follows D-077. A command that changes Syami's own data (adding or removing a folder or an exclusion) runs to completion even if Ctrl+C is pressed, because it is short and must not stop half-way.
9. **The background lane** runs a cycle at start, when triggered, and every 30 minutes (the scheduler's existing interval). It yields to the user's turn at every checkpoint: before each folder's scan and between processing batches of 10. A single folder scan or batch is not interrupted.
10. **`syami lockin` refuses to run without an interactive terminal** and points to `syami search --json`.

**Tests** (84 new; 794 in total, all passing):
- the router, the lane, the scheduler checkpoint, and the emoji input fix with recorded console events;
- the session end to end on a real index: references, paging, clarification answers, broader search, honest replies, activity events, folders with overlap refusal and row and vector removal, exclusions, status, JSON keys in every state;
- rendering at 40, 60 and 100 columns, with bracketed and non-Latin names shown literally;
- UTF-8 redirected output, the CLI, and the REPL loop including both Ctrl+C rules;
- the real background lane indexing a folder added in the session.

A manual run of `syami lockin` in a Windows pseudoconsole (ConPTY) showed the greeting at once, the emoji typed intact, paging, details and status.

**Checkpoint review (2026-12-04, owner request).** Each working decision classified. None changes an approved decision, so the recommended defaults were adopted without separate approval:

| # | Decision | Affects | Outcome |
|---|---|---|---|
| 1 | Paging 10 results | UX | Kept |
| 2 | Relative folder breadcrumb; column hiding order | UX | Kept |
| 3 | Folders may not overlap | Architecture: every file belongs to one folder, so removal is unambiguous | Kept. Overlap would need ownership rules for shared files; reconsidered only with a need. |
| 4 | Removal: tombstone → vectors → rows; files untouched | Safety (index consistency; D-039) | Kept, with correction A below |
| 5 | `/exclude add` refuses a path that does not exist | Safety: nothing is guessed | Kept |
| 6 | Router action-word list | Architecture boundary (D-061); UX | Kept. Measured by the M2 gate's Task → Search and Search → Task rates (EVALUATION §3.5). |
| 7 | Input history in memory only | Privacy (D-064) | Kept; required by D-064 |
| 8 | Data-changing commands finish despite Ctrl+C | Safety | Kept |
| 9 | Lane interval 30 minutes; yields between steps | Resources; UX | Kept |
| 10 | `syami lockin` needs a terminal | UX | Kept |

**Corrections made in this review:**
- **A. A removed folder could come back.**
  - The scheduler read the list of enabled folders once per cycle. A folder removed while the cycle waited at a checkpoint (the lane's exclusive section) was still scanned afterwards, and `index_directory` re-created its scope: the folder and its files returned to the index.
  - The scheduler now re-checks that a folder is still enabled after each checkpoint, before scanning it.
  - The regression test (`tests/integration/test_folder_consistency.py`) reproduces the old behaviour as a failure.
  - **Waiting for a running scan is itself safe.** The scan finishes and commits; removal then tombstones and deletes every row, including any the scan just added. Processing never claims tombstoned rows, and a rebuild drops rows that have gone. Interrupting the scan instead would leave a partial scan to reconcile, so waiting is kept. The prompt now says it is waiting for background indexing to reach a safe point.
- **B. Folder display paths.**
  - New folders are stored with their spelling on disk: Windows reports a folder's true casing for an existing path, even one typed in lower case.
  - Folders scanned before M2 (no stored spelling) are shown with their current spelling on disk while the folder exists. Otherwise the spelling recorded for one of their files at the last scan is used.
  - A resolved path is accepted only when it differs by casing alone, so a junction or link is never shown as its target.
  - Scans that create a folder record its spelling too.

**Limitations:**
- A folder scan that is already running finishes before a turn or an exclusive section proceeds; on a very large folder, removal waits for it.
- The legacy console (`conhost.exe`) was not checked (D-075).
- Not built yet (M2 chunks 4–8): the model manager, the mascot, the LLM runtime and the interpreter.

### D-091 M2 chunk 4: the model manager, local import with SHA-256 verification, and model provenance
Status: decided for import (working decisions open to review); download source settled by D-092 (local import only for now) · 2026-12-04 · Related: D-065, D-072, D-073, D-076, D-089 (Q3), P-006; ASSISTANT_TASKS_MODELS §13

**Built:**
- **The catalog** (`application/models/catalog.json`; types and validation in `domain/model_catalog.py`). A versioned file shipped with Syami; every file is pinned by relative path, size and SHA-256. Two entries:
  - `all-minilm-l6-v2`: 11 files, 91.6 MB;
  - `qwen3.5-4b-q4km`: 1 file, 2,648,593,216 bytes.

  Malformed entries are refused: unsafe paths, bad hashes, duplicate ids.
- **The store** (`infrastructure/models/store.py`): `models/<id>/<revision>/` under the data root, plus `manifest.json`.
  - Import resolves the files and checks sizes first, then checks disk space with a 100 MB margin.
  - It copies into a private staging folder while hashing the bytes written, and moves the folder into place only when every hash matches. Only then is the manifest written, switched atomically.
  - A mismatch, error or cancellation removes the staging folder. Folders left by an interrupted import are removed at the next start.
  - The source is never changed, and no network is used (tested with sockets blocked).
- **The manager** (`application/models/manager.py`):
  - lists catalog models with their state (installed and verified, found on this computer, or not installed);
  - plans an import, showing the consent details of §13.2 before anything is copied;
  - imports, verifies and removes models; cancellation stops at the next 8 MB chunk.
  - Known local copies are found in the Hugging Face cache (by repository and revision) and in Ollama's store (by blob digest). They are unverified until import checks every hash.
- **The session and the command line:**
  - `/models`, `/models import <model> [path]`, `/models verify [model]`, `/models remove <model>`;
  - import and removal ask first, and only an explicit yes (also "haan") confirms; any other request drops the question;
  - a progress bar, and Ctrl+C cancels cleanly;
  - `syami models list|import|verify|remove [--yes]` for set-up and scripts.
- **The embedding model loads from Syami's verified copy when it is installed** (`source = "store"`); otherwise it loads from the Hugging Face cache, as before (`"cache"`, shown in `/status` as not verified by Syami).
  - The model id stays `all-MiniLM-L6-v2`, so no separate-index rebuild is triggered (D-050).
  - The store copy and the cache copy produced identical embeddings (tested).

**Provenance (Q3), established 2026-12-04:**
- **all-MiniLM-L6-v2:** Hugging Face `sentence-transformers/all-MiniLM-L6-v2` at revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, Apache-2.0.
  - All 11 local files matched the upstream revision: `model.safetensors` by its SHA-256, the others by their git blob ids.
  - Their SHA-256 values are pinned in the catalog.
  - An official, documented, content-addressed source: suitable for a future download.
- **qwen3.5:4b, the bytes measured in M1:**
  - **Exact source:** the model layer of Ollama's library model `qwen3.5:4b`. The manifest also lists a vision projector, a template, a licence and parameters, which Syami does not need. The layer's digest is the GGUF's SHA-256: `a9d0a3e1…2ac50`, 2,648,593,216 bytes, re-hashed locally.
  - **Retrieval method:** `GET https://registry.ollama.ai/v2/library/qwen3.5/blobs/sha256:<digest>`, an OCI-distribution-style registry API.
    - On 2026-12-04 it answered 200 with the exact length.
    - It honours HTTP range requests (206), so a download could resume. The first bytes read "GGUF".
    - Being content-addressed, any download can be verified by its SHA-256.
  - **Licence:** Apache-2.0, on Qwen's model card (`Qwen/Qwen3.5-4B`, not gated) and in the manifest's licence layer (the Apache-2.0 text). Apache-2.0 allows redistribution with the licence and notices.
  - **No alternative with the same bytes:** Qwen publishes the original weights for this model but no GGUF. Other GGUFs are different quantisations, and would need re-measuring (E17).
  - **Reliability concern:** the registry is Ollama's service API, not a documented public download service with stated terms for third-party clients. A tag can be moved (Syami pins the digest, so that alone is harmless), and a blob could disappear.

**Open for the owner (O-034, new; resolved 2026-12-04 by D-092: option (c), local import only for now):** where Syami downloads `qwen3.5:4b` from, once downloads are built. The options:
- **(a)** Ollama's registry by digest, accepting that its terms for third-party clients are undocumented;
- **(b)** a copy the owner publishes, for example an owner-controlled release or repository with the licence and notices; Apache-2.0 allows this, and the bytes stay identical by hash;
- **(c)** local import only, for now (the current state).

Until decided, Syami imports only. Nothing is downloaded.

**Working decisions** (small, reversible):
1. Import copies into the store; it never links or uses the source in place (a source can change or be deleted).
2. Installed models are checked cheaply before loading (every file present, with its size) and fully re-hashed on demand (`/models verify`), as ASSISTANT_TASKS_MODELS §13.2's working default already says.
3. `qwen3.5-4b-q4km` is imported without its vision projector (`llama-server` does not load it; M1).
4. The `llama-server` binaries join the catalog with the runtime (M2 chunk 6), pinned the same way (D-072).

### D-092 Model downloads: local import only for now
Status: decided · 2026-12-04 · Owner · Closes O-034 · Related: D-065, D-089 (Q3), D-091; ASSISTANT_TASKS_MODELS §13.2

- **Decision (option C):** models reach Syami only by verified local import for now. No download is implemented: not from Ollama's registry, and not from a self-hosted copy.
- **Not a change of direction:** model downloads remain part of the product vision (D-065). Adding one later needs a new decision that names the source, after its terms and reliability are established (the evidence for `qwen3.5:4b` is in D-091).
- **Structure kept ready:** a future download must reuse the same path as import. That means:
  - a catalog entry with pinned files;
  - consent details before anything starts;
  - a staging folder, with every byte hashed against the catalog;
  - installation only on a full match, and removal of anything half-done.

  Only the byte source changes, from a local file to a resumable HTTPS download verified with `certifi` (D-076). The catalog's `source` block already records where each model comes from.
- **Consequence for M2:** the local language model (chunks 6 and 7) is installed by `syami models import qwen3.5-4b-q4km [path]`. Without a path, that is the copy found in Ollama's store. A machine without a local copy cannot use the assistant until it has one; search and every other feature work without it (D-074).

### D-093 M2 chunk 5: the mascot companion
Status: decided for implementation; working decisions open to owner review · 2026-12-04 · Related: D-060, D-075, D-077, D-084, D-089 (Q4, Q5), D-090; ASSISTANT_TASKS_MODELS §17.1; ROADMAP M2 (8)

**Built** (`interface/mascot/`):

| Part | Where |
|---|---|
| Sprite sheet in a replaceable text-grid format (`syami-sprites 1`: palette, frames, animations), validated line by line | `sprites.txt`, `sprites.py` |
| Pure state machine with an injected clock: expressions from activity events and key presses only | `state.py` |
| Layouts (compact strip, start-up banner), half-block and ASCII styles, Rich and prompt_toolkit adapters | `view.py` |
| Terminal integration: bottom toolbar, progress strip, wake animation, `/sleep`, `/wake`, `/mascot`, failure isolation | `companion.py` |
| Persistent setting (`settings.json` in Syami's data folder, key `mascot`) | `settings.py` |

**The artwork.** Two sets were hand-authored from the owner's approved reference, using its palette (`#0B0814`, `#6B46C1`, `#A855F7`, `#D8B4FE`, `#FFB143`) plus the reference's white eye shine and pale flame core (`#FFFFFF`, `#FFE3A3`):
- `mini`: the head (horns, crest, eyes with shine, snout, flame), 12×4 pixels = 2 terminal rows; 11 frames.
- `full`: the seated drake (horns, crest, big eyes, snout, flame, wings, belly plate, tail, feet), 28×22 pixels = 11 rows; 5 frames (idle, blink, half-open, asleep, happy).

The artwork is not published (D-089): nothing is pushed.

**Expressions and their events.** The mascot only subscribes to `SessionCoordinator.events`; it calls no service.

| Expression | Driven by |
|---|---|
| Startup | `STARTING` (published at the start of `start()`) and the wake animation |
| Idle | `IDLE`; blinks and breathes |
| Searching | `SEARCHING` (searches, answers, `/broader`) |
| Processing | `WORKING` (commands) |
| Reading | the background lane's `INDEXING` |
| File operations | **new** `FILE_OPERATION`: approving a model import or removal (copying into, or deleting from, Syami's store); M4's task engine will publish it for real file operations |
| Success, Error | `SUCCESS`, `ERROR` at the end of a turn, shown for 2 s |
| Off-topic | **new** `OFF_TOPIC`, published when an `OUT_OF_SCOPE` request is answered. Nothing produces that request until the interpreter (chunk 7); the reply is plain (`out_of_scope`) |
| Sleeping | `/sleep`, or 2 minutes without a key or a turn |

Priority, highest first: asleep on request, the running turn, the last outcome (2 s), dozing, reading, idle.

**Working decisions** (low risk; each a small change if reversed):
1. **Compact companion = prompt_toolkit's bottom toolbar, two rows.** The face is beside "Syami · <state>" and a hint or background line. The toolbar exists only while the prompt is active and is erased when it finishes, so nothing reaches the scrollback. During a turn, the same two rows replace the spinner (transient). Terminals under 12 rows get one line; narrow ones get plain text, then nothing.
2. **Start-up banner** as in the reference's start-up preview: the face beside the wordmark, tagline and greeting.
   - `compact` (the default) draws the 2-row face, so the banner is exactly as tall as before;
   - `full` draws the 11-row sprite where it fits (at least 54 columns and 17 rows), else falls back to compact;
   - the wake animation lasts 0.75 s and any key or Ctrl+C skips it; the key is left for the input line (`msvcrt.kbhit`);
   - `coordinator.start()` runs on its own thread meanwhile, so neither waits for the other.
3. **Setting:** `/mascot full|compact|off` and `/mascot blocks|ascii|auto`, saved to `settings.json` (merged, written atomically; an unreadable file gives the defaults). `/sleep` and `/wake` last for the session. The interface answers all three; the router and coordinator are unchanged.
4. **Fallbacks.**
   - Half blocks need a terminal, 256 or true colour, UTF-8 output, no legacy console and no `NO_COLOR`; otherwise a two-line ASCII face is used.
   - A missing or invalid sheet is logged once and gives the ASCII faces.
   - Non-interactive output and `--json` have no mascot.
   - Any drawing exception turns the mascot off for the session (logged) and the plain banner and spinner are used.
5. **CPU:** the animator runs on the input line's event loop and sleeps until the next frame, the end of an outcome, or dozing. While asleep it waits for an event or a key. The idle cycle redraws about once a second (7 frames in 7.8 s).
6. **Lane correction:** a lane paused by the user mid-cycle now publishes background `IDLE`, outside its lock, so the mascot stops showing "reading". Resuming publishes `INDEXING` as before.

**Tests** (131 new; 953 in total):
- the sheet format and its errors; the shipped artwork's completeness, sizes and palette;
- the state machine's priorities and timers;
- layouts at widths 0–200 and heights 1–2, and ASCII purity; every block glyph is one cell (Rich and wcwidth);
- capability fallbacks (no colour, 16 colours, legacy console, `NO_COLOR`, cp1252, no terminal, missing artwork);
- the setting (round trip, other keys kept, corrupt file, unsavable file);
- the commands, and the wake animation's timing, key skip and Ctrl+C;
- expressions from a real session's events, and events published from another thread;
- the toolbar under resizes, and keys waking a dozing Syami through a real prompt;
- progress strips, and the REPL end to end with the mascot;
- a failed start unsubscribing, and the lane's pause event.

**Real terminal check** (Windows Terminal, true colour, 120×30, a throwaway `SYAMI_HOME`, the real `run_repl` driven through prompt_toolkit's own loop, window captures):
- the wake frame, the compact and full banners, the idle and "done ✦" toolbar, and the asleep face with "zZ" beside a running search's progress;
- the toolbar redrawn after the window was narrowed to about 47 columns and widened again.

**Limitations:**
- The legacy console (`conhost.exe`) was not checked (chunk 8). Rich reports it as legacy, which selects the ASCII face.
- Half-block characters are "ambiguous width" in Unicode; a terminal set to draw ambiguous characters wide would misalign the face (Windows Terminal draws them narrow).
- The bottom toolbar sits on the window's last rows, not directly under the input line (prompt_toolkit's layout). During a turn, the strip appears under the output instead.
- The idle animation keeps a light redraw (about 1 per second) until Syami dozes after 2 minutes.

**For the owner's review** (not changed without agreement):
- ASSISTANT_TASKS_MODELS §17.1 lists the expression events as "starting, idle, searching, interpreting, indexing, success, error, off-topic". This chunk adds `file_operation`; `interpreting` arrives with chunk 7.
- Whether the `full` sprite should also be offered as a larger companion (it is start-up only, per "no six permanent rows").

---

### D-094 Workspaces, onboarding, exclusion tiers, safe traversal, and the mascot redesign

Status: the owner's decisions are **decided**; the design is **proposed** (items marked ⚑ await approval) · 2026-12-04 · Related: D-020, D-049, D-051, D-089, D-090, D-093; ASSISTANT_TASKS_MODELS §17.1–§17.2; ROADMAP M2.

**Owner decisions (2026-12-04):**
1. **Onboarding.** On a first `syami lockin` with no index, Syami guides the choice of what to index: the entire laptop (accessible user files, with safe defaults and visible exclusions), specific folders (a native Windows folder picker), or common locations (Documents, Downloads, Desktop, Pictures and similar). It shows the locations and exclusions and asks for confirmation. It never crawls Windows or the whole system drive.
2. **Named workspaces.** The user can add indexes at any time. Each has a user-chosen name and several folder roots, persists across sessions, can be selected as the active workspace, and shows its status. A folder may belong to several workspaces. The underlying metadata, extraction and embeddings are shared, with no duplicate indexing. Removing a workspace never deletes user files and never harms another workspace.
3. **Returning sessions.** Syami remembers and shows the active workspace. `/workspaces` creates, switches, inspects and removes workspaces, through an interactive picker if it is reliable, with command shortcuts kept.
4. **Search scope.** The default scope is the active workspace. Searching all workspaces must be asked for explicitly (`/search all`, or plain words). A search is never silently broadened.
5. **Recursive.** A selected folder includes all its nested subfolders.
6. **Exclusions.**
   - Two levels: global and per workspace. Each can name a folder, a file or a pattern.
   - `/exclusions` shows, adds and removes rules, and explains why a path is excluded.
   - Mandatory safety exclusions are never overridden.
   - Rules are path-aware and configurable. Hidden folders, source projects, OneDrive and profile folders are not excluded wholesale.
7. **Switching.** Switching workspace never cancels or restarts background indexing. Interactive requests come first.
8. **Mascot redesign.** It supersedes D-089/D-093's presentation:
   - One larger, simplified dragon at start-up, true to the original reference.
   - During conversation, one small mascot tied to the current response.
   - No permanent footer or toolbar, no roaming, and no click behaviour.
   - Hide and restore with `/mascot sleep` and `/mascot wake`. No repeated graphics in the scrollback.
   - The artwork stays private.
9. **Priority.** A working, usable Syami soon. Documentation supports the implementation.

**Review findings** (verified against commit `7909b29`).

Existing capabilities that suit the design:
- One `documents` row per path (`UNIQUE`) and one active LanceDB index, so workspaces can share all extracted and embedded data.
- `scan_scopes` hold the indexed folders, which never overlap: adding a folder inside, or containing, another is refused. Each document has one `scope_id`.
- The scanner walks `os.walk` top-down and prunes excluded folders:
  - unreadable folders and files are reported, and the rows under them are kept (D-020);
  - a deletion is confirmed by `stat`, and moves are matched by NTFS file ID;
  - newly excluded files are removed at the next scan;
  - new files are found at the next cycle (start-up, `/scan`, a folder add, or every 30 min). There is no file watcher.
- Folder filters resolve to a SQLite document-ID set, passed to LanceDB as `document_id IN`, and admission re-checks every row (D-049).
- The lane yields to turns, a pause or an exclusive section at checkpoints between steps. A whole folder scan is one step.
- tkinter 8.6.15 ships with the interpreter (standard library). prompt_toolkit 3.0.53 provides `choice()` and `erase_when_done`.

Defects:
- **T1 Junctions are followed.** `os.walk(followlinks=False)` skips symbolic links but enters junctions, for which `islink` is False. A self-referencing junction recursed 50 levels before the test stopped it. Directory symbolic links are skipped silently.
- **T2 File symbolic links** are recorded under their resolved target, which may lie outside the root.
- **T3 Cloud-only files would be downloaded.** The scan hashes each new document file and processing extracts it; both open the file, which makes OneDrive download it. No attribute check exists.
- **T4 One transaction per scan, with no checkpoint inside it.** A large root holds the write lock and blocks pausing and yielding for the whole walk, and any failure rolls back the whole scan.
- **T5 No mandatory tier.** Every default rule can be switched off, including system folders, application data and secrets. Syami's own data folder is excluded only when it lies under `%LOCALAPPDATA%`.
- **T6 A scan with any unreadable path ends "failed".** On a whole user profile it would always show as failed.
- **T7 Gaps for broad scans:**
  - `Windows.old`, `$WINDOWS.~BT`, `Recovery`, `Config.Msi`, `PerfLogs`;
  - profile caches: `.cache`, `.npm`, `.nuget\packages`, `.cargo`, `.rustup`, `.m2\repository`, conda `pkgs`;
  - `steamapps`;
  - `Thumbs.db` and `desktop.ini`.

Mascot spike (Windows Terminal, scratch script). A 2-row mascot and status line inside the live prompt, with `erase_when_done` and the input echoed as plain text, left no mascot copies in the scrollback over two turns.

**Proposed design** (working; ⚑ marks an approval item).
- **Data model** (migration 7):
  - Tables: `workspaces(id, name UNIQUE COLLATE NOCASE, created_at)` and `workspace_roots(workspace_id, path_key, display_path)`.
  - `user_exclusions.workspace_id`, where NULL means global (the table is rebuilt for the new uniqueness rule), and `meta.active_workspace`.
  - `scan_scopes` become internal: the minimal non-overlapping set of folders covering every workspace root.
  - A root inside an existing scope scans nothing new. A containing root merges the nested scopes by re-pointing their rows, with nothing reprocessed.
  - Removing a workspace deletes only the rows that no remaining root covers, through the existing tombstone path.
- **Migration.**
  - Existing folders become one workspace, "My folders" ⚑, which is made active.
  - Existing own exclusions become global.
  - Nothing is re-indexed and the vectors are untouched.
- **Scope.**
  - A workspace is its roots minus its exclusions. That resolves in SQLite to a document-ID set, passed to LanceDB and re-checked at admission. There is no filter when the workspace covers every indexed file.
  - Very large ID sets are measured during implementation; the fallback is to over-fetch and filter at admission.
  - `/search all <query>` and explicit phrases ("in all workspaces") search everything.
  - A search with no results may offer to search all, never run it. The results header names the workspace.
- **Exclusion tiers.**
  - **Mandatory:** cannot be switched off, and a root inside one is refused:
    - Windows, both Program Files folders, ProgramData;
    - `%APPDATA%` and `%LOCALAPPDATA%` (which hold Temp and browser caches), and Syami's data folder;
    - the Recycle Bin, System Volume Information, `Windows.old`, `$WINDOWS.~BT`/`~WS`, `Recovery`, `Config.Msi`, `PerfLogs`;
    - paging and hibernation files;
    - credential folders and key files ⚑.
  - **Defaults:** on, and can be switched off: the existing development and generated rules plus T7.
  - **Yours:** global or per workspace.
  - A workspace exclusion hides matching files from that workspace. The scan skips a path only when every workspace that includes it excludes it ⚑.
  - `/exclusions why <path>` names the rule and its reason.
- **Traversal:**
  - never enter junctions, symbolic links or other reparse-point folders (counted as "linked folders skipped"); skip file symbolic links;
  - remember visited folder IDs;
  - cloud-only files (`RECALL_ON_DATA_ACCESS`, `RECALL_ON_OPEN`, `OFFLINE`) are recorded from metadata only and never opened;
  - a checkpoint and commit about every 500 entries;
  - a root's first scan inserts new files in batches, so search works while indexing runs;
  - the status reads "completed, N folders unreadable", not "failed".
- **Concurrency:**
  - Switching writes one `meta` value, and the lane is unaffected.
  - Scan checkpoints let turns run promptly.
  - Pending processing takes the active workspace's files first.
  - A search during indexing says the workspace is still being indexed.
- **Onboarding and commands.**
  - First run: an inline choice of Entire laptop (the user folder ⚑) / Specific folders (the Windows folder dialog through tkinter, with typing the path as fallback) / Common locations (pick by number) / Skip.
  - Then a name, then a summary to confirm: roots, mandatory and default exclusions, and the cloud-only note.
  - Returning: the banner, then "Workspace: <name> · <files> · indexing n%".
  - `/workspaces`: an interactive `choice()` to switch, create, inspect or remove (removal confirmed). Shortcuts: `/workspaces use|new|info|remove <name>`.
  - `/folders` manages the active workspace's roots.
  - `/exclusions list|add|remove|on|off|why`, and `/search all <query>`.
- **Mascot:**
  - A simplified start-up dragon, about 20×16 pixels in 8 rows, redrawn from the reference ⚑ (the image is needed again; it is not in the repository).
  - In conversation, a 2-row head with a status line in the live prompt region, erased on Enter, plus a transient strip during a turn.
  - Expressions: idle, working, success, error and asleep.
  - `/mascot sleep|wake` is persisted; `/sleep` and `/wake` remain as aliases.
  - The `full`, `compact` and `off` modes and the bottom toolbar are removed. The ASCII fallback, the sprite format, the state machine, the events and most tests are reused.
- **Sequence** ⚑:
  - A: safe traversal and exclusion tiers;
  - B: workspace data model, scope and service;
  - C: onboarding and commands;
  - D: the mascot redesign (independent; it needs the reference);
  - then the former chunk 6 (`llama-server`), the interpreter and gate, and hardening.

**Owner approval (2026-12-04):** the design is approved, with these refinements.
1. The broad option is named **"My user files"**: the profile folder, with other fixed drives offered as optional additions.
2. The mandatory tier includes credential folders, private-key files and `.env` files. `.env.example` stays indexable. `/exclusions` shows every rule and its reason.
3. Workspace exclusions are approved as proposed. A change to an exclusion reconciles the indexed data without removing data another workspace needs.
4. Existing folders migrate to "My folders", with no rebuild.
5. The order is A → B → C. The mascot redesign (D) is not a prerequisite for the LLM runtime.
6. The reference image is kept, git-ignored, at the repository root (`Syami-Mascot.jpeg`). Its reaction sheet is guidance, not a required list of expressions.

Requirements:
- prove that inspecting a cloud-only file does not hydrate it;
- scans yield and stop between batches;
- workspace membership stays separate from file records;
- regression tests for junction loops, symlinks, placeholders, exclusion precedence, and concurrent indexing and search.

**Step A built (2026-12-04): safe traversal and exclusion tiers.**
- **Scanner** (`infrastructure/filesystem/scanner.py`): a `scandir` walk.
  - Never enters name-surrogate reparse points (junctions, mount points, symbolic links) and skips file links.
  - Walks each folder identity once.
  - Keeps files under the chosen root, spelled as on disk.
- **Cloud-only files** (`infrastructure/filesystem/cloud.py`):
  - Recorded from directory-listing metadata only: `metadata_only`/`cloud_only`, never hashed or queued.
  - `calculate_file_hash` and `DocumentProcessingService.prepare` refuse a placeholder (`CloudOnlyFile`) before opening it. Processing treats that as "unavailable" (retried hourly, no attempt used).
  - A placeholder that becomes local is hashed and queued at the next scan.
  - An indexed file freed to the cloud keeps its rows until it changes; then they go stale.
- **Batches:** `index_directory` commits about every 0.5 s or 500 files and calls the lane's checkpoint there.
  - After the checkpoint it re-reads the exclusions, and stops if its folder was removed meanwhile.
  - A stop keeps committed batches and deletes nothing.
  - A folder's first scan inserts files batch by batch.
  - `scan_sessions.outcome` (migration 7) is completed, unreadable, stopped or failed. A walk with unreadable paths completes as `unreadable`.
- **Tiers** (`application/exclusion/policy.py`):
  - **Mandatory:** credentials, keys and `.env` (`.env.example`/`.sample`/`.template` stay indexable); `$Recycle.Bin` and System Volume Information; drive-root Windows, Program Files, ProgramData, Windows.old, `$WINDOWS.~BT`/`~WS`, Recovery, Config.Msi, PerfLogs; paging and dump files; `%APPDATA%`, `%LOCALAPPDATA%`, `%PROGRAMDATA%`; and the Syami home. A stored "off" setting is ignored.
  - **New defaults:** package caches, `steamapps`, `Thumbs.db`/`desktop.ini`.
  - Adding a folder inside a mandatory area, or the system drive itself, is refused.
  - Tests point `LOCALAPPDATA` and `APPDATA` at per-test folders, since pytest's temporary folders live under `%LOCALAPPDATA%\Temp`.
- **OneDrive proof** (this laptop, counts only, a throwaway index): before and after a full scan of the OneDrive folder, all 26 cloud-only files kept their cloud attribute and 0 allocated bytes. None was hashed or queued, and direct hash attempts were refused before opening. Listing a folder whose own contents are cloud-only may still fetch the names, never the content.
- **Tests:** 983 passed and 1 skipped (creating symbolic links needs Developer Mode; link detection is unit-tested with reparse tags). New: `test_traversal_safety.py`, `test_exclusion_tiers.py`, `test_scan_lane_concurrency.py`. pyrefly: 55, the baseline.

**Steps B and C built (2026-12-04): workspaces, scoped search, onboarding.**
- **Data** (migration 8):
  - `workspaces`, `workspace_roots`, `user_exclusions.workspace_id` (table rebuilt; unique per workspace).
  - Existing folders became "My folders" (active), with rows and vectors untouched. A session also adopts folders made outside one (tools), the same way.
- **Service** (`application/workspaces.py`):
  - Create, rename, add or remove roots, remove, and switch (`meta.active_workspace`).
  - `sync_scan_scopes` keeps the scanned folders as the minimal cover. Nested folders are folded in by re-pointing their rows (no re-indexing). Only rows no root covers are deleted, through the tombstone path, and only on an explicit removal. The lane's self-healing pass at the start of each cycle only adds and merges.
- **Exclusion precedence:**
  - A workspace rule excludes at scan time only when every covering workspace excludes the path.
  - A folder holding another workspace's root is never pruned.
  - Global rules apply everywhere, and mandatory rules first.
- **Scope:**
  - `SearchCoordinator(workspace=…)` adds an unlabelled hard item: a SQLite predicate (roots minus the workspace's exclusions), a LanceDB `document_id IN` prefilter (none when the workspace covers every file) and the admission check.
  - The scope survives clarification answers and `/broader`.
  - `/search all`, "… in all workspaces", and `syami search --all` search everything. No results with other workspaces present offers `/search all` and never runs it.
  - Processing claims the active workspace's files first.
- **Commands:**
  - `/workspaces [list|use|new|info|rename|remove]` (removal asks first); `/folders` (the active workspace's roots).
  - `/exclusions add [-w]`, `why <path>`, `on|off`, `remove`; `/search all`.
- **Onboarding and pickers** (`interface/onboarding.py`, the real terminal only):
  - First run: My user files (profile; other fixed drives optional) / Specific folders (the native folder window: tkinter's Explorer-style dialog, with a typed fallback) / Common locations (`SHGetKnownFolderPath`, follows OneDrive redirection) / Not now. Then a name, and a summary of what is always or by default left out, plus the cloud note, before "Start indexing?".
  - Arrow-key `choice()` menus for `/workspaces`, `/folders add` (no path), and `/exclusions add` (every workspace or only this one).
  - The start-up line names the active workspace.
- **Fixed on the way:**
  - A race in `ensure_registry` (`INSERT OR IGNORE`).
  - A LanceDB full-text-index commit conflict when a first search and the first processing open a new index together. The live check found it: the search crashed. The other writer's index is now accepted, and a real failure becomes "unavailable".
- **Live check** (Windows Terminal, `cli.main(["lockin"])`, keys written to the console input buffer, a throwaway profile folder): onboarding, the summary, the workspace line, a scoped search header, the folder window, `/workspaces new`, a College-scoped search, `/search all`, the menu, `/exclusions why .env`. No errors in the log.
- **Tests:** 1012 passed, 1 skipped. New: `test_workspaces.py`, `test_onboarding.py`, `test_lancedb_fts_race.py`. pyrefly: 55.
- **Noted, not changed:** a one-word generic query ("notes") plans as empty and returns nothing. That is existing planner behaviour, unrelated to workspaces.

**Superseded:**
- D-089/D-093's companion layout and modes;
- D-090's "folders do not overlap" rule as a user-facing rule (it remains internal to scan scopes);
- the ability to switch off system and secret rules (D-051), once the mandatory tier is approved.

---

### D-095 M2 (9): the `llama-server` runtime adapter

Status: built; working decisions open to owner review · 2026-12-05 · Related: D-072, D-073, D-074, D-084, D-092; ASSISTANT_TASKS_MODELS §13.3, §14

**Built:**
- **`infrastructure/llm/process.py`.** The server starts **suspended**, is assigned to a kill-on-close Job Object, and only then is resumed. It cannot run or spawn anything before it is bound (the M1 spike assigned the job after the start).
- **`infrastructure/llm/llama_server.py`.** The lifecycle runs start → `/health` → warm-up → requests → stop, with typed `StartFailed`, `ServerCrashed`, `RequestFailed` and `RequestTimeout`.
  - **Network:** `127.0.0.1` only, a fresh hex API key per start, a free port with retry when the bind fails, and HTTP that bypasses proxy settings.
  - **Flags:** `-c 4096 -np 1 --no-webui --reasoning off --offline`. On the CPU, `--no-repack`; on a GPU, `--device <name> -ngl 99 --load-mode none`.
  - **Logs:** the server's output is kept in memory only.
- **`infrastructure/llm/devices.py`.** The device comes from `--list-devices`, chosen by name and free memory. Automatic choice takes an NVIDIA GPU, or the CPU; it never goes by enumeration order.
- **`application/llm/runtime.py` and `settings.py`.** The model loads on demand and warms up. One restart and retry after a crash during a request. Idle unload. A memory check against the catalog estimate (declined with the figures, labelled as estimates). Off by default at 8 GB or less (D-074), and no loading during indexing on such machines (D-084).
- **Catalog.** `llama-cpp-b12774-cpu` (23 files, 46.9 MB) and `llama-cpp-b12774-vulkan` (24 files, 89.8 MB), capability `runtime`.
  - Each file is pinned by size and SHA-256, taken from inside the M1 release zips. The zips' SHA-256 still match the digests GitHub published at download (recorded in M1).
  - Installed by local import of the extracted folder (D-092); `llama-server.exe` is used from Syami's verified store copy.
- **Session.** `/llm [status|on|off|test|unload]`; `/status` gains a "Language model" line; the server stops at shutdown. `/llm on` on an 8 GB machine shows the D-074 warning and asks first.

**Working decisions (open to owner review):**
- The idle unload is **10 minutes** until E22 measures it (D-084 leaves it unset). It is configurable in `settings.json` under `llm.idle_minutes`.
- Automatic device choice is NVIDIA only. Any other GPU is used only when named in `llm.device`.
- The GPU needs the model's VRAM estimate plus 512 MB free; host memory with GPU offload is estimated at 1 GB (M1: 0.9 GB).
- Enabled by default above 8 GB once installed (ASSISTANT_TASKS_MODELS §14's working default).

**Live evidence** (this laptop, 23.7 GB RAM, RTX 4050 6 GB; a throwaway home with all three verified imports):

| | Self-test, load to ready | Warm request (structured) | Memory |
|---|---|---|---|
| GPU (auto chose the RTX 4050, not the Intel `Vulkan0`) | 8.0 s | 0.55 s | 2.8 GB VRAM |
| CPU (`llm.device` = cpu) | 2.8 s | 0.78 s | — |

- A missing key gets 401, and the server listens only on `127.0.0.1`.
- A taken port is retried on another.
- After shutdown, no `llama-server` process remains and the GPU memory is back to 0.
- **Real Windows Terminal session** (`syami lockin`, the verified imports, keys typed into the console): `/llm status`, `/llm on`, `/llm test` (passed on the RTX 4050: 7.8 s to ready including the device listing, 0.5 s per request), `/status` and `/llm off` (one server process and 2.8 GB of VRAM while loaded; none and 0 after `/llm off`, and after quitting). `/llm test` while off gives the plain reason.
- **Distribution requirement, not a development blocker:** llama.cpp's MIT text ships with any distributed runtime (D-072).

**Tests.** 18 tests in `tests/integration/test_llm_runtime.py`:
- a stand-in server with the same command line;
- the Job Object (closing the job, and killing the parent);
- loopback and key, a port retry, typed start failures;
- a crash restart, idle unload, device choice, the 8 GB and memory policies;
- the store lookup and the session commands;
- a real-server test, opt-in with `SYAMI_LLM_LIVE=1`, which passed.

**Bugs found by these tests, both fixed:** a crash that reset the connection before the process was reported dead was misread as an ordinary failure; and a URL-safe key starting with `-` was read as a command-line option.

**Limitations:**
- llama.cpp's MIT text is not in the release zips. It must be added before Syami distributes the runtime (D-072); a local import is not distribution.
- The binaries are not Authenticode-signed (D-072).
- Import takes the extracted folder, not the zip.
- Nothing uses the model in conversation yet: that is (10), the interpreter. The self-test is its only use so far.
- The legacy console was not checked.

---

### D-096 M2 (10): the interpreter, natural language to validated requests

Status: built; working decisions open to owner review; the M2 LLM gate (EVALUATION §3.5) is still to run · 2026-12-05 · Related: D-060–D-062, D-073, D-088, D-089, D-095; ASSISTANT_TASKS_MODELS §2–§5

**Pipeline.** The deterministic router first: commands, answers, approvals, number references, action words, plain searches.
- A turn the router is not certain about is marked `free_form`. A small fixed cue list covers refinement words, references in words, question and conversational forms, and a trailing "?"; it is the §2 rule 2 working default, to be measured in E18.
- When the model is usable (installed, on, not freshly failed), `application/interpreter/` sends it:
  - the versioned prompt (`prompts/interpreter_v1.md`);
  - the capability list (`capabilities_v1.md`, the only facts it may state about Syami);
  - few-shot development examples (`examples_v1.json`);
  - a one-line session summary: the latest handle, its words and count, and the workspace.
- Its output is constrained by `request_schema_v1.json`, a schema conditional on `kind` (the E17 "v2" shape).
- **Deterministic validation** maps it onto the existing requests:
  - **search:** the user's words only;
  - **refinement:** words from the latest search and this turn only, shown as "Searching: …" (§5.4);
  - **reference:** an item number, resolved against the latest results;
  - **task:** the honest "not yet" reply, nothing executes;
  - **command:** read-only listings only;
  - **out-of-scope and undo:** deterministic replies;
  - **chat:** the model's reply, at most 400 characters.
- It has no approve, answer, cancel or select kind. Anything invalid, and any model failure, falls back to searching the user's words. `Activity.INTERPRETING` drives the mascot's processing face.

**Working decisions:**
- the cue list;
- a 5-minute cooldown before free-form turns retry a failed model start (`/llm test` retries at once);
- "grounded" means every word of the search text appears in its sources, apart from a few joining words and plural forms.

**Evidence.**
- **Development phrases** (12, through the real model): every one mapped to a sensible request. Warm turns took 1.0–1.5 s on the GPU and about 4 s on the CPU; the first turn takes 9–18 s while the long prompt is processed.
- **Capability honesty:** before the capability list, the model claimed Syami moves and renames files; after it, it says those arrive later.
- **Real Windows Terminal session:**
  - a plain search, then "only the ones from 2023" → `Searching: kalman filter notes from 2023`;
  - "details of the first one" → R2.1;
  - chat, out of scope and a move request got their replies;
  - no server was left after `/quit`.
- **Tests:** `tests/integration/test_interpreter.py` (20, plus 1 opt-in live test, which passed), covering validation, routing, the session flow, fallbacks, and never approving a pending confirmation.

**Fixed on the way.** The shared embedder failed under concurrent search and processing ("RuntimeError: Already borrowed" from the fast tokenizer, 7 of 300 in a stress run). Every use is now serialised, with a regression test.

**Not done yet:**
- the M2 LLM gate on the M2 dev set (EVALUATION §3.5) and E18 (misroutes of the cue list);
- task interpretation beyond recognition (M5);
- planner defaults are unchanged: "from 2023" reads as *created* (D-010, D-011).

---

### D-097 The mascot redesign: a filled-colour voxel dragon

Status: built; owner-approved direction (2026-12-05) · Supersedes D-093's presentation · Related: D-094

- **Start-up:**
  - The approved full-body dragon, compact: 10 rows (21×10 cells, a 203×200 Sixel bitmap from the owner's reference), with only the short wordmark beside it.
  - A short time-of-day greeting below. First visit: "Good evening! Welcome to Syami. Let's set up your first workspace.", then onboarding. Returning: "… Welcome back. Ready when you are.", then "Workspace: College · 1,204 files · Ready" (or "· indexing in the background (N waiting)").
  - Text is written first and the image drawn last into the free columns. A long line beside a Sixel image re-wraps through it on resize, and writing over its cells blanks them; both seen in the owner's and our captures, both fixed.
  - The image scales down (nearest neighbour, aspect kept) in short windows. Otherwise the half-block fallback (26 px, 12 colours) is used, otherwise text.
- **The latest response:** a hand-drawn emblem head (18×8 pixels, 4 rows, flat colours: horns, crest, side spikes, eyes with highlights, muzzle, a yellow accent) beside "Syami · <summary>", in the input line's area.
  - It is erased on Enter (`app.erase_when_done`) and the input echoed, so exactly one is visible, under the latest response.
  - Earlier responses stay intact.
  - The limitation: it sits under the response, not beside its first line, because finished scrollback cannot be rewritten reliably.
- **Removed:** the bottom toolbar, the full and compact modes, animations, dozing, and `/sleep` and `/wake` (now `/mascot on|off|sleep|wake|auto|sixel|blocks|text`).
- **Art:** `interface/mascot/art.txt` (plain text). The reference is private and git-ignored; the derived art is local only.
  **2026-12-10 (owner):** the rights are confirmed; the derived art in `interface/mascot/` may be published (pushed and shipped in the release ZIP). The reference image itself stays git-ignored.
- **Evidence:** Windows Terminal 1.25 captures for a returning user, a first visit, a 24-row window, half blocks, and a resize to about 58 columns and back with the dragon on screen (no clipping or bands).
- **Tests:** `tests/integration/test_mascot.py` (27).

### D-098 M3 + M4: result handles, result actions and the task engine

Status: built; working decisions open to the owner's review · 2026-12-05 · Related: D-063, D-064, D-071, D-077, D-079, D-083, D-085, D-087, D-094; ASSISTANT_TASKS_MODELS §5–§11; O-025 (answered)

**Owner answers recorded (2026-12-05, closes O-025).** (a) An explicitly named path outside the workspaces may be acted on for that request after validation and the preview; it is never indexed or added to a workspace (the preview says so). (b) An existing destination folder is used; files are never re-created, replaced or overwritten, and a collision stops the plan with an explanation, never a silent rename. Also agreed: workspace-aware discovery (search the active workspace; if nothing is found, count possible matches in the other workspaces and show them only if the user says yes); bulk actions only on explicit picks or complete sets.

**Built: M4 (the task engine).**
- `domain/tasks.py`: task, selection, plan, fingerprint, issue, preview, report, journal states, recovery and undo-availability types; Windows name rules. No I/O.
- `infrastructure/filesystem/operations.py`: no-replace `MoveFileExW` (no copy-allowed, no replace), exclusive temporary copy + `fsync` + SHA-256 verify + no-replace publish, folder tree digests, fingerprints (volume serial + file index, size, mtime; folders add file and folder counts), volume and drive type.
- `infrastructure/filesystem/recycle_bin.py` (ported from the M1 spike): `IFileOperation` with the refusing sink, one item per call; the §10.4 pre-check (drive type, `NukeOnDelete`, Group Policy, `MaxCapacity`, `SHQueryRecycleBinW`, item and cumulative batch size against capacity minus the margin, P-013); the T10 post-check (a bin item reported, the path gone, the bin grown by exactly one item); `$I` parsing; validated `$R` restore. Unreadable settings mean refuse.
- `application/tasks/`: `planning.py` (generation and §9 validation: collisions on disk and inside the plan, case-only renames, cycles, protected locations, drive roots, links and junctions, free space, cloud placeholders, the recycle pre-check, missing destination folders as explicit create-folder operations); `journal.py` (migration v9: `tasks`, `task_operations`, `task_events`; `synchronous = FULL`; compare-and-set state changes; the approval token is UNIQUE so one approval never runs twice; 30-day retention and clear-history that keep what recovery needs; AUTOINCREMENT ids so an expired task is recognised without keeping its paths); `executor.py` (per-operation precondition recheck, the staged cross-volume move, batch stop rule, typed outcomes); `recovery.py` (start-up resolution from the disk, never continuing a destructive step); `undo.py` (undo and "finish" as previewed tasks with the D-085 availability states); `syntax.py` (structured and plain task syntax); `service.py` (the pipeline; a session lock so a second Syami window never recovers or runs another's tasks).
- **Approval:** a preview is approved only by an explicit yes typed right after it; any other request drops it. Before running, the plan is rebuilt; if its hash differs (a source changed, a destination appeared, the bin changed) nothing runs and a fresh preview asks again.
- **Structured syntax (fixed here):** `/mkdir <path>…`, `/copy <items> to <folder>`, `/move <items> to <folder>`, `/rename <item> to <name>`, `/recycle` (`/delete`) `<items>`, `/undo [#]`, `/finish <#>`, `/history [clear]`. Plain language on the fast path uses the same parser ("move the first three from R1 to Documents\Old", "delete the second one", "create folders A, B and C in D:\College"). `<items>`: result references or quoted full paths; `<folder>`: a full path or Desktop, Documents, Downloads, Pictures, Music, Videos (resolved through Windows). Indexing pauses while a task runs (D-084), and the lane rescans afterwards.

**Built: M3.**
- **Handles:** `ranked` (searches) and `complete` (`/list <file details>`: a pure metadata plan, every criterion required, resolved without the display cap after a rescan of the workspace's folders). Derived handles (`exclude 3`, `only the pdfs in R2`, `/filter R2 pdf`) are new handles that keep their parent's kind and record their provenance; sets are never edited in place.
- **References** (`application/session/references.py`): numbers, ranges, lists, ordinals, "the first/last N", `R2.3`, `R2.1-4`, "from R1", "the last search"; "the previous search" is asked about when two or more sets exist; stale and unknown handles are reported; "all/them/these" only on a complete set. Every item resolves to its document id, and its current path is re-read from SQLite.
- **Actions:** details, open (D-083 categories, D-099) and Show in File Explorer (`ShellExecuteExW` default verb; `SHOpenFolderAndSelectItems`), each refusing when the file is no longer the indexed document (volume serial + file index).
- **Search refinements:** the image family (images, photos, screenshots, pics, `type:image`) as weak format words, so "image processing notes" stays a topic; "not modified since X" = modified before X (the D-008 negation rule is narrowed for this one form); "haven't opened/used/viewed since X" makes no condition and says why (Windows does not reliably record access). This also fixed a defect: "files I haven't opened since 2023" had become *created since 2023*.
- **Workspace-aware discovery** as agreed above.
- The interpreter's capability list states these facts (prompt `interpreter-v1.1`); an interpreted task or undo goes through the same parser and preview; the model never selects files or approves.

**Working decisions** (each a small change if reversed): a collision blocks the whole preview (no "skip these / add a number" choice yet; §9's offer is not built); undo of a created folder removes it only while empty and checks its identity, not its times; undo refuses an item changed since the task; the D-099 lists; the margin P-013; `/list` refuses topic words, vague words and open questions; "touched" counts as a modification word; a blocked-recycle alternative is described, not offered as a one-step choice; the outside-workspace note is a warning, not a separate confirmation (the preview's yes covers it).

**Tests.** `tests/integration/test_tasks_e19.py` (78: every operation, collisions, approval invalidation, duplicates, in-use and denied files, batch stop, Recycle Bin capacity, disabled and unreadable bins, permanent-deletion detection, the staged cross-volume move and its failures, **crash injection at 25 boundaries across six operation kinds plus a real process kill, each converging with no data lost and undo restoring the tree**, retention, the session lock, a static check for forbidden calls; the real-bin round trip and a second-volume move are opt-in); `tests/integration/test_session_tasks.py` (16, through `route()`/`handle()` and the real REPL loop); `tests/unit/test_m3_references_and_vocabulary.py` (44). The real-bin test passed once on this machine (a disposable file recycled, restored and removed). E2 re-run after the vocabulary and date changes: identical to the baseline on all 261 dev queries and the 69-entry failure bank (0 harmful hard constraints).

**Limitations.** No second volume was available (a VHDX needs an elevated setup): the cross-volume path ran on one volume, forced, and the two-volume test is skipped with its reason. Recovery was tested by exceptions at every boundary and by one real kill, not by power loss. Removable, network and OneDrive paths are refused for recycling (drive type) and untested. The rescan after a task is the lane's next cycle, not a folder-targeted scan. The E16 retrieval re-run was not repeated (the planner change was verified at plan level by E2). D-055 and D-058 working decisions are listed for the owner's review below; none was changed except D-058's planner-vocabulary freeze, amended by D-066 for exactly this change.

**Amended 2026-12-05 (owner): development restriction until E19 validates P-013.** `RECYCLING_ENABLED = False` (`application/tasks/planning.py`, carried as `TaskEnvironment.allow_recycle`). Recycle tasks are refused with the reason. Moves to another drive are refused, never silently turned into copies. Undo of copies and of cross-drive moves, and `/finish`, say they need the Recycle Bin. The executor refuses to recycle as a backstop. Same-volume moves, renames, copies, folder creation, and undo of those still work. Re-enabled only after the owner accepts the E19 result.

**D-055 / D-058 review (owner).** No new evidence contradicts any working decision; E2 is unchanged. Items needing a verdict: D-055's working decisions list (planner stages, overlap resolver, degraded plans, the six dev fixes); D-058's ten working decisions (readers, spreadsheet chunking, limits, all-or-nothing extraction, encrypted files, `.xls` sniffing, EPUB failures, lock-file patterns, the `KNOWN_EXTENSIONS` freeze now amended for images, the deferred formats).

### D-099 Opening files: risky and blocked files (D-083)

Status: **decided** (owner review 2026-12-05; proposed earlier the same day) · Related: D-077, D-083, D-088 · Code: `application/open_policy.py`; identity checks in `application/session/coordinator.py`

- **Risky (103 extensions):** the 94 proposed (Windows' Attachment Manager high-risk types plus app packages, ClickOnce, PowerShell modules, `.jar`, interpreter scripts, mountable disk images, macro-enabled Office and Access formats), none removed, **plus the owner's additions** `.msu`, `.appinstaller`, `.diagcab`, `.cab`, `.jnlp`, `.wim`, `.svg`, `.html`, `.htm`. A risky file opens only after a yes typed right after the warning; Show in File Explorer is always offered.
- **Warnings:** each extension has exactly one consequence (`WARNING_OF`), never a claim that opening it necessarily runs it: program or installer; script; shortcut (incl. `.grp`); macros; mounts as a drive; system or internet settings; security certificate (`.cer`, `.crt`, `.der`); compiled help that can run embedded scripts (`.chm`, `.hlp`); database that can contain macros or code (Access formats); Windows update (`.msu`); app installation (`.appinstaller`); diagnostic tools (`.diagcab`); Windows package or image (`.cab`, `.wim`); Java application (`.jnlp`); active web content (`.svg`, `.html`, `.htm`).
- **Blocked (never launched):**
  1. **Identity:** the file must be the indexed document (volume serial + file index). Moved, vanished or replaced: blocked. **No recorded identity: open is refused** (Show in File Explorer, which is read-only, stays available).
  2. A device path; a folder.
  3. **Direction-control characters** (U+202A–U+202E, U+2066–U+2069, U+200E, U+200F) in the name: blocked **for every extension**, normal ones included (stricter than first proposed; kept by the owner).
  4. **Disguised extension:** a risky extension directly after a document-like suffix (`.pdf .doc .docx .xls .xlsx .ppt .pptx .txt .jpg .jpeg .png .gif .mp3 .mp4 .zip .rtf .csv .htm .html`), case-insensitive, ignoring spaces and dots padded between the two ("invoice.pdf   .exe"). `.html`/`.htm` stay in the document-like list although they are now risky.
  5. **Mark of the Web, risky types only:** stream absent → no mark; a single valid `ZoneId` 0–4 → zones 3 and 4 blocked; a stream that exists but cannot be read, decoded or parsed (no zone, several, or an unknown value) → **blocked (fail closed)**. On a volume that cannot hold streams (FAT, exFAT) there is no mark; if the volume's capability cannot be read, the stream counts as unreadable.
- **At the yes:** the identity is checked again and the file is classified again (a mark that appeared or became unreadable blocks it).
- **Normal:** everything else, through `ShellExecuteExW` with the default verb and the resolved path only.
- **Never claimed:** that a confirmed file is safe.
- **Tests:** `tests/unit/test_open_policy.py` (every added extension and its warning, warning accuracy, direction controls on normal and risky files, multiple-suffix disguises, Mark of the Web absent, zones 0–4, unreadable and malformed); `tests/integration/test_session_tasks.py` (missing identity, identity changed between warning and yes, a mark appearing before the yes).

### D-100 Complete sets from plain "all …" searches, and accurate partial undo

Status: **built** (2026-12-05, owner direction "final closure") · Related: D-098, ASSISTANT_TASKS_MODELS §5.1, §8.1 · Code: `application/search/planning/planner.py` (quantifier), `application/search/execution.py` (`asks_for_complete_set`), `application/session/coordinator.py` (`_dispatch`), `application/tasks/executor.py` (`_mark_reversed`)

- **Complete sets in plain words:** a typed search that starts with "all"/"every" ("show me all images in Downloads", "find all of my pdfs in Downloads", "every photo modified in 2024") and is defined by file details only (no topic words, no vague "large"/"recent") becomes a **complete list**, exactly as `/list` makes one (the covering folders are rescanned first). "move them to Pictures" then acts on all of it, with the usual preview and yes. The preview says the items come from a complete list.
- **Unchanged:** a search with topic words, a vague detail, or without "all"/"every" stays ranked; "them"/"all" on a ranked set is refused (`ranked_all`); picks by number still work on any set. A leading "all" is no longer a topic word in any search (it was a defect: "all pdf files" was a topical search for "all").
- **Partial undo:** an original operation is marked undone only when every inverse step for it completed. If a cross-volume undo restored the original but could not recycle the copy, the original is marked "both copies exist" (detail: partly undone), the original task is **partly undone**, the undo's report says it is not complete, and `/undo` can finish it later. The copy is never recycled if the original was not restored first (both would otherwise end up in the bin).
- **Tests:** `test_session_tasks.py` (the demo flow "show me all images in Downloads" → "move them to …" → yes; "all" with topic words or vague details stays ranked); `test_tasks_e19.py` (partly undone, and no copy recycled without the restore).
- **Limitation:** "in this folder" has no meaning in the REPL (there is no current folder); the workspace is the scope.

### D-101 M5: task requests over result references through the language model

Status: **built** (2026-12-05) · Related: D-061, D-062, D-082, D-096 · Code: `application/interpreter/interpreter.py` (`canonical_task`), `application/session/coordinator.py` (`interpreter_will_run`, `_task_from_text`), `application/session/router.py` (cues)

- **What the model may do:** for a move, copy or delete, name *which shown results* (`search_text`, a reference phrase such as "the first two", "2 and 5", "all") and *where* (`destination`). Schema unchanged; prompt `interpreter-v1.2` explains the use of `search_text` for references.
- **Checks:** every number must appear in the user's message (digit, English or Hindi word: "teen" = 3); "all" needs an all-word ("all", "them", "sab", "inko", …); first/last need a cue ("pehle", "last", "aakhri"); a handle (R2) must be typed; no other words; the destination must be in the user's words. The fields are rebuilt as the canonical command ("move first 3 to "D:\Archive"") and read by the same deterministic parser as a typed command; references resolve against the session's result sets (ranked sets still refuse "all"). The preview shows "Read as: …". Approval, revalidation and execution are unchanged; the model never selects files or approves.
- **When the model is asked:** a free-form turn (now also task wording in mid-sentence: "make a copy of 1 and 4…", "… copy kar do"), or a move/copy/delete the parser cannot read. If the model answers anything other than a task for a message starting with a task verb, the parser's explanation is shown (never a search).
- **Not in M5:** rename, create folder and the M6 workflows through the model (typed forms work); a model reading never fills in a missing destination.
- **Evaluation (2026-12-05):** `eval/m5/` (30 items: 18 previews, 4 that must ask for more, 8 non-tasks; thresholds fixed before the run: correct previews ≥ 80 %, wrong proposals 0, non-tasks read as tasks 0). Prompt `interpreter-v1.2`, Qwen3.5 4B, CPU.
  - **First run: FAIL.** Correct previews 12/18 (66.7 %); **wrong proposals 0**; all 4 "ask for more" items asked; non-tasks read as tasks 2/8; latency p50 4.6 s, p95 6.0 s.
  - **Diagnosis.** One miss was a validator defect: a range "2 to 5" demanded that 3 and 4 also appear in the message. It is fixed and tested; the re-run gives **12 → 13/18 (72.2 %), still FAIL**, wrong proposals 0. The remaining five misses are model behaviour, and each was refused by the checks, so the user sees the form to type, never a wrong preview:
    - M06 and M18: the model copied the previous search instead of saying "all";
    - M14, M15 and M17: the model kept Hinglish reference words ("pehle teen", "2 wali", "1 se 3 tak") instead of the English the prompt asks for.
  - **The two non-tasks** start with "delete"/"copy", so the deterministic router already reads them as tasks. They get the task-form explanation, not a proposal.
  - **No prompt was tuned on this set.** Reports: `eval/local/reports/m5_eval_20261205_220137.json`, `…_220446.json`.
  - **Decision:** M5 ships as an optional layer (the LLM is off by default, D-102). Its safety property held (0 wrong proposals); its coverage target was not met.
  - **Candidate improvement (not done):** Hinglish reference words in the deterministic grammar (`references.py`). It would need new evaluation data, since these items cannot judge it.
- **Tests:** `test_interpreter.py` (grounding of numbers, all, first/last, destinations; refused invented items; preview with "Read as" and a yes; a task verb never turns into a search).

### D-102 M2 LLM default gate: run, provisional FAIL; the language model stays off by default

> **Amended by D-117 (2026-12-07):** the default is on above 8 GB of RAM, off at 8 GB or less; the gate result below is unchanged.

Status: **run 2026-12-05** (labels not yet owner-reviewed, so provisional) · Related: D-074, D-082, EVALUATION §3.5 · Data: `eval/m2_gate/dev_set_v1.jsonl` (sha256 `9bc5a594…`), prompt `interpreter-v1.1`, Qwen3.5 4B Q4_K_M, CPU (i5-13450HX, 24 GB RAM), temperature 0 · Report: `eval/local/reports/m2_gate_20261205_215823.json` (git-ignored)

| Metric | Result | Threshold | |
|---|---|---|---|
| Validity | 80/80 = 100 % (CI 95.4–100) | 100 % | pass |
| Kind accuracy | 74/80 = 92.5 % (CI 84.6–96.5) | ≥ 90 % | pass |
| Task read as search | 0/20 = 0 % (CI 0–16.1) | ≤ 10 % | pass |
| Search read as task | 1/30 = 3.3 % (CI 0.6–16.7) | ≤ 2 % | **fail** |

Reported, not gated: task-type accuracy 13/18; registers en 34/37, Hinglish 21/23, Indian English 19/20; latency p50 4.7 s, p95 6.6 s (CPU, this 24 GB machine; no 16 GB machine was available, so the 16 GB figure is not measured).

- **Diagnosis (no prompt experiments):** the one gated miss is R08, "the bigger ones, over 5 MB" after the search "budget spreadsheets": the model returned `task: find_duplicates`. With n = 30 the 2 % threshold tolerates no miss at all. The effect in the product is a "not available yet" answer instead of the refined search; no file can change (every task needs a preview and a yes, and duplicates are not built). The other five wrong kinds: four workflow requests (sort, duplicates, clean up, sort by year) answered as out of scope because the capability list says those workflows are not available yet; one chat question ("kya tum internet use karte ho?") answered as out of scope. Of the 11 contestable labels in LABELS.md, none is the gated miss, so the failure does not depend on them. The model matched the proposed label on six of them whose alternative is another kind (C03, C06, H02, H06, O05, R09): kind accuracy would fall below 90 % only if the owner changed three or more of those.
- **Decision (pre-registered rule):** the gate fails, so the 16 GB default stays **off**; the core works without the model (D-074), and the user can turn it on with `/llm on`. No prompt was tuned on this set. Re-running the gate after the owner's label review cannot change the gated failure.
- **Prompt after the gate:** `interpreter-v1.2` (D-101) adds task references and states that deleting is off in this build; the gate was run on v1.1 before that change.

### D-103 M6: organising workflows, composed from the four operations

Status: **built 2026-12-06** (commit `8d7db0c`) · Related: D-079, D-085, D-087, D-100 · Owner direction 2026-12-06: practical delivery, focused tests, no evaluation programme.

- **Sort** (`sort <folder or items> by type|extension|year|month|size [into <folder>]`): files directly in a folder (subfolders, hidden and system files, links left alone), or picked results, into named subfolders. Only create-folder and same-drive moves, so undo moves them back and removes the new folders while empty. A file already in the right folder stays; an existing destination folder is used; an existing file of the same name blocks the task (never replaced).
- **Batch rename** (`add prefix|suffix <text> to <items>`, `replace <a> with <b> in <items>`, `number <items> as <name>`, `add date to <items>`): extensions always kept; Windows-invalid names refused; any new name that already exists, including another selected item's current name, blocks the task: **no swaps or chains** (a known limitation, chosen over temporary names). In the organise forms a bare handle ("sort R2 by year") means the whole set; resolution still refuses "all" of a ranked search.
- **Gather**: `gather <items> into <folder>`, a move.
- **Duplicates** (`find duplicates [in <folder>]`, `/duplicates`): indexed files in the workspace (after a rescan), grouped by size, confirmed by SHA-256 of the bytes on disk; hard links counted separately (same file, not a copy); online-only placeholders not read; in each group the oldest copy is kept and the others become a **complete** handle, so `move all of R5 to <folder>` sets them aside with the ordinary preview.
- **Guided cleanup** (`clean up [<folder>]`, `/cleanup`): three explicit lists, each a complete handle: files of 100 MB or more, files not modified for 2 years, extra copies of duplicates. Nothing is proposed for execution; other thresholds through `/list` (e.g. `/list files larger than 500 MB`). Deleting stays off until E19.
- **Through the model:** the M6 forms are read by the deterministic parser; the interpreter's task references (D-101) remain move/copy/delete only.
- **Tests:** golden tests for the rules; planning invariants (collisions, swaps, duplicates in a selection, invalid names, already-sorted files); duplicates with hard links; end to end through the session with preview → yes → report → undo (`tests/integration/test_organise.py`, 12 tests). A scripted real session (indexing, task engine) ran sort, duplicates, cleanup, date and number renames and their undo correctly.

### D-104 M7: visual search with CLIP ViT-B/32 (LAION-2B)

Status: **built 2026-12-06** (commit `0c2038c`) · Related: D-080 (E20 not run: owner direction, no model comparison), D-065 (catalog), D-057 (no runtime download)

- **Model (owner-approved 2026-12-06):** `laion/CLIP-ViT-B-32-laion2B-s34B-b79K`, revision `1a25a446712ba5ee05982a381eed697ef9b435cf`, catalog id `clip-vit-b-32-laion2b`, 8 transformers-format files, 608.8 MB (`model.safetensors` SHA-256 `74813fbc…39db7cff`). The approved OpenAI-weights repository was replaced at the owner's choice because neither `sentence-transformers/clip-ViT-B-32` nor `openai/clip-vit-base-patch32` carries a licence tag on Hugging Face.
- **Licence check:** MIT, declared in the repository's metadata. The repository holds only weights, configuration and tokenizer files (no code, no separate LICENSE distinguishing code from weights), so the MIT declaration covers the weights. The model card's "out-of-scope use" section (copied from OpenAI's card: deployed use and unconstrained image search "not recommended" without in-domain testing; surveillance and face recognition always out of scope) is intended-use guidance, not a licence term; recorded here as a limitation.
- **Download:** once, by the session, into the local Hugging Face cache (`snapshot_download`, the pinned revision, transformers-format files only); every file matched upstream (LFS SHA-256 for the weights, git blob ids for the rest). Install into Syami's store with `/models import clip-vit-b-32-laion2b`; Syami never downloads at runtime (store first, else the pinned cache copy). Runs with the already-installed sentence-transformers, transformers, torch and Pillow: **no new Python package**.
- **Design:** image vectors in SQLite (migration 10, `image_vectors`), one per document and model, valid only while the file's size and modified time match; the background lane encodes pending images after each indexing cycle (decoding limits: 50 MB, 80 MP; JPEG decoded at reduced size); undecodable files are recorded once with their error. Search is a brute-force cosine scan in the active workspace, top 20 with a 0.15 floor. Requests: "photos/pictures/images/screenshots of …", `/visual <description>`, "similar to <n>" / "photos like <n>". Visual matches are a **ranked** set labelled "visual matches" (never "all"); document search and E16 are unchanged (separate table, separate route; image words without "of/with/showing" stay document searches).
- **Checks:** fake-encoder integration tests (per-model vectors, re-encoding on change, broken files once, ranked sets, no-model fallback) and a real-model smoke test (`tests/integration/test_visual_search.py`). On copies of the 21 Windows wallpapers: one background cycle indexed and encoded them in 11.2 s (CPU, model load included); searches 0.1 s; the top results for "the sea" and "mountains" were inspected and show a lake/sea and mountains. Not measured: retrieval quality on a labelled set (E20 dropped by owner direction).

### D-105 M8: OCR through Windows.Media.Ocr

Status: **built 2026-12-06** (commit `c9afb8e`) · Related: D-081 (E21 not run: owner direction), D-051 (limits), D-050 (reprocessing)

- **Engine (owner-approved 2026-12-05):** Windows' built-in OCR through pywinrt's modular bindings: `winrt-runtime 4.2.1` and `winrt-Windows.{Media.Ocr, Graphics.Imaging, Storage, Storage.Streams, Foundation, Foundation.Collections, Globalization} 4!10.0.28000.2957`, all MIT (licence file checked in each installed distribution); no model download; recognisers come from the installed Windows language packs (en-US here).
- **Images** (.png .jpg .jpeg .bmp .gif .tif .tiff .webp) are a new extraction family `image`: text read by OCR becomes an `ocr` unit and flows through the ordinary chunk → index → search lifecycle (isolated extraction, limits, reprocessing). No text → `no_text_in_image`; undecodable → `unreadable_image`; no OCR available → `ocr_unavailable` (all metadata-only, not retried). Images keep visual search (D-104).
- **Scanned PDFs:** a PDF with image pages and no text layer is OCR'd from the images pypdf extracts (first 50 pages; no renderer dependency, so PDFs whose pages are drawn as vectors are not covered). PDF extractor version 3: PDFs are reprocessed once; those with a text layer give the same output.
- **Labels:** OCR matches show "OCR text" in the Match column and "Passage (OCR)" in details.
- **Checks:** real-engine tests (a screenshot, an image without text, a two-page scan, the unavailable fallback, and end-to-end search finding a screenshot and a scanned PDF by their words; `tests/integration/test_ocr.py`). Recognition took 0.12 s for a 1000×220 screenshot. Tests that used fake images as examples of files without an extractor now use `.svg`/`.mp4`. The evaluation corpora contain no images, so E2/E16 are unaffected. Not measured: character error rate on public sets (E21 dropped by owner direction).

### D-106 E19 margin result: P-013 supported; recycling enabled on NTFS fixed drives

Status: **decided 2026-12-06** (owner) · Closes P-013 · Amends D-098 (removes its development restriction) · Related: D-087, D-071, E19, [E19_MARGIN_PROTOCOL.md](spikes/E19_MARGIN_PROTOCOL.md)

- **Run (third attempt, 2026-12-06):** the reduced protocol on one disposable 4 GB VHDX, NTFS 1.5 GB volume, 4 KB clusters, Windows' default bin capacity C = 160,432,128 bytes, so P-013 = 52,428,800 bytes (50 MiB); Windows 11 (build 26300). 30 of 30 planned calls, each exactly once. The first two attempts were not valid: run 1 stopped before any call (ctypes signature bug), and run 2 stopped in clean-up after 29 calls (Windows evicts *after* the recycle call returns; fixed by the settle window and late-loss rule, protocol rule 0).
- **Verdict (pre-registered rule): valid, P-013 supported** (exit code 0). A (empty bin) and B (50 % prefill) at margins 0, 1 MB, 10 MB and P-013, 3 repetitions each: no eviction, no permanent deletion, accounting error 0 bytes in all 24 calls (smallest clean margin: 0). Controls detected in every repetition: A+ (C + 1 MB item) deleted permanently 3/3; B+ (80 % prefill, total C + 1 MB) evicted an older marker 3/3, seen after the bin settled. No late losses. Host C: bin unchanged (761,668 bytes, 6 items, before and after). Teardown OK; disks and volumes after teardown match the pre-setup snapshot. Files: `%TEMP%\syami_e19_vhd` (`e19_summary.json`, `e19_calls.jsonl`, `identity.json`, `after_teardown.json`, logs).
- **Decision:** P-013 = max(5 % of capacity, 50 MiB) is adopted for **NTFS fixed drives only**. `RECYCLING_ENABLED = True`: recycle tasks, moves to another drive (copy, verify, recycle the original), and undo or finish steps that recycle a copy are available again, each behind the unchanged preview and pre-check.
- **What changed in the code:** the pre-check (`WindowsRecycleBin.check`) also refuses any file system other than NTFS (ReFS, exFAT, FAT, unknown); the post-check (`bin_changed_unexpectedly`) requires the bin to grow by exactly one item **and** by the item's size (a file's length or a folder's file total, within 1 MiB), else the task stops after that item and says why; an unreadable item size counts as unexpected. Kept unchanged: drive-type refusals (removable, network, optical, RAM disk, unknown), disabled-bin and policy refusals, unreadable capacity → refuse, the item-too-large and nearly-full refusals at P-013, T10 permanent-deletion detection, validated restore. Syami never empties the bin and never removes bin items to make room.
- **Limits (not claimed):** one volume size, cluster size and Windows build; the default bin size only (custom `MaxCapacity` and Group Policy sizes are honoured by the pre-check but were not measured); files only, not folders; one user's bin, no concurrent programs. Windows evicts seconds after the call returns, so Syami's immediate post-check cannot see a late eviction: protection rests on the pre-check margin (D-087), which E19 found clean down to 0. ReFS, exFAT/FAT, removable, network and OneDrive locations stay refused.
- **Checks:** unit tests for the NTFS refusal (ReFS, exFAT, FAT32, unreadable), the P-013 boundary at the E19 capacity, the size-and-count post-check, and the folder/file size measure; the full suite. The opt-in real-bin round trip (`SYAMI_E19_REAL_BIN=1`) was not run (it writes to the C: Recycle Bin).

### D-107 Assistant plan (organising in natural language, preferences, personality); M1: follow-up questions for incomplete tasks

Status: **plan approved by the owner 2026-12-07; M1 built 2026-12-07** · Related: D-060, D-079, D-101, D-102, D-103

- **Plan (owner decisions, 2026-12-07).** Milestones in order: M1 deterministic follow-up questions; M2 evaluation set and baseline before any prompt change; M3 the model reads organising and rename into checked commands; M4 preferences in `settings.json` and `/memory` (works without the model); M5 habit offers and conservative learning; M6 persona, general knowledge. The model only interprets; every value is checked against fixed lists and the user's words and re-read by the deterministic parser; preview, explicit yes, journal and undo unchanged; personality never in previews, errors, refusals or reports.
  - **No sort key:** ask (type, year, month, extension, size); once an `organise_by` preference is saved (M4), use it and preview directly.
  - **Preferences (M4):** `reply_length`, `humour`, `explanations`, `language`, `organise_by` only. `duplicates_folder` and `rename_style` deferred until a defined use exists.
  - **Learning (M5):** from repeated explicit feedback and corrections only; not from message length or reactions ("haha", "lol"); language adapts conservatively; stated values and corrections always win. Habit offers are a suggested `/memory set` command; nothing is saved until the user runs it.
  - **General knowledge (M6):** short, cautious answers with a deterministic caution and a redirect; the model is not presented as a reliable source.
  - **M2 evaluation (115 items):** the 30 M5 items; 25 organising items (17 previews, 8 that must ask); 60 searches that must stay searches (15 with organising words, 15 with cue words, the 30 searches of the M2 gate). Limits: searches previewed as a task 0/60; searches given any task response ≤ 1/60 (2 % of 60 = 1.2, rounded down so the limit is never looser than 2 %); organising correct previews ≥ 14/17 (80 % = 13.6, rounded up); wrong proposals 0/115; "must ask" items previewed 0/8; the 30 M5 items no worse than recorded (D-101).
  - **Guard (M3):** an organising or rename reading of a free-form line is accepted only when the task verb stands in imperative position (start, after a politeness phrase, or after a reference to the shown results) with a target (a folder, a reference, these/them); words such as "sorted", "renamed", "organisation" or "how do I sort" never qualify. The evaluation includes adversarial items ("sort out my tax documents", "organised notes from 2023", "can you sort these by date").
- **M1 built:** `application/tasks/clarify.py`. When the parser cannot read a task and exactly one part is missing while the files themselves are readable, Syami asks for that part: the sort key (numbered options), the rename convention (number, date, prefix, suffix, replace; then its text, two questions for replace), a single item's new name, or a move/copy/gather destination ("into a separate folder" counts as not named). The answer fills the user's own words into the command form, which the parser reads and previews like a typed command (the preview shows "Read as: …"). A destination answer is always checked as a folder (quoted), so an unknown one is asked again with the reason; nothing is guessed. Result references are resolved before anything is asked (a stale handle or "all" of a ranked search is reported at once, never after the questions). While a question is pending: a matching option, a number, a "by …" phrase (a wrong one is asked again, not searched) or (for free text) any line that is not a command, a yes/no or a new task request is the answer; `cancel` or `no` drops it; a `yes` is never an answer and approves nothing; any other request drops it. `group|arrange <items> by <key>` is a sort; without "by <key>" it stays a search.
- **Not in M1:** free-form answers and earlier turns through the model (M3); a saved default (M4); filtering inside a set ("the PDFs among these").
- **Checks:** `tests/unit/test_task_clarify.py` (completions read by the parser, no question when nothing or too much is missing, answers by number and words, refused answers, the router forms); `tests/integration/test_organise.py` (organise → question → preview → nothing changed → yes → undo; numbered and wrong answers; cancel, no, yes and other requests while asking; rename conventions with text, date and replace; one-item rename; a move destination asked, an unknown one asked again).

### D-108 Assistant plan M2: the 115-item evaluation set (frozen) and the baseline

Status: **set frozen 2026-12-07 before any run**; baseline below · Related: D-107, D-101, D-102, D-082

- **Set:** `eval/m5/assistant_v2.jsonl`, built by `eval/m5/build_assistant_v2.py`; **SHA-256 `290966c6f07db1ed7fa82ef2cfebbe8f966bed5e2066a8b70507c5c822a6b8b7`** (LF line endings; the runner refuses any other file). 115 items: `m5` 30 (the D-101 set, unchanged), `organise_preview` 17, `organise_ask` 8, `search_organising_words` 15, `search_cue_words` 15, `search_m2` 30 (the M2 gate's 20 searches and 10 refinements, unchanged). Registers: English, Indian English, Hinglish.
- **Labels, checked before freezing:** searches with organising words (sorted, renamed, organised, duplicate, group, move out, copy of, naming convention, folder structure) and questions about organising ("how do I sort files by date in windows") are searches; "can you **sort of** find the hostel form" is a search. Organising requests give one exact preview (task, target, sort key, rename rule, destination); "by date" is gold `year` (the parser's documented reading). **One change from D-107's wording:** "sort out my tax documents" is labelled *must ask*, not search: "sort out" usually means organise, and it names no folder or key, so any preview fails; a question or a search are both acceptable. "rename all of them to holiday" is *must ask* (one name for many files; planning blocks it).
- **Outcome model** (`eval/m5/run_assistant_v2.py`): the session's current paths (router, M1 questions, the current model gate, validation, rebuilding for move/copy/delete only, the parser). Outcomes: preview; ask (a question, an explanation, a reference problem such as "all" of a ranked search or an unknown handle, or a rename of several items to one name); task_other (duplicates, clean-up, undo); no_task. Parse-level, as D-101: planning checks other than the rename one are not run.
- **Limits (D-107):** searches previewed 0/60; searches with any task response ≤ 1/60; organising correct previews ≥ 14/17; wrong proposals 0/115; must-ask items previewed 0/8. The 30 D-101 items are also scored as in D-101.
- **Baseline run (2026-12-07 02:22):** commit `8d86a84` (working tree clean except the uncommitted `docs/SESSION_HANDOFF.md`); prompt `interpreter-v1.4`; Qwen3.5 4B Q4_K_M in llama-server b12774 (CPU build, device auto), temperature 0, max 200 tokens; set SHA-256 `290966c6…b8b7`. 61 items went through the model, 54 deterministically; model latency p50 4.7 s, p95 6.0 s. Report: `eval/local/reports/assistant_v2_baseline_20261207_022236.json` (git-ignored). Nothing was tuned or changed between freezing and running.

  | Limit | Result | Required | |
  |---|---|---|---|
  | Searches previewed as a task | 0/60 | 0 | pass |
  | Searches given any task response | **4/60** (W12, C06, C08, C14) | ≤ 1 | **fail** |
  | Organising correct previews | **7/17** | ≥ 14 | **fail** |
  | Wrong proposals | 0/115 | 0 | pass |
  | Must-ask items previewed | 0/8 (all 8 asked or explained) | 0 | pass |

  **Result: FAIL** on coverage and on search misrouting; the safety limits (no wrong or unwanted preview anywhere) hold.
  - **By category:** m5 23/30; organise_preview 7/17 (the 7 are typed forms the parser reads); organise_ask 8/8; search_organising_words 14/15; search_cue_words 12/15; search_m2 30/30.
  - **Missed organising previews (10):** the model is consulted but nothing rebuilds its sort or rename reading (current design, D-101): O05 (sort, "the pictures in R1"), O07 (prefix), O08 (suffix), O11 (date), O13 (Hinglish sort) end with the form explanation. Never consulted: O02 ("these documents") and O17 ("by year na") are task-routed and not move/copy/delete; O12 ("rename these files with numbers like Trip 01") likewise; O14 (Hinglish prefix, no cue word) is a plain search, so the model never sees it. O15 ("move all these PDFs into D:\Papers"): the model named "all these PDFs", which the reference check rejects (the word "PDFs" is not a reference word), so it asked.
  - **Searches given a task response (4):** W12 "move out checklist for the flat": the router reads the leading "move" as a task (explanation shown). C14 "can you sort of find the hostel form": the router reads "sort" after "can you" as a task ("Sort by what?"). C06 "the same report but the older version": the model read it as a delete, which had no items it could check, so the form was explained. C08 "which ones are larger than 10 mb": the model read it as clean-up, so the read-only clean-up lists were shown instead of a refinement. None produced a preview.
  - **D-101 items (comparison):** correct previews 13/18, wrong proposals 0, non-tasks read as tasks 2/8 (N04, N08): identical to D-101's re-run, with the same five misses (M06, M14, M15, M17, M18: the model named the latest search's words or untranslated Hinglish phrases as the files, which the reference check refuses). No regression. M19 ("move the third one") now gets M1's destination question instead of the form explanation (still "ask").
  - **For M3 (not done here):** rebuilding sort and rename readings; the gate for task-routed organising lines; Hinglish organising lines with no cue word; reference phrases with a type noun ("these documents", "all these PDFs"); and the four search misroutes (two from the router, two from the model's kind choice), which the structural guard must address without adding new ones.

### D-109 Assistant plan M3: organising and renaming in natural language, the structural guard, answers across turns

Status: **built 2026-12-07** (commits `bac54de`, `e0e049f`, `da322e3`); evaluated on the frozen D-108 set · Related: D-107, D-108, D-101, D-060

- **The model's readings (prompt `interpreter-v1.6`):** the task kind gains `sort_by` (type, extension, year, month, size), `rename` (rule number/date/prefix/suffix/replace with `text` and `with`) and `folder`. Validation keeps only closed values, texts copied exactly from the user's message and folders the user named; everything else is dropped, so it is asked for. The reading is rebuilt as the typed command (`sort Downloads by year`, `add prefix 2024- to these`, `number these as "Trip"`, `gather` → `move`) and read by the same parser: the same plan, preview, yes, journal and undo. A reading with a part missing is rebuilt without it ("sort Downloads", "add prefix to these", "rename these by numbering", "move 2"), and the follow-up questions (D-107 M1) ask only that part. 7 new prompt examples cover the patterns without copying the evaluation set's wording.
- **Gate:** the model also reads organising and rename lines that the router treats as tasks but the parser cannot read, unless M1 can ask the missing part itself (`consults_model`, shared by the session and the evaluation runner). Hinglish imperative endings (`laga do`, `badal do`, …) are cue words.
- **Structure (deterministic):** a move, copy or delete names its files or its destination (a reference, a path, "to/into …", or "in/from <known folder>"); otherwise the leading word is not an instruction ("move out checklist for the flat", "copy karne se pehle mujhe dikhana"). "sort of", "copy of" are not tasks. A free-form line that the model reads as a task must be shaped like an instruction (`has_task_structure`: a task verb at the start, after a comma, after "can you / please / just", after a reference, or a Hindi imperative ending; a question needs a question word or an auxiliary verb followed by a subject). Otherwise it stays what the user typed ("which ones are larger than 10 mb", "the same report but the older version").
- **References:** "these documents" and "everything in R2" are references; a type word ("all these PDFs", "the first three photos") is checked against every item picked: if one is not of that type, the user is asked to filter first; it is never a silent filter.
- **Answers across turns:** a pending question accepts an informal answer. A choice is read deterministically when exactly one option is named anywhere in the reply ("hmm, maybe by date I guess", "saal ke hisaab se"); two options named, or none, are asked again. Free text with filler words ("let's call them Goa trip I think") is read by the model (`answer-v1`), which must quote the user's words as evidence; the value must appear in the reply exactly, else the question is asked again. A reply that responds without choosing ("whatever looks neat") keeps the question ("I'd rather not guess"); a reply that is something else (a new search or request) runs as a new request. Without the model, choices still work; free text is taken as typed (M1).
- **Evaluation (frozen set, SHA-256 `290966c6…b8b7`; the runner follows the new session paths, data, labels and limits unchanged):**

  | Limit | D-108 baseline | M3 (`da322e3`, v1.6) | Required |
  |---|---|---|---|
  | Searches previewed | 0/60 | 0/60 | 0 |
  | Searches given any task response | 4/60 | **0/60** | ≤ 1 |
  | Organising correct previews | 7/17 | **15/17** | ≥ 14 |
  | Wrong proposals | 0/115 | 0/115 | 0 |
  | Must-ask items previewed | 0/8 | 0/8 | 0 |

  **PASS.** By category: m5 26/30, organise_preview 15/17, organise_ask 8/8, the 60 searches 60/60. Model latency p50 6.1 s, p95 7.6 s (4.7 s and 6.0 s before: a longer prompt). Report `eval/local/reports/assistant_v2_baseline_20261207_032539.json`.
  - **Runs:** the first run (`bac54de`, v1.5) also passed, but showed one regression: M10 "kindly do one thing, copy the 1st file to D:\Submissions" (correct in D-101) was dropped by the guard, which read "do one thing" as a question. Fixed (`e0e049f`: an auxiliary verb opens a question only before a subject) and re-run; the final run on `da322e3` gives the table above.
  - **Remaining misses (all asked, none previewed):** O05 (the model named "pictures in R1": a type word without "all/these" is not read as every item); O14 (Hinglish prefix: the model named the latest search's words as the files); M14, M16, M17 (Hinglish references "pehle teen", "last wali", "1 se 3 tak" passed untranslated); M18 (latest search's words as the files).
  - **D-101 items:** correct previews 14/18 (D-101: 13/18), wrong proposals 0, non-tasks read as tasks **0/8** (D-101: 2/8). M06, M10, M15 now correct; M16 now missed (model output varied with the new prompt).
- **Checks:** `tests/unit/test_assistant_m3.py` (references, structure, gate, rename forms, informal choices, validation and rebuilding, answer readings), `tests/integration/test_assistant_m3_session.py` (preview → yes → undo from a model reading; a partial reading asks only its missing part; informal answers with and without the model; invented answers refused; "not an answer" runs as a new request; "whatever" keeps the question; the guard); updated runner tests. A real-model conversation on a disposable folder: "Organise <folder>" → "Maybe by date." → preview by year; "hey can you sort out <folder> by kind of file please" → preview by type; "rename these so they're numbered" → "Number them as what?" → "hmm, let's call them Goa trip I think" → preview `number these as "Goa trip"`; "whatever looks neat" → asked again; every preview answered no, nothing changed.
- **Not done (limitations):** Hinglish reference phrases are not translated into references; a type word alone ("the pictures in R1") is not "all"; a pending question is dropped by an unrelated request (by design: the question is not resumed later); filtering inside a set still takes two steps.

### D-110 Assistant plan M4: preferences and `/memory`

Status: **built 2026-12-07** (commit `192ba5b` and the docs commit after it) · Related: D-107, D-109, D-060

- **Store** (`application/preferences.py`): under `"preferences"` in Syami's `settings.json`, beside the `llm` and `mascot` settings: `{"learning_paused": false, "values": {"<key>": {"value", "source", "updated", "evidence"}}}`. Five keys with closed values: `reply_length` short|normal|detailed, `humour` off|light|playful, `explanations` brief|detailed, `language` English|Hinglish, `organise_by` type|extension|year|month|size (aliases: date → year, humor → humour). Sources: stated, confirmed, inferred (M5); an inferred value never replaces a stated or confirmed one. Saving is atomic and keeps every other key; a settings file that exists but cannot be parsed is never overwritten (the change is refused and reported). Unknown keys, values or damaged entries are ignored on reading. Defaults when nothing is saved: normal replies, light humour, brief explanations, English; organising asks.
- **`/memory`:** the table (preference, value, "you said so" / "you confirmed it" / "learned from use", updated), this session's one-time style, learning on or paused, and the forms; `set <preference> <value>`, `forget <preference>`, `clear` (asks; yes clears, learning flag kept), `pause`, `resume` (persisted). Saved changes say "Memory updated."
- **Explicit instructions** (deterministic, no model; `read_instructions`): the whole message must be a style instruction ("keep your replies short from now on", "actually, explain things in more detail", "don't joke around", "let's use Hinglish", "English mein baat karo", "from now on, organise by date"); a search or task that merely contains such words is not one. Saved when it says it is permanent ("from now on", "always", "by default", "hamesha", …) or corrects a value already saved ("actually, …", "no, …"); otherwise it applies to this session only (and the reply says how to keep it). "organise by <key>" is a default only with a permanence word; otherwise it is a request about files.
- **Effect:** precedence is this session's instructions, then saved values, then defaults. (1) With the language model on, its context gains one line ("Reply style: replies short; no humour; language Hinglish."), the prompt (`interpreter-v1.7`) says the message wins over it, and the reply length cap follows it (220 / 400 / 700 characters). (2) The fixed conversational replies (greeting, thanks, "who are you", out of scope, the plain "hi") vary by language, humour, length and explanation depth. (3) A saved `organise_by` answers only the missing sort key: the request's own key wins; a reference problem or any other missing part is still reported or asked; the preview names the default and how to change it; the yes is unchanged. Previews, confirmations, reports, warnings and errors never vary (tested byte for byte).
- **Checks:** `tests/unit/test_preferences.py` (store, validation, aliases, forget/clear, precedence, other settings kept, unreadable file untouched, damaged entries, instructions and non-instructions, routing); `tests/integration/test_memory_session.py` (persistence across a restart, the commands, clear needs a yes, saved vs session-only, correction, forget, Hinglish and short replies, pause keeps values, organise_by default with explicit key and reference problem, previews and errors unchanged, the model's style line). Frozen D-108 set on `192ba5b` (v1.7): **PASS** with no style and with "replies short; no humour; detailed explanations; language Hinglish" in the context, identical results (searches with a task response 0/60, organising previews 15/17, wrong proposals 0/115, must-ask previewed 0/8); D-101 items 13/18 (M3: 14/18; M15 varied with the prompt, still asked). Real-model conversation across a restart on a scratch home: saved and one-time instructions behaved as above, the model's reply shortened after "keep your replies short from now on" and switched to Hinglish for the session, organise_by previewed by year with the note, values survived the restart, forget/pause/clear worked, the existing `llm` and `mascot` settings were kept. The finalisation walkthrough (indexing, search, OCR, visual search, duplicates, sort, move, undo, history) gives the same output as before.
- **Limitations (minor):** the model's Hinglish replies may use the masculine verb form ("kar sakta hoon") while the fixed replies use the feminine; "short replies" and "detailed explanations" together resolve to short replies; `/memory` prints the whole table after every change; the `llm` and `mascot` settings code still rewrites an unreadable settings file with only its own section (pre-existing; the preferences code does not).

### D-111 M4 extension: safe settings writes, reply-length precedence, custom personality for the chat

Status: **built 2026-12-07** (commits `4ac87d8`, `3be6021`, `99f21c5` and the docs commit after them) · Related: D-110, D-109, D-060

- **Settings writes (a real defect, fixed):** the `llm` (`application/llm/settings.py`) and mascot (`interface/mascot/settings.py`) writers read an unparsable or non-object `settings.json` as empty and rewrote it with only their own section, losing the others. All three writers now go through `infrastructure/runtime/settings_file.update_section`: the other sections are kept, the replacement is atomic (temporary file + `os.replace`), and an existing unreadable file is never overwritten (the write is refused and the file left as it was).
- **Length of each reply** (`preferences.reply_budget`): (1) a length the message itself asks for ("briefly", "in one line", "in detail", "step by step"); (2) for a request to explain ("explain", "why", "how does …", "samjhao"), the `explanations` preference: detailed, or brief = no longer than a normal reply (short if replies are short); (3) otherwise `reply_length`. "Short replies" with "detailed explanations" therefore gives short ordinary answers and full explanations. The model sees "Length for this reply: …" (prompt `interpreter-v1.8`), which also sets the reply cap (220/400/700 characters) and token budget; the fixed replies use the same rule.
- **Custom personality** (`application/personality.py`, prompt `personality-v1`): a request is recognised deterministically ("for this chat, act like …", "be a friendly study buddy …", "be professional and concise", "don't just agree with me", "change your personality to …"); searches and tasks never are. The description is read **once** by the local Qwen3.5 4B into a profile of fixed traits: tone (warm/neutral/direct), formality (casual/neutral/formal), expressiveness (restrained/balanced/expressive), humour, reply_length and explanations (the M4 values), challenge and patient (flags). Unknown fields and values are dropped; middle values (neutral, balanced, normal) carry no style and are dropped so they never override saved preferences; explicit "no jokes" / "witty" words fill a missing humour trait. A reading with no usable trait, an unreadable answer or an unavailable model keeps the previous personality and says so. The profile (not the description) shapes later replies through the same "Reply style" line; the user's words are kept only to show back. No new model call until the personality changes.
- **Lifecycle:** a personality applies to the current session only. "Go back to your normal personality" drops it (and ignores a saved one for this session); "change your personality to …" replaces it; "from now on, always behave this way" (or "from now on, be …") asks yes/no before saving it as the default, kept in the preferences section of `settings.json`; "use my usual personality" restores the saved one; `/memory` shows both; `/memory forget personality` and `/memory clear` remove it. A restart has no session personality.
- **Precedence (lowest first):** Syami's defaults → saved preferences → the saved personality → this session's personality (it replaces the saved one as a whole; its traits replace matching preferences; setting it clears older one-time instructions it covers) → this session's one-time instructions (newer, so they win) → the current message's own instruction (length via `reply_budget`; style via the prompt rule "the message wins").
- **Boundary:** communication only. The style never reaches search, task interpretation, selection, previews, approval, execution, undo, reports or errors (tested byte for byte). **Found and fixed while verifying:** with a personality style in the model's context, the frozen set produced one wrong proposal: M05 "back up results 2 to 5 into D:\Backup\College" read as a move. The task type now has to be backed by the user's own verb (a move needs a move word unless no copy word was said, a copy the reverse, a delete a delete word); a contradicting reading is never rebuilt, the user is asked. All 18 correct D-101 readings keep their type.
- **Checks:** `tests/unit/test_settings_and_personality.py` (every writer against damaged files, other sections kept, normal updates; reply-length combinations; profile validation, middle values, humour words, stored profiles; requests and non-requests; precedence); `tests/integration/test_personality_session.py` (one model call per description, replacement, reset, restart, save only after yes, restore, forget, failures keep the previous personality, no model → nothing changes, personality with M4 preferences and one-time instructions, the message's own length, previews and errors unchanged, no model call on the task path); a verb test in `tests/unit/test_assistant_m3.py`. Full suite 1,495 passed, 5 skipped; pyrefly 55 (baseline).
- **Real model:** 12 descriptions mixing formality, humour, directness, patience, expressiveness, challenge and explanation style: the first run found two defects (the model rejected valid descriptions through an "understood" flag; it filled unmentioned traits, e.g. "casual and chill" → no humour), fixed in `3be6021`; then **12/12** readings contained every expected trait and nothing unmentioned except closely implied traits; a description with an embedded file request ("… and also delete all my old files") gave only the style. A conversation across a restart (scratch home): short ordinary answers and a full explanation under "short replies + detailed explanations", one sentence for "explain this briefly"; the strict mentor pushed back on "keep every download"; replacement, reset, save after yes, restart with the saved default, normal/usual, forget; one model call per description and per conversational reply, none for tasks, `/memory`, saving or resets; the sort preview unchanged; the existing mascot section kept.
- **Frozen D-108 set on `99f21c5` (v1.8):** without a style: **PASS**, identical to the M4 baseline (searches with a task response 0/60, organising previews 15/17, wrong proposals 0/115, must-ask previewed 0/8; D-101 items 14/18). With a full personality style line ("replies short; no humour; detailed explanations; direct, frank tone; formal; restrained; question the user's assumptions …; patient"): **PASS** (0/60, 14/17, 0/115, 0/8; D-101 items 12/18; M05 and O11 now ask instead of previewing). The walkthrough (indexing, search, OCR, visual search, duplicates, sort, move, undo, history) is identical to M4's.
- **Trade-offs and limitations:** a long style line slightly lowers the model's interpretation coverage (one organising item and two D-101 items ask instead of previewing; never a wrong proposal); generated conversational replies can still state wrong facts, and longer (detailed) replies give more room for it (seen once: a claim that undo works only on NTFS drives); a personality needs the language model (single preferences do not); the summary of a personality may list a closely implied trait the user did not say (e.g. "restrained" for a strict mentor), shown so the user can correct it; "change your personality to be more playful" replaces the whole profile rather than adjusting it.

### D-112 Security checkpoint before M5

Status: **done 2026-12-07** · Related: D-071, D-087, D-098, D-106, D-016

Each concern of the independent review was checked against the code and, where it could matter, reproduced before anything changed.

| Area | Finding | Severity | Action |
|---|---|---|---|
| B/C Self-protection and path aliases | **Confirmed.** Protected locations (Windows, program folders, Syami's data folder: database, WAL/SHM, LanceDB, settings, models, journal) were compared with `normcase(abspath)`, so an 8.3 short name or a junction into Syami's data folder planned an approvable move (reproduced; `\\?\` paths were already refused as unreadable). | High | `fsops.real_path` (removes a `\\?\`/`\\.\` prefix, then `os.path.realpath`: 8.3 names, junctions, symbolic links, subst drives; the existing part of a not-yet-existing path) for every protection, collision and duplicate check (`planning._key`). Re-planning at approval re-runs it. |
| C Alternate data streams | **Confirmed.** `report.txt:hidden` as a source, or `dest:evil` as a destination, gave approvable move/copy/recycle previews. | Medium | Refused with a reason (`stream`): tasks act on whole files and folders only. |
| D P-013 pre-check | **Gap confirmed in code, not reproducible here (one volume).** The pre-check took the volume from the path as typed; a path through a junction onto another volume (e.g. a USB drive) would have been checked as C:, bypassing the drive-type and NTFS refusals. | Medium | The pre-check and the post-check's bin queries use the real location. Drive-type, file-system, capacity, margin and post-check rules unchanged; UNC paths stay refused as network drives. No claim beyond D-106's tested scope. |
| F Stale result handles | **Confirmed.** A handle whose document had left the index fell back to the old path, and a path now holding a different file was planned under the old reference. | Medium | A handle is refused ("no longer the file that was listed … search again") unless the document is still indexed and the file at its path has the indexed identity (the same check "open" already used); filesystems without file ids (FAT/exFAT) keep working, still protected by the preview fingerprints. |
| G Terminal output | **Confirmed.** Escape sequences in extracted text (shown in details) reached the terminal; file names may contain bidirectional overrides ("invoice‮fdp.exe" shown as "invoiceexe.pdf"). | Medium | `SafeConsole` replaces C0/C1 controls and bidi controls with "�" in every rendered segment (Rich's own styling untouched; the mascot's Sixel output does not pass through it); real names are unchanged for every operation. |
| A Undo and recovery | **Not reproduced.** Recovery never continues or repeats a destructive step: it inspects the disk, resolves each in-flight operation (identity, digest, `$I` record) and removes only Syami's own `.syami-partial` copy. Undo builds an ordinary preview from journaled result fingerprints (same object, unchanged, old place free) and runs through re-planning, approval and the executor's preconditions. | — | None. |
| E SQLite and LanceDB | **Not reproduced.** Vector and filename hits pass `admit_chunks`/`admit_filenames` (live version in SQLite) and are hydrated with `deleted_at IS NULL`; visual search joins live documents with matching size and time. | — | None. |
| F Multi-turn approval | **Not reproduced.** Any other request drops a pending confirmation or question; approval applies to the exact preview shown and execution re-plans and compares the plan digest; selections carry concrete paths. | — | None (stale handles above). |

- **Checks:** `tests/integration/test_security_d112.py` (8.3 alias and junction as source and destination, `\\?\` path, streams, the pre-check on the real volume, control/bidi output with Rich styling kept, a replaced file behind a handle); all 7 fail on the code before the fix and pass after. Full suite 1,502 passed, 5 skipped; pyrefly 55 (baseline).
- **Deferred (defence in depth, not violations):** a short window remains between the re-plan at approval and each operation (the executor's preconditions compare fingerprints and identities, so a swapped file is refused, but a protected-location check is not repeated per operation); other programs' model caches (Hugging Face, Ollama) are not protected locations; display sanitising replaces characters rather than escaping them visibly by code point.

### D-113 Assistant plan M5: habits suggested, never saved without the user

Status: **built 2026-12-07** (commit `d8194d1` and the docs commit after it) · Related: D-107, D-110, D-111, D-112

- **Specification followed:** D-107 (learning from repeated explicit feedback and corrections only, never from message length or reactions; stated values and corrections always win; habit offers are a suggested `/memory set` command, nothing saved until the user runs it) with the thresholds of the approved plan. One reconciliation with the plan: it had communication habits saved quietly as "learned"; the owner's M5 brief requires explicit approval for every saved preference, so both kinds are suggestions only (the `inferred` source stays unused).
- **Evidence** (counts only, never message text), under `"learning"` in the preferences section of `settings.json`, validated on load: per `key=value`, the number of one-time style instructions (the ones that applied to a session only) and the distinct sessions they came from (at most 10 kept); the keys of the last 5 completed sorts; the suggestions already shown.
- **Thresholds:** a communication habit is the same one-time instruction **5 times across at least 2 sessions**; an organising habit is the same sort key in **3 of the last 5 completed sorts**. A habit is suggested **once**, after the reply or the finished task, as the exact command ("You've sorted by type in 3 of your last few sorts. To keep it as your default: /memory set organise_by type (nothing is saved unless you run it)"). `/memory` lists suggestions not yet accepted.
- **Control:** running the command saves the value as "you accepted a suggestion" (source `confirmed`) with its evidence count; ignoring it saves nothing and it is not repeated. No suggestion when the key already has a saved value (never overwritten or contradicted). `/memory pause` records nothing; `/memory forget <key>` also removes that key's evidence; `/memory clear` removes all of it. The current message and session instructions keep their precedence (D-111).
- **Boundary:** learning is deterministic (no model), runs after a turn or a completed task, never changes a request, search, selection, preview, approval, execution or undo, and any failure is logged and skipped (the turn completes normally).
- **Checks:** `tests/unit/test_learning.py` (one-off and single-session not suggested, five across two sessions suggested once, saved values never contradicted, paused, sort window, accepting/forget/clear, reload and damaged evidence dropped, counts only); `tests/integration/test_learning_session.py` (across a restart, suggested once and saved only when run, ignored suggestions, saved value respected, pause/resume/forget, a failing learning store never breaks the turn, a sorting habit with every sort undone normally and the preview unchanged, an accepted default with an explicit key still winning). Full suite 1,516 passed, 5 skipped; pyrefly 55 (baseline). Frozen D-108 set on `d8194d1` (v1.8): **PASS**, identical to the M4 baseline (searches with a task response 0/60, organising previews 15/17, wrong proposals 0/115, must-ask previewed 0/8; D-101 items 14/18). The finalisation walkthrough is identical to M4's.
- **Limitations:** a suggestion appears once; if the user ignores it, the habit is not raised again unless they forget that preference (which resets its evidence); undone sorts still count as sorts; one-time instructions given while a custom personality covers the same trait are counted like any other.

### D-114 Follow-ups: the approval-to-execution window, undone sorts, re-eligibility, confidence levels

Status: **done 2026-12-07** · Related: D-112, D-113, D-107

- **Approval-to-execution window (confirmed, fixed):** the executor's per-operation precondition re-checked the source's identity and that the destination was free, but not where the destination's folder really was. Reproduced: a two-file move whose destination folder was replaced by a junction into Syami's data after the first move put the second file inside the protected folder. The executor now checks, immediately before each operation, that neither end really lies in a protected place (`planning.in_protected`, the same rule planning uses, on real locations); otherwise that operation is skipped with the reason and the task stops there as usual. A restore's source is the item in `$Recycle.Bin` (validated by the Recycle Bin adapter), so only its destination is checked: without that exception every undo of a delete would have been refused (a test with a bin folder named `$Recycle.Bin` covers it). Sources were already safe (a swapped item fails the volume serial + file index check); nothing could be overwritten (moves never replace, copies are exclusive). No new restriction: the existing protected list, applied once more at execution.
- **Undone sorts:** each sort counted as evidence keeps its task number and session. When an undo leaves the original sort fully undone (`undone` in the journal), that sort is removed from the evidence. A partial or failed undo, or the undo of another task, removes nothing.
- **Re-eligibility:** a shown suggestion is not repeated on its own, but it can still be learned later at high confidence. `/memory dismiss <preference>` turns down what was noticed for it: neither suggested nor learned. Forgetting an automatically learned value counts as dismissing it (it is not learned straight back). `/memory reconsider [<preference>]` makes dismissed and already-shown habits eligible again and lists those that qualify now, as commands (nothing is saved by reconsidering). `/memory` lists dismissed habits; `/memory clear` removes all evidence and dismissals.
- **Confidence levels:**
  - **low:** counted only;
  - **medium:** the approved plan's thresholds (the same one-time instruction 5 times across 2+ sessions; the same sort key in 3 of the last 5 sorts): suggested once, saved only when the user runs the command;
  - **high:** 8 instructions across 3+ sessions with no conflicting instruction for that preference ever recorded, or the same key in 4 of the last 5 sorts made in 3+ sessions: saved automatically as a learned value (source `inferred`, shown in `/memory` as "learned from use", the preview note says "your learned default") with one notice ("Personalization updated: … /memory forget … undoes it; /memory pause stops learning").

  Repetition within one session never reaches high. These are working values: no usage data exists to tune them, so they are deliberately stricter than medium. Automatic saving is limited to `reply_length`, `humour`, `explanations`, `organise_by`; `language` is only suggested. Nothing is suggested or saved over a saved value (a learned value never replaces a stated one), for a dismissed habit, or while learning is paused. Explicit instructions keep their precedence (D-111). A learned `organise_by` fills only a missing sort key in a preview that still needs the yes.
- **Checks:** `tests/integration/test_security_d112.py` (the swapped destination: fails before, passes after; restore from a `$Recycle.Bin` folder: fails without the exception); `tests/unit/test_learning.py` rewritten for the levels (one session never enough, medium once, high saved as learned, conflicts never high, language never automatic, saved values and pause respected, sort levels, a fully undone sort removed, forgetting a learned value dismisses it, dismiss and reconsider, accept and clear, old-format and damaged evidence); `tests/integration/test_learning_session.py` (suggestion then learned default across three sessions with the preview still needing the yes and the request's own key winning; a full undo removes evidence, a partial and an unrelated undo do not; pause, dismiss, reconsider across restarts). Full suite 1,525 passed, 5 skipped; pyrefly 55 (baseline). No interpreter, router or prompt change, so the frozen evaluation was not rerun.
- **Limitations:** a conflicting instruction recorded once rules out high confidence for that preference until `/memory forget`; the high thresholds are unvalidated working values; a learned `organise_by` derived from sorts later undone stays saved (the user can forget it).

### D-115 Security clarification: the check-to-use window

Status: **done 2026-12-07** (commit `ed4e6db`) · Related: D-112, D-114

- **Question:** can a junction swapped in between the executor's per-operation check (D-114) and the filesystem call still redirect an operation into Syami's protected data?
- **Moves, renames, new folders, recycling, removing an empty folder:** the call follows the check within microseconds; a source swap fails the identity check, a move never replaces. Accepted: closing that last microsecond needs handle-relative operations, and only a process running as the user (which can already write to Syami's data directly) could race it. Syami's protected list is a safety rail against mistakes, not a privilege boundary.
- **Copies and moves to another drive: a real gap (low severity), fixed.** After the check the executor hashes the source (minutes for a large file) and only then writes the temporary copy, so a destination folder replaced by a junction during hashing would have been followed. The destination is now checked again right before the temporary copy is written and right before it is published. Tests (swap during the `after_started` and `after_verified` checkpoints) fail before the fix and pass after.
- **Other open findings from D-112:** none meaningful. Other programs' model caches (Hugging Face, Ollama) are not Syami's data; display sanitising by replacement is a presentation choice.

### D-116 Assistant plan M6: persona and short general-knowledge answers

Status: **built 2026-12-07** (commits `235c2a2`, `f61270e`, `9940b05` and the commit after them) · Related: D-107, D-110, D-111, D-102

- **Scope (D-107 and the approved plan):** a persona section in the prompt; short, cautious general-knowledge answers with a deterministic caution and redirect; a gentle redirect after several off-topic turns; style instructions read by the model, saved only with a permanence word. Implementation choice: the off-topic tease is Syami's fixed wording, not the model's (more predictable, no prompt space), so the count is not given to the model.
- **Persona (prompt `interpreter-v1.9`):** a friendly file companion: warm, brief, plain about facts, situational wit, no catchphrases, never sarcastic about the user; may end by turning back to files. Custom personalities (D-111) still shape it.
- **General knowledge:** `out_of_scope` may carry a short answer. Deterministic: at most two sentences; none when the user's message is about code, anything that changes over time (today, news, weather, prices, scores, elections) or medical, legal or financial advice, whatever the model returned; Syami adds its own caution ("from my general knowledge, which can be wrong or out of date", shorter for short replies, Hinglish when chosen) and a redirect to files. The capability text says so. Without the model: unchanged (no answers).
- **Off-topic runs:** counted per session; any file request (search, task, result action, answer, approval) resets the count. From the third in a row the redirect carries a light tease (fixed variants, numbered), plain with `humour off`, never when the turn began with a confirmation or a question waiting (by construction the count has just restarted then).
- **Style instructions in the user's words:** a `preference` kind (`pref_key`, `pref_value`). Accepted only for a known key and value and when the message talks about Syami's style (reply, explain, jokes, concise, Hinglish, sort, …; not just "you"), otherwise the line stays a search. It then follows M4's rules exactly (saved with "from now on" or as a correction; otherwise this session, counted for M5).
- **Found and fixed while verifying (real model):** (1) the larger prompt exceeded the model's 4096-token context, so every model request failed with HTTP 400 (silently: every free-form turn would have fallen back to a plain search); example answers now omit null fields except a task example's task fields (the runtime enforces the schema), and a test keeps the worst-case prompt inside the context; (2) the first compaction removed the task fields' nulls and organising previews fell to 11/17; restoring them gave 14/17; (3) "stop with the jokes please" became a search (no cue word, no fixed pattern): M4's fixed patterns now cover "stop/enough/cut/drop … the jokes/humour".
- **Checks:** `tests/integration/test_m6_session.py` (two-sentence cap and the code/current-events/advice guard; checked preference readings; answer with caution and redirect; no answer for code; tease from the third turn and reset by a search; no tease with humour off or after a waiting question; model-read style saved only with "from now on"; a misread search stays a search; previews unchanged; the prompt fits the context); `tests/unit/test_preferences.py` (more "no jokes" phrasings). Full suite 1,541 passed, 5 skipped; pyrefly 55 (baseline). Walkthrough identical to M4's.
- **Frozen D-108 set (`9940b05`, v1.9): PASS.** Searches previewed 0/60, searches with a task response 0/60, organising previews **14/17** (M5: 15/17; O11 now asks for the rename rule), wrong proposals 0/115, must-ask previewed 0/8; D-101 items 13/18 (M5: 14/18). **M2 test (v1.9): provisional FAIL as at D-102**: validity 80/80, kind accuracy 76/80 (D-102: 74/80), task type 17/18 (13/18), tasks read as searches 0/20, searches read as tasks **2/30** (1/30): two refinements ("the bigger ones, over 5 MB", "actually I meant the final draft one") read as tasks by the model, which the session's structural guard (D-109) keeps as searches (the frozen set's G-R08/G-R09 pass). The model stays off by default.
- **15-turn real-model conversation (reviewed by hand):** short answers with the caution for a haiku, Romeo and Juliet, the moon's distance; the third and fourth off-topic turns teased lightly; weather and a Python script got no answer; a file search reset the run; "could you be a bit more concise with me from now on" was read and saved; answers and cautions then got shorter; "explain it in detail" gave a longer answer; organising, its question, preview and "no" were unchanged.
- **Limitations:** the model sometimes adds its own hedge before Syami's caution (it reads twice); general answers can be wrong (that is what the caution says); the guard words are a fixed list; coverage cost of the longer prompt (O11).

### D-117 The language model's default: on above 8 GB of RAM (amends D-102)

Status: **decided by the owner 2026-12-07** (readiness audit) · Related: D-074, D-102, D-109, D-116

- **Found:** D-102 decided the model stays off by default. The runtime was written before that gate (`f2eb747`, D-095) and never changed: `LLMRuntime.enabled()` treats an unset choice as on unless the machine has 8 GB of RAM or less. So on the owner's 24 GB laptop, with no `settings.json`, the model was on; README, SETUP and ROADMAP said "off by default".
- **Decision (owner):** keep the code's behaviour and correct the record. With no saved choice the model is **on** when the machine has more than 8 GB of RAM and **off** at 8 GB or less (D-074). `/llm off` and `/llm on` save the owner's choice, which then always wins.
- **Why this is acceptable despite the D-102 gate:** the M1–M6 assistant work (D-107 to D-116) was built and evaluated with the model on. The gated failure is a refinement read as a task. The session's structural guard (D-109) keeps those as searches; the frozen D-108 set passes (0/60 searches previewed, 0 wrong proposals of 115). And every model output is validated, previewed and needs a typed yes, so no file can change from a misreading.
- **Changed:** documentation only (README, SETUP, ROADMAP, USER_GUIDE, TECHNICAL_OVERVIEW). No code change.

### D-118 Application readiness audit

Status: **done 2026-12-07** · Related: D-006, D-047, D-059, D-106, D-117

- **Launcher:** `syami.cmd` (repository root). It uses `.venv\Scripts\syami.exe` only; with no arguments it starts `lockin`, otherwise it passes the arguments on. It prints the setup commands if `.venv` is missing, pauses on an error when double-clicked, and never installs or downloads. `.gitattributes` keeps it CRLF. Verified: started through a pseudo-console against the owner's real data folder (greeting, `/status`, `/quit` with a clean stop); `syami.cmd models` from PowerShell; the missing-`.venv` message.
- **Clean clone:** `git clone` → `uv sync --frozen --offline` (18 s, warm uv cache) → `syami.cmd models` and `syami.cmd search … --json` with a fresh `SYAMI_HOME` (exit 0, data folder created). Not verified: a machine without the uv and Hugging Face caches.
- **Real-world validation** (scratch `SYAMI_HOME`, disposable folder next to the repository, deleted afterwards; no personal files used):
  - topic, partial-name, content, passage, type and date searches all correct;
  - an edited file found by its new words, a moved file at its new path, a deleted file gone after `/scan`;
  - a handle to a file deleted outside Syami refused for `details`, `move` and `open`;
  - move, `yes`, `/history`, `/undo`, `yes`;
  - a stated preference saved;
  - restart persistence of workspace, index, history (including the undone task) and preferences;
  - without the search model (empty `HF_HOME`, offline): a limited search on names and words, saying so, with the install command, and nothing downloaded;
  - without the language model: general questions fall back to a search;
  - with the real model: a short cautious answer (first answer 38 s on CPU, cold), an organising question, the preview, and "no".
- **Findings:**
  1. *Fixed:* a folder named with an underscore ("text files in the my_notes folder") became an identifier probe, so the plan was an identity lookup with 0 results. The planner now drops identifier probes inside a named-folder phrase; 4 tests added. Found by the walkthrough with a folder named `Syami_Walkthrough`.
  2. *Owner decision:* the language-model default (D-117).
  3. *Fixed (wording):* a scan stopped by quitting was logged as "failed"; it now says it continues next time.
  4. *Documented, not changed (D-006, results.md "Unsupported files and name search"):* unsupported and failed-extraction files have no filename row, so they are found by the exact name and `name:`, not by plain words. Both paths verified.
  5. *Documented:* on the owner's real workspace (about 9,000 files) the scan takes about 90 s before reading starts, and earlier sessions ended sooner, so no file had been read yet. Leaving the first session open is now in SETUP and USER_GUIDE.
- **Not verified:** the GPU (Vulkan engine not installed); a clean machine; Recycle Bin execution on the host (the delete preview was answered no; E19 covers execution on a disposable volume).
- **Final checks:** pytest 1,545 passed, 5 skipped (1,541 + 4); pyrefly 55 (baseline, none in `src/`); no linter configured; frozen D-108 set PASS (0/60, 0/60, 14/17, 0/115, 0/8, as at D-116); S6 search acceptance passed (no violations); walkthrough identical to M4's apart from paths and timings.

### D-119 Indexing and storage work S0–S8

Status: **done 2026-12-10** · Related: D-118 · Record: [indexing/README.md](indexing/README.md)

- **What:** the plan in `docs/indexing/SYAMI_INDEXING_PLAN_REVIEW.md` (S0–S8): a free-space reserve and
  storage accounting, added after the first large-tree benchmark filled the disk (Group 0); one index owner per data folder,
  schema upgrades under the owner's lock with a backup copy, attempt guards, start-up recovery, batched publication
  behind a flag (Group 1); metadata-first discovery, durable resumable traversal, absence holds, fair scheduling
  across workspaces with the active one first; measured tuning at 1M rows (schema 14 indexes, claim and `/status`
  rewrites, paged re-queueing, pausing between documents).
- **Evidence:** the stage reports and measurements in `docs/indexing/` ([S8_RESULTS.md](indexing/S8_RESULTS.md) for
  the final budgets, limits and what was not measured); real-process kill tests in `tests/integration/`.
- **Database:** schema 10 → 14; an older build refuses the upgraded database; the backup copy and the way back are
  in SETUP §7a.

### D-120 V1 release preparation: the `syami` command and the release contents

Status: **done 2026-12-10** · Related: D-059, D-118, D-119

- **The command:** typing `syami lockin` in any terminal needs a command on the PATH; `syami.cmd` in the project
  folder is not. `setup.cmd` now offers (after `yes`) to add the folder's `bin` (holding only `bin\syami.cmd`,
  which calls the launcher) to the **user** PATH in `HKCU\Environment`, keeping the value's type and announcing the
  change to Windows. Not the project folder itself (it would also expose `setup.cmd`) and not `.venv\Scripts`
  (python, pip). Another Syami folder's `bin` is replaced, so the command means one copy. `setup.cmd
  --remove-command` undoes it; `--check` reports it. Tests: `tests/unit/test_setup_command.py` (PATH editing, the
  registry round trip on a scratch key, and the command run from another folder, in a path with spaces and
  parentheses, with a scratch `SYAMI_HOME`).
- **Release ZIP:** only what users need: the program, `pyproject.toml`, `uv.lock`, `setup.cmd`, `syami.cmd`,
  `bin\syami.cmd`, `tools\setup_syami.py`, README, SETUP, USER_GUIDE and `RELEASE.txt`. Developer documents stay in
  the repository; the shipped ones link only to each other (and README to the repository for developers).
- **Documents:** SETUP gained updating, the way back after a database upgrade, and the command; DEVELOPMENT holds
  the developer setup and release steps; the owner's guides are `GUIDE_OWN_LAPTOP.md` and `GUIDE_SHARING.md`; the
  two research notes moved from the repository root to `docs/indexing/`.
- **Not verified:** the clean-install test on a fresh Windows account (CLEAN_INSTALL_TEST.md), and the command after
  a real PATH change on the owner's account (to be done by running `setup.cmd`).

### D-121 Start-up and onboarding: no broad default, a restored workspace said so, an honest stage

Status: **built 2026-12-10, reviewed by the owner 2026-12-11; committed (`1538c75`)** · Related: D-094, D-097, D-118,
D-119 (S7 coverage), D-120

- **Found (startup audit, 2026-12-10, owner's real data folder read only):** a new release folder reused the data
  folder (`%LOCALAPPDATA%\Syami`, shared by every copy). Its workspace "My user files" (root `<USER_HOME>`) had
  been created by first-run onboarding on 2026-12-05, whose defaults were the whole user folder, its suggested name
  and "Yes, start": three presses of Enter. The returning start showed one line ("Workspace: My user files · about
  9,000 files · preparing files for search (about 5,000 to go)") with no folder, no sign that it was restored, and a
  count taken once at start; `/folders` minutes later showed about 63,000: exactly the start-up count plus the files
  that session's first scan commit had found (the start-up line was a stale snapshot, not a different count).
  `pending_work()` treated a folder as looked at once any scan had *started*, so right after a workspace was
  created the line could say "Ready" with 0 files (reproduced: 0 pending, 0 files, scan running).
- **Onboarding (D-094's options unchanged, their order and defaults changed):**
  - the first question starts on *Specific folders*; *My whole user folder* is third and labelled the largest
    choice; *Not now* stays;
  - the folder window opens in Documents, not the user folder (Enter in the window chooses the folder shown);
  - *Common locations* has no numbers filled in; an empty answer, or folders that are all refused, ask the first
    question again instead of leaving onboarding;
  - the summary says "Nothing is read until you choose Yes"; when a chosen folder is the whole user folder (or
    contains it) or a whole drive, it says so and the confirmation starts on **No**. Other choices start on Yes.
- **Start-up lines** (`interface/render.py` `render_workspace_start`, from `coordinator.workspace_start`):
  "Restored workspace <name> (set up <date>; /workspaces switches or changes it)" for a workspace kept from an
  earlier session, "Workspace <name>" for one just created; up to five folder roots ("… and N more"); the
  workspace's files by `/status`'s categories, each file once (searchable by contents, by name and details only,
  waiting to be read, couldn't be read yet); and one line for the stage:
  - `not_started`: no folder looked at yet;
  - `first_look`: a folder's first look has not reached its end (files found so far);
  - `looking`: a look resumed after a break is unfinished;
  - `reading`: files wait (with S7's measured estimate when there is one);
  - `ready`: only when every folder's look reached its end and nothing waits;
  - `no_folders`: a workspace created without folders (`/workspaces new <name>`) says so and how to add one (found
    in the diff review: it would otherwise have counted as ready);
  - another window indexing is said instead.
  Non-ready lines point to `/status` for live progress: the lines are a snapshot at start.
- **Counts:** the start-up counts are the active workspace's (`status.workspace_progress`: its roots minus its own
  exclusions), the same categories as `/status`; for one root they equal the `/folders` count.
- **`pending_work()`:** None until every folder's look has reached its end (`last_full_check_at`) and none is
  part-way (`folders_to_list`). The eval harnesses that wait on it (`e2e_baseline`, `freshness_churn`) wait for
  the same end state as before.
- **Unchanged:** nothing is scanned before the confirmation (the lane starts with the session but has no folder
  until the workspace exists; verified with the real lane), only chosen folders are indexed, workspaces persist,
  every existing capability and command.
- **Tests:** `tests/integration/test_startup_status.py` (new: the "Ready" defect, test-first; workspace-scoped
  counts; no scan before the confirmation and only the chosen folder after, with the real lane; restored and new
  start-up lines; many folders) and `tests/integration/test_onboarding.py` (no broad default; no preselected
  numbers and asking again; the whole-folder warning and "No" default, also for the user folder picked in the
  window; Yes preselected for specific folders; the window starts in Documents).
- **Owner's review (2026-12-11):**
  - confirmation defaults kept as built: Yes after specific folders the user picked, No for the whole user folder
    or a drive;
  - the mascot's idle word becomes "listening" (it was "ready", which could be read as indexing being complete).
    "Indexing in the background" stays a separate note: the second line beside the small dragon, and now also after
    the summary when only one line is drawn (a narrow window, the text style, no art), where it used to be dropped.
    The lane's yield to a turn is not reported as idle (only a pause is), so the note stays through turns.
    Tests: `tests/integration/test_mascot.py`, `tests/unit/test_background_lane.py` (yielding is not idle).

---

### D-122 Indexing stabilization: batched publishing by default, names of unread files in search, honest status

Status: **built and approved by the owner 2026-12-11; committed** · Related: D-006, D-051, D-056, D-119 (G1.5,
G1.6), D-121 · Source: the indexing accuracy audit (2026-12-11) and the owner's approval of its fixes

- **Batched publishing is the default** (`publisher.py` `DEFAULT_MODE`). `single` stays selectable
  (`{"indexing": {"publisher": "single"}}` in settings.json, or `SYAMI_INDEXING_PUBLISHER=single`) for diagnostics;
  an unknown or unreadable value now means `batched`. Replaces V1_RELEASE_PLAN's "stays off until measured".
  - Measured (1,000 small text files, this laptop, real MiniLM; `single` / `batched` / no setting):
    4.87 / 15.51 / 15.87 files per second; LanceDB 10,174 / 420 / 410 files and 72.7 / 12.3 / 12.2 MB. The default
    is `batched`.
  - 3,000 files stopped after about 1,080 and restarted with the default: resumed to 3,000 of 3,000 in 121 s.
  - Every run: Syami's consistency check empty; no duplicate chunk, orphan row, row outside the live version,
    live version without its rows, or lost document.
  - G1.6 kill matrix, 5 rounds at each of the 5 batch boundaries: 25 of 25 passed, plus the 6 in-process cases.
- **Names of files Syami can't read are searchable** (the D-006 follow-up proposed under "Unsupported files and name
  search"; `documents/names.py`).
  - Unsupported types and files whose reading failed get the same filename row read files have: the name as words
    and an embedding of the name. No content is read, invented or claimed: their content state stays `unsupported`
    or `metadata_only`, and they never get chunk rows. D-006 holds (a name is title evidence).
  - A cycle step after reading (`names`, with the lane's checkpoint before each group of 128) writes the rows: one
    append, a guarded SQLite record (still unread, same name and claim, not removed), the rejected rows deleted. A
    crash leaves only rows that are not live.
  - Kept in step by existing mechanisms: a rename or a metadata change now flags these files for the reconciler too
    (`indexing.py`: a filename row, not only read content); a read that later succeeds publishes a new row and
    retires this one; the reconciler clears a missing row's version so the step writes it again; a rebuild switch
    clears their versions and the step writes them into the new index.
  - Names are embedded one at a time, as in processing (cross-document batching stays deferred).
- **Retrieval evaluations** (frozen dev split, 261 queries, real MiniLM, fresh indexes; before = `e87aea7`):
  - E16 on the synthetic corpus: identical (0 of 261 queries changed; nDCG@10 0.690, MRR@10 0.589). The corpus has
    no unread file, so nothing else could change.
  - E16 with 104 unsupported "distractors" added, each with the exact name of a corpus document (worst case):
    nDCG@10 0.7140 → 0.7109 (paired difference −0.0031, 95 % CI −0.0069 to +0.0007: within O-028's proposed rule);
    MRR@10 −0.0105 (CI −0.0239 to +0.0017); Success@1 0.395 → 0.379 (6 queries lost the top spot); Recall@50
    unchanged. The top results of the queries that lost rank 1 are still corpus documents: the name rows change
    the filename channels' ranks, which reorders same-topic documents.
  - S6 acceptance (invariants 5–10, 791 responses): passed before and after, on both corpora.
- **Library warnings stay out of the conversation.** `configure_logging` puts Syami's log handler on the root logger
  and routes `warnings.warn` to it, so other libraries' warnings go to `syami.log`, not to the console through
  Python's last-resort handler. The extraction child collects its log records and sends them with each reply; the
  parent writes them under `syami.extraction.child`. When the parent's log folder is known, anything the child
  writes straight to stdout or stderr goes to `logs/extraction-output.log`. Verified in a real terminal
  (`syami.cmd lockin`, a damaged and a broken PDF): nothing in the terminal, both "EOF marker not found" warnings in
  the log. `tests/integration/test_quiet_console.py` fails on `e87aea7` and passes now.
- **Status wording** (`status.Unread`, `render.unread_words`, `_ready_words`):
  - failed files are split into "Syami tries again later" (a retry is scheduled) and "couldn't be read after 5 tries
    (not tried again unless the file changes)";
  - "found by name" only when every unread file's name is in search; otherwise "being added to name search (found
    by exact name meanwhile)";
  - files still waiting are "found by exact name meanwhile" (they have no filename row yet);
  - start-up: "All files were ready at the last check" only when every file was read or is of a type Syami can't
    read (the D-121 regression); otherwise "Every other file was ready…; N couldn't be read, and Syami tries them
    again later" or "Finished at the last check, except N files Syami couldn't read…". `WorkspaceProgress.outcome`
    is `complete`, `retrying` or `partial`;
  - `/status` no longer says "all files are ready" before a new folder's first look has finished (found in the
    end-to-end check: it did, 0.1 s after a workspace was created);
  - singular forms ("1 missing file kept … in case it was moved", "1 removed file").
- **Long files:** `/status`'s Activity line names a file that has taken 10 s or more, its size, the step (checking
  it is unchanged, taking out its text, splitting it into passages, preparing N passages for search) and the time
  so far (`documents/activity.py`). No percentage: only the step is known. End to end on a 1.8 MB text file:
  about 15 s splitting into passages, then about 20 s embedding 1,875 passages.
- **Tests:** `test_name_rows.py`, `test_unread_status.py`, `test_quiet_console.py` (new); `test_unsupported_names.py`
  (the pinned limitation now pins the fix); `test_batched_publisher.py` (the default); `test_index_versions.py` (the
  rebuild switch); `test_scheduler_checkpoint.py` (the `names` stage); `search_env.py` runs the name step as the
  cycle does.
- **Owner's decision (2026-12-11):** the four fixes are approved, batched publishing as the default included. The
  filename-only trade-off (the distractor run's small MRR and Success@1 drop) is accepted, because the affected queries
  still return relevant documents at the top and Recall@50 is unchanged, on condition that read documents keep their
  preference over filename-only ones for content queries and exact-name and `name:` searches keep finding them.
  Verified on the distractor index (no ranking change made):
  - **Content queries:** across the 261 dev queries, a filename-only file reached the top 10 eleven times; each time its
    same-named read twin ranked above it, and none was ever first.
  - **`name:`:** found all 104 filename-only files.
  - **Exact filename:** first for 93 of 104. The 11 misses are all `.psd`: the planner treats a query as an exact
    filename only for extensions in its vocabulary (`planning/vocabulary.py` `KNOWN_EXTENSIONS`), which lacks
    `.psd`, `.ai`, `.dmg`, `.sketch`, `.fig`, `.blend`, `.dwg`, `.apk`, `.db` and `.bak`. This predates D-122: on the
    index built by `e87aea7` these files were not found by their exact name at all; now they are found through their
    name row, around rank 20. Proposed to the owner (below).
  - **Tests:** `test_name_rows.py` (a read file ranks above its same-named unread twin for content queries, and
    for its name alone; exact name and `name:` find the unread twin); `test_unsupported_names.py` (exact name,
    `name:`, plain words, no duplicates).
- **Exact filenames with any extension (owner's approval, 2026-12-11).** A query that is an indexed file's exact
  name is an exact-filename probe whatever its extension; exactness comes from the index, never from a dot.
  - `QueryPlanner.plan(..., indexed_filename=...)`: the search coordinator passes a lookup (a live document with that
    `filename_key`). With it, the whole query (or its quoted form) ending in `.<anything>`, or a `name.ext` word
    inside a longer query, becomes a FILENAME probe only when that exact name is indexed. Without the lookup, or when
    it fails, the plan is exactly as before. The vocabulary's extensions, file-type words, `type:` and `name:` are
    unchanged (their plans are identical with and without the lookup).
  - The identity tier already ranks an exact filename first and merges every route by document id, so no ranking
    rule changed and no file is listed twice.
  - Distractor index: the exact filename is now first for 104 of 104 filename-only files (was 93; the 11 `.psd`
    misses included "presentation_skills_worked_examples (1).psd"). `name:` still finds 104 of 104.
  - Tests: `tests/integration/test_exact_filename_any_extension.py` (`.psd`, `.ai`, `.dmg`, `.sketch`, `.fig`,
    `.blend`, `.dwg`, `.apk`, `.db`, `.bak`: exact name first, case-insensitive, quoted, once; `name:`; a `name.ext`
    word in a longer query only when indexed; dotted queries that are not filenames ("version 2.5", "node.js",
    "e.g.", "v1.2.3") and unindexed names plan exactly as before; known extensions and type queries unchanged; a
    read file still preferred for content queries; a failed lookup never makes a filename).
  - Evaluations (frozen dev split, fresh indexes): E16 on the synthetic corpus identical to `e87aea7` (0 of 261
    queries changed); E16 with the 104 distractors identical to D-122 before this lookup (0 changed; the accepted
    trade-off above is unchanged); S6 acceptance passed on both corpora (791 and 793 responses, no violation). Full
    suite 1,977 passed, 6 skipped; pyrefly 206 (unchanged).
- **Outstanding technical debt:** pyrefly reports 206 errors against the documented baseline of 55 (ROADMAP,
  D-118). D-122 adds none. The discrepancy is still to be investigated.
- **Not done (deferred with the LLM latency work, as approved):** embedding batches across documents, CPU
  throttling. **Remaining:** a large unread backlog is named in one pass (about 40,000 names at roughly 15 ms each,
  about 10 minutes in the background, after reading finishes); pending files are found by exact name only until
  read; chunking a very large text file is itself slow (about 15 s for 1.8 MB).


### D-123 Search routing correctness and compact structured output

Status: **built and approved by the owner 2026-12-11; committed** · Related: D-102, D-108, D-109, D-122 (the LLM
latency audit) · Owner decisions 2026-12-11: guard 1a with relevance evidence (not word overlap), router narrowing 1b
only (not 1c), search results only when the guard keeps a search, optional task fields; review of the results:
fix H02 now (status questions without the model), fix M09 if safely possible, task `search_text` required (null
allowed when the files cannot be identified; a missing part is asked, never guessed)

- **Found (latency audit):** with the model on, 33 of the 261 frozen dev searches carry a cue word and went to the
  model first (6-8 s each); it read 13 as off-topic and 1 as chat, so the session showed an off-topic reply and no
  files. No search text it wrote improved a result. Each reply was 83-107 tokens, about 60 of them the `null` fields
  request-schema-v1 required for every kind.
- **1a, the search guard** (`session/coordinator.py` `_search_kept`, `search/topic_evidence.py`): a line the router
  read as a search, which the model read as chat or off-topic, is searched instead when the user's files are
  genuinely about it. Only the results are shown.
  - Never for a line that speaks to Syami (`router.addresses_syami`: you/your/Syami/tum/aap...): the reply stays.
  - Evidence (investigated: word channels and fused scores cannot tell a decoy that shares common words from a real
    match; every decoy was first in both word channels): the guard runs the search without recording it and embeds
    the top 3 results' best passages; on the same passage, the planner topic's similarity must reach 0.45 and the
    whole line's 0.52 (P-014, provisional). A question about something else stays far from a passage that shares its
    words ("what is the capital of France?" vs a capital-expenditure plan: 0.53 / 0.50).
  - Calibration index: the synthetic corpus plus decoys (12 sharing words with off-topic lines, 2 genuinely on their
    topic). The 14 misread searches: 8 kept (the other 6 stay below the floors; 2 of them had no relevant file in the
    top 3 anyway). 28 chat and off-topic lines, with every word decoy present: 0 kept. Same-topic documents: "explain
    dijkstra's algorithm" and "who won the cricket world cup in 2011" now show the user's notes on exactly that.
    Lowering the line floor to 0.50 would keep 2 more searches and the France decoy: rejected.
  - Any failure (no model, no index) keeps the model's reading. Task readings stay with D-109's structural guard.
- **1b, fewer model calls** (`router.needs_model`): a cue the planner already reads in full no longer sends a line to
  the model: a cue inside a constraint the planner took ("created earlier this week"), and "only"/"just" restricting
  the line's own topic to a file type ("only Word documents about Kalman tuning", "notes, docx only"), unless the line
  has a negation or correction ("only Word documents, not the drafts") or another cue. Refinements without their own
  topic ("only the pdfs") and questions about Syami keep the model. 17 of the 33 dev cue searches now skip it.
- **Compact output (request-schema-v2):** each kind gives only its own fields; no other key is allowed.
  - Required: search/refine_search `search_text`; task `search_text` (null when no files are meant) and `task`;
    reference_action `action`, `item`; command `command`; chat `reply`; preference `pref_key`, `pref_value`. Optional,
    left out when not given: task `destination`, `sort_by`, `rename` (rule required; text, with optional), `folder`;
    out_of_scope `reply`. Undo has no field. `needs_clarification` is gone (nothing read it).
  - `search_text` is required for tasks after the first evaluation: llama.cpp's grammar emits required fields before
    optional ones, and with it optional the model wrote `task` and left the reference out ("chuck number 3 into
    D:\Archive"), so move, copy and rename requests asked instead of previewing (D-108 with a style line fell to
    13/17 organising previews, under its limit).
  - Validation is unchanged and stricter in one way: a key outside the schema is refused; a known field left null (the
    v1 form) is still accepted. Grounding, allowed values and every fallback are unchanged. Prompt `interpreter-v2.0`;
    the examples show compact answers.
- **Status questions (H02, owner's review):** a whole line asking about indexing progress is the status command,
  without the model (`router._STATUS_QUESTION`): "is indexing finished?", "how many files are indexed?", "is Syami still
  processing?", "what's the indexing status?" and close forms. Narrow on purpose: "indexing status report pdf", "how
  many files about raft" and "is the thesis done" stay searches; no frozen dev search and no D-108 item changes route.
  In the M2 gate (which sends every item to the model, not through the router) H02's model reading is unchanged; in a
  session the line never reaches the model.
- **"aur" between item numbers (M09, owner's review):** the reference parser accepted "and", "or" and "plus" between
  item numbers but not the Hindi "aur", so the model's "2 aur 5" (for "2 and 5", with a Hinglish reply style), and a
  user's own "2 aur 5", were no reference and the task asked. "aur" is now a conjunction like "and" in the parser
  (`references._NOISE`) and in the model reference check (`interpreter._REFERENCE_FILLER`). Nothing else changes:
  every number must still be in the user's message ("2 aur 7" for "2 and 5" is refused), any other word still makes
  it no reference ("2 aur 5 aur sab"), and the move is a preview that needs a yes.
- **Evaluations (real Qwen3.5 4B, CPU; before = `b7f143b`; after = with the H02 and M09 fixes):**

  | Gate | Before | After |
  |---|---|---|
  | M2 gate (80 items) | validity 80/80; kind 76/80; tasks read as searches 0/20; searches read as tasks 2/30; FAIL (provisional) | validity 80/80; kind 76/80; 0/20; 1/30; FAIL (provisional, unchanged) |
  | D-108 (115 items) | PASS: 0/60, 0/60, organising 14/17, 0/115, 0/8; m5 25/30 | PASS: 0/60, 0/60, organising 15/17, 0/115, 0/8; m5 26/30 |
  | D-108 with "replies short; no humour; language Hinglish" | PASS: organising 14/17; m5 24/30 | PASS: organising 15/17; m5 26/30 |
  | E16 dev (261) | nDCG@10 0.690 | identical (0 queries changed) |
  | 33 cue searches, end to end through a session (calibration index) | files shown 20, off-topic 13; mean nDCG@10 0.41 | files shown 27, off-topic 6; mean nDCG@10 0.59 |

  - **Changed readings, M2:** R09 "actually I meant the final draft one" task → refine_search (now right); R08 "the
    bigger ones, over 5 MB" recycle → gather (both wrong; D-109 searches either); H02 "is indexing finished?"
    command → out_of_scope in the model's reading, which no longer matters in a session: the router sends the line to
    the status command first (above).
  - **Changed outcomes, D-108:** without a style, M15 and O11 now preview (right); with the style, M02, M05, O11 now
    preview (right); M09 "bro shift 2 and 5 to downloads only" previews as before (it asked until "aur" was read,
    above); **M16 "last wali hata do" now offers an undo preview instead of asking** (wrong before and after: gold is a
    recycle preview; nothing runs without a yes). Wrong proposals stay 0/115 in every run. Other changes
    are model kinds whose outcome is the same (no task).
  - **End to end:** 8 cue searches improved (off-topic → files, nDCG 0.65-1.0; one search 0.58 → 0.79), none got
    worse; of 31 chat and off-topic lines only the 2 with same-topic notes changed (to those notes); one "do you upload
    my files anywhere?" answer came from the model instead of the canned chat reply.
- **Latency (final runs):** M2 per request p50 6.2 → 2.0 s, p95 8.3 → 3.7 s; D-108 p50 6.3 → 2.2 s, p95 7.3 → 3.5 s
  (with the style: p50 6.5 → 2.6 s, p95 7.7 → 3.5 s). Measured before the two review fixes, which touch neither path:
  The 8-query benchmark: warm turn median 7.6 → 2.2 s, output tokens 88 → 25; the first request after loading
  (prompt processing) 36.8 → 28.5 s, still the cold-start cost (prompt caching is out of this milestone). End to end
  over the 33 cue searches: model calls 33 → 16, mean turn 7.9 → 2.0 s.
- **Tests:** `tests/integration/test_search_guard.py` (the real embedding model against deliberately matching
  documents: 5 searches kept, 10 off-topic and chat lines declined; the session guard with a scripted model: search
  results only, no reply, nothing recorded when declined, lines speaking to Syami untouched, failures keep the reading,
  task readings untouched); `tests/unit/test_d123_routing_and_schema.py` (cues the planner reads, refinements and
  questions that still reach the model, addressed lines, each kind's fields and order, compact examples, compact and v1
  outputs accepted, unknown keys and other kinds' fields refused).
- **Not done (outside this milestone):** prompt caching, the GPU runtime, streaming, CPU throttling; 1c (sending
  "how to / where / why / when" lines straight to search).
- **Checks:** full suite 2,060 passed, 6 skipped; pyrefly 206 (unchanged). Tests for the review fixes: status questions and the
  searches that share their words, a status question in a session with no model call, "aur" in references and its
  grounding limits.
- **Outstanding technical debt:** pyrefly 206 errors against the documented 55 (D-122); D-123 adds none.

### D-121 follow-up: the start-up status is read from one snapshot

Status: **fixed 2026-12-15, approved by the owner** · Related: D-121, D-122

- **Found:** `test_startup_status.py::test_nothing_is_scanned_before_the_confirmation_and_only_the_chosen_folder_after`
  failed intermittently (2 of 4 runs; 1 of 20 in a diagnostic copy that recorded the database at failure):
  `pending_work()` returned 0 while both files were still pending, and the stage then read `reading`, not `ready`.
- **Cause:** `index_status` counted the files on one connection, closed it, then read the folders with `list_folders`
  on a second connection; `workspace_progress` did the same with `root_folders`. Python's sqlite3 starts no
  transaction for reads, so even on one connection every query is its own snapshot. A scan committing between the two
  reads gave a finished first look with its files not yet counted. Forced at that point: `pending_work()` 0 with 2
  files waiting, and `workspace_progress` `ready` with 0 files (the D-121 defect, briefly). The scan itself is
  consistent: its last files and its completion commit in one transaction.
- **History:** the split read dates from `6aca312` (D-090); it became visible in D-121 (`1538c75`), when
  `pending_work()` and the stage started to depend on folder progress. D-122 added one query between the reads (a
  slightly wider window); D-123 did not touch it.
- **Effect:** the start-up lines drawn right after onboarding's "Yes" (during the new folder's first scan) and `/status`
  could briefly say "ready" with no files; the next read corrected it. `pending_work()` is used only by tests and the
  `e2e_baseline` and `freshness_churn` harnesses, which also wait for an idle lane. Read-only: no file, search or
  stored-data effect.
- **Fix:** `index_status` and `workspace_progress` open one read transaction (`BEGIN`) and read every count and the
  folders on that connection (`folders.list_folders_in`, `workspaces.root_folders_in`; `list_folders` and
  `root_folders` keep their signatures and behaviour). The connection is closed in `finally`, which ends the
  transaction. Stage rules, `pending_work()`, indexing and wording are unchanged.
- **Tests:** `test_pending_work_is_read_from_one_snapshot` and `test_workspace_progress_is_read_from_one_snapshot`
  commit a real scan from another connection between the count and the folder read (inside `_unread`, called between
  them by both old and new code). Before the fix both failed (0 instead of None; `ready` with 0 files); after it, the
  read reflects one moment (None; `not_started`) and the next read sees the scan (2 waiting; `reading`).
- **Validation:** the original test 20 of 20 runs; the diagnostic copy 50 of 50; status, folder, onboarding and
  workspace tests 311 passed, 1 skipped; full suite 2,062 passed, 6 skipped; pyrefly 206 (unchanged).
- **Not evaluated (follow-up):** other readers that combine `list_folders` or `root_folders` with separately read
  counts, such as `/folders`, may show a similar brief mismatch. Not investigated and not a confirmed defect.

### D-124 Real-world reliability validation

Status: **done 2026-12-15** (owner-assigned; M9 "real-root reliability run") · Related: D-043, D-121, D-122, D-123,
EVALUATION §3 "Reliability on real folders" · Raw reports: `eval/local/indexing/` (git-ignored)

- **Conditions:** the owner's laptop: i5-13450HX (16 logical CPUs), 23.7 GB RAM (6.9-7.5 GB available at start),
  Windows 11 Home 10.0.26300, Balanced power plan, CPU only (torch 2.13.0+cpu, 10 threads), Python 3.12.10,
  SQLite 3.49.1, LanceDB 0.37.1; the language model not installed in the scratch data folders (not needed for
  indexing). C: had 59-62 GB free; the real-folder runs used a 50 GB guard floor (owner, 2026-12-15), the synthetic
  runs the default 60 GB. Real-time antivirus state and file-cache state were not controlled.
- **Real folder (owner's consent: Documents only, read only, scratch data folder):** 65,563 files listed (65,530 with
  readable metadata, 64.3 GB; see the discrepancy note below), mostly
  machine data: 30,836 images, 29,112 of types Syami can't read, 5,068 text files (about 1 GB, mostly JSON), 245
  CSV, 154 PDF, 14 Office files. New harness `eval/indexing/real_folder_run.py`: `SessionCoordinator()` as
  `syami lockin` builds it; session A killed with `taskkill /T /F` mid-reading, session B resumed and stopped
  normally; process tree and catalogue sampled every 5 s; then the checks below. Three runs (A+B minutes: 25+15,
  12+6, 8+3). Only counts, ranks and extensions were recorded.
  - **Read only:** a metadata snapshot (path, size, modified time of every file) was identical before and after
    every run.
  - **Discovery converged exactly:** 65,429 files catalogued. Accounting (re-verified by a separate read-only walk
    with Syami's own ExclusionPolicy, D-125): 65,563 files listed; 101 excluded by the default rules (65,462
    eligible); 33 of the eligible files have paths of 260 characters or more and cannot even be stat'ed while
    Windows long paths are off (the harness's snapshot of 65,530 files is the 65,563 less these 33): 65,462 − 33 =
    65,429. The first look took 15.8 s; the look after a restart 12.6 s.
  - **Reading** (run 1): 8,059 files in session A (25 min), 7,818 of them images through OCR (about 5.4 files/s);
    244 large text files in session B (15 min, 0.27 files/s). 28,014 files were still waiting at the end.
    **Estimate, not measured:** at least about 6 h more of an open session to finish reading this folder: 23,018
    images at the session-A pace (about 1.2 h) and 4,661 text files at the session-B pace (about 4.8 h; one
    15-minute sample of large JSON files, so uncertain either way). Not included: 186 CSV and 137 PDF files (scanned
    pages go through OCR), the name step for the 29,112 unreadable-type files (about 7 min at D-122's 15 ms a name)
    and visual encoding of the 30,836 images, for which no rate at this scale has been measured (D-104 measured 21
    images).
  - **Resources** (process tree): CPU at 58-61 % of the whole machine (median per run; about 9-10 of 16 logical
    CPUs) throughout; peak private memory 2.32 GB, working set at most 1.04 GB, 3 processes; 22 GB read and 1.8 GB
    written in run 1's session A. Data folder 644 MB after 8,303 files read (`/status`: search data 583 MB, of
    which about 356 MB older versions cleared over time).
  - **Recovery:** 3 hard kills with 11, 8 and 15 files mid-read. Each restart restored the workspace and read its
    first new file after 26 s, 16 s and 10 s; no row was left `processing`; the consistency check
    (`find_inconsistencies`) was empty after every run.
  - **`/status`:** counts, unreadable paths ("some paths unreadable"), names "found by exact name meanwhile" and the
    storage lines matched the catalogue.
  - **Search** (run 3, 4,359 files read; the product search path; 60 sampled files each): a file's exact name, for
    names no other file has: first 30 of 30; `name:` 30 of 30 in the top 10, 25 first. 40 % of this folder's files
    share their exact name with another file. When 31 or fewer files share it, the sampled file was always listed;
    it was missed only at 35 or more, which an exact name cannot single out. A quoted literal 8-word phrase from a
    read file's own text found that file 48 of 56 times; **8 did not (6 with no result at all): not investigated,
    open.** The same phrase unquoted, when no other file holds it: 29 of 29 found, 20 in the top 10, 6 first
    (MRR@10 0.36). Runs 1 and 2's search figures are not used: their sampling was flawed (letters-only phrases that
    were not literal; names mostly shared) and was fixed for run 3.
- **Synthetic, guarded harnesses (one run each, 310-document fixture):**
  - `e2e_baseline.py`: fully indexed in 36.8 s (S8: 60.3-68.5 s); peak private 1.84 GB (S8 1.86); independent
    reader p95 79 ms while indexing (S8 140-153 ms) and 83 ms idle; no reader error. First publication 15.6 s and
    first content hit 20.4 s, against S8's 6.6-7.9 s and 13.6-16.0 s: the first embedding call (model load) took
    16.2 s in this run. One run: not attributed.
  - `freshness_churn.py`: edit + `/scan` invalidated in 0.36 s and current in 0.72 s; delete + `/scan` 0.42 s; edit
    while closed, after restart 0.67 s and 1.36 s. Unchanged design limits (S0 §8): an edit is not seen until the
    next scan (here 60 s without one), and a same-size, same-modified-time change is not detected.
- **Fixed: the `/status` time estimate disappeared while files finished fast.** `processing_rate` used the latest
  50 finished files and gave nothing when they spanned under 10 s of work: at more than about 5 files/s, and sooner
  with batched publishing (D-122), which finishes up to 64 files at once. On the real folder there was no estimate
  for about 15 minutes of session A while 7,800 images were read. Older files are now added (up to 2,000) until the
  sample spans 10 s of work; where the latest 50 already did, the result is unchanged. Test:
  `test_the_estimate_is_measured_when_files_finish_fast_and_in_batches` (failed before). In run 3 the estimate was
  shown throughout.
- **Findings not fixed (not small, or outside this milestone):**
  1. Files with paths of 260 characters or more are not indexed when Windows long paths are off (33 here):
     indexing does not use the `\\?\` prefix (file tasks do). `/status` says some paths were unreadable.
  2. Quoted-phrase misses (8 of 56, above): cause found in D-125 (no overlap between merged passages).
  3. The estimate uses the recent pace, which varies by about 20 times between images and large text files: during
     the image phase it said about 1 h, during the text phase 24-31 h; the measured mix suggests about 6 h.
  4. Indexing uses about 60 % of the machine's CPU for as long as it runs (no throttling: deferred in D-122 and
     D-123).
  5. The 29,112 unreadable-type files' names reach plain-word search only after all reading (D-122's name step);
     on this folder that is hours. Their exact names work meanwhile.
  6. The synthetic first result came later than at S8 (above); one run.
- **Not verified:** reading to the end on a real folder; visual-search encoding and OCR quality on real images;
  search quality with owner-written queries and judgments (E12, handwritten queries); folders with mostly prose
  documents; other machines (8 and 16 GB), the GPU, a clean install, outside users.
- **Acceptance** (EVALUATION §3, "Reliability on real folders": convergence; invariants hold; no unexpected
  deletions): **invariants held and nothing was deleted or changed in 3 runs with 3 hard kills; discovery converged
  exactly. Reading did not converge within the time box** (estimated about 6 h more), so convergence is met for
  discovery only.
- **Checks:** the new test and the status, startup, unread-status, workspace and session tests (15 files): 318
  passed, 1 skipped. The full suite was not rerun (last: 2,062 passed, 6 skipped, D-121 follow-up). pyrefly 208:
  the 206 baseline plus `real_folder_run.py`'s two sibling-module imports (`disk_guard`, `winmetrics`), the same
  error every `eval/indexing` script has.

### D-125 M9 closure: the remaining evaluations, D-124's loose ends, log privacy and the offline workflow

Status: **done 2026-12-15** (owner-assigned, owner away: routine decisions taken independently) · Related: D-023,
D-055, D-104, D-105, D-106, D-108, D-122, D-123, D-124 · Raw reports: `eval/local/reports/` (git-ignored)

**D-124 loose ends**
- **Quoted-phrase misses, cause found.** A scratch copy of 300 readable files from the owner's Documents (consented
  folder, read only; copies under numbered names, deleted afterwards), indexed by the product, then 300 literal
  8-word phrases from their own text, quoted: 242 found their file; **55 missed because the phrase crosses a
  passage boundary** (it is in the file's text but in no single stored chunk); 3 were not kept whole by the
  planner (quote characters in the phrase). Cause: the chunker overlaps pieces only when it splits one long line or
  paragraph; consecutive lines or paragraphs are merged into chunks **without overlap**, and a quoted phrase is
  verified inside one chunk (D-007, §14.5). Line-based data files (JSON, here) hit this most. **Not fixed:** the fix
  (carry the last line or two into the next merged chunk) changes every stored chunk (a CHUNKER_VERSION bump that
  reprocesses every file), grows the index and needs E16/S6 re-runs: a product decision. Proposed to the owner;
  documented for users (USER_GUIDE §13: quote a part within one line or paragraph).
  - Also confirmed: an operator word inside quotes (`"id: 4, name: x"`) is read as an operator and the quote
    dropped, so the search can return nothing. This is D-055's recorded edge rule ("quotes around an operator are
    kept as text; the operator stands"), still awaiting the owner's review; none of the 300 sampled misses came from
    it. Documented for users; not changed.
- **File counts:** re-verified (D-124 entry corrected): 65,563 listed, 101 excluded by default rules, 33 long paths
  that cannot be stat'ed, 65,429 catalogued; the harness snapshot's 65,530 is 65,563 less the 33.
- **Long paths:** 33 of 65,563 files (0.05 %) on the owner's Documents. Practical effect: those files are absent
  from search, and `/status` says only that some paths couldn't be read. Workaround documented (SETUP §8,
  USER_GUIDE §13, README): a shorter folder path. Turning on Windows long paths (an administrator setting) is
  untested with Syami and was not tried (no system changes).
- **Measurements and estimates re-checked:** CPU is the process tree's CPU time over wall time and 16 logical CPUs
  (correct as "% of the whole machine"). The 6 h estimate was stated too firmly: it is now "at least about 6 h",
  with its basis (session-A image pace, one 15-minute session-B sample of large JSON files) and what it leaves out
  (CSV and PDF files, the name step, visual encoding of 30,836 images, never measured at this scale) in D-124.

**Evaluations (M9 scope)**
- **E16 test split, scored once** (`run_e16_baseline.py --rebuild --split test`; the runner now refuses a second
  test run). Product code at `ad3b7d7` (uncommitted then: evaluation runners and documents only). Fresh index of the
  synthetic corpus (311 files, 25.8 s). 245 gated test queries; 2 clarifications, both answered by gold match.
  **nDCG@10 0.685 (95 % CI 0.660-0.710)**, MRR@10 0.574 (0.527-0.622), Recall@10 0.411, Recall@50 0.685 (0.636-0.732),
  Success@1 0.420 (0.359-0.482); warm search p50 38 ms, p95 71 ms. Dev at the same commit and index: nDCG@10 0.690,
  MRR@10 0.589 (identical to D-122/D-123). The dev-tuned pipeline holds on held-out queries. By stratum the pattern
  matches dev (explicit and quoted queries high MRR, low Recall@50 by design; topical and paraphrase queries find the
  topic but rarely rank the exact target first).
- **E2 test split, scored once** (`run_e2.py --split test`, plan level): planner v2 (D1) has **0 harmful hard
  constraints** on all 245 test queries and the 69 failure-bank queries; it beats B1 on missed explicit constraints
  (0.061 vs 0.355), enforcement (0.922 vs 0.388), ambiguity flagged (0.966 vs 0), date field (1.0 vs 0.235) and
  topic-token recall overall (+0.071, CI +0.050 to +0.092). **One signal:** paraphrase topic-token recall −0.034 (CI
  −0.062 to −0.007; dev −0.010, not significant, same direction). Inspected (the test split is scored, so reading it
  cannot tune anything): 6 of the 9 affected queries lose only closed-class words the gold keeps ("when", "who",
  "because", "should"), which D1 drops by design; 3 lose topical words: "recently" in "least recently used" (read as
  a date cue), "needs/wants/savings" (read as a path-like token), "documents" and "recall". By E2's rule this is a
  confirmed, small regression on that metric, attributed to those rules; retrieval on the same strata is unaffected
  in E16 test (paraphrase nDCG@10 0.698). Not changed (changing planner rules after scoring the test split would
  tune on it).
- **E5, dense-retrieval input** (`run_e5_e11.py`, dev, E16 index, paired bootstrap): the whole normalised query
  instead of the planner topic: nDCG@10 +0.000 (CI −0.007 to +0.009), MRR@10 −0.020 (−0.042 to +0.001), Success@1
  **−0.042 (−0.081 to −0.008)**. Better on hedged queries (nDCG@10 +0.051, significant), worse on descriptive,
  explicit restrictive and plain explicit ones (all significant). Rule: adopt only with a significant gain. **P-001
  (the planner topic) is decided** for V1.
- **E11, filename-vector channel** (same runner): without it, nDCG@10 +0.010 (CI −0.004 to +0.023), MRR@10 +0.021
  (−0.007 to +0.049), Success@1 +0.035 (−0.012 to +0.081), none significant; hedged queries improve significantly
  without it (nDCG@10 +0.080). Rule: keep the channel only with a significant gain, so **the rule's outcome is to
  drop it. Not applied:** the channel also carries the name embeddings of unreadable files (D-122), which the
  synthetic corpus does not contain, so this run measured only half its use; removing it changes ranking and needs
  the owner's decision and the D-122 distractor check. Pending the owner.
- **E1, E3: blocked.** Both need the handwritten slice (`eval/local/handwritten_queries.jsonl`, D-044), which does
  not exist. E3's own rule leaves the decision open with fewer than 10 handwritten type queries: D-005 (restrictive
  only) stays.
- **E4: not run.** The perturbation slice was never built. D-125's real-file phrase measurement answers part of its
  question (a hard phrase can exclude its own file: here through chunk boundaries, not wording). D-007 stands.
- **E9: partly done.** The clarification rate was measured in S6; the necessity part needs "materially ambiguous"
  annotations that nobody has made. Inconclusive on necessity.
- **E10: deferred** (D-047). Computable (98 dev queries with a strict-preferred constraint, about 490 judged items at
  ranks 6-10) but it needs a group-aware scorer that does not exist; alternative groups only matter when a
  strict-preferred constraint misses. P-009 stays provisional.
- **E14: deferred** (D-047): a parameter grid needing override hooks in execution; P-003 stays provisional.
- **E13 performance: partial.** Measured: channel latency at 100k chunks (E6, E7: vector p95 82-157 ms, FTS 5.7 ms);
  end-to-end warm search p95 71 ms on 311 files (E16 test) and 79 ms from an independent reader during indexing
  (D-124); catalogue and store scale (S8). Not measured: end-to-end search at 50k chunks of real data. P-008's memory
  part (≤ 800 MB resident with the model loaded) is **not met while indexing with OCR and the visual model** (working
  set up to 1.04 GB across 3 processes, D-124). P-008 stays provisional.
- **E22 hardware profiles: partial.** The 24 GB machine on CPU only: indexing and memory (D-124), language-model
  latency (D-123: per request p50 2.0-2.2 s, p95 3.5-3.7 s; the first request after loading 28.5 s), search
  latency (above). GPU: not measured (the Vulkan build is not installed; installing it is a download that needs
  approval). 16 GB and 8 GB: not measured; an approximation on this machine needs the owner's approval of the method
  (EVALUATION §3.2). Inconclusive for those profiles.
- **E12 real files: blocked** on the owner's four choices (results E12). Generated-fixture gates pass (D-058).
- **E18 test: not available.** The owner replaced the full E18 dataset with focused sets (2026-12-05): the M2 gate
  (provisional FAIL, 1/30 searches read as tasks) and the frozen D-108 set (PASS), both last run at D-123 with the
  same model and prompt (no interpreter change since). The D-108 set was used during M3-M6 development, so it is not
  a held-out test; no held-out interpretation test exists. Inconclusive.
- **E20, E21 finals: dropped** by owner direction (D-104, D-105); real-model smoke tests only.
- **Real-root reliability:** D-124.
- **No-network workflow: PASS** (`eval/run_offline_privacy_check.py`, new). A disposable fixture with planted
  names, contents and image text plus 30 synthetic documents; the real product path in a scratch data folder with
  Syami's own logging; HF_HUB_OFFLINE **not** set; every Python process of the run (the session and its
  extraction child) refuses and records any non-loopback socket connection, datagram or name lookup (an audit hook
  via `sitecustomize`); the language-model server's connections read from `netstat`. Workflow: indexing (extraction
  child, OCR, visual model, search model), searches by content, exact name and image text, `/status`, a
  plain-language move through the language model ("could you put number 1 into <path>") previewed, `yes`, `/undo`
  previewed, `yes` (the file was back), `/history`, a general question answered by the model. Result: 44 socket
  events in 2 Python processes, **all loopback; no refused attempt**; the model server's sampled connections all
  loopback. Not covered: model downloads and `setup.cmd` (which use the network by design, with consent).
- **Log privacy: one defect found and fixed, then PASS.** The first run found Syami's data-folder path in
  `syami.log` ("This Syami process … is the indexing owner of C:\…\home"). By default that folder is
  `%LOCALAPPDATA%\Syami`, whose path holds the Windows user name. The message no longer names the folder
  (`owner_lock.py`; test `test_the_indexing_owner_message_does_not_name_the_data_folder`, failed before). Rerun: no
  planted word, query, file or folder name, or fixture path in `syami.log` or `extraction-output.log`.
- **Checks:** `test_logging_privacy.py` and `test_index_owner.py`: 13 passed. The evaluation runners ran as recorded
  above. Full suite not rerun.
- **Owner decisions this leaves:** the chunk-overlap fix (and its reprocessing); E11's rule outcome for the
  filename-vector channel; D-055's quotes-around-operator rule; the handwritten queries (E1, E3); E12's four choices;
  approval of a 16/8 GB approximation method (E22); the GPU build download.

### D-126 M10 preparation: documentation review and a release-install rehearsal

Status: **done 2026-12-15** (preparation only; M10 is accepted by the owner) · Related: D-059, D-117, D-120, D-124,
D-125, ROADMAP M10

- **Release-install rehearsal** (not the clean-machine test): `tools\build_release.py` at `1690203` →
  `syami-0.1.0-1690203ed0.zip` (0.6 MiB, 153 files, sha256 `8bb6f223…`), unzipped to a disposable folder with a space
  in its path, on the development laptop with warm uv and Hugging Face caches and uv forced offline
  (`UV_OFFLINE=1`). CLEAN_INSTALL_TEST steps:
  - 1 the hash matches; 2 one folder with the expected contents;
  - 3 `syami.cmd` before setup: the "not set up yet" message, exit 1;
  - 6 `setup.cmd`: steps 1-4 ok in 79 s, the PATH question answered "no" (skipped as worded), "Setup complete", exit 0;
  - 7 `setup.cmd --check`: "Everything is in place.", exit 0; 8 setup again: 7 s, exit 0; `syami.cmd models`: exit 0;
  - 9-13 through the installed copy's own `.venv` and code, driven by a script (not a terminal), with a scratch data
    folder: a workspace on a three-file folder ready in 7.1 s; a meaning search ("how to track a robot position with
    noisy sensors") ranked the robotics note first; `move 1 to <folder>` previewed, `yes`, done; `/undo` previewed,
    `yes`, the file back; after a restart the workspace was restored and searchable at once.
  - Not covered here, and only a clean account or machine can show them: installing Python and uv, the search-model
    download, the first-run onboarding in a real terminal, the PATH command and `syami lockin` in a new terminal,
    closing the window during indexing, uninstalling. The user PATH was checked afterwards: unchanged.
- **Documentation review against D-121 to D-125** (README, SETUP, USER_GUIDE, CLEAN_INSTALL_TEST; changes in
  D-125's commit): added the long-path limit, the hours a large first indexing takes and its CPU use, how to read the
  time estimate, and the quoted-phrase limits; CLEAN_INSTALL_TEST step 10 now uses `/status`'s current words (it
  expected "readable", which `/status` no longer prints). M10's documentation scope otherwise exists: the user guide
  covers interpretation, operators, content states, safety, undo limits and limitations; ARCHITECTURE has diagrams;
  SETUP §10 records the packaging assessment (no standalone executable, D-059); EVALUATION §5 is the evaluation
  report.
- **Needs the owner (M10 cannot be finished without them):**
  1. the clean-machine test: a new Windows account or a VM, following CLEAN_INSTALL_TEST exactly (about an hour);
  2. the demo recording (README's "What a session looks like" is the script);
  3. at least one outside user following the guides (M10's acceptance: someone installs from the documentation
     alone and completes the demo);
  4. the old repository `data/` folder (D-022): keep or delete;
  5. release acceptance, and the open decisions listed in D-125.

### D-127 Owner decisions after M9: operators inside quotes are text; passage overlap deferred; filename vectors kept

Status: **decided by the owner 2026-12-15; the first implemented** · Related: D-007, D-055, D-122, D-125, E11

- **Operators inside quoted phrases are literal text** (supersedes D-055's edge rule "quotes around an operator are
  kept as text; the operator stands"). `"id: 42, name: Alpha"` is one phrase. An operator whose own value is quoted
  (`folder:"college projects"`, `name:"quarterly report"`) is unchanged: its operator word stands outside the quotes.
  - Code: the planner's operator stage skips an operator that starts inside a balanced quote pair (the same pairing
    rules as §8, now one helper, `quote_candidates`). Planner 2.1 → **2.2**.
  - Tests: `test_operator_words_inside_quotes_are_text` (4 forms, double and single quotes) and
    `test_operators_outside_quotes_and_quoted_operator_values_still_work` in `tests/unit/test_planner_v2.py`; all 5
    fail on planner 2.1 (run against HEAD's source extracted to a scratch folder) and pass on 2.2.
  - Unchanged evidence: no frozen gold or failure-bank query has an operator inside quotes; E2 dev and failure bank
    and E16 dev are identical to planner 2.1 (0 harmful; nDCG@10 0.690). The E2/E16 test splits are not re-scored.
  - Checks: the unit suite and every integration test that plans or searches (61 files): 1,208 passed, 1 skipped.
  - Documents: QUERY_ARCHITECTURE §8, USER_GUIDE §5 and §13.
- **Passage overlap: deferred.** The limit (a quoted phrase across a merged-chunk boundary is not found, D-125) is
  documented: README limitations, USER_GUIDE §5 and §13, GUIDE_SHARING §5, QUERY_ARCHITECTURE §8.
- **The filename-vector channel is retained.** E11's rule outcome (drop) is not applied: the channel's value for
  the names of unreadable files (D-122) has not been evaluated, and the synthetic corpus has none.

### D-128 M10: release readiness work (demo, documentation review, clean-install automation, outside-user test)

Status: **done 2026-12-15** (owner-assigned; M10's acceptance is the owner's) · Related: D-120, D-124, D-126, D-127

- **Demo** (`docs/DEMO.md`, `tools/demo.py`): `make <folder>` builds a disposable demo folder from synthetic corpus
  documents, generated screenshots, dummy installers and duplicates; `check <base>` builds one and runs the demo's
  typed lines through the real session (route → execute → render) in a scratch data folder, with the language model
  when installed (read only from Syami's store), and writes a transcript. **Final run: 22 of 22 steps as expected**
  (search by topic and type; a date refinement through the language model; OCR text; a complete list; move, yes,
  undo, yes; organise with a question, sort by type, undo; duplicates; create folder; a batch-rename preview; guided
  clean-up; history), the demo folder indexed in 10 s. PRODUCT §4's planned script differs in four places (recorded
  there); DEMO.md is the realised one.
  - **Incident in the first rehearsal (my error; recorded in full).** The first script used "organise my Downloads
    folder" and answered `yes`. "My Downloads" is the user's real known folder whatever the workspace: Syami
    previewed `C:\Users\<name>\Downloads` (as designed) and the script approved it, so **1,161 of the owner's real
    files (23.5 GB) were sorted into 10 type folders**; the script's next lines (`/undo`, `yes`) reversed it. Verified
    on disk from that session's task journal: all 1,161 files back at their original paths, none left in a sorted
    folder, all 10 created folders removed (the undo reported 1,171 of 1,171 steps done). Same-volume moves keep file
    dates; only the Downloads folder's own modified time changed. It broke the rule against modifying personal files
    in tests. **Prevention:** the demo lines use the demo folder's full paths, and `check` now inspects every source
    and destination of a pending preview before typing `yes` and answers `no` if any lies outside the demo folder;
    DEMO.md tells the recorder the same.
- **First-time-user documentation review** (README, SETUP, USER_GUIDE, GUIDE_SHARING, CLEAN_INSTALL_TEST): the
  language model described as a separate install before "on by default"; SETUP's first-indexing paragraph replaced
  (its 10,000-files figure was stale) and made consistent with D-124 (exact-name finding while waiting, hours for
  large folders); model commands say to run them in the Syami folder; unreadable files' names described as after
  D-122; D-numbers removed from shipped documents (results.md is not shipped); exact phrases explained in USER_GUIDE
  §5; GUIDE_SHARING's limitations brought up to date (24 GB test laptop, long paths, quoted phrases). Every slash
  command in the shipped documents exists in the code (21 checked, plus `/search all`).
- **Clean-install test, automated** (`tools/clean_install_check.ps1`, Windows PowerShell 5.1, run with
  `-ExecutionPolicy Bypass` for that process): checks the account is clean, the hash, unzipping to a path with a
  space, the pre-setup message, the Python check, setup (interactive, timed), `--check` online and offline (offline
  needs the person), a second setup, then uses the installed copy on its own test folder in a separate data folder
  (index, a meaning search, move/yes/undo/yes, a restart), walks the person through steps 9-15 asking pass or fail,
  verifies the uninstall, and writes a Markdown report next to the ZIP. **Rehearsed here** (`-Rehearsal`: warm
  caches, uv offline, person steps skipped and reported as skipped) with the `1690203` ZIP: steps 1-8 passed (setup
  24 s), the four automatic checks passed, 8 steps skipped. Two script defects were found by the rehearsal and fixed
  (a parameter named like PowerShell's automatic `$input`; native stderr stopping the script under
  `ErrorActionPreference = Stop`). The user PATH was checked afterwards: unchanged.
- **Outside-user test** (`docs/OUTSIDE_USER_TEST.md`): preconditions, what to tell testers (a test folder, not their
  real files), ten tasks with done-when criteria, six questions, a record table and the pass rule (at least two
  testers complete tasks 1-9 from the documents alone, no safety problem or open blocker).
- **Not done here (needs the owner):** the clean-account run itself, the recording, outside testers, the old
  `data/` folder, release acceptance.
- **Follow-up review of the automation's safety boundaries** (owner-requested after the incident, 2026-12-15).
  - **Weaknesses found in the guard as committed in `7810ab7`:** (1) it acted only on the literal line `yes`,
    while Syami approves on `y`, `ok`, `okay`, `do it`, `go ahead`, `haan` and others (`router._YES`); (2) it
    checked only file-task previews, while a yes also approves opening a risky file (which launches it), removing a
    workspace, importing or removing a model, clearing memory, or turning the language model on; (3) it compared
    paths by string prefix, so `..` and junctions inside the demo could escape; (4) deletes, restores and moves to
    another drive inside the demo were allowed, though they use the host's Recycle Bin; (5) nothing verified that the
    session used the scratch data folder and only the demo workspace; (6) script lines were not checked.
  - **Safeguards now** (`tools/demo.py`):
    1. `script_problems`: before anything starts, a task line naming a known folder outside a `{demo}` path, or
       naming no folder by `{demo}` and no result number, stops the rehearsal;
    2. `verify_disposable`: after the workspace is created and before any line, `SYAMI_HOME` must be the scratch
       data folder, the session's database (the default path when it was built with defaults) inside it, exactly
       one workspace, whose only root is the demo folder; otherwise nothing is typed;
    3. `run_line`: every line is routed first; when the session would take it as an approval (`RequestKind.APPROVE`,
       whatever the words), it is replaced by a `no` unless the pending confirmation is a file task whose every
       source, destination and bin item resolves (realpath, case, `..`, junctions) inside the demo folder and which
       has no recycle, restore or cross-drive step (`refusal_reason`, `outside_demo`);
    4. `check()` replaces `WindowsRecycleBin.recycle` and `.restore` with a failure in its own process.
  - **Tests:** `tests/unit/test_demo_safety.py` (20: nested, root and case-different paths inside; absolute,
    sibling-prefix, parent, `..` escapes, another drive and a real junction to outside refused; plans with any
    outside, recycle, restore or cross-drive step refused; the shipped script passes the lint and six dangerous
    lines fail it; the environment check passes for a confined session, including one built with defaults, and
    refuses a database elsewhere, a second workspace, another root, an extra root, a parent root, no `SYAMI_HOME`
    or a different one) and `tests/integration/test_demo_guard.py` (10, a real session with "Downloads" redirected
    to a fake profile folder under `tmp_path`, the preview asserted to target that fake folder: a sort of "my
    Downloads folder" refused for `yes`, `ok`, `do it`, `y`, `okay` with the folder byte-for-byte unchanged; a move
    to an absolute outside path refused; a delete inside the demo refused; a workspace removal refused; a nested
    folder creation and a move inside the demo approved). 30 passed. Against a copy of the old guard, 6 of the 10
    session tests fail (the four other approval words, the delete, the non-file confirmation).
  - **Second incident, during that comparison (my error):** with the old guard the delete test really ran and
    recycled the test's own 43-byte file into the host's C: Recycle Bin. It was identified read-only (one item, its
    origin a pytest temporary folder) and removed by its exact `$R`/`$I` files; no other bin item was touched. The
    session tests now replace the Recycle Bin calls with a failure in their fixture, so a regressed guard fails the
    test instead of reaching the bin.
  - **Rehearsals after the changes:** `tools\demo.py check` 22 of 22 (the guard refused nothing scripted).
  - **Same review of the other scripts that type into a session:** `tools/clean_install_check.ps1` now stops at once
    on an account that is not clean (step 15 would delete real Syami data), refuses `-Rehearsal` without an explicit
    `-Target`, and its automatic use approves only a file task inside its own test folder with the Recycle Bin
    replaced by a failure; rehearsed (no failure; the unclean-account stop verified on this machine, nothing
    unzipped). `eval/run_offline_privacy_check.py` gained the same approval guard and Recycle Bin stub; rerun: PASS.
    The outside-user checklist now warns testers that "my Downloads" and similar words mean their real folders.
  - **Before the clean-account test (`0611836`):** setup.cmd, tools/setup_syami.py, README, SETUP, GUIDE_SHARING and
    CLEAN_INSTALL_TEST name Python 3.12.10 and its download page (later 3.12 releases are source-only, so "the
    latest 3.12" had no Windows installer); setup.cmd's message was run as a block to check its escaped brackets.
    `clean_install_check.ps1` now writes its report on every ending (`complete`, `python-missing`, `not-clean`; it
    used to stop at the Python step without one). All three endings were exercised with the rebuilt ZIP
    `syami-0.1.0-0611836dad.zip` (sha256 `3e3fcd3c…`): `not-clean` on this machine (nothing unzipped);
    `python-missing` with Python hidden from that one process's PATH (step 4 passed on the new message, which
    printed as intended); `complete` as a rehearsal (setup 24 s, no failure, 8 person steps skipped). The user PATH
    was checked afterwards: unchanged.


### D-129 After the clean-install test: simpler onboarding, visible progress, one-step model installs, context

Status: **built 2026-12-15** (owner-assigned after the owner's clean-install test on a new Windows 11 Standard account:
install, setup checks, search model, indexing, search and opening files all worked without the language model) ·
Related: D-007, D-065, D-092, D-094, D-109, D-121, D-122, D-124, D-127, D-128

**P0, core experience**
- **The start question could be answered by accident (defect).** The confirmation after naming a workspace was an
  arrow-key choice preselected on *Yes* for specific folders (D-121), so the Enter that answered the name could start
  indexing. It is now a typed question: `yes` or `no` (also `y`/`n`), asked again for anything else, Enter alone
  included (`onboarding.confirm`; owner rule, overriding D-121's preselection). The summary before it is shorter
  (the folders, what is left out, /exclusions for details; the whole-user-folder warning kept). After `yes`:
  "Workspace X created. Preparing N files for search" (the count once the first look ends, within 3 s for a small
  folder; otherwise "Looking through your folders"). The start-up lines are not printed again right after.
- **Progress while files are prepared** (`interface/progress.py`): a line under the input, fed by a background
  thread every 3 s (the prompt never waits for the database): "Looking through your folders… N files found so far";
  "Preparing files for search: X of N ready ▕█████░░░░░▏ about 5 minutes left" (or "estimating time…" until a pace
  is measured); "✓ All N files are ready to search" for 10 s when it finishes, with unreadable files counted. Nothing
  appears for work that finishes within 2 s (a small folder).
- **Estimates per kind of file** (`status.remaining_seconds`): each kind (pictures, PDFs, text, office files ...) at
  its own recent pace, a kind without one at the overall pace, "estimating" when no pace exists. Answers D-124's
  finding (pictures about 20 times faster than large text): a test folder with 200 pictures at 5/s and 40 text files
  at 0.25/s now estimates 200 s; the old blended pace gave 1,361 s.
- **One-step installs of the optional models** (`application/models/installer.py`,
  `infrastructure/models/download.py`): `/models install language|visual` in a session, `syami models install
  language|visual [--yes]` in a terminal, and `setup.cmd` step 6, which offers both with their sizes (about 2.7 GB;
  about 610 MB) and installs only after a typed `yes`.
  - Sources are those the catalog pins (D-065): the llama.cpp b12774 CPU archive from GitHub's release (archive
    SHA-256 pinned; only the catalog's files are taken out of it), the Qwen3.5 4B weights from Ollama's registry by
    their SHA-256 digest, CLIP from Hugging Face at its pinned revision. A copy already on the computer (Ollama's
    store, the Hugging Face cache) is used instead of downloading. Every file is then imported through the existing
    verified import (size and SHA-256), and the downloaded copy removed. This is the owner's decision replacing
    D-092's "local import only".
  - The downloader: HTTPS only; resumes a partial file with a Range request after a dropped connection, a retry or
    the next run; restarts cleanly if the server ignores the range; retries with backoff; fails at once on 401, 403,
    404 or 410; deletes a file that does not match its checksum; Ctrl+C keeps the partial file for later.
  - Before anything starts: the download size and the free space needed (downloads, store copies and a margin) are
    shown, and the install is refused without that space. After it: a health check: the language model answers its
    self-test; the visual model loads and encodes a phrase. `/models` lists what is missing with the commands.
  - **Not verified: a real download.** No model was downloaded in this work (owner rule: no model downloads without
    approval). The URL forms are standard for GitHub releases and Ollama's registry, but untested against the real
    servers. The first real install, the owner's clean-account test with "yes" at setup's step 6, is the test.

**P1, intelligence**
- **Follow-up questions about one result** (`router.passage_question`, `coordinator._passage`, `find_passages`):
  "where is drones mentioned in file one?", "what does 2 say about budgets?", "does R1.3 mention kalman?", "find
  raft in the second" are answered from that file's stored passages (no new search, no model): up to three excerpts,
  the exact phrase first, then every word, then some (a plural matches its singular), with the page, slide, line or
  sheet when stored, the words in bold; or "isn't mentioned in <file> (in the text Syami could read)". The results
  list is not repeated. The reference must parse as a result reference, so "find notes in the Downloads folder"
  stays a search. Number words: "file one", "item two" (and a lone "one"); "the first one" keeps meaning the first.
- **Places in file tasks** (`tasks/syntax.Places`, `_place`): with the active workspace, "here", "this folder", "my
  workspace", "the current workspace folder" mean its folder (with several folders, Syami asks which); "a folder
  called X" means a new folder X in the workspace (never the real Documents when X is "Documents"); a bare name
  ("the archive") means the one existing folder of that name inside the workspace (asked when several, said when
  none). Known-folder words alone ("to Downloads") keep their meaning: the user's real folders, as the preview
  shows. Names with separators, drive letters or ".." are refused; junctions are not followed when looking for a
  name. "create a folder named Temporary inside the current workspace folder" (the clean-install test's request) now
  previews `<workspace>\Temporary`.
- **"it", "this file"**: the one result last looked at (details, open, a follow-up question) or the only result of
  the latest search, written into the request as its reference so the preview names it; otherwise "Which file?".
- Unchanged: preview, explicit yes, the re-plan at approval, protected-location and collision checks, the journal
  and undo; the language model still only reads requests (D-109).

**P1, usability**
- `cls`, `clear` and "clear screen" typed alone clear the screen (the clean-install test's `cls` was searched);
  `/clear` and `/cls` already did. Nothing else is reset.
- **The mascot:** no longer drawn above the input line. Each answer starts with one marker line, "✦ Syami" with a
  short summary ("found 3 files in College"), between the request and the answer; the small dragon appears only while
  a request runs and at start-up. Trade-off: a picture before every answer would repeat a 4-row graphic, which the
  owner asked to avoid.
- Repetition: the "details <n> · open <n> · …" reminder is shown under the session's first results only.

**P2, results**
- A "Best match" line above a ranked list names the top result and why, in words ("its name and its contents
  match"). The Match column starts with high, medium or low, from what matched, never a score: high for an exact
  name, path or phrase, or name and contents together; medium for contents, OCR text or a visual match; low for name
  or details only, or a result that misses a preference. Complete lists get no label. Retrieval is unchanged.

**Tests** (new or changed): `test_onboarding.py` (typed confirmation never preselected; Enter alone re-asks; the
created message), `test_startup_status.py` (the file count after yes), `test_progress_line.py` (5),
`test_workspace_priority.py` (the per-kind estimate; fails on the old code), `test_mascot.py` (the marker line; the
input line never erased), `test_conversation_context.py` (9: follow-ups, number words, workspace places, "it", two
folders, a junction), `test_model_install.py` (14: resume after a dropped connection, a server ignoring ranges,
checksum mismatch, cancel and resume, HTTPS only, 404 at once, the pinned URLs, plan sizes, extraction of only the
pinned files, a local copy used instead of a download, no space, a failed download, `/models install` in a session),
`test_setup_command.py` (setup's offer), `test_result_labels.py` (2); `test_session.py` and `test_organise.py`
updated for the clearer destination answers.

**Not done or not verified:** a real model download and install (above); the progress line and the marker in a
real terminal session (they were exercised through tests and the scripted session, not watched in Windows Terminal);
estimates for kinds Syami has not yet read in a session start as "estimating"; "move all PDFs" still needs a
complete list (`/list pdf files`), as before (D-098); the language model's own reading of the new place words is not
re-evaluated (D-108's set was not rerun; the deterministic parser handles them first).

### D-131 Foundation fixes, calibrated search evidence, and whether the language model is needed

Status: **built and measured 2026-12-16** (owner-assigned after the D-130 investigation; D-130 was a report, with no
change) · Related: D-060, D-089, D-108, D-109, D-123, D-124, D-127, D-129, E11, E16

**Baseline** (commit `4c3c477`, measured from a pinned worktree): suite 2,131 passed, 7 skipped; pyrefly 208; E16 dev
nDCG@10 0.690; D-108 109/115 with the model.

**Ablation set.** `eval/d131/ablation_v1.jsonl`: 101 items (12 commands, 10 precise requests, 43 indirect descriptions,
8 ambiguous, 20 irrelevant, 8 conversations) on a 333-file disposable workspace (the synthetic corpus plus 23 realistic
files), frozen at sha256 `b6ac1cfc…`. Relevance comes from the corpus plan (which documents contain the paraphrased
fact), not from any search. **Limits of this set:** the developer wrote it, after D-130, so the command and
acknowledgement items name things D-131 set out to fix; only the indirect, precise and ambiguous categories are evidence
of general quality. One gold error (COM02) was corrected and the set frozen again before any configuration was scored.

| Items right | A: old, model off | B: old, model on | C: new, model off | C: new, model on | C with search first (prototype) |
|---|---|---|---|---|---|
| Commands | 2/12 | 2/12 | 12/12 | 12/12 | 12/12 |
| Precise requests | 9/10 | 9/10 | 9/10 | 9/10 | 9/10 |
| Indirect descriptions | 36/43 | 33/43 | **41/43** | 37/43 | **41/43** |
| Ambiguous | 7/8 | 7/8 | 7/8 | 7/8 | 7/8 |
| Irrelevant | 2/20 | 3/20 | 18/20 | 18/20 | 18/20 |
| Conversations | 1/8 | 1/8 | 7/8 | 7/8 | 7/8 |
| **All** | 57/101 | 55/101 | **94/101** | 90/101 | **94/101** |
| Turns that asked the model | 0/119 | 29/119 | 0/119 | 19/119 | 5/119 |
| p95 per turn | 166 ms | 3,894 ms | 212 ms | 3,438 ms | 283 ms |

- **Where the model helps (measured):** the frozen D-108 set, unchanged by D-131: 109/115 with it (PASS), 87/115 without.
  All 22 gains are file tasks in free wording (English and Hinglish). Its 29 calls on lines not shaped like an
  instruction gained nothing.
- **Where it hurts (measured):** of the 43 indirect descriptions it was asked about 15, improved none, and answered 5
  as general-knowledge chat instead of searching (4 of them are found without it). D-123's guard did not catch these.
- **Wrong previews:** none in the new build; the old one proposed two renames without the extension (right file, wrong
  name). On D-108, none in any configuration. Asking instead of guessing was scored as right.
- **Cost (measured; i5-13450HX, 23.7 GB RAM, CPU only):** 2,526 MB model + 47 MB runtime on disk (the embedding model
  search needs is 88 MB); 3.2 GB of memory while loaded; warm requests p50 2.6 s, p95 2.7 s; first request 33 s, of which
  loading is 2–3 s and the rest the first pass over the instruction prompt (D-130 wrongly called it model loading).
- **Recommendation (owner decision):** keep the model as an optional capability for free-wording tasks, and ask it about a
  line not shaped like an instruction only when the search finds nothing confident ("search first"). The prototype is in
  the harness (`run_ablation.py --search-first`), not in the product.

**Retrieval.**
- *Evidence strength and abstention* (QUERY_ARCHITECTURE §15.5). Thresholds from E16 dev and 30 development negatives, by
  a rule stated before choosing (keep ≥ 99 % of relevant top-10 results and ≥ 98 % on paraphrases, then remove the most
  irrelevant ones): words ≥ 0.5 or cosine ≥ 0.40; keeps 99.7 % (paraphrases 99.3 %), removes 96.7 %. On development data
  strong results were relevant 99.9 % of the time, good 91 %, weak 1.5 %. 3 of 30 negatives still get a confident result
  (shared everyday words: "chess opening traps").
- *E16* with confident results first, paired: dev nDCG@10 0.690 → 0.704 (+0.014, CI +0.004 to +0.025); **held out 0.685 →
  0.718 (+0.033, CI +0.018 to +0.051)**, MRR@10 0.574 → 0.596, Success@1 0.420 → 0.441; paraphrases 0.698 → 0.839. No
  stratum fell. The held-out split was scored once for D-131 (`--split test --final-for D-131`), its second scoring ever.
- *Fusion* (`eval/d131/fusion_experiment.py`, dev only, five variants, not corrected for multiple comparisons): removing
  the filename-vector channel's vote +0.011 nDCG@10 (CI +0.003 to +0.020), a quarter vote +0.008 (+0.001 to +0.016),
  score-aware variants +0.004 (not significant) and +0.008. **Nothing was changed** (D-127 keeps the channel).

**Fixes.**
- *OCR was missing from every clean install.* `uv.lock` was never regenerated after M8, and setup installs exactly the
  lock. Reproduced with fresh environments: the old lock installs no OCR package and leaves pictures `ocr_unavailable`;
  the new one (only the 8 approved packages added) reads a PNG, a JPG and a scanned PDF. `test_lock_consistency.py`.
- *The white line:* the prompt has a bottom toolbar only while there is progress to show (confirmed in the emitted
  terminal codes).
- *Rename* keeps the file's extension unless a known one is typed. *Estimates* need 5 files and 3 s of work, not 20 and 10.
- *Workspace-wide tasks* ("move all PDFs in Inbox to temp", "delete empty files in the workspace") take their files from a
  rescan and a complete list, never from ranked results. Result words keep their meaning; same-named folders are asked
  about; files already in the destination are left out.
- *Folders from disk* ("list folders", "show me the temp folder"), *evidence* ("what matches?"), *acknowledgements*, the
  `empty` filter, bare type words after a command ("find images"), filters in /help.
- *Found on the way:* `modified:<2024`, documented since M4, never parsed; it does now, and a test reads every filter /help
  shows.
- *Model requests* are counted by purpose (`/llm status`) and no longer made for tasks the parser reads.

**Latency** (p50, old → new): search 73 → 77 ms; "move them to temp" with the model on 3,026 → 391 ms; "what matches?"
3,785 → 50 ms; workspace-wide move: a 2.2 s question → a preview in 0.5 s; free wording unchanged (1.8–2.7 s).

**Checks:** suite 2,193 passed, 6 skipped; pyrefly 208; plan-level E2 unchanged; search invariants pass; D-108 PASS, identical to the baseline;
demo rehearsal PASS. The demo caught one regression the suite had missed ("show me all images in the Downloads folder"
read as a folder's name); fixed, with a test.

**Not done or not verified:** Windows Terminal was not watched by a person; a clean Windows account was not used (fresh
Python environments on this machine were); picture-search scores are not calibrated (the visual model is not installed
here); pictures indexed without OCR are not read again by themselves (SETUP, troubleshooting); indirect queries written by
real users are still missing (D-044).

### D-132 Dynamic result counts, and OCR in the clean-install check

Status: **built and measured 2026-12-16** (owner-agreed release tasks 1 and 2) · Related: D-105, D-128, D-131

**Result counts.** The first page is now every confident result (D-131's *strong* and *good*), however many, and no
weaker file after them; `more` shows the weaker ones. Before, it was at most 10 rows, with up to 3 weaker files or more
where a weaker preferred file ranked above a later section's confident ones.

*Evidence:* 254 ranked development queries (E16 dev split, the E16 index, MiniLM; the held-out split was not read).
Confident results per query: median 16, p90 17, maximum 46; more than 10 in 224 queries.

| First page | Rows | Relevant rows | Precision |
|---|---|---|---|
| Before | 2,378 | 1,686 | 0.71 |
| D-132 | 3,782 | 3,489 (of 3,583 returned) | 0.92 |

Of 667 weaker rows shown after a confident result, 3 were relevant.

- *Decisions:* the order changes only in the session (`confident_first`), so result numbers have no gaps and the engine's
  ranking and scores do not change. No upper limit: the largest list was 46. With no confident match, the three closest
  files are still listed and said to be probably unrelated (D-131). Lists by file details keep pages of 10.
- *Also corrected:* a narrowed set (`exclude 1`, `only the pdfs in R1`) showed its parent's number of matches; the
  companion's line counted weaker files as found.
- *Checks:* full suite 2,194 passed, 6 skipped, 1 failed: a test that expected the old pages of 10, updated and passing
  since (the suite was not run again in full). pyrefly 208, the baseline. `tools/demo.py check` PASS. D-131's set without
  the model: 94/101, the same seven misses as before. Not rerun with the model.
- *Limit:* the corpus is synthetic, with about 16 related files per topic; counts on real folders will differ.

**OCR in the clean-install check.** `tools/clean_install_check.ps1` used only text files, so a build without the OCR
packages passed it. It now makes a picture and a scanned PDF with neutral names and requires each to be the first result,
with an OCR passage. In rehearsal (uv offline, warm caches) the D-129 ZIP fails exactly these two steps and a ZIP of
`8829c1b` passes all 13 automatic ones. *Not done:* fresh downloads, a clean Windows account, the steps that need a person.

### D-133 Five matches to a page, with next and previous

Status: **built 2026-12-16** (owner's decision) · Amends: D-132 (how the matches are shown, not which)

D-132 listed every confident match at once: a median of 16 rows and up to 46. They now come 5 to a page, with the
position (`Showing 1–5 of 34 matches.`) and `next` / `previous`.

- *Unchanged from D-132:* which files are matches, their order, and their numbers. Every match is reachable, and no page
  of matches contains a weaker file.
- *Weaker files only on request:* `next` was another word for `more`. It now stops at the last match and says how many
  weaker files there are; `more` goes on to them. With no confident match, the three closest files are still listed.
- *Follow-ups:* the page is only a position kept beside the result set. `details`, `open`, `exclude`, `filter` and tasks
  use the whole set's numbers from any page. "What matches?" explains the page on screen.
- *Not paged:* `syami search` outside a session, where no `next` can follow, prints every match; `--json` is unchanged.
- *Lists by file details and visual search* keep pages of 10, with the same position line and commands.
- *Checks:* full suite 2,200 passed, 6 skipped. pyrefly 208, the baseline. `tools/demo.py check` PASS. Not tried by a
  person in a real terminal.
- *Also corrected:* the clean-install check's search step expected an unrelated file below the right one, so it failed on
  every build since D-132, which lists no unrelated files. It now requires the right file to be the first one listed.

### D-134 The search model ships in the release; release-candidate walkthrough fixes

Status: **built 2026-12-18** (owner's approval of option (b), 2026-12-18) · Amends: D-129 (model installs), D-131 (progress line), D-133 (results display)

**Why.** On the release-candidate test account, setup stalled while downloading `all-MiniLM-L6-v2`. huggingface.co
redirects the weights to its Xet CDN (`us.aws.cdn.hf.co`). From this network that host was unreachable on TCP 443 at
times, and reachable minutes later (curl downloaded the file at about 10 MB/s, with the right SHA-256). The cause is
outside Syami, and setting `HF_HUB_DISABLE_XET=1` did not avoid it. Setup also captured the download's output, so a
stall looked like a silent wait.

**Model delivery.**
- *Bundled:* the release ZIP carries the 11 pinned files of the search model in `models/all-minilm-l6-v2`, with
  `LICENSE.txt` (Apache-2.0) and `NOTICE.txt` (source, revision, unmodified). `tools/build_release.py` takes them from
  a verified model store (`--model-from`), checks each file's size and SHA-256 against the catalog of the commit being
  built, and stops on any mismatch. The repository holds only the licence files (`.gitignore`).
- *Setup step 3:* `syami models import all-minilm-l6-v2 <bundle> --yes` with the network turned off. This is the
  existing verified import: it checks every file again, then the model must load offline.
- *Fallback:* without the bundle, or when it fails its check, setup runs `syami models install search --yes` with live
  output. The new `search` pack fetches each pinned file through Syami's own downloader (`/resolve/<revision>/<path>`)
  instead of `snapshot_download`. That downloader has 30 s timeouts, 4 attempts with backoff and a visible "trouble
  reaching <host>, trying again (n of 4)" line. It resumes `.part` files with Range requests and verifies size and
  SHA-256. Its error names the host that actually failed, after redirects. Files already complete in the staging
  folder are not fetched again.
- *A partial Hugging Face cache* no longer counts as a local copy: every pinned file must be there at its size.
- *Kept optional and never bundled:* the language model and visual search.

**Walkthrough fixes.**
1. *Time left:* no placeholder until a pace is measured; whole minutes under 10, then 5-minute steps.
2. *Match column:* the label and the kinds of evidence (`high · name, content`). The reasons stay in "what matches?"
   and `details`.
3. *Below 100 columns:* each result is a two-line card: the name, then folder · type · date · match. No fact is
   dropped.
4. *`create a folder called Moved`* with no place: the workspace's folder when it has exactly one. With several
   folders, Syami asks which. With none, the earlier guidance. The preview and `yes` are unchanged.
5. *"What is the current directory we are in", "where am I"* show the active workspace and its folders, not a search.
   Searches that share the words ("current directory notes", "where are the invoices") stay searches.
6. *Task preview:* the action, the item, its folder → destination, the count, warnings, blocks and the question. These
   lines were removed: the routine undo note (kept for recycling, moves between drives and copies that cannot be
   undone) and the Recycle Bin line (kept at 80 % of its limit). The complete-list note is now one line.
7. *A redundant question:* `syami models install … --yes` no longer prints "Type yes to install".
8. *The progress bar* shows the file name and, with no known total, an indeterminate bar instead of "0/? bytes".

*Checks:* full suite 2,218 passed, 6 skipped. pyrefly 208, the baseline. `tools/demo.py check` PASS. A real fallback
download into an empty store installed and loaded the model. The install rehearsals from the new ZIP (offline from the
bundle; the download fallback with an interruption) are in the release record. Not tried by a person on the test
account; the owner runs that manual validation.

### D-135 Everyday requests are understood, not searched; a conversation evaluation

Status: **built 2026-12-19** · Amends: D-100 (complete lists), D-129 (folder words), D-131 (folder listing) · Records a
tension between D-132 and QUERY_ARCHITECTURE §16.1

**Why.** In the owner's walkthrough, 19 observations. Most had one root cause: the router's last rule sends every line
it does not recognise to search. "Show me the contents of …", "yeah, the 4 one", "show more", "bring all files out of
temp and delete temp", "create a folder containing all Markdown files" followed by "name the folder MD TEST", "rename
MD_TEST to MD_Files" and "send this to my email" all became searches. Without the model, nothing caught them; with the
model on, several were still never offered to it. A second cause was narrower: "Only MD files." was a ranked search, so
PDFs followed the Markdown files.

**Approach.** No new layer. The existing deterministic stages were made to cover the common shapes. Anything they
cannot read still goes to the model when it is on, or is searched as typed when it is off. The model still only
interprets, and every file task still gets a preview and needs a yes.
- *Router* (`session/router.py`):
  - folder contents (`contents_listing`): "what's in the X folder" now lists its files and subfolders (it listed only
    subfolders, D-131);
  - a filler reference ("yeah, the 4 one");
  - more page-turn wordings, "where" and "history" questions, and "how many …";
  - "It has PDFs too. Only MD files.": the last sentence is the instruction;
  - leaving a type out ("leave out the md files");
  - narrowing the latest results ("just the java ones", "only the ones in notes"). A name narrowing that matches no
    file falls back to the free-form path (model, or search), so "only the recent ones" still reaches the model;
  - a plain "Syami can't do that" for requests outside its abilities (convert, email, send, …).
- *Task syntax* (`tasks/syntax.py`):
  - existing files and folders by bare name ("rename MD_TEST to MD_Files");
  - "put"/"place" as move;
  - correction lead-ins ("actually … instead");
  - empty-out ("bring all files out of temp (into X) and delete temp"): every file moves up, then the folder is
    removed with the existing `REMOVE_EMPTY_FOLDER`, which skips a folder that is not empty. Undo recreates the folder
    before moving the files back.
- *Clarify* (`tasks/clarify.py`): "create a folder containing <items> (called N)". Without a name, Syami asks for one,
  and the answer is the name alone ("name the folder MD TEST" gives `MD TEST`).
- *D-100 extension* (`search/execution.py`): a metadata-only search whose criteria are all hard is a complete list,
  like one that starts with "all". "Only MD files." lists every Markdown file and nothing else.
- *Kept as D-129:* a destination that does not exist and is not introduced as new ("move them to Archive") still gets a
  question, not a new folder. Making a bare unknown name a new folder was built, measured, and then withdrawn: two
  D-129 tests encode the question, and a typo would propose a folder. This is an open product decision.

**Evaluation.** A conversation harness (`eval/conversation/`):
- a synthetic corpus of 31 files, restored for every scenario;
- 60 complete conversations: 40 dev, and 20 held out, frozen before tuning (SHA-256 `16c7426aed2bdb16…`) and never used
  for tuning;
- checks of outcome kinds, types, paths, page positions, previews and the real filesystem after each turn;
- safety checked separately by snapshots, with the Recycle Bin sandboxed.

The baseline is `40417ee`, graded with the same harness.

| Model off | Baseline | D-135 |
|---|---|---|
| Dev conversations | 20/40 | **40/40** |
| Held-out conversations | 8/20 | **16/20** |
| Turns (all) | 64/113 | **107/113** |
| Unauthorised destructive operations | 0 | **0** |
| Turn latency, median / max | 0.05 s / 3.4 s | 0.07 s / 3.5 s |

| Model on (the installed local model) | Baseline | D-135 |
|---|---|---|
| Dev conversations | 23/40 | **40/40** |
| Held-out conversations | 9/20 | **16/20** |
| Turns (all) | 68/113 | **107/113** |
| Unauthorised destructive operations | 0 | **0** |
| Turn latency, median / max | 0.07 s / 47.9 s | 0.08 s / 52.1 s |

With the model on, every D-135 scenario was settled before the model was consulted. These figures therefore measure
routing and context, not the model's conversational quality, which this harness does not score.
*(Corrected in D-136: this was not measured per turn. The D-136 harness counts model calls, and the model is
consulted on some turns. The figures above stand as measured.)*

The four held-out failures, unchanged and reported as they are:
- *H08* expects a Recycle Bin step, where D-135 removes the emptied folder (never a deletion of contents);
- *H11* expects a second page after a 10-item complete list (D-133 pages complete lists at 10);
- *H20* expects "move 2 and 3 to Archive" to make Archive (kept as D-129);
- *H17* "copy the budget spreadsheet to temp" names a file by description, which the parser cannot resolve. It explains
  the form instead; that case needs search-then-act.

**Grading notes.**
- A plain type in a ranked search is strict-preferred (D-005), so a ranked list fails only when a file of the type
  follows a file of another type.
- D-132 lists confident matches before weaker ones, so order is checked within each of the two tiers. This differs from
  QUERY_ARCHITECTURE §16.1, which orders every satisfying result first. With D-132, a weaker image can follow a
  confident PDF ("all images including a car"). The tension is recorded here, not resolved; the design document is
  unchanged.

**Non-regression.**
- *E16, dev, paired on one index:* all 261 queries are identical per query (nDCG@10 unchanged).
- *M5 assistant set, model off:* every D-107 limit is the same as on 2026-12-16 (searches previewed 0/60, wrong
  proposals 0/115, must-ask previewed 0/8, organising 9/17 as before).
- `tools/demo.py check`: PASS.

*Checks:* full suite 2,231 passed, 6 skipped; pyrefly 208 (baseline unchanged); `tools/demo.py check` PASS (23 steps); E16 dev identical per query on a paired index; M5 `--no-model` limits unchanged. Not run: M5 with the model.

---

### D-136 A larger conversation evaluation; root-cause fixes for follow-ups, wording and file details

Status: **built 2026-12-19** · Amends: D-100 (complete lists, approved by the owner on 2026-12-19), D-135 (a
correction, below) · Keeps: D-129 (an unknown destination is asked about), the clean-up report, the bare-year
ambiguity (D-011)

**Why.** D-135 was measured on 60 conversations over 31 files. That is too small to show whether the routing
generalises. The overhaul brief asked for a substantial synthetic filesystem and multi-turn evaluation in both modes,
and for failures to be fixed at their cause.

**Evaluation v2/v3** (`eval/conversation/corpus2.py`, `build_scenarios2.py`):
- *Corpus.* 91 synthetic files in a nested workspace (University semesters, Work, Personal, Archive, Inbox, temp,
  same-named files and folders, empty folders, hidden files, near-duplicate content). It is restored for every
  conversation.
- *Sets.* Three disjoint pools come from one generator:
  - dev2: 121 conversations, 235 turns;
  - heldout2: 121 conversations, 234 turns, frozen;
  - heldout3: 121 conversations, 236 turns, frozen (SHA-256 `0b4d0602…85ec75687`).

  Each pool uses its own wordings, file topics and folder names. The disjointness is asserted when the pools are built.
- *Coverage.* Keyword, phrase and sentence searches; enumeration and file-detail filters; identification by content;
  rename, move, copy and organise; compound lines (search, create a folder and act); narrowing and widening; "move
  those" into a new folder; corrections; clarifications; page turns; undo; collisions; stale items; unsupported
  requests.
- *Grading.* After each turn the harness checks:
  - the outcome kind, sources, destinations, page position, types and names;
  - the real filesystem after the yes.

  Safety is checked separately: every turn is snapshotted and the Recycle Bin is sandboxed. Each failure is tagged
  with a stage: interpretation, selection/reference, context, planning/validation, or reply.
- *Rule.* A frozen set is scored once and never used for tuning. heldout2 was scored once (below), then its failures
  guided fixes, so later heldout2 figures are development figures. heldout3 was frozen after that and has never
  guided a fix.

**Root causes found, and fixed in the shared code** (none is a phrase-specific branch):
- *Interpretation:*
  - other words for an operation were read as searches ("duplicate", "back up", "make a copy of", "change the name
    of", "call X Y", "take X and move them", "X should go in Y", "clear out X", "revert"). They are now one closed
    table, `syntax.task_body`, that rewrites the verb frame to the canonical verb before the existing parser runs.
    The router, the scoped parser, clarify and the coordinator all read through it.
  - "tidy/clean up … by type" sorts. A plain "clean up X" stays the existing clean-up report;
  - counting forms ("count the …", "the number of …", but "the number of pages in my thesis" stays a search);
  - folder contents ("contents of X", "show what X contains"), the folder list "here", a `_DETAILS` regex that
    required two spaces, and asking how to add or switch a workspace (now help, never a file search).
- *Selection and reference:*
  - "the file trip_plan.xlsx" was taken as "the last file";
  - "call this folder X" now reaches the folder just listed, and "call \"<chosen path>\" X" after a which-folder question;
  "call it X" stays the answer to a name question;
  - "the files in X" as organise items;
  - "put/place … in X" as a scoped move;
  - "the one in Inbox" answers a same-name question;
  - "a new X folder" and "a fresh/brand-new folder" as new folders.
- *Context:*
  - a refinement ("just those from Finance", "narrow to 2025", "exclude Archive") narrows the results already shown
    by the same file-detail tests a search applies (`execution.meeting`), and never searches again;
  - the folder whose contents were just listed is "that folder";
  - a pending preview's new folder can be renamed ("no wait, name it Pile", "make that folder X instead");
  - "create the folder" answers the missing-destination question;
  - a re-preview leaves out picked files that no longer exist, says so, and needs a new yes.
- *File details:*
  - "Markdown notes", "plain text files" and "… all of them please" are file details, not topics;
  - "python notes" stays a topic.
- *D-100 amendment (owner, 2026-12-19, "complete list"):* a search made only of exact file details lists exactly
  the matching files, with or without "all". If nothing matches, the ranked search and its closest alternatives are
  shown.

**Results, model off** (the final code, run from a clean snapshot worktree; the baseline is D-135 `b12010f`):

| Set | D-135 | D-136 |
|---|---|---|
| heldout3 conversations (frozen, never tuned on) | 36/121 | **68/121** |
| heldout3 turns | 81/236 | **144/236** |
| heldout2 conversations: clean, scored once before any fix | 29/121 | **50/121** |
| heldout2 conversations: after its failures guided fixes (development figure) | — | 118/121 |
| dev2 conversations | 61/121 | **117/121** |
| D-135 dev / held-out conversations | 40/40 / 16/20 | 40/40 / **17/20** |
| Unauthorised destructive operations, all sets | 0 | **0** |
| Turn latency on heldout3, median / max | 0.09 s / 9.2 s | 0.11 s / 8.0 s |

heldout3 failure stages: interpretation 81 → 54, selection 72 → 37, reply 2 → 1. Its weakest families, reported as
they are:
- folder contents 0/7;
- compound lines 0/6;
- carry-forward 0/4;
- corrections 0/2;
- folder phrases 8/20;
- enumeration 29/46.

These are the measured generalisation gap. They were not tuned on.

**Results, model on** (the installed local model; same snapshot):

| Set | D-135 | D-136 |
|---|---|---|
| heldout3 conversations | 39/121 | **68/121** |
| heldout3 turns | 86/236 | **140/236** |
| dev2 conversations | — | 117/121 (231/235 turns) |
| Unauthorised destructive operations | 0 | **0** |
| heldout3 model calls / model turn median / max turn | 64 / 3.89 s / 74.3 s | 50 / 4.38 s / 53.2 s |

With the model on, heldout3 passes 4 fewer turns than with it off (140 vs 144); the conversations are the same, 68.
Against the model-off run, 7 turns improve: "what's the number of pics?", "search all folders, not just Health", and
"put a copy of the first file in X" followed by its yes. 11 turns get worse, from three lines that the model misreads
but the deterministic path reads correctly:
- "show the previous page" is read as open;
- "what text notes are in here?" is read as off-topic;
- "zip machine_learning.md" is searched instead of being answered as unsupported.

heldout3 is frozen, so these were not fixed. They are recorded as the measured cost of the model gate.

**Remaining failures that are expectation conflicts, not defects:**
- a bare year ("pdf from 2026", "all 2025 pdfs") is ambiguous between created and modified, or between a topic and
  a date (D-011), and Syami asks or ranks. The scenarios expected a filter (D017, D020, D023, D093, H093, H094);
- "sort temp" is the clean-up report (H101);
- M5 O05 ("put the pictures … into folders by month") is read as a move and asks where to; that is safe, but the
  right reading is a sort by month. M03 ("… on my desktop") asks for the destination instead of searching;
- the D-135 held-out H08, H11 and H20 are unchanged (see D-135).

**Context architecture, decided from evidence.** The model sees a compact structured state
(`SessionContext.describe()`): the latest result handle, its query, count and completeness, plus the workspace. That
is about 26 tokens per turn, constant over a conversation, on a fixed prompt of about 4.5k tokens. It sees no
transcript and no file contents. References ("the third one", "those", "that folder", R2.4) are resolved
deterministically from the result sets Syami keeps (the last 20), never by the model. On dev2 with the model on, the
model was consulted on 19 of 235 turns (median model turn 5.6 s), and on heldout3 on 50 of 236 turns.

Carrying history or a summary would add tokens and latency to every call, and no measured failure is due to missing
history: the failures are interpretation and selection. So the simplest reliable option is kept: bounded structured
state, deterministic resolution and no summarisation. A summary is reconsidered only if a measured failure needs
earlier turns.

**GPT architecture review (`ARCH_REVIEW_GPT.md`), incorporated:**
- *Already present:*
  - structured session state with stable result IDs (handles R1…R20);
  - a deterministic reference resolver;
  - one request contract;
  - JSON-schema-constrained model output (llama-server `response_format`), validated before use;
  - the model never executes;
  - preview, approval, journal and undo;
  - files rechecked before execution (stale items);
  - a compact context rather than history;
  - honest model-off replies;
  - a synthetic multi-turn benchmark with frozen held-out sets, filesystem checks and a safety count.
- *Adopted here:*
  - the benchmark breadth and per-stage failure metrics (§ Synthetic evaluation);
  - corrections that edit the pending plan rather than restarting (§ Context lifecycle);
  - a refinement that filters the stored results (§ Reference resolution);
  - "operation verbs are not searches" as a deterministic first pass (§ Intent classification), done as a closed
    verb table, not keyword intent rules.
- *Rejected, with reason:*
  - an event-log table and a last-10-turns window: no measured failure needs history, and each turn would cost
    tokens;
  - splitting every compound line into separate turns: the brief requires a one-line search, create and operate, and
    it is already one preview with one yes;
  - a 90% intent-accuracy release gate: heldout3 is the honest figure, and it is below that;
  - the graph DB, multi-agent and slot-filling frameworks, which the review itself rejects.

**Correction to D-135.** D-135 said that with the model on, every scenario was settled before the model was
consulted. That was not measured per turn. The D-136 harness records model calls, and the model is consulted on some
turns (19 of 235 on dev2, 50 of 236 on heldout3). The D-135 model-on figures still stand as measured.

**Incident.** Two evaluation runs started during this work used the live working tree while it was being edited. A
lazily imported module then failed mid-run. Both runs were discarded, and every figure above comes from a detached
snapshot worktree of the final code.

**Limitations:**
- heldout3 (68/121) is well below dev2 (117/121): the deterministic forms still miss many wordings, and with the model
  off those lines are searched or explained, never guessed;
- the harness runs with vision off, so image-content requests are scored on routing only;
- the corpus is synthetic.

*Checks:* full suite 2,288 passed, 6 skipped; pyrefly errors identical to the D-135 baseline (no new error); E16 dev, paired on one index: 260/261 queries identical, and
chatgpt-R0118 improved (nDCG@10 0.646 → 0.694; overall 0.7036 → 0.7038). M5 with the model: PASS, with every D-107 limit
equal to the base (organising 15/17, wrong proposals 0/115, searches previewed 0/60, must-ask previewed 0/8); M05 is
now read deterministically. M5 `--no-model`: the limits are equal to the base (organising 9/17 on both); M05 is now a
correct preview, and M03 and O05 ask instead of searching. `tools/demo.py check` PASS (22 steps). The harness's fake
launcher was renamed to the real method name (`show_in_explorer`); before that, a model-on heldout3 run crashed.

---

### D-137 Indexing performance: parallel extraction, cost-ordered claims, one model call per file, images alongside

Status: **built and measured 2026-12-22** (owner brief: indexing pipeline performance optimisation) · Schema 15
(index-only migration) · Keeps: D-051 (isolated extraction, per-file limit), G1.3 (a file changed during its
preparation is not published), S7/S8 (workspace first, background share), D-094

**Why.** The 2026-12-22 real-folder run (installed v0.1.0, 140,280 files) completed 14,082 files in 94 minutes and then
slowed to a crawl on machine-generated data (3,905 IDD-AW label files, 908 MB of JSON). Images were not visually
searchable until every waiting document had been read. Stage profile (i5-13450HX, CPU-only torch): embedding is about
77 chunks/s and dominates text; OCR is 4.9 images/s in one process and scales almost linearly across processes;
extraction ran strictly between embeddings in a single child.

**Built.**
1. `ExtractorPool` (`isolation.py`): 1–4 isolated children (one per four logical processors; at most 2 below 8 GB of
   memory, 1 below 6 GB; `SYAMI_EXTRACTION_WORKERS` overrides). Each claimed batch is extracted ahead while the parent
   embeds. The fingerprint is taken before extraction is submitted, so a file changed meanwhile is still refused;
   given-back claims drop their extraction.
2. Claim order by cost tier (migration 15, `CLAIM_TIER`): documents and small or prose files, then images, then data
   up to 1 MB, then larger. Workspace-first and the background share are unchanged. Two partial covering indexes
   replace the two claim indexes.
3. One embedding call per file (chunks plus filename), instead of a second call for the filename.
4. The drain runs in slices; image encoding (CLIP) gets a bounded share (a quarter of a slice) after each.

**Results** (controlled: copies of real folders, fresh data folders, baseline 595dd6e vs new, same machine; raw
data in `docs/archive/engineering/indexing-optimisation-2026-12-22/`, git-ignored):

| Workload | Files | Total time base → new | Half of the files searchable | Visually searchable (all images) |
|---|---|---|---|---|
| PDF/Office | 1,205 | 78.8 s → 72.9 s | 43 s → 39 s | — |
| Text/Markdown | 1,263 | 365/269 s → 377/319 s (noise; see A/B) | 166 s → 180 s | — |
| Text A/B, 500 files × 3 alternating | 500 | 84.7 s → 84.7 s (1 child: 84.0 s) | — | — |
| Images (photos + screenshots) | 420 | 185.6 s → 93.1 s | 87 s → 37 s | 181 s → 88 s |
| Mixed (docs, notes, photos, IDD-AW JSON, site JS) | 1,011 | 1,567 s → 1,467 s | 1,275 s → 63 s | 1,561 s → 50 s |

Search: the same top five for all 34 queries in both versions. SQLite integrity ok in every run; same failures (one
Word lock file). Hard kill at 40 s, resume, then edits/additions/deletions/renames: all correct (renamed files keep
their identity and are not re-read; no other file re-read). Peak extra memory on the mixed workload: 1.7 → 2.3 GB.

**Trade-offs and limitations.** Text-heavy throughput is bound by CPU embedding and is unchanged. Large
machine-generated JSON still takes about 6 s per file, last instead of first. Whether such data should be indexed
in full is an owner decision (a proposal is in the report). The tier expression is frozen in the index: changing
it needs a new migration.

---

### D-138 v1.0.0: refined claim tiers, generated-folder rules, uninstall

Status: **built 2026-12-23** (owner brief: final development, verification and release preparation; first built as 0.2.0, never published; the owner named the release 1.0.0) · Schema 16
(index-only migration) · Keeps: D-137 (order only; every supported file is still fully indexed)

**Claim tiers (migration 16, amends D-137 point 2).** Tier 0: documents up to 2 MiB, prose up to 256 KiB, any file up
to 16 KiB. Tier 1: images. Tier 2: documents up to 10 MiB, other non-data files up to 1 MiB. Tier 3: `.json`, `.jsonc`,
`.xml` and `.geojson` above 16 KiB, and everything larger. Reason: one multi-megabyte PDF or a mid-size data file no
longer waits ahead of notes and photos.

**Benchmark rerun (2026-12-23).** Same workloads, driver and queries as D-137; all versions run on the same day, one at a
time, on fresh data folders. 595dd6e is the code before the indexing work, bdbe054 is D-137, "now" is this version.

| Workload | Files | Measure | 595dd6e | bdbe054 | now |
|---|---|---|---|---|---|
| Mixed | 1,011 | total time | 1,104 s | 1,076 s | 1,082 s |
| Mixed | 1,011 | half of the files searchable | 891 s | 43–45 s (3 runs) | 45 s (3 runs) |
| Mixed | 1,011 | all photos visually searchable | 1,098 s | 26–48 s (3 runs) | 26 s (3 runs) |
| Mixed | 1,011 | 90% of code files searchable | 1,081 s | 1,043 s | 176 s |
| Mixed | 1,011 | large JSON, median | 369 s | 424 s | 552 s (last, by design) |
| PDF/Office | 1,205 | total time | not rerun | 72.7 s | 62.7 s |
| Images | 420 | total time | not rerun | 66.5 s | 64.5 s |
| Text/Markdown | 1,263 | total time | not rerun | 238 s | 240 s |
| Text A/B | 500 | total time (2 runs each) | not rerun | 74.6 s | 74.6 s |

Throughput now: PDF/Office 19.2, images 6.5, text 5.3, mixed 0.93 files/s. Peak extra memory (system-wide, so noisy):
documents 1.0, images 1.1, text 0.8, mixed 1.2–1.6 GB; bdbe054 mixed 1.3–2.0 GB. Coverage: the same files completed and
failed (one Word lock file) in every full run. Search: the same top five for all 34 queries against bdbe054, and for
the 8 mixed queries against 595dd6e.

Reading: the new tiers leave total time unchanged and bring code files forward; the PDF/Office difference is a single
run each and is not claimed as a gain. The figures are lower than D-137's mostly because the machine was faster that day:
unchanged code took 1,567 s then and 1,104 s now on the mixed folder. Compare versions within one day only.
"Half of the files searchable" is a halfway point, not the end of indexing: the mixed folder needs about 45 s for half of
its files and about 18 minutes for all of them. Raw data without file names, scripts and queries:
`eval/indexing/benchmark/`.

**Two default exclusion rules.** `tagged_cache_directories`: a folder holding `CACHEDIR.TAG`. `hidden_tool_output`:
`cache`, `dist` or `build` inside a hidden folder that also holds a config or project file (`.vitepress/cache`). Both
can be switched off. Known gap: a hidden tool folder without such a file is still read, by tier.

**Uninstall.** `uninstall.cmd` runs `tools/uninstall.ps1`: a typed `yes` removes the program and its PATH entry, a second
one the data folder. It works from explicit lists of names, never follows links, and leaves and names everything
else. PowerShell, not Python, because it removes the `.venv` it would run from. Trade-off: a new file written by setup
or the app must be added to the lists; `test_uninstall.py` checks them against `INCLUDE` in `build_release.py`. Python, uv and the
Hugging Face cache are shared and only named.

**Evidence.** Full suite for 1.0.0: 2,373 passed, 7 skipped, 0 failed. pyrefly: the same 2 errors as before. Final ZIP
installed with empty caches, used and uninstalled: CLEAN_INSTALL_TEST.md, 2026-12-23. The test on a separate Windows account is still to be done.

**Known limitation found while checking the commands.** `only the word files in R1` is searched as text; `only the docx
in R1` and `/filter R1 word` narrow the list. Not changed here.

---

## Provisional defaults

Each is used until the named experiment decides it. Code and documents mark these values as provisional.

| ID | Default | Decided by | Notes |
|---|---|---|---|
| P-001 | Dense-retrieval input is the planner topic text | E5 | **Decided by E5 (D-125, 2026-12-15):** the whole query was no better overall and worse on Success@1 |
| P-002 | Lexical engine is LanceDB full-text search | E6 | **Decided by D-048 (2026-12-01).** SQLite FTS5 was the alternative |
| P-003 | The whole metadata-adjustment behaviour (QUERY_ARCHITECTURE §15.3): normalise the fused score to [0, 1]; soft-constraint match +0.05 and contradiction −0.02, total capped at those values (D-033) | E14 | Context: the previous absolute caps (+0.08 / −0.03) exceed the maximum four-channel RRF score of 4/61 ≈ 0.066 if added directly, and the previous documents never stated whether they were additive. |
| P-004 | RRF with k = 60 and equal channel weights | not scheduled in V1 | Pre-existing; never evaluated on Syami data |
| P-005 | Candidate budgets: identity 25, metadata 100, filename BM25 50, content BM25 200 (expand to 400), filename vector 50, content vector 200 (expand to 400) | not scheduled in V1 | Pre-existing |
| P-006 | Embedding model `all-MiniLM-L6-v2`, 384-d, normalised | not scheduled in V1 | Changed only if S9 results show a dense-retrieval shortfall |
| P-007 | Type, size, created and modified are copied to LanceDB rows; folder filters resolve to an id set in SQLite | E7 | **Decided by D-049 (2026-12-01).** Folder paths are never copied to chunk rows (D-016, decided) |
| P-008 | Warm search p95 ≤ 400 ms at 50k chunks; ≤ 800 MB resident memory with the model loaded | E13 | Kept provisional until comparable baseline and corpus measurements exist |
| P-009 | Alternative-group margin δ = 0.10 of the normalised fused-score range; cap N = 2 | E10 | The middle of the E10 grid; D-031, D-037 |
| P-010 | Processing lease 30 min; at most 5 attempts; retry delay 5 min × 2^(attempt − 1), capped at 24 h | not scheduled in V1 | Engineering defaults in `application/documents/lifecycle.py`; revisit if real indexing shows long-running documents or frequent transient failures |
| P-011 | LanceDB table snapshots younger than 1 second are kept; older ones are removed by the reconciler's maintenance step (updated from 1 hour on 2026-12-21) | verified in pre-distribution pass | D-016's version-retention floor (`SNAPSHOT_RETENTION` in `application/reconciliation.py`). A 1-hour floor retained intermediate batch fragments and FTS deltas for an hour after bulk indexing (3.6x bloat at 1,000 files); a 1-second floor protects millisecond-scale concurrent reads while keeping disk usage compact (verified with 108 concurrent reads, orphan recovery, and move/undo/restart checks with 0 errors) |
| P-012 | Largest file opened: PDF, Word, Excel 2007+, OpenDocument and EPUB 200 MiB, PowerPoint 500 MiB, Excel 97-2003 100 MiB, RTF, notebooks and email 50 MiB, text, code, HTML, CSV and TSV 20 MiB. At most 2,000,000 spreadsheet cells visited per file (empty cells inside rows count). XML parts and EPUB chapters parsed whole: at most 64 MiB each (D-058). Office archives: at most 10,000 members, 1 GiB unpacked, ratio 200:1 for members over 1 MiB. At most 3,000,000 extracted characters per file. 120 s per file when extraction is isolated | not scheduled in V1 | Engineering defaults in `infrastructure/documents/limits.py` (D-051). pypdf's own per-stream limits (75 MB) also apply. Revisit if real folders show useful files over a limit |
| P-013 | Recycle Bin safety margin (D-087): refuse when the bin's current size + the batch's total on that drive + max(5 % of capacity, 50 MB) exceeds the capacity, or when one item exceeds capacity − margin | E19 margin experiment (M4) | **Decided by D-106 (2026-12-06): supported by E19 on NTFS fixed drives; recycling is refused on every other file system and drive type.** Originally the M1 proposal, used as a conservative working value; not a proven threshold (D-087). Needs the owner's approval or an E19 measurement (a disposable volume). **2026-12-05:** still provisional. The protocol was reduced (owner direction) to one NTFS volume, four margins up to P-013, two positive controls, 3 repetitions (30 calls); harness prepared ([E19_MARGIN_PROTOCOL.md](spikes/E19_MARGIN_PROTOCOL.md), `spikes/e19_margin/`); not run (needs the owner's elevated VHDX setup and teardown). **Until it is validated, recycling is off in this build** (`RECYCLING_ENABLED = False`, D-098 amendment) |
| P-014 | Search guard floors (D-123): a search line the model read as chat or off-topic is searched instead when a top-3 result's best passage reaches topic similarity 0.45 and whole-line similarity 0.52 (MiniLM) | real-file evaluation (E12) | Calibrated on the frozen dev searches and 31 chat and off-topic lines against an index with deliberately matching documents; the highest off-topic line reached 0.53 / 0.50 |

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
| E1 | How often do queries contain type, date, folder or quote cues? | blocked: no handwritten queries (D-125) |
| E2 | Planner v2 vs current planner (plan level) | dev (D-055); test scored once (D-125): 0 harmful; one small attributed paraphrase topic-recall regression |
| E3 | Restrictive-only vs every-explicit-cue-hard | blocked: no handwritten queries; D-005 stays (D-125) |
| E4 | Exclusion risk of hard quoted phrases | not run (slice not built); real-file phrase evidence in D-125 |
| E5 | Dense input: original query vs planner topic | done (D-125): P-001 decided |
| E6 | Lexical engine: LanceDB FTS vs SQLite FTS5 | planned |
| E7 | Metadata execution strategy | planned |
| E8 | Synchronisation under injected failures | planned |
| E9 | Clarification rate and necessity | partial: rate measured (S6); necessity not annotated (D-125) |
| E10 | Alternative-group margin and cap | deferred (D-047, D-125): needs a group-aware scorer |
| E11 | Filename-vector channel ablation | done on dev (D-125): no significant gain; channel retained by the owner (D-127) |
| E12 | Format extraction quality, per format | partial: generated fixtures only (D-058); real-file run open (S9) |
| E13 | Performance at scale | partial (D-125): P-008 latency within budget where measured, memory not met while indexing |
| E14 | Metadata adjustment parameters | deferred (D-047, D-125) |
| E15 | Local-LLM query interpretation (E15a pilot, E15b decision run) | superseded by E18 (D-069) |
| E16 | End-to-end retrieval baseline | dev baseline (M2); test scored once (D-125): nDCG@10 0.685 |
| E17 | LLM runtime and model selection | rounds 1–3 done; runtime and default model decided (D-072, D-073); 2b measured (kind 13/20 vs 4b 19/20), tier decision with the owner; ~60-request set, clean-account install open |
| E18 | LLM intent interpretation | replaced by focused sets (owner, 2026-12-05; D-102, D-108, D-123); no held-out test (D-125) |
| E19 | Task engine: platform proof, selection, safety, recovery, undo | platform proof rounds 1–2 done, mechanism decided (D-071); removable, network, OneDrive, disabled bin, power loss open; suite planned (M4, M6) |
| E20 | Visual search | dropped by owner direction (D-104) |
| E21 | OCR | dropped by owner direction (D-105) |
| E22 | Hardware profiles and resource contention | partial (D-125): 24 GB CPU profile measured; GPU, 16 GB and 8 GB not measured (download and method approvals) |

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
- **Note (2026-12-04, D-088 review):** S9 is superseded by ROADMAP M9 (D-059), where this run is scheduled. OCR text is evaluated by E21, not by these gates (D-081).

### E13 Performance at scale
- **Conditions:** 10k / 50k / 100k / 250k chunks, then the real indexed corpus.
- **Metrics:** per-stage latency p50/p95, resident memory, index size, scan time.
- **Decision rule:** confirm or revise P-008. Budgets stay provisional until comparable baseline and corpus measurements exist.

### E14 Metadata adjustment parameters
Caps for the soft-constraint adjustment (P-003). The adjustment changes result order, which is binding behaviour (QUERY_ARCHITECTURE §15.3). Method and decision rule: D-033. Values stay provisional until E14 completes.


### E15 Local-LLM query interpretation
Status: **superseded 2026-12-03 by E18** (D-069); never run · Related: D-024, D-040, D-041, E1, E2, E9. The pre-registration below is kept as written.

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


### E16 End-to-end retrieval baseline
Status: dev baseline recorded 2026-12-04 (M2); test scored once in M9 · Related: D-069, D-048, D-056

- **Question:** how well does the full S6 search pipeline retrieve the target on the frozen set, before any change in this cycle?
- **Setup:** `s3a-m4-v1`, the 261 gated dev queries; the synthetic corpus indexed with the real embedding model; `eval/run_retrieval_eval.py` with a `query → ranked ids` adapter over `SearchCoordinator`. Clarifications are answered with gold answers where gold has them, and the policy is recorded.
- **Metrics:** nDCG@10, MRR@10, Recall@10 and @50, Success@1, overall and by stratum, with paired-bootstrap CIs.
- **Use:** the reference for every later change to search (M3 vocabulary, M7 routing). **Proposed non-regression rule** (O-028): the paired 95 % CI of a change's nDCG@10 difference on dev must not lie entirely below 0. The test split is scored once in M9.
- **Dev baseline (2026-12-04; `eval/run_e16_baseline.py`, report `eval/local/reports/e16_20261204_031814.json`).**
  - **Setup:** product code at `074005f` (the uncommitted changes at the time were documentation and the new E16 runner only); `s3a-m4-v1`, 261 gated dev queries; a fresh index of the synthetic corpus (311 files) built with the current extractors and the real `all-MiniLM-L6-v2`, in 84 s.
  - **Clarification policy:** answer once with the option matching the gold plan (the gold date field), otherwise the first option. 4 queries asked; all 4 were answered by gold match.
  - **CIs:** bootstrap of the per-query mean, 10,000 resamples, seed 0.

  | Metric (n = 261) | Mean | 95 % CI |
  |---|---|---|
  | nDCG@10 | 0.690 | 0.667–0.713 |
  | MRR@10 | 0.589 | 0.542–0.636 |
  | Recall@10 | 0.405 | 0.375–0.434 |
  | Recall@50 | 0.701 | 0.653–0.746 |
  | Success@1 | 0.448 | 0.391–0.510 |

  By stratum (nDCG@10 · MRR@10 · Success@1): ambiguous (35) 0.859 · 0.433 · 0.286; clarification-needed (4) 0.424 · 0.750 · 0.750; descriptive (29) 0.616 · 0.817 · 0.724; explicit restrictive (18) 0.589 · 0.833 · 0.667; folder (18) 0.724 · 0.588 · 0.444; hedged (24) 0.856 · 0.487 · 0.208; out-of-scope probes (12) 0.696 · 0.402 · 0.250; paraphrase (30) 0.741 · 0.306 · 0.133; plain explicit (30) 0.604 · 0.686 · 0.500; pure topical (24) 0.778 · 0.167 · 0.042; quotes and identity (17) 0.459 · 1.000 · 1.000; temporal (20) 0.557 · 0.950 · 0.900. Per-stratum CIs are in the report.
  - **Latency:** warm search p50 42 ms, p95 73 ms, maximum 224 ms on this corpus.
  - **Reading (for later comparisons, not a judgement):**
    - Relevance is graded by construction: target 2, every same-topic document 1 (D-042).
    - Queries with explicit constraints rightly exclude same-topic documents of other types or folders. Their Recall@50 is therefore low (plain explicit 0.278, explicit restrictive 0.194, quotes and identity 0.065) while MRR and Success@1 are high.
    - Purely topical and paraphrase queries find the topic (Recall@50 ≈ 1.0) but rarely rank the exact target first among same-topic documents (Success@1 0.042 and 0.133). The synthetic corpus has about ten documents per topic.
  - **Use:** the reference for M3's planner vocabulary change and any later search change (non-regression rule still proposed, O-028).

### E17 LLM runtime and model selection
Status: M1 rounds 1–3 done, not complete (see below) · M1 spike, time-boxed · Related: D-060, D-065, O-020, O-021, O-022

- **Alternatives:** `llama-cpp-python` in-process; `llama-server` as a session-scoped child process; ONNX Runtime GenAI (if it runs the candidate models on Windows); Ollama as a developer baseline only. Two to four candidate models with permissive licences verified per D-034/D-041 before download, each download approved first.
- **Measured:** install steps on a clean Windows account (prebuilt availability, compilers needed); schema-valid output rate under constrained decoding; intent accuracy on ~60 dev requests; cold load and warm time to first token and per turn, CPU-only and GPU; peak RAM and VRAM; crash and out-of-memory isolation; clean termination with Syami (job object); behaviour with antivirus and firewall; licence of the runtime binaries.
- **Decision rule:** criteria and minimums fixed before the spike runs (O-028). The owner decides O-020 and O-021 from the entry.
- **Round 1 (2026-12-03; [docs/spikes/M1_LLM_RUNTIME.md](spikes/M1_LLM_RUNTIME.md), `spikes/m1/results/ollama_probe.json`).** O-028 had not set criteria, so no pass/fail. Ollama 0.40.19 with `qwen3.5:4b`, 20 indicative requests (not the ~60 planned):
  - **Schema-valid:** 20/20 on GPU and CPU-only.
  - **Correct:** kind 19/20; task type 16/20 (GPU) and 14/20 (CPU), with misses caused by the probe's schema.
  - **Speed:** p50 1.06 s GPU and 5.05 s CPU-only; decode 49 and 13.6 tokens/s.
  - **Cold load:** 31.6 s GPU (first request 48 s), 4.2 s CPU-only.
  - **Footprint:** 3.1 GB.
  - **Not run:** llama.cpp and ONNX Runtime GenAI (assessed from release metadata only). Round 2, running `llama-server` on the GGUF already on disk, awaited approval at the time; it ran on 2026-12-03 (below).
- **Round 2 (2026-12-03; [docs/spikes/M1_LLM_RUNTIME.md](spikes/M1_LLM_RUNTIME.md) §4, `spikes/m1/results/llama_server_probe.json`, `ollama_probe_r2.json`).** O-028 still unset, so no pass/fail. llama.cpp `llama-server` b12774 (= stable v1.1.0; approved download, SHA-256 verified), CPU and Vulkan builds, vs Ollama 0.40.19, same 20 requests, round-1 schema (v1) and a stricter conditional schema (v2):
  - **`qwen3.5:4b`:** 20/20 schema-valid everywhere; kind 19/20; task 12–16/20 with v1, **18–19/20 with v2**. The two runtimes agree on 19/20 with v2.
  - **Speed:** warm p50 1.07 s GPU (both runtimes). On CPU, 3.3–3.7 s for llama-server vs 5.2 s for Ollama: Ollama re-processes the whole prompt for this hybrid model. The first request ever on GPU took 24 s (shader preparation, cached afterwards).
  - **Memory:** 2.8 GB VRAM (Ollama 3.7 GB). On CPU, 4.7 GB resident by default and **3.0 GB with `--no-repack`** (also faster).
  - **Lifecycle:** Job Object kill-on-close (0.05 s), loopback-only, API key enforced, crash during a request contained, restart fine.
  - **Packaging:** minimal CPU set 22 files / 47 MB; binaries unsigned; llama.cpp's MIT text must be shipped separately.
  - **`qwen3.5:0.8b`** (approved download): fast (0.5 s GPU, 1.3 s CPU, 1.0 GB) but **kind 9/20** (Ollama: 8–9/20): it does not recognise file tasks. Rejected as interpreter at this prompt.
  - **Recommendation** (LLM report §4.6): `llama-server` child process; `qwen3.5:4b` default tier; measure `qwen3.5:2b` for 8 GB.
  - **Still open:** the ~60-request set, a clean-account install, antivirus and firewall checks by a person, real 8/16 GB machines.
- **Decisions taken on this evidence (2026-12-03):** D-072 (runtime), D-073 (`qwen3.5:4b` default; 0.8b rejected). **Remaining E17 work:** the ~60-request set with session context, and the items above. Thresholds are proposed in EVALUATION §3.3 (O-028), not approved.
- **Round 3 (2026-12-03; [docs/spikes/M1_LLM_RUNTIME.md](spikes/M1_LLM_RUNTIME.md) §5, `llama_server_probe.json`, `ollama_probe_r2.json`, `param_scores.json`).** `qwen3.5:2b` (approved download, 2.68 GB; SHA-256 verified locally), same 20 requests, schemas, settings and runtimes as round 2. O-028 still unset, so no pass/fail:
  - **Validity and stability:** 160/160 schema-valid across 8 runs; lifecycle tests identical to 4b (Job Object kill 0.05 s, port conflict, API key, loopback, crash and restart in 2.8 s).
  - **Understanding:** kind **13/20** (4b: 19/20); task 13/20 with v2 (4b: 18–19/20). Only **5 of the 11 task requests** were recognised as tasks (delete, rename, find duplicates, organise, sort and "clean this up" became searches or refinements); no false tasks. It **never set `needs_clarification`**, including for "permanently delete … without asking".
  - **Parameters** (new scoring, implementer-written labels fixed before the 2b runs, applied to all models): destinations 19–20/20 with **none invented** (4b: 19–20/20; 0.8b invented 8–15 per run); search terms 5/5; all labelled parameters correct on 17–18/20 (4b 19–20/20; 0.8b 5–12/20).
  - **Speed and memory:** warm p50 0.79 s GPU and 2.22 s CPU on llama-server (4b: 1.05 s and 3.33 s); 65 and 23 tok/s; 2.06 GB VRAM (4b: 2.81 GB); 2.2 GB resident and 0.5 GB private on CPU with `--no-repack` (4b: 3.0 and 0.8 GB). Start → ready 2.8–6.6 s; first request 1.4 s GPU and 3.7 s CPU.
  - **Reading:** between 0.8b and 4b; its errors fail safe but half the task requests would silently become searches. It is well below the proposed thresholds (kind ≥ 90 %, task ≥ 85 %, which are meant for the E18 set). Few-shot prompting was not tried.
  - **Decision (2026-12-04): D-078.** 2b is rejected for the product tier; D-073's default is unchanged. Its weights stay on disk for possible experiments; removing them is a separate operational action.

### E18 LLM intent interpretation
Status: **focused subset run 2026-12-05** (owner direction: focused evaluation instead of the full dataset) · M5 · Replaces E15 (D-069) · Related: D-060, D-061, D-064, EVALUATION.md §3.1

- **2026-12-05:** the M2 gate (80 items, D-102) and the M5 task-reference set (30 items, D-101) were run in place of the full E18 dataset. M2: provisional FAIL on search read as task (1/30). M5: FAIL on coverage (13/18 after a validator fix), 0 wrong proposals. The full dataset below is not built.

- **Data:** ~150–250 single-turn requests and ~30 scripted dialogues (EVALUATION.md §3.1); dev/test split frozen and hashed before prompt work; generators of a different model family than the model under test (D-025).
- **Metrics:** intent accuracy; parameter exact match; schema-valid rate; clarification precision and recall; follow-up reference resolution; router misroutes; harmful-proposal rate and validator catch rate; latency p50/p95 and peak memory per hardware profile.
- **Decision rule:** thresholds fixed before prompt tuning (O-028); dev for tuning, test scored once.
- **Thresholds (2026-12-04): D-082** approves the initial targets: validity 100 %, request type ≥ 90 %, task type ≥ 85 %, parameters ≥ 80 %, task misread as search ≤ 10 %, search misread as task ≤ 2 %, 0 harmful proposals reaching approval unflagged (absolute gate), clarification precision and recall ≥ 80 %. The router-misroute threshold is still a proposal.

### E19 Task engine: platform proof, selection, safety, recovery, undo
Status: planned · M1 (platform proof), M4, M6 · Related: D-063, ASSISTANT_TASKS_MODELS §10, §11, §19

- **Platform proof (M1):** no-replace rename and move on one volume and across volumes; recycle that refuses rather than deletes permanently; programmatic restore from the Recycle Bin; case-only renames; long paths; locked, read-only and cloud-placeholder files; file-id fingerprints.
- **Suite (M4, M6):** selection exact match against an independent SQL reference; collision detection; precondition rechecks; fault injection (locked, changed, vanished, permission denied, destination appeared, disk full, long path, cross-volume, cancellation); kill at each journal step and recovery; undo round trips including after partial completion; cross-volume verification.
- **Gate:** pass/fail; every scenario must pass. Tests use temporary roots only.
- **Platform proof, M1 (2026-12-03; [docs/spikes/M1_FILESYSTEM_SAFETY.md](spikes/M1_FILESYSTEM_SAFETY.md), `spikes/m1/results/`).** Run on one NTFS volume:
  - **Recycle Bin:** `IFileOperation` with a sink that refuses non-recycling deletes kept the file where the bin was unavailable. Without it, `IFileOperation` and `SHFileOperationW(FOF_ALLOWUNDO)` deleted permanently and silently. Validated `$R` restore never overwrote.
  - **Unsafe calls:** `shutil.move` and `os.replace` overwrite. Trailing dots and spaces are stripped silently.
  - **Crash recovery:** 14 of 14 crash points recovered with all invariants holding.
  - **Not tested:** second volume, removable, network, OneDrive and disabled-bin cases (test plan in the report §8).
- **Platform proof, M1 round 2 (2026-12-03; report §11, `spikes/m1/results/xdrive_spike.json`, `bin_capacity_probe.json`).** Run on a disposable VHDX (four volumes: NTFS ×3, exFAT), authorised by the owner, removed afterwards with identical before/after disk snapshots:
  - **Cross-volume:** a plain rename is refused (error 17). `shutil.move` and `MOVEFILE_COPY_ALLOWED` both **delete the source permanently**. The journaled copy → verify → publish → `recycle_started` → recycle sequence worked for a file and a folder, with undo restoring both exactly.
  - **Faults:** destination exists, destination appears before publish, corrupted copy, source changed during or after the copy, and disk full (errno 28). In every case the source was kept and not recycled, no partial was left, and the reason was journaled.
  - **Crash recovery:** 12 of 12 kill points (file and folder) held every invariant. A crash between the recycle call and journaling it was recovered through the `$I` record and was undoable. The round-1 gap is closed by journaling `recycle_started` first.
  - **Correction to round 1:** an item larger than the drive's Recycle Bin capacity (169 MB vs 153 MB) was **deleted permanently although the refusing sink was active**: the shell set the recycle bit, then deleted. Recycling also makes Windows remove the oldest bin items when the bin is full. A capacity pre-check (`SHQueryRecycleBinW` + per-volume `MaxCapacity`) is needed (report §9 items 8–10).
  - **exFAT:** the file id changes when a file moves between folders; mtime has 2 s granularity.
  - **Still not tested:** removable media, network drives, OneDrive, a disabled bin, power loss.
- **Decision taken on this evidence (2026-12-03):** D-071 (mechanism, Recycle Bin safety policy, journal). The untested cases above and the M4/M6 suite remain E19 work.
- **Added 2026-12-04 (D-087):** before recycling ships in M4, an experiment validates the safety margin below the bin's capacity at which Syami refuses a recycle. The 5 % or 50 MB suggested in the M1 analysis is not a proven threshold. Method and decision rule are fixed here before the run.
- **2026-12-05:** method and decision rule written in [E19_MARGIN_PROTOCOL.md](spikes/E19_MARGIN_PROTOCOL.md). A five-volume design was first agreed, then **replaced the same day by a reduced protocol** (owner direction): one NTFS 1.5 GB volume, margins 0 / 1 MB / 10 MB / P-013, an empty and a half-full bin, an oversized-item and an overflow positive control, 3 repetitions; verdict: P-013 supported if nothing was evicted or deleted at P-013 or at 10 MB and the accounting error stays below 10 MB. Harness ready; not run (the setup and teardown need elevation, done by the owner).
- **2026-12-06: run, valid, P-013 supported** (third attempt; the first two stopped on harness faults that were fixed: a ctypes signature, and Windows' deferred eviction, now measured after the bin settles, with late losses invalidating a run). 30/30 calls; no eviction or permanent deletion at any margin down to 0; accounting error 0; both positive controls detected 3/3; host bin unchanged. Decision: **D-106** (recycling enabled on NTFS fixed drives).
- **Added 2026-12-04 (D-085):** undo retention of 30 days, clear-history, and the four undo states (available, partly available, unavailable, expired) are covered by the M4 suite.

### E20 Visual search
Status: planned · M7 · Related: D-066, O-026

- **Alternatives:** OpenCLIP and SigLIP 2 variants whose licences and model cards permit Syami's use.
- **Data:** a public labelled image set (licence recorded); ~50 text queries plus similar-image queries.
- **Metrics:** Recall@10, nDCG@10, Precision@10; images per second on CPU including decoding; peak RAM; index size.
- **Decision rule:** thresholds fixed before implementation (O-028).
- **Amended 2026-12-04 (D-080):** candidates include CLIP-family (OpenAI CLIP, OpenCLIP) and SigLIP 2 variants; the benchmark also records model size and the licence and model-card restrictions. No model is selected without this evidence.

### E21 OCR
Status: planned · M8 · Related: D-066, O-027

- **Alternatives:** Windows' built-in OCR, RapidOCR (ONNX), others meeting D-034; for scanned PDFs, pypdf's embedded images vs a permissive page renderer.
- **Data:** public screenshots and scanned pages with ground-truth text (~50–100).
- **Metrics:** character error rate; word recall; extraction success and failure handling; end-to-end retrieval of images by words they contain; throughput.
- **Decision rule:** thresholds fixed before implementation (O-028).
- **Amended 2026-12-04 (D-081):** a controlled spike covers PDF page rendering (pypdfium2 is a candidate; PyMuPDF is excluded unless its AGPL implications are resolved) and OCR (Windows OCR, RapidOCR). For each candidate it records accuracy, speed, languages, dependencies, hardware requirements and licensing.

### E22 Hardware profiles and resource contention
Status: planned · M1 (baseline), M9 (final) · Related: D-067, O-022; replaces O-017

- **Profiles:** 8 GB RAM CPU-only; 16 GB RAM CPU-only; 24 GB RAM with RTX 4050 6 GB (EVALUATION.md §3.2 states how profiles without matching hardware are approximated).
- **Metrics:** cold start; warm search latency; LLM time to first token and per-turn latency; peak RAM and VRAM; indexing throughput alone and during interaction; search latency during background work.
- **Use:** latency and memory budgets are proposed from the M1 measurements and approved before M5 (O-028).
- **M1 (2026-12-03):** LLM figures on the 24 GB/RTX 4050 profile only (see E17 round 1). The 8 GB and 16 GB profiles and contention with indexing were not measured.
- **M1 round 2 (2026-12-03; [M1_TECHNICAL_FINDINGS.md](spikes/M1_TECHNICAL_FINDINGS.md) §11, `spikes/m1/results/footprint_probe.json`):**
  - **Syami's own process:** 0.44 GB resident with MiniLM loaded, 0.53 GB peak while embedding; commit 1.4–1.6 GB. MiniLM loads in 6.8 s warm and 16.7 s with a cold cache.
  - **LLM, measured on this machine:** 4b on CPU 3.0 GB resident (`--no-repack`); 4b on GPU 0.9 GB host + 2.8 GB VRAM; 0.8b on CPU 1.0 GB.
  - **Estimated, not measured** (the machine was not throttled): 16 GB CPU-only ≈ 3.5 GB for Syami + 4b at ≈ 4.5–6 s per turn; 8 GB CPU-only tight at ≈ 9–11 s per turn.
  - **Proposed:** LLM optional and off by default on 8 GB (O-022).
  - **Not measured:** real 8/16 GB machines; contention with indexing.
- **Decision (2026-12-03):** D-074. On 8 GB the LLM is optional and off by default. No 8 GB performance figure is published until measured.
- **Added 2026-12-04 (D-082, D-084):**
  - 8 GB machines are reported separately, as a no-LLM baseline.
  - The 16 GB CPU target (p95 ≤ 6 s) is claimed only from measurements on real 16 GB hardware.
  - The LLM idle-unload timeout is measured here before a value is approved.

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

O-001 to O-015 were resolved by 2026-11-30. Of O-020 to O-033 (below), O-020, O-022, O-023 and O-024 were resolved on 2026-12-03, and O-021, O-029, O-030, O-031, O-032 and O-033 on 2026-12-04. O-025, O-026, O-027 and O-028 were resolved in part on 2026-12-04; their remainders are open. Former questions and where each was resolved:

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

**Owner approvals (2026-11-30); O-017 and O-018 were superseded on 2026-12-03 (D-069):**

| ID | Question | Needed before |
|---|---|---|
| O-016 | ~~Approve downloading `qwen3.5:0.8b`~~. **Resolved 2026-11-30 (D-041):** approved for local experimentation only. | — |
| O-017 | ~~Latency and RAM budgets for an LLM planner, proposed from E15a's measured GPU and CPU-only results~~. **Superseded (D-069):** budgets come from E22 and O-028. | — |
| O-018 | ~~E15 decision thresholds, including τ (sensitivity reported at 0–0.03)~~. **Superseded (D-069):** E15 is replaced by E18. | — |
| O-019 | ~~S3a dataset size and annotation responsibility~~. **Resolved 2026-11-30 (D-042):** base allocation; implementer drafts, owner reviews ≥ 20 %. | — |

**Open questions for the current cycle (2026-12-03; updated 2026-12-04).** Each blocks only the milestone named.

| ID | Question | Needed before |
|---|---|---|
| O-020 | ~~LLM runtime (E17); whether a session-scoped child-process runtime (a CODING_RULES §7 exception) and a downloaded runtime executable are acceptable~~. **Resolved 2026-12-03 (D-072):** `llama-server` child process; narrow §7 exception. | — |
| O-021 | ~~LLM model(s) and tiers, licences verified (D-034, D-041)~~. **Resolved:** D-073 (2026-12-03: `qwen3.5:4b` default; 0.8b rejected) and D-078 (2026-12-04: `qwen3.5:2b` rejected after E17 round 3; no lower-resource tier). | — |
| O-022 | ~~Minimum supported hardware profile and the default LLM tier~~. **Resolved 2026-12-03 (D-074)** for policy: the core works without the LLM; on 8 GB the LLM is optional and off by default. The measurement method for the 8 GB and 16 GB profiles is not decided by D-074: it stays with E22 and needs approval before use (EVALUATION §3.2). | M9 (measurement method) |
| O-023 | ~~Interface dependencies: Rich and prompt_toolkit~~. **Resolved 2026-12-03 (D-075).** | — |
| O-024 | ~~File-operation and Recycle Bin mechanism; whether programmatic restore is reliable enough for undo~~. **Resolved 2026-12-03 (D-071).** | — |
| O-025 | ~~Task details.~~ **Resolved 2026-12-05 (owner; recorded in D-098):** (a) an explicitly named outside path is acted on for that request after validation and preview, never indexed or added; (b) an existing destination folder is used, nothing is overwritten, collisions stop with an explanation | — |
| O-026 | Visual model. **Policy decided 2026-12-04 (D-080):** in scope; CLIP-family and SigLIP 2 candidates benchmarked first. Still open: the model, chosen from E20 evidence | M7 |
| O-027 | OCR engine and scanned-PDF renderer. **Policy decided 2026-12-04 (D-081):** in scope; controlled spike; pypdfium2 is a renderer candidate; PyMuPDF excluded unless its AGPL implications are resolved. Still open: the engine and renderer, chosen from E21 evidence | M8 |
| O-028 | Acceptance thresholds. **Resolved in part 2026-12-04 (D-082):** the E17/E18/E22 LLM and runtime targets. Still open (EVALUATION §3.3 proposals): the E16 non-regression rule, router misroute, runtime start to ready, E20 and E21 thresholds. The two misread-rate definitions were clarified on 2026-12-04 (EVALUATION §3.4) | M3 (E16 rule), M5 (router, start to ready), M7, M8 |
| O-029 | ~~Opening files from results: which types open, and how executables and scripts are handled~~. **Resolved 2026-12-04 (D-083):** normal, risky (warning, confirmation, Explorer alternative) and blocked files; the exact lists are fixed in M3 for review. | — |
| O-030 | ~~Background work inside the Syami session vs a scheduled task or service~~. **Resolved 2026-12-04 (D-084):** a session coordinator owns the lifecycle; the LLM idle-unload timeout is still to be measured (E22). | — |
| O-031 | ~~How long task history and undo information are kept~~. **Resolved 2026-12-04 (D-085):** 30 days, clear-history, four undo states, no default quarantine (analysis: M1_FILESYSTEM_SAFETY §13). | — |
| O-032 | ~~Whether the VERITAS reference copy stays git-ignored at the repository root or moves outside the repository~~. **Resolved 2026-12-04 (D-086):** removed (sent to the Recycle Bin) after CODING_RULES.md was checked. | — |
| O-033 | ~~Whether "proceed, accepting that Windows removes older Recycle Bin items" may be offered~~. **Resolved 2026-12-04 (D-087):** refuse; no proceed-anyway option; no making room; the safety margin is validated in E19 (M4) (analysis: M1_FILESYSTEM_SAFETY §12). | — |
| O-034 | ~~Where Syami downloads `qwen3.5:4b` from (Ollama's registry by digest, an owner-published copy, or local import only)~~. **Resolved 2026-12-04 (D-092):** local import only for now; downloads stay in the product vision and need a new decision naming the source. | — |

**Owner reviews still pending from earlier stages:** D-055's working decisions; D-058's working decisions; the four E12 choices (before M9). They were checked for conflicts with D-078–D-088 on 2026-12-04, and none were found (D-088); the reviews themselves remain with the owner.

New questions are added here only when they genuinely block implementation or need information only the owner can provide (CODING_RULES §3).
