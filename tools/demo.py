"""The M10 demo: build a disposable demo folder, and rehearse the demo script through the real session (D-128).

Usage (repository root):
    .venv\\Scripts\\python tools\\demo.py make <folder>     a fresh demo folder to record with (docs/DEMO.md)
    .venv\\Scripts\\python tools\\demo.py check <base>      build one in <base>, run every demo line through the real
                                                           session in a scratch data folder, report each step

The folder must be outside %TEMP% and %LOCALAPPDATA% (Syami always leaves those out). It holds only generated or
synthetic public content: documents from the evaluation corpus (eval/data/generated/corpus), generated screenshots
with readable text, dummy installers and deliberate duplicates. No personal file is read.

`check` uses the language model when it is installed in Syami's model store (read only; nothing is downloaded) and
answers **no** to every delete or clean-up preview, so nothing is sent to the Recycle Bin. It writes the full
transcript to <base>\\demo_check\\transcript.txt and prints one line per step; exit code 0 when every step behaved
as the script expects.
"""
from __future__ import annotations

from datetime import datetime
import io
import json
import os
from pathlib import Path
import shutil
import sys
import time
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "eval" / "data" / "generated" / "corpus"
MARKER = ".syami_demo_folder"

# (topic in the corpus, subfolder of Documents, how many)
DOCUMENTS = [("kalman_filters", "College\\Robotics", 6), ("raft_consensus", "College\\Distributed Systems", 5),
             ("transformers", "College\\Machine Learning", 5), ("btree", "College\\Databases", 4),
             ("budget", "Personal\\Money", 5), ("taxes", "Personal\\Money", 4), ("japan_trip", "Personal\\Travel", 5),
             ("baking", "Personal\\Recipes", 5), ("fitness", "Personal\\Health", 4), ("team_syncs", "Work", 5),
             ("presentation_skills", "Work", 5), ("home_network", "Notes", 4)]


def _corpus() -> list[dict]:
    return json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))["documents"]


def _screenshot(path: Path, lines: list[str]) -> None:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1280, 200 + 90 * len(lines)), (245, 245, 245))
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 56)
    except OSError:
        font = ImageFont.load_default()
    draw.rectangle((0, 0, 1280, 70), fill=(40, 90, 160))
    for number, line in enumerate(lines):
        draw.text((60, 120 + 90 * number), line, fill=(20, 20, 20), font=font)
    image.save(path)


def make(folder: Path) -> Path:
    """A fresh demo folder (refuses a non-empty folder it did not make)."""
    folder = folder.resolve()
    for forbidden in (os.environ.get("TEMP", ""), os.environ.get("LOCALAPPDATA", "")):
        if forbidden and str(folder).lower().startswith(forbidden.lower()):
            raise SystemExit("Choose a folder outside %TEMP% and %LOCALAPPDATA%: Syami always leaves those out.")
    if folder.exists() and any(folder.iterdir()):
        if not (folder / MARKER).exists():
            raise SystemExit(f"{folder} is not empty and is not a demo folder; choose an empty or new folder.")
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARKER).write_text("made by tools/demo.py; safe to delete", encoding="utf-8")
    documents, downloads, pictures = folder / "Documents", folder / "Downloads", folder / "Pictures"
    for path in (documents, downloads, pictures):
        path.mkdir()
    corpus = _corpus()
    used = set()
    for topic, subfolder, count in DOCUMENTS:
        target = documents / subfolder
        target.mkdir(parents=True, exist_ok=True)
        picked = [d for d in corpus if d["topic"] == topic and not d.get("copy_of")][:count]
        for doc in picked:
            source = CORPUS / doc["relpath"]
            name = source.name
            if name.lower() in used:
                continue
            used.add(name.lower())
            shutil.copyfile(source, target / name)
    last_year = datetime(datetime.now().year - 1, 6, 15, 10, 0).timestamp()
    long_ago = datetime(datetime.now().year - 3, 3, 2, 9, 0).timestamp()
    # Downloads: PDFs about Kalman filters (two from last year), screenshots, old installers, a duplicate.
    pdfs = [d for d in corpus if d["topic"] == "kalman_filters" and d["format"] == "pdf"][:3]
    for number, doc in enumerate(pdfs):
        target = downloads / f"intelligent_agents_{CORPUS.joinpath(doc['relpath']).name}" if number == 0 else \
            downloads / CORPUS.joinpath(doc["relpath"]).name
        shutil.copyfile(CORPUS / doc["relpath"], target)
        if number < 2:
            os.utime(target, (last_year, last_year))
    _screenshot(downloads / "Screenshot 2026-11-02 101544.png", ["Access denied", "You need permission to open this folder."])
    _screenshot(downloads / "Screenshot 2026-11-20 184210.png", ["Invoice 4471", "Total due: 2,350.00"])
    _screenshot(downloads / "whiteboard_meeting.png", ["Sprint goals", "1. ship search", "2. fix undo"])
    for name, size in (("vlc-3.0.20-win64.exe", 400_000), ("python-3.11.4-amd64.exe", 300_000),
                       ("zoom_installer_old.msi", 250_000), ("printer_driver_setup.exe", 150_000)):
        path = downloads / name
        path.write_bytes(b"MZ" + bytes(size))  # a dummy, never run: only its name, size and date matter
        os.utime(path, (long_ago, long_ago))
    duplicate = next((documents / "Personal\\Money").iterdir())
    shutil.copyfile(duplicate, downloads / duplicate.name)
    shutil.copyfile(duplicate, documents / "Notes" / f"copy of {duplicate.name}")
    (pictures / "2024").mkdir()
    return folder


