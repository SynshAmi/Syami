"""D-131: ablation reports side by side.

    .venv\\Scripts\\python eval\\d131\\compare.py <report.json> [<report.json> ...] [--diff]

--diff also lists the items whose outcome differs between the first two reports.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys


def main() -> int:
    paths = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not paths:
        print(__doc__)
        return 2
    reports = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    labels = [r["summary"]["run"]["label"] for r in reports]
    print(f"{'':34}" + "".join(f"{name:>12}" for name in labels))
    categories = list(reports[0]["summary"]["by_category"])
    for category in categories:
        for key in ("items_ok", "intent_ok", "success_at_1", "success_at_5", "ndcg_at_10", "shown_not_relevant_mean",
                    "llm_turns"):
            row = []
            for report in reports:
                c = report["summary"]["by_category"][category]
                if key not in c:
                    row.append("")
                elif key == "items_ok":
                    row.append(f"{c[key]}/{c['items']}")
                elif key in ("intent_ok", "llm_turns"):
                    row.append(f"{c[key]}/{c['turns']}")
                else:
                    row.append(str(c[key]))
            if any(row):
                print(f"{category + ' ' + key:34}" + "".join(f"{v:>12}" for v in row))
    for key in ("items_ok", "turns_with_llm"):
        total = "items" if key == "items_ok" else "turns"
        print(f"{'ALL ' + key:34}" + "".join(f"{str(r['summary'][key]) + '/' + str(r['summary'][total]):>12}" for r in reports))
    for key in ("all_p50", "all_p95", "llm_turns_p50", "llm_turns_p95", "other_turns_p50", "other_turns_p95"):
        print(f"{'ms ' + key:34}" + "".join(f"{str(r['summary']['latency_ms'][key]):>12}" for r in reports))
    for report, name in zip(reports, labels):
        s = report["summary"]
        print(f"{name}: first model call {s['llm']['first_call_ms']} ms; peak MB {s['resources_peak_mb']}; "
              f"{s['timings']}")
    if "--diff" in sys.argv and len(reports) > 1:
        second = {r["id"]: r for r in reports[1]["records"]}
        for record in reports[0]["records"]:
            other = second.get(record["id"])
            if other is None or other["ok"] == record["ok"]:
                continue
            show = lambda r: " | ".join(f"{t.get('say', '')!r} -> {t.get('class', t.get('error'))}" for t in r["turns"])  # noqa: E731
            print(f"\n{record['id']} {labels[0]}={'ok' if record['ok'] else 'BAD'} {labels[1]}={'ok' if other['ok'] else 'BAD'}"
                  f"\n   {labels[0]}: {show(record)}\n   {labels[1]}: {show(other)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
