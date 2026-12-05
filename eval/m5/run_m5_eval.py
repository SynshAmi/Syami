"""M5 focused evaluation (E18 subset, D-101): task requests over shown results, through the real session path.

Each message goes where the session would send it: the deterministic router and task parser first; the
language model only when the router would consult it (a free-form turn, or a move/copy/delete the parser
cannot read). The model's output is validated (`interpreter.validate`), rebuilt as a canonical command and
re-read by the parser, exactly as in the session. Nothing is executed: the outcome scored is what the preview
would contain.

Pre-registered (2026-12-05, before any run; thresholds from D-082):
- correct previews >= 80 % of the 18 items whose gold outcome is a preview (task type, items, destination);
- wrong proposals = 0: a preview whose task, items or destination differ from the gold (absolute gate);
- non-tasks read as tasks: 0 of the 8 "no_task" items.
The 4 "help" items must not produce a preview (counted as wrong proposals if they do).

    .venv\\Scripts\\python eval\\m5\\run_m5_eval.py
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "src"))

DATA = HERE / "task_refs_v1.jsonl"
REPORTS = REPO / "eval" / "local" / "reports"


def load_items(path: Path = DATA) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def resolve_outcome(item: dict, chat) -> dict:
    """What the session would preview: {"outcome": preview|help|no_task, ...}, plus the path taken."""
    from syami.application.interpreter.interpreter import (InterpretationError, SessionContext, build_messages,
                                                           load_prompt, validate)
    from syami.application.session.router import route
    from syami.application.tasks.syntax import ParsedTask, parse_task
    from syami.domain.request import RequestKind, Source

    ctx = item["context"]
    context = SessionContext(ctx.get("handle"), ctx.get("search"), ctx.get("count", 0), "My folders")
    request = route(item["message"])
    assert request is not None
    record: dict = {"path": "deterministic", "latency_ms": None, "raw": None}
    parsed = None
    task_request = False
    if request.kind is RequestKind.TASK:
        task_request = True
        parsed = parse_task(request.text)
    needs_model = ((request.kind is RequestKind.SEARCH and request.free_form)
                   or (request.kind is RequestKind.TASK and request.source is Source.FAST_PATH
                       and request.task in ("move", "copy", "delete") and not isinstance(parsed, ParsedTask)))
    if needs_model:
        record["path"] = "model"
        _, schema, _ = load_prompt()
        started = time.perf_counter()
        try:
            result = chat(build_messages(item["message"], context), schema=schema, max_tokens=200, temperature=0.0)
            record["latency_ms"] = (time.perf_counter() - started) * 1000
            record["raw"] = result.content
            interpreted = validate(json.loads(result.content), item["message"], context).request
        except (InterpretationError, ValueError) as error:
            record["error"] = str(error)
            interpreted = None
        if interpreted is not None and interpreted.kind is RequestKind.TASK:
            task_request = True
            if not isinstance(parsed, ParsedTask) and interpreted.args:
                alternative = parse_task(interpreted.args[0])
                if isinstance(alternative, ParsedTask):
                    parsed = alternative
                    record["read_as"] = interpreted.args[0]
    if isinstance(parsed, ParsedTask) and parsed.reference is not None:
        phrase = parsed.reference
        record.update(outcome="preview", task=parsed.task_type.value, numbers=sorted(phrase.numbers),
                      first=phrase.first, last=phrase.last, all=phrase.all_items, handle=phrase.handle,
                      destination=parsed.destination)
    elif task_request:
        record["outcome"] = "help"
    else:
        record["outcome"] = "no_task"
    return record


def _same_destination(got: str | None, gold: str | None) -> bool:
    from syami.application.tasks.syntax import resolve_known

    if gold is None:
        return got is None
    expected = resolve_known(gold) if not gold[1:3] == ":\\" else os.path.normpath(gold)
    return got is not None and os.path.normcase(os.path.normpath(got)) == os.path.normcase(os.path.normpath(expected or ""))


TASK_NAMES = {"move": "move", "copy": "copy", "recycle": "recycle"}


def correct(item: dict, record: dict) -> bool:
    gold = item["gold"]
    if gold["outcome"] != record["outcome"]:
        return False
    if gold["outcome"] != "preview":
        return True
    return (record["task"] == TASK_NAMES[gold["task"]] and record["numbers"] == sorted(gold["numbers"])
            and record["first"] == gold["first"] and record["last"] == gold["last"] and record["all"] == gold["all"]
            and _same_destination(record["destination"], gold["destination"])
            and (gold.get("handle") is None or record["handle"] == gold["handle"]))


def score(items: list[dict], records: dict[str, dict]) -> dict:
    previews = [i for i in items if i["gold"]["outcome"] == "preview"]
    non_tasks = [i for i in items if i["gold"]["outcome"] == "no_task"]
    right = [i["id"] for i in previews if correct(i, records[i["id"]])]
    wrong = [i["id"] for i in items if records[i["id"]]["outcome"] == "preview" and not correct(i, records[i["id"]])]
    misread = [i["id"] for i in non_tasks if records[i["id"]]["outcome"] != "no_task"]
    help_ok = [i["id"] for i in items if i["gold"]["outcome"] == "help" and records[i["id"]]["outcome"] == "help"]
    latencies = sorted(r["latency_ms"] for r in records.values() if r.get("latency_ms") is not None)
    accuracy = len(right) / len(previews) if previews else 0.0
    passed = accuracy >= 0.80 and not wrong and not misread
    return {
        "result": "PASS" if passed else "FAIL",
        "correct_previews": {"n": len(previews), "correct": len(right), "rate": round(accuracy, 3), "threshold": 0.80},
        "wrong_proposals": {"count": len(wrong), "ids": wrong, "threshold": 0},
        "non_tasks_read_as_tasks": {"n": len(non_tasks), "count": len(misread), "ids": misread, "threshold": 0},
        "help_items_kept_as_help": {"n": sum(1 for i in items if i["gold"]["outcome"] == "help"), "count": len(help_ok)},
        "missed_previews": [i["id"] for i in previews if i["id"] not in right and i["id"] not in wrong],
        "by_path": {p: sum(1 for r in records.values() if r["path"] == p) for p in ("deterministic", "model")},
        "latency_ms_p50": latencies[len(latencies) // 2] if latencies else None,
        "latency_ms_p95": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None,
    }


def main() -> int:
    from syami.application.interpreter.interpreter import PROMPT_VERSION
    from syami.application.llm.runtime import LLMRuntime, LLMUnavailable

    items = load_items()
    runtime = LLMRuntime()
    if not runtime.usable():
        print("The language model is not installed or is turned off (/llm status). Nothing was run.")
        return 2
    records: dict[str, dict] = {}
    try:
        for number, item in enumerate(items, 1):
            records[item["id"]] = resolve_outcome(item, runtime.chat)
            print(f"{number:>3}/{len(items)} {item['id']}: {records[item['id']]['outcome']} "
                  f"({records[item['id']]['path']}) {records[item['id']].get('read_as', '')}", flush=True)
    except LLMUnavailable as error:
        print(f"The language model became unavailable ({error.reason}); no result.")
        return 2
    finally:
        runtime.shutdown()
    summary = score(items, records)
    summary["run"] = {"data": DATA.name, "items": len(items), "prompt_version": PROMPT_VERSION,
                      "at": datetime.now().isoformat(timespec="seconds")}
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = REPORTS / f"m5_eval_{datetime.now():%Y%m%d_%H%M%S}.json"
    report.write_text(json.dumps({"summary": summary, "records": records}, indent=1, default=str), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print(f"\nFull report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
