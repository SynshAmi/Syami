# Syami Desktop: plan

A window over the engine the command line already uses. It adds no second search, planner, task engine or index.
State of the work, test results and open decisions: [DESKTOP_PROGRESS.md](DESKTOP_PROGRESS.md).

## 1. Architecture and framework

```mermaid
flowchart LR
    Page["web/: page (HTML, CSS, JavaScript)"] <-->|JSON messages| Bridge["bridge.py: three threads"]
    Bridge --> Service["service.py: tabs, attachments, previews"]
    Service --> Coordinator["SessionCoordinator (also used by the CLI)"]
    Service --> Present["present.py: outcomes as plain data"]
    Coordinator --> Engine["search, tasks, indexing, LLM"]
    Window["window.py: Edge app window over private pipes"] --- Page
```

`SessionCoordinator` already returns typed outcomes and draws nothing. The terminal is one presenter; the desktop is
another, in the same process. So the page only needs messages, not an API server.

| Option | Python integration | Look and layout | Packaging, licence | Verdict |
|---|---|---|---|---|
| **Web page in a Windows web view, engine in process** | Direct calls; JSON between page and Python | The approved design is already HTML and CSS | Uses the Chromium that Windows ships | **Chosen** |
| PySide6 / Qt Quick | Direct | The design would be rebuilt in QML or widgets | About 100 MB or more; LGPL, which the project's rule (permissive runtime dependencies only) excludes | Rejected unless the owner makes an exception |
| Tauri + React | Python becomes a separate process with its own protocol and lifecycle | Same as the chosen option | Adds Rust, Node and a bundled Python; a second supervisor beside `llama-server` | Rejected: cost without a benefit here |
| Electron | As Tauri | Same | Ships a second Chromium | Rejected |
| tkinter | Direct | Cannot carry this design | None | Rejected |

**The host is one file.** `window.py` shows the page in Microsoft Edge's app mode and talks to it over two private
pipes. There is no server and no open port, and it needs no new package. The page knows only `syamiSend` and
`syamiReceive`, so another host could replace Edge without touching the rest.

**Decided 2026-12-24 (owner): Edge stays the host for now.** No `pywebview`, Tauri or other host, and no new package. What
that leaves:

- It needs Microsoft Edge; without it Syami says so and points to the terminal.
- The window belongs to Edge in the taskbar: pinning it there pins Edge's window, not Syami. Use the Start menu shortcut.
- Edge is kept off the network partly by feature names Microsoft does not document. An Edge update could change them; a
  test watches for connections.
- A company policy that blocks Edge's app mode or its control pipe also blocks this window.

## 2. Modules

| Path | Holds |
|---|---|
| `src/syami/application/overview.py` | Read-only: file-type groups, the files of a group or folder, file identities |
| `src/syami/application/session/coordinator.py` | Additions only: `fixed_set`, `focus`, `approve_task`, `needs_files`, `left_out_numbers`, `is_waiting`, `last_handle_number`, `release`, `without_results`, `beside`, `forget_conversation` |
| `src/syami/interface/desktop/service.py` | Tabs, attachments, which files a message means, previews and their approval |
| `src/syami/interface/desktop/present.py` | Typed outcomes as plain data, in the command line's words |
| `src/syami/interface/desktop/bridge.py` | The named calls the page may make, and the three threads |
| `src/syami/interface/desktop/window.py` | The Edge window |
| `src/syami/interface/desktop/settings.py` | `desktop.json`: colours, dragon, sidebar widths, window size |
| `src/syami/interface/desktop/web/` | The page; plain JavaScript, no framework and no build step |

## 3. How the page and the engine talk

- The page sends `{id, method, args}`. Only the methods listed in `bridge.py` can be called.
- Everything that takes a turn (search, message, approval) runs in order on one thread, because the session holds one
  conversation. Reading a tab or the progress runs on a second thread, and finding themes on a third, so the window
  stays usable meanwhile.
- Python's answers reach the page as text it parses. File names enter the page as text nodes, never as markup, and
  the page's own policy forbids any other script.
- Messages meant for the user pass through; any other error becomes one general sentence and a log entry.

## 4. One Syami, two interfaces

The command line and the desktop are two front ends of one installation. There is one data folder, one `syami.db`, one
index, one history and one `settings.json`; the desktop has no registry, index or copy of its own.

**Data folder.** Both ask `runtime/paths.py`. An installed copy uses `%LOCALAPPDATA%\Syami`, whichever interface starts;
a git checkout uses `%LOCALAPPDATA%\Syami-dev`, whichever interface starts; `SYAMI_HOME` overrides both. So there is
nothing to migrate or copy: a release that contains the desktop opens the workspaces already there. The desktop adds no
schema change, so v1.0.0 and a newer copy can use the same data.

