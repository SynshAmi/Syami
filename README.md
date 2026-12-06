# Syami

A local-first assistant for the files on your Windows computer. You talk to it in a terminal session:

- it **finds files** from whatever you remember about them: words inside them, what they are about, their name, type, folder or dates, the text in a screenshot or scanned PDF, or what a photo shows;
- it **organises them**: move, copy, rename, create folders, sort a folder, batch rename, find duplicates, clean up, delete to the Recycle Bin;
- every change is **previewed first**, happens only after you type `yes`, is journaled, and can be **undone**.

Nothing leaves your computer. There is no cloud service and no account; AI models run locally and are optional, one-time downloads.

## What a session looks like

From a real run on a disposable folder (output shortened):

```text
› notes about kalman filters
R1 · Demo · 29 results
 #   Name                          Folder                       Type   Modified     Match
 1   kalman_filter_notes (1).txt   SyamiDemoFinal › Downloads   txt    2026-12-06   name, content
 2   kalman_filter_notes.txt       SyamiDemoFinal › Notes       txt    2026-12-06   name, content
 3   thesis_outline.docx           SyamiDemoFinal › Reports     docx   2026-12-06   name, content

› invoice 4471
 1   scan_0001.pdf                 SyamiDemoFinal › Downloads   pdf    2026-12-06   name, OCR text

› find duplicates
354 bytes each  keep C:\Users\…\SyamiDemoFinal\Notes\kalman_filter_notes.txt  (oldest)
   R7.2  C:\Users\…\SyamiDemoFinal\Downloads\kalman_filter_notes (1).txt

› sort C:\Users\…\SyamiDemoFinal\Downloads by type
Preview · Sort 4 files by type (2 new folders)
1  create folder  Documents   …\Downloads\Documents
2  move           scan_0001.pdf   …\Downloads\scan_0001.pdf → …\Downloads\Documents\scan_0001.pdf
…
Type yes to do exactly this, or no. Anything else cancels it.
› yes
Task 1 · done
› /undo
```

## Features

- **Search:** hybrid search (keywords, meaning and file details) over the folders you choose, with content extraction for 144 file extensions (PDF, Office, OpenDocument, text, code, email, e-books and more). Results are labelled with why they matched; vague requests get a clarifying question.
- **OCR:** text in screenshots, photos of documents and scanned PDFs is read by Windows' built-in OCR and is searchable. Nothing to install.
- **Visual search (optional model):** `photos of a beach`, `similar to 3`, using a local CLIP model (ViT-B/32).
- **Results you can act on:** `details 2`, `open 2`, `show 2 in explorer`, `only the pdfs in R1`, complete lists such as `show me all images in the Downloads folder`.
- **File tasks:** create folder, copy, move, rename, delete (always to the Recycle Bin, never permanently), move to another drive (copy, verify, then recycle the original). Preview, explicit `yes`, journal, crash recovery, `/undo` and `/history`.
- **Organising:** sort a folder by type, extension, year, month or size; batch rename (prefix, suffix, replace, numbering, date); exact duplicates; a guided clean-up of large, old and duplicate files.
- **Workspaces:** named sets of folders, indexed in the background while you work.
- **Optional local language model** (Qwen3.5 4B through llama.cpp, off by default): free-form requests ("could you put the first two into my Pictures folder"); everything it proposes goes through the same checks and preview.

## Requirements

- Windows 10 or 11 (64-bit). Syami is Windows-only.
- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- About 2 GB of disk for the environment and the search model; 0.6 GB more for visual search, 2.6 GB more for the language model.
- A network connection once, for installation and model downloads. After that, everything works offline.

## Install and start

In PowerShell, from the folder where you cloned or unpacked the repository:

```powershell
uv sync --frozen
.venv\Scripts\python -m syami.infrastructure.embedding --download
.venv\Scripts\syami lockin
```

On first start Syami asks which folders to index (your user folder, folders you pick, or common locations), then indexes them in the background. Type what you remember about a file to search; `/help` lists everything; `/quit` leaves.

Full instructions, the optional models, a five-minute demo script and troubleshooting: **[docs/SETUP.md](docs/SETUP.md)**.

## Safety model

- Syami never deletes permanently and never overwrites a file. A name collision stops the task.
- Deleting and moving to another drive work only on **NTFS fixed (internal) drives**. Syami refuses when the drive is removable, network or not NTFS, when the Recycle Bin is turned off or too small for the item, or when the bin would be left with less than max(5 % of its capacity, 50 MB) of room, because Windows would then silently remove older bin items. That margin was validated by a dedicated experiment (E19, [D-106](docs/results.md)). Syami never empties the Recycle Bin.
- Undo restores items while their undo information is kept (30 days) and nothing has taken their place.

## Known limitations

- Windows only; a terminal interface only (no GUI, no installer or standalone executable).
- Search quality has been measured on a synthetic development set; it has not been scored on a held-out test split or on real users' files.
- The language model is off by default: in its gate run it read 1 in 30 searches as a task (threshold 2 %), and it takes about 5 s per request on a laptop CPU.
- Visual search returns ranked "visual matches", not a verified list: unrelated images can appear lower down. OCR can misread, and scanned PDFs are read for their first 50 pages only.
- No summarising of file contents and no general questions.
- Recycle Bin safety was validated on one NTFS volume with Windows' default bin size; other configurations are refused or untested.

Details: [docs/SETUP.md](docs/SETUP.md) and [docs/results.md](docs/results.md) (decisions D-098 to D-106).

## Documentation

| Read | For |
|---|---|
| [docs/SETUP.md](docs/SETUP.md) | Installation, models, demo, troubleshooting |
| [docs/PRODUCT.md](docs/PRODUCT.md) | What Syami is for, and what is in scope |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system fits together, and a map of every document |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What is built, and what is still open |
| [docs/results.md](docs/results.md) | Every decision and experiment result |
| [docs/QUERY_ARCHITECTURE.md](docs/QUERY_ARCHITECTURE.md), [docs/ASSISTANT_TASKS_MODELS.md](docs/ASSISTANT_TASKS_MODELS.md) | The search contract; the assistant, file-task and model contract |
| [docs/EVALUATION.md](docs/EVALUATION.md) | How each capability is evaluated |
| [docs/PRINCIPLES.md](docs/PRINCIPLES.md), [docs/CODING_RULES.md](docs/CODING_RULES.md) | Principles; binding rules for contributors and coding agents |

## Development checks

```powershell
.venv\Scripts\python -m pytest -q     # about 6 minutes; 1,269 passed, 5 opt-in tests skipped
.venv\Scripts\pyrefly check           # 55 known errors, none in src/
```
