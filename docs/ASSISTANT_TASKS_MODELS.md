# Syami Assistant, Tasks and Models

| | |
|---|---|
| Status | **Binding** behaviour contract for the conversational assistant, the file-management task system, model management, resource use, visual search and OCR. Version 1.4, 2026-12-04: workspaces, search scope, exclusion tiers and the mascot redesign (D-094; §17.1, §17.2). Version 1.3, 2026-12-04: M2 scope and the mascot (D-089; §2, §17.1). Version 1.2, 2026-12-04: the owner's M1 review decisions D-078–D-088 incorporated (§3.3, §5.3, §5.5, §7, §8, §10.4, §11.2, §12, §13.1, §14–§16, §18–§20). Version 1.1, 2026-12-03: D-071–D-077. |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |
| Companion contract | [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md): query interpretation, retrieval, ranking and results. This document never redefines retrieval. |
| Decisions and evidence | [results.md](results.md) (D-059 to D-088 record the decisions behind this document); M1 evidence in [spikes/](spikes/) |
| Delivery order | [ROADMAP.md](ROADMAP.md) |

Nothing in this document is implemented yet (2026-12-04). It defines what the milestones in ROADMAP.md build. Syami is one complete project: every capability here, visual search and OCR included, belongs to the final product, and the milestones phase its implementation (D-088).

**Status markers used below**

| Marker | Meaning |
|---|---|
| *(D-0xx)* | Decided by the owner; changing it needs a new results.md entry |
| **Working default** | The implementer's proposal for a detail the owner has not decided. It is used unless the owner changes it at the milestone review, and is recorded in results.md when built (CODING_RULES §3.1). |
| **Open (O-0xx)** | Needs evidence or an owner decision before the part that depends on it is built |

---

## 1. Scope

Syami is a local-first assistant that finds files, answers questions about them and manages them through conversation (D-059). This contract covers:

- the conversational session and how a request is routed (§2–§4);
- the local LLM's role and limits (§3);
- result-set references and session state (§5);
- the file-management task system and its safety guarantees (§6–§12);
- model management and resource use (§13–§14);
- visual search and OCR (§15–§16);
- the interface (§17) and failure behaviour (§18).

---

## 2. Request routing (D-061)

Every user turn takes one of three paths. All three produce the **same structured application request** (§4), which deterministic code validates and executes.

| Path | Handles | Never does |
|---|---|---|
| **1. Deterministic fast path** | Obvious, unambiguous turns: slash commands, answers to a pending question ("2", "yes", "cancel"), approval or rejection of a shown plan, references to a shown result ("open 2"), and plain searches | Interpret free-form action requests. It must not grow into a second natural-language interpreter. |
| **2. Local LLM** (when installed) | Free-form requests, actions described in words, ambiguity, follow-ups, refinement, out-of-scope requests, conversational replies | Anything in §3.3 |
| **3. Structured task syntax** | Power users, use without the LLM, and tests: a documented, explicit form of every task (exact syntax is fixed in M4) | Guess. A malformed command is an error with help, not a reinterpretation. |

**Routing rules**

1. A turn that the fast path recognises with certainty is handled there.
2. **Plain searches** go to the deterministic planner (QUERY_ARCHITECTURE), never through the LLM. "Plain search" means the router finds no action verb, no reference to an earlier result and no conversational form. **Working default:** the router's test for this is a small fixed word list (action verbs, reference words), measured in E18 for misroutes.
3. Everything else goes to the LLM when it is installed and loaded.
4. **Without the LLM** Syami still supports search (path 1), every file task through structured syntax (path 3), and slash commands. A free-form action request then gets a reply that names the equivalent structured form; it is never guessed.
5. The experience is one continuous assistant: all three paths share the session, the result handles and the same rendering. The user never has to know which path ran.
6. **Delivery** *(D-089)*: M2 builds paths 1 and 2 for search, refinement, chat, help, status and out-of-scope requests. A file-operation request is recognised and answered honestly (execution arrives with M4); task interpretation follows in M5. Slash commands build the same structured request and call the same services as natural language.

---

## 3. The local LLM (D-060)

### 3.1 Role

The local LLM is Syami's conversational intelligence. It is optional to install and unlocks the full conversational experience. It:

- interprets natural-language requests into the structured request (§4): intent and parameters;
- detects ambiguity and asks clarifying questions;
- handles multi-turn refinement and follow-ups, including references to earlier result sets and selected files (§5);
- recognises out-of-scope requests and says so;
- writes conversational replies and help.

### 3.2 Application-level adaptation, not fine-tuning

Syami adapts a general model at the application level only:

- a defined Syami personality and communication style;
- system instructions stating its role, responsibilities and boundaries;
- structured input and output schemas, with schema-constrained decoding;
- few-shot examples of interpretation, clarification and follow-up handling;
- evaluation cases that measure whether it behaves correctly (E18).

Model weights are **not** fine-tuned, and the roadmap contains no training pipeline. Adding one needs evidence that application-level adaptation is insufficient and a new decision.

Prompts, examples and schemas are versioned files in the repository. Few-shot examples come from development data only (E18).

### 3.3 Boundaries

The LLM **never**:

- executes a filesystem operation or calls one directly;
- approves anything for the user, or treats its own output as approval;
- bypasses deterministic validation;
- selects files outside the application's resolved selection: it refers to files only through result handles, item references, or text spans of the user's request that deterministic code resolves;
- invents a filesystem path; a path in its output must come from the user's words or from a resolved reference, and is validated;
- supplies an authoritative file id or path: it interprets intent and parameters, and deterministic code resolves every reference (D-088);
- produces a command to run: no generated PowerShell or shell command is ever executed (D-088);
- becomes the planner for ordinary retrieval, ranks results, expands queries or reranks (D-062; QUERY_ARCHITECTURE §20).

### 3.4 What is generated by the model, and what is not

| Text | Source |
|---|---|
| Conversational replies, explanations, help, the wording of a clarifying question | May be generated by the LLM |
| Plan previews, file lists, counts, sizes, conflicts | Rendered by deterministic code from the validated plan |
| Approval prompts | Deterministic |
| Safety refusals and their reasons | Deterministic |
| Execution reports: what was done, skipped or failed | Deterministic, from the journal |
| Error messages | Deterministic |

A confirmation the user approves is always deterministic text describing exactly what will run.

### 3.5 Context given to the model

- The current turn, a compact structured summary of the session (active result handles with counts and kinds, the pending task, the last question), and the schema.
- Filenames and paths from the user's own index may appear in that summary; the model is local (§13), so nothing leaves the machine. File **contents** are not sent to the model in this cycle. Answering questions *about* a file's content uses retrieval evidence shown to the user; summarising documents with the LLM is not in this cycle's scope (deferred, D-059).
- Full transcripts are not kept (§5.3).

---

## 4. The structured application request

Every path produces one validated request. **Working default** shape (fixed in M2–M4, versioned):

