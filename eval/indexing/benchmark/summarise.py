"""Summarises benchmark runs: time until files are searchable, total time, memory.

    python summarise.py raw_2026-12-23.json      the recorded runs (one line per file: type, size, status, seconds)
    python summarise.py <runs folder>            new runs written by run.py (<runs folder>/<name>/index.json)
"""
import json
import sys
from pathlib import Path

DOCS = {".pdf", ".docx", ".pptx", ".xlsx", ".html", ".htm"}
IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp"}


def kind(ext):
    return ("documents" if ext in DOCS else "images" if ext in IMAGES else "notes" if ext in {".txt", ".md"}
            else "json" if ext == ".json" else "code/data")


def load(path):
    if path.is_file():
        return json.loads(path.read_text())
    runs = {}
    for run in sorted(p for p in path.iterdir() if (p / "index.json").exists()):
        r = json.loads((run / "index.json").read_text())
        r["docs"] = [[d["ext"], d["size"], d["status"], d["t"]] for d in r["docs"] if not d["deleted"]]
        r["images"] = [i["t"] if i["ok"] else None for i in r["images"]]
        runs[run.name] = r
    return runs


def at(times, share):
    return round(times[min(len(times) - 1, int(round(share * (len(times) - 1))))], 1)


for name, r in load(Path(sys.argv[1])).items():
    done = sorted((t, kind(e)) for e, _, status, t in r["docs"] if status == "completed" and t is not None)
    half = len(r["docs"]) // 2  # half of ALL files, not of the finished ones
    images = sorted(t for t in r["images"] if t is not None)
    print(f"{name}: {len(done)} of {len(r['docs'])} files searchable; "
          f"half after {round(done[half - 1][0], 1) if len(done) >= half else '-'} s; "
          f"{'total' if r['finished'] else 'stopped at'} {r['indexing_s']:.1f} s; "
          f"photos visually searchable after {round(images[-1], 1) if images else '-'} s; "
          f"peak extra memory {(r['mem_peak'] - r['mem_baseline']) / 2**30:.2f} GB")
    for k in sorted({k for _, k in done}):
        times = [t for t, x in done if x == k]
        print(f"    {k:<10} {len(times):>5} files; median {at(times, .5)} s, 90% {at(times, .9)} s, all {at(times, 1)} s")