# --- the rehearsal -------------------------------------------------------------------------------------------

# (line to type, outcome kinds that count as working, what the step shows). {demo} is the demo folder.
SCRIPT = [
    ("/status", {"StatusOutcome"}, "progress and what is searchable"),
    ("find that pdf about kalman filters", {"SearchOutcome"}, "search by topic and type"),
    ("only the ones modified last year", {"SearchOutcome"}, "refining the last search by date"),
    ("access denied", {"SearchOutcome"}, "OCR: text inside a screenshot"),
    ("show me all images in the Downloads folder", {"SearchOutcome"}, "a complete list"),
    ("move them to {demo}\\Pictures\\2024", {"TaskPreviewOutcome"}, "a move, previewed"),
    ("yes", {"TaskReportOutcome"}, "approved and done"),
    ("/undo", {"TaskPreviewOutcome"}, "undo, previewed"),
    ("yes", {"TaskReportOutcome"}, "undone"),
    # Always the demo folder's path: "my Downloads folder" would be the real Downloads folder.
    ("organise {demo}\\Downloads", {"TaskQuestionOutcome", "Message"}, "Syami asks how"),
    ("by type", {"TaskPreviewOutcome"}, "sort by type, previewed"),
    ("yes", {"TaskReportOutcome"}, "sorted"),
    ("/undo", {"TaskPreviewOutcome"}, "undo the sort, previewed"),
    ("yes", {"TaskReportOutcome"}, "sort undone"),
    ("find duplicates in {demo}", {"DuplicatesOutcome", "SearchOutcome", "TaskPreviewOutcome"}, "exact duplicates"),
    ("create folder {demo}\\Documents\\College\\Physics", {"TaskPreviewOutcome"}, "a new folder, previewed"),
    ("yes", {"TaskReportOutcome"}, "folder created"),
    ("pdfs about raft consensus", {"SearchOutcome"}, "results to rename"),
    ("number 1-4 as Raft-lecture", {"TaskPreviewOutcome"}, "batch rename with a before/after preview"),
    ("no", {"Message"}, "cancelled (nothing changes)"),
    ("clean up {demo}\\Downloads", {"CleanupOutcome", "TaskPreviewOutcome", "TaskQuestionOutcome", "Message"},
     "guided clean-up: large, old and duplicate files"),
    ("/history", {"HistoryOutcome"}, "what was done, with undo"),
]


def check(base: Path) -> int:
    base = base.resolve()
    work = base / "demo_check"
    if work.exists():
        if not (work / MARKER).exists():
            raise SystemExit(f"{work} exists and is not from tools/demo.py")
        shutil.rmtree(work)
    work.mkdir(parents=True)
    (work / MARKER).write_text("made by tools/demo.py check", encoding="utf-8")
    demo = make(work / "Syami Demo")
    installation = None
    try:
        from syami.application.llm.runtime import store_installation
        installation = store_installation()  # the real store, read only
    except Exception:
        installation = None
    os.environ["SYAMI_HOME"] = str(work / "home")
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.interface.console import make_console
    from syami.interface.render import render
    from syami.interface.repl import execute

    configure_logging()
    llm = None
    if installation is not None:
        from syami.application.llm.runtime import LLMRuntime
        llm = LLMRuntime(resolve=lambda: installation, settings_file=work / "home" / "settings.json")
    session = SessionCoordinator(llm=llm) if llm is not None else SessionCoordinator()
    session.start()
    session.create_workspace("Demo", [str(demo)])
    lane = session.lane
    assert lane is not None
    started = time.time()
    while time.time() - started < 900 and not (session.pending_work() == 0 and lane.snapshot().state.value == "idle"):
        time.sleep(1)
    print(f"demo folder indexed in {time.time() - started:.0f} s; language model: "
          f"{'installed' if installation else 'not installed'}")
    transcript = io.StringIO()
    console = make_console(file=transcript, width=130, color_system=None)
    failures = 0
    previous: Any = None
    inside = os.path.normcase(str(demo)) + os.sep
    for line, expected, shows in SCRIPT:
        text = line.format(demo=demo)
        if text == "yes" and type(previous).__name__ == "TaskPreviewOutcome":
            # Guard: approve only a plan whose every path lies inside the demo folder; otherwise refuse it.
            paths = [p for op in previous.preview.plan.operations for p in (op.source, op.destination) if p]
            outside = [p for p in paths if not os.path.normcase(p).startswith(inside)]
            if outside:
                text = "no"
                print(f"GUARD: the preview touches {len(outside)} path(s) outside the demo folder; answered no")
        transcript.write(f"\n› {text}\n")
        request = session.route(text)
        t0 = time.time()
        outcome: Any = execute(console, session, request) if request is not None else None
        if outcome is not None:
            render(console, outcome)
        kind = type(outcome).__name__
        previous = outcome
        ok = kind in expected and not (line == "yes" and text == "no")
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {time.time() - t0:5.1f} s  {text[:60]:60}  {kind:22} {shows}")
    session.shutdown(timeout=60)
    (work / "transcript.txt").write_text(transcript.getvalue(), encoding="utf-8")
    print(f"transcript: {work / 'transcript.txt'}")
    print("PASS" if not failures else f"{failures} step(s) did not behave as the script expects")
    return 0 if not failures else 1


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("make", "check"):
        print(__doc__)
        return 2
    if argv[0] == "make":
        print(f"demo folder: {make(Path(argv[1]))}")
        return 0
    return check(Path(argv[1]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
