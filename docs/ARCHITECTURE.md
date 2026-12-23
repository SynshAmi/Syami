# Syami Architecture

| | |
|---|---|
| Status | The architecture as built. Version 2.0, 2026-12-07 (readiness audit: rewritten from the code; earlier versions described planned components). Descriptive: the rules it summarises are defined in the documents it links to, which win on any difference. |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |
| Explained for a reader | [TECHNICAL_OVERVIEW.md](TECHNICAL_OVERVIEW.md) |

---

## 1. Documents

| Document | Role | Binding |
|---|---|---|
| [PRINCIPLES.md](PRINCIPLES.md) | The principles every decision follows | Yes, highest |
| [PRODUCT.md](PRODUCT.md) | Vision, experience, capability scope | Scope is decided in results.md (D-059) |
| [ARCHITECTURE.md](ARCHITECTURE.md) | This overview | No (descriptive) |
| [TECHNICAL_OVERVIEW.md](TECHNICAL_OVERVIEW.md) | How and why it works, for presentations | No (descriptive) |
| [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md) | Contract: query interpretation, retrieval, ranking, results | Yes |
| [ASSISTANT_TASKS_MODELS.md](ASSISTANT_TASKS_MODELS.md) | Contract: assistant, routing, LLM, session state, file tasks, models, resources, visual search, OCR, interface | Yes |
| [ROADMAP.md](ROADMAP.md) | Milestones of the current cycle and their state | Yes |
| [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) | Stages S0–S7b (complete); the invariants and data-consistency rules | Yes (invariants, §9); stages are history |
| [CODING_RULES.md](CODING_RULES.md) | How work is done | Yes |
| [EVALUATION.md](EVALUATION.md) | What is evaluated and how | Yes |
| [results.md](results.md) | Decisions, provisional values, experiments, results, open questions | Authoritative for decisions |
| [FORMAT_AUDIT.md](FORMAT_AUDIT.md) | Format matrix and limits | Reference for QUERY_ARCHITECTURE §10 |
| [SETUP.md](SETUP.md), [USER_GUIDE.md](USER_GUIDE.md) | Installation and operation; using Syami (shipped in the release ZIP with the README) | Reference |
| [DEVELOPMENT.md](DEVELOPMENT.md), [CLEAN_INSTALL_TEST.md](CLEAN_INSTALL_TEST.md) | Development environment, checks, releases; the test before a build is shared | Reference |
| [GUIDE_OWN_LAPTOP.md](GUIDE_OWN_LAPTOP.md), [GUIDE_SHARING.md](GUIDE_SHARING.md) | The owner's guides: daily use, giving Syami to friends | No |
| [indexing/](indexing/README.md) | S0–S8 indexing and storage research, plans, stage reports and measurements | No (evidence; decisions are in results.md) |
| [spikes/](spikes/), [archive/](archive/) | Spike evidence; superseded records | No |

Each rule lives in one place. Other documents link to it instead of restating it (D-070).

---

## 2. Layers

```mermaid
flowchart TD
    UI["interface: cli, repl, render, render_tasks, json_output, onboarding, mascot"] --> SS["application/session: SessionCoordinator, router, references, lane"]
    SS --> IP["application/interpreter: Interpreter (optional LLM)"]
    SS --> SE["application/search: planner, execution, admission, ranking, labels"]
    SS --> TK["application/tasks: syntax, clarify, planning, service, executor, journal, recovery, undo"]
    SS --> PR["application: preferences, personality, folders, workspaces, status, images, open_policy"]
    SS --> MM["application/models + application/llm"]
    LANE["background lane"] --> IX["application: indexing, documents (processing, scheduler, chunker), reconciliation, index_rebuild, images"]
    SE --> DM["domain: query_plan, request, search, tasks, organise, document, model_catalog"]
    TK --> DM
    IX --> DM
    SE --> INF["infrastructure: database, vector, filesystem, documents, embedding, ocr, vision, llm, models, runtime"]
    TK --> INF
    IX --> INF
    MM --> INF
    INF -.-> LS["llama-server child process: Job Object, loopback, per-start key"]
    INF -.-> EX["extraction child process: per-file time limit"]
```

