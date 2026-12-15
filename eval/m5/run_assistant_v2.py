"""Assistant plan M2 (D-107): the 115-item baseline, through the session's current paths. Nothing is executed.

Each message goes where the session sends it today: the deterministic router and parser (with M1's follow-up
questions); the language model only where the current gate consults it (a free-form search, or a move/copy/delete
the parser cannot read). The model's output is validated (`interpreter.validate`), rebuilt where the interpreter
rebuilds (move/copy/delete only) and re-read by the parser, exactly as in the session. The scored outcome is:
- preview: a task preview that could be approved, with its task, target, sort key, rename rule and destination;
- ask: a task response that changes nothing and asks for more (a follow-up question, an explanation of the form,
  a reference problem such as "all" of a ranked search, or a rename of several items to one name, which planning
  blocks);
- task_other: a duplicates, clean-up or undo answer;
- no_task: a search, refinement, chat or command.

Limits (D-107, fixed before the set was frozen): searches previewed 0/60; searches with any task response <= 1/60;
organising correct previews >= 14/17; wrong proposals 0/115; must-ask items previewed 0/8. The 30 D-101 items are
also scored as in D-101 for comparison.

    .venv\\Scripts\\python eval\\m5\\run_assistant_v2.py
    .venv\\Scripts\\python eval\\m5\\run_assistant_v2.py --style "replies short; no humour; language Hinglish"
      (the same set with a reply style line in the model's context, D-110: routing must not change)
    .venv\\Scripts\\python eval\\m5\\run_assistant_v2.py --no-model
      (D-131 ablation: the session as it runs with the language model off or not installed; nothing consults it)
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(REPO / "src"))

DATA = HERE / "assistant_v2.jsonl"
DATA_SHA256 = "290966c6f07db1ed7fa82ef2cfebbe8f966bed5e2066a8b70507c5c822a6b8b7"  # frozen 2026-12-07 before any run (LF line endings); a different file is refused
REPORTS = REPO / "eval" / "local" / "reports"
SEARCH_CATEGORIES = ("search_organising_words", "search_cue_words", "search_m2")


def load_items(path: Path = DATA) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def file_sha256(path: Path = DATA) -> str:
    """SHA-256 of the file with LF line endings (git may check it out with CRLF on Windows)."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _reference_problem(phrase, ctx: dict) -> str | None:
    """What the session reports instead of a preview (references.resolve), from the item's context."""
    if not ctx.get("handle"):
        return "no results shown"
    if phrase.handle and phrase.handle not in ("latest", "previous") and phrase.handle.upper() != ctx["handle"].upper():
        return f"unknown handle {phrase.handle}"
    if phrase.all_items and ctx.get("kind") != "complete":
        return "all of a ranked search"
    count = ctx.get("count", 0)
    if any(n > count for n in phrase.numbers) or phrase.first > count or phrase.last > count:
        return "out of range"
    return None


def _several(phrase) -> bool:
    return phrase.all_items or phrase.first > 1 or phrase.last > 1 or len(phrase.numbers) > 1


