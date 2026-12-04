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
