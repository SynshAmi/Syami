# Setup

How to install, configure, start, check and remove Syami on a Windows computer. Every step is marked **mandatory** or **optional**. Syami itself never downloads or installs anything: the network is used only by the explicit commands below (D-057, D-092).

For using Syami once it runs, see [USER_GUIDE.md](USER_GUIDE.md).

## 1. Prerequisites (mandatory)

| Need | Detail |
|---|---|
| Windows 10 or 11, 64-bit | Syami is Windows-only (Windows APIs for the Recycle Bin, file identity, OCR, opening files). |
| Python 3.12, 64-bit | Check with `py -3.12 --version`. Install from [python.org](https://www.python.org/downloads/windows/) if missing. |
| [uv](https://docs.astral.sh/uv/) | The package manager that installs the pinned environment. Install with `py -3.12 -m pip install uv`, or see uv's own instructions. |
| Disk | About 1.3 GB for the environment (mostly PyTorch, CPU build) and 90 MB for the search model. Optional: 0.6 GB for visual search, 2.6 GB for the language model. |
| Memory | 8 GB of RAM is enough without the language model. With it, about 3 GB more must be free. |
| Network | Once, for installation and model downloads. Afterwards everything works offline. |
| Terminal | Windows Terminal is recommended. The classic console works, with simpler graphics. |

No GPU is needed. Everything runs on the CPU (see section 4.3 for the optional GPU engine).

## 2. Install (mandatory)

Get the repository folder (`git clone`, or unpack an archive). Then, in PowerShell from that folder:

```powershell
uv sync --frozen
.venv\Scripts\python -m syami.infrastructure.embedding --download
```

1. **`uv sync --frozen`** creates `.venv` and installs exactly the versions in `uv.lock` (`pyproject.toml` pins every package, D-038). It takes about 1–2 minutes with a warm uv cache and longer on a first download. If uv picks another Python, add `--python 3.12`.
   - It installs the `syami` command into the environment (`.venv\Scripts\syami.exe`).
   - The dev group (pytest, pyrefly, the `xlwt` test-fixture writer) is installed by default; `uv sync --frozen --no-dev` installs the runtime only.
2. **The search model** (`all-MiniLM-L6-v2`, Apache-2.0, about 90 MB) is downloaded into the local Hugging Face cache. Without it Syami still works: search uses names, words and dates only, and says so.

## 3. Start

| How | Command |
|---|---|
| Double-click | `syami.cmd` in the repository folder |
| From PowerShell, in the repository folder | `.\syami.cmd` (a session), or `.\syami.cmd models`, `.\syami.cmd search kalman notes --json` |
| Directly | `.venv\Scripts\syami lockin` |

`syami.cmd` uses this folder's `.venv` only. If `.venv` is missing it prints the setup commands and stops. It never installs or downloads anything. If a session ends with an error, it pauses and points to the log.

**First start:** Syami asks what to index: your user folder, folders you pick in a Windows folder window, common locations (Documents, Downloads, Desktop, Pictures…), or "not now" (add folders later with `/folders add <path>`). Indexing runs in the background; `/status` shows progress.

**First indexing takes a while:** each background cycle first scans the folders (a whole user folder with about 10,000 files took about 90 s on the reference laptop), then reads their contents. Leave the session open until `/status` shows nothing waiting. Quitting earlier is safe: the next start continues.

## 4. Optional components

### 4.1 Visual search (optional)

Find photos by what they show (`photos of a beach`, `similar to 3`). It uses CLIP ViT-B/32 trained on LAION-2B (MIT licence, about 600 MB):

```powershell
.venv\Scripts\python -m syami.infrastructure.vision --download
.venv\Scripts\syami models import clip-vit-b-32-laion2b --yes
```

The import copies the model into Syami's store and checks every file against its pinned SHA-256. Images are encoded in the background after indexing.

### 4.2 The local language model (optional)

With it, Syami understands free-form requests ("could you put the first two into my Pictures folder", Hinglish included), plain-words organising, style instructions, custom personalities and short general questions. Everything it proposes goes through the same checks and preview; it cannot change files on its own.

It needs two pieces, both pinned by SHA-256 in Syami's catalog (an import with different bytes is refused):

1. **The engine:** llama.cpp release **b12774**, archive `llama-b12774-bin-win-cpu-x64.zip` from the [llama.cpp releases page](https://github.com/ggml-org/llama.cpp/releases/tag/b12774) (archive SHA-256 `44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836`, MIT licence). Unzip it to a folder.
2. **The model:** Qwen3.5 4B Q4_K_M (Apache-2.0) as published in Ollama's library. With [Ollama](https://ollama.com) installed, `ollama pull qwen3.5:4b` puts it in Ollama's store, where Syami finds it. The pinned file's SHA-256 is `a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50`; if Ollama has since republished that tag with different bytes, the import is refused.

Import both:

```powershell
.venv\Scripts\syami models import llama-cpp-b12774-cpu C:\path\to\llama-b12774-bin-win-cpu-x64 --yes
.venv\Scripts\syami models import qwen3.5-4b-q4km --yes    # finds the GGUF in Ollama's store, or give its path
```

**Default (D-117):** once installed, the model is **on** when the computer has more than 8 GB of RAM and **off** at 8 GB or less. `/llm off` or `/llm on` in a session saves your choice, which then always wins. It loads on the first request that needs it (expect 20–40 s for the first answer on a laptop CPU, then a few seconds per request), and unloads after 10 idle minutes. `/llm status` and `/llm test` check it.

The llama.cpp binaries are not code-signed; a managed PC may block them, and Syami then reports the model as unavailable.

### 4.3 GPU engine (optional, not verified)

Syami can run the language model on an NVIDIA GPU through llama.cpp's Vulkan build: archive `llama-b12774-bin-win-vulkan-x64.zip` from the same release (SHA-256 `d29a16265d26ef7598209caaf1a544cbfa6abe2858c24b0ce4ae6bff87a76f22`), imported with `syami models import llama-cpp-b12774-vulkan <folder> --yes`. With `device` set to `auto` (the default), Syami uses a GPU with enough free memory and otherwise the CPU. This path has not been run on the reference laptop (the Vulkan build was never installed there), so treat it as unverified. The CPU engine is the supported configuration.

### 4.4 OCR (nothing to install)

Text in screenshots, photos of documents and scanned PDFs is read by Windows' built-in OCR during indexing. It needs a Windows display language with OCR support (Settings → Time & language → Language). Scanned PDFs are read for their first 50 pages.

## 5. Configuration

There is no configuration file to edit before the first start. Syami's choices are made in a session and saved to `settings.json`:

| Setting | Where it is changed | Saved under |
|---|---|---|
| Folders and workspaces | `/folders`, `/workspaces` | the database (`syami.db`) |
| Exclusions | `/exclusions` | the database |
| Language model on or off, device, idle time | `/llm on`, `/llm off` | `settings.json` → `llm` |
| Preferences and saved personality | `/memory`, or "from now on, …" | `settings.json` → `preferences` |
| Mascot | `/mascot` | `settings.json` |

Environment variables:

| Variable | Effect |
|---|---|
| `SYAMI_HOME` | Use another data folder instead of `%LOCALAPPDATA%\Syami` (for tests, a second profile, or portable use). |
| `HF_HOME` | Standard Hugging Face variable: where the downloaded search and visual models are cached. |

Syami never overwrites a `settings.json` it cannot read: it reports the problem and keeps the file.

## 6. Where data lives

Everything Syami creates is in one data folder, `%LOCALAPPDATA%\Syami` (or `SYAMI_HOME`):

| Path | Holds |
|---|---|
| `syami.db` | SQLite: the authoritative record of files, workspaces, exclusions, the task journal and history |
| `lancedb\` | Text chunks, filename rows and their vectors (derived; rebuildable from SQLite and the files) |
| `models\` | Syami's verified copies of imported models and `manifest.json` |
| `settings.json` | Settings, preferences, saved personality |
| `logs\syami.log` | The log: counts, states and error types. By rule (D-023) it holds no document text, searches, conversation text, model prompts or outputs, and no full private paths |
| `tasks.lock` | Present while a session can run file tasks (one session at a time) |

Outside it: the Hugging Face cache (`%USERPROFILE%\.cache\huggingface`, or `HF_HOME`) for the downloaded search and visual models, and Ollama's store if you used Ollama. Your own files are only read, and changed only by tasks you approve.

Syami always excludes system and program folders, application data (including `%LOCALAPPDATA%` and `%TEMP%`), its own data folder, credentials and secret files. So folders you want to test with must live elsewhere (for example in your user folder).

## 7. Verify the installation

| Check | Command | Expected |
|---|---|---|
| Launcher and environment | `.\syami.cmd models` | the model table; exit code 0 |
| Search model, offline | `.venv\Scripts\python -m syami.infrastructure.embedding --check` | the model loads without network |
| A session | `.\syami.cmd`, then `/status`, then `/quit` | the greeting; folders, index, queue and models; a clean stop |
| A search from scripts | `.venv\Scripts\syami search <words> --json` | JSON with `"schema": "syami.search/1"` |
| Installed models | `.venv\Scripts\syami models verify` | every installed model matches its hash |
| Language model (if installed) | in a session: `/llm test` | a real request answered |

For developers:

```powershell
.venv\Scripts\python -m pytest -q        # the test suite (about 10 minutes)
.venv\Scripts\pyrefly check              # type check (55 known errors, none in src/)
.venv\Scripts\python eval\m5\run_assistant_v2.py   # frozen assistant evaluation (needs the language model)
```

The evaluation scripts write only to `eval\local\` (git-ignored).

## 8. Troubleshooting

| Symptom | What to do |
|---|---|
| `syami.cmd` says `.venv` is missing | Run the two commands in section 2 from the repository folder. |
| `uv` is not recognised | Install it (`py -3.12 -m pip install uv`) and open a new terminal, or run `py -3.12 -m uv sync --frozen`. |
| `uv sync` picks another Python | `uv sync --frozen --python 3.12`. |
| `syami lockin needs an interactive terminal` | Run it in Windows Terminal or PowerShell directly, not piped or redirected. For scripts use `syami search <words> --json`. |
| `/status` says the search model is not installed; search says "Limited search" | Run `.venv\Scripts\python -m syami.infrastructure.embedding --download` once (needs the network). |
| `/status` shows files "not read yet" after many sessions | The first indexing needs the session left open until the scan finishes and reading starts (section 3). |
| A folder is not indexed ("always excluded for safety") | `/exclusions why <path>` names the rule. System, program and application-data folders cannot be indexed. |
| A file you know exists isn't found by words | Files Syami cannot read (unsupported type, damaged file) are found by their name only with `name:<part of name>` or the exact file name; `/status` counts them. |
| `photos of …` says visual search is unavailable | Install the visual model (4.1); images are encoded in the background, so give it a minute. |
| No "OCR text" matches | Install a Windows language with OCR support. Images indexed while none was installed are not re-read automatically. |
| A delete or move to another drive is refused | The preview says why: not an NTFS fixed drive, the Recycle Bin is off, too small for the item, or too full. Syami never makes room; empty the bin yourself if you want to. |
| A task stopped part-way | `/history` shows what was done; `/undo <#>` reverses the completed steps; an interrupted move to another drive is finished with `/finish <#>`. Syami also recovers interrupted tasks at start-up. |
| "Another Syami window is running file tasks, so this one won't." | Use that window, or close it. The lock is held by the running process, so Windows releases it when that process ends (also after a crash). |
| `/llm on` says the model or engine is missing or failed | `/llm status` gives the reason; import both pieces (4.2). Search keeps working on your words. |
| The first answer from the language model is slow | It loads on first use (20–40 s on a laptop CPU); later answers take a few seconds. |
| Anything else | Details are in `%LOCALAPPDATA%\Syami\logs\syami.log` (or under `SYAMI_HOME`). |

## 9. Uninstall and clean up

Nothing is registered with Windows: no service, no scheduled task, no registry entries, no installer. To remove Syami completely, close every session, then delete:

1. **Syami's data** (index, history, settings, Syami's model copies): `%LOCALAPPDATA%\Syami`. Your own files are not touched. Undo information is lost with it.
2. **The program:** the repository folder (including `.venv`).
3. **Optional, shared with other tools:** the downloaded models in the Hugging Face cache (`models--sentence-transformers--all-MiniLM-L6-v2` and the CLIP model under `%USERPROFILE%\.cache\huggingface\hub`), the Ollama model (`ollama rm qwen3.5:4b`) and the unzipped llama.cpp folder. Delete these only if no other program uses them.

To start fresh while keeping the program, delete only `%LOCALAPPDATA%\Syami`; the next start asks what to index again. Files in the Recycle Bin from Syami's deletes stay there until you empty the bin.

## 10. Distribution notes

Syami is distributed as source with a pinned environment: clone or unpack, `uv sync --frozen`, then the model commands. A standalone executable is not provided: PyTorch, LanceDB's native library, the llama.cpp server and the models make a frozen build large and fragile, and the scope decision D-059 deferred it. Models are never bundled; each is fetched by its own command from its publisher and verified (MiniLM Apache-2.0, CLIP MIT, Qwen3.5 Apache-2.0, llama.cpp MIT). Updating means `git pull` (or a new archive), then `uv sync --frozen`; the database migrates itself on the next start.
