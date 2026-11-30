# Handwritten queries (D-044)

Handwritten queries are evaluation-only. They are used for cue frequency (E1), for E3's wrong-memory weights, and to check that results also hold on real phrasing. About 15–20 to start; add more whenever you search for something in real use. They are not a blocker for anything.

**Where:** `eval/local/handwritten_queries.jsonl`. This folder is git-ignored: queries about your own files may reveal private information, so they never leave the machine.

**Format:** one JSON object per line. Only `query` is required.

```json
{"query": "that pdf about kalman filters i made for robotics", "author": "S", "written": "2026-12-02", "target_kind": "local", "target": "C:\\Users\\...\\robotics\\kalman.pdf", "remembered": "type, topic, roughly when", "notes": ""}
```

| Field | Meaning |
|---|---|
| `query` | Exactly what you would type, typos and all. Write it before looking at the file. |
| `author` | Initials, so queries from friends can be told apart (optional). |
| `written` | Date written (helps resolve "last week"). |
| `target_kind` | `local` (a file on this laptop), `synthetic` (a corpus document id such as `t06_d07`), or `none` (no specific file; still useful for E1). |
| `target` | The path or document id; leave out for `none`. |
| `remembered` | What you remembered about the file, in a few words (optional). |
| `wrong_memory` | `true` if something you remembered turned out wrong, e.g. it was a Word file, not a PDF (feeds E3; optional). |
| `notes` | Anything else (optional). |

Tips: write the query first and look up the target afterwards. Don't polish the wording; real phrasing is the point.
