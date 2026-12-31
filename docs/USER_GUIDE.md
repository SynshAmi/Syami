# Syami User Guide

**Syami** is a local-first assistant that helps you find and organise files on your Windows computer using everyday language. Everything runs on your own machine—no cloud service, no account, and no file uploads.

This guide is written for first-time users. It follows the command line; for Syami in a window, see "In a window" in section 2 and [SETUP.md](SETUP.md#syami-desktop-on-its-own). Every command and example below matches the current application (`/help` inside a session lists them all).

**The three rules to know:**

1. Searching never changes anything.
2. Any change to your files is shown first as a **preview**, and happens only when you type `yes`.
3. Completed changes can be **undone** (`/undo`) for 30 days.

---

## 1. Installation & First-Time Setup

### Before you start
- **Operating system:** Windows 10 or 11 (64-bit). Syami needs Python 3.12 (64-bit); if it is missing, setup offers to install it for you.
- **Disk space:** About 0.6 GB for the environment and bundled search model (setup checks for about 3 GB of free space during installation); +0.6 GB if you add visual photo search; +2.7 GB (about 6 GB free temporarily during download) if you add the optional local language model.
- **Memory:** 8 GB RAM (or >8 GB RAM to run the optional language model smoothly).

### Installing from the Windows ZIP
1. Download `Syami-v1.0.1-Windows.zip` (and optionally verify its `.sha256` checksum).
2. Right-click the ZIP, choose **Properties**, tick **Unblock** if it is there, and choose **OK**. Then extract it to a permanent folder (for example `Documents\Apps`); you get a folder called `syami-1.0.1`.
3. Double-click **`setup.cmd`**. It sets up `.venv`, installs dependencies, installs the bundled search model (`all-MiniLM-L6-v2`) offline, and offers to add the `syami` command to your terminal (`yes`) plus optional extras.
4. When `setup.cmd` prints `Setup complete`, open a **new** terminal (PowerShell or Windows Terminal) and type `syami lockin` (or double-click `syami.cmd` in the extracted folder).

Then choose your folders (below) and start searching. There is nothing to test or verify.

Windows may show the files without their endings: **setup** installs Syami and is needed once; **syami** starts it every day. Opening **setup** again by mistake is harmless: it only checks and repairs the installation; close it and open **syami**.

### Choosing your folders (First-Time Setup)
1. Start Syami (`syami lockin` or `syami.cmd`).
2. Syami asks **"Which files should I get ready for searching?"**:
   - *Specific folders* (where the choice starts): choose them in a Windows folder window, one at a time; it opens in Documents;
   - *Common locations*: Documents, Downloads, Desktop, Pictures and so on; type the numbers you want (none are filled in);
   - *My whole user folder*: everything in your user folder (system and app folders are always left out); the largest choice;
   - or not now (add folders later with `/folders add <path>`).

   If nothing ends up chosen, Syami asks again.
3. Syami asks **"Leave anything out of these folders?"** Enter means no: everything in them is included. Choose *Yes* to pick files or folders inside them, one at a time, in a Windows window. They stay on your disk; Syami just doesn't read or search them. This applies to this workspace, and `/exclusions` changes it at any time (section 12). Syami doesn't suggest anything here and never leaves out a dataset on its own.
4. Name the workspace (for example "College") and check the short summary: the folders, and what is left out of them. Then **type `yes`** to start preparing them for search (or `no`). Nothing is read before that, and Enter alone doesn't answer it. For your whole user folder (or a whole drive) Syami warns you first.
5. Syami says how many files it is preparing ("Workspace College created. Preparing 120 files for search"). You can search straight away; results grow as it goes. While it works, a line under the input shows how far it is and about how long is left; when it finishes it says so ("✓ All 120 files are ready to search"). A small folder finishes before there is anything to show.

**Each later start** names the workspace it restored, its folders, how many files it has found (searchable by contents, by name only, waiting to be read, couldn't be read) and what it is doing now: looking through the folders for the first time, reading waiting files, or "All files were ready at the last check". That line appears only when every file was read or is of a type Syami can't read; when some files couldn't be read it says how many and whether Syami tries them again (a workspace without folders says so, with how to add one). `/status` shows live progress; `/workspaces` switches or changes the workspace.

**Leave the first session open for a while.** Syami first looks through every folder, then reads the files. For a whole user folder the first look can take a minute or two. Reading takes longer: minutes for a few hundred documents, hours for tens of thousands of files, with the processor busy meanwhile. `/status` shows progress; "all files are ready" means it's done. Nothing is read while Syami is closed. Closing earlier is safe: next time it resumes where it left off, starting with the files it hadn't read yet.

## 2. Starting and closing

| To | Do |
|---|---|
| Start | `syami lockin` in any terminal, or double-click `syami.cmd` in the Syami folder |
| Leave | `/quit`, or Ctrl+C twice on an empty line ([while files are being prepared](#leaving-while-files-are-being-prepared), Syami asks first) |
| Clear the screen | `/clear`, or just `cls` or `clear` (nothing else is lost) |
| See what's going on | `/status` |
| Install a newer version | `syami update` in a terminal, after leaving Syami ([SETUP.md §7a](SETUP.md#7a-updating)) |

### Leaving while files are being prepared

If you leave while this window is preparing files, Syami asks: "Would you like to continue indexing in the background?"

- **yes** closes Syami, and the preparing goes on without a window until it is done; then that ends by itself too. Nothing starts with Windows and nothing stays running (unless you chose **Always** for the [quick search](#searching-from-any-program)). Open Syami again at any time: it shows the progress, and you can search meanwhile.
- **no** keeps Syami open, and the preparing goes on.

If the computer sleeps or its lid is closed, preparing pauses with it and continues when it wakes. If the computer shuts down, the rest is prepared the next time you open Syami.

To stop preparing instead, type `/pause` first, or press Ctrl+C at the question: Syami then stops at a safe point (30 seconds at most) and closes. What is ready stays ready. Closing the terminal window ends it at once; the next start checks and repairs what was in progress.

**In the Desktop window**, closing asks the same with three buttons: **Keep Syami open**, **Continue indexing in the background and exit**, or **Stop indexing and exit**. After a stop, the rest is prepared from where it left off when you open Syami again.

It doesn't ask when nothing is being prepared, when you paused it with `/pause`, or when another Syami window, or the background, is doing it.

### Searching from any program

With Syami Desktop open, press **Ctrl+Shift+Space** in any program. A small search opens on top of it: type what you remember, press Enter, and the file opens. The folder button beside **Open**, a right click or Ctrl+Enter shows the file in File Explorer. The name at the top right (or Tab) chooses another workspace. The search stays open with its results until you close it with the cross, Esc or the same keys. If another window covers it, the keys bring it back. The last row, **See all results in Syami**, opens the same search as a tab in Syami's window. It only searches and opens; files are moved, renamed or deleted in Syami's window.

**Settings > Search from anywhere** says when the key works:

- **While Syami is open** (as it is set at first).
- **Always**: Syami starts with Windows, without its window, and stays ready when you close the window. Its icon is by the clock (Windows may keep it behind the ^ arrow; drag it out to always see it): a click opens Syami, and a right click has **Quit Syami**. Indexing goes on too, so closing the window doesn't ask about it.
- **Off**.

**Settings > Keyboard** lists every key. The pencil beside the first one changes it: click it and press Ctrl, Alt or the Windows key together with a letter, a digit, Space or F1 to F12. If another program already uses them, Syami says so.

The greeting appears at once and Syami gets ready in the background, so the **first search of a session can take a few seconds longer** (about 2 s on a laptop).

You can have several Syami windows open, in terminals or on the desktop. They share your workspaces, index, exclusions, preferences and history, and one can undo what another did. Each stays in the workspace you opened in it. File changes run one after another: if another window is changing files at that moment, Syami says so; say yes again when it has finished.

**In a window:** install Syami Desktop from its own download ([SETUP.md](SETUP.md#syami-desktop-on-its-own)), or double-click `syami-desktop.cmd` in the command line's folder, for the same Syami in a window: the same workspaces, index, previews and undo. It can be open together with a terminal session. **Clear chat** (the broom above the chat) makes Syami forget what was said in the chat; your files, settings and history stay. It needs Microsoft Edge, which Windows includes. It opens at a start page with a search box; the name in the box (`in Documents`) is the workspace it searches, the one you used last. Click the name to search another one, or open a workspace from the list below. The first time, the page begins with **Choose folders**. The Syami logo brings you back there. While you set up a workspace you can leave out folders or files inside the ones you chose. **Settings** shows how much all your workspaces hold together and each one alone. The gear beside a workspace opens its own page, with how far it has been read; right-clicking a workspace offers the same: rename it, add folders (several at once), leave something out, or remove it, without opening it first. **Left out of** *(the workspace's name)* applies to that workspace only, and **Left out of every workspace** to all of them. Under **Models**, Settings installs the language model and the picture model, and switches the language model on and off. Each workspace keeps its open tabs while you are in another. Search in the middle; ask on the right; attach a list or select files to say which ones you mean. With files attached you don't name them again: `rename to Graphs-DMS`, `move to Archive` or `delete` is about the attached files, and Syami asks only for what is missing. If you name other files, those count instead, and Syami says so. Questions stay inside the attached files too: `largest`, `only the pdfs` or `which mention invoices` never look at others. With nothing attached, `here` and `these` mean the tab you are looking at. Right-click a tab (or press Shift+F10 on it) to close it, the others, those to its left or right, or all of them; the overview stays. A folder opens as a tree. Every list and search has a filter above it (a name, `*.pdf` or part of a path) that only narrows what is listed; click a heading to sort by it. A search shows what it was limited to ("PDFs", "modified 1 Dec 2026 to 29 Dec 2026"); the cross beside a limit searches again without it, and **Edit search** changes the words. Themes on the overview can be folded, hidden one by one and restored. The dragon can be picked up; it flies back when you let go. Files change only after you press the purple button on a preview; while a change runs, the button says how far it is. A preview that has been answered, or whose files another change has moved since, can't be answered again and says why. Files left out because they belong to a program are listed by folder. Each kind of file has its own colour, in lists and on the overview. **Settings** also has dark, light or as Windows is set, and shows or hides the dragon, on the home page and in the chat separately.

## 3. Workspaces and folders

A **workspace** is a named set of folders. Searches look in the active workspace.

```text
/workspaces                       list workspaces
/workspaces new Thesis            create one (then add folders to it)
/workspaces use Thesis            switch to it
/workspaces info Thesis           what it covers
/workspaces rename Uni thesis     rename the active one
/workspaces remove Thesis         remove it (asks first; your files are not touched)
/folders                          the active workspace's folders
list folders                      every folder inside them, read from disk now (also: list folders in Inbox)
/folders add D:\Projects\Thesis   add a folder (prepared for search in the background)
/folders remove 2                 remove a folder from the workspace
/search all kalman notes          search every workspace once
```

A file in two workspaces is prepared once.

**Exploring your workspace in plain English:** you don't need slash commands to inspect what Syami has indexed:
- *Overview & file types:* `describe this workspace`, `tell me about my workspace`, `what file types do I have?`, `how many files and folders do I have?`
- *Folders:* `what folders do I have?`, `what subdirectories exist here?`
- *Folder contents:* `explore Research`, `what is inside University?`, `show me what's in Messaging App`
- *All files:* `show me every file in the workspace` (paginated, across all folders in the active workspace)

## 4. Keeping your files ready for search

This is automatic. Syami looks for new, changed, moved and deleted files when a session starts, when you add a folder, every 30 minutes while it runs, and when you type `/scan`, and reads them in the background.

| Command | Effect |
|---|---|
| `/scan` | look for new and changed files now |
| `/pause`, `/resume` | pause or resume preparing files in the background |
| `/status` | what Syami is doing: folders, progress, what is searchable, and the space it uses |

What `/status` means:

- **Searchable**: how each file can be found:
  - *by their contents*: read, so they're found by what they say and what they're about;
  - *by name and details only*: no readable text (an empty file, a picture with no text, a damaged or password-protected document);
  - *a type Syami can't read*: found by its name (words of the name, `name:` or the exact name); its contents are not searched;
  - *not prepared yet*: still to be read.
- **Progress**: files still to prepare (found by their exact name meanwhile); files that couldn't be read yet, which Syami tries again later; files that couldn't be read after 5 tries, which are not tried again unless the file changes; and files whose names are still being added to search. Files Syami couldn't read are found by their name, never by their contents. A file that disappears from your folders leaves search results at once, but Syami keeps what it learned about it for about a day: if it was moved to another of your folders, or comes back, it is found again without being read again.
- **Time left** (beside the files still to prepare, and in the line under the input): measured from how fast each kind of file has been read recently (pictures go fast, large text and data files slowly) and updated as Syami goes. Until it has measured enough, it shows only how many files are ready. A large folder can take hours the first time.
- **Activity**: what the background work is doing. When one large file takes a while (10 seconds or more), it names the file, its size, the step (taking out its text, or preparing its passages for search) and how long it has taken so far; there is no percentage, because only the step is known.
- **Speed**: Syami indexes slower while you use the computer, and faster once it has been idle for a few minutes. On battery or with little free memory it stays slow. In the Desktop app the line above the results always says which it is; "Speed up now" there uses full speed until this indexing is finished, and Settings has a permanent choice (**Balanced** or **Fast**). A file that takes long doesn't hold up the others: a very long one, such as a 600-page book, is read last, and one that ran out of time gets a second try with far more time (15 minutes) once the others are done. The window names the ones kept for last; nothing is asked of you.
- **Search by meaning**: whether finding files by what they're about is ready. Without it, Syami still finds files by name, words and dates.
- **Storage**: how much space Syami's own data takes (search data, the list of your files and task history, models), measured from the files on disk.
- **Free space**: free space on the drive, and the reserve Syami always leaves free (10 GB unless you change it).
- **Paused**: Syami stopped preparing files because that would leave less than the reserve free. Search keeps working on what is already prepared, and nothing is lost: free up space, then type `/scan`.

Syami reads 144 file extensions: PDF, Word, PowerPoint, Excel and their OpenDocument equivalents, text and Markdown, about 60 programming languages, configuration files, HTML, RTF, e-mail (`.eml`), EPUB, notebooks and more. Text in images and scanned PDFs is read with Windows' OCR. Files that exist only in OneDrive's cloud are listed by name and date, never downloaded.

## 5. Searching naturally

Type whatever you remember. There is no special syntax to learn.

| You remember | Type |
|---|---|
| what it's about | `notes about kalman filters` |
| part of its name | `thesis`; joined names are found as well: `per vehicle` finds `pervehicle27-paper40.pdf` |
| the folder it is in | `resume` also finds the files in a folder called Resumes |
| words inside it | `router firmware` |
| its exact name | `kalman_filter_notes.txt` |
| its type | `csv files`, `pdfs about transformers` |
| a programming language | `java` finds files about Java and `.java` files; `type:java` only the latter |
| when | `files modified today`, `pdfs from last month`, `photos from 2024` |
| text in a screenshot or scan | `invoice 4471` |
| what a photo shows (visual model) | `photos of the sea`, `/visual mountains and snow`, `similar to 3`; when no picture clearly shows it, Syami says so |

**Age and dates** in plain words: `files older than a year`, `pdfs newer than 2 weeks`, `files not older than a month`, `files modified before 2024`. How old a file is goes by its last change.

In the window, the box and buttons above a list (Type, Size, Modified) narrow what it shows. "These" then means the files still shown. The line above the message box says which files "these" are.

**Where an answer comes, in the window.** What you ask decides it, never how many files there are:

- **A question** (`find my resume`, `show all pictures`, `how many PDFs do I have`) is answered in the chat, with the first files. One button opens all results in a tab.
- **One thing you name** (`move resume.pdf to Archive`, a rename, a new folder) is a card in the chat with its plan, its yes or no, and Undo. No tab opens.
- **A group of files** (`move all Java files to Projects`, `delete the invoices`, sorting, duplicates) opens one tab with a tick beside each file, and stays there until Undo. Untick what should stay; files that may belong are listed below, not ticked. A folder that doesn't exist yet is part of the plan (marked "new folder"). Its name is as you said it: `into Java Folder` makes "Java Folder", `into the Java folder` or `into a folder named Java` makes "Java", and a folder that is already there is used. On the plan you can type another name, and **Browse…** chooses another folder.

Closing a tab brings you back to the one you used last.

**Workspaces in the window:** each workspace has its own overview, tabs and chat. Opening another one leaves them as they are, and only you close a tab. A plan waits in its workspace, and its yes counts only there.

**Themes** are kept, so they show at once the next time. New and changed files join the theme they fit; **Refresh themes** groups everything again.

**Exact operators** when you want them: `name:telemetry` (part of a file name, including files Syami can't read), `type:pdf` (or `type:docx,pptx`), `in:Downloads`, `empty files` (0 bytes), `modified:<2024`, `created:2024-05`, `size:>10mb`. They work alone, with words (`type:pdf in:Inbox raft`), and in `/list`. `/help` lists them.

**Exact phrases** in double quotes: `"budget for the robotics club"` finds only files containing those words in that order (case and punctuation don't matter). Everything inside the quotes is part of the phrase, `name:` and `type:` included. Quote a part that sits within one line or paragraph: a phrase that runs across a break can be missed.

If a request is genuinely ambiguous, Syami asks a numbered question; answer with the number (`1`), or in words.

**Questions about a result:** after a search, ask about one file without searching again: `where is drones mentioned in file one?`, `what does 2 say about the budget?`, `does R1.3 mention kalman?`, `find raft in the second`. Syami answers with the passage, and the page, slide or line when it knows it.

## 6. Understanding results

```text
R1 · Hoard · 2 matches
Best match: drone_project_report.docx (most of your words, a passage close in meaning)
#   Name                        Folder            Type   Modified     Match
1   drone_project_report.docx   Hoard › College   docx   2026-12-25   high · name, content
2   pose_estimate.py            Hoard › College   py     2026-12-25   medium · name, content
more also shows files that match less closely.
```

- **How many results:** every match backed by evidence is there, 5 to a page. The line below the list says where you are (`Showing 1–5 of 34 matches.`); `next` and `previous` turn the page. Files that match less closely are never added to fill a page, and never counted: `next` stops at the last match, and `more` goes on to them, labelled as weaker. Numbers run through all pages, so `details 12` or `exclude 7` works whichever page is shown. Lists by file details (`show me all pdfs`) come 10 at a time. `syami search` outside a session prints every match at once.

- **Best match** (above the list) names the top result and the evidence for it, in plain words.
- **R1** is the result set's handle. Each search gets the next one (R2, R3…); the last 20 are kept for the session. `/clear` only clears the screen, so the numbers go on and old ones stay valid.
- **Match** says how strong the evidence is: *high* (an exact phrase, a passage very close in meaning, or all your words together with the file's name or a close passage), *medium* (at least half of your words, or a passage close in meaning), *low* (neither; listed apart as weaker matches, after `more`). Results that are not ranked by relevance carry no such label; they say what matched instead: the file details (a list by type, folder, size or date), the exact name, or what the picture shows. None of these are percentages.
- **No confident match** means nothing in the workspace is backed by evidence for what you typed. The three closest files are still listed, as probably unrelated; `more` shows the rest.
- **What matches?** (or `why these results?`) shows the passages behind the latest results, with page or line when known, and says so when a file matched only on its name.
- **Understood:** lines show how Syami read your dates, types or folders (for example `Understood: modified 2026-12-07 to 2026-12-07 ("today")`).
- A normal search is **ranked**: best matches first, and not a promise of "every matching file". For a complete list use the details form: `show me all images in the Downloads folder`, or `/list pdf files modified:<2024`.

Working with results:

| Command | Effect |
|---|---|
| `next`, `previous` | turn the page of the latest results |
| `more` | the next page too, and after the last match the weaker ones |
| `details 2` (or `details R1.2`, `the second one`) | everything about a result, including the matching passage |
| `open 2` | open with its usual program (risky types ask first; some are blocked) |
| `show 2 in Explorer` | open its folder with the file selected |
| `only the pdfs in R1`, `/filter R1 pdf` | narrow a set |
| `exclude 3` | a new set without item 3 |
| `/broader` | search again with preferences relaxed |

If a file was moved or deleted after the search, Syami says so ("This file is no longer at that path") and refuses to act on it. Search again to pick it up.

## 7. Using the assistant (language model)

With the optional language model installed (setup offers it; later, `/models install language`; on by default on computers with more than 8 GB of RAM), you can also write freely:

- "could you put the first two into my Pictures folder"
- "Downloads ko type ke hisaab se sort kar do"
- "what is a haiku?" (a short answer, marked "General knowledge; may be wrong", then back to files)

The model only **reads** your request. Retrieved file contents never enter model prompts, though filenames and workspace folder names may reach the model as session context (for example, to resolve references). Syami checks what it understood, rebuilds it as an ordinary command (shown as "Read as: …"), and previews it. It can't change files on its own. It doesn't answer coding requests, anything that changes over time (news, weather, prices), or medical, legal or financial questions.

The optional language model warms up in the background once indexing finishes (on machines with more than 8 GB of RAM). When warmed up, replies take ~2 seconds; if a request runs before warm-up completes, the first reply can take 20–40 seconds on a CPU. `/llm status` shows its state and how many requests this session made; `/llm off` and `/llm on` switch it (saved); `/llm unload` frees its memory now. Without it, everything in this guide except free-form conversational wording still works.

## 8. Organising, moving, copying, renaming

**Type `/` for the list of commands.** It opens in the chat and in the command line, and every letter narrows it. After `/move`, Syami shows what is still missing: which files, in your own words (`all Java files`, `these`), and which folder, with your folders to pick from. Tab goes on to the next part, Enter sends, Esc closes the list. The plan comes first, as always. Ordinary sentences work just the same: `/move all Java files to Archive` and `move all Java files to Archive` are one request. Without the `/`, Tab finishes the first word: `mo` becomes `move`.

**Type `/plan` to choose everything step by step.** In the desktop app it opens a tab of its own, in the command line it asks one thing after the other:

1. **Files:** what you remember, for example `java files` or `wifi password`. Small typos are fine. Certain matches are ticked; less certain ones are listed below and are yours to tick.
2. **Filters**, if you need them: date, size, folder, type, or a word to leave out.
3. **Action:** move, copy, rename, sort or delete. "Add another action" does more with the same files, for example rename them and then move them.

"Review plan" shows every file as it is now and as it will be. Nothing changes before you press the button there, and one undo takes all of it back.

| Task | Example |
|---|---|
| Move | `move 1-3 to D:\Archive`, `move R2.4 to Documents` |
| Copy | `copy them to Pictures` (on a complete list) |
| Every matching file, not only results | `move all PDFs in Inbox to temp`, `move python and java files to Projects`, `delete the screenshots`, `move the 3 largest files to D:\Archive`, `copy all images to the archive`, `delete empty files in the workspace` |
| Several limits in one sentence | `move all java files modified last month which are above 50 kb into Old Code`, `delete screenshots older than a year`, `copy PDFs from 2024 in Inbox larger than 5 mb to Papers` |
| Find and act in one go | `find all Java files and move them into Projects`, `put all PDFs together in a folder called Papers` |
| Folder first, then its files | `create a folder called Java Files and move these into it` |
| Rename | `rename 2 to notes-2024` (the file keeps its extension; type one to change it) |
| Create a folder | `create folder D:\Projects\Thesis` (or `/mkdir <path>`) |
| All but some | `move everything except md files to Archive`, `delete all images but the Holiday folder`; the preview says how many stay |
| Files about a subject | `move all java related files to Projects`: Syami lists the matches with boxes to tick, the strong ones ticked, and changes only what is ticked. The same for `my java notes` or `everything about physics` |
| Delete (to the Recycle Bin) | `delete 2`, `delete all of R5` |
| Sort a folder | `sort C:\Users\you\Downloads by type` (or by extension, year, month, size), `sort this workspace`. Only the files directly in the folder; its subfolders stay as they are |
| Organise, letting Syami ask how | `organise my Downloads folder` |
| Group picked results | `group R2 by year`, `sort R2 by year into D:\Photos` |
| Batch rename | `add prefix 2024- to 1-5`, `add suffix _final to R2`, `replace IMG with Trip in R3`, `number R3 as Goa`, `add date to 1-3` |
| Duplicates | `find duplicates`, `find duplicates in D:\Photos` (the oldest copy is kept). The window shows every copy with its folder, and which stays and which goes, before and after. Ticked copies go to the Recycle Bin; one of each always stays |
| Clean up | `clean up`, `clean up D:\Downloads` (large, old and duplicate files to act on) |

Items can be given as `2`, `1-3`, `1, 4 and 7`, `file one`, `R2.4`, `the first three from R1`, `them` (only on a complete list) or full paths in quotes. A file or folder can also be named: `delete "old plan.txt"` finds it anywhere in your workspace, and only there. `it` or `this file` means the one file you last looked at or changed (`details 2`, `open 2`, a question about it); if there isn't one, Syami asks which.

**Program folders** (an installed or unpacked program: its `.exe` with its libraries) stay whole. `move all .exe files` or `find duplicates` leaves their files out and says how many; `including program folders`, or **Include them** in the window, takes them in. **Saved web pages** (`Trip.html` with its folder `Trip_files`) move together or not at all. When you sort by extension and four or more types have a single file each, those files go together into a folder called Other.

**One plan at a time for the same files:** a new plan for files that already wait in one takes its place. In the window, the ticks in the plan's tab change the plan.

**Screenshots** are the pictures with "screenshot" in their name.

**All matching files or the results?** `all PDFs`, `all empty files` and the like mean every such file in the workspace, or in the folder you name, from a fresh complete list; the preview shows all of them. Words that point at results (`these`, `them`, `R3`, `the first two`) mean those results. Right after a complete list, `all the PDFs` without a place means that list. Files described by topic (`find the notes about raft and move them to Archive`) are only searched: which of the matches you mean is yours to say, so Syami waits for `move 1-3 to Archive`.

Folders can be named the easy way inside your workspace: `here` or `my workspace` (its folder), `a folder called Reports` (a new folder in your workspace; it is created by the task), or the name of a folder that is already in your workspace (`move 2 to the archive`). If that could mean more than one folder, Syami asks which. `Downloads`, `Documents`, `Pictures` and the like mean **your real folders** of that name, not folders in the workspace; the preview always shows the full path before you type `yes`.

When something is missing, Syami asks instead of guessing: "How should I sort …?" with numbered options, or which folder, or which name. Answer with a number, in words, or say `cancel`; in the window, click an answer, choose a folder, or write your own. One instruction is one change: for `delete these and move them to Archive`, Syami asks for one at a time, and for `move these to Archive or Projects` it asks which folder.

**Safety rules Syami always applies:**

- It never overwrites a file; a name clash stops the task.
- It never deletes permanently: deleting goes to the Recycle Bin. That works only on NTFS internal drives, and only if the bin is on, large enough, and won't be pushed into discarding older items. Otherwise Syami refuses before changing anything. It never empties the bin.
- A move to another drive copies, verifies, then recycles the original.
- System and program folders, and Syami's own data, are protected.

## 9. Previewing and approving

Every task shows a preview first:

```text
Preview · Move 1 item to C:\Hoard\Archive  (R4 1)
1  move  kalman_filter_notes.md  R4.1  C:\Hoard\Notes\Signals → C:\Hoard\Archive
1 item, 191 bytes.
Only the results you picked, not every matching file.
Type yes to do exactly this, or no. Anything else cancels it.
```

- In the window, **Select all** above the list ticks or unticks every file, and **Cancel** answers no.
- Type `yes` to do exactly what is shown. `no`, or anything else, cancels it.
- If something changed on disk between the preview and your `yes` (a file edited, a name taken, the bin filled), Syami doesn't run the old plan; it shows a fresh preview to approve.
- The report afterwards lists each step as done or not done.
- In the window, a plan with many files is shown by folder. Open a folder to see its files; **Leave out** takes a file or a whole folder out of the plan, and **Put them back** undoes that. When some files can't be done (a name is taken, for example), you can leave out just those.

## 10. Undo and history

| Command | Effect |
|---|---|
| `/undo` (or `undo`) | undo the latest change of the workspace you are in: previewed, then `yes`. History has the changes of all workspaces |
| `/undo 3` | undo task 3 |
| `/history` | the tasks of the last 30 days and their results |
| `/history clear` | clear the visible history |
| `/finish 3` | finish a move to another drive that was interrupted |

In the window, **Undo** is on the report of the change itself, beside **Show in Explorer**.

Undo moves items back, removes folders it created (while empty), recycles copies it made, and restores deleted items from the Recycle Bin, provided nothing has taken their places. An undo can't itself be undone. If Syami was closed or crashed in the middle of a task, it works out what happened at the next start, before accepting requests.

## 11. Preferences, memory and personality

Syami remembers five preferences, and nothing else about you:

| Preference | Values | Changes |
|---|---|---|
| `reply_length` | short, normal, detailed | length of conversational replies |
| `humour` | off, light, playful | humour in them |
| `explanations` | brief, detailed | how much it explains |
| `language` | English, Hinglish | language of conversational replies |
| `organise_by` | type, extension, year, month, size | the sort used when you say "organise <folder>" without saying how |

- Say it: "keep your replies short from now on" → "Memory updated: short replies." Without "from now on", an instruction ("don't joke around") lasts for this session only. "Actually, …" corrects a saved value.
- Or use commands: `/memory` (what's saved and where it came from), `/memory set reply_length short`, `/memory forget humour`, `/memory clear` (asks first), `/memory pause` and `/memory resume` (learning).
- **Habits:** if you keep giving the same instruction or sorting the same way, Syami suggests saving it, as a command you can run. With strong, consistent evidence over several sessions it saves it itself and tells you how to undo that (`/memory forget …`). It records only counts, never what you typed. Language is only ever suggested. `/memory dismiss <preference>` turns a suggestion down; `/memory reconsider` makes it eligible again.
- **Personality** (with the language model): "for this chat, act like a strict mentor and challenge my assumptions". Syami shows the style it understood and uses it for this session. "Go back to your normal personality" drops it; "from now on, always behave this way" asks before saving it; "use my usual personality" restores it; `/memory forget personality` removes it.

Preferences and personality change only how Syami talks, and the default sort. Previews, confirmations, reports and errors are always the same plain wording.

## 12. Exclusions and privacy

- Syami reads only the folders in your workspaces.
- **Always excluded** (cannot be switched off): Windows and installed programs, application data (including temporary files and browser caches), the Recycle Bin, Syami's own data, keys, credentials and `.env` files.
- **Excluded by default** (can be switched off): Git internals, `node_modules` and other dependencies, virtual environments, build output, caches.
- Your own exclusions:

```text
/exclusions                        list the rules and your own exclusions
/exclusions add D:\Private         leave a folder out everywhere
/exclusions add -w *.iso           leave a type out of this workspace only
/exclusions remove user:2          remove one of your own exclusions
/exclusions off javascript_dependencies     switch a default rule off (on to switch it back)
/exclusions why D:\Projects\app\node_modules   which rule leaves a path out
```

- **An exclusion works at once.** The files it covers leave searches, photo search, lists, duplicate and clean-up suggestions, and file counts straight away, in every window. Syami opens no more of them, with one exception: a file it is already opening or reading at that moment may be read to its end (a few files at most, as Syami reads several at once). What it read is thrown away and never becomes searchable. If you add the exclusion while another window is working, a duplicate search or clean-up already running there opens no more of the files and leaves them out of its result. Only an answer that is just being put on the screen at that moment can still show them, once; asking Syami to do something with one of them afterwards is refused. What Syami had stored about the files can't be found any more, and leaves the index at the end of its current background work. Leftovers of their text can stay inside Syami's index files on your disk until those files are next rewritten: usually soon after, when new or changed files are added or many are left out, but not while nothing changes. To remove every trace, close Syami and delete its data folder (`docs/SETUP.md`, section 9); it then starts fresh.
- **Your files are never touched:** excluding one doesn't move, change or delete it.
- **With `-w`, only this workspace leaves it out.** Other workspaces that include the file keep it, and `/search all` still finds it for them. When the last workspace that includes a file leaves it out or is removed, the file leaves the index too.
- **Left-out folders still show in `list folders`**, marked "left out by an exclusion", because they are still on your disk. Syami just doesn't look inside or search them.
- **Earlier results:** Syami no longer shows or acts on a file from an earlier list once it's left out. Search again.
- **Taking an exclusion away** brings the files back as Syami looks through your folders again. They have to be read again.
- An exclusion of a single file follows its path: if you rename or move the file, exclude it again. A name pattern such as `*.old` also leaves out folders with a matching name.
- Syami never decides for you that a folder of data isn't worth including. Apart from the rules above, everything in your folders is included unless you exclude it.

- Nothing leaves your computer: there is no cloud service, no telemetry, no account. The models run locally and are downloaded only by the setup commands. At the start Syami asks GitHub whether there is a newer version, without saying anything about you or your files; `syami update --off` stops that.
- What is stored, all in `%LOCALAPPDATA%\Syami`: the index of your files, the task history, settings and preferences. Conversations and searches are not stored; the log holds no file contents or searches.
- To remove everything Syami knows but keep the program, close it and delete `%LOCALAPPDATA%\Syami`. To remove Syami itself, use Windows Settings > Apps for Syami Desktop, or double-click `uninstall.cmd` in the folder of the command line version ([SETUP.md §9](SETUP.md#9-uninstall-and-clean-up)).

## 13. Troubleshooting

| Problem | What to do |
|---|---|
| A search finds nothing yet | Syami may still be preparing your files: `/status`. Leave the session open until it says "all files are ready". |
| "Limited search: Search by meaning isn't available right now" | Search by meaning isn't set up: run `setup.cmd` again. Searching by names, words and dates still works. |
| A file you know exists isn't found | Unreadable or unsupported files are found by their name, not their contents: words of the name, `name:<part of the name>` or the exact file name. Check `/exclusions why <path>` too. A file whose full path is 260 characters or longer isn't indexed while Windows' long-path support is off (`/status` says some paths couldn't be read): move its folder higher up or shorten the folder names. |
| A quoted phrase you know is in a file finds nothing | Quote a shorter part that sits within one line or paragraph: a quoted phrase is matched inside one passage, and a phrase that runs across a line or paragraph break can fall between two passages. (Words such as `name:` or `type:` inside quotes are part of the phrase, not operators.) |
| "That folder is always excluded for safety" | It's inside system, program or application-data folders; pick a folder elsewhere. |
| "R2.1 is no longer the file that was listed" | The file was moved, changed or deleted since the search. Search again. |
| A delete is refused | The preview says why (drive type, bin off, too small or too full). |
| The language model answer is slow or missing | `/llm status`. It loads on first use; if it is missing, `/models install language` adds it, and meanwhile Syami searches your words. |
| Photos aren't found by what they show | `/models install visual` (SETUP §4.1), then give Syami a few minutes to look at your pictures. |
| An error | The message says what happened; details are in `%LOCALAPPDATA%\Syami\logs\syami.log` (include it when you report a problem). |

More in [SETUP.md §8](SETUP.md#8-troubleshooting).
