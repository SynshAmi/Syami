# Syami V1 Implementation Plan

| | |
|---|---|
| Status | Stages S0–S7b: **complete** (history). Still **binding:** architecture boundaries (§3), invariants (§4), technical rules (§5), testing strategy (§7), parameters (§8), data-consistency requirements (§9). Stages S8–S10 are **superseded** by [ROADMAP.md](ROADMAP.md) (D-059, 2026-12-03). |
| Version | 2, 2026-11-30 (replaces version 1 of 2026-10-13; changes in §12) |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |
| Behaviour contract | [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md) |
| Decisions and evidence | [results.md](results.md) (IDs such as D-016, E6, P-002) |
| How work is done | [CODING_RULES.md](CODING_RULES.md) (binding, D-030) |
| Current plan | [ROADMAP.md](ROADMAP.md) (milestones M0–M10) |
| Supporting research (non-binding, archived) | [archive/SYAMI_ENGINEERING_ROADMAP.md](archive/SYAMI_ENGINEERING_ROADMAP.md), [archive/QUERY_PREPARATION_REPORT.md](archive/QUERY_PREPARATION_REPORT.md) |

---

## 1. Purpose and goal

**Status (2026-12-03, D-059).** This plan delivered Syami's retrieval engine (S0–S7b). The project's goal is now a local-first AI file-management assistant ([PRODUCT.md](PRODUCT.md)), delivered by [ROADMAP.md](ROADMAP.md). The sections listed as binding in the header still apply to all work; the stage list below is the record of how the engine was built. The original purpose follows.

This plan is the implementation contract for Syami V1. Its goal (D-003) is a **genuinely working, reliable V1 search with a deliberately narrow, evidence-backed feature set**.

- Known correctness issues are fixed as part of the work.
- Refactoring is done where it is needed for correctness, consistency, reliability or maintainability.
- No unrelated scope is added.

Consequential choices are made through the pre-registered experiments in results.md, not by convenience (D-001).

---

## 2. Baseline at the start of this plan (verified at commit `2e45aff`, 2026-11-30)

Historical: this is the state before S1. The current state is in ROADMAP.md §1.

### 2.1 Implemented

| Area | Files | State |
|---|---|---|
| Domain contracts | `domain/document.py`, `domain/search.py` | Implemented; `SearchQueryPlan` is replaced in S5 |
| SQLite schema, identity keys, lookups, hydration | `infrastructure/database/db.py` | Implemented. Metadata candidates exist, but path matching is a prefix `LIKE` the planner cannot use, and there is no created-time filter. |
| Scan, rename and delete detection | `application/indexing.py`, `infrastructure/filesystem/*` | Implemented with known defects (§2.3) |
| Extraction | `infrastructure/documents/*` | PDF, DOCX, PPTX, TXT, MD at that commit. Extended since by D-051 (S4) and D-058 (S7b); the current list is QUERY_ARCHITECTURE §10. |
| Chunking, embedding | `application/documents/chunker.py`, `infrastructure/embedding/embedder.py` | Implemented. Character-based chunks; some exceed the model's 256-token limit. |
| Processing worker and scheduler | `application/documents/{processing,worker,scheduler}.py` | Implemented; no crash recovery or retry |
| LanceDB store | `infrastructure/vector/lancedb_store.py` | Four searches, raw filter strings, metadata update, delete. No copied date/size columns, no phrase support, no typed failures. |
| Deterministic planner | `application/search/planning.py` | Implemented with reproduced defects (H-002) |
| Experiments inside the package | `application/search/experimental_planning.py`, `application/search/llm_planning.py`, `scratch/*` | Not production code (H-001) |
| Ranking, execution, evidence, labels, interface, retrieval evaluation | none | Not started |

### 2.2 Tests

| Suite | Contents |
|---|---|
| `tests/unit` | `test_query_planner` (27), `test_experimental_planning` (16), `test_db_schema_and_identity` (3), `test_identity_normalization` (4), `test_search_domain` (5), `test_grounding_validator` (24; needs `pytest`, which is not installed) |
| `tests/integration` | `test_lancedb_search` (9), `test_indexing_identity` (1) |

`test_lancedb_search.py::test_metadata_only_update_without_reembedding` currently asserts the stale-title-vector behaviour as correct (D-028). Rename and delete synchronisation from indexing to LanceDB has no end-to-end test.

### 2.3 Known defects to fix in this sprint (D-028)

1. A copy whose name sorts first takes over the original's identity.
2. An unreadable subdirectory leads to deletion of records for files that still exist.
3. One unreadable file blocks all genuine deletions.
4. A failed LanceDB table open during a write recreates the table.
5. A failed channel returns `[]`, indistinguishable from no matches.
6. Rename leaves `title_vector` stale, and `document_type` drifts between `text` and `md`/`txt`.
7. Storage grows without bound because table versions are never cleaned up.
8. Crashed documents stay `processing` forever; failed documents are never retried.
9. Text-less documents are marked `completed`.
10. The planner defects in H-002.
11. Dependencies are undeclared: `pyproject.toml` lists only `pypdf`.
12. The database path is not injectable in processing and the worker.
13. There is no configuration module, logging setup or composition root.

