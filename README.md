# Syami

A Windows-first, privacy-first, local-first AI assistant for your files. You talk to it in a terminal session: it finds files from whatever you remember about them, answers questions about them, and organises them (create folders, copy, move, rename, find duplicates, clean up) with a preview, your approval and undo. Everything runs on your computer; AI models are optional downloads you approve.

## Status (2026-12-04)

- **Built:** the local index and retrieval engine: safe incremental indexing of selected folders, content extraction for 136 file extensions, a deterministic query planner, and hybrid search with clarification and labelled results. 794 tests.
- **Started (M2):** the terminal session `syami lockin` (search, folders, exclusions, status, background indexing) and `syami search --json`. See [docs/SETUP.md](docs/SETUP.md).
- **Not built yet:** the local language model and natural-language conversation, the model manager, the mascot, file operations, visual search and OCR. They are planned in [docs/ROADMAP.md](docs/ROADMAP.md).
- **Technical choices made (M1, 2026-12-03 and 2026-12-04):**
  - file operations through the Windows Recycle Bin, with safety checks (a recycle that could make Windows purge older bin items is refused), an operation journal, and undo for 30 days;
  - the local model `qwen3.5:4b` in llama.cpp's `llama-server`, off by default on 8 GB machines; no smaller model tier;
  - Rich and prompt_toolkit for the terminal;
  - visual search and OCR are part of the project; their models are chosen by benchmark.

  Evidence is in [docs/spikes/](docs/spikes/); decisions D-071 to D-088 are in [docs/results.md](docs/results.md).

## Setup

See [docs/SETUP.md](docs/SETUP.md): Python 3.12, `uv sync`, then a one-time, explicit model download. After that, indexing and search work offline.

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
