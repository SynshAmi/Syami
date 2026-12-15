# Syami Product

| | |
|---|---|
| Status | Product vision and capability scope for the current cycle (D-059). What is actually built: [ROADMAP.md](ROADMAP.md) §1 (2026-12-07: the Status column below says what is built, with the gaps). Version 1.3, 2026-12-04: M2 scope (D-089). Version 1.2, 2026-12-04: the owner's M1 review decisions D-078–D-088 reflected. Version 1.1, 2026-12-03: D-071–D-077. |
| Governed by | [PRINCIPLES.md](PRINCIPLES.md) |
| Behaviour contracts | [QUERY_ARCHITECTURE.md](QUERY_ARCHITECTURE.md), [ASSISTANT_TASKS_MODELS.md](ASSISTANT_TASKS_MODELS.md) |
| Delivery | [ROADMAP.md](ROADMAP.md) |

---

## 1. What Syami is

Syami is a **Windows-first, privacy-first, local-first AI assistant for your files.** You talk to it in a terminal session, in plain language, and it:

- finds files from whatever you remember about them: words in them, their name, type, folder, dates, size, what an image shows, or the text in a screenshot or a scanned document;
- answers questions about where things are and what they contain, from evidence it shows you;
- creates folders and folder structures, and copies, moves, renames and organises files and folders, one at a time or in batches;
- finds exact duplicates and helps clean up folders through guided choices;
- undoes what it did, where the filesystem allows, and says plainly where it cannot.

It asks when a request is unclear, shows exactly what it will do before it changes anything, waits for your approval, and reports what happened.

Everything runs on your computer. Your files, their contents, your requests and your index never leave it. AI models are optional downloads you approve, and Syami never falls back to a cloud service.

Syami is meant to be usable by other people, not just demonstrable.

**One complete project** (D-088). Everything in §3 belongs to the final product, visual search and OCR included. The milestones in ROADMAP.md phase the implementation; there are no release tiers.

---

## 2. The experience

- **Natural language is the primary interface.** Slash commands and a structured task syntax exist as shortcuts, for use without the optional language model, and for testing (ASSISTANT_TASKS_MODELS §2).
- **One continuous assistant.** Search results, questions, previews, progress and reports appear in one scrolling conversation. Earlier results can be referred to ("move the first three", "open the second one").
- **Questions only when they matter.** "Find my transformer notes" just searches. Syami asks only when a real ambiguity would change the answer or something essential is missing, never about filters you did not mention (D-077, D-009).
- **Act on a result directly:** open it, show it in File Explorer, or see its details (D-077). Executables, installers, scripts and shortcuts open only after a specific warning and your confirmation, and some files are not opened at all; Show in File Explorer is always offered (D-083).
- **Readable in any window.** Results adapt to the terminal width without cutting off columns, and a details view shows one result in full (D-077).
- **Precise before acting.** Every change to files is previewed with exact counts and names, approved explicitly, executed safely, and reported from what actually happened.
- **Honest about limits.** Degraded or partial behaviour is always labelled (PRINCIPLES 5, 10).

---

## 3. Capabilities

