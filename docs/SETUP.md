# Setup

How to install, configure, start, check and remove Syami on a Windows computer. Every step is marked **mandatory** or **optional**. Syami downloads something only when you ask it to (setup, `/models install`, `syami update`). When it starts it also asks GitHub whether there is a newer version, which you can turn off (section 7a).

For using Syami once it runs, see [USER_GUIDE.md](USER_GUIDE.md).

## 1. Prerequisites (mandatory)

| Need | Detail |
|---|---|
| Windows 10 or 11, 64-bit | Syami is Windows-only (Windows APIs for the Recycle Bin, file identity, OCR, opening files). |
| Python 3.12, 64-bit | Check with `py -3.12 --version`. If it is missing, `setup.cmd` offers to install **Python 3.12.10** for your user and does so only after you type `yes`: it downloads the official installer from python.org, runs it only if both its published SHA-256 and the Python Software Foundation's digital signature check out, installs it in `%LOCALAPPDATA%\Programs\Python\Python312` without administrator rights, and leaves PATH, the `py` launcher, file associations and any other Python unchanged (remove it in Settings > Apps). If a Python 3.12 is already registered but does not start, setup does not touch it. To install it yourself instead: [python.org](https://www.python.org/downloads/release/python-31210/), "Windows installer (64-bit)", tick "Add python.exe to PATH". Later 3.12 releases are source-only, with no Windows installer. |
| [uv](https://docs.astral.sh/uv/) | The package manager that installs the pinned environment. If it is missing, `setup.cmd` offers to install it for your user (`pip install --user uv`) and does so only after you type `yes`. |
| Disk | About 0.5 GB for the environment (150 MB to download) and 90 MB for the search model. Optional: 0.6 GB for visual search, 2.7 GB for the language model. |
| Memory | 8 GB of RAM is enough without the language model. With it, about 3 GB more must be free. |
| Network | Once, for installation and model downloads. Afterwards everything works offline; only updates need it. |
| Terminal | Windows Terminal is recommended. The classic console works, with simpler graphics. |

No GPU is needed. Everything runs on the CPU (see section 4.3 for the optional GPU engine).

## 2. Install (mandatory)

There are two downloads with the same program inside: `Syami-v…-Windows.zip` for the command line, described here, and
`Syami-Desktop-v…-Windows.zip` for [the window on its own](#syami-desktop-on-its-own).

Unzip the first (or `git clone` the repository), then **double-click `setup.cmd`** in that folder, or run
`.\setup.cmd` from PowerShell there. It:

1. checks for Windows, 64-bit Python 3.12 (offering to install it, after a `yes`, if it is missing), about 3 GB of
   free space and uv;
2. installs the pinned environment into the folder's `.venv` (`uv sync --frozen --no-dev --inexact`);
3. installs the search model (what makes search by meaning work, 90 MB) if it is missing: from the copy included
   in the ZIP's `models` folder, each file checked against its pinned SHA-256, with no network. Without that copy
   (a `git clone`, or a file that fails its check) it downloads it from huggingface.co, showing progress; an
   interrupted download continues where it stopped when you run setup again. Then it checks that the model loads
   without the network;
4. checks that Syami starts;
5. offers **the `syami` command for any terminal**: type `yes` and it adds the folder's `bin` subfolder (which
   holds only a small `syami.cmd`) to your user PATH. Nothing else is registered. If another Syami folder's
   command was on the PATH, it is replaced, so `syami` always means one copy;
6. offers **Syami in the Start menu**: type `yes` and it adds one shortcut to your own Start menu, which opens Syami in a
   window (this needs Microsoft Edge, which is part of Windows). `setup.cmd --remove-shortcut` takes it out;
7. offers the **optional extras**, each with its size: the local language model (about 2.7 GB) and visual search
   (about 610 MB). Type `yes` to install one; anything else skips it, and `/models install` adds it later.

Choose where the folder lives **before** running setup (for example `Documents\Apps\syami`): the command points
at that folder, so moving it later means running `setup.cmd` again in the new place.

It prints a short line per step and keeps the full details (the installer's own output) in `setup.log` in the
folder. If something is missing it stops with a plain explanation, plus the end of the installer's output when
that helps. Running it again is safe: it completes or repairs the environment and skips what is already
there. It never touches Syami's data folder and never removes packages (`--inexact`). `setup.cmd --check` verifies
everything without changing anything or using the network. `setup.cmd --remove-command` takes the command off
your PATH again; `uninstall.cmd` removes Syami altogether (section 9).

The search model (`all-MiniLM-L6-v2`, Apache-2.0, about 90 MB) goes into Syami's model store
(`%LOCALAPPDATA%\Syami\models`). Its licence and notice are in `models\all-minilm-l6-v2` in the folder. Without
it Syami still works: search uses names, words and dates only, and says so; `/models install search` adds it later.
The language model and visual search are never included in the ZIP: each is downloaded only when you install it.

### Syami Desktop on its own

Unzip `Syami-Desktop-v…-Windows.zip` anywhere and **double-click `install-desktop.cmd`**. A small
window says what it installs, offers a Start menu shortcut and a desktop icon, and starts only when you choose **Install**.
It then:

- copies the program to `%LOCALAPPDATA%\Programs\Syami Desktop` and installs its components there (the same pinned ones);
- installs Python 3.12 (from python.org, checked as described in section 1) and uv for your user, only if they are missing;
- puts the search model in Syami's model store, if it isn't there yet;
- adds the shortcuts you ticked and **Syami Desktop** in Windows Settings > Apps, from which it can be removed.

It needs no administrator rights or terminal. It doesn't change the `syami` command or another copy of Syami, and it uses the same
workspaces, index, settings, history and models (section 6). Afterwards the unzipped folder can be deleted.

**To update it,** close its window, unzip the new version and run its `install-desktop.cmd`: the program is replaced, your data
stays. If it stops part-way (no network, for example), it says why; **Try again** continues.

### Both versions on one computer

You can install both, in either order.

- **Separate:** the download (84 MB each), the program folder, updating and uninstalling.
- **Shared, stored once** in `%LOCALAPPDATA%\Syami`: workspaces, index, search settings, history and the models Syami uses. Install
  an optional model from either version and both have it.
- **Not downloaded again:** the components (150 MB), as long as uv's download cache is still there.
- **Disk space:** the second version adds about 0.1 GB on the same drive, or about 0.5 GB on another one. Most of the 0.1 GB is the
  copy of the search model in its folder, which can repair the shared one without a network.

## 3. Start

| How | Command |
|---|---|
| From any terminal (after step 5 of setup; open a **new** terminal first) | `syami lockin` (a session). Also `syami` on its own, `syami models`, `syami search kalman notes --json` |
| Double-click | `syami.cmd` in the Syami folder (shown as **syami** when Windows hides file endings; **setup** next to it is the installer, not the everyday start) |
| From PowerShell, in the Syami folder | `.\syami.cmd`, `.\syami.cmd models` |

All three run the same program from the Syami folder's own `.venv`; the folder you start it from does not matter
and nothing is written there. If `.venv` is missing, the command says to run `setup.cmd` and names the folder. It
never installs or downloads anything. If a session started by double-click ends with an error, the window stays
open and points to the log.

**First start:** Syami asks what to index: folders you pick in a Windows folder window (where the choice starts), common locations (Documents, Downloads, Desktop, Pictures…), your whole user folder, or "not now" (add folders later with `/folders add <path>`). It then asks whether to leave out any files or folders inside them (Enter: no), names the workspace, shows a short summary with what is left out, and asks you to **type** `yes` to start: nothing is read before that, and pressing Enter alone does not answer it. It then says how many files it is preparing; while it works, a line under the input shows progress and the time left. Indexing runs in the background; `/status` shows progress. Later starts name the restored workspace, its folders and what Syami is doing.

**A new copy of Syami uses your existing data:** every copy unpacked from the release ZIP shares `%LOCALAPPDATA%\Syami`, so a fresh install restores your workspace instead of asking again. (A `git clone` is a development copy: it uses `%LOCALAPPDATA%\Syami-dev` instead, so development never touches an installed copy's data.) To try a first start without touching it, set `SYAMI_HOME` to an empty folder in that terminal first (section 5).

**First indexing takes a while:** each background cycle first looks through the folders, then reads the files. Looking through is quick (about 20 s for 65,000 files on the development laptop); reading takes much longer, from minutes for a few hundred documents to hours for tens of thousands of files, and keeps the processor busy meanwhile. Files can be found by their exact name as soon as they are found, and by their contents once read. Leave the session open until `/status` says all files are ready; quitting earlier is safe: the next start continues.

## 4. Optional components

### 4.1 Visual search (optional)

Find photos by what they show (`photos of a beach`, `similar to 3`). It uses CLIP ViT-B/32 trained on LAION-2B (MIT licence, about 610 MB to download).

The results are suggestions, and some will be wrong. The model works best with English words, and its authors recommend testing it before relying on it for any task ([more](https://github.com/SynshAmi/Syami/blob/master/THIRD_PARTY_NOTICES.md)). Don't use it to recognise faces or to watch people.

`setup.cmd` offers it at its step 7. To add it later, press **Install** in the window under Settings > Models, or in a Syami session type `/models install visual` (or run `syami models install visual` in a terminal): Syami shows the download size and the free space needed, asks for `yes`, downloads it from where it is published, checks every file against its published checksum, installs it and checks that it works. If the connection drops, running it again continues the download. Pictures are prepared for visual search in the background afterwards.

### 4.2 The local language model (optional)

With it, Syami understands free-form requests ("could you put the first two into my Pictures folder", Hinglish included), plain-words organising, style instructions, custom personalities and short general questions. Everything it proposes goes through the same checks and preview; it cannot change files on its own.

`setup.cmd` offers it at its step 7. Syami Desktop asks once, at its first start: **Install model** or **Skip for now**. To add it later, press **Install** in the window under Settings > Models, or type `/models install language` in a session (or `syami models install language`). In the window you can go on working meanwhile, see how far it is, and stop it; what was downloaded is kept for next time. It is two pieces, both installed together: the llama.cpp engine (release b12774, MIT licence) and the Qwen3.5 4B model (Apache-2.0), which comes from Syami's own release page. You don't need Ollama or any account. The download is about 2.7 GB; installing needs about 6 GB free for a while (2.7 GB afterwards). Syami asks for `yes` first, checks every file against its pinned checksum, and finishes with a test request. `/models` shows what is installed.

- **A copy you already have is used.** Before downloading, Syami looks in its own model folder, then in Ollama's (after `ollama pull qwen3.5:4b`), then in the Hugging Face cache, for exactly this model file, and checks it. Ollama's file is shared, so it takes no more space, when both are on the same drive and the drive allows it (NTFS does); otherwise it is copied. Syami only reads Ollama's file. Removing the model from Ollama or from Syami leaves the other's working, and the space is free again once both are gone. A copy that fails its check is left as it is, and the model is downloaded instead. The engine isn't looked for in Ollama: it is always downloaded (about 24 MB).
- **Each piece is installed on its own.** If one fails, Syami names it, says why, and keeps the other. The language model counts as ready only when both are there and complete.
- **Running it again does only the rest.** It continues an unfinished download and replaces only a piece that is missing or damaged. `/models verify` checks every file in full; `/models` then marks a damaged one.

**Default:** once installed, the model is **on** when the computer has more than 8 GB of RAM and **off** at 8 GB or less. `/llm off` or `/llm on` in a session saves your choice, which then always wins. It loads on the first request that needs it (expect 20–40 s for the first answer on a laptop CPU, then a few seconds per request), and unloads after 10 idle minutes. `/llm status` and `/llm test` check it.

The llama.cpp binaries are not code-signed; a managed PC may block them, and Syami then reports the model as unavailable.

*Advanced:* `syami models import <model> [path] --yes` copies a model or engine you downloaded yourself (pinned by SHA-256 in Syami's catalog: the engine archive `llama-b12774-bin-win-cpu-x64.zip`, SHA-256 `44b70b20…1836`, unzipped; the model file, SHA-256 `a9d0a3e1…ac50`).

### 4.3 GPU engine (optional, not verified)

Syami can run the language model on an NVIDIA GPU through llama.cpp's Vulkan build: archive `llama-b12774-bin-win-vulkan-x64.zip` from the same release (SHA-256 `d29a16265d26ef7598209caaf1a544cbfa6abe2858c24b0ce4ae6bff87a76f22`), imported with `syami models import llama-cpp-b12774-vulkan <folder> --yes`. With `device` set to `auto` (the default), Syami uses a GPU with enough free memory and otherwise the CPU. This path has not been run on the reference laptop (the Vulkan build was never installed there), so treat it as unverified. The CPU engine is the supported configuration.

### 4.4 OCR (nothing to install)

Text in screenshots, photos of documents and scanned PDFs is read by Windows' built-in OCR during indexing. It needs a Windows display language with OCR support (Settings → Time & language → Language). Scanned PDFs are read for their first 50 pages.

## 5. Configuration

There is no configuration file to edit before the first start. Syami's choices are made in a session and saved to `settings.json`:

| Setting | Where it is changed | Saved under |
|---|---|---|
| Folders and workspaces | `/folders`, `/workspaces` | the database (`syami.db`) |
| Exclusions | `/exclusions` | the database |
| Language model on or off, device, idle time | `/llm on`, `/llm off` | `settings.json` → `llm` |
| Preferences and saved personality | `/memory`, or "from now on, …" | `settings.json` → `preferences` |
| Mascot | `/mascot` | `settings.json` |
| Free space Syami always leaves on its drive (default 10 GB, from 1 to 10,000) | edit `settings.json` while Syami is closed: `"storage": {"min_free_gb": 20}` | `settings.json` → `storage` |

Environment variables:

| Variable | Effect |
|---|---|
| `SYAMI_HOME` | Use another data folder instead of `%LOCALAPPDATA%\Syami` (for tests, a second profile, or portable use). |
| `HF_HOME` | Standard Hugging Face variable: where Syami looks for a search or visual model that is already on the computer. Syami keeps its own models in its data folder. |

Syami never overwrites a `settings.json` it cannot read: it reports the problem and keeps the file.

## 6. Where data lives

Everything Syami creates is in one data folder, `%LOCALAPPDATA%\Syami` (or `SYAMI_HOME`):

| Path | Holds |
|---|---|
| `syami.db` | SQLite: the authoritative record of files, workspaces, exclusions, the task journal and history |
| `lancedb\` | Text chunks, filename rows and their vectors (derived; rebuildable from SQLite and the files) |
| `models\` | The models Syami verified and installed, and `manifest.json` |
| `downloads\` | Unfinished model downloads, kept so the next install continues them |
| `settings.json` | Settings, preferences, saved personality |
| `logs\syami.log` | The log: counts, states and error types. By rule it holds no document text, searches, conversation text, model prompts or outputs, and no full private paths |
| `desktop.json`, `desktop-themes.json`, `desktop-themes-found.json`, `desktop-examples.json` | How the window looks, its shortcut key, its themes and those you hid, and which example searches found files |
| `update-check.json` | When Syami last looked for a newer version, and the answer |
| `index.lock`, `tasks.lock`, `settings.lock` | Keep open Syami windows from indexing, changing files or saving settings at the same moment. Harmless when left behind |

Outside it (read only, when a model you already have is used): the Hugging Face cache (`%USERPROFILE%\.cache\huggingface`, or `HF_HOME`) for a search or visual model, and Ollama's store if you used Ollama. Your own files are only read, and changed only by tasks you approve.

Syami always excludes system and program folders, application data (including `%LOCALAPPDATA%` and `%TEMP%`), its own data folder, credentials and secret files. So folders you want to test with must live elsewhere (for example in your user folder).

## 7. Verify the installation

| Check | Command | Expected |
|---|---|---|
| Everything setup installed (no network, no changes) | `.\setup.cmd --check` in the Syami folder | "Everything is in place."; exit code 0 |
| The command, from another folder | in a new terminal: `cd $HOME`, then `syami models` | the model table; exit code 0 |
| A session | `syami lockin`, then `/status`, then `/quit` | the greeting; folders, index, queue and models; a clean stop |
| A search from scripts | `syami search <words> --json` | JSON with `"schema": "syami.search/1"` |
| Installed models | `syami models verify` | every installed model matches its hash |
| Language model (if installed) | in a session: `/llm test` | a real request answered |

Without the command on your PATH, use `.\syami.cmd` in the Syami folder instead of `syami`.

## 7a. Updating

Syami looks for a newer version when it starts, at most once an hour, and while it is open every six hours. It asks GitHub for one
small file and sends nothing about you, your files or your searches (GitHub sees your network address, as any website does). When
there is a newer one, the terminal says so in one line and the window shows a card with **Update now** and **Later**. Without a
connection nothing happens: Syami works as always.

| To | Command line | Desktop |
|---|---|---|
| Install the newest version | `syami update` | **Update now**, or Settings > Updates |
| Only look | `syami update --check` | Settings > Updates > Check for updates |
| Never look by itself, or do so again | `syami update --off`, `--on` | Settings > Updates |

**What an update does.** It downloads the package (about 1 MB, or 84 MB when the search model in the folder is missing, damaged or
an older one), checks it against its published SHA-256, unpacks it in a
subfolder (`.update`) of the Syami folder, and starts the new version's code once. Only if all of that works are the files
swapped, after Syami has closed. The new version must then start in place, or the old files are put back. If the computer stops in
between, the old version is put back at the next sign-in to Windows or the next start of `syami`. If Syami Desktop doesn't open after
an interrupted update, sign out of Windows and in again, or run its `install-desktop.cmd` again. When a version needs other components, they
are downloaded before the swap, and about 3 GB must be free. Files you added to the Syami folder stay. The folder keeps its name
(`syami-1.0.1`, for example), whatever version is in it; `syami --version` says which.

Your data is not part of it: workspaces, index, settings, history and models are never opened by an update. The new version may
upgrade the database's layout when it first starts, with a full copy kept (below). If you use the command line and Desktop, update
both: each is a program of its own, and an older one may refuse a database that a newer one has upgraded.

The checksum finds a damaged or incomplete download. The packages are not digitally signed, so their safety rests on the HTTPS
connection and on Syami's GitHub account.

### From an earlier copy, which can't update itself, or by hand

1. Unzip the new version to a **new** folder, double-click its `setup.cmd`, and type `yes` at step 5: the `syami`
   command now points to the new folder.
2. Start it once with `syami lockin`. If the new version needs a newer database layout, it first keeps a full copy
   of your index database in the data folder (`syami.db.pre<NN>.bak`, the size of `syami.db`), then upgrades.
   `/status` shows that copy as "Backup".
3. When it works, delete the old folder. Your data (`%LOCALAPPDATA%\Syami`) is shared by both and stays.

**Going back to the older version after a database upgrade.** An older Syami refuses a database a newer one has
upgraded ("Database schema version … is newer than this Syami"). To go back: close every Syami window. In
`%LOCALAPPDATA%\Syami`, rename `syami.db`, `syami.db-wal` and `syami.db-shm` (the last two only if present) to
`syami.db.new`, `syami.db.new-wal` and `syami.db.new-shm`, so the newer log files stay with their own database.
Then rename the backup (`syami.db.pre<NN>.bak`, the newest one) to `syami.db`, and run the old folder's
`setup.cmd` again so the `syami` command points back to it. Changes made after the upgrade are not in the
restored copy, so the older version finds and reads those files again. The newer `-wal` and `-shm` files must
never stay next to the restored copy. Once you no longer need the backup, you can delete it.

## 8. Troubleshooting

| Symptom | What to do |
|---|---|
| `syami` is not recognised as a command | Open a **new** terminal (a terminal that was already open keeps the old PATH). If it still isn't found, run `setup.cmd` again and type `yes` at step 5; `.\setup.cmd --check` says whether the command is set up. Until then, use `syami.cmd` in the Syami folder. |
| `syami` starts a different copy of Syami | Run `setup.cmd` in the folder you want: it points the command there and removes the other copy's entry. |
| `syami` says Syami is not set up | Double-click `setup.cmd` in the folder it names. |
| `setup.cmd` says Python 3.12 was not found | Type `yes` and setup installs it for your user (section 1). To do it yourself: install Python 3.12.10 from [python.org](https://www.python.org/downloads/release/python-31210/) ("Windows installer (64-bit)", tick "Add python.exe to PATH"), then open a new terminal and run `setup.cmd` again. Other versions (3.13, 3.14) are not used. |
| `setup.cmd` stopped at "Installing Syami's components" | Usually the network or a proxy. Check the connection and run `setup.cmd` again (it continues). `setup.log` has the installer's full message. |
| `setup.cmd` stopped at "Search by meaning" | The download needs the network once (huggingface.co). Run `setup.cmd` again when online. Without it Syami still runs, with name, word and date search only. |
| `setup.cmd` says there is not enough space | It needs about 3 GB on the drive of the Syami folder. |
| The language model does not start on a new Windows, or the desktop installer says the Visual C++ runtime is missing | The language model's engine needs Microsoft's Visual C++ runtime; the rest of Syami does not. Install it from Microsoft: <https://aka.ms/vs/17/release/vc_redist.x64.exe>, then open Syami again. |
| `uv` is not recognised | Install it (`py -3.12 -m pip install uv`) and open a new terminal, or run `py -3.12 -m uv sync --frozen`. If `py` is not recognised either, use the full path to Python (section 9). |
| `uv sync` picks another Python | `uv sync --frozen --python 3.12`. |
| `syami lockin needs an interactive terminal` | Run it in Windows Terminal or PowerShell directly, not piped or redirected. For scripts use `syami search <words> --json`. |
| `/status` says "Search by meaning: not set up"; searches say "Limited search" | Run `setup.cmd` again (needs the network once). |
| `/status` shows files "not read yet" after many sessions | The first indexing needs the session left open until the scan finishes and reading starts (section 3). A large folder takes hours, not minutes: on the development laptop a 65,000-file folder (mostly pictures and data files) was looked through in about 20 seconds, but reading it was estimated at about 6 hours of open sessions, using about 60 % of the processor meanwhile. |
| The time left in `/status` jumps around | It is measured from how fast each kind of file has been read recently (pictures several per second, large text or data files seconds each), and it shows no time until it has measured enough. A kind it hasn't read yet in this folder can still change the estimate. Read it as a rough guide. |
| `/status` says some paths couldn't be read | Usually files whose full path is 260 characters or longer, while Windows' long-path support is off (the default). Syami doesn't index them; everything else is unaffected. Moving the folder higher up (for example `C:\Data\...`) or shortening long folder names brings them in. Turning on Windows' long-path support (an administrator setting) has not been tested with Syami. |
| `/status` says indexing is **paused** for free space | Syami stops writing before free space on its drive falls below the reserve (10 GB by default). Search still works. Free up space on that drive, then type `/scan`. An invalid `storage` setting is ignored, and `/status` says so. |
| A folder is not indexed ("always excluded for safety") | `/exclusions why <path>` names the rule. System, program and application-data folders cannot be indexed. |
| A file you know exists isn't found by words | Files Syami cannot read (unsupported type, damaged file) are found by their name, not their contents: words of the name, `name:<part of name>` or the exact file name. Their names join search after the other files are read; until then, the exact file name works. `/status` counts them. |
| `photos of …` says visual search is unavailable | `/models install visual` (4.1); pictures are prepared in the background, so give it a minute. |
| A model install stopped or says "Not ready" | It names each piece, whether it is installed, and why one failed. Run the same install again (`/models install language` or `visual`): it keeps what is installed and continues the download. A download that doesn't match its published checksum is deleted, never installed. |
| A model download failed: what the reason means | "Name couldn't be looked up": no internet connection or a DNS problem. "Refused", "blocked", "didn't answer": a firewall, proxy or security software, or the site is down. "Security certificate couldn't be verified": check this computer's date and time; security software or a work or school network that inspects secure connections can also cause it, because Syami trusts only the public certificate authorities. Then import a copy you downloaded yourself (4.2, *Advanced*). Each attempt and its reason are in `logs\syami.log`. |
| No "OCR text" matches | Install a Windows language with OCR support. Images indexed while none was installed are not re-read automatically. Then remove the folder from Syami and add it back (`/folders remove`, `/folders add`; your files are not touched) to have its pictures and scans read. |
| A delete or move to another drive is refused | The preview says why: not an NTFS fixed drive, the Recycle Bin is off, too small for the item, or too full. Syami never makes room; empty the bin yourself if you want to. |
| A task stopped part-way | `/history` shows what was done; `/undo <#>` reverses the completed steps; an interrupted move to another drive is finished with `/finish <#>`. Syami also recovers interrupted tasks at start-up. |
| "Another Syami window is changing files at this moment" | Nothing was done here. Say yes again when the other window has finished. Windows releases the lock when that window ends, also after a crash. A window of an earlier copy can block file changes elsewhere for as long as it is open: close it. |
| `/llm on` says the model or engine is missing or failed | `/llm status` gives the reason; `/models install language` installs both pieces (4.2). Search keeps working on your words. |
| The first answer from the language model is slow | It loads on first use (20–40 s on a laptop CPU); later answers take a few seconds. |
| "Update check unavailable" | Syami couldn't reach GitHub, or nothing is published there. Everything else works; try `syami update` later. |
| "Syami was not updated" | It says why, and the version you had is in place. Close other Syami windows, let background indexing finish, and run `syami update` again: a download that was cut off continues. Details: `.update\apply.log` in the Syami folder. |
| Anything else | Details are in `%LOCALAPPDATA%\Syami\logs\syami.log` (or under `SYAMI_HOME`). |

## 9. Uninstall and clean up

The only things registered with Windows are the optional `syami` command (one entry in your user PATH), the optional
shortcuts and, for Syami Desktop installed on its own, its entry in Settings > Apps. If you choose **Always** for the search from any program, Syami also starts with Windows; choosing
anything else, or uninstalling, takes that back. There is no service or scheduled task.
**Syami Desktop on its own** is removed from Settings > Apps, which runs the same `uninstall.cmd`: other copies of Syami stay, and
so does the shared data unless you say yes to the second question. The unzipped download is not the installed program: `uninstall.cmd`
there removes nothing and tells you where to go. You can simply delete that folder and the ZIP.

To remove the command line version, close every session, open the Syami folder and **double-click `uninstall.cmd`** (or run `.\uninstall.cmd` in PowerShell). It lists what it will remove, then asks:

1. **`Uninstall Syami?`** `yes` removes the program from that folder (including `.venv`), the folder's `syami`
   command from your user PATH and its Start menu shortcut. Anything else changes nothing.
2. **`Delete Syami application data?`** `yes` also removes Syami's data in `%LOCALAPPDATA%\Syami`: workspaces, index,
   settings, task history and downloaded models. The Desktop and command line versions share it, so this affects both, and
   `/undo` can then no longer reverse earlier changes. Press Enter to keep it for the other version or a later install.

It removes only the files and folders Syami itself creates, by name. Files you added to the Syami folder stay,
and are named, except inside folders Syami made itself (`.venv`, `src\syami`, and `models`, `downloads` and `logs` in its data). The folders you indexed are never touched. It stops without removing anything if Syami is still running,
or if the folder is a `git clone`. If something could not be removed it says what, and can be run again.

**What stays, because other programs may use it** (remove it only if none does):

- uv and its download cache, if setup installed it: `py -3.12 -m uv cache clean`, then `py -3.12 -m pip uninstall uv`.
  If `py` is not recognised, write `& "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"` instead of `py -3.12`.
- Python 3.12, if setup installed it for you: Windows Settings > Apps. Remove uv first.
- Data kept in another place with `SYAMI_HOME` (section 5): delete that folder yourself.
- Models an earlier Syami downloaded into the Hugging Face cache (`models--sentence-transformers--all-MiniLM-L6-v2` and the CLIP model under `%USERPROFILE%\.cache\huggingface\hub`), the Ollama model (`ollama rm qwen3.5:4b`) and an llama.cpp folder you unzipped yourself.

**A release without `uninstall.cmd` (v0.1.0):** run `.\setup.cmd --remove-command` in its folder, then delete that folder and, if you want the data gone too, `%LOCALAPPDATA%\Syami`.

To start fresh while keeping the program, delete only `%LOCALAPPDATA%\Syami`; the next start asks what to index again. Files in the Recycle Bin from Syami's deletes stay there until you empty the bin.

## 10. About this package

Syami is shared as a ZIP of its source with a pinned environment: `setup.cmd` installs exactly the versions in
`uv.lock` into the folder. There is no standalone executable: LanceDB's native library, the llama.cpp
server and the models make a frozen build large and fragile. The ZIP includes one model, the 90 MB search model
(MiniLM, Apache-2.0, unmodified, with its licence and notice), so setup needs no model download; it is checked
against its pinned hash when installed. The optional models are never included: each is fetched by its own
command and checked against a pinned hash: CLIP (MIT) and llama.cpp (MIT) from their publishers, Qwen3.5 (Apache-2.0) from
Syami's own release page. `RELEASE.txt` in the folder names the exact version and commit; quote it when reporting a problem.
