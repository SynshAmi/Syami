"""M1 spike 2: the Ollama baseline with the already-installed qwen3.5:4b. Not product code.

Measures, on the 20 indicative requests in intent_probe.jsonl (NOT the E17 dataset):
- schema-constrained output validity (Ollama `format` = JSON schema), intent and task-type accuracy;
- cold load time, warm latency per request (p50/p95), tokens per second;
- resident memory of the Ollama processes and VRAM, GPU vs CPU-only (num_gpu = 0).
Unloads the model afterwards (keep_alive 0). Local only: 127.0.0.1.

Run from the repository root:  .venv\\Scripts\\python spikes\\m1\\llm\\ollama_probe.py [gpu|cpu|both]
"""
from __future__ import annotations

import csv
import io
import json
import statistics
import subprocess
import sys
import time
from typing import Any
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "ollama_probe.json"
URL = "http://127.0.0.1:11434"
MODEL = "qwen3.5:4b"

SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["search", "refine_search", "task", "reference_action", "undo",
                                            "command", "out_of_scope", "chat"]},
        "task": {"type": ["string", "null"], "enum": ["create_folder", "copy", "move", "rename", "recycle", "gather",
                                                      "sort", "find_duplicates", "cleanup", None]},
        "search_text": {"type": ["string", "null"]},
        "destination": {"type": ["string", "null"]},
        "needs_clarification": {"type": "boolean"},
    },
    "required": ["kind", "task", "search_text", "destination", "needs_clarification"],
}

SYSTEM = (
    "You are Syami's request interpreter, a local file assistant on Windows. Convert the user's message "
    "into JSON matching the schema. kind: search (find files), refine_search (change the previous search), "
    "task (change files: create_folder, copy, move, rename, recycle (any delete; Syami never deletes "
    "permanently), gather, sort, find_duplicates, cleanup), reference_action (open/show an earlier result), "
    "undo, command, out_of_scope (not about the user's files), chat. Never invent paths; destination only "
    "if the user named one. Set needs_clarification when the request cannot be done safely as stated."
)


def post(path: str, body: dict, timeout: float = 600) -> dict:
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def memory_mb() -> dict:
    out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    total = 0
    for row in csv.reader(io.StringIO(out)):
        if row and row[0].lower().startswith("ollama"):
            total += int(row[4].replace(",", "").replace(" K", "").replace("\xa0", "").strip() or 0)
    vram = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                          capture_output=True, text=True).stdout.strip()
    return {"ollama_processes_working_set_mb": round(total / 1024), "gpu_memory_used_mb": int(vram or 0)}


def run(mode: str) -> dict:
    options = {"temperature": 0, "seed": 7, "num_ctx": 4096}
    if mode == "cpu":
        options["num_gpu"] = 0
    post("/api/generate", {"model": MODEL, "keep_alive": 0})  # make sure it is unloaded
    time.sleep(2)
    idle = memory_mb()
    start = time.perf_counter()
    post("/api/generate", {"model": MODEL, "prompt": "", "options": options, "keep_alive": "10m"})
    cold_load_s = time.perf_counter() - start
    loaded = memory_mb()
    ps = post("/api/ps", {}) if False else json.loads(urllib.request.urlopen(URL + "/api/ps").read())
    rows: list[dict[str, Any]] = []
    for line in (HERE / "intent_probe.jsonl").read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        t0 = time.perf_counter()
        resp = post("/api/chat", {"model": MODEL, "think": False, "stream": False, "format": SCHEMA, "options": options,
                                   "keep_alive": "10m",
                                   "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": case["text"]}]})
        elapsed = time.perf_counter() - t0
        try:
            out = json.loads(resp["message"]["content"])
            valid = set(SCHEMA["required"]) <= set(out) and out["kind"] in SCHEMA["properties"]["kind"]["enum"]
        except (json.JSONDecodeError, KeyError, TypeError):
            out, valid = None, False
        rows.append({"id": case["id"], "valid": valid, "kind_ok": bool(out) and out.get("kind") == case["kind"],
                     "task_ok": bool(out) and out.get("task") == case["task"], "seconds": round(elapsed, 3),
                     "eval_tokens": resp.get("eval_count"), "eval_s": (resp.get("eval_duration") or 0) / 1e9,
                     "output": out})
    peak = memory_mb()
    post("/api/generate", {"model": MODEL, "keep_alive": 0})
    lat: list[float] = [float(r["seconds"]) for r in rows]
    tps = [r["eval_tokens"] / r["eval_s"] for r in rows if r["eval_tokens"] and r["eval_s"]]
    return {
        "mode": mode, "cold_load_s": round(cold_load_s, 2), "memory_idle": idle, "memory_loaded": loaded,
        "memory_after_requests": peak, "ollama_ps": ps,
        "n": len(rows), "schema_valid": sum(r["valid"] for r in rows), "kind_correct": sum(r["kind_ok"] for r in rows),
        "task_correct": sum(r["task_ok"] for r in rows),
        "latency_s_p50": round(statistics.median(lat), 2), "latency_s_p95": round(sorted(lat)[int(0.95 * (len(lat) - 1))], 2),
        "latency_s_max": round(max(lat), 2), "decode_tokens_per_s_median": round(statistics.median(tps), 1) if tps else None,
        "rows": rows,
    }


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "both"
    version = json.loads(urllib.request.urlopen(URL + "/api/version").read())["version"]
    out = {"ollama_version": version, "model": MODEL, "runs": []}
    for mode in (["gpu", "cpu"] if which == "both" else [which]):
        result = run(mode)
        out["runs"].append(result)
        print(mode, {k: v for k, v in result.items() if k not in ("rows", "ollama_ps")})
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("report:", RESULTS)


if __name__ == "__main__":
    main()
