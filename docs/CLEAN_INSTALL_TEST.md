# Clean-install test

Run this before handing a build to anyone. It checks that a person with only the ZIP and this guide can install,
use, restart and remove Syami. Record the result in the table at the end. A build is "clean-install tested" only
when every step passed on a machine that never had Syami, uv or its caches.

**Automated where it can be:** copy the release ZIP, its `.sha256` and `tools\clean_install_check.ps1` to the
machine, then in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\clean_install_check.ps1 -Zip .\syami-<version>-<commit>.zip
```

It checks the machine is clean, runs steps 1-3, 6-8 itself (you answer setup's questions), uses the installed copy
once on a test folder of its own (index, a search by meaning, a move with undo, a restart: a separate data folder,
so your first run in step 9 is still a first run), walks you through steps 9-15 asking pass or fail, checks the
uninstall, and writes `syami_clean_install_<time>_<ending>.md` next to the ZIP on every ending: `complete`,
`python-missing` (pass 1 on a machine without Python: install Python 3.12.10, delete the unzipped folder, run it
again in a new window) or `not-clean`. `-ExecutionPolicy Bypass` applies to that one
process. If Python is missing it stops after step 4 and tells you to install it and start again. **It stops at once
on an account that is not clean** (uv, a model cache or Syami data present), because step 15 deletes Syami's data
folder. Its own automatic use approves only a move inside its own test folder and never uses the Recycle Bin.
`-Rehearsal` (developers only) needs an explicit `-Target` outside your own folders.

## Machine

Use one of:
- a new Windows user account on a normal PC (Settings → Accounts → Other users → Add account). A local account is
  enough;
- a Windows 10/11 virtual machine (for example Hyper-V "Quick Create", or the free Windows development VM).

The account must have **no** `.venv`, no uv (`where uv` finds nothing), no `%USERPROFILE%\.cache\huggingface`,
and no `%LOCALAPPDATA%\Syami`. Note the Windows version, RAM, CPU and free disk space. 8 GB of RAM is the minimum
to test.

## Steps

| # | Do | Expected |
|---|---|---|
| 1 | Copy the release ZIP and its `.sha256` to the machine. In PowerShell: `Get-FileHash <zip>` | The hash equals the one in the `.sha256` file |
| 2 | Unzip to a folder with a space in its path, for example `Documents\My Apps\syami` | One folder, `syami-<version>`, containing `setup.cmd`, `syami.cmd`, `bin`, `src`, `docs`, `RELEASE.txt` |
| 3 | Double-click `syami.cmd` **before** setup | "Syami is not set up in this folder yet … Double-click setup.cmd", then it waits for a key |
| 4 | If Python 3.12 is not installed: double-click `setup.cmd` | "Syami needs Python 3.12 (64-bit), and it was not found", with the download link |
| 5 | Install Python 3.12.10 from https://www.python.org/downloads/release/python-31210/ ("Windows installer (64-bit)", file `python-3.12.10-amd64.exe`; tick "Add python.exe to PATH", then Install Now) | |
| 6 | Double-click `setup.cmd` | Step 1 ok. If uv is missing it asks to install it: type `yes`. Step 2 installs about 66 packages; step 3 installs the search model from the included copy ("ready, and it loads without the network: ok", no download); step 4 ok; step 5 asks to add the `syami` command: type `yes`; step 6 offers the language model (about 2.7 GB) and visual search (about 610 MB): type `yes` to test a one-step install (it downloads), or Enter to skip; "Setup complete". Time it |
| 7 | Run `.\setup.cmd --check` in PowerShell, then once more with the network off | Step 5 "set up: ok"; "Everything is in place." both times; exit code 0 |
| 8 | Run `setup.cmd` again | It finishes quickly, changes nothing important, "Setup complete" |
| 9 | Open a **new** terminal in another folder (`cd $HOME`) and type `syami lockin` | The greeting and the folder question. Choose **Specific folders** and pick a small test folder (copy a few documents, PDFs and pictures into it first), name it, then **type `yes`** (Enter alone must not start it). Expect "Workspace … created. Preparing N files for search" |
| 10 | Wait, then `/status` | The files are found, then read: "Searchable" counts them "by their contents" (pictures without text "by name and details only"), "Progress" says all files are ready, and "Search by meaning" is available |
| 11 | Search for something by meaning, not by its exact words | The right file is among the first results |
| 12 | Run a small task: `move <a file> to <another test folder>`, type `yes`, then `/undo` | Preview, done, undone |
| 13 | `/quit`, then double-click `syami.cmd` in the Syami folder | "Welcome back"; the index is still there; searching works at once |
| 14 | Close the window with the X during indexing (add a bigger folder first), then start again | It continues; `/status` shows no error |
| 15 | Uninstall per SETUP §9: `.\setup.cmd --remove-command`, then delete `%LOCALAPPDATA%\Syami` and the folder | A new terminal no longer knows `syami`; nothing of Syami remains apart from uv's and Hugging Face's caches (§9 item 4) |

Note anything confusing in the wording, as well as failures: the test also checks the instructions.

## Record

| Date | Build (zip name, sha256) | Machine (Windows, RAM, CPU) | Steps passed | Setup time | Problems |
|---|---|---|---|---|---|
| 2026-12-15 | syami-0.1.0-1690203ed0.zip, 8bb6f223… | **Rehearsal, not a clean test:** the development laptop (Windows 11, 23.7 GB, i5-13450HX), warm uv and Hugging Face caches, uv forced offline | 1, 2, 3, 6 (no uv or Python install needed), 7 (with uv forced offline; the network itself was not switched off), 8; 9-13 driven by a script through the installed copy, not a terminal; 5 and 14-15 not done | 79 s (warm caches) | None. Not shown: installing Python and uv, the model download, a terminal session, the PATH command, uninstalling (D-126) |
| | | | | | |