| State | Where | How the other interface sees a change |
|---|---|---|
| Workspaces, folders, exclusions, files, index | `syami.db`, `lancedb\` | Read on every request; the window looks for changes every 2.5 to 5 seconds and redraws |
| File tasks, history, undo | `syami.db` | The same; either one can undo what the other did |
| Preferences, saved personality, language model on or off | `settings.json` | Read on every use |
| Window colours, size, widths, dragon, hidden themes | `desktop.json`, `desktop-themes.json` | Only the window has these |
| Which workspace is open | Each session; the last choice made anywhere is where the next session starts | By design not followed: see below |
| Result sets, tabs, questions, previews | Each session's memory | Not shared: a yes belongs to the preview its user saw |

**The open workspace belongs to the window.** Before, choosing another workspace in one window silently moved every
other one, so a search or "move these" could run in a workspace its user had not opened. Now each session stays where
its user put it. If the open workspace is removed elsewhere, the session moves to another one and says so.

**Both at once.** Sharing a path is not enough; these rules make it safe:

| Risk | Rule |
|---|---|
| Two processes index | `index.lock`: one owner reads files and writes the index. The other searches, saves changes, and asks the owner to look again (within 30 seconds). It takes over when the owner closes or crashes |
| Two processes change files | `tasks.lock`, held for one task from its re-check to its last step. The other is told, nothing runs, and the same yes works afterwards. It used to be held for a whole session, so a second window could never change files |
| A window is killed during a task | The next start, the window that takes over the index, or the next approved task settles what was left before anything else runs |
| A preview is out of date | Every yes re-plans against the disk and the history. A file moved, or a task undone, by the other interface stops it |
| Two saves at once | Database changes read and write in one transaction. `settings.json` is read and written under `settings.lock` |
| A workspace removed while the other edits it | Refused by its identity, not its number, which SQLite can give to a new one |

**The cost of both at once:** each process loads its own search model, and its own language model if it is used. A
shared model process would avoid that; it is not part of this version.

### Conversations stay in the session (decided 2026-12-24)

Neither interface saves conversations, and there is no conversation database. The owner rejected saved conversations
after a feasibility study:

- Syami is for finding and organising files, not for long discussions.
- What is useful later lives in the tabs, the history and the preferences, not in the chat text. In 194 test messages the
  typical reply was 9 characters ("3 files."), and only 4 of 73 follow-ups still worked with nothing but the old text.
- It would add thread lists, deletion, retention and a changed privacy promise for little shown value. Storage was not
  the reason: a typical month would take about 0.3 MB.

Worth looking at again only if the assistant starts to give long answers people reread, or users ask to resume chats.

**"Clear this conversation" is a real new start**, for the session as well as the screen:

| Forgotten | Kept |
|---|---|
| Messages, recent turns, result references, the last file and folder | Workspaces, index, exclusions, history and undo |
| Attachments and selections | Saved preferences, and the reply style or personality chosen for this session |
| Questions, warnings and previews waiting for an answer: withdrawn, never approved | Open lists, to look at |

A list opened before the clear is no longer what "these" means. It counts again when the user attaches it, selects files
in it, or searches or opens it again. Changing the workspace or reloading the page starts a new conversation too. The
command line's `/clear` still only clears the screen.

## 5. Tabs and result sets

- Overview is always the first tab. A search, a file type, a folder, a preview and a report each open as a tab.
- A list tab holds one engine result set, so its number (`R2`, `R2.3`) works in the chat.
- The same search or file type returns to its tab. A file type is counted again each time it is opened.
- A search is ranked and says so. A file type or folder is a complete list and says so.
- Every time a tab is shown, files left out since then are dropped from it.
- Tabs and conversations live in memory and are gone after closing, like the terminal's (section 4).

## 6. Which files a message means

| Situation | Files used |
|---|---|
| Files attached | Only those: each once, however many attachments |
| Nothing attached, files selected in the open tab | The selection |
| A question | The list in the open tab, else the workspace |
| A change to "these", exactly one list open and it is complete | That list |
| A change that describes its files ("move all PDFs to …") | Every such file, whatever other tabs are open |
| A change to "these", a ranked search or several lists open | Syami asks which list |
| "These", and the open list is from before the chat was cleared | Syami asks which list |
| The message names a result (`R2.3`) or a full path | What it names |

An attachment is a fixed list of files with their identities. It does not follow its tab, and it is cleared after one
message ("Attach again" brings it back). If an attached file has changed or gone, nothing runs and Syami says so.

Behind this table is one check: a preview whose files come from a list the user did not attach, select, name or have
open alone is refused, however the words were understood.

## 7. Previews, approval and undo

A change becomes the engine's own preview in its own tab: every step with its exact source and destination. The gold
button approves that preview by its token. A typed "yes" counts only while the preview is on screen. The engine checks
the disk again before it runs; if something moved, nothing runs and a new preview appears. The report shows what
happened to each file. Undo and finish are previews too. A running change is completed even if the window is closed.

## 8. Settings and themes

Colours follow Windows or are fixed to dark or light. The dragon can be hidden. It can be picked up and flies back to its one
place; the words beside it always say the same.

**File themes come last and are optional:** up to eight groups of similar files on the overview, none when fewer than
three are clear. Names come from file names; contents never go to the language model. Themes are guesses, may overlap,
and never change files, search or the index. When there are none, the section says why. The section folds away; each theme can be
hidden, and restored on its own.

**Workspaces.** The open workspace is renamed and removed here too. Removing asks in its own dialog; only that dialog's
button answers it, and a "yes" typed later does not.

**Keyboard and screen readers.** Every redraw keeps the focus where it was, or moves it to the start of the same part of
the window. Tabs move with the arrow keys and close with Delete. Lists have rows and cells, every control has a name, and
only a new answer is read out, not the whole conversation.

## 9. Errors and closing

| Case | What happens |
|---|---|
| Edge is missing or does not answer | A message box says so and names the terminal alternative |
| The index belongs to a newer version | Said before a window opens |
| Anything else goes wrong before the window shows (a damaged index, an incomplete installation) | A message box says what kind of problem it is and where the log is; nothing is changed |
| The page is replaced or reloaded | It is brought back; other pages are not listened to |
| The window closes | Nothing new starts, a running change finishes, indexing stops at a safe point (30 seconds at most) |
| The window closes while it is indexing | The page asks. "Yes" starts `interface/background.py` and closes; "No" keeps the window and the indexing. A changed file, a crash or sleep is handled by the same queue and `index.lock` as always |
| A crash | The engine's start-up recovery reports it; left-over window profiles are removed at the next start |

## 10. Packaging

`syami-desktop.cmd` is in the release ZIP. `setup.cmd` (step 6) offers a shortcut, Syami, in the user's own Start menu
after a typed yes. It starts `pythonw.exe` directly, so no terminal window appears. Another copy's shortcut is replaced
only after that yes; one that is not Syami's is left alone. `setup.cmd --remove-shortcut` and `uninstall.cmd` take it out
only when it opens their own copy.

**On its own (prepared 2026-12-25, waiting for the owner's approval).** `install-desktop.cmd`, in the same ZIP, opens a small
window (`tools/install_desktop.ps1`, Windows' own Forms) and needs no terminal. One package keeps one build, one checksum and one version. It
copies the program to `%LOCALAPPDATA%\Programs\Syami Desktop`, runs `tools/setup_desktop.py` (the steps of
`setup_syami.py`, without the `syami` command), adds the chosen shortcuts and an entry in Settings > Apps. An update replaces `src\syami`,
keeps `.venv` and never touches the data. `uninstall.ps1` removes what it added.

| Kind | Where | On update | On removal |
|---|---|---|---|
| Program | `%LOCALAPPDATA%\Programs\Syami Desktop` (or the `setup.cmd` folder) | replaced | removed |
| Shared data: workspaces, index, rules, settings, history | `%LOCALAPPDATA%\Syami` | kept | kept, unless a second question is answered with yes |
| Models | `%LOCALAPPDATA%\Syami\models` | kept | as the shared data |
| The user's files | where they are | never touched | never touched |

Trade-offs: no signed installer, so Windows may warn about a downloaded `.cmd`; the first installation needs the network; a
second copy beside the command line takes its own 1.2 GB of components. A frozen `.exe` or MSI would need a new build tool and
a signing certificate.

Still to do before it is published: a version number after 1.0.0, a run on a clean Windows without the Visual C++ runtime, Python
and uv, and the release itself.

It is tested on the owner's own account, beside the installed command line: [DESKTOP_ACCOUNT_TEST.md](DESKTOP_ACCOUNT_TEST.md).

## 11. Tests

- `test_desktop_service.py`: the rules in sections 5 to 7 on the real engine with temporary files, no window.
- `test_one_shared_state.py`: a real CLI process and a real desktop process on one data folder: workspaces, index,
  exclusions, preferences, history and undo from both sides, simultaneous approvals, a kill during a task, and both
  writing at once. One test runs a copy laid out like the release and checks that only `%LOCALAPPDATA%\Syami` is used.
- `test_desktop_start.py`: a start that fails is said, and the data is left alone.
- `test_desktop_bridge.py`: named calls, order, reading during a turn, closing during a change.
- `test_desktop_window.py`: the page in a hidden Edge window, from search to an approved move; clearing the chat;
  keyboard focus; names and roles for screen readers; window size; no network connection.
- The Recycle Bin and file opening are always doubles in tests.

## 12. Milestones

| | Milestone | Accepted when |
|---|---|---|
| 1 | Engine boundary | The rules above pass without a window |
| 2 | Window, layout, tabs, overview | Real counts; complete lists; usable at 960×600 and at 125% and 150% |
| 3 | Search, assistant, attachments | A change never touches files nobody pointed at |
| 4 | Previews, approval, undo | A yes runs only the preview on screen; undo restores |
| 5 | Settings, shortcuts, polish | Dark and light; keyboard use; no network connection |
| 6 | File themes | Useful on two or three different workspaces |
| 7 | Start menu, packaging | Installs and runs beside the command line on the owner's account, on the same data |

## 13. Risks

| Risk | Handling |
|---|---|
| Edge changes and connects to Microsoft again | A test watches the window's processes; the host is one file |
| Both interfaces change the same data | The rules in section 4, tested with two processes |
| The engine keeps one conversation, the window shows many lists | Files are bound to each message (section 6) |
| The window grows its own logic | `service.py` may choose files; planning, checking and running stay in the engine |
| Themes look convincing but are wrong | They say they are guesses, and feed nothing else |
