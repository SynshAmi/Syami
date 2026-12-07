# Syami

A local-first assistant for the files on your Windows computer. You talk to it in a terminal:

- it **finds files** from whatever you remember: words inside them, what they're about, part of the name, the type, folder or dates, the text in a screenshot or scanned PDF, or what a photo shows;
- it **organises them**: move, copy, rename, create folders, sort a folder, batch rename, find duplicates, clean up, delete to the Recycle Bin;
- every change is **previewed first**, happens only after you type `yes`, is journaled, and can be **undone**.

Nothing leaves your computer. There is no cloud service, no account and no telemetry. The AI models run locally.

## The problem

People remember files by fragments ("the Kalman filter notes", "that invoice screenshot"), not by exact names and folders. Built-in search matches names well and meaning poorly. Cloud assistants understand meaning only by uploading your files. Syami brings meaning-aware search and safe organising to your own machine, and treats every file change as something to show, confirm, record and be able to reverse.

## What a session looks like

From a real run on a disposable folder (output shortened):

```text
› notes about kalman filters
R1 · Validation · 34 results
 #   Name                          Folder                             Type   Modified     Match
 1   kalman_filter_notes (1).txt   Syami_ReadinessCheck › Downloads   txt    2026-12-07   name, content
 2   kalman_filter_notes.txt       Syami_ReadinessCheck › Notes       txt    2026-12-07   name, content

› files modified today
Understood: modified 2026-12-07 to 2026-12-07 ("today")

› move C:\…\Notes\grocery_list.txt to C:\…\Archive
Preview · Move 1 item to C:\…\Archive
1  create folder  Archive
2  move           grocery_list.txt  …\Notes\grocery_list.txt → …\Archive\grocery_list.txt
Type yes to do exactly this, or no. Anything else cancels it.
› yes
Task 1 · done
› /undo
```

## Capabilities

- **Hybrid search** over the folders you choose: keywords, meaning and file details, with every result labelled with why it matched (name, content, OCR text, details) and the matching passage. Vague requests get a clarifying question.
- **Content extraction** for 144 file extensions: PDF, Word, PowerPoint, Excel, OpenDocument, text and Markdown, source code, configuration, HTML, RTF, e-mail, EPUB, notebooks.
- **OCR** of screenshots, photos of documents and scanned PDFs with Windows' built-in OCR. Nothing to install.
- **Visual search** (optional model): `photos of a beach`, `similar to 3`.
- **File tasks:** create folder, copy, move, rename, delete (always to the Recycle Bin), move across drives (copy, verify, recycle the original). Preview, explicit `yes`, journal, crash recovery, `/undo`, `/history`.
- **Organising:** sort by type, extension, year, month or size; batch rename; exact duplicates; guided clean-up.
- **Workspaces:** named sets of folders, indexed in the background while you work.
- **Optional local language model** (Qwen3.5 4B via llama.cpp): free-form and Hinglish requests, style preferences and custom personalities, short general-knowledge answers. Everything it proposes goes through the same checks and preview.

## Architecture at a glance

```text
interface (terminal REPL, --json)  →  session (deterministic router, optional LLM interpreter)
   →  search (planner → hybrid retrieval → SQLite admission → RRF ranking → evidence)
   →  file tasks (preview → yes → journaled execution → recovery → undo)
background lane: scan → extract (isolated process) → chunk → embed → LanceDB; reconcile; encode images
SQLite = the authority  ·  LanceDB = derived, rebuildable  ·  models verified by SHA-256
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/TECHNICAL_OVERVIEW.md](docs/TECHNICAL_OVERVIEW.md).

## Technology

Python 3.12 with uv (pinned `uv.lock`) · SQLite · LanceDB (vectors and full-text) · sentence-transformers with all-MiniLM-L6-v2 and CLIP ViT-B/32 (LAION-2B weights) · Windows.Media.Ocr · llama.cpp `llama-server` with Qwen3.5 4B Q4_K_M · Rich and prompt_toolkit · pytest and pyrefly.

## Platform and requirements

- Windows 10 or 11, 64-bit; Python 3.12; [uv](https://docs.astral.sh/uv/).
- About 2 GB of disk for the environment and search model; 0.6 GB more for visual search, 2.6 GB more for the language model.
- 8 GB of RAM without the language model; about 3 GB more free with it. CPU only is fine; no GPU required.
- A network connection once, for installation and model downloads.

## Get started

In PowerShell, from the repository folder:

```powershell
uv sync --frozen
.venv\Scripts\python -m syami.infrastructure.embedding --download
.\syami.cmd
```

Or double-click `syami.cmd`. The first start asks which folders to index, then indexes them in the background. Type what you remember about a file; `/help` lists everything; `/quit` leaves.

- Installation, optional models, data locations, troubleshooting, uninstalling: **[docs/SETUP.md](docs/SETUP.md)**
- Using Syami, step by step: **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)**

## Safety model

- Never deletes permanently and never overwrites. A name collision stops the task.
- Deleting and cross-drive moves work only on **NTFS fixed drives**. Syami refuses when the Recycle Bin is off, too small for the item, or would be left with less than max(5 % of its capacity, 50 MB), because Windows would then silently purge older items (validated in experiment E19, D-106). It never empties the bin.
- If anything changes between the preview and your `yes`, the approval is void and a fresh preview is shown.
- Every step is journaled before it happens; interrupted tasks are resolved at the next start; undo works for 30 days while nothing has taken an item's place.

## Current limitations

- Windows only; terminal interface only; no installer or standalone executable (source plus `uv sync --frozen`).
- Search quality is measured on a synthetic development set, not on a held-out test split or real users' files.
- Files Syami can't read (unsupported or damaged) are found by name with `name:` or the exact name, not by topic words.
- The first indexing of a large folder needs the session left open for a while.
- The language model is on by default above 8 GB of RAM (D-117). It can misread a request (its gate, D-102, failed on refinements read as tasks; guards keep those as searches, and nothing changes without `yes`). On CPU it takes a few seconds per request, and 20–40 s for the first.
- Visual matches are ranked, not a verified list. OCR can misread, and scanned PDFs are read for their first 50 pages.
- Recycle Bin safety was validated on one NTFS volume with the default bin size. The GPU (Vulkan) engine is unverified.

## Documentation

| Read | For |
|---|---|
| [docs/SETUP.md](docs/SETUP.md) | Installation, models, configuration, data, troubleshooting, uninstall |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Using Syami |
| [docs/TECHNICAL_OVERVIEW.md](docs/TECHNICAL_OVERVIEW.md) | How it works and why, for demos and discussions |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, data flows, persistence and safety-critical paths; a map of every document |
| [docs/PRODUCT.md](docs/PRODUCT.md), [docs/ROADMAP.md](docs/ROADMAP.md) | Scope; what is built and what is open |
| [docs/results.md](docs/results.md) | Every decision and experiment result |
| [docs/QUERY_ARCHITECTURE.md](docs/QUERY_ARCHITECTURE.md), [docs/ASSISTANT_TASKS_MODELS.md](docs/ASSISTANT_TASKS_MODELS.md) | The search contract; the assistant, file-task and model contract |
| [docs/EVALUATION.md](docs/EVALUATION.md), [docs/PRINCIPLES.md](docs/PRINCIPLES.md), [docs/CODING_RULES.md](docs/CODING_RULES.md) | Evaluation; principles; rules for contributors |

## Development checks

```powershell
.venv\Scripts\python -m pytest -q     # the test suite
.venv\Scripts\pyrefly check           # type check (55 known errors, none in src/)
```