Items 1–5 and 7 are unverified observations to be reproduced as regression tests (results.md, "Unverified observations").

### 2.4 Mapping from the version 1 phases

| Version 1 phase | Status | Where it continues |
|---|---|---|
| 0 Contracts | Complete | Extended in S5–S6 |
| 1 SQLite identity and metadata | Complete | Extended by migrations in S1–S2 |
| 2 Deterministic planning | Complete, with defects | Rebuilt internally in S5; tests carried over |
| 3 LanceDB retrieval infrastructure | Partial | Completed and corrected in S4 |
| 4 Ranking | Not started | S6 |
| 5 Execution | Not started | S6 |
| 6 Evidence and degradation | Not started | S6 |
| 7 Interface | Not started | S8 |
| 8 Evaluation | Not started | S3a (data and harness), S9 (runs) |

---

## 3. Architecture boundaries

Layering (unchanged):

```mermaid
flowchart TD
    A["interface (CLI)"] --> B["application orchestration"]
    B --> C["domain / pure logic"]
    B --> D["infrastructure (SQLite, LanceDB, filesystem, models)"]
```

| Module | Responsibility |
|---|---|
| `domain/search.py` | Pure plan, constraint, result and label types |
| `application/search/planning/` | Deterministic planner (spans, classification, plan) |
| `application/search/clarification.py` | Clarification policy |
| `application/search/ranking.py` | Pure MaxP, fusion, adjustment, ordering, grouping |
| `application/search/execution.py` | Search orchestration |
| `application/search/labels.py` | Pure assembly of evidence and labels |
| `application/indexing/` | Scan, lifecycle, reconciliation |
| `infrastructure/database/` | SQLite access and migrations |
| `infrastructure/vector/` | LanceDB schema, filter builder, store |
| `infrastructure/runtime/` | Configuration, paths, logging |
| `interface/` | Interactive REPL session and `--json` (M2) |
| `application/session/`, `application/assistant/` | Session, routing, result handles, LLM interpretation (M2, M3, M5) |
| `domain/tasks.py`, `application/tasks/`, `infrastructure/filesystem/operations.py` | File tasks: pure generation; resolution, validation, execution, journal, undo; Windows file operations (M4, M6) |
| `application/models/`, `infrastructure/models/` | Model catalog, consent, download, verification, storage (M2) |

The last four rows were added on 2026-12-03 (ARCHITECTURE.md §3; the contract is ASSISTANT_TASKS_MODELS.md).

Rules:
- Search orchestration does not go in `processing.py`.
- Fusion does not go in LanceDB infrastructure.
- Domain objects do not depend on SQLite or LanceDB.

Exact module names may change during implementation, but the boundaries may not.

---

## 4. Invariants

Each invariant is a contract test, and a change that breaks one is not mergeable.

1. **Copies are distinct.** Equal content hashes never merge files or turn a copy into a move (D-020).
2. **Only confirmed absence deletes.** A scan error, an inaccessible directory, a locked file or a failed store open never deletes or overwrites a record (D-020).
3. **No overwrite on failure.** No code path creates, recreates or overwrites a LanceDB table because it failed to open.
4. **Write new before retiring old.** Replacement of derived data keeps the previous version until the new one is durable; version cleanup keeps a retention floor (D-016).
5. **SQLite is authoritative.** Displayed metadata comes from SQLite; a stale LanceDB copy cannot violate a hard constraint (D-016).
6. **Hard constraints hold.** Every result in every group satisfies every hard constraint, including quoted phrases (D-007, D-014).
7. **No silent relaxation.** A strict-preferred or soft constraint is relaxed only in a labelled group or an opted-in broader search (D-014).
8. **No stale content in normal results** (D-017).
9. **Determinism.** The same plan and index snapshot give the same results.
10. **Failures are visible.** A failed channel is reported as degraded, never as an empty result.
11. **Local only.** No network access during indexing, search, the assistant session or file tasks. The only network use is a model download the user explicitly approves (D-057, D-065). *Amended 2026-12-03 (D-065); version 2 read: "No network access during indexing or search (D-023)."*
12. **`data/` is preserved.** The repository's existing `data/` directory is not deleted or overwritten without explicit confirmation (D-022).

The file-task invariants T1–T9 (ASSISTANT_TASKS_MODELS §19) have the same status as these.

---

## 5. Implementation rules

How work is done (inspection, scope, decisions, escalation, testing, user control, dependencies, errors, reporting) is defined in [CODING_RULES.md](CODING_RULES.md), which replaces the version 1 rule list (D-030). Plan-specific technical rules:

