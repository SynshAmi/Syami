"""S0 freshness under controlled filesystem changes, CURRENT implementation (§3.2 "Freshness under churn").

Usage: .venv\\Scripts\\python eval\\indexing\\freshness_churn.py <disposable folder> [--wait 90]

Indexes the small corpus fixture with the real lane and model (scratch SYAMI_HOME, offline), then applies
controlled changes to fixture copies and measures, through coordinator.search (the product search path):
- A edit, no trigger: is the OLD content still returned as current after `--wait` seconds? (the lane
  rescans only at start, on /scan or folder changes, and every 30 minutes)
- B edit + /scan trigger: edit -> old content no longer admitted (invalidation) and -> new content found;
- C delete + /scan trigger: delete -> no longer returned;
- D same size, same mtime, different bytes + /scan trigger: is the old content still returned?
- E edit while Syami is closed, then restart: restart -> invalidation and -> new content found.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import disk_guard  # noqa: E402
import fixtures  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("--wait", type=float, default=90.0)
    args = parser.parse_args()
    guard = disk_guard.Guard(Path(args.base), "fresh", budget_gb=2.0, stale_seconds=3600).__enter__()
    base = guard.scratch
    fixture_root = base / "fresh_fixture"
    fixtures.build_small(fixture_root)
    home = base / "fresh_home"
    os.environ["SYAMI_HOME"], os.environ["HF_HUB_OFFLINE"] = str(home), "1"
    from syami.application.session.coordinator import SessionCoordinator

    corpus = json.loads((fixtures.CORPUS / "manifest.json").read_text(encoding="utf-8"))["documents"]
    txt = [d for d in corpus if d["format"] in ("txt", "md")]
    results: dict = {}

    def norm(p: str) -> str:
        return os.path.normcase(os.path.normpath(p))

    def content_hit(coordinator, phrase: str, relpath: str) -> bool:
        target = norm(str(fixture_root / relpath))
        outcome = coordinator.search(phrase, everywhere=True)
        for result in outcome.result_set.response.results:
            if result.document and norm(result.document.path) == target:
                return any(p.channel.value.startswith("content") and phrase.split()[0].lower() in p.text.lower()
                           for p in result.passages)
        return False

    def wait_until(predicate, limit: float = 600.0) -> float | None:
        start = time.time()
        while time.time() - start < limit:
            if predicate():
                return time.time() - start
            time.sleep(0.25)
        return None

    def start_session():
        coordinator = SessionCoordinator(background=True)
        coordinator.start()
        return coordinator

    def settle(coordinator):
        while not (coordinator.pending_work() == 0 and coordinator._lane.snapshot().state.value == "idle"):
            time.sleep(0.5)

    coordinator = start_session()
    while coordinator._lane.snapshot().cycles < 1:
        time.sleep(0.1)
    coordinator.create_workspace("Fresh", [str(fixture_root)])
    time.sleep(1)
    settle(coordinator)

    def replace_text(document, new_phrase: str) -> None:
        path = fixture_root / document["relpath"]
        text = path.read_text(encoding="utf-8").replace(document["phrase"], new_phrase)
        path.write_text(text, encoding="utf-8")

    # A: edit without a trigger
    a = txt[0]
    assert content_hit(coordinator, a["phrase"], a["relpath"])
    replace_text(a, "quartz lantern mosaic")
    time.sleep(args.wait)
    results["A_edit_no_trigger"] = {"waited_s": args.wait,
                                    "old_content_still_returned_as_current": content_hit(coordinator, a["phrase"], a["relpath"]),
                                    "new_content_found": content_hit(coordinator, "quartz lantern mosaic", a["relpath"])}

    # B: edit + /scan
    b = txt[1]
    replace_text(b, "cobalt meadow cipher")
    t = time.time()
    coordinator._lane.trigger()
    inval = wait_until(lambda: not content_hit(coordinator, b["phrase"], b["relpath"]))
    current = wait_until(lambda: content_hit(coordinator, "cobalt meadow cipher", b["relpath"]))
    results["B_edit_with_scan"] = {"edit_to_invalidation_s": inval,
                                   "edit_to_current_s": (time.time() - t) if current is not None else None}

    # C: delete + /scan
    c = txt[2]
    (fixture_root / c["relpath"]).unlink()
    coordinator._lane.trigger()
    results["C_delete_with_scan"] = {"delete_to_not_returned_s": wait_until(lambda: not content_hit(coordinator, c["phrase"], c["relpath"]))}

    # D: same size and mtime, different bytes
    d = txt[3]
    path = fixture_root / d["relpath"]
    stamp = os.stat(path)
    original = path.read_text(encoding="utf-8")
    swapped = original.replace(d["phrase"], "".join("x" if ch.isalpha() else ch for ch in d["phrase"]))
    assert len(swapped.encode()) == len(original.encode())
    path.write_text(swapped, encoding="utf-8")
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    coordinator._lane.trigger()
    time.sleep(5)
    settle(coordinator)
    results["D_same_size_same_mtime"] = {"old_content_still_returned_after_scan": content_hit(coordinator, d["phrase"], d["relpath"])}

    # E: edit while closed
    coordinator.shutdown()
    e = txt[4]
    replace_text(e, "amber falcon ledger")
    t = time.time()
    coordinator = start_session()
    inval = wait_until(lambda: not content_hit(coordinator, e["phrase"], e["relpath"]))
    current = wait_until(lambda: content_hit(coordinator, "amber falcon ledger", e["relpath"]))
    results["E_edit_while_closed"] = {"restart_to_invalidation_s": inval,
                                      "restart_to_current_s": (time.time() - t) if current is not None else None}
    coordinator.shutdown()

    out = ROOT / "eval" / "local" / "indexing" / f"freshness_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(json.dumps(results, indent=1))
    print(f"report: {out}")
    shutil.rmtree(home, ignore_errors=True)
    fixtures.remove(fixture_root)
    guard.__exit__(None, None, None)


if __name__ == "__main__":
    main()
