# Syami Coding Rules and Implementation Protocol

| | |
|---|---|
| Status | **Binding** rules for how people and coding agents inspect, change, test and report work in this repository |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |
| Companions | [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md) (what the system does), [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) (stages and acceptance), [results.md](results.md) (decisions and evidence) |

The architecture and plan define *what* to build. These rules define *how* the work is done. Adapted from the VERITAS coding rules (D-030). VERITAS-specific rules (simulation ground-truth isolation, physical constants, actuation fail-safes, its technology stack) do not apply here.

---

## 1. Inspection and scope

1. **Inspect before editing.** Read the current code, data contracts, configuration and relevant tests before changing a file. Never rely on memory of what the code does.
2. **Work within the active stage.** Change only what the current stage or sub-step of IMPLEMENTATION_PLAN.md requires. Respect module boundaries (plan §3).
3. **Small, reviewable increments.** Each change is coherent and minimal. A defect discovered outside the active stage is reported, not fixed in passing, unless it blocks the stage.
4. **No unsolicited refactoring.** No stylistic rewrites, reformatting or cleanups unrelated to the task. Refactoring is done only when the task needs it for correctness, consistency, reliability or maintainability (D-003).
5. **Reuse existing patterns.** Look for existing helpers, data classes and conventions before writing new ones. Do not duplicate logic.

## 2. Decisions and claims

1. **No silent inventions.** Do not invent requirements, thresholds, parameters, fallback behaviours or semantics. Use the values in QUERY_ARCHITECTURE.md and results.md.
2. **Preserve decisions.** Do not bypass, reinterpret or overturn a decision recorded in results.md. Changing a binding statement requires a new results.md entry.
3. **Provisional values stay labelled.** Every provisional value (`P-` entries) lives in one configuration location, tagged with its results.md ID.
4. **No unsupported claims.** Code, CLI output, labels and documentation must not claim behaviour that is not implemented and tested. Examples: no compatibility claims (D-035), no "content indexed" for a file whose text was not extracted.
5. **No fabricated data or evidence.** Never invent measurements, results or search evidence. A missing input follows an explicit, documented policy.

## 3. Ambiguity and escalation

1. **Routine, reversible choices:** make the call, follow existing patterns, and note it in the stage report (or in results.md if it sets a behaviour or parameter). Do not ask for approval.
2. **Genuine blockers:** a conflict between documents, or between a document and the code, that changes behaviour; or a choice that is irreversible or needs information only the owner has. Then:
   - identify the exact conflict (files, sections, lines);
   - state the options and their consequences;
   - ask one concise question, and do not implement the disputed part until it is answered.
3. **Never choose silently.** Do not resolve a behaviour conflict by picking the most convenient interpretation.

## 4. Syami-specific rules

### 4.1 Privacy and local-first operation
- Indexing and search make no network connections. Model files are loaded from a local path or cache; a download is an explicit, user-visible step (§6).
- Private file contents, queries and indexes never leave the machine and are never committed. Test fixtures are public or synthetic (D-019, D-025).
- Default-level logs contain no document text, query text or full private paths (D-023).

### 4.2 Authority
- SQLite is authoritative for identity, metadata and lifecycle state. LanceDB holds derived, rebuildable data.
- Displayed metadata is hydrated from SQLite. Nothing exists only in LanceDB.

### 4.3 Retrieval semantics
- Retrieval executes the QueryPlan literally: it never adds, drops or relaxes a constraint.
- Hard constraints hold for every result in every group. Relaxation happens only in an opted-in broader search, with labels (D-014).
- Evidence and labels are derived from retrieved data only.
- A failed channel is reported as degraded, never as an empty result.

### 4.4 Index consistency and recovery
- Only confirmed absence deletes a record. A scan error, an inaccessible path, a locked file or a failed store open is uncertainty (D-020).
- No code path creates, recreates or overwrites a store because it failed to open.
- Replacement writes new data before retiring old.
- Copies are distinct files.
- Cross-store differences are repaired by reconciliation, not by blind retries.

### 4.5 Data protection
- Never delete, reset or overwrite the repository's `data/` directory, a user's index, or user files without explicit instruction (D-022).
- Tests use temporary data roots only.

## 5. Testing and reproducibility

1. **Never assume code works.** Written, compiling or plausible code is not done. Run the relevant `pytest` tests before declaring a step complete, and the full suite before a milestone commit.
2. **Fix defects test-first.** Every defect fix lands with a test that fails before the fix.
3. **Meaningful assertions.** Tests assert contracts and invariants (IMPLEMENTATION_PLAN §4), not merely that code runs.
4. **Determinism.** Random generators use pinned seeds. Relative dates use an explicit `reference_time`. The same inputs give the same outputs.
5. **Measured performance.** Latency and resource claims come from the project harness, and are recorded in results.md with data version, commit, hardware and configuration.

## 6. User control over consequential operations

Ask before:
- **Destructive operations:** deleting files or directories, resetting or rebuilding a database or index outside temporary test roots.
- **Downloads and installs:** new dependencies, model downloads, large datasets. State the package or file, its size and licence. Adding the dependencies already approved in IMPLEMENTATION_PLAN.md is not a new install decision.
- **Long or expensive jobs:** runs expected to take more than a few minutes, such as full evaluations at scale. State the estimated runtime first.
- **Remote and repository operations:** pushing, creating, renaming or deleting branches, tagging, rewriting history. Work happens on `master` only (D-026).

Local commits at agreed milestones are part of the workflow and need no separate approval.

## 7. Dependencies and architecture

- **Approved runtime stack:** Python standard library, `lancedb`, `pyarrow`, `numpy`, `sentence-transformers` (with `torch` and `transformers`), `pypdf`, `python-docx`, `python-pptx`; for S7b's formats (D-058, approved by the owner on 2026-12-02): `openpyxl` (with `et-xmlfile`), `xlrd`, `defusedxml`. **Dev only:** `pytest`; `xlwt` (`.xls` test fixtures, D-058).
- Anything else needs a recorded justification and approval.
- Runtime dependencies must be permissively licensed (D-034).
- Use the standard library first.
- No daemons, local servers, caches such as Redis, ORMs or message queues (D-016, D-021).
- Keep the layering: domain is pure; application orchestrates; infrastructure performs I/O. Ranking, planning and labelling stay pure.
- Prefer direct implementations to speculative abstractions, generic wrappers or deep inheritance.

## 8. Errors and provenance

- **Fail explicitly.** No `except Exception: pass`. Catch specific exceptions, convert them into typed results or re-raise, and log useful context without private content.
- **Fail safe for data.** When state is uncertain, keep data and report; never delete or overwrite to "recover".
- **Provenance.** Every metric and result records where it came from: data version, code commit, configuration and seeds. Never emit placeholder or mock numbers as results.

## 9. Reporting

When completing work or asking for input:
- be direct and concise;
- list changed files and why;
- state which tests and checks ran and their results;
- state what remains unverified;
- raise only genuine open questions or risks.