1. SQLite queries are parameterised. LanceDB filters come only from the filter builder; raw user text never reaches a filter string.
2. Use the installed library APIs, verified rather than guessed.
3. Planning, ranking and labelling are pure functions without I/O.
4. Channel-level failure isolation is preserved: one failed channel degrades, it does not fail the search.
5. Provisional values are referenced from one configuration location with their results.md ID.

---

## 6. Stages

```mermaid
flowchart LR
    S0["S0 Docs"] --> S1["S1 Baseline + safety"]
    S1 --> S2["S2 Lifecycle"]
    S1 --> S3a["S3a Eval data + harness"]
    S1 --> S7a["S7a Format audit"]
    S3a --> E15a["E15a LLM pilot (dev only)"]
    E15a --> S9
    S3a --> S3b["S3b Storage experiments E6, E7"]
    S2 --> S4["S4 Vector store v2"]
    S3b --> S4
    S4 --> S5["S5 Planner v2"]
    S3a --> S5
    S5 --> S6["S6 Execution, ranking, groups, labels, clarification"]
    S7a --> S7b["S7b Extractors (after approval)"]
    S6 --> S8["S8 CLI"]
    S7b --> S8
    S8 --> S9["S9 Evaluation runs"]
    S9 --> S10["S10 V1 readiness"]
```

Each stage ends with its acceptance checks, a stage report, and a local milestone commit on `master` (CODING_RULES §6, §9).

**Status (2026-12-03).** S0–S6 are complete; S7a is complete; S7b is implemented with real-file E12 open. E15a was not run. S8, S9 and S10 are superseded by ROADMAP.md (D-059):

| Former stage | Continues in |
|---|---|
| S8 CLI (interactive session, `--json`, folder and exclusion commands, status, doctor) | ROADMAP M2 (and M3 for result handles) |
| S9 Evaluation runs (E1–E5, E9–E14, real-file E12, test split) | ROADMAP M2 (E16 dev baseline) and M9 |
| E15a/E15b | Superseded by E18 (ROADMAP M1, M5; D-069) |
| S10 V1 readiness (no-network test, log privacy, reliability, E13, user docs, `data/` decision) | ROADMAP M9 and M10 |

### S0 Documentation

- **Tasks:**
  - create PRINCIPLES.md, CODING_RULES.md and results.md;
  - rewrite QUERY_ARCHITECTURE.md and this plan;
  - close the open questions (D-031 to D-037);
  - rename the report to QUERY_PREPARATION_REPORT.md;
  - add status headers to the roadmap, report and handoff, with errata on the roadmap.
- **Acceptance:** the owner has reviewed the diff.

### S1 Baseline and safety

- **Tasks:**
  1. Declare runtime dependencies in `pyproject.toml` with lower bounds matching the installed versions. Add `pytest` as a dev-only dependency (D-027). Update `uv.lock`.
  2. Add `pytest` configuration and `tests/conftest.py`: a temporary data root per test, and one embedder per session.
  3. Add a typed configuration and paths module. The data root is `%LOCALAPPDATA%\Syami`, overridable with `SYAMI_HOME`. Tests always use a temporary root (D-022). Add a logging setup that keeps query and document text out of logs at default level.
  4. Make the SQLite connection or path injectable in processing, the worker and the exclusion policy.
  5. LanceDB store: distinguish "table does not exist" from "table failed to open"; never create or overwrite on failure; raise typed errors; remove bare `except` blocks. Search methods raise `ChannelUnavailable` instead of returning `[]` on failure.
  6. Scanner: pass an error handler to the directory walk, and record directories that could not be listed. Deletion reconciliation skips every document under such a directory (interim form; scoped fully in S2).
  7. SQLite: WAL mode, busy timeout, and `PRAGMA user_version` with ordered, idempotent migrations. The existing column-detection logic becomes migration 1.
  8. Move `experimental_planning.py`, `llm_planning.py` and their tests out of the production package into `experiments/`, keeping them runnable for reproducibility (H-001).
- **Tests:**
  - regression tests for defects 2, 4 and 5 in §2.3, each failing first;
  - a migration test from a pre-identity-key database;
  - configuration precedence.
- **Acceptance:** a clean `uv sync` followed by `pytest` passes, and no test writes outside its temporary root.

### S2 Indexing lifecycle

