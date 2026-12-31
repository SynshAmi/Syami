# Syami v1.0.1 Release Notes

**Syami** finds and organises the files on your Windows 10/11 computer (64-bit), in a window of its own or in a terminal. Everything runs on your computer: no cloud service, no account, no telemetry.

## In short

- A new look, dark and light, with charts in color
- Search from any app: press Ctrl+Shift+Space
- /plan: choose files, filters and actions step by step
- Everyday words: "pdfs not older than a year", "python and java files"
- Faster to open, and gentler on your computer while it reads files
- Syami is now under the GPLv3 licence

## New in v1.0.1

- **A new look** (Desktop), dark and light: one sheet of glass, a new start page, and a colour for every kind of file, in lists and in the charts.
- **Search from any app** (Desktop). Ctrl+Shift+Space opens a small search on top of whatever you are doing. Enter opens the file; Ctrl+Enter shows it in File Explorer. Settings changes the keys, turns it off, or keeps it ready when the window is closed.
- **`/plan`.** Choose the files, narrow them with filters, and pick one or more actions. You see every file before and after, nothing changes before you agree, and one undo takes all of it back. It works in the window and in the terminal.
- **`/` lists the commands** as you type, and shows what is still missing. Tab completes.
- **Everyday words, without the language model:** ages and dates (`files older than a year`), several kinds at once (`pictures and music`), several limits in one sentence (`move all java files modified last month which are above 50 kb into Old Code`), and `except`.
- **Lists have filters** (Desktop): type, size and date above the list, and a click on a heading sorts it.
- **Answers come where you expect them** (Desktop). A question is answered in the chat, one file is a card in the chat, and a group of files gets one tab with ticks. Each workspace keeps its own tabs and chat.
- **Safer plans.** Files that belong to an installed program are left out, with a way to include them. Saved web pages stay whole. Big plans are shown by folder, and you can leave out any part.
- **Duplicates in groups** (Desktop): every copy with its folder, and which one stays.
- **Reading files is gentler.** Syami reads slowly while you use the computer and faster when you don't. Settings can change that. Very long files are read last, so the others don't wait.
- **Faster:** the window opens sooner, workspaces switch at once, and searches answer while files are being read.
- **Settings for every workspace** (Desktop), not only the open one, with totals, and one card for each model.
- **Clear your history** in the window (Desktop). The terminal has `/history clear`.
- **Fixed:** "Update now" starts at once; updating or removing Syami no longer fails because it is still closing; time estimates are far closer; sizes are counted as Windows counts them.
- **Licence.** From this version on, Syami is under the **GNU General Public License, version 3**. You may still use, study, change and share it for free; a changed version that you share must be open too. The name, the logo and the dragon are not part of that licence. Versions up to 1.0.0 stay under the MIT License.

## Highlights

- **Search across 144 file types** by words, by meaning and by file details: PDF, Word, PowerPoint, Excel, OpenDocument, Markdown, text, source code, configuration files, HTML, RTF, e-mail (`.eml`), EPUB and Jupyter notebooks. Built-in Windows OCR for screenshots, photos of documents and scanned PDFs. Optional visual photo search.
- **Safe file management:** create folders, move, copy, rename, sort, batch rename, find duplicates, clean up and delete (Recycle Bin only). Every change is previewed, needs an explicit `yes`, is journaled, is finished or rolled back safely after a crash, and can be undone with `/undo` for 30 days.
- **Multi-step and conversational requests:** `create a folder Notes inside University and move all markdown files there`, follow-ups such as `move 1 to that folder` or `actually copy it instead`, a side question in the middle of a task and `resume`. A request to move while keeping the originals asks whether you meant copy or move.
- **Workspace exploration:** overviews, file-type breakdowns, folder trees, folder contents and full listings, in workspaces with one or several folders.
- **Compact index:** half-precision vectors and quick removal of old index snapshots keep the search index small.
- **Optional local language model (Qwen3.5 4B):** reads requests in everyday English or Hinglish. Its output is validated by code and goes through the same preview and `yes`; it warms up in the background after indexing.

## Install

**Command line:** download `Syami-v1.0.1-Windows.zip`, unblock it (Properties → Unblock), extract it, and double-click `setup.cmd` in the `syami-1.0.1` folder. Then open a new terminal and type `syami lockin`.

**Desktop:** download `Syami-Desktop-v1.0.1-Windows.zip`, unblock and extract it the same way, and double-click `install-desktop.cmd`. Syami is then in your Start menu.

Each download's SHA-256 is published with it. Requirements: Windows 10/11 64-bit, Python 3.12 (64-bit; setup offers to install it), about 3 GB free disk during setup, 8 GB of RAM (about 3 GB more free for the language model), a network connection once for setup. Desktop also needs Microsoft Edge, which is part of Windows. Details: `docs/SETUP.md`.

## If you already have Syami

**1.0.0:** Syami offers the update by itself. Choose **Update now** in the window, or type `syami update` in a terminal. It downloads about 1 MB, and your workspaces, index, settings, history and models stay. If you use both Desktop and the command line, update both.

**0.1.0** can't update itself. In its folder run `.\setup.cmd --remove-command`, delete that folder, and install 1.0.1 as above. Your index and settings are used again.

## Known Limitations

- Windows 10/11 (64-bit) only. The packages are not signed with a publisher certificate, so Windows may ask before it runs their setup files.
- Search quality has been measured on test collections, not yet on many people's real files.
- Syami organises files but does not create or edit their contents, convert, compress or extract archives, merge folders, or send files anywhere; such requests get a plain answer instead.
- Full paths of 260 characters or more are skipped unless Windows long-path support is enabled.
- Scanned PDFs are OCR-processed up to the first 50 pages.
- Recycle Bin deletion and cross-drive moves require NTFS internal drives with the Recycle Bin enabled and enough free margin.
- Background warm-up of the language model is skipped on systems with 8 GB of RAM or less; everything except free-form wording works without the model.
- With the language model on, file and workspace folder names may reach the (local) model as session context; file contents found by search never enter its prompts.

## What 1.0.0 brought

The Desktop window, updates from inside Syami, indexing in the background, the language model with one button, exclusions that work at once, and models that run without PyTorch. Details: [release page of 1.0.0](https://github.com/SynshAmi/Syami/releases/tag/v1.0.0).