| Capability | Status | Where defined |
|---|---|---|
| Local index of selected folders: metadata for every file, content for 144 file extensions (136 documents, 8 image types read by OCR) | **Built** (S1–S7b, M8) | QUERY_ARCHITECTURE §10, §18; FORMAT_AUDIT.md |
| Hybrid search: identity, lexical and semantic channels, metadata constraints, operators, quoted phrases, clarification, labelled result groups, opt-in broader search | **Built** (S5–S6) | QUERY_ARCHITECTURE |
| Conversational REPL (`syami lockin`) with search, status, folder and exclusion management, background indexing in the session, and the Syami mascot | **Built** (M2, D-090–D-097) | ASSISTANT_TASKS_MODELS §14, §17 |
| Model management: consent, integrity, storage, enable/disable/remove (embedding model first) | **Built as local import** with SHA-256 verification, list, verify, remove (D-091); downloads are explicit setup commands, not an in-app consent screen (D-092) | ASSISTANT_TASKS_MODELS §13 |
| Result-set references; result actions (open with the normal/risky/blocked policy, show in File Explorer, details); image and age vocabulary for metadata discovery | **Built** (M3, D-098, D-100) | ASSISTANT_TASKS_MODELS §5; QUERY_ARCHITECTURE §10 |
| File tasks: create folders, copy, move, rename, send to Recycle Bin (refused when Windows could delete the item or older bin items permanently); preview, approval, journal, undo for 30 days with a check of what is still recoverable, crash recovery | **Built** (M4, D-098); Recycle Bin on NTFS fixed drives only (D-106) | ASSISTANT_TASKS_MODELS §6–§11 |
| Local LLM (`qwen3.5:4b` in `llama-server`): interpretation, clarification, follow-ups, refinement, conversational replies | This cycle: search, refinement, chat, help and status in M2 (D-089); file tasks in M5; optional install; off by default on 8 GB machines; no smaller model tier (D-078). **Built:** search, refinement, chat, help, status, and move/copy/delete over result references (D-096, D-101); on by default above 8 GB of RAM, off at 8 GB or less (D-117, amending D-102); organising and renaming in plain words added by D-109; preferences, personality and short general answers by D-110 to D-116 | ASSISTANT_TASKS_MODELS §2–§4, §13, §14 |
| Organising: gather; organise and sort by extension, type, date (year, month), size and other metadata; batch rename (prefix, suffix, text replacement, numbering, metadata date); folder structures; exact duplicates; old/large files; guided cleanup; batch requests and follow-up refinements in natural language (D-079) | **Built as typed commands** (M6, D-103): gather, sort, batch rename, duplicates, old/large lists, guided cleanup. Not built: organising through the language model; renames that need swaps or chains (blocked) | ASSISTANT_TASKS_MODELS §7, §12 |
| Visual search: images by description, similar images | **Built** (M7, D-104); optional install; CLIP ViT-B/32 chosen by the owner, the E20 benchmark dropped | ASSISTANT_TASKS_MODELS §15 |
| OCR: text in screenshots, photos of documents and scanned PDFs | This cycle (M8); optional install; engine and renderer chosen by a spike (D-081). **Built** (M8, D-105) with Windows OCR, nothing to install; the E21 spike dropped | ASSISTANT_TASKS_MODELS §16 |
| Evaluation report with measured results per capability | **Partly done:** results per decision in results.md; no consolidated report, several evaluations not run (ROADMAP §1, M9) | EVALUATION.md |

**Deferred, with reasons in results.md** (D-059, D-063, D-066): LLM fine-tuning; summarising documents with the LLM; any cloud provider; near-duplicates; automatic content- or image-based categorisation; regex renames; folder merging and archiving; permanent deletion and overwriting; "files I haven't opened" (unreliable access times); image captioning; face recognition; a standalone executable; legacy `.doc`/`.ppt` and other deferred formats (D-058).

---

## 4. Demo script (the stability checkpoint and M10 target)

*Realised as [DEMO.md](DEMO.md) (D-128), rehearsed by `tools\demo.py check`. Differences from the plan below: there
is no model consent screen (setup downloads the search model; the other models are separate, optional installs);
folders are created one per command; renaming uses the batch-rename forms (`number 1-4 as …`); deleting goes
through `clean up`. Visual search is optional.*

1. Install with `uv`; first run: guided onboarding (entire laptop, specific folders or common locations, D-094) into a named workspace, see indexing progress; consent screen for the embedding model and the optional LLM.
2. "Find that PDF about intelligent agents." Then "only the ones from last year".
3. "Show me all images in Downloads." Then "move them to Pictures\2024" → preview → approve → report → `/undo`.
4. "Organise my Downloads" → guided choices → sort by type → preview → approve.
5. "Find duplicates in Documents" → groups → choose copies → Recycle Bin.
6. "Create folders for my college subjects: Maths, Physics, Chemistry."
7. "Rename these consistently" → numbering pattern → before/after preview.
8. "Delete the old installers" → "older than what?" → preview → Recycle Bin.
9. (M7) "Photos of a whiteboard"; "more like the second one". (M8) "The screenshot with 'access denied'."

---

## 5. Product principles

The binding principles are in [PRINCIPLES.md](PRINCIPLES.md). For this product they mean:

- **Local-first and privacy-first;** no cloud fallback for any AI capability.
- **CPU-first,** with GPU acceleration used where available; graceful degradation on lower-end hardware. Search and structured file tasks work without the language model everywhere. On 8 GB machines the model is optional and off by default, and no performance is promised there until it is measured (D-074).
- **Optional model downloads,** with storage and hardware requirements shown before consent.
- **Safe, explicit, reversible** file operations wherever the filesystem allows; never overwrite; never delete permanently. Syami uses the Windows Recycle Bin, but never trusts it blindly: where Windows might delete permanently, Syami stops and offers safe choices (D-071), and it refuses a recycle that could make Windows purge older bin items (D-087). Syami performs every operation itself; it never runs generated PowerShell or shell commands (D-088).
- **No overengineering:** the simplest design that delivers the capability, without speculative abstractions.
- **Reproducible installation** from the repository; a standalone Windows executable is a later packaging goal and never a reason to delay a runnable application.