- **Tasks:**
  1. **Migrations:** `scope_id`, `display_path` (original case), `file_id` (volume serial + file index), `attempt_count`, `next_attempt_at`, `indexed_content_hash`, `content_state`, a lease timestamp, and a `meta` table (schema, chunker and model versions).
  2. **Metadata rows for every file** in selected folders (D-018). Hash only files whose type is content-indexed and whose size or modified time changed.
  3. **Move vs copy, resolved after the walk:**
     - same file identity at a new path → move;
     - otherwise the content hash is used only when the old path is confirmed absent (its parent directory was listed successfully) and the match is unique on both sides;
     - everything else is a new file (D-020).
  4. **Deletion** only of documents confirmed absent. Unlisted subtrees and unreadable files keep their records.
  5. **Tombstoned deletes** and a reconciler that compares SQLite and LanceDB and repairs differences (D-016).
  6. **Lease expiry** for documents stuck in processing; retry with backoff and capped attempts; `metadata_only` with a reason for text-less files.
  7. **Content change (D-017):** record the new hash in SQLite at detection; old chunks become `stale_content`; replace after reprocessing; the reconciler removes stale chunks only after replacement succeeds.
  8. **Created time** from `st_birthtime`; **Windows creation-time fixture tests** (D-028): copy (several methods), rename, same-volume move, atomic save, delete-and-recreate.
  9. The scheduler also triggers scans.
- **Tests:**
  - scenario tests over a fixture tree: create, modify, rename, move, copy (both name orders), delete, restore, case-only rename, locked file, unreadable subtree;
  - kill-and-restart at each write step;
  - regression tests for defects 1, 3 and 8.
- **Acceptance:** every scenario converges without manual action, and invariants 1, 2, 4 and 8 hold.

### S3a Evaluation data and harness

- **Tasks:**
  1. **Labelling guide.** Gold plans use the QueryPlan schema (spans, both axes, enforcement, ambiguity readings) with a fixed `reference_time` per query, and are written without seeing any system output. Re-label the 60 benchmark queries under it. Build a failure bank from H-002 and every defect found later, plus contrast pairs and the E4 imperfect-wording slice.
  2. **Synthetic public corpus** (about 300 documents, 20–30 topics), built by a script, with planted collisions, identical copies, created/modified divergence and week-boundary dates. Every document records its topic label and collision group, so graded relevance is derived by construction (target = 2, same topic = 1); a 10 % human-reviewed sample validates it.
  3. **Generated queries** from two models that are neither planners under test nor of their model family, using synthetic corpus descriptions only (D-025). The implementer prepares a generation pack; the owner runs it (D-044). Cover the stratum allocation in results.md "Datasets", generating about 15 % extra for review removals. Measure query–target word overlap. A human reviews a sample.
  4. **Handwritten slice** from the owner (about 15–20 initially, growing with use; evaluation only; not a blocker, D-044).
  5. **Local-file tooling** (D-043): a git-ignored `eval/local/` folder holds configured test roots, exclusions, owner-written queries and judgments. The local index uses its own data root. Only aggregate metrics leave this folder (into results.md); nothing private is committed or sent anywhere.
  6. **Freeze** a group-aware dev/test split: corpus documents and their collision groups go to one side, queries follow their target, and pairs and perturbation families stay together. Record the hash before any planner rule or prompt work.
  7. **Metric and statistics code:** paired bootstrap, exact McNemar, Wilson intervals, and the E15 above/below/inconclusive classification against τ. Each has its own unit tests.
  8. **Performance harness and synthetic scale generator** (10k–250k chunks).
  9. **Planner-adapter harness** for E2 and E15. Any `query → plan` callable can be plugged in. Each call records latency, RSS and (on a GPU) VRAM, timeouts, fallbacks and failures, plus model, prompt and decoding pins. Runs can be GPU or CPU-only.
  10. **Experiment-only LLM adapter** in `experiments/`, replacing the full-schema `localhost` client: compact schema, `127.0.0.1`, span-citing output, fallback to the deterministic plan. Nothing in `src/syami` imports it.
  11. **Exclusion verification** (D-043), checks 1–3, 5 and 6:
      - a committed automated test using dummy marker files in temporary directories, covering an explicitly excluded folder and a nested excluded folder, with spies on extraction, chunking and embedding, and an index scan for marker tokens;
      - the same checks on the configured local test root (`Syami_TestWorkspace`), using the `_syami_exclusion_check/` dummy fixture and any owner-configured exclusions (verified by path only).
- **Acceptance:**
  - one command produces a results file for any `plan → ranked ids` callable;
  - the stratum minimums in results.md "Datasets" are met after review;
  - the dataset version and split hash are recorded in results.md;
  - the planner-adapter harness runs D1 on dev;
  - the exclusion checks pass, both in the automated test and on the local test root.
- **Decided (D-042):**
  - base allocation, with the limitation that small gains may be inconclusive;
  - gold plans drafted by the implementer before any planner rule work, with the owner reviewing at least 20 %.

### E15a Local-LLM pilot (dev only)

*Not run; superseded by E18 (D-069). Kept as written.*


- **When:** after S3a; runs alongside S3b, S4 and S5. It blocks nothing except E15b's LLM arms.
- **Tasks:**
  - E15a as pre-registered in results.md: D1 vs L1 at plan level on dev (D2 added as it matures);
  - the E1 cue-frequency audit;
  - GPU and CPU-only resource profile of `qwen3.5:4b` and `qwen3.5:0.8b` (the 0.8b download is approved for local experimentation only, D-041);
  - the per-query variance needed to re-estimate E15b's resolution.
