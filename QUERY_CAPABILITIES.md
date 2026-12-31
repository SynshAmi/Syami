# Syami — User Query & Conversational Capability Guide

This guide documents what Syami v1.0.1 supports, how to phrase requests for the best results, and what limitations remain, with the language model off and on. The ratings come from the project's automated tests and the multi-turn conversation evaluations run during development; they are not a guarantee for every wording.

Classifications:
- **Supported**: Works consistently across varied phrasings.
- **Supported with limitations**: Works under specific conditions or has known edge cases.
- **Unsupported**: Not handled reliably yet.

---

## 1. Workspace, Folder & Pagination Understanding

| Capability | LLM Off | LLM On (`Qwen3.5 4B`) | Notes & Examples |
|---|---|---|---|
| **Active workspace, overview & project folders** | **Supported** (Reliable) | **Supported** (Reliable) | `"Which workspace am I currently working in?"`, `"Give me an overview of this workspace"`, `"What projects do I have here?"`, `"What folders are inside this workspace?"`. |
| **Folder contents & 100-file pagination** | **Supported** (Reliable) | **Supported** (Reliable) | `"Show me the contents of my University folder"`, `"What is inside Logs_And_Datasets?"` → `"next"`, `"show the previous page"`, `"more"`. |

---

## 2. Natural-Language & Semantic Search

| Capability | LLM Off | LLM On (`Qwen3.5 4B`) | Notes & Examples |
|---|---|---|---|
| **Natural-language & project-context search** | **Supported** (Reliable) | **Supported** (Reliable) | `"Find documents about database indexing"`, `"I need the documents where I discussed how messages are delivered reliably"`, `"Find the notes about handling offline users and message queues"`. |
| **Exact file-detail enumeration** | **Supported** (Reliable) | **Supported** (Reliable) | `"Find all my Markdown files"`, `"all markdown files in temp"`, `"every single one of my TXT files"`, `"PDF files located in University"`. Returns an uncapped `complete` list (~0.31 s on a warm 320-file workspace). |
| **Dates and ages** | **Supported** (Reliable) | **Supported** (Reliable) | `"files older than a year"`, `"pdfs newer than 2 weeks"`, `"files not older than a month"`, `"files modified before 2024"`. Age goes by the last change. |
| **Several kinds at once** | **Supported** (Reliable) | **Supported** (Reliable) | `"python and java files"`, `"pictures and music"`, `"the 3 largest files"`. |
| **File count queries** | **Supported with limitations** | **Supported** (Reliable) | `"How many markdown files do I have?"`, `"what's the number of pics?"`. |

---

## 3. Contextual Follow-Ups, Topic Switching & Continuity

| Capability | LLM Off | LLM On (`Qwen3.5 4B`) | Notes & Examples |
|---|---|---|---|
| **Progressive narrowing & type switching** | **Supported** (Reliable) | **Supported** (Reliable) | `"Find all my Markdown files"` → `"From these, show me the ones that discuss Java"` → `"Only include the files in University"` → `"Now show me the PDFs instead"`. |
| **Topic switching & returning to earlier sets (`R1`..`R20`)** | **Supported** (Reliable) | **Supported** (Reliable) | `"all pdf files in University"` (`R1`) → `"Search for files in my Music Recommender project"` (`R2`) → `"Go back to R1 and narrow them to documents modified in 2025"`. Up to 20 sets are kept. |
| **Task interruption & resumption (`pause`/`resume`)** | **Supported** (Reliable) | **Supported with limitations** (Limited) | `"move 1 to Archive"` → `"what is the weather in Tokyo?"` → `"resume"` → `"yes"`; `"organise temp"` → `"list all folders"` → `"continue"` → `"by type"` → `"yes"`. A `"yes"` while paused never executes the paused task. Other resume wordings (e.g. `"let's go back to what we were doing before"`) may occasionally be read as `chat` by `Qwen3.5 4B`. |
| **Pending preview corrections** | **Supported with limitations** (Limited) | **Supported with limitations** (Limited) | `"actually call the folder Final_Box"` updates the destination folder name on a pending preview. Changing source selection on a pending preview requires issuing a new task. |

---

## 4. Compound Tasks, Paths, Previews & Safety

| Capability | LLM Off | LLM On (`Qwen3.5 4B`) | Notes & Examples |
|---|---|---|---|
| **Compound search + create folder + move/copy** | **Supported with limitations** (Limited) | **Supported with limitations** (Limited) | `"move all markdown files in temp into a new folder called Temp_MD"`, `"copy all pdf files in University into a new folder called Uni_PDFs"`. Use `"to"` or `"into"` before the destination folder and `"modified in <year>"` / `"created in <year>"` for dates. |
| **Step by step with `/plan`** | **Supported** (Reliable) | **Supported** (Reliable) | Choose the files, then filters, then one or more actions. Small typos are fine. The whole plan is shown first, and one undo takes all of it back. |
| **Several limits in one sentence** | **Supported with limitations** (Limited) | **Supported with limitations** (Limited) | `"move all java files modified last month which are above 50 kb into Old Code"`, `"delete screenshots older than a year"`, `"move everything except md files to Archive"`. What isn't clear is asked. |
| **Nested & explicit full-path destinations** | **Supported** (Reliable) | **Supported** (Reliable) | `'create folder "C:\\...\\University\\DBMS_Coursework\\Documentation"'`, `'copy 1 to "C:\\...\\Documentation"'`. |
| **Previews, explicit approval, undo & safety** | **Supported** (Reliable) | **Supported** (Reliable) | Every change previews and requires `"yes"`; `"no"` cancels safely; protected paths (`C:\Windows`) and invalid folder names are blocked; `"undo that"` reverses completed moves/copies. |
| **Ambiguity & duplicate-name clarification** | **Supported** (Reliable) | **Supported** (Reliable) | `"Move the project files"` asks for clarification instead of searching; `"organise temp"` asks how to sort; `"rename report.pdf to old_report.pdf"` → `"the one in Archive"` resolves the intended file. |
| **Unsupported file operations** | **Unsupported** | **Unsupported** | `"zip a.txt"`, `"convert report.pdf to word"`, `"email a.txt"`, `"create a file called notes.txt"`, `"merge FolderA into FolderB"` get a plain answer that Syami can't do this (and what it can do), in both modes, instead of a search. |

---

## 5. Practical Prompting Guidance

- **Not sure how to say it?** Type `/` for the list of commands, or `/plan` to choose everything step by step.
- **Be explicit with file type, folder, or topic:** `"Move all markdown files in Messaging App into a new folder called Messaging_Backup"`
- **Use `"modified in <year>"` or `"created in <year>"`:** Bare years like `"2024 DOCX files"` are treated as ambiguous by design.
- **Refer to earlier searches by handle (`R1`, `R2`):** `"Go back to R1 and narrow to 2025"` or `"details about R1.2"`.
- **Use `"resume"` or `"continue"`** to return to a paused task after asking a side question.
- **Use `"to"` or `"into"` before destination folders:** `"copy all pdfs in University into a new folder called Uni_PDFs"`.
