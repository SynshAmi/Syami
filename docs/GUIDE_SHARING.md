# Guide B: sharing Syami with friends

For the owner. Section 4 is written so you can forward it as it is to a friend who has never used Python.

## 1. What to share

Two files from `dist\`, built from a commit:

- `syami-<version>-<commit>.zip`: the program, its pinned package list, the launchers and the user guides
  (README, SETUP, USER_GUIDE);
- `syami-<version>-<commit>.zip.sha256`: its checksum.

Nothing else: no `.venv`, no models (setup downloads the search model from its publisher), and never your
`%LOCALAPPDATA%\Syami` (your index and history). A ZIP named `-worktree` is a test build: don't share it.

## 2. Build and check the ZIP

```powershell
.venv\Scripts\python tools\build_release.py      # from the committed HEAD
.venv\Scripts\python tools\build_release.py      # again: the printed sha256 must be the same
Get-FileHash dist\syami-*.zip                     # equals the hash in the .sha256 file
```

Before the first share, run the clean-install test ([CLEAN_INSTALL_TEST.md](CLEAN_INSTALL_TEST.md), automated by
`tools\clean_install_check.ps1`) once on a fresh Windows account. It checks exactly the steps in section 4. The
outside-user test itself is in [OUTSIDE_USER_TEST.md](OUTSIDE_USER_TEST.md).

Send both files by any channel (a shared drive, a USB stick, or attached to a GitHub release of the repository).
Tell your friend the SHA-256 by another channel (a message) if you want them to be able to tell a damaged or
altered download from a good one.

## 3. What your friend needs

- Windows 10 or 11, 64-bit, with 8 GB of RAM or more;
- **Python 3.12.10, 64-bit** from python.org (setup explains this if it is missing);
- about 3 GB free for setup, plus room for the index (a small fraction of the indexed files' size), and Syami
  always leaves 10 GB free on its drive;
- an internet connection once, during setup.

No GPU, no account, no other software. Setup installs uv (a package installer) for the user after asking.

## 4. Instructions for your friend

> **Installing Syami**
>
> 1. Save the ZIP. Right-click it → **Properties** → if there is an **Unblock** box, tick it → OK. (Otherwise
>    Windows may ask "Do you want to run this file?" for each step; that is also fine: choose Run.)
> 2. Optional, to check the download: in PowerShell, `Get-FileHash <path to the zip>`; the long number must match
>    the one I sent you.
> 3. Right-click the ZIP → **Extract All…** into the folder where Syami should stay, for example
>    `Documents\Apps`. You get a folder `syami-<version>`. Don't move it later (if you do, run step 5 again).
> 4. If you don't have Python 3.12: install **Python 3.12.10** from https://www.python.org/downloads/release/python-31210/ (the
>    "Windows installer (64-bit)"), and tick **"Add python.exe to PATH"** on its first screen.
> 5. In the Syami folder, double-click **setup.cmd**. If it asks to install uv, type `yes` and press Enter. It
>    then installs Syami's components (a few minutes, about 1.3 GB) and the search model. Then it asks to add the
>    `syami` command: type `yes`. Last, it offers two optional extras with their sizes: the local language model
>    (about 2.7 GB) and visual search (about 610 MB); type `yes` for the ones you want, or press Enter to skip.
>    Wait for "Setup complete".
> 6. Open a **new** terminal (Start → "Terminal" or "PowerShell") and type `syami lockin`.
>
> **First start**
>
> Syami asks which files to get ready for searching. Choose **Specific folders** and pick a folder or two you know
> (Documents, a course folder), then name the workspace. It prepares them in the background; `/status` shows
> progress. Leave it open a while the first time; closing is safe, it continues next time.
>
> Then just type what you remember about a file: `notes about photosynthesis`, `pdfs from last week`,
> `invoice 4471`. To change files: `move 2 to D:\Archive`, `rename 1 to report.pdf`, `delete 3`. You always see a
> preview first and nothing happens until you type `yes`; `/undo` reverses it. `/help` lists everything,
> `/quit` leaves.
>
> More folders later: `/folders add <path>`. Separate sets: `/workspaces new <name>`, `/workspaces use <name>`.
>
> **Your data** stays on your computer, in `%LOCALAPPDATA%\Syami`. Nothing is uploaded and there is no account.
> Syami only reads your files, and changes them only after your `yes`; deletes go to the Recycle Bin.
>
> **Removing it:** in the Syami folder run `.\setup.cmd --remove-command`, then delete the Syami folder and
> `%LOCALAPPDATA%\Syami`.

## 5. Known limitations to mention

- Windows only, terminal only, and no installer: it is a folder set up by `setup.cmd`.
- The first indexing of a big folder takes a while and needs the session left open; a single folder with many
  thousands of files directly inside it is slow to scan if Syami is closed and reopened often.
- Files Syami can't read are found by their name only (words of the name, `name:` or the exact name), not their contents.
- Files whose full path is 260 characters or longer are not indexed while Windows' long-path support is off.
- A quoted phrase that runs across a line or paragraph break can be missed; quote part of one line instead.
- OCR needs a Windows display language with OCR support; scanned PDFs are read for their first 50 pages.
- Visual search and the local language model are optional extras with extra downloads (SETUP section 4); the
  language model needs a manual download of two pieces and is not needed for searching.
- Tested on one laptop (24 GB of RAM); 8 GB and 16 GB machines, the GPU and other drive setups are not yet measured.

## 6. When a friend has a problem

| They see | Tell them |
|---|---|
| "Syami needs Python 3.12 (64-bit)" | Step 4, then setup.cmd again |
| Setup stopped while installing | Usually the network; run setup.cmd again, it continues |
| `syami` is not recognised | Open a new terminal; or run setup.cmd again and type `yes` at the last step; or double-click `syami.cmd` in the folder |
| "Windows protected your PC" or "Do you want to run this file?" | The ZIP came from the internet; choose Run (or Unblock the ZIP before extracting, step 1) |
| Search finds nothing yet | `/status`: it is still reading; leave it open |
| Anything else | Ask for `setup.log` (in the Syami folder) or `%LOCALAPPDATA%\Syami\logs\syami.log` and `RELEASE.txt`. The log holds no file contents or searches |

Full troubleshooting: SETUP.md section 8 (in their ZIP).

## 7. Updates

Build a new ZIP and send it. Your friend extracts it to a **new** folder, runs its `setup.cmd` (and types `yes`
for the command, which now points to the new folder), starts Syami once, and then deletes the old folder. Their
data carries over; if the database layout changed, a backup copy is kept first (SETUP section 7a).
