# Setup

How to install Syami on a Windows computer and run it offline. Later in M2 ([ROADMAP.md](ROADMAP.md)) the model download moves into Syami's model manager, with a consent step (ASSISTANT_TASKS_MODELS §13); the download command below is the current, interim route.

## Requirements

- Windows 10 or 11.
- Python 3.12.
- [uv](https://docs.astral.sh/uv/) (developed with 0.13).
- About 1.3 GB of disk for the environment (mostly PyTorch, CPU build) and 90 MB for the embedding model.

## Install (needs a network connection once)

From the repository folder:

```text
uv sync
.venv\Scripts\python -m syami.infrastructure.embedding --download
```

1. **`uv sync`** installs the exact versions in `uv.lock`; `pyproject.toml` pins every package (D-038).
   - Runtime: the embedding model's stack, LanceDB, the document readers (pypdf, python-docx, python-pptx, openpyxl, xlrd, defusedxml; FORMAT_AUDIT.md §5), and the terminal stack (rich, prompt_toolkit, wcwidth; D-075).
   - It also installs the `syami` command into the environment (`.venv\Scripts\syami.exe`).
   - Dev group (installed by default): pytest, pyrefly, and the `.xls` test-fixture writer xlwt.
   - `uv sync --no-dev` installs the runtime only.
2. **The model download** fetches `all-MiniLM-L6-v2` into the local model cache. It is the only step in Syami that uses the network (D-057); nothing downloads it implicitly.

## Use

```text
.venv\Scripts\syami lockin                           # start a session (Windows Terminal recommended)
.venv\Scripts\syami search pdfs about kalman --json  # search once, for scripts
```

In a session:
- type what you remember about a file to search; `more` pages, `details <n>` shows one result in full;
- `/folders add <path>` adds a folder and indexes it in the background; `/status` shows progress;
- `/help` lists everything; `/quit` (or Ctrl+C twice on an empty line) leaves.

The greeting appears at once. The search model loads in the background, so the first search of a session can take a few seconds longer. Requests are not saved: input history lasts for the session only.

**Results and file tasks:**
- results get a handle (R1, R2, …); refer to them by number: `open 2`, `details R1.3`, `show 1 in explorer`, `only the pdfs in R2`, `exclude 3`;
- "show me all images in Downloads" (or `/list images in Downloads`) makes a **complete list**: every indexed file matching those details. A normal search is ranked (best matches first), so "all"/"them" works only on complete lists; on a search, pick by number;
- `move 1-3 to D:\Archive`, `copy them to Documents`, `rename 2 to notes-2024.pdf`, `create folder D:\Projects\Thesis`: Syami shows a preview and does nothing until you type `yes`;
- `/undo` reverses the latest task (also previewed), `/history` lists tasks (kept 30 days);
- `delete 2` (or `recycle`) sends items to the Recycle Bin, never deletes permanently; `move 1 to D:\Archive` on another drive copies, verifies, then recycles the original. Both work only on **NTFS fixed (internal) drives**. Syami refuses, before changing anything, when the drive is removable, network, optical or not NTFS (ReFS, exFAT, FAT), when the bin is turned off or its size cannot be read, when an item is too large for the bin, or when the bin would be left with less than max(5 % of its capacity, 50 MB) of room (Windows would otherwise remove older items). It never empties the Recycle Bin or makes room in it; free space yourself if it is too full. After each item Syami checks that the bin grew by exactly that item; if not, it stops and says so. `/undo` restores recycled items from the bin.

**Organising** (each one is previewed and needs `yes`; `/undo` reverses it):
- `sort Downloads by type` (also by extension, year, month, size; `sort R2 by year into D:\Photos` for picked results): files go into subfolders; subfolders, hidden and system files are left alone;
- `add prefix 2024- to 1-5`, `add suffix _final to R2`, `replace IMG with Trip in R3`, `number R3 as Goa`, `add date to 1-3`: extensions are kept; a name that already exists stops the task (Syami never replaces files and does not do swaps);
- `find duplicates [in <folder>]`: identical files by content; the oldest copy is kept and the others become a list (`move all of R5 to D:\Duplicates`);
- `clean up [<folder>]`: lists of large (100 MB+), old (untouched for 2 years) and duplicate files to act on; other thresholds with `/list files larger than 500 MB`.

**Text in images (OCR)** needs nothing extra: Windows' built-in OCR reads screenshots, photos of documents and scanned PDFs during indexing, with the Windows languages installed (Settings → Time & language). Matches show "OCR text"; recognition can make mistakes. A scanned PDF is read from its page images (first 50 pages).

## Optional: visual search

Find photos by what is in them: `photos of a beach`, `pictures with dogs`, `/visual <description>`, `similar to 3`. It uses CLIP ViT-B/32 (LAION-2B, MIT licence, about 609 MB), downloaded once and then verified:

```text
.venv\Scripts\python -m syami.infrastructure.vision --download
.venv\Scripts\syami models import clip-vit-b-32-laion2b --yes
```

Images are encoded in the background after indexing. Results are ranked "visual matches", never a complete list. The model card advises testing on your own photos; short English descriptions work best.

## Optional: the local language model

Off by default. With it, Syami also understands free-form requests ("could you put the first two into my Pictures folder", Hinglish included), refinements and questions. Everything it proposes goes through the same checks and preview; it cannot change files on its own. It needs about 3 GB of free memory and answers in about 5 s per request on a recent laptop CPU.

```text
.venv\Scripts\syami models import llama-cpp-b12774-cpu <folder with llama-server.exe> --yes
.venv\Scripts\syami models import qwen3.5-4b-q4km --yes    # finds the GGUF in Ollama's store, or give its path
```

Then, in a session: `/llm on`, `/llm status`, `/llm off`. If the model is missing or fails, Syami says so and searches your words instead.

## Demo (about five minutes)

Use a throwaway folder with a few documents and images, outside `%TEMP%` and `%LOCALAPPDATA%` (those are always excluded).

1. `syami lockin`, then `/folders add C:\Users\<you>\SyamiDemo`; wait for `/status` to show it indexed.
2. Search by meaning: `notes about kalman filters`, then refine: `only the ones from 2024`.
3. `details 1`, `show 1 in explorer`.
4. `show me all images in the SyamiDemo folder` (a folder other than Desktop, Documents, Downloads, Pictures, Music or Videos needs the word "folder"), then `copy them to Pictures`: read the preview, type `yes`.
5. `move 2 to C:\Users\<you>\SyamiDemo\Archive` (the preview shows the new folder), `yes`, then `/undo`, `yes`.
6. `/history`.
7. Organise: `find duplicates`, then `sort C:\Users\<you>\SyamiDemo\Downloads by type`, `yes`, `/undo`, `yes`.
8. With a screenshot in the folder: search for words in it (the Match column says "OCR text"). With the visual model installed: `photos of a beach`, then `similar to 1`.
9. With the language model on: `could you put the first two into my Documents folder` (the preview shows how it was read).

## Models: local import, verified

Syami keeps its own verified copy of each model under `%LOCALAPPDATA%\Syami\models` (D-091). A model gets there by local import: every file is checked against the SHA-256 pinned in Syami's catalog, and nothing is downloaded.

```text
.venv\Scripts\syami models                                   # what Syami can use, and what is installed
.venv\Scripts\syami models import all-minilm-l6-v2 --yes     # from the copy the download step above put in the Hugging Face cache
.venv\Scripts\syami models import qwen3.5-4b-q4km <file> --yes   # the local language model's GGUF (used from a later M2 step)
.venv\Scripts\syami models verify                            # re-check installed models
```

Without a path, `import` uses a copy it finds on this computer: the Hugging Face cache for the embedding model, Ollama's store for `qwen3.5-4b-q4km`. Once the embedding model is imported, search uses Syami's verified copy (`/status` says which copy is in use).

## Offline from then on

- Indexing and search load the model from the local cache only, and every document reader works on local files. No format needs Office, LibreOffice, Java or a web service. Tests check this with every network call blocked (`tests/integration/test_offline_model.py`, `test_s7b_lifecycle.py`, `test_s7b_search.py`).
- **Check the model without network:**
  ```text
  .venv\Scripts\python -m syami.infrastructure.embedding --check
  ```
- **If the model is missing:**
  - files wait with reason `embedding_model_unavailable`, using no retry attempts;
  - search runs without its meaning-based channels and says so (D-057).

  Run the download command once to fix both.

## Where data lives

- The index is stored under `%LOCALAPPDATA%\Syami` (D-022). Set `SYAMI_HOME` to use another folder (tests and portable use).
- Only folders the owner selects are scanned. Default exclusions leave out development folders, generated files, Office lock files and secrets (D-051, D-058).

## Checks

```text
.venv\Scripts\python -m pytest -q                 # the test suite
.venv\Scripts\pyrefly check                       # type check (55 known errors, none in src/: all in tests, eval and experiments)
.venv\Scripts\python eval\run_format_check.py     # every file format through the real pipeline
.venv\Scripts\python eval\run_s6_acceptance.py    # search invariants on the synthetic corpus
.venv\Scripts\python eval\run_e16_baseline.py     # E16 retrieval baseline on the dev split
```

The evaluation scripts write only to `eval\local\` (git-ignored).