- **domain/** is pure: no I/O. Plans, requests, task specifications and organising rules.
- **application/** orchestrates use cases and owns every decision.
- **infrastructure/** performs all I/O: SQLite, LanceDB, the filesystem, Windows APIs, models, child processes.
- **interface/** renders typed outcomes and collects input. It holds no search or task logic, and the `--json` output is produced from the same outcomes.

---

## 3. Components

| Component | Modules | Responsibility |
|---|---|---|
| Entry points | `interface/cli.py` (`syami lockin`, `syami search … --json`, `syami models …`); `syami.cmd` (launcher), `bin\syami.cmd` (the command on the user PATH, added by `setup.cmd`) | Start a session or a one-shot command |
| REPL and rendering | `interface/repl.py`, `render.py`, `render_tasks.py`, `console.py` (`SafeConsole`), `copy.py` (all fixed wording), `onboarding.py`, `folder_picker.py`, `mascot/` | Input line, output, first-run flow; control and bidi characters stripped from all output |
| Session | `application/session/coordinator.py` (`SessionCoordinator`), `router.py`, `references.py`, `lane.py`, `events.py` | Lifecycle, turns, result sets (last 20, memory only), pending questions and approvals; background lane |
| Interpreter (optional) | `application/interpreter/interpreter.py`, `prompts/` | Free-form text → schema-constrained JSON → deterministic validation → `Request` |
| LLM runtime | `application/llm/runtime.py` (`LLMRuntime`), `settings.py`; `infrastructure/llm/llama_server.py`, `process.py`, `devices.py`, `system.py` | On-demand load, idle unload, memory checks, device choice; on by default above 8 GB RAM (D-117) |
| Search | `application/search/planning/` (`QueryPlanner`), `execution.py` (`SearchCoordinator`), `admission.py`, `ranking.py`, `labels.py` | Deterministic plan → identity, metadata or four-channel topical retrieval → SQLite admission → RRF ranking → evidence |
| Visual search | `application/images.py`; `infrastructure/vision/encoder.py` | CLIP image vectors (SQLite table), text-to-image and similar-image search |
| Scanning | `application/indexing.py`; `infrastructure/filesystem/scanner.py`, `cloud.py`, `hasher.py` | Walk, identity, moves, confirmed deletion, checkpoints |
| Exclusions | `application/exclusion/policy.py` (`ExclusionPolicy`) | Mandatory, default and user tiers; counted skips |
| Workspaces and folders | `application/workspaces.py`, `folders.py`, `status.py` | Named sets of roots; minimal scan scopes; `/status` |
| Processing | `application/documents/processing.py` (`DocumentProcessingService`), `scheduler.py`, `chunker.py`, `lifecycle.py`, `worker.py` | Extract → chunk → embed (with reuse) → write LanceDB → record in SQLite; retries |
| Extraction | `infrastructure/documents/` (`registry.py`, per-format processors, `isolation.py`, `limits.py`, `image_ocr.py`); `infrastructure/ocr/windows_ocr.py` | 144 extensions in an isolated child process; Windows OCR |
| Embedding | `infrastructure/embedding/embedder.py` (`SentenceTransformerEmbedder`) | all-MiniLM-L6-v2, offline loading from the model store; installed from the release's copy or by `/models install search` |
| Vector store | `infrastructure/vector/lancedb_store.py` (`LanceDBVectorStore`), `schema.py`, `filters.py` | `chunks` and `documents` (filename) tables, vectors plus full-text indexes |
| Consistency | `application/reconciliation.py`, `consistency.py`, `index_registry.py`, `index_rebuild.py` | Repair LanceDB from SQLite; separate-index rebuild and switch |
| File tasks | `application/tasks/` (`TaskService`, `Executor`, `Journal`, `planning.py`, `syntax.py`, `clarify.py`, `duplicates.py`, `recovery.py`, `undo.py`); `domain/tasks.py`, `domain/organise.py`; `infrastructure/filesystem/operations.py`, `recycle_bin.py` (`WindowsRecycleBin`), `launch.py` | Preview, approval, journaled execution, recovery, undo, Recycle Bin |
| Opening files | `application/open_policy.py` | Normal, risky (ask), blocked |
| Preferences and personality | `application/preferences.py`, `personality.py`; `infrastructure/runtime/settings_file.py` | Five closed preferences, learning by counts, session personality; safe `settings.json` writes |
| Models | `application/models/manager.py` (`ModelManager`), `catalog.json`; `infrastructure/models/store.py` (`ModelStore`) | Catalog with per-file SHA-256; verified local import; verify and remove |
| Runtime paths and logging | `infrastructure/runtime/paths.py`, `logging_setup.py` | Data folder (`SYAMI_HOME`), log file |

---

## 4. Persistence boundaries

| Store | Location | Holds | Authority |
|---|---|---|---|
| SQLite `syami.db` | data folder | Documents and lifecycle, scopes, workspaces, exclusions, index registry, image vectors, the task journal and history (30 days) | **Authoritative** (D-016); migrations run at start-up |
| LanceDB `lancedb/` | data folder | `chunks` (text, vector, full-text index) and `documents` (filename rows) | Derived; admitted against SQLite on every search; repaired by reconciliation; rebuildable |
| Model store `models/` | data folder | Imported models and engines, `manifest.json` | Verified against the catalog's SHA-256 values |
| `settings.json` | data folder | `llm`, `preferences` (including a saved personality and the learning counts), mascot, `storage` (the free-space reserve) | Written only through `settings_file.update_section`; an unreadable file is never overwritten |
| `logs/syami.log` | data folder | Counts, states, error types; no contents, queries, conversations or full private paths (D-023) | — |
| `tasks.lock` | data folder | OS file lock: one task-running session | — |
| Session memory | process | Result sets, pending question, pending preview, session personality and instructions | Discarded at session end (D-064) |
| Hugging Face cache | outside (`HF_HOME`) | Downloaded MiniLM and CLIP | Read offline only |

The data folder is `%LOCALAPPDATA%\Syami`, or `SYAMI_HOME`; a git checkout defaults to `%LOCALAPPDATA%\Syami-dev`, so development never shares an installed copy's data. It is always excluded from scanning.

---

## 5. Process model

- **One process per session**, started by the user; no service, no daemon (D-021). `SessionCoordinator.start()` returns at once; the embedding model loads on a thread (D-089).
- **Background lane** (`session/lane.py`): one thread runs cycles. Each cycle scans every scope, maintains the index, processes the queue, reconciles, then encodes images; while a long queue is processed, image encoding also gets a bounded share (a quarter of a slice) after every processing slice, so visual search grows with the rest. Cycles run at start, on `/scan` or a new folder, and every 30 minutes. A step is never interrupted. Between steps the lane yields to interactive turns, waits while an exclusive section runs, and stops at the next checkpoint on `/quit`.
- **Extraction child processes** (`ExtractorPool`, 1–4 by processors and memory, `SYAMI_EXTRACTION_WORKERS` overrides): each claimed batch is extracted ahead in parallel while the parent embeds; each child has the per-file time limit and is killed and restarted on a hang or crash (D-051). The file's fingerprint is taken before its extraction starts and must still match at publication.
- **`llama-server` child process**, only when the model is needed: suspended start inside a kill-on-close Job Object, `127.0.0.1` only, a random per-start API key, proxy bypassed (D-072).
- **No generated commands:** Syami never runs generated PowerShell or shell. File operations and opening files use its own code and Windows APIs (D-088).
- **Network:** only the explicit model installs (`/models install`, setup's fallback download of the search model, `embedding --download`, `vision --download`). Everything else is offline (invariant 11).

---

## 6. Main data flows

### 6.1 Indexing

```text
scan scope → scanner (no links, once per folder, no cloud reads) → exclusion policy
  → SQLite row per file (identity, metadata) → moves by identity → confirmed deletions
  → content-indexed types queued (no contents read; processing hashes them)
  → scheduler: claims by cost tier (everyday documents and small text, then images, then larger code and documents, then bulk data and the largest; schema 16)
  → isolated extraction, a batch ahead in parallel → chunker (≤ 256 tokens) → embedder (one call per file, reuse unchanged texts)
  → LanceDB rows written (new before old retired) → SQLite records live versions
  → reconciliation repairs any difference → image encoding (CLIP) for images
```

### 6.2 Search

```text
text → QueryPlanner → QueryPlan (topic, constraints, ambiguities)
  → clarification if material → SearchCoordinator:
      identity | metadata-only | topical (filename FTS, filename vector, content FTS, content vector)
  → admission against SQLite → ranking (MaxP, RRF k=60, capped soft adjustment)
  → hydration → labels and evidence → evidence strength (confident before weaker, per section) → ResultSet Rn
```

A dense channel always returns its nearest files, however unrelated. `application/search/confidence.py` (D-131) marks
each ranked result *strong*, *good* or *weak* from its own evidence (exact name or phrase, share of the query's words
found, cosine of its best passage), with thresholds measured on development data. A search with no confident result
says so. The session (`confident_first`; D-132) puts every confident result first and leaves the weaker ones to `more`;
the search engine's own order, which the evaluation scores, is unchanged. `page_end` (D-133) is the only place that
decides where a page ends, for the session and the display. A page is a view: the result set and its numbers never change.

### 6.3 An assistant turn

```mermaid
flowchart LR
    T["User line"] --> R{"router.py"}
    R -- "command, answer, approval, reference, task verb" --> D["Deterministic path"]
    R -- "free-form, model on" --> I["Interpreter: LLM JSON → validation"]
    R -- "anything else" --> S["Search"]
    I -- "search / refine / reference / task recognised" --> Q["Request"]
    I -- "invalid or unavailable" --> S
    D --> Q
    Q --> H["SessionCoordinator.handle"]
    H --> SE["SearchCoordinator"]
    H --> TS["TaskService.preview"]
    H --> OT["memory, personality, status, models, workspaces…"]
```

**What decides what (D-131).**

| Part of a request | Decided by | Language model |
|---|---|---|
| Commands, approvals, result references, acknowledgements, status, folder listing, "what matches?" | `router.py` and the session: fixed forms | never |
| File details (`type:`, `in:`, `empty`, dates, sizes) and the plain words for them | `QueryPlanner`, one plan for typed and plain forms | never |
| Which folders exist | the filesystem (`SessionCoordinator._folder_tree`, `syntax.Places`); links and junctions are not followed | never |
| Which files "all PDFs in Inbox" means | `syntax.parse_scoped` → a rescan → `SearchCoordinator.complete` (SQLite, no cap) | never |
| Which files a topic finds | keyword and embedding channels, rank fusion, evidence strength (semantic retrieval; a 90 MB embedding model, not the language model) | never |
| Why a file matched | its stored passages (`_evidence`, `_passage`) | never |
| Paths, collisions, protected places, preview, approval, identity re-check, execution, journal, undo, recovery | `application/tasks/` | never |
| A file task in free wording ("could you put the first two into Pictures", "naam ke aage 2023- laga do") | the interpreter proposes; the task parser re-reads it; the preview shows it | **yes** |
| An informal answer to a task question; a personality request | a proposal checked by the same rules | **yes** |
| Other free-form lines (a cue word such as "what", "how", "you") | the interpreter, with the search guard | yes, with no measured benefit (results.md D-131); an owner decision is open |

Why the remaining uses are justified: on the frozen D-108 set the model raises correct outcomes from 87 to 109 of 115,
and all 22 gains are task instructions in free wording. Nothing else it was asked improved.

**Without the model** (not installed, off, or failed): everything in the "never" rows works unchanged. Free wording is
searched, or the task reply names the form to use. Search needs the embedding model; without that, names, words and file
details still work.

### 6.4 A file task

```text
Request → TaskSpec → selection (document ids re-read from SQLite; identity checked)
  → build_preview (deterministic; never overwrite; names; protected paths; links refused;
    Recycle Bin pre-check) → Preview + plan hash → "yes"
  → TaskService.execute: lock → re-plan → digest compare (any difference → fresh preview)
  → Executor per operation: precondition (incl. protected re-check) → journal state → step → journal result
  → report from the journal → targeted rescan → /undo offered
```

---

## 7. Safety-critical paths

| Path | Guard | Where |
|---|---|---|
| Any change to user files | Preview, explicit `yes`, re-plan and compare at approval, per-operation preconditions | `tasks/service.py`, `planning.py`, `executor.py` |
| Crash during a task | Journal state committed (FULL sync) before each step; compare-and-set; unique approval token; recovery before the first request | `tasks/journal.py`, `recovery.py` |
| Overwriting | Never: no-replace rename and publish; collisions block the task | `filesystem/operations.py`, `tasks/planning.py` |
| Deleting | Recycle Bin only, on NTFS fixed drives; capacity margin max(5 %, 50 MB); progress sink aborts non-recyclable items; count-and-size post-check; the bin is never emptied | `filesystem/recycle_bin.py` (D-071, D-087, D-106) |
| Copies and cross-drive moves | Exclusive temporary copy, fsync, SHA-256 verify, source re-check, then recycle the original | `tasks/executor.py` |
| Protected locations | System, program, application data and Syami's own folders refused at planning and re-checked per operation (real paths, so links can't redirect) | `tasks/planning.py`, `executor.py` |
| Stale results | Acting on an item re-reads its path and identity; moved or replaced files are refused | `session/coordinator.py`, `references.py` |
| Language model output | Schema-constrained, validated, rebuilt as an ordinary request; never executed; no file contents in its context | `interpreter/interpreter.py` |
| Opening files | Risky types ask; blocked types never launch; identity verified | `open_policy.py` |
| Untrusted file parsing | Child process, time limit, size and decompression limits | `documents/isolation.py`, `limits.py` |
| Output to the terminal | Control and bidi characters sanitised | `interface/console.py` |
| Settings | Unreadable `settings.json` never overwritten | `runtime/settings_file.py` |
| Free space (Group 0) | Every write that grows Syami's storage checks the reserve first (default 10 GB); below it, indexing pauses with a visible reason and nothing new becomes live; writes never compact | `runtime/disk_space.py`, `vector/lancedb_store.py`, `documents/worker.py`, `documents/upkeep.py` |

---

## 8. Cross-cutting rules (where they are defined)

| Concern | Defined in |
|---|---|
| Privacy, local-only operation, logging | PRINCIPLES 7; CODING_RULES §4.1; D-023; invariant 11 |
| Safe failure, confirmed deletion only | PRINCIPLES 8; D-020; IMPLEMENTATION_PLAN §4 |
| Recycle Bin safety | D-071, D-087, D-106; ASSISTANT_TASKS_MODELS §10.4 |
| Undo retention and recoverability | D-085; ASSISTANT_TASKS_MODELS §11.2 |
| Opening files | D-083, D-099; ASSISTANT_TASKS_MODELS §5.5 |
| No generated shell execution | D-088; CODING_RULES §4.6 |
| Clarification only when material | D-009, D-077; QUERY_ARCHITECTURE §13 |
| Degradation is visible | PRINCIPLES 10; QUERY_ARCHITECTURE §19; ASSISTANT_TASKS_MODELS §18 |
| Language model default and boundaries | D-074, D-102, D-109, D-117; ASSISTANT_TASKS_MODELS §2–§5, §13 |
| Preferences, learning, personality | D-110 to D-114 |
| Dependencies and licences | CODING_RULES §7; D-034; D-041; D-072 |