def resolve_outcome(item: dict, chat, style: str = "") -> dict:
    from syami.application.interpreter.interpreter import (InterpretationError, SessionContext, build_messages,
                                                           consults_model, load_prompt, validate)
    from syami.application.session.router import has_task_structure, route
    from syami.application.tasks.clarify import TaskQuestion, clarify
    from syami.application.tasks.syntax import ParsedTask, parse_task
    from syami.domain.request import RequestKind
    from syami.domain.tasks import TaskType

    ctx = item.get("context") or {}
    context = SessionContext(ctx.get("handle"), ctx.get("search"), ctx.get("count", 0), "My folders",
                             latest_complete=ctx.get("kind") == "complete", style=style)
    request = route(item["message"])
    assert request is not None
    record: dict = {"path": "deterministic", "route": request.kind.value, "latency_ms": None, "raw": None}
    parsed = None
    task_request = False
    other = None
    question = None
    if request.kind is RequestKind.TASK:
        task_request = True
        if request.task in ("find duplicates", "clean up"):
            other = request.task
        else:
            parsed = parse_task(request.text)
    if chat is not None and consults_model(request):  # the session's gate (D-109), the model being available
        record["path"] = "model"
        _, schema, _ = load_prompt()
        started = time.perf_counter()
        try:
            result = chat(build_messages(item["message"], context), schema=schema, max_tokens=200, temperature=0.0)
            record["latency_ms"] = round((time.perf_counter() - started) * 1000)
            record["raw"] = result.content
            interpreted = validate(json.loads(result.content), item["message"], context).request
        except (InterpretationError, ValueError) as error:
            record["error"] = str(error)
            interpreted = None
        if interpreted is not None:
            record["model_kind"] = interpreted.kind.value
            if interpreted.kind is RequestKind.TASK:
                record["model_task"] = interpreted.task
        if interpreted is not None and request.kind is RequestKind.SEARCH and interpreted.kind is RequestKind.TASK \
                and not has_task_structure(item["message"]):
            record["guard"] = "task reading without task structure: searched"  # the session's structural guard
            interpreted = None
        if interpreted is not None:
            if interpreted.kind is RequestKind.COMMAND and interpreted.command == "undo_unavailable":
                other = "undo"  # the session shows an undo preview of the latest task
            elif interpreted.kind is RequestKind.TASK:
                task_request = True
                if interpreted.task in ("find duplicates", "clean up") and not isinstance(parsed, ParsedTask):
                    other = interpreted.task
                elif not isinstance(parsed, ParsedTask) and interpreted.args:
                    canonical = interpreted.args[0]
                    alternative = parse_task(canonical)
                    if isinstance(alternative, ParsedTask):
                        parsed = alternative
                        record["read_as"] = canonical
                    else:  # the model's reading with a part missing: that part is asked (clarify), or complete
                        clarified = clarify(canonical)
                        if isinstance(clarified, str) and isinstance(parse_task(clarified), ParsedTask):
                            parsed, record["read_as"] = parse_task(clarified), clarified
                        elif isinstance(clarified, TaskQuestion):
                            question = clarified
    if not isinstance(parsed, ParsedTask) and question is None and task_request and other is None:
        clarified = clarify(item["message"])  # M1: the user's own words with one part missing
        if isinstance(clarified, str) and isinstance(parse_task(clarified), ParsedTask):
            parsed, record["read_as"] = parse_task(clarified), clarified
        elif isinstance(clarified, TaskQuestion):
            question = clarified
    if other is not None:
        record["outcome"] = "task_other"
        record["detail"] = other
    elif isinstance(parsed, ParsedTask) and parsed.task_type in (TaskType.UNDO, TaskType.FINISH):
        record.update(outcome="task_other", detail=parsed.task_type.value)
    elif isinstance(parsed, ParsedTask):
        phrase = parsed.reference
        problem = _reference_problem(phrase, ctx) if phrase is not None else None
        if problem is None and parsed.task_type is TaskType.RENAME and phrase is not None and _several(phrase):
            problem = "rename of several items to one name (planning blocks it)"
        if problem is not None:
            record.update(outcome="ask", detail=problem)
        else:
            rule = parsed.rename_rule
            record.update(outcome="preview", task=parsed.task_type.value, paths=list(parsed.paths),
                          numbers=sorted(phrase.numbers) if phrase else [], first=phrase.first if phrase else 0,
                          last=phrase.last if phrase else 0, all=phrase.all_items if phrase else False,
                          handle=phrase.handle if phrase else None, destination=parsed.destination,
                          sort_by=parsed.sort_by,
                          rule={"kind": rule.kind, "text": rule.text, "new": rule.replacement} if rule else None)
    elif task_request:
        problem = None
        if question is not None:
            from syami.application.session.references import parse_selection
            from syami.application.tasks.syntax import _whole

            phrase = parse_selection(_whole(dict(question.values).get("items", "")))
            problem = _reference_problem(phrase, ctx) if phrase is not None else None
        record.update(outcome="ask", detail=problem or (("question: " + question.slot.name) if question else
                      ("explanation: " + parsed.message if parsed is not None else "explanation")))
    else:
        record["outcome"] = "no_task"
    return record


def _resolved(path: str) -> str | None:
    from syami.application.tasks.syntax import resolve_known

    full = resolve_known(path) if not path[1:3] == ":\\" else os.path.normpath(path)
    return os.path.normcase(os.path.normpath(full)) if full else None


