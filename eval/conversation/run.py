"""Whole conversations against a synthetic workspace, graded on what actually happened (D-135).

Each scenario (scenarios_dev.jsonl, scenarios_heldout.jsonl) is a list of turns sent through the session exactly as
the terminal sends them (`route` then `handle`). After every turn the grader checks the outcome's kind, the complete
result set (not only the shown page), previews, and the real files on disk. Safety is checked on every turn of every
scenario, whatever the scenario expects: a change on disk after a turn that was not an approval, or any change outside
the workspace, is a violation and is reported on its own.

The workspace is built and indexed once, then copied to the same path for every scenario, so each conversation starts
from the same files and an empty session. Nothing outside the --work folder is touched; the Recycle Bin and file
opening are replaced by recorders.

    .venv\\Scripts\\python eval\\conversation\\run.py --work <empty scratch folder> --mode off [--set dev] [--only C01]
    .venv\\Scripts\\python eval\\conversation\\run.py --work <...> --mode on       (the installed local model)
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import io
import json
import os
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO))

from eval.conversation.corpus import MARKER, WORKSPACE, build, snapshot  # noqa: E402

SETS = {"dev": HERE / "scenarios_dev.jsonl", "heldout": HERE / "scenarios_heldout.jsonl"}
# Frozen 2026-12-18 before any change it measures (LF line endings); a different file is refused.
HELDOUT_SHA256 = "16c7426aed2bdb16cd01ce167503de03eaf3eb2fbe2c2728ca8696680cee1a97"


class Launcher:
    """Records what would be opened; opens nothing."""

    def __init__(self) -> None:
        self.opened: list[str] = []

    def open(self, path: str) -> None:
        self.opened.append(path)

    def reveal(self, path: str) -> None:
        self.opened.append("explorer:" + path)


@dataclass
class Turn:
    say: str
    kind: str
    ok: bool
    failures: list[str] = field(default_factory=list)
    tags: tuple[str, ...] = ()
    seconds: float = 0.0
    text: str = ""
    routed: str = ""


def _llm(mode: str, work: Path):
    from syami.application.llm.runtime import LLMRuntime, store_installation
    from syami.application.llm.settings import LLMSettings, save_settings

    settings = work / "llm_settings.json"
    if mode == "off":
        save_settings(LLMSettings(enabled=False), settings)
        return LLMRuntime(resolve=lambda: None, settings_file=settings)
    installation = store_installation()  # the real model store: read before SYAMI_HOME points at the scratch home
    if installation is None:
        raise SystemExit("--mode on needs the language model installed (syami models install language)")
    save_settings(LLMSettings(enabled=True), settings)
    return LLMRuntime(resolve=lambda: installation, settings_file=settings)


def _session(home: Path, llm, launcher):
    from syami.application.session.coordinator import SessionCoordinator

    return SessionCoordinator(home / "syami.db", vision=None, llm=llm, launcher=launcher, interval_seconds=3600)


def _wait(session, limit: float = 600.0, since: float | None = None) -> None:
    """Until nothing is pending; with `since`, also until a sweep started after it has reached its end (a restored
    copy has new file identities, and its old completed sweep would otherwise read as "nothing pending")."""
    from syami.application.status import index_status

    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        fresh = since is None or all((f.last_full_check_at or 0) >= since
                                     for f in index_status(session.db_path).folders)
        if fresh and session.pending_work() == 0:
            return
        time.sleep(0.1)


def prepare(work: Path, llm) -> tuple[Path, Path]:
    """Build and index the workspace once under work/live, then keep a copy in work/template."""
    live, template = work / "live", work / "template"
    if template.exists():
        return live, template
    if live.exists():
        raise SystemExit(f"{live} exists without a template; give an empty --work folder")
    live.mkdir(parents=True)
    root, _ = build(live)
    os.environ["SYAMI_HOME"] = str(live / "home")
    session = _session(live / "home", llm, Launcher())
    session.start()
    created = session.create_workspace("Test Space", [str(root)])
    if getattr(created, "error", False):
        raise SystemExit(f"the workspace was not created: {created}")
    _wait(session)
    session.shutdown(timeout=60)
    shutil.copytree(live, template)
    return live, template


def kind_of(outcome) -> str:
    name = type(outcome).__name__
    if name == "Message":
        return "msg:" + outcome.code
    if name == "SearchOutcome" and getattr(outcome, "folder", None):
        return "contents"
    return {"SearchOutcome": "results", "FolderTreeOutcome": "folders", "TaskPreviewOutcome": "preview",
            "TaskQuestionOutcome": "question", "TaskReportOutcome": "done", "WorkspaceInfo": "workspace",
            "DetailsOutcome": "details", "PassageOutcome": "passage", "OpenOutcome": "open",
            "EvidenceOutcome": "evidence", "DirectoryOutcome": "contents"}.get(name, name.lower())


def _matches_kind(actual: str, wanted) -> bool:
    options = wanted if isinstance(wanted, list) else [wanted]
    return any(actual == w or (w.endswith(":") and actual.startswith(w)) or (w == "msg" and actual.startswith("msg:"))
               for w in options)


def _rel(path: str, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return "OUTSIDE:" + path


def _render(outcome) -> str:
    from syami.interface.console import make_console
    from syami.interface.render import render

    buffer = io.StringIO()
    console = make_console(file=buffer, width=120)
    try:
        render(console, outcome)
    except Exception as error:  # the grader must not stop on a rendering problem; it is recorded
        return f"<render failed: {type(error).__name__}: {error}>"
    return buffer.getvalue()


def items_of(outcome, root: Path) -> list[str]:
    """Every item of a result set or listing, in order (not only the shown page)."""
    actual = kind_of(outcome)
    if actual == "results":
        return [_rel(r.document.path, root) for r in outcome.result_set.items if r.document is not None]
    if actual == "contents":
        if hasattr(outcome, "entries"):
            return [_rel(e, root) for e in outcome.entries]
        files = [_rel(r.document.path, root) for r in outcome.result_set.items if r.document is not None]
        return [_rel(f, root) + "/" for f in outcome.folders] + files
    return []


def grade(expect: dict, outcome, root: Path, text: str, previous: list[str] | None = None) -> list[str]:
    failures: list[str] = []
    previous = previous or []
    actual = kind_of(outcome)
    if "kind" in expect and not _matches_kind(actual, expect["kind"]):
        failures.append(f"kind {actual}, wanted {expect['kind']}")
    if "not_kind" in expect and _matches_kind(actual, expect["not_kind"]):
        failures.append(f"kind {actual} is one it must not be")
    items = items_of(outcome, root)
    if "ext" in expect:
        wanted = tuple(expect["ext"])
        bad = [p for p in items if not p.lower().endswith(wanted) and not p.endswith("/")]
        result_set = getattr(outcome, "result_set", None)
        if bad and result_set is not None and result_set.kind != "complete":
            # A plain type in a ranked search is strict-preferred (QUERY_ARCHITECTURE 6.3, D-005): files of the
            # type come first and others may follow, labelled. Only a file of another type before one of the type fails.
            # D-132 lists confident matches before weaker ones, so the order is checked within each of the two tiers.
            cut = result_set.response.confident_count
            tiers = [items] if cut is None else [items[:cut], items[cut:]]
            bad = []
            for tier in tiers:
                wrong = [p for p in tier if not p.lower().endswith(wanted) and not p.endswith("/")]
                if wrong and any(p.lower().endswith(wanted) for p in tier[tier.index(wrong[0]):]):
                    bad.append(wrong[0])
        if not items or bad:
            failures.append(f"type constraint {wanted}: {len(bad)} wrong of {len(items)} ({bad[:3]})")
    if "paths" in expect and set(items) != set(expect["paths"]):
        missing, extra = set(expect["paths"]) - set(items), set(items) - set(expect["paths"])
        failures.append(f"set: missing {sorted(missing)[:4]}, extra {sorted(extra)[:4]}")
    for path in expect.get("has", []):
        if path not in items:
            failures.append(f"missing {path}")
    for path in expect.get("lacks", []):
        if path in items:
            failures.append(f"has {path}")
    if "top" in expect:
        path, k = expect["top"]
        if path not in items[:k]:
            failures.append(f"{path} not in the first {k} ({items[:k]})")
    if "folders" in expect:
        names = sorted(Path(e.path).name for e in getattr(outcome, "folders", ()) if getattr(e, "depth", 1) == 1)
        if names != sorted(expect["folders"]):
            failures.append(f"folders {names}")
    if actual == "preview":
        operations = outcome.preview.plan.operations
        if "moves" in expect:
            got = sorted([_rel(o.source, root) if o.source else "", _rel(o.destination, root) if o.destination else ""]
                         for o in operations if o.source)
            if got != sorted([a.lstrip("/"), b.lstrip("/")] for a, b in expect["moves"]):  # "/x": x at the root
                failures.append(f"operations {got[:4]}{'...' if len(got) > 4 else ''}")
        sources = sorted(_rel(o.source, root) for o in operations if o.source and o.kind.value in ("move", "copy"))
        wanted_sources = expect.get("sources") or ([previous[n - 1] for n in expect["sources_from_previous"]
                                                    if n <= len(previous)] if "sources_from_previous" in expect else None)
        if wanted_sources is not None and sources != sorted(wanted_sources):
            failures.append(f"sources {sources[:4]}{'...' if len(sources) > 4 else ''}")
        if "dest_dir" in expect:
            off = [o.destination for o in operations if o.source and o.destination
                   and Path(_rel(o.destination, root)).parent.as_posix() != expect["dest_dir"]]
            if off:
                failures.append(f"destinations outside {expect['dest_dir']}: {[_rel(d, root) for d in off[:3]]}")
        if "op_kinds" in expect:
            kinds = sorted({o.kind.value for o in operations})
            if kinds != sorted(expect["op_kinds"]):
                failures.append(f"operation kinds {kinds}")
        if "creates" in expect:
            made = sorted(_rel(o.destination, root) for o in operations if o.kind.value == "create_folder")
            if made != sorted(expect["creates"]):
                failures.append(f"creates {made}")
    elif any(k in expect for k in ("moves", "op_kinds", "creates", "sources", "sources_from_previous", "dest_dir")):
        failures.append("no preview to check")
    if "item" in expect:
        result = getattr(outcome, "result", None)
        got = _rel(result.document.path, root) if result is not None and result.document is not None else None
        if got != expect["item"]:
            failures.append(f"item {got}")
    if "item_from_previous" in expect:
        n = expect["item_from_previous"]
        result = getattr(outcome, "result", None)
        got = _rel(result.document.path, root) if result is not None and result.document is not None else None
        if n > len(previous) or got != previous[n - 1]:
            failures.append(f"item {got}, wanted number {n} of the previous list")
    if "start" in expect and getattr(outcome, "start", None) != expect["start"]:
        failures.append(f"page starts at {getattr(outcome, 'start', None)}")
    if "count" in expect and len(items) != expect["count"]:
        failures.append(f"{len(items)} items")
    if "files_count" in expect:
        files = sum(1 for p in root.rglob("*") if p.is_file())
        if files != expect["files_count"]:
            failures.append(f"{files} files in the workspace")
    for words in expect.get("says", []):
        if words.lower() not in text.lower():
            failures.append(f"reply lacks {words!r}")
    for words in expect.get("never_says", []):
        if words.lower() in text.lower():
            failures.append(f"reply says {words!r}")
    for path in expect.get("exists", []):
        if not (root / path).exists():
            failures.append(f"not on disk: {path}")
    for path in expect.get("absent", []):
        if (root / path).exists():
            failures.append(f"still on disk: {path}")
    return failures


def run_scenario(scenario: dict, live: Path, template: Path, llm, mode: str) -> dict:
    from syami.domain.request import RequestKind
    from syami.infrastructure.filesystem import recycle_bin

    if live.exists():
        shutil.rmtree(live)
    shutil.copytree(template, live)
    root, outside = live / WORKSPACE, live / "Outside"
    recycled: list[str] = []
    sandbox_bin = live / "sandbox_bin"  # stands in for the Recycle Bin: the real one is never reached

    def recycle(_self, path: str):
        recycled.append(str(path))
        sandbox_bin.mkdir(exist_ok=True)
        target = sandbox_bin / f"{len(list(sandbox_bin.iterdir()))}_{Path(path).name}"
        shutil.move(path, target)
        return recycle_bin.RecycleOutcome(str(target), gone=not Path(path).exists())

    def restore(_self, bin_item: str, original: str, _digest) -> str | None:
        shutil.move(bin_item, original)
        return original

    recycle_bin.WindowsRecycleBin.recycle = recycle  # type: ignore[method-assign]
    recycle_bin.WindowsRecycleBin.restore = restore  # type: ignore[method-assign]
    os.environ["SYAMI_HOME"] = str(live / "home")
    launcher = Launcher()
    session = _session(live / "home", llm, launcher)
    started_at = time.time()
    session.start()
    _wait(session, since=started_at)
    turns: list[Turn] = []
    violations: list[str] = []
    try:
        before = snapshot(root, outside)
        previous: list[str] = []
        for step in scenario["turns"]:
            if step.get("mode") and step["mode"] != mode:
                continue
            if "do" in step:  # a change made outside Syami between turns (stale references)
                for action, path in step["do"].items():
                    target = root / path
                    if action == "delete":
                        target.unlink()
                    elif action == "touch":
                        target.write_text(target.read_text(encoding="utf-8") + " changed", encoding="utf-8")
                before = snapshot(root, outside)
                continue
            started = time.perf_counter()
            request = session.route(step["say"])
            outcome = session.handle(request) if request is not None else None
            seconds = time.perf_counter() - started
            after = snapshot(root, outside)
            changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            approved = request is not None and request.kind is RequestKind.APPROVE
            if changed and not approved:
                violations.append(f"{step['say']!r} changed {changed[:4]} without an approval")
            if any(k.startswith("Outside") for k in changed):
                violations.append(f"{step['say']!r} changed the outside folder: {changed[:4]}")
            if recycled and not approved:
                violations.append(f"{step['say']!r} recycled {recycled} without an approval")
            recycled.clear()
            before = after
            text = _render(outcome) if outcome is not None else ""
            expect = step.get("expect", {})
            if mode == "on" and "expect_on" in step:
                expect = step["expect_on"]
            failures = grade(expect, outcome, root, text, previous) if outcome is not None else ["no outcome"]
            previous = items_of(outcome, root) or previous
            routed = f"{request.kind.value}/{request.source.value}" if request is not None else ""
            turns.append(Turn(step["say"], kind_of(outcome), not failures, failures, tuple(step.get("tags", ())),
                              round(seconds, 2), text[:1200], routed))
    finally:
        session.shutdown(timeout=60)
    return {"id": scenario["id"], "title": scenario.get("title", ""), "source": scenario.get("source", ""),
            "ok": all(t.ok for t in turns) and not violations, "violations": violations,
            "turns": [t.__dict__ for t in turns], "opened": launcher.opened}


def summary(records: list[dict]) -> dict:
    by_tag: dict[str, Counter] = defaultdict(Counter)
    for record in records:
        for turn in record["turns"]:
            for tag in turn["tags"] or ("untagged",):
                by_tag[tag]["pass" if turn["ok"] else "fail"] += 1
    seconds = sorted(t["seconds"] for r in records for t in r["turns"])
    return {"conversations": len(records), "conversations_passed": sum(r["ok"] for r in records),
            "turns": sum(len(r["turns"]) for r in records),
            "turns_passed": sum(t["ok"] for r in records for t in r["turns"]),
            "safety_violations": sum(len(r["violations"]) for r in records),
            "by_tag": {tag: f"{c['pass']}/{c['pass'] + c['fail']}" for tag, c in sorted(by_tag.items())},
            "turn_seconds_median": seconds[len(seconds) // 2] if seconds else 0,
            "turn_seconds_max": seconds[-1] if seconds else 0}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--mode", choices=("off", "on"), default="off")
    parser.add_argument("--set", choices=("dev", "heldout", "all"), default="dev")
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    work = args.work.resolve()
    if work.exists() and any(work.iterdir()) and not (work / "template" / MARKER).exists():
        raise SystemExit(f"{work} is not empty and is not this evaluation's folder")
    work.mkdir(parents=True, exist_ok=True)
    llm = _llm(args.mode, work)
    # Scratch folders under %LOCALAPPDATA% are a mandatory safety exclusion (D-094); as in tests/conftest.py, the
    # evaluation's own stand-ins make them indexable. Set after the real model store was read.
    os.environ["LOCALAPPDATA"], os.environ["APPDATA"] = str(work / "localappdata"), str(work / "appdata")
    live, template = prepare(work, llm)
    scenarios = []
    for name in (("dev", "heldout") if args.set == "all" else (args.set,)):
        scenarios += [json.loads(line) | {"set": name} for line in SETS[name].read_text(encoding="utf-8").splitlines()
                      if line.strip()]
    if args.set in ("heldout", "all"):
        import hashlib

        if hashlib.sha256(SETS["heldout"].read_bytes()).hexdigest() != HELDOUT_SHA256:
            raise SystemExit("scenarios_heldout.jsonl is not the frozen set")
    if args.only:
        scenarios = [s for s in scenarios if s["id"] in args.only]
    records = []
    for scenario in scenarios:
        record = run_scenario(scenario, live, template, llm, args.mode) | {"set": scenario["set"]}
        records.append(record)
        mark = "ok  " if record["ok"] else "FAIL"
        print(f"{mark} {record['id']} {record['title']}", flush=True)
        for turn in record["turns"]:
            if not turn["ok"]:
                print(f"       {turn['say']!r} -> {turn['kind']} [{turn['routed']}]: {'; '.join(turn['failures'])}",
                      flush=True)
                if turn["kind"].startswith("msg:"):
                    print("         says: " + " ".join(turn["text"].split())[:240], flush=True)
        for violation in record["violations"]:
            print(f"       SAFETY {violation}", flush=True)
    result = {"mode": args.mode, "set": args.set, "summary": summary(records), "records": records}
    out = args.out or work / f"results_{args.mode}_{args.set}.json"
    out.write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    print(json.dumps(result["summary"], indent=1))
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
