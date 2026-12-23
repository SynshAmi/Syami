# Guide A: using Syami on your own laptop

For the owner who develops Syami and also uses it every day. Everything here is in more detail in
[SETUP.md](SETUP.md) and [USER_GUIDE.md](USER_GUIDE.md).

## 1. Install once

Your development folder already has `.venv`. It can be your everyday copy:

1. In PowerShell, in the Syami folder: `.\setup.cmd`. It checks and completes the environment and the search
   model (it never removes your dev tools), then asks about **the `syami` command for any terminal**: type `yes`.
2. Close the terminal and open a **new** one, anywhere. Type `syami lockin`.

`.\setup.cmd --check` confirms everything, including the command, without changing anything.

If you would rather keep daily use separate from development, unzip a release into its own folder (for example
`%USERPROFILE%\Apps\syami`) and run `setup.cmd` there instead: the command then points at that copy. The two
keep their data apart: a `git clone` uses `%LOCALAPPDATA%\Syami-dev`, an unzipped release `%LOCALAPPDATA%\Syami`.

## 2. Start and stop

| To | Do |
|---|---|
| Start a session | `syami lockin` in any terminal (or `syami` on its own) |
| Leave | `/quit` (Syami finishes its current step first, so it can continue next time) |
| Run one search without a session | `syami search kalman notes` (add `--json` for scripts) |

## 3. Your existing data comes along

Syami keeps everything in its data folder (`%LOCALAPPDATA%\Syami`, or `Syami-dev` for a `git clone`), not in the program folder. If you have used Syami before, the
next start opens the same workspaces and continues indexing them. If this version has a newer database layout, the
first start keeps a full copy first (`syami.db.pre<NN>.bak`, shown under "Backup" in `/status`) and then upgrades;
[SETUP.md](SETUP.md), section 7a, explains how to go back.

Check what an existing index covers **before** leaving a session open: `/workspaces`, then `/folders`. If it
covers more than you want indexed (for example your whole user folder), either:

- remove that folder from the workspace (`/folders remove <number>`) and add the ones you want; or
- start fresh: close Syami, rename `%LOCALAPPDATA%\Syami` to `Syami.old` (nothing is deleted; rename it back to
  undo), and start again: Syami asks what to index.

## 4. Workspaces and folders

The first start asks what to index. **Specific folders** (picked in a Windows folder window) is the best start:
add a few folders you search often, check that it works, then add more.

```text
/workspaces new Uni               a new workspace
/folders add D:\Uni\Semester 3    add a folder to the active workspace
/workspaces use Uni               switch; searches look in the active workspace
/folders                          what the active workspace covers
/search all kalman notes          search every workspace once
```

System, program and application-data folders are always left out (`/exclusions why <path>` explains any path).

## 5. Making your files searchable

This is automatic: Syami looks for new and changed files when a session starts, when you add a folder, every 30
minutes, and on `/scan`, and reads them in the background while you search. Leave the session open for the first
indexing of a big folder; closing is always safe and the next start continues where it stopped.

Optional extras (SETUP section 4): visual search for photos (`syami models import clip-vit-b-32-laion2b`, after
its download), and the local language model, on by default above 8 GB of RAM once installed.

## 6. Searching and changing files

- Type what you remember: `notes about kalman filters`, `pdfs from last month`, `invoice 4471` (text in a scan),
  `name:telemetry`. Then `more`, `details 2`, `open 2`, `show 2 in Explorer`.
- File tasks: `move 1-3 to D:\Archive`, `rename 2 to notes-2024.pdf`, `delete 2` (Recycle Bin only),
  `sort D:\Downloads by type`, `find duplicates`. Every task shows a preview and runs only after `yes`.
- `/undo` reverses the last task; `/history` lists the last 30 days.

## 7. Progress, pause and resume

| Command | Shows or does |
|---|---|
| `/status` | folders, what is searchable, files still to read, search model, storage and free space |
| `/pause`, `/resume` | stop or restart preparing files in the background (search keeps working) |
| `/scan` | look for new and changed files now |

Syami pauses on its own if indexing would leave less than 10 GB free on its drive; free some space, then `/scan`.

## 8. Where your data is

| What | Where |
|---|---|
| Index, workspaces, task history, settings, imported models, log | `%LOCALAPPDATA%\Syami` (`syami.db`, `lancedb\`, `settings.json`, `models\`, `logs\syami.log`) |
| Downloaded search and visual models | `%USERPROFILE%\.cache\huggingface` |
| The program | the Syami folder (with its `.venv`) |
| Your own files | where they are: only read, and changed only by tasks you approved |

## 9. Development and your real data

- Tests and benchmarks never use `%LOCALAPPDATA%\Syami`: every test sets `SYAMI_HOME` to a temporary folder
  (`tests/conftest.py`), and benchmarks write only to scratch folders under their disk guard.
- A run from the git checkout without `SYAMI_HOME` uses `%LOCALAPPDATA%\Syami-dev`, never the installed copy's
  `%LOCALAPPDATA%\Syami` (a checkout is recognised by its `.git`).
- To try a development change by hand with a throwaway data folder:
  `$env:SYAMI_HOME = "$env:TEMP\syami-dev"; .\syami.cmd` (that terminal only).
- `SYAMI_HOME` is the only setting that moves the data folder. Do not set it permanently unless you mean to.
- An old `data\` folder inside the repository (git-ignored) is not used by Syami unless `SYAMI_HOME` points at it.
