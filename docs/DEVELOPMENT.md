# Developing Syami

For contributors and the curious. Users need only [README.md](../README.md), [SETUP.md](SETUP.md) and
[USER_GUIDE.md](USER_GUIDE.md); these, with [RELEASE_NOTES.md](../RELEASE_NOTES.md) and
[QUERY_CAPABILITIES.md](../QUERY_CAPABILITIES.md), are the only documents in the release ZIP.

## Architecture at a glance

```text
interface (terminal REPL, --json)  →  session (deterministic router, optional LLM interpreter)
   →  search (planner → hybrid retrieval → SQLite admission → RRF ranking → evidence)
   →  file tasks (preview → yes → journaled execution → recovery → undo)
background lane: scan → extract (isolated process) → chunk → embed → LanceDB; reconcile; encode images
SQLite = the authority  ·  LanceDB = derived, rebuildable  ·  models verified by SHA-256
one index owner per data folder (lock)  ·  schema migrations with a backup copy  ·  disk-space reserve
```

Details: [ARCHITECTURE.md](ARCHITECTURE.md) and [TECHNICAL_OVERVIEW.md](TECHNICAL_OVERVIEW.md).

## Technology

Python 3.12 with uv (pinned `uv.lock`) · SQLite · LanceDB (vectors and full-text) · sentence-transformers with
all-MiniLM-L6-v2 and CLIP ViT-B/32 (LAION-2B weights) · Windows.Media.Ocr · llama.cpp `llama-server` with Qwen3.5
4B Q4_K_M · Rich and prompt_toolkit · pytest and pyrefly. Every new dependency needs the owner's approval and a
licence check of the pinned distribution.

## Development environment

```powershell
uv sync --frozen                                                   # .venv with the dev tools (pytest, pyrefly, xlwt)
.venv\Scripts\python -m syami.infrastructure.embedding --download  # the search model, once (= syami models install search)
```

`uv sync --frozen` installs exactly `uv.lock` (`pyproject.toml` pins every package, D-038); add `--python 3.12` if
uv picks another Python. `setup.cmd` does the runtime part of this for users (`--no-dev --inexact`, so it never
removes the dev tools) and offers the `syami` command on the user PATH (`bin\syami.cmd`).

**Keep test data away from your real data.** Tests and benchmarks use temporary folders and set `SYAMI_HOME`
themselves; they never touch `%LOCALAPPDATA%\Syami`. A run from this git checkout without `SYAMI_HOME` (for example
`.\syami.cmd`) uses `%LOCALAPPDATA%\Syami-dev`, never the installed product's `%LOCALAPPDATA%\Syami`: the code
detects the checkout by its `.git` (`runtime/paths.py`). For a throwaway data folder instead, set `SYAMI_HOME`:

```powershell
$env:SYAMI_HOME = "$env:TEMP\syami-dev"; .\syami.cmd     # a throwaway data folder for this terminal only
```

## Checks

```powershell
.venv\Scripts\python -m pytest -q     # the full suite, 10–15 minutes (includes real-process crash tests)
.venv\Scripts\pyrefly check           # type check: src/ has 2 known errors (worker.py stats typing); the rest
                                      # are in tests/, eval/ and experiments/ and are known
```

Evaluation and benchmark scripts write only to `eval\local\` (git-ignored). Indexing benchmarks (`eval/indexing/`)
always run inside `disk_guard.py` (60 GB free-space floor, per-run budget, watchdog); see its README.

## Releases

1. Commit everything the release needs (the build refuses files that are not committed).
2. Build twice and compare: the same commit must give the same bytes.

   ```powershell
   .venv\Scripts\python tools\build_release.py                 # dist\syami-<version>-<commit>.zip and .sha256
   .venv\Scripts\python tools\build_release.py --worktree      # a test build of uncommitted work ("-worktree")
   ```

   The ZIP holds one folder, `syami-<version>\`, with `src\syami`, `pyproject.toml`, `uv.lock`, `setup.cmd`,
   `syami.cmd`, `bin\syami.cmd`, `tools\setup_syami.py`, README, LICENSE, SETUP, USER_GUIDE, RELEASE_NOTES, QUERY_CAPABILITIES,
   the search model (`models\`) and `RELEASE.txt` (version and commit). The list is `INCLUDE` in `tools/build_release.py`.
3. Run the clean-install test ([CLEAN_INSTALL_TEST.md](CLEAN_INSTALL_TEST.md)) on a fresh Windows account and
   record the result there.
4. Share it: [GUIDE_SHARING.md](GUIDE_SHARING.md).

The version is `project.version` in `pyproject.toml`. A database layout change is a new migration in
`src/syami/infrastructure/database/migrations.py` (append only); the owner process keeps a backup copy before
upgrading (`syami.db.pre<NN>.bak`), and SETUP explains how to go back.

## Repository map

| Path | What |
|---|---|
| `src/syami/` | The program: `domain`, `application` (search, indexing, tasks, session), `infrastructure` (SQLite, LanceDB, models, files), `interface` (CLI, REPL) |
| `tests/` | unit and integration tests; `process_harness.py` and `process_child.py` run real processes for kill tests |
| `tools/` | `setup_syami.py` (run by `setup.cmd`), `build_release.py`, `demo.py` (the demo folder and its rehearsal) `clean_install_check.ps1` (the clean-install test, automated where it can be) and `uninstall.ps1` (run by `uninstall.cmd`; when setup or the app starts writing a new file, add it to the lists there) |
| `bin/` | `syami.cmd`, the command put on the user PATH |
| `eval/` | evaluation sets and harnesses (search quality, planner, assistant, indexing benchmarks) |
| `experiments/`, `spikes/`, `scratch/` | earlier experiments and measurements cited in `docs/results.md`; not part of the program |
| `docs/` | the documents below; `docs/indexing/` (S0–S8 storage and indexing work), `docs/spikes/`, `docs/archive/` (superseded, kept for history) |

## Documents

| Read | For |
|---|---|
| [SETUP.md](SETUP.md), [USER_GUIDE.md](USER_GUIDE.md) | Installing and using Syami (shipped) |
| [GUIDE_OWN_LAPTOP.md](GUIDE_OWN_LAPTOP.md), [GUIDE_SHARING.md](GUIDE_SHARING.md) | The owner's guides: using it day to day, and giving it to friends |
| [DEMO.md](DEMO.md), [CLEAN_INSTALL_TEST.md](CLEAN_INSTALL_TEST.md), [OUTSIDE_USER_TEST.md](OUTSIDE_USER_TEST.md) | Release work: recording the demo, the clean-install test, the outside-user test |
| [TECHNICAL_OVERVIEW.md](TECHNICAL_OVERVIEW.md) | How it works and why, for demos and discussions |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, data flows, persistence and safety-critical paths; a map of every document |
| [PRODUCT.md](PRODUCT.md), [ROADMAP.md](ROADMAP.md) | Scope; what is built and what is open |
| [results.md](results.md) | Every decision and experiment result |
| [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md), [ASSISTANT_TASKS_MODELS.md](ASSISTANT_TASKS_MODELS.md) | The search contract; the assistant, file-task and model contract |
| [EVALUATION.md](EVALUATION.md), [PRINCIPLES.md](PRINCIPLES.md), [CODING_RULES.md](CODING_RULES.md) | Evaluation; principles; rules for contributors |
| [indexing/README.md](indexing/README.md) | The S0–S8 indexing and storage research, plans and measurements |
| [CLEAN_INSTALL_TEST.md](CLEAN_INSTALL_TEST.md) | The test every build passes before it is shared |