- **Outputs:**
  - a results.md entry;
  - latency and RAM budget proposals (O-017);
  - a go/no-go for the LLM arms in E15b.
- **Constraints:** local only; dev split only; the test split is not read.

### S3b Storage experiments

- **Tasks:**
  - E6 (lexical engine);
  - E7 (metadata execution strategy), on the S3a synthetic data and scales.
- **Acceptance:** E6 and E7 entries complete in results.md, or marked inconclusive with the missing evidence. S4 then implements the chosen option, or keeps the provisional default.

### S4 Vector store v2

- **Tasks:**
  1. **Explicit Arrow schemas**, created once. The layout version and embedding model are recorded per index in the `vector_indexes` registry (D-050), not in `meta`.
  2. **Write path:** new rows are written before old ones are retired; batched across documents; maintenance with a version-retention floor and cleanup (D-016).
  3. **Columns:**
     - chunks: document id, chunk index, text, vector, source content hash, copied type/size/created/modified (P-007 or the E7 result), locators;
     - documents: id, filename text, filename vector.
     - No folder paths on chunk rows.
  4. **Rename:** recompute filename text and filename vector, using one canonical type vocabulary (D-028). Update the test that asserted the old behaviour.
  5. **Filter builder:** whitelisted columns, typed literals, escaping; always `prefilter=True`. A contract test shows post-filtering would drop matching rows and that the builder never uses it (D-028).
  6. **Lexical index** able to serve phrase candidates (positions, stop words kept), or the E6 alternative.
  7. **Token-aware chunking** within the embedding model's limit, with a minimum chunk size and locators. A `chunker_version` change reprocesses files in place (D-050).
  8. **Best-effort sync after SQLite commits;** stale copies marked and checked against SQLite at query time; the reconciler repairs them (E8).
  9. Index versioning (D-050): in-place reprocessing for chunker and extractor changes; a separate-index rebuild, validated and then switched to, for embedding-model or layout changes. The previous index is kept until discarded. A file that would lose content search at a switch (failed, no text, or source unavailable) needs the owner's decision naming it (D-050 amendment).
  10. Chunk-level embedding reuse: unchanged chunk texts keep their stored vectors when a file is processed again (D-053).
  11. A resource limit reached while reprocessing an unchanged, already-indexed file keeps its earlier content searchable (D-054).
- **Tests:**
  - contract tests for invariants 3, 4, 5 and 10;
  - phrase candidate and verification tests;
  - filter-builder tests for every operator and escaping;
  - E8 failure injection.
- **Acceptance:** E8 gates pass.

### S5 Planner v2

- **Tasks:**
  1. **QueryPlan schema** (QUERY_ARCHITECTURE §5), replacing `SearchQueryPlan`.
  2. **Annotators over immutable spans**, plus an overlap resolver. No stage edits text.
  3. **Quotes:** balanced delimiters, apostrophes kept inside words, hard all-must-match (D-007).
  4. **Operators:** the V1 set (D-008), with Syami's own names and no AQS compatibility claim (D-035). Measure `name:` against its gate and record the result (D-036).
  5. **Two-axis classification**, scope rules and the enforcement table (D-004), with contrast-pair tests. Annotation, classification (which produces the ambiguity records) and enforcement are separate pure steps, so an alternative interpreter can be evaluated through the same enforcement gate in E15 without changing the contract. No LLM code is added.
  6. **Date grammar** (D-010, D-011, D-029), with `reference_time` and time zone. Boundary tests cover week, month and year edges; year boundaries for month names ("in December" asked in January, "in March" asked during March); and "last week" vs "in the last week".
  7. **Type vocabulary and presentation cues** (D-012; Word = `.docx` + `.doc`, D-029); **folder cues** with exact segments (D-013), matching every folder that has the name (D-029).
  8. **Identity probes** with the path rule in QUERY_ARCHITECTURE §12.
  9. **Topic text** keeps uncertain words (PRINCIPLES 6).
  10. **Ambiguity records and degraded plans.**
  11. **Remove the old extraction code.**
- **Tests:**
  - the 27 existing planner tests, adapted where a decision changed the expected behaviour (each adaptation cites the decision);
  - the 16 experimental-planner tests;
  - the H-002 failure bank;
  - property tests: spans in bounds and non-overlapping, determinism, no crash on arbitrary quotes.
