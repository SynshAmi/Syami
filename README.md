# Syami

A Windows-first, privacy-first, local-first AI assistant for your files. You talk to it in a terminal session: it finds files from whatever you remember about them, answers questions about them, and organises them (create folders, copy, move, rename, find duplicates, clean up) with a preview, your approval and undo. Everything runs on your computer; AI models are optional downloads you approve.

## Status (2026-12-05)

- **Works now:**
  - local indexing of folders you choose, content extraction for 136 file extensions, and hybrid search (words, meaning, file details) with clarifying questions and labelled results;
  - the terminal session `syami lockin`: workspaces, background indexing, status, a mascot companion;
  - result references ("open 2", "details R1.3", "only the pdfs in R2") and complete lists ("show me all images in Downloads", `/list`);
  - file tasks with a preview, an explicit yes, a journal, crash recovery and undo: create folders, copy, move and rename on the same drive, also on results ("move them to Pictures");
  - an optional local language model (Qwen3.5 4B through llama.cpp, off by default) that reads free-form requests, refinements and task requests; everything it proposes is checked and previewed.
- **Turned off in this version:** sending files to the Recycle Bin and moving files to another drive, until a Recycle Bin safety check (E19) has been run.
- **Not built yet:** automatic organising workflows (sort, gather, batch rename, duplicates, clean-up), visual search and OCR. See [docs/ROADMAP.md](docs/ROADMAP.md).

## Setup

See [docs/SETUP.md](docs/SETUP.md): Python 3.12, `uv sync`, a one-time, explicit download of the search model, and optionally the local language model. After that everything works offline. A short demo script is in SETUP.md.

## Documentation

| Read | For |
|---|---|
| [docs/PRODUCT.md](docs/PRODUCT.md) | What Syami is for, and what is in scope |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system fits together, and a map of every document |
| [docs/QUERY_ARCHITECTURE.md](docs/QUERY_ARCHITECTURE.md) | The search contract |
| [docs/ASSISTANT_TASKS_MODELS.md](docs/ASSISTANT_TASKS_MODELS.md) | The assistant, file-task and model contract |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What is built next, in what order |
| [docs/EVALUATION.md](docs/EVALUATION.md) | How each capability is evaluated |
| [docs/results.md](docs/results.md) | Every decision and result |
| [docs/PRINCIPLES.md](docs/PRINCIPLES.md), [docs/CODING_RULES.md](docs/CODING_RULES.md) | Principles; how work is done (binding for people and coding agents) |

**For coding agents:** the binding rules are `docs/CODING_RULES.md` (D-030). It is the only coding-rules file in the repository: the owner's VERITAS reference copy, formerly `CODING_RULES.md` at the repository root, was removed (D-086).

## Checks

```text
.venv\Scripts\python -m pytest -q
.venv\Scripts\pyrefly check
```
