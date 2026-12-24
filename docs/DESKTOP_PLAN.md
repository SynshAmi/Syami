# Syami Desktop: plan

A window over the engine the command line already uses. It adds no second search, planner, task engine or index.
State of the work, test results and open decisions: [DESKTOP_PROGRESS.md](DESKTOP_PROGRESS.md).

## 1. Architecture and framework

```mermaid
flowchart LR
    Page["web/: page (HTML, CSS, JavaScript)"] <-->|JSON messages| Bridge["bridge.py: two threads"]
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
`syamiReceive`, so WebView2 can replace Edge without touching the rest.

**Recommended permanent host: WebView2 through `pywebview`** (BSD). It is made for embedding: own taskbar identity,
no browser shortcuts to block, and a supported way to control it. It is not installed: a new runtime package needs the
owner's approval and a licence check of each file (`pywebview`, `pythonnet`, `clr_loader`, `bottle`, `proxy_tools`,
`typing_extensions`, `cffi`).

## 2. Modules

| Path | Holds |
|---|---|
| `src/syami/application/overview.py` | Read-only: file-type groups, the files of a group or folder, file identities |
| `src/syami/application/session/coordinator.py` | Additions only: `fixed_set`, `focus`, `approve_task`, `needs_files`, `left_out_numbers`, `is_waiting`, `last_handle_number` |
| `src/syami/interface/desktop/service.py` | Tabs, attachments, which files a message means, previews and their approval |
| `src/syami/interface/desktop/present.py` | Typed outcomes as plain data, in the command line's words |
| `src/syami/interface/desktop/bridge.py` | The named calls the page may make, and the two threads |
| `src/syami/interface/desktop/window.py` | The Edge window |
| `src/syami/interface/desktop/settings.py` | `desktop.json`: colours, dragon, sidebar widths |
| `src/syami/interface/desktop/web/` | The page; plain JavaScript, no framework and no build step |

## 3. How the page and the engine talk

- The page sends `{id, method, args}`. Only the methods listed in `bridge.py` can be called.
- Everything that takes a turn (search, message, approval) runs in order on one thread, because the session holds one
  conversation. Reading a tab or the progress runs on a second thread, so the window stays usable meanwhile.
- Python's answers reach the page as text it parses. File names enter the page as text nodes, never as markup, and
  the page's own policy forbids any other script.
- Messages meant for the user pass through; any other error becomes one general sentence and a log entry.

## 4. Workspaces

Workspaces, folders and exclusions are the engine's own. The desktop creates, switches and edits them through the
coordinator and stores nothing about them. Switching closes the tabs and attachments of the workspace left. The CLI and
the desktop can run at once: one of them owns the index and the other reads it, as two terminals do today.

## 5. Tabs and result sets

- Overview is always the first tab. A search, a file type, a folder, a preview and a report each open as a tab.
- A list tab holds one engine result set, so its number (`R2`, `R2.3`) works in the chat.
- The same search or file type returns to its tab. A file type is counted again each time it is opened.
- A search is ranked and says so. A file type or folder is a complete list and says so.
- Every time a tab is shown, files left out since then are dropped from it.
- Tabs and conversations live in memory and are gone after closing, like the terminal's.

## 6. Which files a message means

| Situation | Files used |
|---|---|
| Files attached | Only those: each once, however many attachments |
| Nothing attached, files selected in the open tab | The selection |
| A question | The list in the open tab, else the workspace |
| A change, exactly one list open and it is complete | That list |
| A change, a ranked search or several lists open | Syami asks which list |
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

Colours follow Windows or are fixed to dark or light. The dragon can be hidden; it has one place, and the words beside
it always say the same.

**File themes come last and are optional:** up to eight groups of similar files on the overview, none when fewer than
three are clear. Names come from file names; contents never go to the language model. Themes are guesses, may overlap,
and never change files, search or the index. The section and each theme can be hidden.

## 9. Errors and closing

| Case | What happens |
|---|---|
| Edge is missing or does not answer | A message box says so and names the terminal alternative |
| The index belongs to a newer version | Said before a window opens |
| The page is replaced or reloaded | It is brought back; other pages are not listened to |
| The window closes | Nothing new starts, a running change finishes, indexing stops at a safe point (30 seconds at most) |
| A crash | The engine's start-up recovery reports it; left-over window profiles are removed at the next start |

## 10. Packaging

Now: `syami-desktop.cmd` starts it from the installed environment. Later, with the owner's decision on the host: a Start
menu shortcut from `setup.cmd`, the launcher in the release ZIP, and a test on a clean account.

## 11. Tests

- `test_desktop_service.py`: the rules in sections 5 to 7 on the real engine with temporary files, no window.
- `test_desktop_bridge.py`: named calls, order, reading during a turn, closing during a change.
- `test_desktop_window.py`: the page in a hidden Edge window, from search to an approved move; no network connection.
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
| 7 | Permanent host, packaging | Installs and runs on a clean account |

## 13. Risks

| Risk | Handling |
|---|---|
| Edge changes and connects to Microsoft again | A test watches the window's processes; WebView2 is the way out |
| The engine keeps one conversation, the window shows many lists | Files are bound to each message (section 6) |
| The window grows its own logic | `service.py` may choose files; planning, checking and running stay in the engine |
| Themes look convincing but are wrong | They say they are guesses, and feed nothing else |