- **Acceptance:** E2 gates on the dev split. The test split is scored once in S9.
- **Status (2026-12-01, D-055): complete on dev.**
  - **Tasks 1–11 are done.** The `name:` gate passed: p95 35.7 ms against 50 ms.
  - **The E2 failure bank**, the missing piece of S3a task 1 (H-002 plus the 60 H-001 queries, 69 gold plans), was labelled and committed before planner rule work.
  - **Hard gate passed:** 0 harmful hard constraints on the failure bank. No regression signal on dev.
  - **Version 1 code:** the planner and plan types moved to `experiments/` as E2's baseline. Its 27 tests were ported to v2, and the 16 experimental-planner tests still run against B1.
  - **Moved to S6:** deciding whether to ask (top-10 membership, D-009), the unknown-folder question, and executing `name:`.
  - **Failure-bank label review (2026-12-02):** the owner reviewed 14 of 69 labels (D-042). H11 was corrected: a query that is only a quoted filename or path is now an identity probe (D-007 amendment, planner 2.1). The other 13 were accepted. The gate still passes. Log: `eval/data/gold/review_log.md`.
  - **Still open:** the owner's review of D-055's working decisions.

### S6 Execution, ranking, groups, labels, clarification

- **Tasks:**
  1. **SQLite metadata query** matching planner semantics: exact folder segments, escaped `LIKE`, type sets, created and modified.
  2. **Query modes:** identity, metadata-only (ordered by the constrained date field, D-029), recent, topical (QUERY_ARCHITECTURE §14.1).
  3. **Hard constraints as prefilters;** strict and relaxed lanes; channels run concurrently.
  4. **Quote verification and current-content check** (§14.5–§14.6).
  5. **Ranking:** MaxP, RRF (P-004), normalised metadata adjustment (P-003), identity ordering, deterministic ties.
  6. **Groups:** primary and alternative (δ and N from configuration until E10), plus the broader-search offer and execution with ordered relaxation, and the stale-content group (D-014).
  7. **Structured labels and evidence** (D-015).
  8. **Clarification policy** (D-009): internal comparison of up to three readings, top-10 membership rule, combined questions, `clarification_required`.
  9. **Degradation mapping** for every row of QUERY_ARCHITECTURE §19.
- **Tests:**
  - invariants 6, 7, 9 and 10;
  - exclusion check 4 (D-043): marker tokens and marker filenames never appear in any result group;
  - one test per degradation case;
  - label correctness against stored data;
  - clarification triggers and non-triggers;
  - the broader-search relaxation order.
- **Acceptance:** all invariants pass on the synthetic corpus.
- **Status (2026-12-02, D-056): complete against this acceptance.**
  - **Tasks 1-9 are done:** `execution.py`, `ranking.py`, `labels.py`, planner-aligned SQLite queries, clarification and broader search.
  - **Acceptance passed:** `eval/run_s6_acceptance.py` ran 261 gated dev queries on the synthetic corpus (963 responses) with no violation of invariants 5-10. Exclusion check 4 passes.
  - **Tests:** invariants 6, 7, 9 and 10; one test per §19 row; label correctness against SQLite; clarification triggers and non-triggers; the relaxation order.
  - **For the owner** (D-056, review of 2026-12-02):
    - ~~the 33 % clarification rate on dev queries~~ **resolved by the D-009 amendment** (2026-12-02): a format word in the topic is labelled with `type:` syntax instead of asked about; 85 → 4 questions on the 261 dev queries (1.5 %), matching gold;
    - unsupported files lack filename rows: an S4 change, proposed; exact names and `name:` work today.
  - **Resolved:** model loading is offline everywhere, and the download is an explicit setup step (D-057). Setup: `uv sync`, then `.venv\Scripts\python -m syami.infrastructure.embedding --download`.

### S7a Format audit

- **Done early (S4 M3c, D-051):** the gaps in the current formats, Tier 1 formats (text, code, configuration, HTML, notebooks, RTF, `.eml`), default exclusions and extraction safety limits. S7 covers what remains.
- **Task:** audit `.doc`, `.ppt` and other candidate extensions found in real folders (for example `.xlsx`, `.odt`, `.csv`). For each, record:
  - usefulness for semantic search;
  - local extraction routes;
  - Windows compatibility;
  - expected quality;
  - dependencies and licence;
  - maintenance burden;
  - security;
  - V1 fit.
- **Output:** a recommended small set, plus proposed dependencies and limitations (D-019).
- **Acceptance:** the owner approves the format set and dependencies; runtime dependencies are permissively licensed (D-034, D-037).
- **Status (2026-12-02): complete.** The audit was delivered; the owner then asked for broad V1 format support and started S7b, which settled the audit's open choices as working decisions in D-058 (open to the owner's review). [FORMAT_AUDIT.md](FORMAT_AUDIT.md) is now the format matrix.

### S7b Extractors

- **Tasks:**
  - implement the approved extractors (spreadsheets first, D-051);
  - add fixtures, using public permissively licensed files with licence notices (D-019), and paired reference fixtures (D-037);
  - write tests for malformed, encrypted, truncated, zero-byte and unsupported files.
