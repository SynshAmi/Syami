# Syami Desktop: progress

Plan: [DESKTOP_PLAN.md](DESKTOP_PLAN.md). Last updated 2026-12-24. Not released.

Start it: double-click `syami-desktop.cmd`, or `.venv\Scripts\python.exe -m syami.interface.desktop`.

| Milestone | State |
|---|---|
| 1 Engine boundary | Done |
| 2 Window, layout, tabs, overview | Done |
| 3 Search, assistant, attachments | Done |
| 4 Previews, approval, undo | Done |
| 5 Settings, shortcuts, polish | Done |
| 5b One shared state with the command line | Done |
| 6 File themes | Built; needs a look at two or three real workspaces |
| 7 Permanent host, packaging | Launcher only; the host is the owner's decision |

## Measured on the development laptop, temporary data

| Check | Result |
|---|---|
| A list of 8,009 files | Opens in 0.6 s; 49 rows drawn |
| 60 real files, real search model | Ready in 10 s; a search takes 0.2 s |
| Command line and desktop on one data folder | Both search it at once; database intact afterwards |
| Sizes | No overflow at 1280×800, 960×600, and at 125% and 150% |
| Network | No connection by the window's processes in the test's watch period |
| Starting the window under heavy load | 134 starts, no stall (before the fix on 2026-12-24: 11 of 33 stalled) |
| Themes, generated library (311 files) | 8 groups, each one subject; names from the local model |
| Themes, this project's files (136, mostly code) | None shown |

## Shared state (2026-12-24)

Both interfaces already used the same data folder. These gaps were found and closed (plan, section 4):

- The second interface open could never change files: the task lock was held for a whole session. It now covers one task.
- Choosing a workspace in one window moved the other one too. Each window now keeps its own.
- An undo already made in the other window ended in an unexplained error. It is now said.
- A change cut off by a crash stayed "running" until the next start. The next task, or the window taking over, settles it.
- Adding and removing folders from both at once could drop a new folder's index data; two saves of `settings.json` at
  once could lose one. Both are now single steps.
- The open window did not notice changes made elsewhere. It now shows them within about 5 seconds.
- Removing Syami's data left the window's own files behind. The uninstaller now lists them.

## Review of the window (2026-12-24)

| Found | Now |
|---|---|
| "Clear this conversation" emptied the screen only; "these" still meant earlier results | A new conversation for the session too (plan, section 4) |
| A reloaded page, or another workspace, kept the old conversation | Both start a new one |
| Closing the warning about a risky file left its question open: a "yes" typed later opened the file | Only the warning's own button answers it |
| A workspace named with a number ("2") could open another one | Found by its place in the list |
| "Move all markdown files to …" was refused after a list of such files had been made in the chat | Every such file, whatever was listed before |
| Opening a file or the settings cancelled "Which folder should they go to?"; the answer was then searched for | The question still waits |
| Almost every action lost the keyboard's place | Focus is kept |
| List cells had no roles; each redraw offered the whole chat to a screen reader again | Fixed; checked in the accessibility tree, not with a screen reader |
| A start that failed ended without a word | A message box |
| Workspaces could be renamed and removed only by typing commands | Also in the settings |
| The window opened taller than a small screen, and always at one size | It fits, and keeps its last size |

Seen and left: "delete kalman_1.md" (a bare file name) is searched for, not offered as a change; the terminal does the
same, so it belongs to the engine.

## Open decisions

1. **Permanent window host.** Recommended: WebView2 through `pywebview`. It adds packages, so it needs approval and licence checks. Until then Edge is the host, kept quiet by undocumented feature flags that an Edge update could change.
2. **File themes.** Keep them only if they look useful on two or three real workspaces.
3. **The dragon artwork.** Its usage rights are not confirmed; needed before a release.

## Not done

- Start menu shortcut, `setup.cmd` step, clean-account test (after decision 1).
- A screen reader test.
- Tabs and conversations are not kept after closing: decided 2026-12-24 (plan, section 4).
