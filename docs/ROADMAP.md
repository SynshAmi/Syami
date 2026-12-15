# Syami Roadmap

| | |
|---|---|
| Status | **Binding** delivery plan for the current development cycle (D-059). Version 1.4, 2026-12-07: §1 rewritten as the current status (M0–M8 built; M9 and M10 partly done). Version 1.3, 2026-12-04: M2 re-scoped as the production conversational assistant (D-089); M1 closed (commit `074005f`). Version 1.2: D-078–D-088 reflected in M1–M8. Version 1.1, 2026-12-03: D-071–D-077. Replaces IMPLEMENTATION_PLAN.md stages S8–S10. |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |
| What is built | [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md) (search) and [ASSISTANT_TASKS_MODELS.md](ASSISTANT_TASKS_MODELS.md) (assistant, tasks, models, visual search, OCR) |
| How work is done | [CODING_RULES.md](CODING_RULES.md) |
| How it is evaluated | [EVALUATION.md](EVALUATION.md); results and decisions in [results.md](results.md) |
| Earlier stages | [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md): S0–S7b (the retrieval engine), its invariants and data-consistency rules, which stay binding |

There are no dates. The order follows dependencies, and each milestone ends when its definition of done is met (D-059). Syami is one complete project: the milestones phase its implementation, and the final product includes every approved capability, visual search and OCR included (D-088). No release labels are used.

---

## 1. Current state (verified 2026-12-07, after commit `656fe28`)

The cycle's capabilities are built. What is left is evidence and release work (M9, M10), not features.

| Milestone | State | Evidence |
|---|---|---|
| M0, M1 | Done | results.md up to D-087; spike reports in `docs/spikes/` |
| M2 foundation and conversational assistant | **Built** (D-090 to D-097). The LLM gate ran with a provisional FAIL on one metric (search read as a task: 1/30, threshold 2 %), D-102 kept it off by default; the code never applied that and the owner kept the code's rule: **on above 8 GB of RAM, off at 8 GB or less** (D-117) | `syami lockin`, `syami search --json`, `syami models` |
| M3 search experience and result handles | **Built** (D-098, D-100) | handles, references, complete lists, actions |
| M4 task core | **Built** (D-098); E19 safety suite green; recycling and cross-drive moves enabled on NTFS fixed drives after the E19 margin run (D-106) | journal, recovery, undo, Recycle Bin pre/post-checks |
| M5 language model over tasks | **Built, focused scope** (D-101): move, copy and delete over result references; evaluated on a 30-item set instead of the full E18 dataset | `eval/m5/` |
| M6 organising | **Built** (D-103) | sort, batch rename, gather, duplicates, clean-up |
| Stability checkpoint | Not formally confirmed by the owner; its checks are covered by the suite and the 2026-12-07 walkthrough | see below |
| M7 visual search | **Built** (D-104); E20 dropped by owner direction | CLIP ViT-B/32 (LAION-2B) |
| M8 OCR | **Built** (D-105); E21 dropped by owner direction | Windows.Media.Ocr |
| M9 evaluation and hardening | **Acceptance met (D-125, 2026-12-15), awaiting the owner's review.** Every planned evaluation has a results entry: E16 and E2 test splits scored once (nDCG@10 0.685; 0 harmful constraints); E5 decided P-001; E11 run (its rule outcome waits for the owner); real-root reliability on Documents (D-124); no-network workflow and log privacy pass (one log fix). Blocked on the owner: E1 and E3 (handwritten queries), E12 (file choices), E22 16/8 GB and GPU (method and download approvals). Inconclusive or deferred with reasons: E4, E9 necessity, E10, E13 memory budget, E14, E18 held-out test. Summary: EVALUATION §5 | results.md D-124, D-125 |
| M10 showcase and setup | **Owner's clean-install test done (D-129, 2026-12-15): install, search and indexing worked without the language model; its feedback was implemented in D-129 (typed start confirmation, progress line with per-kind estimates, one-step model installs from setup and /models, follow-up questions, workspace places, result labels); a real model download is still to be tested.** **D-131 (2026-12-16): OCR added to clean installs (the lock lacked its packages), calibrated search evidence, workspace-wide tasks, folders read from disk, and the language-model ablation; three owner decisions are open there. The release ZIP predates it.** Before that, ready for the owner's part (D-128). Done: the demo (DEMO.md; `tools\demo.py check` rehearses all 22 typed steps: pass); the documentation reviewed from a first-time user's view (README, SETUP, USER_GUIDE, GUIDE_SHARING); the clean-install test automated (`tools\clean_install_check.ps1`, rehearsed: no failure); the outside-user test prepared (OUTSIDE_USER_TEST.md); the owner's D-127 decisions applied (operators in quotes are text, planner 2.2). Earlier: README, SETUP, USER_GUIDE, TECHNICAL_OVERVIEW and ARCHITECTURE from the code (D-117); `setup.cmd`, the `syami` command and the release ZIP (D-120); a release-install rehearsal (D-126). **Needs the owner:** the clean-account run, the demo recording, two outside testers, the old `data/` folder (D-022), release acceptance | results.md D-126 to D-128 |

