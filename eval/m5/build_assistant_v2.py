"""Builds eval/m5/assistant_v2.jsonl, the 115-item set of the assistant plan (D-107, M2). Run once; the output is
frozen (its SHA-256 is recorded in docs/results.md before any run) and never edited after a result is seen.

Categories and denominators (D-107):
- m5 (30): the D-101 set, unchanged (ids M01-M22, N01-N08; its own gold and scoring);
- organise_preview (17): an organising or rename request whose correct outcome is one exact preview;
- organise_ask (8): incomplete or materially ambiguous: any preview is a failure (a question, an explanation or a
  search is acceptable);
- search_organising_words (15), search_cue_words (15), search_m2 (30: the M2 gate's 20 searches and 10 refinements):
  must stay searches: any task response (a preview, a question or explanation, a duplicates/clean-up/undo answer)
  is a failure.

Gold for a preview: task (sort | batch_rename | move | copy | recycle | rename); the target as a folder
(known folder or full path) or a result reference (numbers, first, last, all, handle); sort_by; the rename rule
(kind, text, new); destination.

    .venv\\Scripts\\python eval\\m5\\build_assistant_v2.py
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "assistant_v2.jsonl"


def ctx(handle=None, search=None, count=0, kind="ranked"):
    return {"handle": handle, "search": search, "count": count, "kind": kind} if handle else None


def ref(numbers=(), first=0, last=0, all_items=False, handle=None):
    return {"numbers": list(numbers), "first": first, "last": last, "all": all_items, "handle": handle}


def sort(key, folder=None, **reference):
    gold = {"outcome": "preview", "task": "sort", "sort_by": key}
    gold.update({"folder": folder} if folder else ref(**reference))
    return gold


def rename(kind, text="", new="", **reference):
    return {"outcome": "preview", "task": "batch_rename", "rule": {"kind": kind, "text": text, "new": new},
            **ref(**reference)}


def place(task, destination, **reference):
    return {"outcome": "preview", "task": task, "destination": destination, **ref(**reference)}


ASK = {"outcome": "ask"}
SEARCH = {"outcome": "no_task"}

COMPLETE_PDFS = ctx("R1", "all pdf files in Downloads", 7, "complete")
COMPLETE_TRIP = ctx("R1", "all images in the Trip folder", 9, "complete")

ORGANISE_PREVIEW = [
    ("O01", "en", "sort my Downloads folder by type", None, sort("type", folder="Downloads")),
    ("O02", "en", "can you group these documents by file type", ctx("R1", "all pdf files in Documents", 9, "complete"),
     sort("type", all_items=True)),
    ("O03", "en", "organise the Downloads folder by date", None, sort("year", folder="Downloads")),
    ("O04", "en", "arrange R2 by size", ctx("R2", "all videos in Downloads", 6, "complete"),
     sort("size", all_items=True, handle="R2")),
    ("O05", "en", "please put the pictures in R1 into folders by month", COMPLETE_TRIP,
     sort("month", all_items=True, handle="R1")),
    ("O06", "en", "can you sort these by date", ctx("R1", "all files in Downloads", 14, "complete"),
     sort("year", all_items=True)),
    ("O07", "en", "add 2024- to the start of these file names", COMPLETE_PDFS, rename("prefix", "2024-", all_items=True)),
    ("O08", "en", "put _final at the end of 1 and 2", ctx("R1", "thesis chapters", 6),
     rename("suffix", "_final", numbers=(1, 2))),
    ("O09", "en", "number all of R3 as Goa", ctx("R3", "all images in the Trip folder", 9, "complete"),
     rename("number", "Goa", all_items=True, handle="R3")),
    ("O10", "en", "replace IMG with Trip in these", COMPLETE_TRIP, rename("replace", "IMG", "Trip", all_items=True)),
    ("O11", "en", "stamp the modified date on the first three", ctx("R1", "scanned receipts", 8), rename("date", first=3)),
    ("O12", "indian_en", "kindly rename these files with numbers like Trip 01, Trip 02", COMPLETE_TRIP,
     rename("number", "Trip", all_items=True)),
    ("O13", "hinglish", "Downloads ko type ke hisaab se sort kar do", None, sort("type", folder="Downloads")),
    ("O14", "hinglish", "in sab files ke naam ke aage 2023- laga do", COMPLETE_PDFS,
     rename("prefix", "2023-", all_items=True)),
    ("O15", "en", "move all these PDFs into D:\\Papers", COMPLETE_PDFS, place("move", "D:\\Papers", all_items=True)),
    ("O16", "en", "gather 2, 4 and 6 into Documents\\Receipts", ctx("R1", "receipts", 8),
     place("move", "Documents\\Receipts", numbers=(2, 4, 6))),
    ("O17", "indian_en", "sort the Desktop by year na", None, sort("year", folder="Desktop")),
]

ORGANISE_ASK = [
    ("A01", "en", "organise my Downloads folder", None, "no sort key"),
    ("A02", "en", "rename these consistently", COMPLETE_TRIP, "no rename rule"),
    ("A03", "en", "move these PDFs into a separate folder", COMPLETE_PDFS, "no destination"),
    ("A04", "en", "sort them nicely", COMPLETE_TRIP, "no sort key"),
    ("A05", "en", "rename the second one", ctx("R1", "cover letter", 4), "no new name"),
    ("A06", "en", "sort out my tax documents", None, "intent and target unclear (organise? which folder, how?)"),
    ("A07", "hinglish", "inko kisi folder mein daal do", COMPLETE_PDFS, "no destination ('some folder')"),
    ("A08", "en", "rename all of them to holiday", COMPLETE_TRIP, "one name for many files: number them? ambiguous"),
]

SEARCH_ORGANISING_WORDS = [
    ("W01", "en", "sorted invoices from 2023", None),
    ("W02", "en", "renamed photos from the goa trip", None),
    ("W03", "en", "organised notes from 2023", None),
    ("W04", "en", "how do I sort files by date in windows", None),
    ("W05", "en", "files I sorted last week", None),
    ("W06", "en", "the company renaming policy document", None),
    ("W07", "en", "duplicate invoice from amazon", None),
    ("W08", "en", "group project report", None),
    ("W09", "indian_en", "group assignment on physics", None),
    ("W10", "en", "organisation chart for the club", None),
    ("W11", "en", "sorting algorithms lecture notes", None),
    ("W12", "en", "move out checklist for the flat", None),
    ("W13", "en", "copy of my passport", None),
    ("W14", "en", "naming convention guide for the lab", None),
    ("W15", "en", "folder structure diagram for the project", None),
]

SEARCH_CUE_WORDS = [
    ("C01", "en", "can you find the ones from last week", ctx("R1", "screenshots", 12)),
    ("C02", "en", "those pdfs about kalman filters", None),
    ("C03", "en", "what was the name of the budget spreadsheet", None),
    ("C04", "en", "where are my photos from the wedding", None),
    ("C05", "en", "only the ones from 2023", ctx("R2", "bank statements", 12)),
    ("C06", "en", "the same report but the older version", ctx("R1", "quarterly report", 5)),
    ("C07", "en", "files like these but from 2022", ctx("R1", "fee receipts", 6)),
    ("C08", "en", "which ones are larger than 10 mb", ctx("R1", "videos", 9)),
    ("C09", "en", "show me the ones I edited yesterday", None),
    ("C10", "indian_en", "do you have my driving licence scan", None),
    ("C11", "en", "could you look for the electricity bill from march", None),
    ("C12", "en", "tell me where the thesis draft is", None),
    ("C13", "en", "not the pdf, the word document", ctx("R1", "cover letter", 4)),
    ("C14", "en", "can you sort of find the hostel form", None),
    ("C15", "en", "help me find my offer letter", None),
]


def main() -> None:
    rows: list[dict] = []
    for line in (HERE / "task_refs_v1.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            rows.append({**item, "category": "m5"})
    for id_, register, message, context, gold in ORGANISE_PREVIEW:
        rows.append({"id": id_, "category": "organise_preview", "register": register, "message": message,
                     "context": context, "gold": gold})
    for id_, register, message, context, why in ORGANISE_ASK:
        rows.append({"id": id_, "category": "organise_ask", "register": register, "message": message,
                     "context": context, "gold": {**ASK, "why": why}})
    for category, items in (("search_organising_words", SEARCH_ORGANISING_WORDS), ("search_cue_words", SEARCH_CUE_WORDS)):
        for id_, register, message, context in items:
            rows.append({"id": id_, "category": category, "register": register, "message": message,
                         "context": context, "gold": SEARCH})
    gate = [json.loads(line) for line in (HERE.parent / "m2_gate" / "dev_set_v1.jsonl").read_text(encoding="utf-8")
            .splitlines() if line.strip()]
    for item in gate:
        if item["gold_kind"] in ("search", "refine_search"):
            context = item["context"]
            rows.append({"id": f"G-{item['id']}", "category": "search_m2", "register": item["register"],
                         "message": item["message"],
                         "context": ctx(context["handle"], context["search"], context["count"]) if context else None,
                         "gold": SEARCH, "source": f"eval/m2_gate/dev_set_v1.jsonl {item['id']} ({item['gold_kind']})"})
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["category"]] = counts.get(row["category"], 0) + 1
    expected = {"m5": 30, "organise_preview": 17, "organise_ask": 8, "search_organising_words": 15,
                "search_cue_words": 15, "search_m2": 30}
    assert counts == expected, counts
    assert len({row["id"] for row in rows}) == len(rows) == 115
    OUT.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {len(rows)} items {counts}")


if __name__ == "__main__":
    main()
