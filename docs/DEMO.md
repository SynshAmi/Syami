# Demo walkthrough and recording

For the owner: how to record M10's demo. Every typed line in steps 2-12 of section 3 is rehearsed automatically by
`tools\demo.py check` (last run 2026-12-15: 22 of 22 steps as expected, results.md D-128); step 1, onboarding in a
real terminal, is not (the rehearsal creates the workspace directly). The demo uses a generated
folder and a separate data folder, so nothing of yours appears on screen and nothing of yours is changed.

## 1. Prepare (about 10 minutes)

In PowerShell, in the Syami repository folder:

```powershell
.venv\Scripts\python tools\demo.py check C:\SyamiDemoCheck   # rehearsal: must end with PASS; then delete C:\SyamiDemoCheck
.venv\Scripts\python tools\demo.py make "C:\Syami Demo"      # the folder you record with
$env:SYAMI_HOME = "C:\SyamiDemoHome"                         # a fresh data folder for this terminal only
```

- `SYAMI_HOME` keeps your own index, workspaces and history out of the recording, and makes Syami start as on a
  first run (onboarding). It applies to that terminal only.
- The demo folder holds synthetic documents from the evaluation corpus, three generated screenshots, four dummy
  installers (never run) and two deliberate duplicates. Two Kalman-filter PDFs in `Downloads` are dated last year.
- The language model is optional; with it, the refinement in step 3 is understood as a refinement. Its first answer
  takes about 30 s on this laptop: start the session and type `/llm test` once before you begin recording.
- Visual search is optional and not part of the script.
- Windows Terminal, a font size that reads well in a video, the window about 130 columns wide.

## 2. Two rules while recording

1. **Use the demo folder's full paths** in file tasks (`C:\Syami Demo\Downloads`). Words like "my Downloads" or
   "Documents" mean **your real folders**, wherever the workspace is.
2. **Read every preview before typing `yes`.** The folder line at the top of a preview names where it acts.

**What the rehearsal will never do** (`tools\demo.py check`, D-128; tests: `tests/unit/test_demo_safety.py`,
`tests/integration/test_demo_guard.py`):

- start, unless its session's data folder is its own scratch folder and its only workspace is the demo folder;
- approve anything but a file task: a line Syami would take as a yes (`yes`, `ok`, `y`, `do it` …) is answered
  `no` when the pending action is anything else (opening a file, removing a workspace, a model, memory);
- approve a file task with any source or destination outside the demo folder, checked after resolving `..`,
  letter case, junctions and links;
- approve a delete, a restore from the Recycle Bin or a move to another drive, even inside the demo folder (they
  use the real Recycle Bin); its process also replaces the real Recycle Bin calls with a failure;
- run a script line that names a real folder: a task line must use the demo folder's path or result numbers.

None of this applies to your own typing during the recording: there, rule 2 above is the safeguard.

## 3. The script

Start with `.\syami.cmd` (or `syami lockin`) in the terminal where `SYAMI_HOME` is set.

| # | Type | What it shows |
|---|---|---|
| 1 | (onboarding) choose *Specific folders*, pick `C:\Syami Demo`, name the workspace `Demo`, *Yes, start* | Nothing is read until you confirm; preparing starts in the background (about 10 s) |
| 2 | `/status` | What is searchable and how |
| 3 | `find that pdf about kalman filters`, then `only the ones modified last year` | Search by topic and type; a refinement read as dates ("Understood: … last year") |
| 4 | `access denied` | Text inside a screenshot found by OCR ("OCR text") |
| 5 | `show me all images in the Downloads folder` | A complete list (not ranked) |
| 6 | `move them to C:\Syami Demo\Pictures\2024`, `yes`, then `/undo`, `yes` | Preview, approval, report, undo |
| 7 | `organise C:\Syami Demo\Downloads`, then `by type`, `yes` | Syami asks how instead of guessing; a sort previewed and done (undo it with `/undo`, `yes`) |
| 8 | `find duplicates in C:\Syami Demo` | Exact duplicates, grouped |
| 9 | `create folder C:\Syami Demo\Documents\College\Physics`, `yes` | A new folder |
| 10 | `pdfs about raft consensus`, then `number 1-4 as Raft-lecture` | A batch rename with before/after names (`no` or `yes`) |
| 11 | `clean up C:\Syami Demo\Downloads` | Large, old and duplicate files to act on; each step is previewed and needs a yes |
| 12 | `/history`, then `/quit` | What was done, with undo |

Optional with the language model: "could you put number 1 into C:\Syami Demo\Pictures" (shown as "Read as: …" and
previewed like any command); "what is a haiku?" (a short, labelled general answer, then back to files).

## 4. Afterwards

Close the session, then delete `C:\Syami Demo` and `C:\SyamiDemoHome`, and close that terminal (or
`Remove-Item Env:SYAMI_HOME`). Deleting a demo duplicate during the recording sends it to your Recycle Bin; empty it
from there if you like.

## 5. If a step misbehaves

Run `tools\demo.py check` again on the same commit: it prints which step differs and writes the full transcript.
Fix the script (here and `SCRIPT` in `tools\demo.py` together), not the recording.
