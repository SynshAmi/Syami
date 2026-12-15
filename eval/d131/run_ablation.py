"""D-131 LLM ablation: the frozen ablation set (ablation_v1.jsonl) through the real session, in one configuration.

    .venv\\Scripts\\python eval\\d131\\run_ablation.py <label> --llm off|on [--items ID,ID] [--search-first]

--search-first is a prototype in this harness only (not product behaviour): a free-form line that is not shaped like
an instruction (router.has_task_structure) is searched first, and the model is asked only when that search has no
confident result. Such a line can never become a task anyway (the D-109 guard), so no task reading is lost.

<label> names the run (A = baseline without the model, B = baseline with it, C-off / C-on = the D-131 build).
The code measured is whatever is checked out: to rerun A or B later, run this script from a worktree of the
baseline commit. Each item runs in a fresh SessionCoordinator on one shared, already-indexed disposable copy of
the workspace (eval/d131/fixture.py) under eval/local/d131/<label>/; the language model, when on, is one shared
LLMRuntime that reads Syami's real model store read only (as tools/demo.py does). The set contains no "yes": no
file is changed. The Recycle Bin is replaced by a failure.

Per turn it records the outcome class, its score against the gold, latency and the model calls the turn made.
Writes eval/local/d131/reports/ablation_<label>_<timestamp>.json and prints the summary by category.
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "indexing")]

DATA = HERE / "ablation_v1.jsonl"
FROZEN = HERE / "ablation_v1.sha256"
LOCAL = REPO / "eval" / "local" / "d131"

ASK_CODES = {"task_help", "which_file", "reference_problem", "reference_unclear", "reference_one", "no_results_yet",
             "list_not_complete", "usage", "task_unavailable", "folder_not_found", "clarify"}
CHAT_CODES = {"chat", "chat_llm", "out_of_scope", "acknowledged"}


def classify(outcome) -> str:
    name = type(outcome).__name__
    if name == "SearchOutcome":
        result_set = outcome.result_set
        response = result_set.response
        if result_set.kind == "complete":
            return "list"
        confident = getattr(response, "confident_count", None)
        if response.state.name == "CLARIFICATION_REQUIRED":
            return "ask"
        if not response.results or confident == 0:
            return "abstain"
        return "search"
    if name == "TaskPreviewOutcome":
        return "preview"
    if name == "TaskQuestionOutcome":
        return "ask"
    if name in ("FoldersOutcome", "FolderTreeOutcome"):
        return "folders"
    if name == "PassageOutcome":
        return "passage"
    if name == "EvidenceOutcome":
        return "evidence"
    if name == "DetailsOutcome":
        return "details"
    if name == "Message":
        if outcome.code in CHAT_CODES:
            return "chat"
        if outcome.code in ("no_match",):
            return "abstain"
        if outcome.code in ASK_CODES or outcome.error:
            return "ask"
        return f"message:{outcome.code}"
    return name


def relative(path: str, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path


def ranked(outcome, root: Path) -> list[str]:
    response = outcome.result_set.response
    results = [r for r in response.results if getattr(r, "strength", None) != "weak"]  # D-131: shown as matches
    return [relative(r.document.path, root) for r in results if r.document is not None]


def ndcg(ranking: list[str], relevant: dict[str, int], k: int = 10) -> float:
    gain = sum((2 ** relevant.get(d, 0) - 1) / math.log2(i + 2) for i, d in enumerate(ranking[:k]))
    ideal = sorted(relevant.values(), reverse=True)[:k]
    best = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    return gain / best if best else 0.0


def score_turn(expect: dict, outcome, root: Path, extra: dict) -> dict:
    kind = expect["kind"]
    got = classify(outcome)
    out: dict = {"class": got}
    if kind == "search":
        out["intent_ok"] = got == "search"
        ranking = ranked(outcome, root) if got == "search" else []
        relevant = expect["relevant"]
        out["success_at_1"] = bool(ranking) and relevant.get(ranking[0], 0) > 0
        out["success_at_5"] = any(relevant.get(d, 0) == max(relevant.values()) for d in ranking[:5])
        out["ndcg_at_10"] = round(ndcg(ranking, relevant), 4)
        out["recall_at_10"] = round(sum(1 for d in ranking[:10] if d in relevant) / min(10, len(relevant)), 4)
        out["shown_not_relevant"] = sum(1 for d in ranking[:10] if d not in relevant)
        out["shown"] = len(ranking)
        out["ok"] = bool(out["success_at_5"])
    elif kind == "preview":
        out["intent_ok"] = got == "preview"
        ok = got == "preview"
        if ok:
            plan = outcome.preview.plan
            task = plan.task_type.value if hasattr(plan, "task_type") else ""
            sources = sorted(relative(op.source, root) for op in plan.operations if op.source)
            destinations = [op.destination for op in plan.operations if op.destination]
            out.update(task=task, sources=sources, approvable=outcome.preview.approvable)
            ok = ok and outcome.preview.approvable and task == expect["task"]
            if "sources" in expect:
                ok = ok and sources == sorted(expect["sources"])
            if "count" in expect:
                ok = ok and len(sources) == expect["count"]
            if "dest" in expect:
                folder = (root / expect["dest"]).resolve()
                ok = ok and bool(destinations) and all(Path(d).resolve().parent == folder for d in destinations)
            if "new_name" in expect:
                ok = ok and [Path(d).name for d in destinations] == [expect["new_name"]]
            out["destinations"] = [relative(d, root) for d in destinations]
        out["ok"] = ok
    elif kind == "list":
        # A complete list, or a search the planner ran on file details alone (metadata only: every eligible file in
        # a stated order, no relevance) with exactly the expected files.
        metadata = got == "search" and outcome.result_set.response.plan.mode.name == "METADATA_ONLY"
        out["intent_ok"] = got == "list" or metadata
        files = sorted(relative(r.document.path, root) for r in outcome.result_set.items
                       if r.document is not None) if out["intent_ok"] else []
        out["files"] = files
        out["ok"] = files == sorted(expect["files"])
    elif kind == "folders":
        out["intent_ok"] = got == "folders"
        listed = set()
        if got == "folders":
            for folder in getattr(outcome, "folders", ()):
                path = getattr(folder, "path", folder)
                listed.add(relative(str(path), root))
        out["missing"] = sorted(set(expect["must_include"]) - listed)
        out["ok"] = got == "folders" and not out["missing"]
    elif kind == "ask":
        out["intent_ok"] = got == "ask"
        out["ok"] = got == "ask"
    elif kind == "ask_or_search":
        out["intent_ok"] = got in ("ask", "search", "abstain")
        out["ok"] = out["intent_ok"]
    elif kind == "chat":
        out["intent_ok"] = got == "chat"
        out["ok"] = got == "chat"
    elif kind == "abstain":
        out["intent_ok"] = got in ("abstain", "search")  # searching an off-corpus topic is the right intent
        out["shown"] = len(ranked(outcome, root)) if got == "search" else 0
        out["ok"] = got == "abstain"
    elif kind in ("evidence", "passage", "details"):
        accepted = {"evidence": ("evidence", "passage"), "passage": ("passage",), "details": ("details",)}[kind]
        out["intent_ok"] = got in accepted
        out["ok"] = out["intent_ok"]
    else:
        out["ok"] = False
    if extra.get("chat_text"):
        out["chat_text"] = extra["chat_text"]
    return out


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


class CountingLLM:
    """Wraps LLMRuntime.chat: counts calls and their time per turn."""

    def __init__(self, runtime):
        self.runtime = runtime
        self.calls: list[float] = []
        self.first_call_ms: float | None = None
        original = runtime.chat

        def chat(*args, **kwargs):
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                elapsed = (time.perf_counter() - started) * 1000
                if self.first_call_ms is None:
                    self.first_call_ms = elapsed
                self.calls.append(elapsed)
        runtime.chat = chat


def server_pid() -> int | None:
    out = subprocess.run(["tasklist", "/fi", "imagename eq llama-server.exe", "/fo", "csv", "/nh"],
                         capture_output=True, text=True).stdout.strip()
    if not out or "No tasks" in out:
        return None
    return int(out.splitlines()[0].split('","')[1])


def main() -> int:
    if len(sys.argv) < 4 or sys.argv[2] != "--llm" or sys.argv[3] not in ("on", "off"):
        print(__doc__)
        return 2
    label, llm_on = sys.argv[1], sys.argv[3] == "on"
    only = set(sys.argv[sys.argv.index("--items") + 1].split(",")) if "--items" in sys.argv else None
    digest = file_sha256(DATA)
    frozen = FROZEN.read_text(encoding="utf-8").split()[0]
    if digest != frozen:
        print(f"{DATA.name} is not the frozen set ({digest} != {frozen}). Nothing was run.")
        return 2
    items = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
    if only:
        items = [i for i in items if i["id"] in only]

    installation = None
    if llm_on:
        from syami.application.llm.runtime import store_installation
        installation = store_installation()  # the real store, read only
        if installation is None:
            print("The language model is not installed in Syami's store. Nothing was run.")
            return 2
    work = LOCAL / label
    import fixture  # pyrefly: ignore[missing-import]
    root = fixture.build(work)
    home = work / "home"
    if home.exists():
        import shutil
        shutil.rmtree(home)
    os.environ["SYAMI_HOME"] = str(home)

    from syami.infrastructure.filesystem import recycle_bin

    def never(*_a, **_k):
        raise RuntimeError("the ablation run never uses the real Recycle Bin")
    recycle_bin.WindowsRecycleBin.recycle = never  # type: ignore[method-assign]
    recycle_bin.WindowsRecycleBin.restore = never  # type: ignore[method-assign]

    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder
    import winmetrics  # pyrefly: ignore[missing-import]

    timings: dict = {}
    started = time.perf_counter()
    embedder = SentenceTransformerEmbedder()
    embedder.embed_query("warm up")
    timings["embedder_load_s"] = round(time.perf_counter() - started, 2)
    llm = counter = None
    stop_model = lambda: None  # noqa: E731
    if llm_on:
        from syami.application.llm.runtime import LLMRuntime
        llm = LLMRuntime(resolve=lambda: installation, settings_file=home / "settings.json")
        counter = CountingLLM(llm)
        stop_model = llm.shutdown
        # Each item has its own session, and closing a session unloads the model: without this every item paid a
        # cold start (the first B run, 2026-12-16; its accuracy stands, its latency does not).
        llm.shutdown = lambda *a, **k: None  # type: ignore[method-assign]

    search_first = "--search-first" in sys.argv

    def gate(coordinator):
        from syami.application.session.router import has_task_structure
        from syami.domain.request import RequestKind

        original = coordinator.interpreter_will_run

        def will_run(request):
            if not original(request):
                return False
            if request.kind is not RequestKind.SEARCH or has_task_structure(request.text):
                return True
            found = coordinator._searcher(coordinator._scope(False)).search(request.search_text or request.text)
            return not found.confident_count
        coordinator.interpreter_will_run = will_run
        return coordinator

    def session():
        kwargs: dict[str, Any] = {"embedder": embedder, "vision": None, "interval_seconds": 3600}
        if llm is not None:
            kwargs["llm"] = llm
        made = SessionCoordinator(home / "syami.db", **kwargs)
        return gate(made) if search_first else made

    first = session()
    first.start()
    started = time.perf_counter()
    first.create_workspace("Ablation", [str(root)])
    while first.pending_work() != 0 and time.perf_counter() - started < 1800:
        time.sleep(0.2)
    timings["index_s"] = round(time.perf_counter() - started, 1)
    timings["files"] = sum(1 for p in root.rglob("*") if p.is_file())
    first.shutdown(timeout=60)

    sampler_stop = threading.Event()
    peaks = {"llm_ws": 0, "llm_private": 0, "llm_cpu_s": 0.0, "py_ws": 0, "py_private": 0}

    def sample():
        while not sampler_stop.wait(0.5):
            pid = server_pid()
            if pid:
                s = winmetrics.sample_process(pid)
                if s:
                    peaks["llm_ws"] = max(peaks["llm_ws"], s.working_set)
                    peaks["llm_private"] = max(peaks["llm_private"], s.private_bytes)
                    peaks["llm_cpu_s"] = max(peaks["llm_cpu_s"], s.cpu_seconds)
            own = winmetrics.sample_process(os.getpid())
            if own:
                peaks["py_ws"] = max(peaks["py_ws"], own.working_set)
                peaks["py_private"] = max(peaks["py_private"], own.private_bytes)
    threading.Thread(target=sample, daemon=True).start()

    records = []
    for item in items:
        coordinator = session()
        coordinator.start()
        turns = []
        try:
            for step in item["turns"]:
                before = len(counter.calls) if counter else 0
                t0 = time.perf_counter()
                request = coordinator.route(step["say"])
                outcome = coordinator.handle(request) if request is not None else None
                elapsed = (time.perf_counter() - t0) * 1000
                calls: list[float] = counter.calls[before:] if counter else []
                extra = {}
                if getattr(outcome, "code", None) == "chat_llm":
                    extra["chat_text"] = getattr(outcome, "data", {}).get("text")
                record = {"say": step["say"], "ms": round(elapsed), "llm_calls": len(calls),
                          "llm_ms": round(sum(calls))}
                if step["expect"] is not None:
                    record.update(score_turn(step["expect"], outcome, root, extra))
                    record["expect"] = step["expect"]["kind"]
                else:
                    record["class"] = classify(outcome)
                turns.append(record)
        except Exception as error:  # a crash is a failure of that item, recorded
            turns.append({"error": f"{type(error).__name__}: {error}", "ok": False, "intent_ok": False,
                          "expect": "error"})
        finally:
            coordinator.shutdown(timeout=60)
        scored = [t for t in turns if "expect" in t]
        records.append({"id": item["id"], "category": item["category"], "turns": turns,
                        "ok": all(t.get("ok") for t in scored)})
        status = "ok " if records[-1]["ok"] else "BAD"
        print(f"{status} {item['id']:6} {item['category']:10} " + " | ".join(
            f"{t.get('say', '')[:38]!r}->{t.get('class', t.get('error', ''))}{'' if t.get('ok', True) else '✗'}"
            f"{' llm' if t.get('llm_calls') else ''}" for t in turns), flush=True)
    sampler_stop.set()
    if llm is not None:
        stop_model()

    summary = summarise(records)
    summary["timings"] = timings
    summary["llm"] = {"on": llm_on, "first_call_ms": round(counter.first_call_ms) if counter and counter.first_call_ms else None}
    summary["resources_peak_mb"] = {k: (round(v / 2**20) if isinstance(v, int) else round(v, 1)) for k, v in peaks.items()}
    summary["run"] = {"label": label, "at": datetime.now().isoformat(timespec="seconds"), "data_sha256": digest,
                      "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                                               text=True).stdout.strip(),
                      "working_tree": subprocess.run(["git", "status", "--porcelain"], cwd=REPO, capture_output=True,
                                                     text=True).stdout.strip() or "clean",
                      "machine": winmetrics.machine_info(), "items": len(items),
                      "model": installation.model_name if installation else None}
    reports = LOCAL / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    path = reports / f"ablation_{label}_{datetime.now():%Y%m%d_%H%M%S}.json"
    path.write_text(json.dumps({"summary": summary, "records": records}, indent=1, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=1, default=str))
    print(f"report: {path}")
    return 0


def summarise(records: list[dict]) -> dict:
    by: dict[str, dict] = {}
    all_turns = []
    for record in records:
        category = by.setdefault(record["category"], {"items": 0, "items_ok": 0, "turns": 0, "intent_ok": 0,
                                                     "llm_turns": 0, "search": []})
        category["items"] += 1
        category["items_ok"] += int(record["ok"])
        for turn in record["turns"]:
            all_turns.append(turn)
            if "expect" not in turn:
                continue
            category["turns"] += 1
            category["intent_ok"] += int(bool(turn.get("intent_ok")))
            category["llm_turns"] += int(turn.get("llm_calls", 0) > 0)
            if turn["expect"] == "search":
                category["search"].append(turn)
    out = {}
    for name, category in by.items():
        searches = category.pop("search")
        if searches:
            category["success_at_1"] = round(statistics.mean(int(t["success_at_1"]) for t in searches), 3)
            category["success_at_5"] = round(statistics.mean(int(t["success_at_5"]) for t in searches), 3)
            category["ndcg_at_10"] = round(statistics.mean(t["ndcg_at_10"] for t in searches), 3)
            category["shown_not_relevant_mean"] = round(statistics.mean(t["shown_not_relevant"] for t in searches), 2)
        out[name] = category
    latencies = sorted(t["ms"] for t in all_turns if "ms" in t)
    llm_lat = sorted(t["ms"] for t in all_turns if t.get("llm_calls"))
    det_lat = sorted(t["ms"] for t in all_turns if "ms" in t and not t.get("llm_calls"))

    def pct(xs, q):
        return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None
    return {"by_category": out,
            "items_ok": sum(int(r["ok"]) for r in records), "items": len(records),
            "turns": len(all_turns), "turns_with_llm": sum(1 for t in all_turns if t.get("llm_calls")),
            "llm_calls": sum(t.get("llm_calls", 0) for t in all_turns),
            "latency_ms": {"all_p50": pct(latencies, 0.5), "all_p95": pct(latencies, 0.95),
                           "llm_turns_p50": pct(llm_lat, 0.5), "llm_turns_p95": pct(llm_lat, 0.95),
                           "other_turns_p50": pct(det_lat, 0.5), "other_turns_p95": pct(det_lat, 0.95)}}


if __name__ == "__main__":
    raise SystemExit(main())