- **Acceptance:** E12 gates per format. A format that fails stays `metadata_only` and is documented.
- **Status (2026-12-02, D-058): implemented; acceptance partly met.** E12's gates were met on generated fixtures only; the real-file E12 run is open and moves to S9. The new dependencies were approved by the owner on 2026-12-02 (CODING_RULES §7); odfpy was not, so the OpenDocument test fixtures are written by hand (D-058).
  - **Added:** 52 extensions.
    - Spreadsheets: `.xlsx`, `.xlsm`, `.xltx`, `.xltm` (openpyxl), `.xls` (xlrd), `.csv`, `.tsv`, `.ods`, `.ots`.
    - OpenDocument text and presentations: `.odt`, `.ott`, `.odp`, `.otp`.
    - `.epub`.
    - Word and PowerPoint variants: `.docm`, `.dotx`, `.dotm`, `.pptm`, `.ppsx`, `.ppsm`, `.potx`, `.potm`.
    - 30 plain-text extensions.
  - **Same lifecycle as every other format:** scan, isolated extraction, chunking, rebuild and reconciliation; no format-specific indexing.
  - **New dependencies** (pure Python, permissive, pinned; approved by the owner on 2026-12-02): openpyxl, et-xmlfile, xlrd, defusedxml; dev-only fixture writer xlwt.
  - **Also:**
    - password-protected Office files are `encrypted` (Word and PowerPoint extractor version 3);
    - a `cell_limit` reason; extraction is all or nothing;
    - spreadsheet chunks repeat their sheet name and header row;
    - the `office_lock_files` default exclusion;
    - the planner vocabulary is unchanged.
  - **Tests:**
    - per format: success, damaged, encrypted and limits;
    - spreadsheet chunking;
    - lifecycle: reprocess failure, D-054 limits, newly supported types, rebuild, reconciliation, isolated extraction;
    - lock files, offline operation and search.

    `eval/run_format_check.py` passes 43 of 43 checks through the real pipeline.
  - **Deferred** (D-058, FORMAT_AUDIT.md §4): `.doc`, `.ppt`, `.msg`, `.xlsb`, Apple iWork, OCR, archives, media.
  - **Remaining:**
    - **real-file E12:** an S9 task (see S9); the owner chooses the files and settles the open choices listed in results.md E12;
    - `.doc`/`.ppt` paired fixtures from the owner (D-037), only if legacy Office support is wanted.

    S8 may begin after S7b is committed and verified, while real-file E12 remains open and tracked for S9 (the owner, 2026-12-02). S7b's acceptance is therefore not fully met until the S9 run passes.

### S8 CLI

*Superseded by ROADMAP M2 (D-059). Kept as written.*


- **Tasks:**
  - interactive session (one model load);
  - one-shot `search --json`;
  - commands to add and remove folders, manage exclusions, scan, show status, rebuild the index, and run diagnostics ("doctor");
  - rendering of clarification questions, groups, labels and evidence (D-021).
- **Tests:**
  - end-to-end: add a fixture folder, index, search, answer a clarification, opt into a broader search;
  - the JSON schema of every response state.
- **Acceptance:** a new user can index a folder and find files using only documented commands.

### S9 Evaluation runs

*Superseded by ROADMAP M2 and M9 (D-059). Kept as written.*


