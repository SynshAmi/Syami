"""M9 no-network and log-privacy check of the whole workflow (D-125).

Usage (repository root):
    .venv\\Scripts\\python eval\\run_offline_privacy_check.py --base <disposable folder> [--no-llm] [--keep]

A disposable folder (outside %TEMP% and %LOCALAPPDATA%) gets planted files whose folder names, file names, contents
and image text are distinctive words, plus 30 synthetic corpus documents. The real product path then runs in a
scratch SYAMI_HOME with Syami's own logging (configure_logging, as `syami lockin` does): workspace creation,
indexing (extraction in its child process, OCR, the visual model), searches by name, content, image text and
meaning, `/status`, a plain-language move answered yes, `/undo` answered yes, `/history`, and a general question.
With the language model (installed in Syami's real store, read only) the move and the question go through it.

No network: every Python process of the run (the session and its extraction children) has an audit hook (a
`sitecustomize` on PYTHONPATH) that records and **refuses** any socket connection, datagram or name lookup that is
not loopback. HF_HUB_OFFLINE is deliberately not set: the product's own defaults are tested. The language-model
server is native code: its TCP connections are read from `netstat -ano` while it runs.

Log privacy (D-023): afterwards every file under the scratch data folder's `logs` is searched, case-insensitively,
for the planted words, the queries and the fixture's path. Writes eval/local/reports/offline_privacy_<time>.json.
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CORPUS = HERE / "data" / "generated" / "corpus"
MARKER = ".syami_offline_check"

# Distinctive words: each must never appear in a log.
FOLDER = "Quokka Zephyr Ledger"
NOTE = "marmalade_vortex_notes.txt"
CONTENT = "Cobalt pangolin umbrella treaty, clause 4471-8823, signed beside the saffron lighthouse."
IMAGE = "heron_topaz_scan.png"
IMAGE_TEXT = "TOPAZ HERON LANTERN"
LINES = ["/status", "cobalt pangolin umbrella", "find the marmalade vortex notes", "topaz heron lantern",
         "a picture with large printed words", "marmalade_vortex_notes.txt", "could you put number 1 into {archive}",
         "yes",
         "/undo", "yes", "/history", "what is the capital of France?"]
PLANTED = ["quokka", "zephyr", "marmalade", "vortex", "cobalt", "pangolin", "umbrella", "4471", "saffron",
           "lighthouse", "topaz", "heron", "lantern", "capital of france", "printed words"]

GUARD = '''
import json, os, sys
_LOG = os.environ.get("SYAMI_NET_GUARD_LOG")
_LOCAL = ("127.0.0.1", "::1", "localhost", "0.0.0.0", "")
def _host(value):
    if isinstance(value, tuple) and value:
        return str(value[0])
    return "" if value is None else str(value)
def _hook(event, args):
    if event not in ("socket.connect", "socket.sendto", "socket.getaddrinfo", "socket.gethostbyname"):
        return
    target = args[1] if event in ("socket.connect", "socket.sendto") and len(args) > 1 else (args[0] if args else None)
    host = _host(target)
    if isinstance(target, (str, bytes)) and event in ("socket.connect", "socket.sendto"):
        host = "local-socket"  # AF_UNIX paths
    allowed = host in _LOCAL or host.startswith("127.") or host == "local-socket"
    if _LOG:
        with open(_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"pid": os.getpid(), "event": event, "host": host, "allowed": allowed}) + "\\n")
    if not allowed:
        raise OSError("network refused by the offline check: " + host)
sys.addaudithook(_hook)
'''


def child(base: Path, use_llm: bool) -> dict:
    fixture, home = base / "fixture", base / "home"
    installation = None
    if use_llm:
        os.environ.pop("SYAMI_HOME", None)  # the real store, read only, to find the installed model
        from syami.application.llm.runtime import store_installation
        installation = store_installation()
    os.environ["SYAMI_HOME"] = str(home)
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.interface.console import make_console
    from syami.interface.render import render
    from syami.interface.repl import execute

    log_file = configure_logging()
    from syami.domain.request import RequestKind
    from syami.infrastructure.filesystem import recycle_bin

    def never(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("the offline check never uses the real Recycle Bin")
    recycle_bin.WindowsRecycleBin.recycle = never  # type: ignore[method-assign]
    recycle_bin.WindowsRecycleBin.restore = never  # type: ignore[method-assign]
    root = os.path.normcase(os.path.realpath(fixture))

    def safe() -> bool:
        """A yes may approve only a file task whose every path is inside the fixture (D-128)."""
        if coordinator.pending_confirmation() != "task":
            return False
        with coordinator._lock:
            plan = coordinator._confirm[1].preview.plan  # type: ignore[index]
        for op in plan.operations:
            if getattr(op.kind, "value", op.kind) in ("recycle", "restore") or op.cross_volume:
                return False
            for path in (op.source, op.destination):
                if path and os.path.commonpath([root, os.path.normcase(os.path.realpath(path))]) != root:
                    return False
        return True
    llm = None
    if installation is not None:
        from syami.application.llm.runtime import LLMRuntime
        llm = LLMRuntime(resolve=lambda: installation, settings_file=home / "settings.json")
    coordinator = SessionCoordinator(llm=llm) if llm is not None else SessionCoordinator()
    coordinator.start()
    coordinator.create_workspace("Offline check", [str(fixture)])
    lane = coordinator.lane
    assert lane is not None
    started, idle_since = time.time(), None
    while time.time() - started < 900:  # indexing, then the image encoding that follows the cycle
        busy = coordinator.pending_work() != 0 or lane.snapshot().state.value != "idle"
        idle_since = None if busy else (idle_since or time.time())
        if idle_since and time.time() - idle_since > 60:
            break
        time.sleep(1)
    indexed_s = time.time() - started
    buffer = io.StringIO()
    console = make_console(file=buffer, width=130, color_system=None)
    turns, llm_connections = [], []
    for line in LINES:
        # a full path (a relative folder name is asked, O-025); "number 1" is the exact-name search's first result
        line = line.format(archive=fixture / "Archive")
        request = coordinator.route(line)
        if request is not None and request.kind is RequestKind.APPROVE and not safe():
            request = coordinator.route("no")
            turns.append({"kind": "guard refused an approval", "seconds": 0.0})
        t0 = time.time()
        outcome = execute(console, coordinator, request) if request is not None else None
        if outcome is not None:
            render(console, outcome)
        turns.append({"kind": type(outcome).__name__, "seconds": round(time.time() - t0, 2)})
        llm_connections += netstat_for(llama_pids())
    transcript = buffer.getvalue()
    moved_back = (fixture / NOTE).exists() and not (fixture / "Archive" / NOTE).exists()
    coordinator.shutdown(timeout=60)
    return {"indexed_s": round(indexed_s, 1), "turns": turns, "log_file": str(log_file), "moved_back": moved_back,
            "llm_installed": installation is not None, "llm_connections": llm_connections,
            "found": {"content": NOTE in transcript, "image_text": IMAGE in transcript},
            "transcript": transcript}


def llama_pids() -> list[int]:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return [int(m) for m in re.findall(r'"llama-server\.exe","(\d+)"', out)]


def netstat_for(pids: list[int]) -> list[dict]:
    if not pids:
        return []
    rows = []
    for line in subprocess.run(["netstat", "-ano"], capture_output=True, text=True).stdout.splitlines():
        parts = line.split()
        if len(parts) >= 4 and parts[0] in ("TCP", "UDP") and parts[-1].isdigit() and int(parts[-1]) in pids:
            rows.append({"proto": parts[0], "local": parts[1], "remote": parts[2] if parts[0] == "TCP" else "*:*"})
    return rows


def make_fixture(fixture: Path) -> None:
    folder = fixture / FOLDER
    folder.mkdir(parents=True)
    (fixture / "Archive").mkdir()
    (fixture / NOTE).write_text(CONTENT + "\n" + CONTENT.lower() + "\n", encoding="utf-8")
    (folder / "pangolin_cobalt_register.md").write_text(f"# Register\n\n{CONTENT}\n", encoding="utf-8")
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (1400, 420), "white")
    try:
        font = ImageFont.truetype("arial.ttf", 120)
    except OSError:
        font = ImageFont.load_default()
    ImageDraw.Draw(image).text((60, 140), IMAGE_TEXT, fill="black", font=font)
    image.save(folder / IMAGE)
    documents = sorted(p for p in CORPUS.rglob("*") if p.is_file() and p.suffix.lower() in (".pdf", ".docx", ".pptx"))
    for number, source in enumerate(documents[:30]):
        shutil.copyfile(source, fixture / f"doc{number:02d}{source.suffix.lower()}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True)
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--child", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        result = child(Path(args.child), not args.no_llm)
        (Path(args.child) / "child.json").write_text(json.dumps(result), encoding="utf-8")
        return 0

    base = Path(args.base).resolve() / f"offline_{secrets.token_hex(4)}"
    for forbidden in (os.environ.get("TEMP", ""), os.environ.get("LOCALAPPDATA", "")):
        if forbidden and str(base).lower().startswith(forbidden.lower()):
            print("Choose a base outside %TEMP% and %LOCALAPPDATA% (mandatory scan exclusions).")
            return 2
    base.mkdir(parents=True)
    (base / MARKER).write_text("disposable", encoding="utf-8")
    try:
        make_fixture(base / "fixture")
        guard_dir = base / "net_guard"
        guard_dir.mkdir()
        (guard_dir / "sitecustomize.py").write_text(GUARD, encoding="utf-8")
        attempts = base / "net_attempts.jsonl"
        env = {k: v for k, v in os.environ.items() if k not in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "SYAMI_HOME")}
        env.update({"PYTHONPATH": os.pathsep.join([str(guard_dir), str(ROOT / "src")]),
                    "SYAMI_NET_GUARD_LOG": str(attempts)})
        command = [sys.executable, str(Path(__file__).resolve()), "--base", args.base, "--child", str(base)]
        if args.no_llm:
            command.append("--no-llm")
        code = subprocess.run(command, env=env).returncode
        result: dict[str, Any] = (json.loads((base / "child.json").read_text(encoding="utf-8")) if code == 0
                                  else {"exit": code})
        events = [json.loads(line) for line in attempts.read_text(encoding="utf-8").splitlines()] if attempts.exists() else []
        refused = [e for e in events if not e["allowed"]]
        processes = sorted({e["pid"] for e in events})
        logs_dir = base / "home" / "logs"
        needles = PLANTED + [str(base / "fixture").lower(), "offline_"]
        hits: dict[str, int] = {}
        log_bytes = 0
        for path in logs_dir.rglob("*") if logs_dir.exists() else []:
            if path.is_file():
                text = path.read_text(encoding="utf-8", errors="replace").lower()
                log_bytes += len(text)
                for needle in needles:
                    if needle.lower() in text:
                        hits[needle] = hits.get(needle, 0) + text.count(needle.lower())
        remote = [c for c in result.get("llm_connections", [])
                  if not re.match(r"(127\.0\.0\.1|\[::1\]|0\.0\.0\.0|\*):", c["remote"])]
        report: dict[str, Any] = {
            "child_exit": code, "indexed_s": result.get("indexed_s"), "turns": result.get("turns"),
            "llm_installed": result.get("llm_installed"), "found": result.get("found"),
            "undo_restored_the_file": result.get("moved_back"),
            "network": {"python_events": len(events), "python_processes_seen": len(processes),
                        "refused_non_loopback": refused,
                        "llm_server_connections_sampled": len(result.get("llm_connections", [])),
                        "llm_server_non_loopback": remote},
            "logs": {"files": sorted(str(p.relative_to(logs_dir)) for p in logs_dir.rglob("*") if p.is_file())
                     if logs_dir.exists() else [], "characters": log_bytes, "planted_words_found": hits},
        }
        out_dir = HERE / "local" / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"offline_privacy_{time.strftime('%Y%m%d_%H%M%S')}.json"
        out.write_text(json.dumps({**report, "transcript": result.get("transcript")}, indent=1), encoding="utf-8")
        print(json.dumps(report, indent=1))
        print(f"Report: {out}")
        ok = code == 0 and not refused and not remote and not hits
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        if not args.keep and (base / MARKER).exists():
            shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
