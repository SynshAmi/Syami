# Setup

How to install Syami on a Windows computer and run it offline. Models are downloaded by explicit commands below; Syami itself never downloads anything (D-092).

## Requirements

- Windows 10 or 11, 64-bit.
- Python 3.12 (64-bit). Check with `py -3.12 --version`; install from [python.org](https://www.python.org/downloads/windows/) if missing.
- [uv](https://docs.astral.sh/uv/) (developed with 0.13). Install with `py -3.12 -m pip install uv`, or see uv's own instructions.
- About 2 GB of disk: 1.3 GB for the environment (mostly PyTorch, CPU build), 90 MB for the search model. Optional: 0.6 GB for visual search, 2.6 GB for the language model.
- 8 GB of RAM is enough without the language model; with it, about 3 GB more must be free.
- Windows Terminal is recommended (the classic console works, with simpler graphics).

## Install (needs a network connection once)

In PowerShell, from the repository folder (cloned with `git clone`, or unpacked from an archive):

```powershell
uv sync --frozen
.venv\Scripts\python -m syami.infrastructure.embedding --download
.venv\Scripts\syami lockin
```

1. **`uv sync --frozen`** creates `.venv` and installs the exact versions in `uv.lock` (about 1–2 minutes with a warm cache, longer on first download); `pyproject.toml` pins every package (D-038). If `py -3.12` is not the Python uv finds, add `--python 3.12`.
   - Runtime: the embedding model's stack, LanceDB, the document readers (pypdf, python-docx, python-pptx, openpyxl, xlrd, defusedxml; FORMAT_AUDIT.md §5), and the terminal stack (rich, prompt_toolkit, wcwidth; D-075).
   - It also installs the `syami` command into the environment (`.venv\Scripts\syami.exe`).
   - Dev group (installed by default): pytest, pyrefly, and the `.xls` test-fixture writer xlwt.
   - `uv sync --no-dev` installs the runtime only.
2. **The model download** fetches `all-MiniLM-L6-v2` (90 MB) into the local Hugging Face cache. Syami uses the network only in these explicit download commands (D-057); nothing downloads implicitly. Without the model, search still works on words and file details and says so.
3. **`syami lockin`** starts a session. The first time, Syami asks what to index: your user folder, folders you pick in a Windows folder window, or common locations (Documents, Downloads, Desktop, Pictures…), or "not now" (add folders later with `/folders add <path>`). Indexing runs in the background; `/status` shows progress.

To run `syami` without the `.venv\Scripts\` prefix, activate the environment first: `.venv\Scripts\Activate.ps1` (if PowerShell refuses to run scripts: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`).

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
- **when one thing is missing, Syami asks for it** instead of guessing: `organise my Downloads folder` asks how to sort (type, year, month, extension or size); `rename R2 consistently` asks which convention, then its text; `rename 3` asks for the new name; `move 1-3` or `move these into a separate folder` asks which folder. Answer with a number or in words ("maybe by date", "type ke hisaab se"), or say `cancel`. The answer gives the usual preview, which shows how it was read; nothing changes until `yes`. `group R2 by type` is the same as `sort R2 by type`;
- **with the language model on**, organising and renaming also work in plain words: "put these into folders by month", "number these like Trip 01, Trip 02", "Downloads ko type ke hisaab se sort kar do". The model only reads the request; Syami checks it, rebuilds it as the command above (shown as "Read as: …") and previews it. Informal answers to a question are understood too ("let's call them Goa trip I think"); Syami never picks an option or invents a name for you;
- `find duplicates [in <folder>]`: identical files by content; the oldest copy is kept and the others become a list (`move all of R5 to D:\Duplicates`);
- `clean up [<folder>]`: lists of large (100 MB+), old (untouched for 2 years) and duplicate files to act on; other thresholds with `/list files larger than 500 MB`.

**Preferences (`/memory`)**: Syami remembers five things about how you like it to work, and nothing else:

| Preference | Values | What it changes |
|---|---|---|
| `reply_length` | short, normal, detailed | how long its conversational replies are |
| `humour` | off, light, playful | how much humour they carry |
| `explanations` | brief, detailed | how much it explains |
| `language` | English, Hinglish | the language of its conversational replies |
| `organise_by` | type, extension, year, month, size | how to sort when you say "organise <folder>" without saying how |

- `/memory` shows what is saved, where each value came from ("you said so"), and whether learning is paused; `/memory set <preference> <value>`, `/memory forget <preference>`, `/memory clear` (asks first), `/memory pause` / `/memory resume`.
- Or just say it: "keep your replies short from now on", "from now on, organise by date" are saved ("Memory updated."). Without "from now on", an instruction ("don't joke around", "let's use Hinglish") applies to this session only. "Actually, …" corrects a value you saved before.
- Preferences change only conversational replies (with the language model on, its replies follow them too) and the default sort key, which the preview names. Previews, confirmations, reports, warnings and errors are always the same plain English. A saved `organise_by` never skips a question about anything else, the preview or your yes.
- They are kept in `settings.json` in Syami's data folder, on this computer.
- **Habits:** if you keep giving the same one-time instruction ("keep it short", 5 times across at least two sessions) or keep sorting the same way (3 of your last 5 sorts by type), Syami suggests it once, as the command to run: `/memory set reply_length short`; nothing is saved unless you run it. With much stronger evidence (8 times over three sessions with nothing contradicting it, or 4 of your last 5 sorts over three sessions) it saves it itself and tells you ("Personalization updated: … /memory forget … undoes it"); `/memory` shows it as "learned from use". Language is only ever suggested. A sort you undo completely doesn't count. It never overrides something you saved, and records only counts, never what you typed. `/memory pause` stops all learning; `/memory dismiss <preference>` turns down what it noticed (forgetting a learned value does the same); `/memory reconsider` makes those habits eligible again; `/memory clear` removes everything.
- **How long a reply is:** "briefly" or "in detail" in your message wins; when you ask Syami to explain something, `explanations` decides; otherwise `reply_length` does. So "short replies" with "detailed explanations" gives short answers and full explanations.
- **A custom personality (language model on):** describe it in your own words: "for this chat, act like a strict mentor and challenge my assumptions", "be a friendly study buddy, explain things patiently", "be professional and concise". Syami shows the style it understood (e.g. "direct, restrained, challenges your assumptions") and uses it for this chat only. "Go back to your normal personality" drops it; "from now on, always behave this way" asks (yes/no) before saving it as your default; "use my usual personality" brings the saved one back; `/memory forget personality` removes it. It changes how Syami talks, never what it does: searches, previews, confirmations, reports and errors stay the same.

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

It needs two pieces, both pinned by SHA-256 in Syami's catalog (an import with different bytes is refused):

1. **The engine:** llama.cpp release **b12774**, archive `llama-b12774-bin-win-cpu-x64.zip` from the [llama.cpp releases page](https://github.com/ggml-org/llama.cpp/releases/tag/b12774) (SHA-256 `44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836`). Unzip it to a folder.
2. **The model:** Qwen3.5 4B Q4_K_M as published in Ollama's library. With [Ollama](https://ollama.com) installed, `ollama pull qwen3.5:4b` puts it in Ollama's store, where Syami finds it. (Qwen publishes no GGUF with these exact bytes, so this is the supported source.) If Ollama has since republished that tag with different bytes, the import is refused: the pinned file's SHA-256 is `a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50`.

Then import both:

```powershell
.venv\Scripts\syami models import llama-cpp-b12774-cpu C:\path\to\llama-b12774-bin-win-cpu-x64 --yes
.venv\Scripts\syami models import qwen3.5-4b-q4km --yes    # finds the GGUF in Ollama's store, or give its path
```

The llama.cpp binaries are not code-signed; a managed PC may block them, and Syami then reports the model as unavailable.

Then, in a session: `/llm on`, `/llm status`, `/llm off`. If the model is missing or fails, Syami says so and searches your words instead.

With the model on, Syami also takes a quick general question ("what is a haiku?") with a one- or two-sentence answer from the model's own knowledge, always marked as possibly wrong, then turns back to your files. It does not answer coding requests, anything that changes over time (news, weather, prices) or medical, legal or financial questions. After several off-topic questions in a row it nudges you back to your files, lightly (plainly if you set `humour off`). You can also tell it how to talk in your own words ("could you be a bit more concise with me"): that holds for the session, or is saved if you say "from now on".

## Demo (about five minutes)

Use a throwaway folder with a few documents and images, outside `%TEMP%` and `%LOCALAPPDATA%` (those are always excluded).

1. `syami lockin`, then `/folders add C:\Users\<you>\SyamiDemo`; wait for `/status` to show it indexed.
2. Search by meaning: `notes about kalman filters`, then refine: `only the ones from 2024`.
3. `details 1`, `show 1 in explorer`.
4. `show me all images in the SyamiDemo folder` (a folder other than Desktop, Documents, Downloads, Pictures, Music or Videos needs the word "folder"), then `copy them to Pictures`: read the preview, type `yes`.
5. `move 2 to C:\Users\<you>\SyamiDemo\Archive` (the preview shows the new folder), `yes`, then `/undo`, `yes`.
6. `/history`.
7. Organise: `find duplicates`, then `sort C:\Users\<you>\SyamiDemo\Downloads by type`, `yes`, `/undo`, `yes`.
8. Delete: `delete all of R<n>` on the duplicates list. The preview shows the Recycle Bin check (room used and kept free); `yes` sends them to the bin, `/undo`, `yes` restores them.
9. With a screenshot or scanned PDF in the folder: search for words in it (the Match column says "OCR text"). With the visual model installed: `photos of a beach`, then `similar to 1`.
10. With the language model on: `could you put the first two into my Documents folder` (the preview shows how it was read).

## Models: local import, verified

Syami keeps its own verified copy of each model under `%LOCALAPPDATA%\Syami\models` (D-091). A model gets there by local import: every file is checked against the SHA-256 pinned in Syami's catalog, and nothing is downloaded.

```text
.venv\Scripts\syami models                                   # what Syami can use, and what is installed
.venv\Scripts\syami models import all-minilm-l6-v2 --yes     # from the copy the download step above put in the Hugging Face cache
.venv\Scripts\syami models import qwen3.5-4b-q4km <file> --yes   # the local language model's GGUF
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

## Troubleshooting

| Symptom | What to do |
|---|---|
| `uv` is not recognised | Install it (`py -3.12 -m pip install uv`) and open a new terminal, or run `py -3.12 -m uv sync --frozen`. |
| `uv sync` picks another Python | `uv sync --frozen --python 3.12`. |
| `syami lockin needs an interactive terminal` | Run it in Windows Terminal or PowerShell directly, not with its output piped or redirected. For scripts use `syami search <words> --json`. |
| `/status` says the search model is not installed, or files wait with `embedding_model_unavailable` | Run `.venv\Scripts\python -m syami.infrastructure.embedding --download` once (needs the network). Check with `--check`. |
| A folder is not indexed | `/exclusions why <path>` says which rule leaves it out. `%TEMP%`, `%LOCALAPPDATA%`, system and program folders are always excluded, so test folders must live elsewhere (e.g. in your user folder). |
| `photos of …` says visual search is unavailable | Install the visual model (above); images are encoded in the background after indexing, so give it a minute. |
| No "OCR text" matches | OCR needs a Windows language with OCR support (Settings → Time & language → Language). `details <n>` on an image says if its text was not read. Images indexed while no OCR language was installed are not re-read automatically. |
| A delete or move to another drive is refused | The preview says why: the drive is not an NTFS fixed drive, the Recycle Bin is turned off, too small for the item, or too full. Syami never makes room; empty the bin yourself if you want to. |
| A task stopped part-way | `/history` shows what was done; `/undo <#>` reverses the completed steps; an interrupted move to another drive is finished with `/finish <#>`. Syami also recovers interrupted tasks at start-up. |
| `/llm on` says the model or engine is missing or failed | `/llm status` gives the reason; import both pieces (above). Search keeps working on your words. |
| Something went wrong (an error name) | Details are in `%LOCALAPPDATA%\Syami\logs\syami.log` (or under `SYAMI_HOME`). |
| Start again from scratch | Leave Syami, delete `%LOCALAPPDATA%\Syami` (the index, journal and Syami's model copies; your files are not touched), start again. |

## Checks

```text
.venv\Scripts\python -m pytest -q                 # the test suite
.venv\Scripts\pyrefly check                       # type check (55 known errors, none in src/: all in tests, eval and experiments)
.venv\Scripts\python eval\run_format_check.py     # every file format through the real pipeline
.venv\Scripts\python eval\run_s6_acceptance.py    # search invariants on the synthetic corpus
.venv\Scripts\python eval\run_e16_baseline.py     # E16 retrieval baseline on the dev split
```

The evaluation scripts write only to `eval\local\` (git-ignored).