- **Task:** run E1–E5, E9–E14 and E15b as pre-registered (E15b's LLM arms only if E15a gave a go):
  - tune on dev only;
  - score the frozen test split once;
  - record every result in results.md;
  - lock defaults, or keep them provisional or open where results are inconclusive;
  - run the local-file evaluation on the configured test roots (D-043), including exclusion check 4, recording aggregate metrics only;
  - **E12 on real files** (carried from S7b): on files the owner chooses, with the gates of results.md E12 and the open choices listed there settled with the owner first; aggregate results only.
- **Acceptance:** every planned experiment has a results entry.

### S10 V1 readiness

*Superseded by ROADMAP M9 and M10 (D-059). Kept as written.*


- **Tasks:**
  1. **No-network test:** run the whole workflow with networking disabled, plus a socket-level test asserting only loopback use.
  2. **Log privacy check.**
  3. **Full reliability suite.**
  4. **Performance on the real indexed corpus** (E13), replacing synthetic estimates.
  5. **User documentation:** how queries are interpreted, operators, content states, the created-time limitations, known limitations.
  6. **Decide with the owner** whether to delete the old `data/` directory (D-022).
- **Acceptance:** the V1 definition of done (§10).

---

## 7. Testing strategy

| Layer | Scope | Rules |
|---|---|---|
| Unit | Planner, ranking, labels, filter builder, metrics, migrations | No disk, network or model |
| Integration | One infrastructure boundary at a time | Temporary data root; one shared embedder per session |
| Scenario | Scan → process → search → reconcile, with fault injection | Deterministic; no sleeps |
| Contract | The invariants in §4 | Required for every milestone |
| Evaluation | Pre-registered experiments | Thresholds fixed beforehand in results.md |
| Performance | Harness at fixed scales | Machine and versions recorded |

Planner golden tests are stored as data files (query → expected constraints and ambiguities), asserting on those fields only.

---

## 8. Parameters

All tunable values live in one configuration location, each tagged with its results.md ID:
- RRF k and weights (P-004);
- candidate budgets (P-005);
- metadata adjustment caps (P-003, D-033);
- alternative-group δ and N (provisional 0.10 and 2, D-037);
- chunk sizes;
- retry and backoff;
- version-retention floor.

They are changed only through a results.md entry.

---

## 9. Data consistency requirements

| Event | Required outcome |
|---|---|
| Rename or move, content unchanged | SQLite updated first. LanceDB filename text and **filename vector recomputed**; content embeddings kept; copied type updated if the extension changed. A failed update is marked stale and repaired. |
| Copy | A new record with its own identity; the original is untouched |
| Confirmed deletion | SQLite tombstone → LanceDB rows removed → row removed. A crash leaves a tombstone the reconciler finishes. |
| Unconfirmed absence (scan error, inaccessible directory, locked file) | Nothing deleted; reported |
| Content change | New hash recorded first; old chunks become `stale_content` and are excluded; new chunks written; old chunks retired after success |
| LanceDB open or write failure | Nothing recreated or overwritten; typed error; channel degraded; reconciler repairs later |

---

## 10. V1 definition of done

*Superseded by the cycle definition of done in ROADMAP §3 (D-059), which carries over every item below.*

- Every invariant in §4 is covered by passing contract tests.
- The defects in §2.3 are fixed, each with a regression test.
- S1–S8 acceptance criteria are met.
- Every planned experiment has a results.md entry; provisional values that remain are listed as provisional in QUERY_ARCHITECTURE.md and results.md.
- The no-network test and log-privacy check pass.
- User documentation describes behaviour, operators, content states and known limitations.
- Open items are listed as open, not silently deferred.

---

## 11. Execution protocol

For an instruction such as "Implement M4" or a sub-step of a milestone (earlier: "Implement S2"):

1. Read ROADMAP.md, this plan's binding sections, QUERY_ARCHITECTURE.md or ASSISTANT_TASKS_MODELS.md as relevant, PRINCIPLES.md and the relevant results.md entries.
2. Read the current files involved.
3. Implement only that stage or sub-step.
4. Run its tests and the contract tests.
5. Report the changed files, the tests run and their results, and any discovered conflict.
6. Do not proceed to the next milestone or stage without review.
7. If code conflicts with this plan, stop and report the conflict before inventing a new design.

---

## 12. Changes from version 1

| Version 1 | Version 2 | Record |
|---|---|---|
| §2: "Search does not currently exist"; §18: "There are currently no existing tests"; dependencies listed as if declared | Baseline corrected (§2) | — |
| Phases 0–8 in fixed order, evaluation last | Stages S0–S10; corrective work first; evaluation data before ranking | D-003 |
| 1.5 / §17: "no re-embedding required" on rename | Content embeddings kept; filename vector recomputed | D-028 |
| 2.5: strip prepositions and generic entity words from topical text | Topic text keeps uncertain words; removal only for accepted constraints, operators and command prefixes | PRINCIPLES 6; QUERY_ARCHITECTURE §5 |
| 2.6–2.7: quoted phrases are accumulating clues (Java example) | Quoted phrases are hard; all must match | D-007 |
| 2.3: date predicates on modified time | Created time by default; clarification | D-011 |
| 3.4: source path copied to both tables | No folder paths on chunk rows; folders resolve in SQLite | D-016 |
| 4.4: metadata caps +0.08 / −0.03 | Normalised adjustment for soft constraints only; provisional +0.05 / −0.02 | P-003, D-033 |
| Phase 7: smallest interface boundary | Interactive CLI + `--json`; no server | D-021 |
| §13: evaluation dataset of at least 60 queries | Pre-registered experiments E1–E14 on versioned datasets | D-001, D-025 |
| No invariants for copies or failure safety | Invariants §4 | D-020 |
| Written for "Antigravity" | Agent-neutral execution protocol (§11), same rules | — |

Preserved from version 1:
- the layering and boundaries;
- the implementation rules (now §5) and the stop-on-conflict protocol;
- identity and metadata outside fusion;
- MaxP and RRF;
- the dual metadata lanes;
- SQLite hydration;
- channel-level degradation;
- "parameters are not locked".

---

## 13. Open items

All earlier questions are resolved (results.md, "Open questions"). Items still decided by experiment are listed as provisional defaults (results.md P-001 to P-010) and pre-registered experiments (E1–E15).

Owner approvals pending: O-017 and O-018 were closed as superseded on 2026-12-03 (D-069). The questions for the current cycle are O-020 to O-033 in results.md: O-020, O-022, O-023 and O-024 were resolved on 2026-12-03 (D-071–D-075); O-021 and O-029 to O-033 on 2026-12-04 (D-078, D-083–D-087); O-025 to O-028 in part (D-079–D-082). ROADMAP.md names the milestone each remaining part blocks.

O-016 (model download, D-041) and O-019 (dataset and annotation, D-042) are resolved.
