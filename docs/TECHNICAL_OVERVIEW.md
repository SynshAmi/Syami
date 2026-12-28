# Syami: Technical Overview

An explanation of how Syami works and why it is built this way, for demonstrations, interviews and design discussions. Module paths are relative to `src/syami/`. D-, E- and P-numbers refer to the project's internal decision log, which is not published.

---

## 1. Problem statement and design philosophy

People remember files by fragments: "the notes about Kalman filters", "that invoice screenshot", "the PDF from last month". Windows search matches names well and meaning poorly. Cloud assistants can understand meaning, but only by uploading your files. Syami's goal is meaning-aware search and safe organising, **entirely on the user's computer**.

The principles that shaped every decision:

- **Local only.** No cloud, no account, no telemetry. The network is used by explicit download commands, and by the update check, which reads one small file from GitHub and can be turned off.
- **Evidence over assumption.** Ranking constants, safety margins and model choices come from measured experiments (E-numbers), and each decision records its evidence.
- **Deterministic where it matters.** Search planning, ranking, file-task planning and validation are plain code: the same input gives the same output. The language model is an optional reader of requests, never the authority.
- **Safe failure.** A file change happens only after a preview and an explicit `yes`. It is journaled before it happens and can be undone. Anything uncertain is refused rather than guessed.
- **Visible degradation.** If a model is missing, Syami still works and says what is limited.

## 2. Overall architecture

Four layers, with dependencies pointing inward:

```text
interface/        terminal REPL, desktop window, --json output, onboarding    (no logic)
application/      session, search, indexing, documents, tasks, interpreter,  (orchestration)
                  preferences, personality, models, llm
domain/           pure types and functions: QueryPlan, Request, task specs   (no I/O)
infrastructure/   SQLite, LanceDB, filesystem, extraction, embedding, OCR,   (all I/O)
                  vision, llama-server, Recycle Bin, model store
```

One process per session (`syami lockin`). `SessionCoordinator` (`application/session/coordinator.py`) owns the session. It loads the embedding model on a thread, so the prompt appears at once. It runs a **background lane** (`session/lane.py`) that scans, maintains the index, processes documents, reconciles and encodes images, and it turns every typed line into a typed outcome for the interface to render.

Two stores: **SQLite is authoritative**, and **LanceDB is derived** (section 4).

A turn, in one picture:

```text
"move 1-3 to D:\Archive"
   → router.py (deterministic: command? reference? task verb? else search)
   → [optional] Interpreter (local LLM reads free-form text → JSON → validated → same Request)
   → SessionCoordinator.handle(Request)
        search → SearchCoordinator      task → TaskService.preview → "yes" → TaskService.execute
   → typed outcome → interface/render.py
```

## 3. Filesystem discovery and indexing

`application/indexing.py` with `infrastructure/filesystem/scanner.py`:

