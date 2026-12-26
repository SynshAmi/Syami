# Syami v1.0.0 Release Notes

**Syami** is a local-first file search and organising assistant for Windows 10/11 (64-bit). It runs entirely on your computer, in a terminal or in a window of its own: no cloud service, no account, no telemetry.

## In short

- Syami Desktop: the same search, assistant, previews and undo in a window
- Syami tells you about new versions and installs them when you say so
- Indexing can go on in the background after you close Syami

## New in v1.0.0

- **Syami Desktop.** A window with your workspaces, search, file lists and the assistant side by side, in dark or light. It has its own download and installer, and uses the same workspaces, index, history and settings as the command line; both can be open at once.
- **Updates.** Syami looks for a newer version when it starts and says so in one line; `syami update` (or **Update now** in the window) installs it in place. Nothing has to be deleted, unzipped or set up again, and your workspaces, index, settings and models stay. If anything fails, the version you had is put back. `syami update --off` stops the looking. The check asks GitHub for one small file and sends nothing about you or your files.
- **Smaller, and quicker to answer.** The search and photo models now run without PyTorch: Syami's components take 0.4 GB of disk instead of 1.1 GB and about 150 MB to download, the first search after a start takes about 2 seconds instead of 14 (measured on one laptop), and an open Syami uses less than half the memory. The models, the results and existing indexes are the same.
- **Indexing in the background.** If you leave while files are being read, Syami asks whether to go on in the background without a window. It ends by itself when the files are ready. To stop instead, choose that in the window, or type `/pause` in a terminal before leaving; the rest is read next time.
- **Themes** (Desktop): files with similar text, suggested as groups you can hide.
- **Search by meaning uses only the exact model it was made with.** A different revision that another program left on the computer is no longer used.
- **`/status` and searches no longer wait for the language model to load.**
- **Attached files are what a request is about.** With a file attached, `rename to Graphs-DMS`, `move this to Archive` or `delete` needs no file name; Syami asks only for what is missing. Files you name yourself always come first.
- **The language model with one button** (Desktop): offered once at the first start and always in Settings, with its progress, while you go on working. Skipping it changes nothing else.
- **Close several tabs at once** (Desktop): right-click a tab.
- **Exclusions work at once,** on every search, photo search, list, duplicate and clean-up suggestion, in every window and after a restart. Only files already being read at that moment (a few at most) are read to their end, and the result is thrown away. Left-out folders still show in `list folders`, marked. Your files are never touched.
- **Leave files or folders out before the first indexing.** The first start asks; Enter means no. Syami never leaves out a dataset on its own.
- **Installing the language model keeps what works.** The model file is reused from Ollama or the Hugging Face cache if it is already there, each piece is installed on its own, running it again does only the rest, and a failure says which piece and why.
- **The language model comes from Syami's own release page,** in two parts that Syami joins and checks. You need no Ollama and no account.
- **Licences in one place:** `THIRD_PARTY_NOTICES.md` lists the models, fonts and components with their authors.
- **Searches count only matches.** `more` still shows files that match less closely. The order of results is unchanged.
- **Model downloads trust only the public certificate authorities in Python's `certifi` list.** A network or security program that inspects secure connections with its own certificate will make a model download fail, with that reason.
- **Everyday files become searchable much sooner.** Syami now reads documents, notes and photos before bulk data, reads several files at once, and prepares photos for visual search alongside the rest. In our test on a mixed folder of 1,011 files, about half of the files were searchable after about 45 seconds; before this change, reaching that same halfway point took about 15 minutes. Indexing the whole folder still took about 18 minutes, the same as before: large generated data files take as long as ever, but now come last. Measured on one laptop; your times will differ.
- **More generated clutter is left out by default:** folders marked as caches (`CACHEDIR.TAG`), and `cache`, `dist` and `build` folders inside a hidden tool folder. `/exclusions` shows both rules and can switch them off.
- **Setup can install Python 3.12 for you.** If it is missing, `setup.cmd` offers the official installer, checks its published SHA-256 and signature, and installs it for your user only.
- **A simple uninstall.** For the Desktop app, use Windows Settings > Apps; for the command line, double-click `uninstall.cmd` in its folder. It shows what it removes, asks first, and asks separately about your index, settings and models. Your own files are never touched.

## Highlights

- **Search across 144 file types** by words, by meaning and by file details: PDF, Word, PowerPoint, Excel, OpenDocument, Markdown, text, source code, configuration files, HTML, RTF, e-mail (`.eml`), EPUB and Jupyter notebooks. Built-in Windows OCR for screenshots, photos of documents and scanned PDFs. Optional visual photo search.
- **Safe file management:** create folders, move, copy, rename, sort, batch rename, find duplicates, clean up and delete (Recycle Bin only). Every change is previewed, needs an explicit `yes`, is journaled, is finished or rolled back safely after a crash, and can be undone with `/undo` for 30 days.
- **Multi-step and conversational requests:** `create a folder Notes inside University and move all markdown files there`, follow-ups such as `move 1 to that folder` or `actually copy it instead`, a side question in the middle of a task and `resume`. A request to move while keeping the originals asks whether you meant copy or move.
- **Workspace exploration:** overviews, file-type breakdowns, folder trees, folder contents and full listings, in workspaces with one or several folders.
- **Compact index:** half-precision vectors and quick removal of old index snapshots keep the search index small.
- **Optional local language model (Qwen3.5 4B):** reads requests in everyday English or Hinglish. Its output is validated by code and goes through the same preview and `yes`; it warms up in the background after indexing.

## Install

**Command line:** download `Syami-v1.0.0-Windows.zip`, unblock it (Properties → Unblock), extract it, and double-click `setup.cmd` in the `syami-1.0.0` folder. Then open a new terminal and type `syami lockin`.

**Desktop:** download `Syami-Desktop-v1.0.0-Windows.zip`, unblock and extract it the same way, and double-click `install-desktop.cmd`. Syami is then in your Start menu.

Each download's SHA-256 is published with it. Requirements: Windows 10/11 64-bit, Python 3.12 (64-bit; setup offers to install it), about 3 GB free disk during setup, 8 GB of RAM (about 3 GB more free for the language model), a network connection once for setup. Desktop also needs Microsoft Edge, which is part of Windows. Details: `docs/SETUP.md`.

## If you already have Syami

Remove the old copy first (Desktop: Windows Settings > Apps; command line: its `uninstall.cmd`), and press Enter when it asks about your index, settings and models: they stay, and this version uses them. Then install as above. (v0.1.0 has no `uninstall.cmd`: run `.\setup.cmd --remove-command` in its folder, then delete that folder.) (An earlier copy cannot update itself; from this one on, `syami update` does it.)

## Known Limitations

- Windows 10/11 (64-bit) only. The packages are not signed with a publisher certificate, so Windows may ask before it runs their setup files.
- Search quality has been measured on test collections, not yet on many people's real files.
- Syami organises files but does not create or edit their contents, convert, compress or extract archives, merge folders, or send files anywhere; such requests get a plain answer instead.
- Full paths of 260 characters or more are skipped unless Windows long-path support is enabled.
- Scanned PDFs are OCR-processed up to the first 50 pages.
- Recycle Bin deletion and cross-drive moves require NTFS internal drives with the Recycle Bin enabled and enough free margin.
- Background warm-up of the language model is skipped on systems with 8 GB of RAM or less; everything except free-form wording works without the model.
- With the language model on, file and workspace folder names may reach the (local) model as session context; file contents found by search never enter its prompts.
