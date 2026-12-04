# Syami Architecture

| | |
|---|---|
| Status | Overview of the system and map of the documents. Version 1.2, 2026-12-04 (the owner's M1 review decisions D-078–D-088); version 1.1, 2026-12-03 (D-071–D-077). Descriptive: the rules it summarises are defined in the documents it links to, which win on any difference. |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |

---

## 1. Documents

| Document | Role | Binding |
|---|---|---|
| [PRINCIPLES.md](PRINCIPLES.md) | The principles every decision follows | Yes, highest |
| [PRODUCT.md](PRODUCT.md) | Vision, experience, capability scope | Scope is decided in results.md (D-059) |
| [ARCHITECTURE.md](ARCHITECTURE.md) | This overview | No (descriptive) |
| [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md) | Contract: query interpretation, retrieval, ranking, results | Yes |
| [ASSISTANT_TASKS_MODELS.md](ASSISTANT_TASKS_MODELS.md) | Contract: assistant, routing, LLM, session state, file tasks, models, resources, visual search, OCR, interface | Yes |
| [ROADMAP.md](ROADMAP.md) | Milestones M0–M10 of the current cycle | Yes |
| [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) | Stages S0–S7b (complete); the invariants and data-consistency rules | Yes (invariants, §9); stages are history |
| [CODING_RULES.md](CODING_RULES.md) | How work is done | Yes |
| [EVALUATION.md](EVALUATION.md) | What is evaluated and how | Yes |
| [results.md](results.md) | Decisions, provisional values, experiments, results, open questions | Authoritative for decisions |
| [FORMAT_AUDIT.md](FORMAT_AUDIT.md) | Format matrix and limits | Reference for QUERY_ARCHITECTURE §10 |
| [SETUP.md](SETUP.md) | Installation and checks | Reference |
| [spikes/](spikes/) | Spike reports: evidence for open decisions (M1 onward) | No (evidence; decisions are recorded in results.md) |
| [archive/](archive/) | Superseded research and historical records | No |

Each rule lives in one place. Other documents link to it instead of restating it (D-070).

---

## 2. Layers

```mermaid
flowchart TD
    UI["interface: REPL, rendering, --json (planned, M2)"] --> AS["application: assistant (router, LLM interpreter, session) (planned, M2/M5)"]
    UI --> SE["application: search (planner, execution, ranking, labels) (built)"]
    AS --> SE
    AS --> TK["application: tasks (selection, validation, preview, executor, journal, undo) (planned, M4)"]
    AS --> MM["application: models (catalog, consent, lifecycle) (planned, M2)"]
    SE --> DM["domain: pure types and logic"]
    TK --> DM
    IX["application: indexing, processing, reconciliation, rebuild (built)"] --> DM
    SE --> INF["infrastructure: SQLite, LanceDB, filesystem, extraction, embedding, (planned) file operations, LLM runtime adapter, vision, OCR"]
    INF -.-> LS["llama-server child process (planned, M5; D-072): loopback, API key, Job Object"]
    TK --> INF
    IX --> INF
    MM --> INF
```

- **Domain** is pure: no I/O. Planning, ranking, labelling and task-operation generation are pure functions.
- **Application** orchestrates.
- **Infrastructure** performs I/O.
- The **interface** renders and collects input; it holds no search or task logic.

---

## 3. Components

| Component | Location | State |
|---|---|---|
| Scanner, move/copy resolution, safe deletion | `application/indexing.py`, `infrastructure/filesystem/` | Built; links and junctions never followed, cloud-only files never read, batched with checkpoints (D-094) |
| Extraction (isolated child process), chunking, embedding | `application/documents/`, `infrastructure/documents/`, `infrastructure/embedding/` | Built |
| SQLite store and migrations | `infrastructure/database/` | Built |
| LanceDB store, filters, index registry, rebuild, reconciliation | `infrastructure/vector/`, `application/index_registry.py`, `application/index_rebuild.py`, `application/reconciliation.py` | Built |
| Exclusion policy | `application/exclusion/` | Built: mandatory, default and own (global or per workspace) tiers (D-094) |
| Workspaces (named sets of roots; scanned folders are their minimal cover; active-workspace search scope) | `application/workspaces.py` | Built (D-094) |
| Planner v2 | `application/search/planning/` | Built |
| Search execution, ranking, labels, clarification | `application/search/` | Built |
| Processing scheduler | `application/documents/scheduler.py` | Built; run by the session's background lane (D-090) |
| Interface (REPL with Rich output and a prompt_toolkit input line, D-075; `--json`; the mascot as a presentation component, D-089) | `interface/` | Built: `syami lockin`, `syami search --json`, rendering (D-090); the mascot companion, `interface/mascot/` (D-093) |
| Session coordinator (lifecycle, background lane, LLM load and idle unload, shutdown; D-084) | `application/session/` | Built: lifecycle, turns, lane, events (D-090); LLM residency (D-095) |
| LLM runtime (`llama-server` in a Job Object, loopback and key, device choice, on-demand load, idle unload, memory policy) | `infrastructure/llm/`, `application/llm/` | Built (D-095) |
| Interpreter (free-form turns → schema-constrained output → deterministic validation → requests) | `application/interpreter/` (versioned prompts in `prompts/`) | Built (D-096); the LLM gate is pending |
| Router and interpreter (search, refinement, chat, help, status: M2; tasks: M5), result handles and actions (M3) | `application/session/`, `application/assistant/` | Planned, M2, M3, M5 |
| Folder, exclusion and status services | `application/folders.py`, `application/status.py`, `application/exclusion/` | Built (D-090) |
| Model manager (catalog, consent, `certifi`-verified downloads, D-076) | `application/models/`, `infrastructure/models/` | Planned, M2 |
| Task engine and journal (Recycle Bin policy and journal states, D-071) | `domain/tasks.py`, `application/tasks/`, `infrastructure/filesystem/operations.py` | Planned, M4, M6 |
| LLM runtime adapter (`llama-server` lifecycle, D-072; model `qwen3.5:4b`, D-073) | `infrastructure/llm/` | Planned, M2 (D-089) |
| Image lane and visual index | `application/images/`, `infrastructure/vision/` | Planned, M7 |
| OCR | `infrastructure/ocr/` | Planned, M8 |

Module names in "planned" rows are proposals; the boundaries are binding (IMPLEMENTATION_PLAN §3).

---

## 4. Stores and authority

| Store | Holds | Authority |
|---|---|---|
| SQLite (`%LOCALAPPDATA%\Syami`) | File identity, metadata, lifecycle and content state, scopes, exclusions, index registry, task journal (planned, D-071): user-visible history kept 30 days and clearable; internal recovery records kept only until recovery is resolved (D-085; ASSISTANT_TASKS_MODELS §11.4) | Authoritative (D-016) |
| LanceDB | Text chunks, filename rows and their vectors; image vectors (planned). Text and image vectors are separate spaces, each with its own specification: model id, dimensions, normalisation (D-088) | Derived; rebuildable from SQLite and the files |
| Model store (`%LOCALAPPDATA%\Syami\models`, planned) | Downloaded model files, the pinned `llama-server` build, and their manifest | Verified against the shipped catalog (SHA-256) |
| Session memory | Conversation state, result handles, pending plans | Discarded at session end |

---

## 5. Process model

- **One Syami process per session**, started by the user. A session coordinator owns its lifecycle: start-up and recovery, the background lane, the LLM runtime, and shutdown (D-084). No Windows service and no resident daemon (D-021).
- **Extraction** runs in a long-lived child process with per-file time limits (D-051).
- **The LLM runtime** is `llama-server`, a session-scoped child process: started and stopped by Syami, killed with it (Job Object), loopback-only with a per-session key (D-072; the one exception in CODING_RULES §7). Without it, search and structured tasks work unchanged. On 8 GB machines it is off by default (D-074).
- **Background work** (indexing, image encoding, OCR) runs inside the session at lower priority than interactive turns. It can be paused and stopped, does not overlap unsafely with file-task execution, and on machines with 8 GB RAM or less does not run alongside loading the LLM (ASSISTANT_TASKS_MODELS §14; D-084).
- **No generated commands.** Syami never executes generated PowerShell or shell commands. File operations and opening files go through its own code and Windows APIs (D-088).
- **Network** is used only by explicit, consented model and runtime downloads, verified against `certifi` (D-076) and pinned SHA-256 values (invariant 11).

---

## 6. Main flows

### 6.1 Indexing (built)

Scan selected folders → SQLite rows for every file (D-018) → content-indexed types hashed and queued → isolated extraction → chunking → embedding (with reuse, D-053) → LanceDB, new rows before old are retired (D-052) → reconciliation repairs differences. Details: IMPLEMENTATION_PLAN §9, results.md D-039 to D-054.

### 6.2 Search (built)

Query → planner v2 (spans, two-axis classification, QueryPlan) → clarification if material → retrieval (identity, four topical channels, prefilters, lanes) → verification → ranking → groups → hydration from SQLite → labels. Details: QUERY_ARCHITECTURE §3.

### 6.3 An assistant turn (planned)

```mermaid
flowchart LR
    T["User turn"] --> R{"Router"}
    R -- "command, answer, approval, reference, plain search" --> F["Deterministic fast path"]
    R -- "free-form request" --> L["Local LLM (if installed)"]
    R -- "structured syntax" --> S["Parser"]
    F --> Q["Structured request"]
    L --> Q
    S --> Q
    Q --> V{"Validate"}
    V -- "search" --> SE["Planner + search (6.2)"]
    V -- "task" --> TK["Task pipeline (6.4)"]
    V -- "invalid" --> E["Explain; nothing runs"]
    SE --> H["Result handle R#"]
```

Details: ASSISTANT_TASKS_MODELS §2–§5.

### 6.4 A file task (planned)

Structured task → selection resolution (complete or explicit) → operation generation (four primitives) → validation (conflicts, names, protected paths) → deterministic preview → explicit approval → per-operation precondition recheck, journal, execute → report from the journal → targeted rescan → undo offer. Details: ASSISTANT_TASKS_MODELS §6–§11.

### 6.5 Model lifecycle (planned)

Catalog entry → consent screen (size, disk, RAM, licence, source) → download → SHA-256 verification → store → load on demand → unload when idle (timeout to be measured, D-084) or under memory pressure → disable or remove. Details: ASSISTANT_TASKS_MODELS §13.

---

## 7. Cross-cutting rules (where they are defined)

| Concern | Defined in |
|---|---|
| Privacy, local-only operation, logging | PRINCIPLES 7; CODING_RULES §4.1; invariant 11 |
| Safe failure, confirmed deletion only | PRINCIPLES 8; D-020; IMPLEMENTATION_PLAN §4 |
| Recycle Bin safety (stop and ask; refuse when older bin items could be purged; never a silent permanent deletion) | D-071, D-087; ASSISTANT_TASKS_MODELS §10.4, T10 |
| Undo retention and recoverability (30 days; four states) | D-085; ASSISTANT_TASKS_MODELS §11.2 |
| Opening files from results (normal, risky, blocked) | D-083; ASSISTANT_TASKS_MODELS §5.5 |
| No generated PowerShell or shell execution | D-088; CODING_RULES §4.6 |
| Clarification only when material | D-009, D-077; QUERY_ARCHITECTURE §13; ASSISTANT_TASKS_MODELS §4.1 |
| Degradation is visible | PRINCIPLES 10; QUERY_ARCHITECTURE §19; ASSISTANT_TASKS_MODELS §18 |
| File-operation safety | ASSISTANT_TASKS_MODELS §6–§11, §19 |
| Dependencies and licences | CODING_RULES §7; D-034; D-041; D-075, D-076; D-072 (runtime executable) |
| Resource priority | ASSISTANT_TASKS_MODELS §14 |
