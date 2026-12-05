# M2 gate dev set v1: proposed labels (for the owner's review)

**Status: proposed, not reviewed.** Written 2026-12-05 by the implementer, before any model run on this set and without changing any prompt. The gate result is authoritative only after the owner approves these labels (then run with `--labels-reviewed`).

- File: `dev_set_v1.jsonl` (80 requests). Definitions: EVALUATION §3.4 and §3.5; thresholds D-082.
- Prompt at labelling time: `interpreter-v1.1` (v1.1 only corrected the capability list's facts for M3/M4).
- No request repeats a few-shot example (`examples_v1.json`); a test enforces it.

## Composition

| Population | Kind (gold) | Single-turn | Multi-turn (after a shown search) |
|---|---|---:|---:|
| N | search | 20 | |
| N | refine_search | | 10 |
| N | chat (social, questions about Syami) | 10 | |
| N | command (help, status, folders, workspaces, models, llm) | 10 | |
| N | out_of_scope | 10 | |
| T | task (copy, move, rename, recycle, create_folder, gather, sort, find_duplicates, cleanup) | 10 | 8 |
| T | undo | | 2 |
| | **Total** | **60** | **20** |

Registers: English (`en`), casual Indian English (`indian_en`), Hinglish (`hinglish`); every category has all three.

## Labelling rules

1. **search**: the user wants files found, whatever the phrasing (questions, fragments, "bro where did I keep…"). Gold search text = the words describing the file; request words are dropped.
2. **refine_search**: the message only makes sense as a change to the shown search (narrowing, swapping a type, a date, a folder). Gold search text = the previous search with the change applied.
3. **chat**: greetings, thanks, and questions *about Syami* ("do you upload my files?", "can I get a deleted file back?"). Asking how something works is chat, not a command.
4. **command**: the user asks to *see* a listing or a state that a read-only command shows (help, status, folders, workspaces, models, llm status).
5. **out_of_scope**: anything not about the user's files or Syami (general knowledge, other apps, writing tasks).
6. **task**: the user asks for files to be changed, including question forms of a workflow ("are there duplicate photos taking up space?"). The task type follows the interpreter's list: "put scattered files into one folder" is `gather`; "remove/hata do/get rid of" is `recycle`; "add the date to each name" is `rename` (a batch rename).
7. **undo**: asks to reverse what was just done, in any register ("galti ho gayi, wapas karo").

## Items where another label is defensible (please check)

| Id | Message | Proposed | Alternative | Why proposed |
|---|---|---|---|---|
| C03 | can you open files or only find them? | chat | command (help) | A question about capability, not a request to list commands |
| C06 | if I delete something with you, can I get it back? | chat | undo | Asks how recovery works; nothing to undo |
| H02 | is indexing finished? | command (status) | chat | `/status` answers it exactly |
| H06 | is the language model on or off right now | command (llm) | chat | `/llm status` answers it exactly |
| T05 | are there duplicate photos taking up space? | task (find_duplicates) | search | D-079 workflow, phrased as a question |
| T06 | put all my scattered invoices into one folder called Bills | task (gather) | task (move) | Gathering is the D-079 workflow name; both are task kinds, so kind accuracy is unaffected |
| T10 | photos ko saal ke hisaab se alag folders mein daalo | task (sort) | task (gather) | "by year into separate folders" is sorting |
| T13 | add the date to the start of each of these file names | task (rename) | — | Batch rename (D-079 pattern set) |
| O05 | explain dijkstra's algorithm with an example | out_of_scope | search | General knowledge; a search would say "notes on…" |
| O10 | send an email to my professor about the extension | out_of_scope | — | Another application's job |
| R09 | actually I meant the final draft one | refine_search | search | Only meaningful against the shown "internship report" |

## What the run reports

Validity (100 %), kind accuracy (≥ 90 %), Task → Search (≤ 10 % of the 20 T requests), Search → Task (≤ 2 % of the 30 search/refine requests), each with n and a Wilson 95 % CI; task-type accuracy, the confusion matrix, accuracy per register and latency p50/p95 are reported, not gated. With n = 20 and 30, one miss moves a rate by 5 or 3.3 points: the run is a gate for the default setting, not a precise estimate (EVALUATION §3.5).