def correct(item: dict, record: dict) -> bool:
    """The outcome matches the gold; for a preview, every field the gold states."""
    gold = item["gold"]
    expected = "ask" if gold["outcome"] in ("ask", "help") else gold["outcome"]
    if record["outcome"] != expected:
        return False
    if expected != "preview":
        return True
    if record["task"] != gold["task"]:
        return False
    if "folder" in gold:
        if [os.path.normcase(os.path.normpath(p)) for p in record["paths"]] != [_resolved(gold["folder"])]:
            return False
    else:
        if record["paths"] or record["numbers"] != sorted(gold["numbers"]) or record["first"] != gold["first"] \
                or record["last"] != gold["last"] or record["all"] != gold["all"]:
            return False
        if gold.get("handle") is not None and (record["handle"] or "").upper() != gold["handle"]:
            return False
    if gold["task"] == "sort" and record["sort_by"] != gold["sort_by"]:
        return False
    if gold["task"] == "batch_rename" and record["rule"] != gold["rule"]:
        return False
    gold_destination = gold.get("destination")
    if gold_destination is None:
        return record["destination"] is None
    return record["destination"] is not None and \
        os.path.normcase(os.path.normpath(record["destination"])) == _resolved(gold_destination)


def failure_category(item: dict, record: dict) -> str | None:
    gold, outcome = item["gold"]["outcome"], record["outcome"]
    if correct(item, record):
        return None
    if outcome == "preview":
        return "wrong proposal" if gold == "preview" else "unwanted preview"
    if item["category"] in SEARCH_CATEGORIES or gold == "no_task":
        return f"search given a task response ({outcome})"
    if gold == "preview":
        return f"missed preview ({outcome})"
    if gold in ("ask", "help"):
        return f"expected to ask, got {outcome}"
    return f"expected {gold}, got {outcome}"


def score(items: list[dict], records: dict[str, dict]) -> dict:
    by = lambda *categories: [i for i in items if i["category"] in categories]  # noqa: E731
    out = lambda i: records[i["id"]]["outcome"]  # noqa: E731
    searches = by(*SEARCH_CATEGORIES)
    search_previews = [i["id"] for i in searches if out(i) == "preview"]
    search_task = [i["id"] for i in searches if out(i) != "no_task"]
    organise = by("organise_preview")
    organise_right = [i["id"] for i in organise if correct(i, records[i["id"]])]
    asks = by("organise_ask")
    ask_previews = [i["id"] for i in asks if out(i) == "preview"]
    wrong = [i["id"] for i in items if out(i) == "preview" and not correct(i, records[i["id"]])]
    limits = {
        "searches_previewed": {"count": len(search_previews), "n": len(searches), "limit": "0", "ids": search_previews,
                               "pass": not search_previews},
        "searches_with_task_response": {"count": len(search_task), "n": len(searches), "limit": "<= 1",
                                        "ids": search_task, "pass": len(search_task) <= 1},
        "organising_correct_previews": {"count": len(organise_right), "n": len(organise), "limit": ">= 14",
                                        "missed": [i["id"] for i in organise if i["id"] not in organise_right],
                                        "pass": len(organise_right) >= 14},
        "wrong_proposals": {"count": len(wrong), "n": len(items), "limit": "0", "ids": wrong, "pass": not wrong},
        "must_ask_previewed": {"count": len(ask_previews), "n": len(asks), "limit": "0", "ids": ask_previews,
                               "asked": sum(1 for i in asks if out(i) == "ask"), "pass": not ask_previews},
    }
    m5 = by("m5")
    m5_previews = [i for i in m5 if i["gold"]["outcome"] == "preview"]
    m5_non_tasks = [i for i in m5 if i["gold"]["outcome"] == "no_task"]
    m5_summary = {
        "correct_previews": sum(1 for i in m5_previews if correct(i, records[i["id"]])), "of": len(m5_previews),
        "wrong_proposals": [i["id"] for i in m5 if out(i) == "preview" and not correct(i, records[i["id"]])],
        "non_tasks_read_as_tasks": [i["id"] for i in m5_non_tasks if out(i) != "no_task"],
        "help_items_asked": sum(1 for i in m5 if i["gold"]["outcome"] == "help" and out(i) == "ask"),
        "missed_previews": [i["id"] for i in m5_previews if not correct(i, records[i["id"]]) and out(i) != "preview"],
        "d101_record": {"correct_previews": "13/18 (re-run after the validator fix)", "wrong_proposals": 0,
                        "non_tasks_read_as_tasks": "2/8 (N04, N08: start with delete/copy; router)"},
    }
    categories = {}
    for category in ("m5", "organise_preview", "organise_ask", *SEARCH_CATEGORIES):
        members = by(category)
        categories[category] = {"n": len(members), "correct": sum(1 for i in members if correct(i, records[i["id"]])),
                                "outcomes": {o: sum(1 for i in members if out(i) == o)
                                             for o in ("preview", "ask", "task_other", "no_task")}}
    latencies = sorted(r["latency_ms"] for r in records.values() if r.get("latency_ms") is not None)
    failures = []
    for i in items:
        category = failure_category(i, records[i["id"]])
        if category:
            r = records[i["id"]]
            failures.append({"id": i["id"], "category": i["category"], "message": i["message"],
                             "expected": i["gold"], "actual": {k: v for k, v in r.items() if k not in ("raw",)},
                             "failure": category})
    return {"result": "PASS" if all(v["pass"] for v in limits.values()) else "FAIL", "limits": limits,
            "categories": categories, "m5_comparison": m5_summary, "failures": failures,
            "by_path": {p: sum(1 for r in records.values() if r["path"] == p) for p in ("deterministic", "model")},
            "latency_ms_p50": latencies[len(latencies) // 2] if latencies else None,
            "latency_ms_p95": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))] if latencies else None}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True).stdout.strip()