| Field | Meaning |
|---|---|
| `kind` | `search`, `refine_search`, `task`, `reference_action` (open, show, exclude item), `answer`, `approve`, `reject`, `cancel`, `undo`, `command` (status, folders, models, help), `out_of_scope`, `chat` |
| `search_text` | For `search` and `refine_search`: the query text the deterministic planner plans (§5.4) |
| `task` | For `task`: the task type (§7) and its parameters |
| `selection` | References only: result handle, item references, a metadata selection to resolve (§8), or explicit paths from the user's words |
| `destination` | A path from the user's words, a known folder, or a reference; validated in §9 |
| `source_spans` | For LLM output: the spans of the user's text each parameter came from |
| `needs_clarification` | *Removed in request-schema-v2 (D-123): no code ever read it.* A question and its options, when the request cannot be completed safely |

Validation rejects a request that refers to a handle or item that does not exist, names a path not grounded in the user's words or a resolved reference, or contains a parameter outside the schema. A rejected LLM request is never executed; the user is told what could not be understood, and can rephrase or use structured syntax.

**Schema shape (M1 evidence, E17; compact since D-123):** fields are conditional on `kind`; each kind gives only its own fields (request-schema-v2: the kind's required fields, its optional fields only when the user gave them, no other key). v1 spelled out every other kind's fields as `null`, about two thirds of each reply's tokens. The same constraint is enforced again by validation. On the 20-request probe, a schema that allowed `task` for any kind cost 3–6 task-type answers; the conditional form raised task-type accuracy to 18–19 of 20.

### 4.1 Clarification (D-009, D-077)

The search rule is QUERY_ARCHITECTURE §13 (D-009). D-077 applies it to every request path, including the LLM:
- Syami asks only when a genuine ambiguity materially changes the result, or when an essential parameter is missing. Examples of essential parameters: a destination for a move, a threshold for "old" or "large" (§8.5).
- A missing **optional** filter is not a missing parameter. "Find my transformer notes" searches across all dates; nothing is asked about dates the user never mentioned.
- Syami does not manufacture ambiguity, and it applies the deterministic defaults (D-010, D-011) when intent is clear. A stated basis is used as stated: "recently modified" means modified, and "created last month" means created.
- When a question is needed, it is natural and specific, offers the plausible readings as choices, and is asked before acting (PRINCIPLES 5).

---

## 5. Session state and result-set references (D-064)

### 5.1 Result handles

- Every displayed result set gets a stable session handle: `R1`, `R2`, … in display order.
- Every item in it has a stable position number within that handle (`R1.3`, or "3" when R1 is the latest set).
- A handle stores **document ids** (SQLite `documents.id`) and its order, never just positions. If a file has since moved or vanished, a reference to it is resolved through its id and reported.
- A handle records its **kind**:

| Kind | Produced by | Bulk actions |
|---|---|---|
| `complete` | A metadata selection whose membership is fully defined by deterministic criteria (type, folder, dates, size, name), resolved without a cap (§8) | Allowed on the whole set after selection resolution and preview |
| `ranked` | Topical search, visual search, any capped or relevance-ordered list | Only on items the user picks explicitly ("the first three", "1, 4 and 7", "all PDFs in R2" filters a ranked set but still acts only on what is listed) |

- Supported follow-ups include: "move the first three from R1", "open the second result", "exclude item 3", "move all PDFs from that result set", "show more like the second one" (visual, §15).
- "Exclude item 3" creates a new handle (R3 = R1 minus item 3); handles are never edited in place.

### 5.2 What resolves a reference

Deterministic code resolves every reference: the latest handle for "these" and "them", an explicit handle, ordinal words and numbers. An ambiguous reference (two candidate sets, a number out of range) is a clarification, never a guess.

### 5.3 Persistence

| State | Kept |
|---|---|
| Conversation, result handles, pending questions and plans | Active session only; discarded when the session ends. Old conversations are not restored. |
| Full conversational transcripts | Not stored by default, and never in logs (D-023, CODING_RULES §4.1) |
| User-visible task history and undo information | Persistent in SQLite for **30 days**; the user can clear it sooner (D-085; §11.4) |
| Internal recovery records | Kept only while an interrupted operation still needs them for recovery, then removed (§11.4) |

### 5.4 Conversational refinement of a search (D-062)

A follow-up such as "only the ones from last year" or "not PDFs, slides" may change a search. The assistant produces **new search text** (shown to the user, e.g. `Searching: slides about RRF created:2025`), and the deterministic planner plans it like any query. The LLM never edits a QueryPlan, adds a constraint the user did not express, or relaxes a hard constraint (QUERY_ARCHITECTURE §20).

The search text shown is always the text of the user's **current** request, or the refinement built from it, never a previous query. The M1 mock-up repeated canned text after a multi-line input; that is not product behaviour.

### 5.5 Actions on a result item (D-077)

| Action | Effect | Rules |
|---|---|---|
| **Open** | Opens the file with its default Windows application | Three categories *(D-083)*, below |
| **Show in File Explorer** | Opens the containing folder with the file selected | Read-only. If the file has moved or vanished, Syami says so instead of opening an unrelated folder. |
| **Details** | Shows full path, size, type, created and modified dates, content state and, for an indexed file, how it matched | Read-only; values come from SQLite (D-016), refreshed from the file if it changed |

- Every action resolves the item through its document id (§5.1), never a row position or displayed text.
- Each checks availability and permissions first, and reports a failure plainly. None changes a file.
- The actions are reachable by the fast path ("open 2", "show 2 in Explorer", "details of 3"), by slash commands, and by the LLM.

**Opening files** *(D-083)*:

| Category | Examples | Behaviour |
|---|---|---|
| **Normal** | Documents, images, audio, video | Opened with the registered default application |
| **Risky** | Executables, installers, scripts, shortcuts, other potentially executable formats | A warning names the file, its extension and the potential consequence. Opens only after explicit confirmation, where technically supported. **Show in File Explorer** is offered as the alternative. |
| **Blocked** | A file or situation Syami determines cannot safely be opened | Not launched. The restriction is explained, and Show in File Explorer is offered. |

- User confirmation is not a security guarantee: Syami never says a file is safe because the user confirmed it.
- Nothing is executed silently, and no generated PowerShell or shell command launches a file. **Working default:** the Windows API opens the resolved path with its default verb.
- **Fixed in M3, for the owner's review:** the exact "risky" extension list (a candidate basis is Windows' own classification of dangerous file types) and the "blocked" conditions. **Decided in D-099** (owner review 2026-12-05; `application/open_policy.py`).

---

## 6. File-management principles (D-063)

1. **Explicit and previewed.** Every change to files is shown as an exact plan before it runs, and runs only after the user approves that plan.
2. **Never overwrite.** No operation replaces an existing file or folder, in this cycle or by any flag.
3. **Never delete permanently.** Removal sends items to the Windows Recycle Bin. If an item cannot be recycled, Syami refuses to remove it.
4. **Recheck before acting.** Each operation rechecks its preconditions immediately before running; a changed file is skipped and reported.
5. **Journal first.** An operation is recorded before it runs and its outcome after.
6. **Undo where supported**, with the limits stated (§11).
7. **Honest guarantees.** Syami states what is atomic and what is not (§10). It never claims transactional behaviour the filesystem does not provide.
8. **Folders and files are distinct.** A folder operation acts on the folder as a unit, recursively. It is never silently turned into operations on the files inside, and a file operation never silently acts on a folder.
9. **Vague requests become choices, not actions.** "Clean up my Downloads" produces guided options (§12.3), never automatic deletion.

