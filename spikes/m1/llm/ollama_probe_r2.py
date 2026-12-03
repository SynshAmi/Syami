"""M1 round 2 (E17): the Ollama baseline again, for a like-for-like comparison with llama-server:
both models (qwen3.5:4b, qwen3.5:0.8b), both schemas (round-1 `v1`, stricter `v2`), GPU and CPU.
Not product code. Round 1's ollama_probe.json is left as it was.

    .venv\\Scripts\\python spikes\\m1\\llm\\ollama_probe_r2.py <model> <gpu|cpu>
Merges into spikes/m1/results/ollama_probe_r2.json. Unloads the model afterwards.
"""
from __future__ import annotations

import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from spikes.m1.llm.llama_server_probe import SCHEMA_V2, valid  # noqa: E402
from spikes.m1.llm.ollama_probe import SCHEMA, SYSTEM, URL, memory_mb, post  # noqa: E402

RESULTS = HERE.parent / "results" / "ollama_probe_r2.json"


def run(model: str, mode: str) -> dict:
    options: dict[str, Any] = {"temperature": 0, "seed": 7, "num_ctx": 4096}
    if mode == "cpu":
        options["num_gpu"] = 0
    post("/api/generate", {"model": model, "keep_alive": 0})
    time.sleep(2)
    start = time.perf_counter()
    post("/api/generate", {"model": model, "prompt": "", "options": options, "keep_alive": "10m"})
    out: dict[str, Any] = {"model": model, "mode": mode, "cold_load_s": round(time.perf_counter() - start, 2),
                           "memory_loaded": memory_mb(), "ollama_ps": json.loads(urllib.request.urlopen(URL + "/api/ps").read())}
    cases = [json.loads(line) for line in (HERE / "intent_probe.jsonl").read_text(encoding="utf-8").splitlines()]
    for name, schema in (("v1", SCHEMA), ("v2", SCHEMA_V2)):
        rows: list[dict[str, Any]] = []
        for case in cases:
            t0 = time.perf_counter()
            resp = post("/api/chat", {"model": model, "think": False, "stream": False, "format": schema, "options": options,
                                       "keep_alive": "10m",
                                       "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": case["text"]}]})
            took = time.perf_counter() - t0
            try:
                parsed = json.loads(resp["message"]["content"])
            except (json.JSONDecodeError, KeyError, TypeError):
                parsed = None
            tps = resp["eval_count"] / (resp["eval_duration"] / 1e9) if resp.get("eval_count") and resp.get("eval_duration") else None
            rows.append({"id": case["id"], "seconds": round(took, 3), "valid": valid(parsed, name),
                         "kind_ok": isinstance(parsed, dict) and parsed.get("kind") == case["kind"],
                         "task_ok": isinstance(parsed, dict) and parsed.get("task") == case["task"], "tok_s": tps, "output": parsed})
        lat = [r["seconds"] for r in rows]
        warm = lat[1:] if name == "v1" else lat
        out[name] = {"n": len(rows), "schema_valid": sum(r["valid"] for r in rows), "kind_correct": sum(r["kind_ok"] for r in rows),
                     "task_correct": sum(r["task_ok"] for r in rows), "first_request_s": lat[0] if name == "v1" else None,
                     "warm_p50_s": round(statistics.median(warm), 2), "warm_p95_s": round(sorted(warm)[int(0.95 * (len(warm) - 1))], 2),
                     "decode_tok_s_median": round(statistics.median([r["tok_s"] for r in rows if r["tok_s"]]), 1), "rows": rows}
    out["memory_after_requests"] = memory_mb()
    post("/api/generate", {"model": model, "keep_alive": 0})
    out["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    return out


def main() -> None:
    model, mode = sys.argv[1], sys.argv[2]
    data = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {"runs": []}
    data["ollama_version"] = json.loads(urllib.request.urlopen(URL + "/api/version").read())["version"]
    r = run(model, mode)
    data["runs"] = [x for x in data["runs"] if (x["model"], x["mode"]) != (model, mode)] + [r]
    RESULTS.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in r.items() if k not in ("v1", "v2", "ollama_ps")}))
    for name in ("v1", "v2"):
        print("  ", name, {k: v for k, v in r[name].items() if k != "rows"})


if __name__ == "__main__":
    main()
