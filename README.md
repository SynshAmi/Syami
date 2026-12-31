# Syami

A fully local assistant for the files on your Windows computer. You talk to it in a terminal or in its own window:

- it **finds files** from whatever you remember: words inside them, what they're about, part of the name, the type, folder or dates, the text in a screenshot or scanned PDF, or what a photo shows;
- it **organises them**: move, copy, rename, create folders, sort a folder, batch rename, find duplicates, clean up, delete to the Recycle Bin;
- every change is **previewed first**, happens only after you type `yes`, is journaled, and can be **undone**.

Nothing leaves your computer. There is no cloud service, no account and no telemetry. The AI models run locally.

**[Website and setup guide](https://syami.pages.dev)** · **Download:** [command line](https://github.com/SynshAmi/Syami/releases/download/v1.0.1/Syami-v1.0.1-Windows.zip) · [Desktop](https://github.com/SynshAmi/Syami/releases/download/v1.0.1/Syami-Desktop-v1.0.1-Windows.zip) ([release page](https://github.com/SynshAmi/Syami/releases/tag/v1.0.1)) · **Status:** v1.0.1 · Windows 10/11, 64-bit

| In its own window | In the terminal |
|---|---|
| [![Syami Desktop: a search described in plain words, with the best match and the passage that fits](https://raw.githubusercontent.com/SynshAmi/Syami/master/website/assets/shots/d-search.webp)](https://raw.githubusercontent.com/SynshAmi/Syami/master/website/assets/shots/d-search.webp) | [![Syami in the terminal: a search, then a preview of moving a file that waits for a yes](https://raw.githubusercontent.com/SynshAmi/Syami/master/website/assets/shots/preview.webp)](https://raw.githubusercontent.com/SynshAmi/Syami/master/website/assets/shots/preview.webp) |

## The problem

People remember files by fragments ("the Kalman filter notes", "that invoice screenshot"), not by exact names and folders. Built-in search matches names well and meaning poorly. Cloud assistants understand meaning only by uploading your files. Syami brings meaning-aware search and safe organising to your own machine, and treats every file change as something to show, confirm, record and be able to reverse.

## What a session looks like

From a real run on a folder of invented files (output shortened):

```text
› how the drone works out where it is
R1 · Hoard · 2 matches
#   Name                        Folder            Type   Modified     Match
1   drone_project_report.docx   Hoard › College   docx   2026-12-25   high · name, content
2   pose_estimate.py            Hoard › College   py     2026-12-25   medium · name, content

› word documents modified this month
Understood: type .docx, .doc (“word documents”), modified 2026-12-01 to 2026-12-25 (“this month”)

› notes about kalman filters
› move 1 to C:\Hoard\Archive
Preview · Move 1 item to C:\Hoard\Archive
1  move  kalman_filter_notes.md  C:\Hoard\Notes\Signals → C:\Hoard\Archive
Type yes to do exactly this, or no. Anything else cancels it.
› yes
Task 1 · move kalman_filter_notes.md → C:\Hoard\Archive\kalman_filter_notes.md
› /undo
(a preview of putting the file back; yes restores it)
```

## What it can do

- **Search** over the folders you choose, by words, by what files are about, and by file details, with every result labelled with why it matched (name, content, OCR text, details) and the matching passage. Vague requests get a clarifying question.
- **Reads 144 kinds of file**: PDF, Word, PowerPoint, Excel, OpenDocument, text and Markdown, source code, configuration, HTML, RTF, e-mail, EPUB, notebooks.
- **OCR** of screenshots, photos of documents and scanned PDFs with Windows' built-in OCR. Nothing to install.
- **Visual search** (optional model): `photos of a beach`, `similar to 3`.
- **File tasks:** create folder, copy, move, rename, delete (always to the Recycle Bin), move across drives (copy, verify, recycle the original). Every change is previewed, needs your `yes`, is recorded, finishes safely after a crash, and can be undone (`/undo`, `/history`).
- **Step by step:** `/plan` lets you choose the files, filters and actions one after the other, and shows every file before and after.
- **From any program** (Desktop): press Ctrl+Shift+Space, type what you remember, and open the file.
- **Organising:** sort by type, extension, year, month or size; batch rename; exact duplicates; guided clean-up.
- **Workspaces:** named sets of folders, kept ready for search in the background while you work. Ask for an overview, a folder's contents or every file of a type.
- **Conversation:** follow-ups on earlier results ("only the PDFs", "go back to R1"), a side question in the middle of a task and `resume`, corrections of a pending preview ("actually copy it instead").
- **Optional language model**, running on your computer: requests in everyday English or Hinglish, style preferences and custom personalities, short general-knowledge answers. Everything it proposes goes through the same checks and preview.

What to type, with examples and what works with and without the language model: **[QUERY_CAPABILITIES.md](QUERY_CAPABILITIES.md)**.

## How it works

```text
your words → deterministic router (commands, references, file tasks, searches)
           → optional local language model: reads free-form wording into the same request, checked by code
           → search: planner → keyword + meaning retrieval → filters → ranking with evidence
           → file task: preview → your "yes" → journaled execution → crash recovery → undo
background: scan your folders → read files in an isolated process → index → keep up to date
```

- **Deterministic where it matters.** Search planning, ranking, task planning and validation are plain code: the same input gives the same output. The language model is an optional reader of requests, never the authority; a line that isn't shaped like an instruction never becomes a file task, whatever the model reads.
- **SQLite is the authority; the search index (LanceDB) is derived** and can be rebuilt from it.
- **Measured, not guessed:** ranking constants, safety margins and model choices come from recorded experiments.

More: [technical overview](https://github.com/SynshAmi/Syami/blob/master/docs/TECHNICAL_OVERVIEW.md) · [architecture](https://github.com/SynshAmi/Syami/blob/master/docs/ARCHITECTURE.md).

## Privacy

- Everything runs on your computer: indexing, search, OCR and the optional models. No cloud service, no account, no telemetry.
- Nothing about your files goes over the network. It is used to install: the Python environment during setup, and an optional model when you choose to add it (shown with its size, after your `yes`). Every model file is checked against a pinned SHA-256.
- When it starts, Syami asks GitHub for one small file to see whether there is a newer version. It sends nothing about you or your files, and `syami update --off` turns it off. An update is installed only when you ask for it.
- Syami's index lives in `%LOCALAPPDATA%\Syami`. It skips system folders, application data and credential files (such as `.env`, keys and certificates) by rule.
- With the language model on, your request and session context (recent requests, file and folder names) are given to the model, which runs locally. File contents found by search are never put into the model's prompt.

## With and without the language model

| | Without the model | With the model (optional, local, Qwen3.5 4B) |
|---|---|---|
| Search, file details, OCR, visual search | yes | yes |
| File tasks with preview, `yes` and undo | yes, with Syami's phrasing (`move 1-3 to Archive`, `organise temp`) | yes, also in free wording; shown as "Read as: …" before the preview |
| Follow-ups, workspace questions, `resume` | common phrasings | more phrasings |
| Everyday English / Hinglish, personalities, short answers | no | yes |
| Extra download and memory | none | about 2.7 GB disk (the model file is reused if Ollama has it), about 3 GB more free memory |

The model is installed only if you choose it, and is on by default once installed on computers with more than 8 GB of memory (`/llm off` turns it off). Replies take a few seconds once it has warmed up in the background; a request before that can take 20–40 s on a CPU. It can misread a request, but nothing changes without your `yes`.

## Requirements

- Windows 10 or 11, 64-bit; Python 3.12 (64-bit): if it is missing, setup offers to install [Python 3.12.10](https://www.python.org/downloads/release/python-31210/) for your user after asking (or install it yourself: "Windows installer (64-bit)"; later 3.12 releases have no Windows installer). Setup installs [uv](https://docs.astral.sh/uv/) if it is missing, after asking.
- About 0.6 GB of disk for the environment and search model (setup checks for about 3 GB free during installation); 0.6 GB more for visual search, 2.7 GB more for the language model.
- 8 GB of RAM without the language model; about 3 GB more free with it. CPU only is fine; no GPU required.
- A network connection once, for installation; later only for the optional models and updates.

## Install and first run

These are the steps for the command line. **For the window**, download `Syami-Desktop-v1.0.1-Windows.zip`, unblock and extract it the same way, and double-click `install-desktop.cmd`; Syami is then in your Start menu. Both use the same workspaces and index, so you can have either or both.

1. **Download** [`Syami-v1.0.1-Windows.zip`](https://github.com/SynshAmi/Syami/releases/download/v1.0.1/Syami-v1.0.1-Windows.zip) and its [`.sha256` file](https://github.com/SynshAmi/Syami/releases/download/v1.0.1/Syami-v1.0.1-Windows.zip.sha256) from the [v1.0.1 release](https://github.com/SynshAmi/Syami/releases/tag/v1.0.1). Optionally check it in PowerShell: `Get-FileHash .\Syami-v1.0.1-Windows.zip -Algorithm SHA256` must print the SHA-256 published with the release.
2. **Unblock and unzip.** Right-click the ZIP → **Properties** → tick **Unblock** if the box is there → OK. Then extract it into the folder where Syami should live (for example `Documents\Apps`). If Windows still asks whether to run a file from the internet, choose **Run**.
3. **Double-click `setup.cmd`** in the extracted `syami-1.0.1` folder. It checks the computer, installs the pinned environment into the folder's `.venv` (a few minutes; it needs the network this once), and installs the search model from the copy included in the ZIP, checking every file against its published SHA-256 (no download). Then it offers the `syami` command for every terminal (type `yes`) and the optional extras, each with its size: the local language model and visual search. It never touches your Syami data.
4. **Open a new terminal** anywhere and type **`syami lockin`** (or double-click `syami.cmd` in the folder). Choose the folders to index, and start searching.

That is all: there is nothing to test or verify. Windows may show the files without their endings: **setup** installs Syami and is needed once; **syami** starts it every day.

To update it later, type `syami update` (or press **Update now** in the window): it installs the newest version in place and keeps your workspaces, index and settings.

To remove Syami, double-click `uninstall.cmd` in the same folder: it says what it removes and asks first. Syami Desktop installed from its own download is removed in Windows Settings > Apps instead.

The first start asks which folders to index, and whether to leave out any files or folders inside them (you can change that later with `/exclusions`; what you leave out stays on your disk). Syami never leaves out a dataset on its own. It then indexes in the background while it is open. Type what you remember about a file; `/help` lists everything; `/status` shows progress; `/quit` leaves, and asks first if files are still being prepared.

Developers can also `git clone` the repository and run `setup.cmd`; without the ZIP's bundled copy it downloads the search model instead.

- Installation, optional models, data locations, troubleshooting, uninstalling: **[docs/SETUP.md](docs/SETUP.md)**
- Using Syami, step by step: **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)**
- Supported requests and capabilities: **[QUERY_CAPABILITIES.md](QUERY_CAPABILITIES.md)**
- Release notes: **[RELEASE_NOTES.md](RELEASE_NOTES.md)**

## Keeping your files safe

- Never deletes permanently and never overwrites. A name collision stops the task.
- Deleting and moves to another drive work only on built-in drives (NTFS), always through the Recycle Bin. Syami refuses when the Recycle Bin is off, too small for the item, or nearly full (less than 5 % of its size, or 50 MB, would be left), because Windows would then quietly remove older items from it. It never empties the bin.
- If anything changes between the preview and your `yes`, the approval is void and a fresh preview is shown.
- Every step is recorded before it happens, so a task cut short (a crash, a power cut) is finished or undone safely at the next start. Undo works for 30 days, as long as nothing else has taken an item's place.

## What it does not do

Syami organises files; it does not change what is inside them. It answers these plainly instead of trying: creating or editing file contents, converting, compressing or extracting archives, merging folders, e-mailing, sharing or uploading files, permanent deletion and emptying the Recycle Bin.

## Current limitations

- Windows only. The packages are not digitally signed, so Windows may ask before it runs their setup files.
- Search quality has been measured on test collections, not yet on many people's real files.
- Files Syami can't read (unsupported or damaged) are found by their name (words of it, `name:` or the exact name), not by their contents.
- The first indexing of a large folder needs the session left open for a while: hours for tens of thousands of files, with the processor busy meanwhile.
- Files whose full path is 260 characters or longer aren't indexed while Windows' long-path support is off (the default).
- Without the language model, requests need Syami's phrasing more often; with it, the model can still misread unusual wording (you see what it understood before anything happens).
- A quoted phrase is matched inside one passage of a file, so a phrase that runs across a line or paragraph break can be missed.
- Visual matches are ranked, not a verified list. OCR can misread, and scanned PDFs are read for their first 50 pages.
- Deleting to the Recycle Bin has been tested on one kind of drive setup (NTFS with the default bin size).

## Documentation

| Read | For |
|---|---|
| [docs/SETUP.md](docs/SETUP.md) | Installing, optional extras, where data lives, troubleshooting, removing Syami |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | Using Syami, step by step |
| [QUERY_CAPABILITIES.md](QUERY_CAPABILITIES.md) | What to type, and what works with and without the language model |
| [RELEASE_NOTES.md](RELEASE_NOTES.md) | What is in this release |
| [docs/DEVELOPMENT.md](https://github.com/SynshAmi/Syami/blob/master/docs/DEVELOPMENT.md) | Building, testing and releasing Syami (in the source repository) |
| [docs/TECHNICAL_OVERVIEW.md](https://github.com/SynshAmi/Syami/blob/master/docs/TECHNICAL_OVERVIEW.md) | How it works and why |

## Reporting a problem

Open an issue on [GitHub Issues](https://github.com/SynshAmi/Syami/issues) with your Windows version, the Syami version (in `RELEASE.txt` in the Syami folder), what you typed and what happened. For a setup problem, include the output of `setup.cmd --check` and the end of `setup.log` from the Syami folder. Please remove any file names or paths you would rather not share.

## License

Copyright (c) 2026 Suryansh Singh

Syami's code is free software under the [GNU General Public License, version 3](LICENSE). You may use, study, change and share it. If you share a changed version, its code must be open under the same licence. It comes without any warranty. Versions up to 1.0.0 were released under the MIT License and stay under it.

As an additional permission under section 7 of that licence, you may combine Syami with the xlrd library (it reads old Excel files) and share the result, although part of xlrd is under terms that do not fit the GPL.

**The name, the logo and the dragon** are not part of that licence. All rights to them are reserved: the name Syami, its logo and icon, and the dragon character, in pictures and as drawn by the code. You may share them as part of an unchanged Syami, and use them to write or talk about Syami. A changed version or another app needs its own name, logo and character.

Third-party components keep their own licences: the bundled search model (all-MiniLM-L6-v2) is Apache-2.0, with its `LICENSE.txt` and `NOTICE.txt` in `models\all-minilm-l6-v2\`; the optional downloads (the Qwen3.5 language model, llama.cpp, the CLIP image model), the fonts and the Python packages setup installs are under their own licences. [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists them all.