---

## 7. Task pipeline and operations

### 7.1 Pipeline

```mermaid
flowchart LR
    I["Request (§4)"] --> T["Structured task"]
    T --> S["Selection resolution (§8)"]
    S --> G["Operation generation (pure)"]
    G --> V["Validation (§9)"]
    V --> P["Preview (deterministic)"]
    P --> A{"Explicit approval"}
    A -- "no" --> X["Cancelled; nothing changed"]
    A -- "yes" --> E["Execution + journal (§10, §11)"]
    E --> R["Report (deterministic)"]
    R --> RS["Targeted rescan of touched folders"]
    R -.-> U["Undo where supported (§11)"]
```

### 7.2 Operations

Exactly four primitive operations exist: create folder, copy, move-or-rename, recycle (the five primitives of D-079, with move and rename as one operation). Every task is expressed as an ordered list of them. No new primitive is added without a decision: a common workflow that cannot be composed safely from these is recorded as a proposed extension (D-079). Syami's own code performs every operation; no generated PowerShell or shell command is ever executed (D-088).

| Operation | Effect | Refuses when |
|---|---|---|
| `CreateFolder(path)` | Creates one folder | It exists (an existing folder may be *used* as a destination; it is never re-created or replaced: decided 2026-12-05, O-025, D-098) |
| `Copy(source, destination)` | Copies a file, or a folder recursively | The destination exists |
| `MoveOrRename(source, destination)` | Moves or renames a file or folder; across volumes it is copy → verify → recycle (§10.2) | The destination exists; the source changed since preview |
| `Recycle(item)` | Sends a file or folder to the Recycle Bin | The item cannot be recycled (§10.4); it changed since preview |

### 7.3 Tasks in this cycle

| Task | Generates | Milestone |
|---|---|---|
| Create folder(s), including a requested structure ("folders for my college subjects": names come from the user, never invented) | `CreateFolder` | M4 |
| Move or copy a complete, explicitly defined set (a metadata selection or explicit picks, §8) | `CreateFolder`, `Copy`, `MoveOrRename` | M4 |
| Copy / move files or folders to a destination | `Copy`, `MoveOrRename`, `CreateFolder` | M4 |
| Rename one file or folder | `MoveOrRename` | M4 |
| Send selected files or folders to the Recycle Bin | `Recycle` | M4 |
| Gather: move a selection into one folder | `CreateFolder`, `MoveOrRename` | M6 |
| Organise or sort a folder by extension, type, date (year, month), size or other available metadata into subfolders (§12.1) | `CreateFolder`, `MoveOrRename` | M6 |
| Batch rename: prefix, suffix, literal text replacement, sequential numbering, a date from file metadata (§12.2, D-079) | `MoveOrRename` | M6 |
| Exact duplicates: find, then act on chosen copies (§12.4) | `Recycle` or `MoveOrRename` | M6 |
| Old or large files: find by an explicit threshold, then act (§12.3) | any | M6 |
| Guided cleanup of a folder (§12.3) | any, after choices | M6 |

Natural-language batch requests and follow-up refinements reach these tasks through the structured request (§4). Operation generators are pure functions with golden tests. There is no plugin registry.

**Deferred** (D-063): content- or image-based sorting into inferred categories; regex batch renames; near-duplicate detection; folder merging; archiving or compressing; permanent deletion; overwrite or replace options; "files I haven't opened" (Windows access times are unreliable, D-046).

---

## 8. Selection resolution

1. **Complete metadata selections** ("all PDFs in Downloads", "images older than 2023 in Desktop") resolve in SQLite **without the search caps** (QUERY_ARCHITECTURE §14.4 budgets apply to search display only).
2. Before resolving a folder-scoped selection, Syami runs a **targeted rescan** of that folder, so the index matches the disk at preview time.
3. **Ranked results** (topical or visual) are never acted on in bulk. Only explicitly picked items are selected (§5.1).
4. **Dates** use an explicit basis when it matters: "created" or "modified" (QUERY_ARCHITECTURE §9). If the basis is unstated and the two give different selections, Syami asks.
5. **"Old" is never guessed.** "Delete old installers" asks for a threshold ("older than what?"), offering choices. The same holds for "large".
6. The preview shows the exact count and the items (paged when long), with totals.
7. A task may select files inside the user's workspaces, or paths the user names explicitly. **Decided 2026-12-05 (O-025, D-098):** an explicitly named outside path is acted on for that request after validation and the preview, which says it is outside the workspaces; it is never indexed or added to a workspace.

---

## 9. Validation

Before preview, the plan is checked as a whole:

- **Destination conflicts:** any destination that exists, or that two operations in the plan would both create, is a conflict. Conflicts are listed in the preview and must be resolved (skip the item, or choose another name or destination) before approval. Nothing is renamed automatically to avoid a conflict without the user seeing it. **Working default:** the preview offers "skip these" and "add a number suffix" as explicit choices.
- **Windows names:** reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, with any extension), forbidden characters (`<>:"/\|?*` and control characters), trailing dots and spaces, and paths beyond the supported length are rejected with the reason.
- **Case-insensitivity:** two names that differ only by case are the same name on Windows. A case-only rename of the same item is allowed (§12.2).
- **Protected locations** (**working default**): Windows system folders, program folders, drive roots as a source, Syami's own data folder and its model store, and the inside of a folder being moved into itself are refused.
- **Cycles:** a folder cannot be moved or copied into itself or a descendant.
- **Free space:** a copy or cross-volume move checks free space at the destination first.
- **Cloud placeholders:** OneDrive online-only files (and other cloud placeholders) are flagged. Copying or moving them across volumes would download them, so the preview says so; hashing them is skipped unless the user opts in (§12.4).
- **Locked or in-use files** are found at execution, not at validation; they are skipped and reported (§10.3).

---

## 10. Execution, atomicity and consistency (D-063)

### 10.1 Fingerprints and preconditions

At preview time each source is recorded with a **fingerprint**: path, file id (volume serial + file index), size and modified time; for a folder, its file id and the fingerprints of its contents (counts and total size). Immediately before each operation:

- the source must still match its fingerprint; otherwise the operation is skipped as `changed` and reported;
- the destination must still be free; otherwise skipped as `conflict`.

Content hashes (SHA-256) are used where content must be proven equal: copy verification and duplicate confirmation.

### 10.2 Guarantees by case

