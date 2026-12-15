# Outside-user test

For the owner. M10's acceptance asks that **someone following only the documentation installs Syami and completes
the demo**. This page is how to run that test with two or three people, what to ask them, and how to record it.
How to send the build and help a friend is in [GUIDE_SHARING.md](GUIDE_SHARING.md); this page does not repeat it.

## 1. Before you send anything

- [ ] The build is a committed release ZIP (`tools\build_release.py`, not `--worktree`), and its SHA-256 is noted.
- [ ] The clean-install test passed on that build ([CLEAN_INSTALL_TEST.md](CLEAN_INSTALL_TEST.md),
      `tools\clean_install_check.ps1`). Testing friends' installs before your own clean test wastes their time.
- [ ] The demo rehearsal passes on that commit: `.venv\Scripts\python tools\demo.py check <scratch folder>`.
- [ ] Each tester has Windows 10 or 11 (64-bit), 8 GB of RAM or more, and about 15 GB free (3 GB for setup, the
      index, and the 10 GB Syami always leaves free).

## 2. What to tell each tester

Send GUIDE_SHARING §4 as it is, plus this:

> Please use **a test folder, not your important files**: make a new folder (for example `Documents\Syami test`)
> and copy into it 20-50 of your own documents, PDFs and screenshots. Choose that folder at the first start
> ("Specific folders"). Syami changes files only after you type `yes`, and deletes only to the Recycle Bin, but
> this is a first test. Don't choose your whole user folder.
>
> Words like "my Downloads", "Documents" or "Pictures" in a request mean your **real** folders, not the test
> folder: for moving, sorting or renaming, give the test folder's full path (for example
> `move 2 to C:\Users\you\Documents\Syami test\Archive`) and read the folder line of every preview before `yes`.
>
> Use only the documents in the ZIP (README, docs\SETUP.md, docs\USER_GUIDE.md). If you get stuck, write down
> where and what you tried before asking me. Time how long setup takes.

## 3. Tasks for the tester

Each task is something the guides explain. The tester ticks what worked and notes anything confusing.

| # | Task | Done when |
|---|---|---|
| 1 | Install: Python 3.12 if needed, then `setup.cmd` | "Setup complete" |
| 2 | Start `syami lockin` in a new terminal; choose the test folder | The workspace is created; `/status` shows files being prepared |
| 3 | Wait until `/status` says all files are ready | It does (note how long) |
| 4 | Find a file by what it is about, without its name | It is in the first few results |
| 5 | Find a file by a word in its name, and one by its type and date (`pdfs from this year`) | Both work |
| 6 | Find a screenshot by text that is in the picture | It is found ("OCR text") |
| 7 | Move a result into a new folder inside the test folder, approve with `yes`, then `/undo` | Moved, then back |
| 8 | Rename a result, approve, then undo | Renamed, then back |
| 9 | `/quit`, start again, search | The workspace and results are back at once |
| 10 | Uninstall per SETUP §9 | `syami` is gone in a new terminal |

Optional, if they want: visual search or the language model (SETUP §4; extra downloads).

## 4. Questions afterwards

1. Where did you get stuck, and what did you try?
2. Which words in Syami's messages or the guides were unclear?
3. Did any result surprise you (a file missing, a wrong file first)? Which search, roughly?
4. Did anything feel unsafe or unexpected about the file changes?
5. How long did setup take, and the first preparation of your test folder?
6. Would you use it on your real files? Why or why not?

Ask for nothing private: no file names or contents unless they offer them. If something failed, ask for
`setup.log` (in the Syami folder), `%LOCALAPPDATA%\Syami\logs\syami.log` and `RELEASE.txt`. The log holds no
file contents, searches or full paths.

## 5. Record

| Date | Tester (initials) | Build | Machine (Windows, RAM) | Tasks done unaided | Setup time | Stuck at / problems | Fixed in |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

**Passed** when at least two testers complete tasks 1-9 from the documents alone (questions about where to click
don't count; a step they could not complete without your help does), and nothing they hit is a safety problem or
a blocker left unfixed. Record the outcome in results.md and the M10 row of ROADMAP.md.
