"""D-131: latency and resources of one code version, on the ablation workspace (disposable copy, nothing approved).

    .venv\\Scripts\\python eval\\d131\\bench.py <label>        run it alone: other load changes the numbers

Measures start-up, embedding model load, indexing, each kind of request (first and warm, p50/p95 of N runs), the
language model's cold start and warm requests, how many model requests each line makes, memory and model disk use.
"Cold" is a new process with the model not loaded; the operating system's file cache is whatever it is, and is
stated by running the script twice if needed.
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(HERE), str(HERE.parent / "indexing")]
N = 20
N_MODEL = 10
LINES = {  # name -> (line, setup line or None)
    "keyword/meaning search": ("raft consensus leader election", None),
    "paraphrase search": ("blocking ads for every device", None),
    "file-type search": ("pdf files", None),
    "exact filename": ("02_BUILD_PLAN.md", None),
    "complete list": ("/list pdf files", None),
    "folders": ("list folders", None),
    "acknowledgement": ("good work", None),
    "what matches": ("what matches?", "raft consensus"),
    "passage question": ("what does 1 say about heartbeats?", "raft consensus"),
    "rename preview": ("rename 1 to Offer", "internship offer letter"),
    "move shown files": ("move them to temp", "/list md files"),
    "workspace-wide move": ("move all md files in the workspace to temp", None),
    "empty files task": ("remove all empty files", None),
    "free-form question": ("which file talks about blood banks?", None),
    "free-form task": ("could you put the first two into the temp folder", "raft consensus"),
}


def pct(values: list[float], q: float) -> int:
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))])


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    label = sys.argv[1]
    import fixture  # pyrefly: ignore[missing-import]
    import winmetrics  # pyrefly: ignore[missing-import]
    from run_ablation import CountingLLM, classify, server_pid  # pyrefly: ignore[missing-import]

    out: dict = {"label": label, "at": datetime.now().isoformat(timespec="seconds"), "machine": winmetrics.machine_info()}
    started = time.perf_counter()
    from syami.application.llm.runtime import LLMRuntime, store_installation
    from syami.application.session.coordinator import SessionCoordinator
    import syami

    out["code"] = syami.__file__
    installation = store_installation()  # the real store, read only
    if installation is not None:
        model = Path(installation.model)
        runtime_dir = Path(installation.cpu_executable[0]).parent if installation.cpu_executable else None
        out["model_disk_mb"] = round(model.stat().st_size / 2**20)
        out["runtime_disk_mb"] = round(sum(f.stat().st_size for f in runtime_dir.rglob("*") if f.is_file()) / 2**20) \
            if runtime_dir else None
    work = REPO / "eval" / "local" / "d131" / f"bench_{label}"
    root = fixture.build(work)
    home = work / "home"
    if home.exists():
        shutil.rmtree(home)
    os.environ["SYAMI_HOME"] = str(home)
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

    out["import_s"] = round(time.perf_counter() - started, 2)
    started = time.perf_counter()
    embedder = SentenceTransformerEmbedder()
    embedder.embed_query("warm up")
    out["embedder_load_s"] = round(time.perf_counter() - started, 2)
    llm = LLMRuntime(resolve=lambda: installation, settings_file=home / "settings.json")
    counter = CountingLLM(llm)
    started = time.perf_counter()
    session = SessionCoordinator(home / "syami.db", embedder=embedder, vision=None, interval_seconds=3600, llm=llm)
    session.start()
    out["session_start_s"] = round(time.perf_counter() - started, 2)
    started = time.perf_counter()
    session.create_workspace("Bench", [str(root)])
    while session.pending_work() != 0:
        time.sleep(0.1)
    out["index_s"], out["files"] = round(time.perf_counter() - started, 1), sum(1 for p in root.rglob("*") if p.is_file())
    time.sleep(3)

    def say(line: str):
        request = session.route(line)
        assert request is not None
        return session.handle(request)

    def memory(pid):
        s = winmetrics.sample_process(pid) if pid else None
        return {"working_set_mb": round(s.working_set / 2**20), "private_mb": round(s.private_bytes / 2**20),
                "cpu_s": round(s.cpu_seconds, 1)} if s else None

    out["memory_before_model"] = memory(os.getpid())
    rows = {}
    for mode in ("off", "on"):
        session._llm_usable = (lambda: False) if mode == "off" else (lambda: True)  # the same session, gate only
        if mode == "on":
            started = time.perf_counter()
            say("which file talks about blood banks?")
            out["first_model_request_s"] = round(time.perf_counter() - started, 1)
            out["model_load_s"] = round(llm._load_seconds or 0, 1)
        for name, (line, setup) in LINES.items():
            times, calls, kind = [], 0, ""
            runs = N
            number = 0
            while number < runs:
                if setup:
                    say(setup)
                before = len(counter.calls)
                started = time.perf_counter()
                outcome = say(line)
                times.append((time.perf_counter() - started) * 1000)
                if len(counter.calls) > before:
                    calls += 1
                    runs = N_MODEL
                kind = classify(outcome)
                number += 1
            rows.setdefault(name, {})[mode] = {"first_ms": round(times[0]), "p50_ms": pct(times, .5),
                                               "p95_ms": pct(times, .95), "runs": len(times), "model_calls": calls,
                                               "outcome": kind}
            print(f"{mode:3} {name:24} {json.dumps(rows[name][mode])}", flush=True)
    out["requests"] = rows
    out["memory_after"] = memory(os.getpid())
    out["model_memory"] = memory(server_pid())
    warm = counter.calls[1:]
    out["model_request_ms"] = {"n": len(warm), "p50": pct(warm, .5), "p95": pct(warm, .95)} if warm else None
    session.shutdown(timeout=60)
    path = REPO / "eval" / "local" / "d131" / "reports" / f"bench_{label}_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "requests"}, indent=1, default=str))
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
