# Syami Desktop: test on an account that already uses Syami

For the owner, on the Windows account where the command line is already in use. No second account is needed. Nothing here
resets, recreates or migrates Syami's data: Desktop opens the same folder the command line uses, and the database version
is the same (16) as in v1.0.0.

**Do not use the development folder for this test.** Code that runs from a git clone uses `%LOCALAPPDATA%\Syami-dev`, so
your workspaces would seem to be missing. Use the unzipped test build.

Each step says what it does to your data:

- **READ** changes nothing.
- **NORMAL** is what every start of Syami does: it opens the index, and adds or updates files that changed on disk.
- **CHANGES** alters real workspaces, rules or files. Use the test folder named in the step.

Run the commands in an ordinary PowerShell window.

## 1. Before you start

| # | Do this | Expect | |
|---|---|---|---|
| 1 | In your installed Syami: `/workspaces`, `/exclude list`, `/history`. Note the workspaces, file counts, own rules and last task. Then `/quit` | Your reference | NORMAL |
| 2 | Close every Syami window. Copy the data folder with the command below (about 3 GB, mostly models) | A second folder, `Syami-backup` | READ |
| 3 | Unzip the test build into a new folder, for example `Downloads\Syami-Desktop-Test`. The folder inside is called `syami-1.0.0`, like your installed copy: do not merge the two. Double-click `setup.cmd` in it. Answers: the `syami` command: **no** (yes would point `syami` at the test build). Start menu: **yes**. Optional extras: **no** | "Setup complete" | Adds a `.venv` in the new folder and one shortcut. Models already installed are used as they are |
| 4 | Compare the two data folders with the command below. Set the two paths first | The same path twice, ending in `\AppData\Local\Syami`. **If they differ, stop** | READ |

```powershell
Copy-Item -Recurse "$env:LOCALAPPDATA\Syami" "$env:LOCALAPPDATA\Syami-backup"
```

```powershell
$installed = "<folder of the installed copy>"; $test = "<folder of the test build>"
foreach ($f in $installed, $test) { & "$f\.venv\Scripts\python.exe" -B -c "from syami.infrastructure.runtime.paths import resolve_home; print(resolve_home())" }
```

## 2. Does Desktop show what the command line has?

| # | Do this | Expect | |
|---|---|---|---|
| 5 | Start menu, type `Syami`, open it | The window opens with no terminal; the workspaces and counts from step 1 | NORMAL. First start also adds `desktop.json`, `desktop-window` and perhaps `desktop-themes.json` to the data folder |
| 6 | Settings: compare the rules under "Left out". Then "History and undo" | The rules and tasks from step 1 | READ |
| 7 | Search for something you know, in Desktop and in the installed command line | The same best matches; no file you left out | READ |
| 8 | Close the window with X, open it again | Same workspace, same window size, no re-reading of everything | NORMAL |

## 3. Do changes cross over?

Make a folder `C:\SyamiTest` with three or four copied files, and use only it.

While a **v1.0.0** window is open, Desktop refuses to change files and says so; that version holds the lock for its whole
session. Workspaces and rules still cross over. For steps 12 and 13 use `syami.cmd` in the test build, which does not.

| # | Do this | Expect | |
|---|---|---|---|
| 9 | Desktop: new workspace `Desktop test` with `C:\SyamiTest` | It appears in `/workspaces` in the command line | CHANGES: adds a workspace |
| 10 | Desktop: rename it. Command line: `/workspaces` | The new name | CHANGES: that workspace |
| 11 | Desktop: leave out one test file. Command line: search for it. Then `/exclude list` | Not found; the rule is listed for this workspace | CHANGES: that workspace |
| 12 | Desktop: ask to move one test file into a new subfolder, read the preview, approve. Command line: `/history`, `/undo`, `yes` | Listed there; the file is back | CHANGES: test files |
| 13 | The same the other way: move in the command line, undo in Desktop | As above, seen within about 5 seconds | CHANGES: test files |
| 14 | Desktop: Settings, "Remove workspace…". **Check that it names the test workspace.** | It says its own rule goes with it. Afterwards your other workspaces, rules and `/history` are as in step 1; the test files are still on disk | CHANGES: removes that workspace, its rules and its index entries |

Removing a workspace cannot be undone. Its files are safe, but its own "left out" rules are gone: if you add the same
folder again, files you had left out would be indexed.

## 4. When something is wrong

- Close all Syami windows. Note the step, what you saw, and the time; the log is `%LOCALAPPDATA%\Syami\logs\syami.log`.
- Your installed copy still works as before: nothing in it was replaced.
- To go back to the data from step 2, keep the present folder: rename `Syami` to `Syami-after-test`, then rename
  `Syami-backup` to `Syami`.
- To remove the test build: close Syami and run its `uninstall.cmd`. **Answer `yes` to the first question and press Enter
  at the second** ("Delete this data too?"): that data is the one your installed copy uses.

## 5. File themes, on two or three real workspaces

Themes are groups of files with similar text, shown as a way to look around. They are a guess. They are not folders, move
nothing, and change neither search nor the index.

**Where:** the Overview tab, section "Themes", once all files are ready. No section means that fewer than three clear groups
were found, which is a correct result for a small or mixed workspace. Settings turns the section on and off.

Choose workspaces that differ, for example study notes, mixed downloads, and a project with code. For each one, note:

1. How many themes there were, or none, and whether that seems right.
2. For each theme: does its name tell you what is inside before you open it?
3. Open two or three. Of the first ten files, how many do not belong?
4. Are there two themes that should be one, or one that mixes subjects?
5. Is a subject you know to be large missing?
6. Did a theme show you something useful, or would you never open it again?

The last answer matters most: "right but useless" is a reason to remove the feature. Names and counts are enough; file
contents are not needed.