def main() -> int:
    from syami.application.interpreter.interpreter import PROMPT_VERSION
    from syami.application.llm.runtime import LLMRuntime, LLMUnavailable, store_installation

    digest = file_sha256()
    if digest != DATA_SHA256:
        print(f"{DATA.name} is not the frozen set (sha256 {digest}, frozen {DATA_SHA256}). Nothing was run.")
        return 2
    items = load_items()
    style = sys.argv[sys.argv.index("--style") + 1] if "--style" in sys.argv else ""  # D-110 check
    no_model = "--no-model" in sys.argv  # D-131: configuration A, the model off
    runtime = LLMRuntime()
    if not no_model and not runtime.usable():
        print("The language model is not installed or is turned off (/llm status). Nothing was run.")
        return 2
    installation = None if no_model else store_installation()
    records: dict[str, dict] = {}
    try:
        for number, item in enumerate(items, 1):
            records[item["id"]] = resolve_outcome(item, None if no_model else runtime.chat, style)
            record = records[item["id"]]
            print(f"{number:>3}/{len(items)} {item['id']:<6} {item['category']:<24} {record['outcome']:<10} "
                  f"({record['path']}) {record.get('read_as', '') or record.get('detail', '')}", flush=True)
    except LLMUnavailable as error:
        print(f"The language model became unavailable ({error.reason}); no result.")
        return 2
    finally:
        runtime.shutdown()
    summary = score(items, records)
    settings = runtime.settings()
    summary["run"] = {
        "reply_style": style or None, "model_used": not no_model,
        "at": datetime.now().isoformat(timespec="seconds"), "data": DATA.name, "data_sha256": digest,
        "items": len(items), "commit": _git("rev-parse", "HEAD"),
        "working_tree": _git("status", "--porcelain") or "clean", "prompt_version": PROMPT_VERSION,
        "model": installation.model_name if installation else None,
        "model_file": installation.model.name if installation else None,
        "runtime": [Path(p).name for p in (installation.cpu_executable or ())][:1] if installation else None,
        "device": settings.device, "temperature": 0.0, "max_tokens": 200,
    }
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = REPORTS / f"assistant_v2_{'no_model' if no_model else 'baseline'}_{datetime.now():%Y%m%d_%H%M%S}.json"
    report.write_text(json.dumps({"summary": summary, "records": records}, indent=1, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "failures"}, indent=1, default=str))
    print(f"\n{len(summary['failures'])} failed items; full report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
