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


# --- safety boundaries (D-128) ------------------------------------------------------------------------------
# The rehearsal types lines into a real session. Three boundaries keep it inside its disposable folders (and a
# fourth, script_problems, rejects script lines that name a real folder before anything starts):
# 1. the environment: the session's data folder is the scratch one and its only workspace is the demo folder
#    (verify_disposable, before any line);
# 2. every approval: a line Syami would take as a yes (whatever the words: yes, ok, do it ...) is checked against
#    what is pending; only a file task whose every path lies inside the demo folder, and which uses no Recycle Bin,
#    is approved. Anything else is answered no (run_line);
# 3. the process itself: check() replaces the real Recycle Bin calls with a failure.

# Words that name the user's real folders wherever the workspace is ("my Downloads"): never in a script line.
KNOWN_FOLDER_WORDS = ("downloads", "documents", "desktop", "pictures", "music", "videos", "onedrive", "home")


class UnsafeEnvironment(RuntimeError):
    """The rehearsal's session is not confined to its disposable folders: nothing is typed."""


def _real(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def outside_demo(path: str, demo: Path) -> bool:
    """True unless `path`, fully resolved (.., case, junctions and links), is the demo folder or inside it."""
    root, target = _real(str(demo)), _real(path)
    try:
        return os.path.commonpath([root, target]) != root
    except ValueError:  # another drive
        return True


def refusal_reason(plan: Any, demo: Path) -> str | None:
    """Why the rehearsal must not approve this task plan, or None when it may."""
    for op in plan.operations:
        kind = getattr(op.kind, "value", op.kind)
        if kind in ("recycle", "restore"):
            return f"a {kind} step would use the real Recycle Bin"
        if getattr(op, "cross_volume", False):
            return "a move to another drive recycles its original through the real Recycle Bin"
        for path in (op.source, op.destination, getattr(op, "bin_item", None)):
            if path and outside_demo(path, demo):
                return f"a {kind} step touches a path outside the demo folder"
    return None


def script_problems(script: list[tuple[str, set[str], str]]) -> list[str]:
    """Script lines that could reach the user's real folders. In a task line, every folder must be a path inside
    the demo folder (`{demo}\\...`): a known-folder word anywhere else ("my Downloads", "to Pictures") is refused,
    and so is a task line that names no folder through `{demo}` and picks no result by number."""
    import re

    task_words = ("move", "copy", "rename", "delete", "sort", "organise", "organize", "clean up", "create folder",
                  "number", "put", "group", "add prefix", "add suffix", "replace")
    known = re.compile(r"\b(?:" + "|".join(KNOWN_FOLDER_WORDS) + r")\b")
    problems = []
    for line, _, _ in script:
        text = line.lower()
        if not any(text.startswith(word) or f" {word} " in f" {text} " for word in task_words):
            continue
        rest = re.sub(r"\{demo\}\S*", " ", text)  # the demo folder's own paths may name anything
        if known.search(rest):
            problems.append(f"known-folder word outside the demo folder in a task line: {line!r}")
        elif "{demo}" not in text and not re.search(r"\d", text):
            problems.append(f"task line without the demo folder's path or a result number: {line!r}")
    return problems


def verify_disposable(session: Any, home: Path, demo: Path) -> None:
    """Raise UnsafeEnvironment unless the session's data folder is `home` and its one workspace is `demo`."""
    configured = os.environ.get("SYAMI_HOME")
    if not configured or _real(configured) != _real(str(home)):
        raise UnsafeEnvironment("SYAMI_HOME is not the rehearsal's scratch data folder")
    db = getattr(session, "db_path", None)
    if db is None:  # a session built with defaults uses the path SYAMI_HOME gives now
        from syami.infrastructure.runtime.paths import default_sqlite_path
        db = default_sqlite_path()
    if outside_demo(str(db), home):
        raise UnsafeEnvironment(f"the session's database is not inside {home}")
    summaries = session.workspace_summaries()
    if len(summaries) != 1:
        raise UnsafeEnvironment(f"expected exactly one workspace (the demo), found {len(summaries)}")
    roots = [root.path for root in summaries[0].workspace.roots]
    if len(roots) != 1 or _real(roots[0]) != _real(str(demo)):
        raise UnsafeEnvironment("the workspace does not cover exactly the demo folder")


def run_line(session: Any, text: str, demo: Path) -> tuple[Any, str | None]:
    """Route one line; if it would approve something, approve only a safe file task in the demo folder.
    Returns (the request to run: the line's own, or a "no" in its place; the guard's refusal or None)."""
    from syami.domain.request import RequestKind

    request = session.route(text)
    refusal = None
    if request is not None and request.kind is RequestKind.APPROVE:
        pending = session.pending_confirmation()
        if pending != "task":
            refusal = f"a yes would approve {pending!r}, which the rehearsal never approves"
        else:
            with session._lock:  # the preview a yes approves (the session re-plans and compares before running)
                confirm = session._confirm
            plan = confirm[1].preview.plan if confirm and confirm[0] == "task" else None
            refusal = "no pending task plan to check" if plan is None else refusal_reason(plan, demo)
        if refusal:
            request = session.route("no")
    return request, refusal


def check(base: Path) -> int:
    problems = script_problems(SCRIPT)
    if problems:
        raise SystemExit("Unsafe demo script:\n  " + "\n  ".join(problems))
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
    home = work / "home"
    os.environ["SYAMI_HOME"] = str(home)
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.interface.console import make_console
    from syami.interface.render import render
    from syami.interface.repl import execute

    configure_logging()
    # Third boundary: this process can never reach the host's Recycle Bin, whatever the guard decides.
    from syami.infrastructure.filesystem import recycle_bin

    def never(*_args, **_kwargs):
        raise RuntimeError("the demo rehearsal never uses the real Recycle Bin")
    recycle_bin.WindowsRecycleBin.recycle = never  # type: ignore[method-assign]
    recycle_bin.WindowsRecycleBin.restore = never  # type: ignore[method-assign]
    llm = None
    if installation is not None:
        from syami.application.llm.runtime import LLMRuntime
        llm = LLMRuntime(resolve=lambda: installation, settings_file=home / "settings.json")
    session = SessionCoordinator(llm=llm) if llm is not None else SessionCoordinator()
    session.start()
    try:
        if session.workspace_summaries():
            raise UnsafeEnvironment("the scratch data folder already holds a workspace")
        session.create_workspace("Demo", [str(demo)])
        verify_disposable(session, home, demo)
    except UnsafeEnvironment as error:
        session.shutdown(timeout=60)
        raise SystemExit(f"Refusing to rehearse: {error}")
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
    for line, expected, shows in SCRIPT:
        text = line.format(demo=demo)
        transcript.write(f"\n› {text}\n")
        request, refusal = run_line(session, text, demo)
        if refusal:
            print(f"GUARD: {refusal}; answered no")
            transcript.write(f"[guard: {refusal}; answered no]\n")
        t0 = time.time()
        outcome: Any = execute(console, session, request) if request is not None else None
        if outcome is not None:
            render(console, outcome)
        kind = type(outcome).__name__
        ok = kind in expected and not refusal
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