| Case | Mechanism | What Syami guarantees | What it cannot guarantee |
|---|---|---|---|
| **Same-volume move or rename of a file or folder** | One filesystem rename that fails if the destination exists | The item is at exactly one of the two names: the old or the new. Never both, never neither. | The rename can fail (open handles, permissions); then nothing changed. |
| **Copy (file)** | Copy to a temporary name in the destination folder (Syami's partial-file marker), flush, verify size and SHA-256 against the source, then rename to the final name without replacing | The final name appears only with complete, verified content | A crash can leave the temporary partial file; recovery removes it (§11.3) |
| **Copy (folder)** | The same, file by file, into a temporary folder name, then one rename to the final name | The folder appears under its final name only when every file was copied and verified | Same as above |
| **Cross-volume move (file or folder)** (D-071) | 1. copy; 2. verify; 3. publish the destination; 4. journal `recycle_started`; 5. re-check the source (fingerprint and SHA-256); 6. `Recycle` the source, only when §10.4 finds it safe | The source is never removed unless the destination copy is complete and verified and the source is unchanged. If the source changed, or cannot be recycled safely, it stays, and the report says the item now exists in both places. | It is not one atomic step: after a crash, both copies may exist until recovery finishes or reports it |
| **Recycle** (D-071) | §10.4: pre-checks, `IFileOperation` with the refusing sink, then a post-check that the shell reported a Recycle Bin item, the source path is gone, and the bin grew by exactly one item and by its size (D-106; otherwise the task stops) | The item is in the Recycle Bin or untouched, **unless Windows deletes it despite the checks**. That is then detected and reported as a permanent deletion (T10), never as "recycled". | Windows may remove bin items later (size limit, the user, cleanup tools, or a later recycle overflowing the bin); undo then becomes impossible (§11.2) |
| **Multi-operation batch** | Operations run one at a time in the plan's order, each journaled | Each operation has the guarantee of its own row. The report lists every operation as done, skipped, failed or not started. | The batch as a whole is **not** atomic. **Working default:** execution stops at the first failed operation; skipped ones (`changed`, `conflict`, locked) do not stop it. The user can undo what completed. |
| **Process interruption or crash** | Journal states (§11.1) | On the next start, every interrupted operation is resolved to done or not done by inspecting the filesystem, Syami's own temporary output is cleaned up, and the task is reported as interrupted. Nothing resumes without the user's approval. | An operation the OS completed after Syami died is detected, not prevented |

### 10.3 Failures during execution

A locked, in-use, permission-denied, vanished or changed source; a destination that appeared; a full disk; a path that became too long: each is a typed outcome for that operation, recorded in the journal and the report. No failure is retried blindly, and none leads to deleting or overwriting anything (PRINCIPLES 8).

### 10.4 Recycle Bin rule

*(D-071)* The Recycle Bin is used for every removal and for the source side of a cross-volume move. Syami has no quarantine store of its own. The Recycle Bin is **not guaranteed to behave safely**. M1 showed (E19):
- some API calls delete permanently on paths without a bin and report success;
- an item larger than the bin's capacity is deleted permanently although the shell announces it as recyclable;
- recycling into a full bin makes Windows permanently remove its oldest items.

**Mechanism.** `IFileOperation` with `FOFX_RECYCLEONDELETE` and a progress sink that aborts every item the shell does not mark as recyclable. The sink stops the no-bin case but **not** the over-capacity case, so it is never relied on alone.

**Before approval**, the preview checks each item and each drive. The results are stated in the preview.

| Condition | Detected by | Outcome |
|---|---|---|
| Network or removable drive | Drive type | Refused for that item (untested types are refused until E19 covers them) |
| A file system other than NTFS (ReFS, exFAT, FAT, unknown) *(D-106)* | `GetVolumeInformationW` | Refused: P-013 was validated on NTFS only |
| The bin is disabled for the drive ("don't move files to the Recycle Bin") | The per-volume setting | Refused |
| An item larger than the drive's bin capacity | `SHQueryRecycleBinW` and the per-volume capacity | Refused for that item |
| The batch's recycled total on a drive would come within the safety margin of the bin's capacity, so Windows could purge older bin items | Current bin size (`SHQueryRecycleBinW`) + cumulative item sizes vs the per-drive, per-user capacity | **Refused** for the affected items *(D-087)*: the risk is explained, the source is left untouched, and safe alternatives are offered. There is no "proceed anyway" choice, and Syami never deletes or empties existing bin contents to make room. The margin is validated experimentally in E19 (M4); no value is approved yet. |
| A setting that cannot be read, or behaviour that cannot be predicted | Any check failing | Refused: fail safe, source untouched |

**When a risk is known**, Syami:
1. stops before acting;
2. explains the specific issue;
3. lists the affected files and the consequence;
4. presents safe alternatives (skip the item; move it to a folder the user chooses) and asks for explicit approval;
5. executes only the action approved.

A warning alone never makes an unsafe operation acceptable. A recycle is never silently turned into a permanent deletion, and Syami never offers permanent deletion of the user's item (T2).

**Limits stated** *(D-087)*: Windows does not reliably predict which older items it would purge (the order is undocumented, and the check and the recycle can race), so Syami never claims that a pre-check guarantees existing bin items are preserved.

**After every recycle:** the item must be reported in the Recycle Bin (`PostDeleteItem` gives its bin path, recorded in the journal) and gone from its path. If the path is gone but no bin item was reported, the outcome is recorded and reported as **permanently deleted by Windows** (T10). That is the residual risk the checks above exist to prevent.

**Never used** (they deleted permanently or overwrote in testing): `SHFileOperationW` and helper libraries that recycle without the refusal check, `shutil.move`, `MoveFileEx` with `MOVEFILE_COPY_ALLOWED`, `os.replace`, and `shutil.copy*` onto an existing path (CODING_RULES §4.6).

### 10.5 Targeted rescan

After a task, the folders it touched are rescanned so the index reflects the change. Rescan failures do not affect the task's result; they are reported like any scan error (D-020).

---

## 11. Journal, undo and recovery

### 11.1 Journal

*(D-071; tested in M1, [M1_FILESYSTEM_SAFETY.md](spikes/M1_FILESYSTEM_SAFETY.md) §6–§7, §11)*

**Tables** (**working default**):
- `tasks`: the approved plan, its hash, timestamps, outcome;
- `task_operations`: one row per operation, with type, source and destination, fingerprints, the source SHA-256 for copies, the temporary name used, the Recycle Bin path, state and detail.

**States:**
- forward: `planned` → `started` → (copies and cross-volume moves) `copied` → `verified` → (cross-volume) `recycle_started` → `source_removed` → `done`;
- other outcomes: `skipped`, `failed`, `undone`;
- after recovery: `not_done`, `interrupted_both_exist`, `anomaly`.

**Rules:**
- Each state is committed (SQLite WAL, `synchronous = FULL`) **before** the filesystem step it describes.
- `recycle_started` is recorded before the shell is called, so a crash between the call and recording its result can be resolved.
- Syami's partial copies are removed on every failure path. A destination that appears before publish leaves the occupant untouched.
- Cost measured in M1: about 1–2.5 ms per operation.

The journal holds paths, so it never leaves the machine and is excluded from default-level logs. Further protection of journal data is designed in M4 (D-085).

### 11.2 Undo

- Undo applies the inverse of each `done` operation in reverse order: a move or rename moves back; a copy's result is recycled; a created folder is removed only if still empty; a recycled item is restored from the Recycle Bin to its original path.
- Each inverse operation has its own preconditions: the item is where the task put it, with the fingerprint it had, and the original location is free. A failed precondition skips that step and reports why. Undo never overwrites.
- **Undo after partial completion** undoes the operations that completed; the report says exactly which.
- **Recycle Bin restore** *(D-071)*: the `$R` item recorded in the journal is moved back to its original path with a no-replace move, and its `$I` record is removed. This happens only when:
  - the `$I` record parses;
  - it names the journaled original path;
  - the item still matches the recorded content.

  Otherwise undo names the item and tells the user to restore it from the Recycle Bin. The bin's layout is not a documented Windows API, so a mismatch always fails safe: the item stays in the bin. The shell's own "restore" verb is not used, because it left orphaned records in testing.
- Undo of a cross-volume move restores the source from its drive's bin, then recycles the copy on the destination drive. Both steps go through §10.4's checks.
- **Retention** *(D-085)*: user-visible history and undo information are kept for **30 days**, and an explicit clear-history command removes them sooner. Recovery records follow their own rule (§11.4). Journal entries are independent of the current Recycle Bin contents.
- **Recoverability is checked when undo is requested.** A recycled item can leave the bin at any time (size limit, Storage Sense, the user, other tools), so undo reports one of four states:
  - **available:** everything can be restored;
  - **partly available:** the missing items are named;
  - **unavailable:** nothing can be restored;
  - **expired:** beyond the 30-day retention. How this is recognised after a record is removed is an M4 design detail.
- No indefinite recovery is promised, and Syami keeps no quarantine copy by default (D-071).
- Undo is itself a task: previewed, approved, journaled.

### 11.3 Recovery at start-up

On start, before accepting requests, Syami checks the journal for operations left in an in-flight state (`started`, `copied`, `verified`, `recycle_started`, `source_removed`). For each one it:
- resolves the operation against the filesystem;
- removes its own partial temporary output. That output was recorded in the journal before it was created and is never visible under a final name. **Working default:** it is removed directly, since it is not a user file.

It then reports the interrupted task with an undo offer. Recovery **never continues a destructive step**:
- a source that was not yet recycled stays: `interrupted_both_exist`, and the user chooses "finish" or "undo";
- a source that disappeared after `recycle_started` is located through its `$I` record, falling back to the content digest, so undo still works;
- a state that matches neither is `anomaly`: reported, and nothing touched.

All 26 crash points tested in M1 converged this way.

### 11.4 User-visible history and the internal recovery journal

*(D-085, clarified 2026-12-04)* The journal serves two purposes with different lifetimes.

| | **User-visible history** | **Internal recovery journal** |
|---|---|---|
| What it is | The task and undo entries shown to the user: what was done, when, and what undo can restore | The minimum operational state needed to recover an interrupted operation safely: the in-flight state, fingerprints, Syami's temporary names, the pending source recycle and the bin lookup data (§11.1, §11.3) |
| Retention | 30 days | Only while recovery still depends on it |
| Clear-history | Removes these entries | Does not remove records an unresolved recovery needs |
| Cleanup | Expiry (30 days) or clear-history | Removed once recovery is resolved |

**Working assumptions** (implementation detail for M4; non-blocking):
- **When recovery still depends on a record.** An operation needs recovery while it is in an in-flight state (`started`, `copied`, `verified`, `recycle_started`, `source_removed`). It also needs it while a resolved outcome awaits the user's choice (`interrupted_both_exist`, `anomaly`).
- **When recovery is resolved.** Once the operation reaches a final state (`done`, `skipped`, `failed`, `not_done`, `undone`), or the user has made that choice, its recovery-only data is deleted. What remains is the ordinary history entry, under the 30-day rule.
- **No second copy.** The recovery journal is never a copy of the history. Recovery-only data is not kept after resolution, and it is not written into history.
- **Clearing history during an interrupted task.** If the user clears history while a task is interrupted, the interrupted task's recovery records stay until recovery resolves, and are then deleted. They do not return to the history.
- **Undo data.** Undo information for a completed operation (for example its Recycle Bin item path) is part of the user-visible history, not of the recovery journal.
- **Same protection.** Both live in Syami's SQLite database and are protected the same way: local only, never in default-level logs (§11.1).

---

## 12. Organising workflows (M6)

### 12.1 Sorting

Deterministic sorting and grouping by extension or type (using the type families of QUERY_ARCHITECTURE §10), by date (with an explicit basis, §8.4, and granularity such as year or month), by size bands the user chooses, and by other available metadata (D-079). The destination folder names are shown in the preview. Automatic semantic or image-based categorisation is deferred (§7.3).

### 12.2 Renaming

- **Single item:** any valid new name. The extension is kept unless the user explicitly changes it; changing an extension is shown as a warning in the preview.
- **Case-only renames** are supported (Windows treats them as the same name; the operation is still journaled and undoable).
- **Batch renames** apply one simple pattern to a selection *(D-079)*: prefix, suffix, replacement of literal text, sequential numbering, or a date from file metadata. A date pattern states its basis (created or modified) and inherits the limits of created time (QUERY_ARCHITECTURE §9.3). Photo capture dates (EXIF) are not extracted today, so using them is a proposed extension. Regex is deferred.
- **Consistency:** a batch is validated as a whole: no two items may end with the same name, and no new name may equal an existing one.
- **Swaps and cycles** (A→B, B→A) are executed through temporary names, journaled as separate steps, so a crash leaves recoverable state.
- **Undo** renames back, under §11.2's preconditions.

### 12.3 Old, large and guided cleanup

- "Old" and "large" require an explicit threshold (§8.5).
- Guided cleanup inspects a folder and offers choices, each with counts and sizes, for example: exact duplicates, installers older than a chosen date, files over a chosen size, empty folders. Nothing is selected by default; each choice becomes an ordinary previewed task.

### 12.4 Exact duplicates

- Candidates are grouped by size, then confirmed by SHA-256 of the full content (the existing scan hashes only content-indexed types, so other types are hashed on demand).
- **Hard links** (same file id) are the same file, not duplicates; they are labelled, and removing one frees no space.
- **Cloud placeholders** are not hashed unless the user opts in, because reading them downloads them.
- Syami never chooses which copy to keep. **Working default:** the preview suggests the oldest-created copy outside download and temporary folders as "keep", and the user confirms or changes it.
- Near-duplicate detection is deferred.

---

## 13. Model management (D-065)

### 13.1 Models and capabilities

| Capability | Model | Required | Status |
|---|---|---|---|
| Semantic text search | `all-MiniLM-L6-v2` (P-006) | Recommended; without it search runs lexical and metadata channels only, labelled degraded (D-057) | Installed today by an explicit command; moves under the model manager in M2 |
| Conversational assistant | `qwen3.5:4b` (D-073) in `llama-server` (D-072) | Optional; unlocks free-form conversation (§2). Off by default on 8 GB machines (D-074). | Decided. No lower-resource tier: `qwen3.5:2b` (D-078) and `qwen3.5:0.8b` (D-073) are rejected; 2b failed to recognise common file tasks in E17 round 3. |
| Visual search | A local image–text encoder | Optional; unlocks §15 | Chosen by benchmark (E20, D-080); not yet selected |
| OCR | An OCR engine and its models, if it has any; a PDF page renderer | Optional; unlocks §16 | Chosen by a controlled spike (E21, D-081); not yet selected |

Each capability is installed, updated, disabled and removed independently. OCR does not depend on the visual model.

### 13.2 Rules

- **Consent before download.** Before any download Syami shows: the capability it unlocks, the model and revision, download size, disk space, expected RAM (and VRAM if used), licence, and source. The download starts only after an explicit yes.
- **Licence.** Model weights follow D-034's permissive-licence rule (D-041). A model card with use restrictions needs a decision.
- **Catalog.** The models Syami can install are listed in a versioned catalog file shipped with Syami. Each entry pins a source, revision, every file's SHA-256 and size, the runtime it needs, and resource estimates. There is no remote catalog and no automatic update: a new model version arrives with a new catalog and is installed only by an explicit command.
- **Integrity.** Every downloaded file is verified against the catalog's SHA-256 before it is used. **Working default:** verification at install, plus a manifest; a diagnostic command re-verifies on demand.
- **File formats** (**working default**): weights only in non-executable formats (safetensors, GGUF, ONNX); never pickle-based files.
- **Storage.** Models live in a Syami-managed folder. **Working default:** `%LOCALAPPDATA%\Syami\models\<model>\<revision>\` (under `SYAMI_HOME` when set). The current MiniLM install in the Hugging Face cache is migrated in M2.
- **Offline after installation.** Loading never contacts the network (D-057, invariant 11). Downloads are the only network use.
- **Download trust** *(D-076)*: TLS is verified against the `certifi` bundle, passed explicitly, never against Python's default Windows trust, which was non-deterministic in M1. Verification is never disabled.
- **Local import first** *(D-089, D-091)*: a model reaches the store by local import (a named file or folder, or a copy found in the Hugging Face cache or Ollama's store). It is copied into a staging folder while hashed, and becomes installed only when every file matches the catalog. Downloads are not implemented for now (D-092): one can be added later only by a decision naming its source. It must reuse the same staging and verification path.
- **Downloads resume, and the consent screen gives an honest time estimate.** The approved 1.32 GB M1 model pull ran at about 0.4 MB/s.
- **Executables** (the LLM runtime) follow the same catalog pinning and SHA-256 verification as weights. A pinned hash proves integrity, not publisher identity; the M1 binaries are unsigned (D-072).
- **No cloud fallback.** A missing or failed model degrades the capability locally and says so; nothing is sent to a cloud service.
- **Loading.** Models load on demand and unload when idle or under memory pressure (§14).

### 13.3 The LLM runtime

*(D-072)* The LLM runs in llama.cpp's **`llama-server`**, a child process Syami starts and stops. The current experimental baseline is build b12774 (stable release v1.1.0), CPU and Vulkan builds. The CUDA build is not used. Evidence: [M1_LLM_RUNTIME.md](spikes/M1_LLM_RUNTIME.md) §4.

| Requirement | How |
|---|---|
| Syami owns the lifecycle | Start → health check → warm-up request → requests → stop. Start-up failure, crash, request failure and timeout are typed outcomes. The assistant then reports itself unavailable, and search and structured tasks keep working (§18). |
| The child dies with Syami | Kill-on-close Windows Job Object, assigned before the process can start anything else |
| Loopback only, authenticated | `--host 127.0.0.1`, a free port with retry on collision, a random API key per session. Nothing listens on other interfaces, and no unauthenticated server is exposed (CODING_RULES §7 exception). |
| Verified binaries | Catalog-pinned build and SHA-256, verified before extraction and use; the minimal file set; a real-request self-test after install, since `--version` alone proves nothing. Unsigned binaries are recorded as such. |
| Licences | llama.cpp's MIT text and the LLVM OpenMP notice are shipped with any distributed runtime |
| Device | Chosen explicitly (the intended NVIDIA GPU, by name and memory), never by Vulkan order; CPU otherwise |
| Memory settings (per pinned build) | CPU: no weight repacking (saved 1.7 GB in M1). GPU: no memory-mapping after upload (host memory 2.9 → 0.9 GB). Flags change between builds, so the adapter targets one pinned build. |
| First use | The first GPU request after installing took 24 s, while the driver prepared shaders. The model is warmed at load, and the user is told that first use is slower. |

Ollama is an experimental comparison only, not a production dependency.

---

## 14. Resources (D-067)

- **CPU-first.** Every capability must work without an NVIDIA GPU. GPU offload is used where the selected runtime provides it. A CUDA build of PyTorch is not used in this cycle.
- **Priority.** Interactive requests come first. Background work (text indexing, image encoding, OCR) yields while a turn is being handled, at file or batch boundaries.
- **One heavy background job at a time** initially. No general scheduler.
- **Memory.** Before loading a model, Syami checks available memory against the catalog's estimate and, if insufficient, declines with a clear message instead of risking the system. At most one LLM is loaded.
- **Session lifecycle** *(D-084)*:
  - A session coordinator owns the application lifecycle: start-up and recovery, the background lane, the LLM runtime, and shutdown. Background work runs inside the Syami session. There is no Windows service or always-on daemon (D-021).
  - Indexing and file-task execution do not overlap where that could create inconsistent state or unsafe behaviour (mechanism designed in M2 and M4).
  - The scheduler can be paused and stopped.
  - Heavy indexing does not compete with loading the LLM on low-memory systems. On machines with 8 GB RAM or less, the LLM is off by default and does not load during heavy indexing.
  - The LLM loads on demand, stays warm during active use, and unloads after an idle timeout. **The timeout is an implementation parameter to be measured (E22) and approved; no value is set.**
  - Clean shutdown, cancellation, crash recovery and task-state reporting are defined in M2 (tasks in M4).
- **Hardware profiles** benchmarked (E22): 8 GB RAM CPU-only, 16 GB RAM CPU-only, 24 GB RAM with an RTX 4050 (6 GB VRAM).
- **Hardware policy** *(D-074)*:
  - The deterministic core (search, structured tasks, commands) works without an LLM on every profile.
  - On **8 GB** machines the LLM is optional and **off by default**. The user may enable it after a resource and performance warning that labels estimates as estimates.
  - No 8 GB performance figure is promised until measured.
  - **Working default** for 16 GB and above (not decided by D-074; for the owner's review): the LLM stays an optional install (§13.2). Once installed it is enabled and loaded on demand.
  - No cloud fallback anywhere.
- **Measured footprints (M1, reference machine):**
  - Syami with MiniLM: ≈ 0.5 GB resident;
  - `qwen3.5:4b` on CPU: ≈ 3.0 GB resident;
  - on GPU: 2.8 GB VRAM and ≈ 0.9 GB host memory.

  The 8 GB and 16 GB figures in the M1 findings §11 are estimates.

---

## 15. Visual search (D-066)

- **Part of the project** *(D-080)*: visual search belongs to the complete Syami product; its implementation is M7.
- **What it is:** finding images from a text description ("photos of a whiteboard", "cat pictures") and images similar to a given image, using a local image–text encoder.
- **Model selection** *(D-080)*: candidates, including CLIP-family (OpenAI CLIP, OpenCLIP) and SigLIP 2 variants, are benchmarked first (E20) on retrieval quality, CPU indexing throughput, RAM, model size, and licence and model-card restrictions. No model is selected without that evidence.
- **Separate vector space:** image embeddings live in their own index, separate from the text vector space, with their own vector-space specification (model id, dimensions, normalisation), registered separately from the text index (D-088; the text space is QUERY_ARCHITECTURE §18.2). SQLite stays authoritative for identity and metadata; an image vector is valid only for its file's current content hash (as D-017 for text).
- **Separate results:** image results are a distinct, labelled group ("visual matches"), never mixed into document results or their ranking. Document retrieval and its evaluation baseline are untouched.
- **When it runs:** only for image-intent requests (the user asks for images, photos, screenshots or pictures, uses an image type, or asks for "similar images"). **Working default:** the image vocabulary that recognises this is added to the planner in M3 (E2 re-run required, D-058's freeze is amended for these words only).
- **Ranked, best-effort:** a visual result set is `ranked` (§5.1), never exhaustive; bulk actions need explicit picks. Labels never claim an image "contains" something.
- **Indexing:** a background lane over image files in the selected folders, after the user installs the model; resumable; image decoding has size and pixel limits like P-012.
- **Deferred:** image captioning or description, sorting images into inferred categories, face recognition.

---

## 16. OCR (D-066)

- **Part of the project** *(D-081)*: OCR and scanned-document support belong to the complete Syami product; the implementation is M8.
- **What it is:** recognising text in images (screenshots, photos of documents) and in scanned PDF pages (`no_text_layer`, D-051), so it becomes searchable.
- **Independent pipeline:** OCR does not use or require the visual model. Recognised text enters the existing extraction → chunking → embedding pipeline as text units with locators (image, or PDF page). It may share image decoding, the background lane and model management.
- **Labels:** a result found through recognised text is labelled as OCR evidence, because OCR text can be wrong. A quoted-phrase (hard) match on OCR text is literal and may miss misrecognised words; this is documented.
- **Scanned PDFs need page images.** pypdf extracts embedded images but does not render pages. Whether embedded images suffice or a renderer is needed is part of E21. **pypdfium2** is a renderer candidate. A renderer must meet D-034: PyMuPDF (AGPL) is not used unless its licensing implications are resolved by a new decision (D-081).
- **Engine** *(D-081)*: chosen by a controlled spike (E21) comparing Windows' built-in OCR, RapidOCR (ONNX) and others meeting D-034 on accuracy, speed, languages, dependencies, hardware requirements and licensing. No engine, renderer or binding enters production without E21 evidence and dependency approval (CODING_RULES §7).
- **Content state:** a file whose text came from OCR is `content_indexed` with an OCR source marker; a file where OCR found no text stays `metadata_only` with its reason.

---

## 17. Interface (D-068)

- **A conversational REPL** is the primary interface: natural language first, with inline results, previews, confirmations, progress and clarifications in one scrolling session. Not a full-screen TUI.
- **Affordances:** slash commands for status, folders and exclusions, models, undo, help and exit; structured task syntax (§2). Exact command names are fixed in M2–M4. **Fixed in M2 so far (D-090):** `/help`, `/status`, `/folders [add|remove]`, `/exclude [add|remove|on|off]`, `/scan`, `/pause`, `/resume`, `/broader`, `/more`, `/details`, `/clear`, `/quit`, plus the fast-path forms `more`, `details <n>`, a number to answer a question, and `cancel`. **Added by D-094:** `/workspaces [list|use|new|info|rename|remove]`, `/search all <words>` (and "… in all workspaces"), `/exclusions add [-w]|why <path>`; `/folders` now manages the active workspace's folders. **Added by D-095:** `/llm [status|on|off|test|unload]`.
- **One-shot mode** for scripts: search with `--json` (D-021, D-009), and **working default:** task *previews* only. Executing a task requires the interactive session in this cycle.
- **Libraries** *(D-075)*: **Rich** renders all output; **prompt_toolkit** (with wcwidth) handles the input line only (history, editing, completion, key handling), not full-screen layout.
- **Rendering requirements** *(D-077; from the owner's M1 check)*:
  - **Fits the window.** Layout adapts to the terminal width and never clips horizontally. At narrow widths, lower-priority columns are hidden before names and folders are squeezed (**working default:** match type first, then date). Each column has a stated policy: paths fold at separators and are never cut silently; dates are never cut with `…`.
  - **Details on demand.** A details view (§5.5) shows one result in full. Readability is not sacrificed: no shrinking text to fit.
  - **Previews are exact.** A preview never truncates a path, so it uses folding or the details view.
  - **Files' text is data.** Filenames and file-derived text are never interpreted as markup (they are escaped).
  - **Unicode degrades gracefully.** If the terminal cannot show a glyph, display may fall back, but identity never depends on displayed text: actions go through document ids (§5.1). A `?` in a path the user typed is never treated as part of a filename (it is invalid on Windows). Syami says the terminal may not have passed some characters, and suggests referring to the result by number.
  - **UTF-8 when redirected.** Output is UTF-8 even when redirected or piped: in M1, redirected output was cp1252 and crashed on non-Latin names.
  - **Ctrl+C.** On a typed line it clears the line; on an empty line, the first press shows a hint and the second leaves; during progress it cancels cleanly at a safe boundary, and a running task follows §10.2.
- **Conversational quality** *(D-077)*: contextual replies, natural clarification questions (§4.1), meaningful progress, actionable errors, clear previews and approval prompts, a consistent style, and correct follow-ups. Facts about safety and outcomes always come from deterministic logic (§3.4).
- **Legacy console** (`conhost.exe`): **unverified.** Rich detects it and degrades. prompt_toolkit's behaviour there has not been checked.
### 17.1 Start-up identity and the mascot *(D-089)*

- **Launch:** `syami lockin`. Start-up is non-blocking: the greeting **"Syami locked in."** and the prompt appear without waiting for any model. Only genuine notices follow (for example a missing model); counts and diagnostics belong to `/status`.
- **The mascot (Syami)** is a presentation component *(redesign, D-094)*. At start-up there is one larger, simplified dragon, true to the owner's reference: cute, smart and slightly quirky, with minimal but distinguishable expressions. During conversation there is one small mascot tied to the current response. There is no permanent footer or toolbar, no roaming, and no click or touch behaviour.
- **Expressions follow genuine activity events** published by the session (starting, idle, searching, interpreting, indexing, file operation, success, error, off-topic). The mascot never calls a service, never changes a decision, and never delays work. Hiding it changes no behaviour.
- **Layout:** one updateable region; no repeated mascot graphics in the scrollback. It must not interfere with typing, resizing or results.
- **Status words** *(D-121)*: beside the small dragon, a summary of the latest response, or "listening" when Syami waits for a request (never "ready", which could be read as indexing being complete). Background indexing is shown on its own ("indexing in the background"), also when only one line is drawn.
- **Controls:** `/mascot sleep` hides it and `/mascot wake` restores it (persistent).
- **Fallbacks:** a simpler rendering where colour or block characters are limited; no mascot for non-interactive output or `--json`.
- **Artwork:** hand-authored sprites in a replaceable format, based on the owner's reference. They are not published until ownership and licensing are confirmed.
- **Personality** stays out of factual errors, warnings, previews and confirmations (§3.4). Syami matches the user's language and register (English, Hinglish, casual Indian English).
- **Preferences and custom personality** *(D-110, D-111)*: five saved preferences (`/memory`) and an optional custom personality (a description read once by the local model into fixed, validated traits: tone, formality, expressiveness, humour, reply length, explanations, challenge, patient). Precedence for a reply: the message's own instruction, then this session's one-time instructions, then this session's personality, then the saved personality, then saved preferences, then the defaults. A session personality is never saved without an explicit yes. Both shape conversational replies only, never search, task interpretation, selection, previews, approval, execution, undo, reports or errors.

### 17.2 Workspaces, search scope and exclusions *(D-094)*

- **Onboarding:** on a first session with no index, Syami offers the entire laptop (the user's own files with safe defaults, never Windows or the whole system drive), specific folders (a native folder picker), or common locations. It shows the locations and exclusions, and indexes only after confirmation. No default leads to the whole user folder: the choice starts on specific folders, and a whole user folder or drive is flagged with its confirmation starting on No (D-121).
- **Start-up** *(D-121)*: a returning session names the restored workspace, its folders, its files by `/status`'s categories and its stage (no folders yet, not looked at yet, first look unfinished, an interrupted look being finished, reading, ready); "ready" only when the workspace has folders, every folder's look has finished and nothing waits.
- **Workspaces:**
  - Named, persistent indexes, each with one or more folder roots (recursive).
  - A folder may belong to several workspaces. Indexed data is shared, never duplicated.
  - One workspace is active, remembered and shown at start-up. `/workspaces` creates, switches, inspects and removes them.
  - Removing a workspace never touches files and never affects another workspace.
- **Search scope:** the active workspace by default. All workspaces only when asked explicitly (`/search all`, or plain words). A search is never silently broadened.
- **Exclusions:**
  - Three tiers: mandatory safety exclusions, which nothing overrides; defaults, which can be switched off; and the user's own, global or per workspace (folders, files, patterns).
  - `/exclusions` shows each rule and why a path is excluded.
- **Background indexing:**
  - Switching workspace never cancels or restarts it, and interactive requests come first.
  - Links and junctions are never followed.
  - Cloud-only files are recorded from metadata only and never downloaded.

- **Installation:** the reproducible `uv` setup stays the supported path. A standalone Windows executable is a later packaging goal that never bundles multi-gigabyte models (D-023 amended by D-068).

---

## 18. Failure and degradation

| Situation | Behaviour |
|---|---|
| LLM not installed, disabled or failed to load | Search, structured tasks and commands work; free-form requests get a reply naming the structured form; labelled |
| LLM output invalid, off-schema or ungrounded | Not executed; the user is told and can rephrase; counted in E18 |
| LLM too slow or out of memory | The turn is cancelled with a message; no partial action |
| Embedding, visual or OCR model missing | That capability is unavailable or degraded, and said so; never an empty result (QUERY_ARCHITECTURE §19) |
| Task operation fails | Per §10.3; reported; journal consistent |
| Crash during a task | Recovery at next start (§11.3) |
| Recycle not possible or not safe (no bin, disabled bin, over capacity, unreadable settings) | Refused for that item before approval, with safe alternatives (§10.4) |
| A risky or blocked file is opened from a result | Risky: warning and explicit confirmation, Show in File Explorer offered. Blocked: refused with the reason (§5.5; D-083) |
| Undo requested after recycled items left the bin | Reported as partly available or unavailable, naming the missing items; expired after 30 days (§11.2; D-085) |
| Recycling could make Windows purge older Recycle Bin items | Refused for the affected items, with the risk explained and safe alternatives offered; the source is untouched (§10.4; D-087) |
| Windows deleted an item despite the checks (no bin item reported) | Reported as a permanent deletion by Windows, never as recycled (T10) |
| LLM runtime fails to start, crashes, or a request fails | The assistant is reported unavailable or the turn is cancelled. The runtime may be restarted; search and structured tasks keep working (§13.3). |
| The terminal cannot display a character | Display falls back; identity and actions are unaffected (§17) |

Every degradation is visible to the user (PRINCIPLES 10).

---

## 19. Task-system invariants

Each is a contract test (as IMPLEMENTATION_PLAN §4), built in M4 and M6:

- **T1** No operation overwrites or replaces an existing file or folder.
- **T2** No operation permanently deletes a user's file or folder; an item that cannot be recycled is left in place.
- **T3** Nothing runs without explicit approval of the exact previewed plan.
- **T4** A source that changed since preview is never modified.
- **T5** A cross-volume move removes the source only after the destination is verified and the source is unchanged.
- **T6** Every operation is journaled as started before the filesystem is touched.
- **T7** After a crash at any step, recovery converges to a reported state with no data lost.
- **T8** Bulk actions act only on complete selections or explicit picks; a ranked set is never acted on in bulk.
- **T9** The LLM cannot cause an operation that the same request in structured syntax could not: everything passes the same validation.
- **T10** *(D-071)* A recycle is reported as recycled only when the shell reported a Recycle Bin item. A removal without one is recorded and reported as a permanent deletion by Windows. A recycle with a known risk (§10.4) never runs without the user's explicit approval of a safe alternative; one that risks purging older bin items is refused (D-087).

---

## 20. Open items affecting this contract

In results.md, "Open questions"; each names the milestone that needs it.
- **Resolved by M1 decisions (2026-12-03):** O-020 (D-072), O-022 (D-074, policy), O-023 (D-075), O-024 (D-071).
- **Resolved by the owner's M1 review (2026-12-04):** O-021 (D-078), O-029 (D-083, §5.5), O-030 (D-084, §14), O-031 (D-085, §11.2), O-032 (D-086), O-033 (D-087, §10.4).
- **Resolved in part (2026-12-04); the remainder is open:**
  - O-025 (D-079): an explicitly named folder outside the selection (§8.7), and whether an existing destination folder is used (§7.2);
  - O-026 (D-080): the visual model, from E20 (§15);
  - O-027 (D-081): the OCR engine and renderer, from E21 (§16);
  - O-028 (D-082): the thresholds still proposed in EVALUATION §3.3.
- **Parameters still to be measured:** the Recycle Bin safety margin (E19, §10.4) and the LLM idle-unload timeout (E22, §14).
- **To be fixed in M3 for review:** the risky and blocked lists for opening files (§5.5).
