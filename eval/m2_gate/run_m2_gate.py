"""M2 LLM default gate runner (EVALUATION §3.5): the dev set through the real interpreter prompt and the real
local model, scored with the approved thresholds (D-082).

Usage (from the repository root):
    .venv\\Scripts\\python eval\\m2_gate\\run_m2_gate.py              # needs the model installed and /llm on
    .venv\\Scripts\\python eval\\m2_gate\\run_m2_gate.py --limit 5    # a smoke run (not a gate result)
    .venv\\Scripts\\python eval\\m2_gate\\run_m2_gate.py --labels-reviewed   # only after the owner reviewed LABELS.md

Each request is sent exactly as a session would send it: the versioned system prompt and few-shot examples
(interpreter.build_messages), the session context line, the JSON schema, temperature 0. The model's raw `kind`
is scored; validity means the output parsed as JSON and passed the interpreter's deterministic validation.
Nothing here changes a prompt. Per-request output goes to eval/local/reports/ (git-ignored); the summary
holds aggregates and item ids only.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "eval"))
sys.path.insert(0, str(REPO / "src"))

from syami_eval.m2_gate import score  # noqa: E402

DEV_SET = HERE / "dev_set_v1.jsonl"
REPORTS = REPO / "eval" / "local" / "reports"


def load_items(path: Path = DEV_SET) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def context_for(item: dict):
    from syami.application.interpreter.interpreter import SessionContext

    ctx = item.get("context")
    if not ctx:
        return SessionContext(None, None, 0, "My folders")
    return SessionContext(ctx["handle"], ctx["search"], ctx["count"], ctx["workspace"])


def run_item(chat, item: dict) -> dict:
    from syami.application.interpreter.interpreter import InterpretationError, build_messages, load_prompt, validate

    _, schema, _ = load_prompt()
    context = context_for(item)
    started = time.perf_counter()
    record: dict = {"valid": False, "kind": None, "task": None, "latency_ms": None, "error": None}
    try:
        result = chat(build_messages(item["message"], context), schema=schema, max_tokens=200, temperature=0.0)
    except Exception as error:  # a runtime failure is an invalid output for this item, recorded as such
        record["error"] = f"runtime: {type(error).__name__}"
        return record
    record["latency_ms"] = (time.perf_counter() - started) * 1000
    record["raw"] = result.content
    try:
        raw = json.loads(result.content)
    except ValueError:
        record["error"] = "not JSON"
        return record
    record["kind"] = raw.get("kind") if isinstance(raw, dict) else None
    record["task"] = raw.get("task") if isinstance(raw, dict) else None
    record["search_text"] = raw.get("search_text") if isinstance(raw, dict) else None
    try:
        validate(raw, item["message"], context)
        record["valid"] = True
    except InterpretationError as error:
        record["error"] = f"invalid: {error}"
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--limit", type=int, default=None, help="score only the first N items (smoke run)")
    parser.add_argument("--labels-reviewed", action="store_true",
                        help="the owner has reviewed eval/m2_gate/LABELS.md; only then is the result authoritative")
    args = parser.parse_args(argv)

    from syami.application.interpreter.interpreter import PROMPT_VERSION
    from syami.application.llm.runtime import LLMRuntime, LLMUnavailable

    items = load_items()
    if args.limit:
        items = items[:args.limit]
    runtime = LLMRuntime()
    if not runtime.usable():
        print("The language model is not installed or is turned off (/llm status). Nothing was run; no gate result.")
        return 2
    records: dict[str, dict] = {}
    try:
        for number, item in enumerate(items, 1):
            records[item["id"]] = run_item(runtime.chat, item)
            print(f"{number:>3}/{len(items)} {item['id']}: {records[item['id']]['kind']}", flush=True)
        status = runtime.status()  # the model and device actually used
    except LLMUnavailable as error:
        print(f"The language model became unavailable ({error.reason}); no gate result.")
        return 2
    finally:
        runtime.shutdown()
    summary = score(items, records, labels_reviewed=args.labels_reviewed and not args.limit)
    if args.limit:
        summary["result"] = "SMOKE RUN (not a gate result)"
    summary["run"] = {
        "dev_set": DEV_SET.name, "dev_set_sha256": hashlib.sha256(DEV_SET.read_bytes()).hexdigest(),
        "items": len(items), "prompt_version": PROMPT_VERSION, "model": getattr(status, "model", None),
        "device": getattr(status, "device", None), "at": datetime.now().isoformat(timespec="seconds"),
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = REPORTS / f"m2_gate_{datetime.now():%Y%m%d_%H%M%S}.json"
    report.write_text(json.dumps({"summary": summary, "records": records}, indent=1, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=1, default=str))
    print(f"\nFull report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
