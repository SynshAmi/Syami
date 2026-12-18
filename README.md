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
(a preview of putting the file back; yes restores it)
```

## What it can do

- **Search** over the folders you choose, by words, by what files are about, and by file details, with every result labelled with why it matched (name, content, OCR text, details) and the matching passage. Vague requests get a clarifying question.
- **Reads 144 kinds of file**: PDF, Word, PowerPoint, Excel, OpenDocument, text and Markdown, source code, configuration, HTML, RTF, e-mail, EPUB, notebooks.
- **OCR** of screenshots, photos of documents and scanned PDFs with Windows' built-in OCR. Nothing to install.
- **Visual search** (optional model): `photos of a beach`, `similar to 3`.
- **File tasks:** create folder, copy, move, rename, delete (always to the Recycle Bin), move across drives (copy, verify, recycle the original). Every change is previewed, needs your `yes`, is recorded, finishes safely after a crash, and can be undone (`/undo`, `/history`).
- **Organising:** sort by type, extension, year, month or size; batch rename; exact duplicates; guided clean-up.
- **Workspaces:** named sets of folders, kept ready for search in the background while you work.
- **Optional language model**, running on your computer: requests in everyday English or Hinglish, style preferences and custom personalities, short general-knowledge answers. Everything it proposes goes through the same checks and preview.

## Platform and requirements

- Windows 10 or 11, 64-bit; Python 3.12 (64-bit): install [Python 3.12.10](https://www.python.org/downloads/release/python-31210/) ("Windows installer (64-bit)"; later 3.12 releases have no Windows installer). Setup installs [uv](https://docs.astral.sh/uv/) if it is missing, after asking.
- About 2 GB of disk for the environment and search model; 0.6 GB more for visual search, 2.6 GB more for the language model.
- 8 GB of RAM without the language model; about 3 GB more free with it. CPU only is fine; no GPU required.
- A network connection once, for installation; later only for the optional models.

## Get started

1. Unzip the release into the folder where Syami should live (or clone the repository).
2. Double-click **`setup.cmd`**. It checks the computer, installs the pinned environment into the folder's
   `.venv` (a few minutes; it needs the network this once), and installs the search model from the copy included
   in the ZIP, checking every file against its published SHA-256 (no download). Then it
   offers the `syami` command for every terminal (type `yes`) and the optional extras, each with its size: the
   local language model and visual search. It never touches your Syami data.
3. Open a **new** terminal anywhere and type **`syami lockin`** (or double-click `syami.cmd` in the folder).

The first start asks which folders to index, then indexes them in the background. Type what you remember about a file; `/help` lists everything; `/quit` leaves.

- Installation, optional models, data locations, troubleshooting, uninstalling: **[docs/SETUP.md](docs/SETUP.md)**
- Using Syami, step by step: **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)**

## Keeping your files safe

- Never deletes permanently and never overwrites. A name collision stops the task.
- Deleting and moves to another drive work only on built-in drives (NTFS), always through the Recycle Bin. Syami refuses when the Recycle Bin is off, too small for the item, or nearly full (less than 5 % of its size, or 50 MB, would be left), because Windows would then quietly remove older items from it. It never empties the bin.
- If anything changes between the preview and your `yes`, the approval is void and a fresh preview is shown.
- Every step is recorded before it happens, so a task cut short (a crash, a power cut) is finished or undone safely at the next start. Undo works for 30 days, as long as nothing else has taken an item's place.

## Current limitations

- Windows only; terminal interface only; no installer: Syami is a folder you set up with `setup.cmd`.
- Search quality has been measured on test collections, not yet on many people's real files.
- Files Syami can't read (unsupported or damaged) are found by their name (words of it, `name:` or the exact name), not by their contents.
- The first indexing of a large folder needs the session left open for a while: hours for tens of thousands of files, with the processor busy meanwhile.
- Files whose full path is 260 characters or longer aren't indexed while Windows' long-path support is off (the default).
- The optional language model is installed only if you choose it (setup offers it; `/models install language` adds it later). Once installed it is on by default on computers with more than 8 GB of memory. It can misread a request, but nothing changes without your `yes`. Answers take a few seconds, and 20–40 s the first time.
- A quoted phrase is matched inside one passage of a file, so a phrase that runs across a line or paragraph break can be missed.
- Visual matches are ranked, not a verified list. OCR can misread, and scanned PDFs are read for their first 50 pages.
- Deleting to the Recycle Bin has been tested on one kind of drive setup (NTFS with the default bin size).

## Help

| Read | For |
|---|---|
| [docs/SETUP.md](docs/SETUP.md) | Installing, optional extras, where data lives, troubleshooting, removing Syami |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Using Syami, step by step |

Developers and the curious: [docs/DEVELOPMENT.md](https://github.com/SynshAmi/Syami/blob/master/docs/DEVELOPMENT.md) in the source repository (how Syami is built, tests, releases, sharing it).
