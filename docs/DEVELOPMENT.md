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

Python 3.12 with uv (pinned `uv.lock`) · SQLite · LanceDB (vectors and full-text) · all-MiniLM-L6-v2 and
CLIP ViT-B/32 (LAION-2B weights) computed with numpy, words split by tokenizers · Windows.Media.Ocr · llama.cpp `llama-server` with Qwen3.5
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
.venv\Scripts\pyrefly check src       # type check: 0 errors expected in src/; tests/, eval/ and experiments/ have known
                                      # ones
```

Evaluation and benchmark scripts write only to `eval\local\` (git-ignored). Indexing benchmarks (`eval/indexing/`)
always run inside `disk_guard.py` (60 GB free-space floor, per-run budget, watchdog); see its README.

## Commit attribution

Commits carry only the repository owner's identity; Claude and Anthropic are never credited (rule: [CLAUDE.md](../CLAUDE.md)).
Two git hooks check this. Git does not install hooks by itself, so do it once in every fresh clone, and again when
`tools/git-hooks/` changes:

```powershell
Copy-Item tools\git-hooks\* .git\hooks\
```

| Hook | Rejects |
|---|---|
| `commit-msg` | Claude or Anthropic as author, committer or co-author; "Generated with Claude" lines; any identity other than the configured `user.email` |
| `pre-push` | a branch or tag with such a credit anywhere in its history, not only in the newest commit |

**Limits.** The hooks are local and can be bypassed: `git commit --no-verify` skips the first (the second still finds the
commit when it is pushed), `git push --no-verify` skips the second, and a clone without them checks nothing. Commits made
on github.com are not checked either. Nothing on the GitHub side enforces the rule.

## Releases

1. Commit everything the release needs (the build refuses files that are not committed).
2. Build twice and compare: the same commit must give the same bytes.

   ```powershell
   .venv\Scripts\python tools\build_release.py                 # dist\v<version>\: the packages, their .sha256, the manifest
   .venv\Scripts\python tools\build_release.py --worktree      # a test build of uncommitted work (v<version>-worktree)
   ```

   `Syami-v<version>-Windows.zip` is the command line, `Syami-Desktop-v<version>-Windows.zip` the window with its installer. Both
   hold one folder, `syami-<version>\`, with the same program, documents and search model; only the ways to install differ (`ONLY`
   in `tools/build_release.py`). `RELEASE.txt` names the version, package and commit. Each has a small twin, `…-update.zip`
   (about 1 MB: the same without the search model), which only `syami update` and the desktop's Update now fetch.
   The search model comes from the developer's model store; `--model-from <folder>` names another verified copy.
3. Run `tools\clean_install_check.ps1` on a fresh Windows account. This is the project's own release check: users never
   run it, and it is not in the ZIP.
4. Publish: tag the commit `v<version>`, push **the tag only**, create a **draft** GitHub release for it, upload all seven
   files of `dist\v<version>\`, compare the checksums, then publish it as the latest release. Push `master` (which publishes the
   website) only after that, so its links work.

The **v1.0.0 release also holds the language model** (`Qwen3.5-4B-Q4_K_M.gguf.001`, `.002`, and the licence and notice from
`docs/licences/`). `catalog.json` pins their address, sizes and SHA-256, in every later version too: never delete them.

### How installed copies find an update

`syami-release.json` (written by the build) is the only thing an installed copy reads: the version, up to six lines of notes (the
"In short" list of RELEASE_NOTES.md), the oldest version that can update itself (`MINIMUM`), and each package's address, size and
SHA-256, and the same for its small twin with a fingerprint of the search model it leaves out. An installed copy takes the
small one only if its own model folder, read file by file, has that fingerprint; if a file is missing or damaged, or the small
one can't be fetched, it takes the whole package, which puts the model right again. The manifest's address, `releases/latest/download/syami-release.json`, always means the newest *published, non-prerelease* release:
pushing code, a draft or a prerelease announces nothing. Pushing a tag doesn't either.

`application/updates.py` checks, downloads and prepares; `tools/apply_update.ps1`, taken from the **new** package, swaps the files
and puts them back if anything fails (its header says how). Both apps share them. A release that needs another way to update raises
`schema`; older copies then point to the website. To try it against a local server, set `SYAMI_UPDATE_URL`
(`http://localhost:…/syami-release.json`).

The version is `project.version` in `pyproject.toml`. A database layout change is a new migration in
`src/syami/infrastructure/database/migrations.py` (append only); the owner process keeps a backup copy before
upgrading (`syami.db.pre<NN>.bak`), and SETUP explains how to go back.

## Repository map

| Path | What |
|---|---|
| `src/syami/` | The program: `domain`, `application` (search, indexing, tasks, session), `infrastructure` (SQLite, LanceDB, models, files), `interface` (CLI, REPL) |
| `tests/` | unit and integration tests; `process_harness.py` and `process_child.py` run real processes for kill tests |
| `tools/` | `setup_syami.py` (run by `setup.cmd`), `install_desktop.ps1` and `setup_desktop.py` (run by `install-desktop.cmd`), `build_release.py`, `demo.py` (the demo folder and its rehearsal), `clean_install_check.ps1` (the clean-install test, automated where it can be) and `uninstall.ps1` (run by `uninstall.cmd`; when setup or the app starts writing a new file, add it to the lists there); `git-hooks/` (see Commit attribution) |
| `bin/` | `syami.cmd`, the command put on the user PATH |
| `eval/` | evaluation sets and harnesses (search quality, planner, assistant, indexing benchmarks) |
| `experiments/`, `spikes/` | earlier experiments and measurements; not part of the program |
| `docs/` | the documents below; `docs/archive/` holds internal design and review records and exists only on the maintainer's computer (git-ignored) |

## Documents

| Read | For |
|---|---|
| [SETUP.md](SETUP.md), [USER_GUIDE.md](USER_GUIDE.md) | Installing and using Syami (shipped) |
| [TECHNICAL_OVERVIEW.md](TECHNICAL_OVERVIEW.md) | How it works and why, for demos and discussions |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, data flows, persistence and safety-critical paths |
| [DESKTOP_PLAN.md](DESKTOP_PLAN.md) | The desktop window: design, rules and tests |
| [indexing benchmark](../eval/indexing/benchmark/README.md) | How indexing speed was measured, with the data |

References in code and documents such as D-138, E16, `results.md` or `QUERY_ARCHITECTURE` point to the internal decision log
and design records, which are not published.
