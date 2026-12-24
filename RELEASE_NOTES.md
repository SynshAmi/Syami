# Syami v1.0.0 Release Notes

**Syami** is a local-first file search and organising assistant for Windows 10/11 (64-bit). It runs in a terminal, entirely on your computer: no cloud service, no account, no telemetry.

## New in v1.0.0

- **Exclusions work at once,** on every search, photo search, list, duplicate and clean-up suggestion, in every window and after a restart. Only files already being read at that moment (a few at most) are read to their end, and the result is thrown away. Left-out folders still show in `list folders`, marked. Your files are never touched.
- **Leave files or folders out before the first indexing.** The first start asks; Enter means no. Syami never leaves out a dataset on its own.
- **Installing the language model keeps what works.** The model file is reused from Ollama or the Hugging Face cache if it is already there, each piece is installed on its own, running it again does only the rest, and a failure says which piece and why.
- **Leaving while files are being prepared asks first:** Enter waits until they are ready, `STOP` closes now (after 30 seconds at most). Nothing is prepared after Syami closes, and the rest continues next time.
- **Searches count only matches.** `more` still shows files that match less closely. The order of results is unchanged.
- **Model downloads trust only the public certificate authorities in Python's `certifi` list.** A network or security program that inspects secure connections with its own certificate will make a model download fail, with that reason.
- **Everyday files become searchable much sooner.** Syami now reads documents, notes and photos before bulk data, reads several files at once, and prepares photos for visual search alongside the rest. In our test on a mixed folder of 1,011 files, about half of the files were searchable after about 45 seconds; before this change, reaching that same halfway point took about 15 minutes. Indexing the whole folder still took about 18 minutes, the same as before: large generated data files take as long as ever, but now come last. Measured on one laptop; your times will differ.
- **More generated clutter is left out by default:** folders marked as caches (`CACHEDIR.TAG`), and `cache`, `dist` and `build` folders inside a hidden tool folder. `/exclusions` shows both rules and can switch them off.
- **Setup can install Python 3.12 for you.** If it is missing, `setup.cmd` offers the official installer, checks its published SHA-256 and signature, and installs it for your user only.
- **A simple uninstall.** Double-click `uninstall.cmd`. It shows what it removes, asks first, and asks separately about your index, settings and models. Your own files are never touched.

**If you downloaded v1.0.0 before 24 December 2026:** the ZIP was replaced that day, under the same version number, and the first six points above are new in it. Replace your copy: close Syami, delete its old folder, extract the new ZIP and run its `setup.cmd`. Your workspaces, index and history are kept, and no upgrade of the database is needed.

**Upgrading from v0.1.0:** extract this version into its own folder, run its `setup.cmd` and type `yes` for the `syami` command, start it once, then delete the old folder. Your workspaces, index and history carry over. The first start upgrades the index database and keeps a backup copy first; v0.1.0 cannot open the upgraded database (`docs/SETUP.md`, section 7a, explains how to go back).

## Highlights

- **Search across 144 file types** by words, by meaning and by file details: PDF, Word, PowerPoint, Excel, OpenDocument, Markdown, text, source code, configuration files, HTML, RTF, e-mail (`.eml`), EPUB and Jupyter notebooks. Built-in Windows OCR for screenshots, photos of documents and scanned PDFs. Optional visual photo search.
- **Safe file management:** create folders, move, copy, rename, sort, batch rename, find duplicates, clean up and delete (Recycle Bin only). Every change is previewed, needs an explicit `yes`, is journaled, is finished or rolled back safely after a crash, and can be undone with `/undo` for 30 days.
- **Multi-step and conversational requests:** `create a folder Notes inside University and move all markdown files there`, follow-ups such as `move 1 to that folder` or `actually copy it instead`, a side question in the middle of a task and `resume`. A request to move while keeping the originals asks whether you meant copy or move.
- **Workspace exploration:** overviews, file-type breakdowns, folder trees, folder contents and full listings, in workspaces with one or several folders.
- **Compact index:** half-precision vectors and quick removal of old index snapshots keep the search index small.
- **Optional local language model (Qwen3.5 4B):** reads requests in everyday English or Hinglish. Its output is validated by code and goes through the same preview and `yes`; it warms up in the background after indexing.

## Install

1. Download `Syami-v1.0.0-Windows.zip` and check its SHA-256 (published with the release).
2. Unblock the ZIP (Properties → Unblock), extract it, and double-click `setup.cmd` in the `syami-1.0.0` folder.
3. Open a new terminal and type `syami lockin`.

Requirements: Windows 10/11 64-bit, Python 3.12 (64-bit; setup offers to install it), about 3 GB free disk during setup, 8 GB of RAM (about 3 GB more free for the language model), a network connection once for setup. Details: `docs/SETUP.md`.

## Known Limitations

- Windows 10/11 (64-bit) only, terminal interface (`syami lockin`); Syami is a folder set up with `setup.cmd`, not an installer.
- Search quality has been measured on test collections, not yet on many people's real files.
- Syami organises files but does not create or edit their contents, convert, compress or extract archives, merge folders, or send files anywhere; such requests get a plain answer instead.
- Full paths of 260 characters or more are skipped unless Windows long-path support is enabled.
- Scanned PDFs are OCR-processed up to the first 50 pages.
- Recycle Bin deletion and cross-drive moves require NTFS internal drives with the Recycle Bin enabled and enough free margin.
- Background warm-up of the language model is skipped on systems with 8 GB of RAM or less; everything except free-form wording works without the model.
- With the language model on, file and workspace folder names may reach the (local) model as session context; file contents found by search never enter its prompts.