Tests: 2,062 passed, 6 skipped (2026-12-15, the full suite after the D-121 follow-up; opt-in: Developer Mode symlinks, live-LLM tests, the real Recycle Bin round trip, a second volume); D-124, D-125 and D-127 added tests, run with their targeted tests (D-127: unit and search-path integration tests, 1,208 passed, 1 skipped), not the full suite. pyrefly: 208 errors (206 at D-122 and D-123, plus the two sibling-module imports of D-124's `eval/indexing/real_folder_run.py`) against the 55 recorded at D-118; the difference is outstanding technical debt, not yet investigated (D-122).

## 2. Milestones

```mermaid
flowchart TD
    M0["M0 Docs and decisions"] --> M1["M1 Technical spikes"]
    M1 --> M2["M2 Foundation + retrieval baseline"]
    M2 --> M3["M3 Search experience + result handles"]
    M2 --> M4["M4 Task core, journal, undo"]
    M3 --> M5["M5 Local LLM + conversation"]
    M4 --> M5
    M4 --> M6["M6 Organising breadth"]
    M3 --> M6
    M5 --> CP{{"Stability checkpoint"}}
    M6 --> CP
    CP --> M7["M7 Visual search"]
    M7 --> M8["M8 OCR"]
    M2 -.-> M8
    M8 --> M9["M9 Evaluation and hardening"]
    M9 --> M10["M10 Showcase and setup"]
```

**Sequencing notes (changes from the outline agreed in planning, with reasons):**
- **M3 and M4 can proceed in parallel** after M2: they touch different modules (search rendering and handles vs the task engine). M6 needs M3's result handles and M4's engine.
- **The retrieval baseline is the first task of M2**, before any change to search code, so later changes can be compared with it.
- **M8 depends on M2's model manager and background lane, not on M7's model.** OCR stays after M7 only to share the image-decoding work built there; if M7's spike stalls, M8 can go first (D-066: OCR does not depend on visual search).
- **The M7 and M8 spikes may run early** (during M4–M6) when there is spare capacity; their implementation waits for the checkpoint.
- **Owner reviews already open** (D-055, D-058 working decisions; E12 choices) are scheduled: D-055/D-058 at the M3 review (M3 touches the planner vocabulary), E12 choices before M9.

Every milestone ends with its acceptance checks, a report (CODING_RULES §9), the owner's review, and a local milestone commit on `master` (D-026).

---

### M0 Documentation and decision consolidation

| | |
|---|---|
| **Objective** | One coherent, internally consistent set of documents and decisions for the new cycle |
| **Scope** | README; PRODUCT; ARCHITECTURE; ASSISTANT_TASKS_MODELS; ROADMAP; EVALUATION; amendments to PRINCIPLES, CODING_RULES, QUERY_ARCHITECTURE, IMPLEMENTATION_PLAN, SETUP, FORMAT_AUDIT; decision records D-059–D-070; archive of superseded research; repository hygiene |
| **Dependencies** | — |
| **Deliverables** | The documents above; results.md entries; open questions O-020–O-032; `.gitignore` entries for the owner's raw files |
| **Modules/files** | `README.md`, `docs/*`, `.gitignore` |
| **Tests and acceptance** | No code changes; the full test suite is unaffected. The owner reviews and approves the diff. |
| **Risks / unresolved** | Every working default marked in ASSISTANT_TASKS_MODELS needs the owner's review; open items O-020–O-032 |
| **Definition of done** | Owner approval of the documents and decisions; the M0 commit |

---

### M1 Technical spikes

| | |
|---|---|
| **Objective** | Settle with evidence the choices that would be expensive to reverse: the LLM runtime and model, the Windows file-operation mechanisms, the terminal stack, and the resource envelope |
| **Scope** | Four time-boxed spikes (D-047). Spike code lives in `spikes/` (reports in `docs/spikes/`); nothing enters `src/syami`. |
| **Dependencies** | M0. Downloads (runtimes, models) and new packages need approval first (CODING_RULES §6, §7). |
| **Deliverables** | (1) **E17 LLM runtime and model:** llama-cpp-python in-process vs `llama-server` child process vs ONNX Runtime GenAI (if viable) vs Ollama (baseline); 2–4 candidate models with verified licences; measured install steps on a clean Windows account, cold and warm latency, schema-valid output under constrained decoding, intent accuracy on a small dev set (~60 requests), RAM/VRAM, crash isolation, clean shutdown, antivirus and firewall behaviour. (2) **E19 platform proof for file operations:** no-replace rename and move, same- and cross-volume; recycle with "refuse if it would delete permanently"; programmatic restore from the Recycle Bin; case-only rename; long paths; locked, read-only and OneDrive placeholder files; fingerprints via file id. (3) **Terminal:** Rich and prompt_toolkit in Windows Terminal and the legacy console: colour, Unicode, Ctrl+C during long work, progress redraw, history. (4) **E22 resource envelope:** peak RAM with MiniLM + the candidate LLM, cold start (the ~12 s torch import), and how the 8 GB and 16 GB profiles will be measured. |
| **Modules/files** | `spikes/` (spike scripts and raw results), `docs/spikes/` (reports); results.md entries E17, E19 (platform part), E22 (baseline part) |
| **Tests and acceptance** | Each spike has a results.md entry with alternatives, setup, measurements, limitations and a recommendation. Acceptance thresholds for the decision are fixed before the spike runs (O-028). |
| **Risks / unresolved** | No runtime may meet both Windows packaging and isolation; the Recycle Bin "never delete permanently" guarantee may need a specific shell API; restore may be unreliable (then undo of recycle is reported, not automatic, ASSISTANT_TASKS_MODELS §11.2) |
| **Definition of done** | The owner decides O-020 (runtime, CODING_RULES §7 exception if needed), O-021 (model and tiers), O-022 (minimum hardware), O-023 (interface dependencies), O-024 (file-operation mechanism) |

**Status (2026-12-04): closed.** The owner's decisions are recorded (D-071–D-077 on 2026-12-03, D-078–D-088 after the owner's review on 2026-12-04), and M0+M1 were committed as `074005f` (D-089). Findings: [docs/spikes/M1_TECHNICAL_FINDINGS.md](spikes/M1_TECHNICAL_FINDINGS.md) (decision table §12, the owner's CLI check §15).

| Part | State |
|---|---|
| E19 platform proof and journal | Done: one NTFS volume (round 1) and across volumes on a disposable VHDX (round 2). **Decided: D-071** (mechanism, Recycle Bin safety policy, journal). Still untested, now M4 work: removable, network and OneDrive paths, a disabled bin, power loss, separate physical disks. |
| E17 LLM runtime and model | `llama-server` and Ollama measured with `qwen3.5:4b`, `qwen3.5:0.8b` and (round 3) `qwen3.5:2b`. **Decided: D-072** (runtime), **D-073** (`qwen3.5:4b` default; 0.8b rejected), **D-078** (2b rejected: it failed to recognise delete, rename, duplicate, organise and cleanup requests; no lower-resource tier). Open: the ~60-request set, a clean-account install, antivirus and firewall checks by a person. |
| Terminal | The owner's interactive check passed in Windows Terminal with partial findings (findings §15). **Decided: D-075** (Rich, prompt_toolkit) and **D-077** (product requirements). Round 3: the emoji loss is located in prompt_toolkit's Windows input reader (findings §16); the correction is documented, not implemented. The legacy console is unverified. |
| E22 resource envelope | The 24 GB profile and the footprints are measured; 8 and 16 GB are estimated only. **Decided: D-074** (8 GB policy). |
| Model management and downloads | **Decided: D-076** (`certifi` trust); runtime binaries pinned and verified (D-072) |
| Decided after the owner's review (2026-12-04) | D-078 (O-021), D-079 (O-025 direction), D-080 (O-026 policy), D-081 (O-027 policy), D-082 (O-028 initial targets), D-083 (O-029), D-084 (O-030), D-085 (O-031), D-086 (O-032), D-087 (O-033), D-088 (project scope and architecture direction) |
| Still open | O-025 (two details, before M4); O-026 and O-027 (model, engine and renderer, from E20 and E21); O-028 (the thresholds still proposed in EVALUATION §3.3). Parameters to measure: the Recycle Bin safety margin (E19, M4) and the LLM idle-unload timeout (E22). |

**Closure checklist** (M1 closes when every item is ticked and the owner has reviewed the M0 and M1 diff):

| # | Item | State |
|---|---|---|
| 1 | Approved decisions recorded (D-071–D-077; D-078–D-088 after the owner's review) and reflected in the binding documents | Done, awaiting the owner's review |
| 2 | Unresolved decisions listed accurately (O-025–O-028 remainders) | Done (2026-12-04) |
| 3 | CLI test results and the resulting product requirements documented | Done (findings §15; D-077) |
| 4 | Recycle Bin safety policy, llama-server architecture, model policy, certificate policy documented | Done (D-071–D-076; ASSISTANT_TASKS_MODELS §10–§14) |
| 5 | O-028 thresholds proposed; approval before M2/M4/M5 rely on them | Initial targets **approved (D-082)**; the remaining proposals are needed before M3 (E16 rule) and M5 |
| 6 | O-033 (the eviction choice) answered, or explicitly deferred to M4 | **Decided (D-087):** refuse; the margin is validated in M4 |
| 7 | The owner reviews and approves the M0 + M1 documents; the M0/M1 commit (D-026) | **Done:** approved; committed `074005f` (2026-12-04) |
| 8 | Optional: the legacy-console check (findings §15.4); the `qwen3.5:2b` benchmark | 2b benchmarked and rejected (D-078); the legacy-console check is still optional and does not block M2 |
| 9 | The VERITAS reference copy (O-032) | **Removed (D-086)** |

---

### M2 Shared foundation and the conversational assistant

| | |
|---|---|
| **Objective** | The production conversational assistant (D-089): `syami lockin` starts a conversational session with search, natural-language interpretation by the local LLM, refinement, chat, help and status, folder and exclusion management, background indexing inside the session, the model manager and the Syami mascot; plus the recorded retrieval baseline |
| **Scope** | (1) **E16 retrieval baseline first:** dev-split nDCG@10, MRR@10, Recall@10/50 of the full S6 pipeline, before any search change. (2) **Session core:** composition root, turn loop, deterministic router (commands, answers, plain searches), the structured request (§4 of the contract), minimal session-scoped result references for refinement (the full handle system stays in M3). (3) **Services:** add, list and remove folders; add and remove user exclusions (the default-rule switch exists); status (scopes, counts by content state, queue, failures, models); scan now. (4) **Session coordinator and background lane** (D-084): the coordinator owns start-up, recovery, the background lane and shutdown; start the processing scheduler inside the session, pausable and stoppable; yields to interactive turns; one heavy job at a time; clean shutdown, cancellation and task-state reporting defined (ASSISTANT_TASKS_MODELS §14). (5) **Model manager:** catalog, consent screen with size and an honest time estimate, resumable download verified with `certifi` TLS (D-076) and SHA-256, storage under `%LOCALAPPDATA%\Syami\models`, enable/disable/remove; migrate MiniLM into it (pinned by hash, which closes a PRINCIPLES 12 gap); keep offline loading (D-057). (6) **REPL shell** (Rich output, prompt_toolkit input line; D-075) with search rendering (groups, labels, clarification, broader-search offer) that meets the D-077 rendering requirements (width-adaptive tables without clipping, details view, escaping, graceful glyph fallback, UTF-8 when redirected, Ctrl+C during progress), and one-shot `search --json`; non-blocking start-up with the greeting "Syami locked in." (7) Declare and pin `rich`, `prompt_toolkit`, `wcwidth` and `certifi` (D-038). (8) **Mascot** (D-089): hand-authored sprites in a replaceable format, a compact companion visible by default in supported terminals, expressions driven by real activity events, `/sleep`, `/wake`, a persistent setting, fallbacks. (9) **LLM runtime** (D-072, moved from M5): `llama-server` lifecycle, Job Object, loopback and key, device choice, warm-up, crash and restart, idle unload (timeout measured), the 8 GB policy (D-074); the model by verified local import first, downloads after the Q3 provenance check (D-089). (10) **Interpreter and hybrid routing:** conditional schema, versioned prompts and persona, validation of every output, visible refinement, chat, help and questions about Syami from a deterministic capability registry, out-of-scope replies, file-operation requests recognised and answered honestly (no execution), language matched to the user (D-089); the LLM default gate on the M2 dev set (D-089, EVALUATION §3.4). |
| **Dependencies** | M1 closed (checklist above). Uses D-075 (Rich, prompt_toolkit), D-074 (resource defaults), D-076 (`certifi`). |
| **Deliverables** | `syami` entry point (`syami lockin`, `syami search --json`); session coordinator and REPL; services; model manager; mascot; LLM adapter and interpreter; E16 result; the M2 LLM gate result; SETUP.md updated |
| **Modules/files** | new `src/syami/interface/` (REPL, rendering, `--json`), `application/session/`, `application/folders.py`, `application/status.py`, `application/models/` (manager, catalog), `infrastructure/models/` (download, verification, store); changes to `infrastructure/embedding/` (model path), `application/documents/scheduler.py` (session-run lane), `pyproject.toml` (`[project.scripts]`) |
| **Tests and acceptance** | End to end: add a fixture folder, index, search, answer a clarification, opt into broader search, remove the folder (rows and vectors removed, D-039). JSON schema of every search response state. Rendering: result tables at 40, 60 and 100 columns never exceed the width, and paths in previews are never cut; non-Latin names survive redirected output. Model manager: consent required, hash mismatch rejected, offline load with every socket blocked, missing model degrades search (D-057). Background lane yields during a turn (test with an instrumented job). E16 recorded. All existing tests pass. |
| **Risks / unresolved** | Moving the embedding model's storage must not trigger a separate-index rebuild (the model id is unchanged; verify the registry spec); scheduler shutdown latency (it stops only between cycles today) |
| **Definition of done** | A new user can install with `uv`, install the embedding model through the consent flow, add a folder, index it and find files using only documented commands, and, with the LLM installed, search, refine and chat in natural language; E16 and the M2 LLM gate recorded |
| **Status (2026-12-04; built, see §1)** | **In progress.** Done (D-090): (1) E16 dev baseline; (2) session core, router and minimal references; (3) folder, exclusion, status and scan services; (4) session coordinator and background lane; (6) the REPL with D-077 rendering and `syami search --json`; (7) dependencies pinned. Done (D-091): (5) model manager with local import and SHA-256 verification; MiniLM loads from Syami's verified copy. Downloads: not in M2; local import only for now (D-092). Done (D-093): (8) the mascot companion, functionally verified; its presentation is being redesigned (D-094). **Added (D-094, owner decisions 2026-12-04):** (11) onboarding, named workspaces with an active-workspace search scope, exclusion tiers, and safe recursive traversal; (12) the mascot redesign. **Order (approved):** A safe traversal and exclusion tiers → B workspaces (data model, scope, service) → C onboarding and commands (**A–C done, D-094**) → (9) LLM runtime (**done, D-095**) → (10) interpreter (**pipeline built, D-096; the LLM gate still to run**); mascot redesign done (D-097) → (10) interpreter and the LLM gate → hardening. D, the mascot redesign, is independent and done after C or alongside; it blocks nothing. |

---

### M3 Search experience and result handles

| | |
|---|---|
| **Objective** | Search results become session objects the user can refer to; metadata discovery covers images and age |
| **Scope** | Building on M2's minimal session references (D-089): result handles R1, R2… with `complete` and `ranked` kinds, stable item references resolving to document ids, derived handles (exclude item, filter); uncapped complete resolution for metadata selections (separate from the 100-result display cap); result actions per D-077: open with the default application under D-083 (normal, risky with warning and confirmation, blocked; the exact risky and blocked lists fixed here for the owner's review; no generated shell command launches a file), show in File Explorer with the file selected, and details, all through document ids; image vocabulary in the planner (images, photos, pictures, screenshots → image type family) and "not modified since" age phrasing, with an E2 dev re-run and the failure bank; D-055 and D-058 working-decision reviews |
| **Dependencies** | M2 |
| **Deliverables** | Handles in the session; reference resolution; vocabulary change with its results.md entry; E2 re-run |
| **Modules/files** | `application/session/` (handles), `application/search/execution.py` (complete resolution path), `application/search/planning/vocabulary.py`, `domain/document.py` (image family), `interface/` |
| **Tests and acceptance** | Handle and reference unit tests (out-of-range, moved and vanished files, derived handles); complete resolution equals an independent SQL reference on fixture data; E2 dev: 0 harmful hard constraints on the failure bank, no regression on the gated dev metrics; E16 re-run shows no significant dev regression (paired CI includes 0 or is positive) |
| **Risks / unresolved** | Image words may collide with topical uses ("image processing notes"): handled by the D-009 amendment's labelled topic-word default; measured in the E2 re-run |
| **Definition of done** | Follow-ups such as "open 2", "exclude 3" and "all PDFs in R1" work through the fast path; the planner change is recorded and gated |
| **Status (2026-12-05)** | **Built (D-098), awaiting the owner's review.** Ranked and complete handles (`/list`, uncapped after a rescan), derived handles (exclude, filter) with provenance, references by number, range, ordinal, handle and earlier set (ambiguity asked, stale handles reported), details / open / Show in Explorer through document ids, image vocabulary and "not modified since" (E2 re-run unchanged), workspace-aware discovery. D-099 decided. **2026-12-05 (D-100):** "show me all images in Downloads" (all/every + file details only) makes a complete list, so "move them to …" works. **Open:** the E16 re-run; D-055/D-058 working-decision review (listed in D-098). |

---

### M4 Task core

| | |
|---|---|
| **Objective** | Safe, previewed, journaled, undoable file operations through structured syntax |
| **Scope** | The four operations; tasks: create folder(s), copy, move, rename one item, recycle; selection resolution (§8 of the contract); validation (§9); deterministic preview and approval; execution with fingerprints and preconditions; cross-volume copy → verify → publish → journal `recycle_started` → re-check source → recycle (D-071); the Recycle Bin policy of §10.4: drive-type, disabled-bin and capacity pre-checks, stop-explain-alternatives-approval, refusal when older bin items could be purged (D-087; the safety margin validated by an E19 experiment before recycling ships), post-check (T10); journal tables and states (§11.1); 30-day undo retention, clear-history and the four undo states (D-085); validated `$R` restore for undo; start-up recovery; targeted rescan; structured task syntax (exact form fixed here) |
| **Dependencies** | M2; D-071, D-079, D-085 (retention), D-087 (overflow refusal), all decided; O-025's two details answered before their parts are built. M3 for acting on result handles (can be wired at the end of M4 or in M6). |
| **Deliverables** | Task engine; journal migration; undo; recovery; safety suite (E19) |
| **Modules/files** | new `src/syami/domain/tasks.py` (pure task and operation types, generators), `application/tasks/` (resolution, validation, preview, executor, journal, undo, recovery), `infrastructure/filesystem/operations.py` (Windows file operations, Recycle Bin), `infrastructure/database/migrations.py` (journal tables), `interface/` (preview and confirmation rendering) |
| **Tests and acceptance** | Contract tests T1–T9; E19 fault injection on temporary trees (locked, read-only, changed, vanished, permission denied, destination appeared, disk full, long paths, cross-volume, cancellation, kill at each journal step); undo round trips restore the original tree when preconditions hold and report precisely when not; selection exact match against an SQL reference. **All E19 safety scenarios pass (pass/fail; no threshold).** Tests use temporary roots only (CODING_RULES §4.5); cross-volume tests need a second volume (a VHDX created with `spikes/m1/xdrive/vhd_setup.ps1` after the owner's approval, or a USB drive; skipped with a visible reason when absent). The suite includes M1's untested cases: removable media, a disabled bin, and a power-loss test on a VM where available. |
| **Risks / unresolved** | Recycle Bin behaviour on untested drive types (refused until tested); the undocumented `$R`/`$I` layout (restore fails safe); antivirus holding new files briefly (looks like a lock); O-025's open details (a named folder outside the selected folders; existing destination folders); the safety margin's experiment may show no margin is reliable on small drives (then recycling there is refused) |
| **Definition of done** | Every task in scope works end to end in the REPL through structured syntax, with preview, approval, report and undo; E19 core suite green |
| **Status (2026-12-05)** | **Built (D-098), awaiting the owner's review.** Create folder, copy, move (same volume; other volume staged copy → verify → publish → journal → recheck → recycle), rename, recycle; preview, explicit approval with revalidation, journal (migration v9), start-up recovery, undo and finish, history with 30-day retention; structured syntax and plain language through one parser; acting on result handles. E19 core suite green (crash injection at 25 boundaries + a real kill). ~~Recycling and cross-drive moves are off in this build until E19 validates P-013~~ **2026-12-06 (D-106): E19 ran valid and supports P-013; recycling and cross-drive moves are enabled on NTFS fixed drives only** (other file systems and drive types refused; post-check compares item count and size). **2026-12-05 (D-100):** a partly completed undo is reported and journaled as partly undone, never as undone. **Open:** the E19 margin run and the P-013 decision; a real two-volume run (needs an elevated VHDX setup); removable/network/OneDrive and power-loss cases; folder-targeted rescan. |

---

### M5 Local LLM and conversational orchestration

| | |
|---|---|
| **Objective** | Natural language for file tasks and result actions, with the LLM interpreting requests into the structured request and deterministic code keeping authority. The runtime, the interpreter for search, refinement, chat, help and status, and the persona come from M2 (D-089). |
| **Scope** | Extends M2's runtime and interpreter (D-089) to task interpretation over M3's handles and M4's tasks; conditional request schema (ASSISTANT_TASKS_MODELS §4); clarification policy §4.1 (D-077); prompts, schemas, few-shot examples and personality as versioned files; the router; conversation state summary; clarification and follow-up handling; refinement of a visible search (new search text, planner plans it); out-of-scope replies; deterministic rendering of every confirmation and report; load/unload and memory checks; E18 intent evaluation |
| **Dependencies** | M3 (handles), M4 (tasks to interpret into), D-072–D-074 and D-078 (decided; no lower-resource tier), D-082 (initial targets approved); the router-misroute and start-to-ready thresholds approved before tuning (O-028); D-084 (load on demand, idle unload; the timeout measured in E22) |
| **Deliverables** | Assistant layer; prompt package; E18 dataset (dev/test frozen before prompt tuning) and results |
| **Modules/files** | new `application/assistant/` (router, interpreter, state summary, validation of LLM output), `infrastructure/llm/` (runtime adapter), `src/syami/assistant_prompts/` (versioned prompts and examples), `interface/` |
| **Tests and acceptance** | Unit tests with a scripted fake model: every LLM output passes the same validation as structured syntax (T9); ungrounded paths and unknown handles rejected; no execution without approval. E18 on dev during tuning, test scored once: intent accuracy, parameter exact match, schema-valid rate, clarification precision and recall, follow-up reference resolution, harmful-proposal rate, validator catch rate, latency p50/p95 and memory per hardware profile. Thresholds fixed before tuning starts (O-028). |
| **Risks / unresolved** | CPU-only latency on 8 GB machines (the LLM is off by default there); unsigned runtime binaries blocked on managed PCs (degrade to "assistant unavailable"); prompt fragility across model or runtime updates (mitigated by pinning); misrouting between plain search and actions (measured in E18) |
| **Definition of done** | The planned demo conversations (PRODUCT.md §4) work with the default model on the reference machine and on a CPU-only profile; E18 recorded against its thresholds |
| **Status (2026-12-05)** | **Task interpretation over result references built (D-101)**, as a focused scope inside the existing interpreter (no new `application/assistant/` package): the model names references and destination for move, copy and delete; both are checked against the user's words, rebuilt as the canonical command and read by the deterministic parser; preview and yes unchanged. Evaluated on a focused 30-item set (`eval/m5/`, E18 subset) instead of the full E18 dataset (owner direction: focused evaluation). **Not in M5:** rename/create-folder/M6 workflows through the model; the full E18 dataset. |

---

### M6 Organising breadth

| | |
|---|---|
| **Objective** | The common organising workflows people ask for |
| **Scope** | The D-079 workflows: gather; organise and sort by extension, type, date (year, month), size and other available metadata; batch rename (prefix, suffix, literal replacement, numbering, metadata date); folder structures; exact duplicates (size prefilter, SHA-256, hard links, placeholders); old and large files with explicit thresholds; guided cleanup; natural-language batch requests and follow-up refinements. All composed from the four operations through the task engine, reachable by structured syntax and the LLM. A workflow the operations cannot express safely is recorded as a proposed extension, not built. |
| **Dependencies** | M4; M3 (handles); M5 for natural-language access (structured syntax works without it) |
| **Deliverables** | Generators with golden tests; duplicate finder; cleanup guide; E19 extensions |
| **Modules/files** | `domain/tasks.py` (generators), `application/tasks/duplicates.py`, `application/tasks/cleanup.py`, `interface/` |
| **Tests and acceptance** | Golden tests per generator; rename invariants (no collisions, extensions kept unless asked, swaps via temporaries, Windows-invalid names refused); duplicates: equal-content groups exact against a reference, hard links labelled not duplicated, placeholders not hashed without opt-in; E19 suite extended and green |
| **Risks / unresolved** | Hashing large folders is slow: progress, cancellation and the background lane rules apply |
| **Definition of done** | Each workflow works end to end with preview, approval, report and undo |
| **Status (2026-12-06)** | **Built (D-103):** sort, batch rename, gather, duplicates, guided cleanup, all through the task engine (preview, yes, journal, undo). Not built: swaps/chains in batch rename (blocked instead), workflows through the language model. Recycling duplicates (`delete all of R<n>`) works since D-106. |

---

### Stability checkpoint

A complete, demoable assistant: search, conversation, every core file workflow, undo and recovery. Before M7 starts:

- the full test suite and the E19 safety suite are green;
- E16, the E2 re-run and E18 are recorded;
- a recorded run of the demo script (PRODUCT.md §4) works on the reference machine and on a CPU-only profile;
- known limitations are written down;
- the owner confirms the checkpoint.

The checkpoint is a quality gate, not the end of the project: visual search (M7) and OCR (M8) are part of the complete product (D-080, D-081, D-088).

---

### M7 Visual search

| | |
|---|---|
| **Objective** | Find images by description and by similarity, locally |
| **Scope** | Benchmark first (E20, D-080: CLIP-family (OpenAI CLIP, OpenCLIP) and SigLIP 2 variants; retrieval quality on a public labelled set; CPU indexing throughput including decoding; RAM; model size; licence and model-card review). No model is selected without this evidence. Then: image hashing and decoding limits; image vector space registered per model; background image-encoding lane; image-intent routing; a separate, labelled "visual matches" group; "similar to this" from a result or a path; model installed through the model manager |
| **Dependencies** | Stability checkpoint; M2 (model manager, lane); M3 (image vocabulary); D-080; the model selected from E20 (O-026) |
| **Deliverables** | Visual index and search; E20 results |
| **Modules/files** | `application/images/` (lane, encoding), `infrastructure/vision/` (encoder adapter), `infrastructure/vector/` (image table schema), `application/index_registry.py` (more than one vector space), `application/search/` (image-intent path) |
| **Tests and acceptance** | Image vectors valid only for the current content hash; document search results and E16 unchanged (no regression); visual results always labelled and `ranked`; E20: Recall@10, nDCG@10, Precision@10 on the public set, images per second on CPU, peak RAM; thresholds set before implementation (O-028) |
| **Risks / unresolved** | Licence restrictions on some CLIP weights; CPU encoding time for large photo folders |
| **Definition of done** | Visual search works on a real photo folder through the assistant; E20 recorded |
| **Status (2026-12-06)** | **Built (D-104)** with the owner-approved CLIP ViT-B/32 (LAION-2B, MIT); E20 dropped by owner direction (no model comparison); works on a real photo set (Windows wallpapers) through the session. |

---

### M8 OCR

| | |
|---|---|
| **Objective** | Text in screenshots, photos of documents and scanned PDFs becomes searchable |
| **Scope** | Controlled spike first (E21, D-081: OCR engines such as Windows OCR and RapidOCR; scanned-PDF page images from pypdf's embedded images vs a renderer, with pypdfium2 a candidate and PyMuPDF excluded unless its AGPL implications are resolved; accuracy, speed, languages, dependencies, hardware requirements, licensing). No unvalidated dependency enters production. Then: OCR lane feeding the existing chunk pipeline; OCR evidence labels; limits; installation through the model manager |
| **Dependencies** | M2; M7's image decoding (or built here if M8 goes first); D-081; the engine and renderer selected from E21 (O-027) |
| **Deliverables** | OCR pipeline; E21 results |
| **Modules/files** | `infrastructure/ocr/` (engine adapter), `infrastructure/documents/` (image and scanned-PDF units), `application/documents/processing.py` (OCR source), labels in `application/search/labels.py` |
| **Tests and acceptance** | OCR text flows through the same lifecycle (D-050 reprocessing, D-054 limits, reconciliation); labels mark OCR evidence; E21: character error rate, word recall, extraction success and failure handling on public screenshots and scans, and end-to-end retrieval of screenshots by their text; thresholds set before implementation (O-028) |
| **Risks / unresolved** | Windows OCR language packs vary by machine; a renderer dependency may be needed for scanned PDFs |
| **Definition of done** | A screenshot and a scanned PDF are found by words they contain; E21 recorded |
| **Status (2026-12-06)** | **Built (D-105)** with Windows.Media.Ocr (owner-approved bindings, MIT): a screenshot and a scanned PDF are found by their words through the session; E21 dropped by owner direction. |

---

### M9 Evaluation and hardening

| | |
|---|---|
| **Objective** | Final, reproducible evidence for every capability, and reliability on real folders |
| **Scope** | Score the frozen retrieval test split once (E16 test); the remaining pre-registered retrieval experiments where still useful (E1, E3–E5, E9–E11, E14; each confirmed or explicitly dropped with a reason); real-file E12 (owner chooses files, choices settled first); E18 test; E20 and E21 finals; E13 performance and E22 hardware profiles; real-root reliability on owner-confirmed folders (D-043, D-044); no-network test of the whole workflow; log-privacy check |
| **Dependencies** | M7, M8 (or the checkpoint, for the parts that do not involve them) |
| **Deliverables** | Updated results.md entries; an evaluation summary in EVALUATION.md |
| **Modules/files** | `eval/` runners and datasets |
| **Tests and acceptance** | Every planned evaluation has a results entry: complete, inconclusive with the missing evidence, or dropped with a reason |
| **Risks / unresolved** | Real-file runs need the owner's files and agreed procedures (no scan without confirmed scope) |
| **Definition of done** | The evaluation summary is complete and every number in it is reproducible by a documented command |

---

### M10 Showcase, documentation and reproducible setup

| | |
|---|---|
| **Objective** | Syami is usable by other people and presentable |
| **Scope** | User guide (how requests are interpreted, operators, content states, safety model, undo limits, known limitations); README demo; architecture diagrams per data flow; evaluation report; a clean-machine setup test; decide with the owner about the old repository `data/` directory (D-022); packaging assessment for a later standalone executable (not built) |
| **Dependencies** | M9 |
| **Deliverables** | Documentation; demo recording; setup verified on a clean Windows account |
| **Modules/files** | `README.md`, `docs/` |
| **Tests and acceptance** | Someone following only the documentation installs Syami, installs models with consent, and completes the demo |
| **Risks / unresolved** | — |
| **Definition of done** | The owner accepts the release |

---

## 3. Cycle definition of done

- Every invariant (IMPLEMENTATION_PLAN §4) and task invariant (ASSISTANT_TASKS_MODELS §19) has passing contract tests.
- Every capability in PRODUCT.md §3 marked "this cycle" is built. Visual search and OCR are part of the project (D-088); deferring any approved capability needs the owner's decision, recorded in results.md.
- Every evaluation in EVALUATION.md has a results entry.
- The no-network and log-privacy checks pass.
- User documentation states behaviour and limitations.
- Open items are listed as open.

---

## 4. Deferred (not in this cycle)

Recorded in D-059, D-063 and D-066, with reasons: LLM fine-tuning; document summarisation with the LLM; cloud providers of any kind; near-duplicate images and files; content- or image-based automatic categorisation; regex renames; folder merging; archiving; permanent deletion and overwrite options; access-time queries; image captioning; face recognition; a CUDA build of PyTorch; a standalone executable and installer; legacy `.doc`/`.ppt`, `.msg`, `.xlsb`, iWork, archives and media content (D-058); a full-screen TUI; a resident service.