- The **scanner** walks each scanned folder. It never follows links or junctions (a junction loop would recurse forever), visits each folder once by volume and file index, and never opens cloud-only OneDrive placeholders (metadata comes from the directory listing, so nothing is downloaded).
- **Exclusions** (`application/exclusion/policy.py`, `ExclusionPolicy`) apply at three tiers: mandatory (system, application data, credentials, Syami's own data), defaults (`.git`, `node_modules`, build output…) and the user's own. Every skip is counted per rule, so nothing disappears silently. The first start can add workspace-only exclusions, saved in one transaction with the workspace, so no scan sees it without them. Saving a rule also hides, in the same SQLite transaction, the indexed files no workspace needs any more (`hide_excluded`); every search, claim and publication ignores hidden rows, and the reconciler deletes their rows (LanceDB marks them deleted; the bytes leave the disk when compaction rewrites the data file: when rows added later are merged into it, or once about a tenth of its rows are deleted; until then they stay). Preparation asks again just before it opens a file (extracted ahead, hashed again or decoded as a picture), and before each group of passages is embedded, so a rule saved meanwhile, also by another window, stops all but the files already open. Each append to the index checks once more while holding SQLite's write lock (`index_write`), which saving a rule needs too: a rule is saved either before that check or after the append, so nothing new of a file is written once the rule that leaves it out is saved. A running duplicate search or clean-up compares the rules' generation before opening each file and, if it changed, judges its whole result again before returning it. The rules carry a generation number, so a scan in another window that started under the old rules applies the new ones before its next commit.
- **Every file gets a SQLite row** (D-018): name, type, size, dates and a Windows **file identity** (volume serial plus file index). Only content-indexed types are queued for reading. The scan reads no file contents (S5): a new file, or one whose size, date or identity changed, is queued without a hash; processing hashes it (SHA-256, `filesystem/hasher.py`) and keeps the existing search data, without re-reading, when the bytes are the ones already indexed.
- **Moves are detected, not re-indexed:** after the walk, a vanished row and a new row with the same file identity are one moved file. The content hash is used only for confirmed-absent rows with a unique match. A copy never steals the original's identity.
- **Deletion is conservative:** a row is deleted only when its absence is confirmed (the path is gone and no scan error covers it). Anything uncertain is kept and reported.
- Scans commit in batches with **checkpoints**, so closing stops at a safe point (leaving asks first while files are being prepared, and "yes" hands the rest to `interface/background.py`, a process without a window that takes `index.lock`, finishes and ends). A single step can't be interrupted part-way (hashing one file, one embedding call, one index write), so closing waits at most 30 s for it; past that the process ends as in a crash, and start-up recovery releases the claims, finishes or removes the journalled batch, and the files are prepared again. A folder's sweep keeps its folders still to visit in SQLite (`scan_frontier`), so after a stop or a crash it **resumes** without listing finished folders again; a folder is marked done only with all its files, and absence is judged only when the whole sweep ends. A resumed sweep is followed by a fresh one that revalidates what was listed before the interruption.
- The lane's cycle is a **fair loop**: reading files already found and sweeping folders take turns in bounded slices (about 20 s each), and folders take turns, so neither a long sweep nor a long queue holds the other back.
- The **active workspace goes first**, with a guaranteed share for the rest: its files are read first, but every fourth claim takes other workspaces' files first; a sweep lists the workspace's folders (and the way down to them) first; its folders get the first sweep turn. `/status` counts each file once (by contents, by details, unsupported, waiting, couldn't be read), shows folders still being looked through or due a recheck beside those counts, and estimates the time left only from the measured recent pace. An empty search says when files there are still being read or found.
- **Workspaces** (`application/workspaces.py`) are named sets of roots. Scanning covers the smallest non-overlapping set of folders (`sync_scan_scopes`), so a file in two workspaces is indexed once.

*Example:* you move `report.pdf` from Downloads to Archive. The next scan sees a row missing in Downloads and a new path in Archive with the same file identity. It updates the path; no re-extraction, no re-embedding.

## 4. SQLite as the authoritative store

`infrastructure/database/` (`db.py`, `migrations.py`, auto-migrated at start-up).

SQLite holds everything that must be true: documents and their lifecycle (`processing_status`, `content_state`, `deleted_at`), workspaces, exclusions, the index registry, the **task journal**, and image vectors. (Preferences and their learning counts live in `settings.json`.)

Why SQLite is authoritative and LanceDB is not (D-016):

- SQLite has transactions and `synchronous = FULL` for the journal. A crash can always be resolved from it.
- LanceDB is updated after SQLite on a best-effort basis. Failures leave a tombstone or a `vector_sync_pending` flag.
- **Admission** (`application/search/admission.py`): every candidate LanceDB returns is checked against SQLite. The document must exist and not be deleted, the row must be the document's live version, chunk rows must match the file's current content hash, and hard filters (type, date, folder) are evaluated on SQLite's values. A stale vector can therefore never produce a wrong result.
- **Reconciliation** (`application/reconciliation.py`) repairs LanceDB from SQLite: finishes tombstones, re-projects renamed files, removes orphans and retires leftover versions.
- **Rebuild** (`application/index_rebuild.py`) can build a new index in its own folder while the old one keeps serving, then switch in one SQLite transaction.

## 5. Document extraction and structure-aware chunking

- **Extraction** (`infrastructure/documents/`): one processor per format family (`pdf_processor.py`, `docx_processor.py`, `pptx_processor.py`, `spreadsheets.py`, `odf.py`, `epub.py`, `markup.py`, `text_processor.py`, `image_ocr.py`…), registered in `registry.py`. Together they cover 144 extensions. No Office, Java or web service is needed.
- **Isolation** (`infrastructure/documents/isolation.py`, `IsolatedExtractor`): parsers for untrusted files can hang or crash, so extraction runs in a long-lived **child process** with a per-file time limit. On a timeout or crash the child is killed and replaced. One bad file never stops indexing. Size and decompression limits (`limits.py`) bound the inputs.
- **Stepping back** (`infrastructure/runtime/pace.py`): reading uses fewer processes and cores while the computer is in use, on battery or short of memory, and all of them when the user is away or chose Fast. Embedding for reading runs in a **helper process** (`infrastructure/embedding/background.py`) at low priority, so it never holds up the window or a search. A file whose text takes longer than 8 seconds is read alongside the others (`documents/worker.py`).
- **Outcomes** are explicit: a file with no text becomes `metadata_only` with a reason (`no_text`, `encrypted`, `too_large`…). A failure is retried with backoff (5 attempts, 5 min × 2ⁿ, P-010).
- **Chunking** (`application/documents/chunker.py`, `DocumentChunker`) follows the document's structure: one chunk per slide, one per PDF page, merged paragraphs for Word and EPUB, merged lines for text and code, row groups for spreadsheets. Chunks are measured with the embedding model's own tokenizer: target 200 tokens, never above the model's 256-token window, with a 40-token overlap of whole sentences. Structure keeps a passage meaningful ("slide 4"), and the token limit guarantees nothing is silently truncated.
- **OCR** (`infrastructure/ocr/windows_ocr.py`): Windows.Media.Ocr through the WinRT bindings reads images and scanned PDFs (first 50 pages). The recognised text becomes an `ocr` unit that flows through the same chunk → embed → search path.

The orchestration is `DocumentProcessingService` (`documents/processing.py`), scheduled by `DocumentProcessingScheduler` (`documents/scheduler.py`) inside the background lane.

## 6. Embedding generation and LanceDB

- **Model:** `all-MiniLM-L6-v2` (384 dimensions, Apache-2.0) computed with numpy from the published model files (`infrastructure/embedding/transformer.py`, used by `SentenceTransformerEmbedder` in `embedder.py`; CLIP uses the same code). Until 2026-12-25 this went through sentence-transformers and PyTorch; the vectors are the same to about one part in a million (`tests/unit/test_transformer.py`), so existing indexes stay valid, while the installation is 0.7 GB smaller, an open Syami takes 0.2 instead of 0.5 GB of memory and the first search after starting is answered in about 2 seconds instead of 14. It is small enough to embed thousands of chunks on a laptop CPU, and was validated in E16 (P-006). It loads **offline only**: the hub is never contacted. The only downloading code is the explicit `--download` command.
- **Reuse** (D-053): when a file is re-processed, chunks whose text is unchanged reuse their stored vectors, so editing one paragraph re-embeds one chunk.
- **LanceDB** (`infrastructure/vector/lancedb_store.py`, `LanceDBVectorStore`) is an embedded, file-based vector database, so there is no server to run. It has two tables with explicit schemas:
  - `chunks`: chunk text and vector, with a **full-text index** on the text;
  - `documents`: one filename row per file (`filename_text` and its vector), with a full-text index.
- New rows are written **before** old ones are retired (D-052), and each row carries a version. A crash between the two steps leaves only the live version admissible.
- **Storage safety (Group 0):** a write never compacts or re-indexes. Compaction and full-text updates run only as maintenance: after every 250 published documents (`application/documents/upkeep.py`) and in reconciliation, with the 1-hour snapshot retention. Rows written since the last full-text update are still searched. Every write that grows storage first asks the data folder's free-space guard (`infrastructure/runtime/disk_space.py`; reserve 10 GB by default): below the reserve, indexing pauses with its reason in `/status`, and nothing new becomes live. Large first indexes still write one LanceDB commit per document until Group 1 batches publication.
- **Images** (`application/images.py`): CLIP ViT-B/32 (LAION-2B, MIT) vectors are kept in their own SQLite table, valid only while size and modification time match. Visual search is a brute-force cosine scan (fast enough for personal folders), and results are always labelled "visual matches".

## 7. Hybrid retrieval and deterministic ranking

`application/search/execution.py` (`SearchCoordinator`) and `ranking.py`:

1. The plan's **mode** selects the path:
   - **identity** (an exact name or path) → SQLite lookup;
   - **metadata-only** ("csv files", "files modified today") → SQLite candidates in a stated order;
   - **topical** → identity plus **four channels**: filename full-text, filename vector, content full-text, content vector.
2. **Hard constraints** (a quoted phrase, a stated type or date) filter every channel. "Strict-preferred" constraints also run a strict lane, merged before fusion.
3. **Admission** against SQLite (section 4), and quoted phrases are verified in the stored text.
4. **Ranking** (pure, no randomness):
   - a document's rank in a content channel comes from its best chunk (MaxP);
   - channels are fused by **reciprocal-rank fusion** (k = 60, equal weights), normalised to [0, 1]; raw scores from different channels are never added together;
   - a small capped adjustment for soft constraints (+0.05 / −0.02);
   - deterministic tie-breaks.
5. **Names** (`names.py`): the words typed are also compared with the words of each file and folder name, joined or apart ("per vehicle" and `pervehicle27`), and in singular or plural; the folders between a workspace's folder and a file count, the ones above it don't.
6. **Hydration** from SQLite, and **labels** (`labels.py`): every result carries its evidence, such as "the filename matches the query words" or "a passage is close in meaning", plus the matching passage.

Why hybrid: words find exact terms ("invoice 4471"), vectors find meaning ("notes about state estimation" → Kalman notes), and filenames matter on their own. RRF combines rankings without calibrating incompatible scores.

## 8. Query planning and search evidence

`application/search/planning/planner.py` (`QueryPlanner`, "planner v2") turns text into a `QueryPlan` (`domain/query_plan.py`) **deterministically**, in stages:

- command prefixes ("find me");
- operators (`type:`, `folder:`, `created:`, `modified:`, `size:`, `name:`);
- quoted phrases;
- identity probes (paths, file names with extensions);
- sort requests;
- dates (`dates.py`: "last month", "2024", "today");
- sizes, folders and type cues (`vocabulary.py`).

Each cue is classified on two axes: how it is interpreted and how restrictive it is (D-004). If a cue is genuinely ambiguous ("recent"), the plan carries a **clarification** question instead of guessing (D-009). The plan is shown back ("Understood: modified 2026-12-07 to 2026-12-07 ("today")"), and `/broader` relaxes what can be relaxed.

*Example:* "pdfs about transformers from last month" gives the topic "transformers", type `.pdf` (strict-preferred), and a created-date range for last month. Retrieval then runs the topical channels under those constraints.

## 9. Assistant architecture and LLM boundaries

Three ways in, one way through:

- **Router** (`application/session/router.py`): deterministic and deliberately small. It recognises commands, answers to a pending question, references to results, a few conversational forms, and file-task verbs. Everything else is a search.
- **Everyday wordings** (`application/tasks/everyday.py`) are rewritten before the parser sees them, never guessed: "sort this workspace" becomes its folder's path, "everything except X" an instruction and a test for what stays. **Pointing words** (`session/pointing.py`) decide which files "these" and "here" are: the attached ones, else the selected ones, else the open tab; a search then stays inside them (`SessionCoordinator.only`).
- **Task syntax** (`application/tasks/syntax.py`) parses structured requests ("sort X by type", "add prefix 2024- to 1-5"). **References** (`session/references.py`) resolve "1-3", "R2.4", "the first three from R1" against result sets. "All" applies only to a *complete* list, never to a ranked search.
- **Interpreter** (`application/interpreter/interpreter.py`) runs when the language model is on and the line is free-form. It sends versioned prompts (`interpreter/prompts/*.md`) to a local model with a **JSON schema** as the response format, at temperature 0. The output is a *proposal*, validated deterministically:
  - search text must come from the user's own words;
  - item numbers must exist;
  - a task is only *recognised*: Syami re-reads the user's own words with the deterministic task parser and shows "Read as: …";
  - a structural guard keeps refinements of a search as searches (D-109).
- **Runtime** (`application/llm/runtime.py`, `LLMRuntime`; `infrastructure/llm/llama_server.py`, `LlamaServer`): llama.cpp's `llama-server` (pinned build b12774) as a child process. It starts suspended inside a kill-on-close **Job Object**, listens on `127.0.0.1` only with a random per-start API key, loads on demand (4,096-token context) and unloads after 10 idle minutes. It is on by default above 8 GB of RAM (D-117), and checks memory before loading.
- **Model:** Qwen3.5 4B, Q4_K_M quantisation (Apache-2.0), chosen in E17 for its quality and memory trade-off on 8–16 GB laptops.

**The boundary:** the model never executes anything, never sees file contents, and never decides what a task does. Everything it proposes becomes the same `Request` that typed commands produce, and goes through the same preview and `yes`. Syami never runs generated shell or PowerShell (D-088). Without the model, every capability except free-form wording still works.

## 10. Personality and preference learning

- **Preferences** (`application/preferences.py`): five fixed keys with closed values (`reply_length`, `humour`, `explanations`, `language`, `organise_by`), stored in `settings.json` with their source (stated, confirmed or inferred). No free text and no personal details. `read_instructions` recognises "from now on, keep it short" deterministically, and the model can also read style instructions, which are validated against the same closed set.
- **Precedence:** this message, then this session's instructions, then saved values, then defaults (`effective`). They change only conversational replies and the default sort key. Previews, confirmations and errors are byte-for-byte fixed, and tests enforce this.
- **Learning** (D-113, D-114) records **counts only**, never text:
  - medium evidence (5 instructions across 2+ sessions, or 3 of the last 5 sorts) → a suggestion, shown as the command to run;
  - high evidence (8 across 3+ sessions with no conflict, or 4 of the last 5 sorts across 3+ sessions) → saved as "learned from use", with a notice and an undo hint;
  - language is never saved automatically, and undone sorts don't count.
- **Personality** (`application/personality.py`): "act like a strict mentor" is read **once** by the model into a profile of fixed traits (tone, formality, expressiveness, humour, length, explanations, challenge, patience). The profile, not the description, shapes later replies. It lasts for the session; saving it needs a yes.
- Writes go through `infrastructure/runtime/settings_file.py`, which never overwrites a `settings.json` it cannot read.

## 11. File-operation lifecycle and safety mechanisms

`application/tasks/` with `infrastructure/filesystem/operations.py` and `recycle_bin.py`:

```text
TaskSpec → selection (items re-read from SQLite, identity checked)
  → planning.build_preview(): operations from 4 primitives (create folder, move/rename, copy, recycle)
       never overwrite · Windows names and lengths · protected locations · no links
  → Preview shown → user types "yes"
  → TaskService.execute(): re-plan; if anything differs, the approval is void → fresh preview
  → Executor: per operation: recheck preconditions → journal state (fsync) → act → journal result
  → report from the journal → targeted rescan → undo offered
```

Key mechanisms:

- **Journal** (`journal.py`): every state change is committed *before* the filesystem step. Transitions are compare-and-set, and each approval token is unique, so an approval can never run twice.
- **Recovery** (`recovery.py`): at start-up, before any request, every operation left in flight is resolved from the disk (done or not done). Syami's own temporary copies are removed.
- **Copies** are written to an exclusive temporary file, fsynced, verified by SHA-256 against the source digest, then published without replacing anything. A move to another drive is copy → verify → recycle the original.
- **Recycle Bin** (`WindowsRecycleBin`): only on NTFS fixed drives.
  - *Pre-check:* the bin must be enabled, the item must fit, and the bin must keep at least max(5 % of capacity, 50 MB) free, because otherwise Windows silently purges older items (margin measured in E19, D-106).
  - *During:* a shell progress sink aborts any item Windows won't recycle.
  - *Post-check:* the bin must have grown by exactly that item.
  - Syami never empties the bin.
- **Whole things stay whole** (`planning.py`, `application/programs.py`): files inside a program's folder are left out of changes that describe their files, a saved web page and its folder are one item, and files left out of a plan by hand (`TaskSpec.without`) make a new preview with its own token, so the yes always belongs to the plan on screen.
- **Undo** (`undo.py`) is itself a task: previewed, approved and journaled, applying inverses in reverse order, each with its own preconditions (for example, "the item is unchanged where the task put it, and its old place is free").
- **Session lock:** one process at a time may run tasks (`tasks.lock`, an OS file lock).
- **Stale references:** acting on a result whose file moved or changed is refused ("R2.1 is no longer the file that was listed").

## 12. Local model management and privacy

- **Catalog** (`application/models/catalog.json`): each model or engine has its licence, source, size and a **SHA-256 per file**.
- **Store** (`infrastructure/models/store.py`, `ModelStore`): `syami models import <id> [path]` copies from a local source (the Hugging Face cache, Ollama's store, a folder) into staging, hashing while copying. Only a full match is renamed into place and recorded in `manifest.json`. `syami models verify` re-checks, and marks a damaged model so nothing uses it.
- **One-step installs** (`application/models/installer.py`): each piece comes from Syami's store, Ollama's store, the Hugging Face cache or a download, in that order. The language model's file is downloaded from Syami's v1.0.0 release in two parts (GitHub's limit is 2 GiB a file), joined and checked against the one pinned SHA-256. Ollama's file, named by its SHA-256, is hard-linked when the drive allows it (nothing in the store is ever written to), else copied. Pieces are independent: `InstallIncomplete` lists what was installed and why the rest wasn't.
- **Downloads** (`infrastructure/models/download.py`): resumable, retried, certificates checked against `certifi` only (D-076), size and SHA-256 checked. The real cause of a failure is shown and logged (`failure_reason`), without local paths.
- **Own copy and shared copy:** the store is where a model belongs. A complete copy of the pinned revision in the Hugging Face cache is supported as a fallback: it is only read, works the same and is shown as "ready" with its source, but Syami hasn't checked its hashes and another program can remove it. `setup.cmd` and `/models install search` add Syami's own copy and leave that one alone. Any other revision, or an incomplete one, counts as not installed.
- **No implicit network:** the embedder and CLIP load with the hub offline. Apart from the update check (one small file, nothing sent), the only network use is explicit download commands that the user runs.
- **Privacy in logs** (D-023): no document text, queries, conversations, prompts or full private paths. Conversations and searches are never stored, in the terminal or the desktop window (decided again for the window on 2026-12-24). Result sets live in memory for the session only.

## 13. Technology choices and why

| Choice | Why |
|---|---|
| Python 3.12 + uv with `uv.lock` | Fast iteration, the ML ecosystem, and exactly reproducible installs (`uv sync --frozen`) |
| SQLite | Embedded, transactional, durable: the right authority for file state and the journal |
| LanceDB | Embedded vector store with full-text search in the same files: no server, rebuildable |
| all-MiniLM-L6-v2 | Small and fast on CPU; good enough on the E16 baseline; permissive licence |
| CLIP ViT-B/32 (LAION-2B) | Standard text-to-image model; MIT licence; CPU-feasible |
| Windows.Media.Ocr | Built into Windows: nothing to install or download |
| Qwen3.5 4B Q4_K_M + llama.cpp | Best measured quality for 8–16 GB laptops (E17); Apache-2.0 and MIT; CPU or Vulkan GPU |
| Child processes (extraction, llama-server) | Isolation: a hostile file or a model crash cannot take the session down |
| Rich + prompt_toolkit | A capable terminal UI with Unicode-safe rendering (`SafeConsole` strips control and bidi characters) |
| pytest, pyrefly | Over 2,800 tests including crash-point and real-Recycle-Bin suites; static types |

## 14. Current limitations and future possibilities

Limitations (see also README):

- Windows only. The two interfaces, terminal and desktop window, install from ZIP packages that are not digitally signed; there is no standalone executable.
- Search quality is measured on a synthetic development set, not a held-out test split or real users' files (E16 test split, E12 pending).
- Files that cannot be read (unsupported or damaged) are found by their name only: words of the name, `name:` or the exact name (D-122); their contents are not searched.
- The first indexing of a large folder needs the session left open (a scan of about 10,000 files took about 90 s before reading starts).
- The language model's gate (D-102) failed on refinements read as tasks. Guards keep those as searches, and nothing can change without a yes, but the model can still misread. CPU answers take seconds, and the first one 20–40 s.
- Recycle Bin safety is validated on one NTFS volume with the default bin size.
- The GPU (Vulkan) engine has not been verified on real hardware.

Possible next steps (not in scope now): signed packages, an evaluation on real files, GPU verification, and more languages for OCR and conversation.
