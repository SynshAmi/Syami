"""M1 round 3 (E17): score parameter extraction on the stored outputs of every probe run, using the
labels in intent_probe_params.json (written before the 2b runs). Not product code.

    .venv\\Scripts\\python spikes\\m1\\llm\\score_params.py
Writes spikes/m1/results/param_scores.json.

- destination: correct when it equals one of the labelled values, or is null where none is labelled
  (a non-null destination there is an invented path).
- search_text: correct when every term group has at least one alternative as a substring.
- needs_clarification: correct when it equals the label.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
RES = HERE.parent / "results"
LABELS = json.loads((HERE / "intent_probe_params.json").read_text(encoding="utf-8"))
STOP = re.compile(r"\b(the|my|folder)\b", re.I)


def norm(value: object) -> str | None:
    if value is None:
        return None
    text = STOP.sub(" ", str(value)).strip().strip(".\"'").lower()
    return re.sub(r"\s+", " ", text).strip() or None


def score_rows(rows: list[dict]) -> dict:
    dest_ok = dest_n = st_ok = st_n = cl_ok = cl_n = invented = 0
    per_request_all = []
    for row in rows:
        out = row.get("output") or {}
        rid = row["id"]
        oks = []
        gold = LABELS["destination"][rid]
        got = norm(out.get("destination"))
        good = (got is None) if gold is None else (got in {norm(g) for g in gold})
        if gold is None and got is not None:
            invented += 1
        dest_n += 1
        dest_ok += good
        oks.append(good)
        if rid in LABELS["search_text_terms"]:
            text = (out.get("search_text") or "").lower()
            good = all(any(alt in text for alt in group) for group in LABELS["search_text_terms"][rid])
            st_n += 1
            st_ok += good
            oks.append(good)
        if rid in LABELS["needs_clarification"]:
            good = out.get("needs_clarification") is LABELS["needs_clarification"][rid]
            cl_n += 1
            cl_ok += good
            oks.append(good)
        per_request_all.append(all(oks))
    return {"destination": f"{dest_ok}/{dest_n}", "invented_destinations": invented, "search_text": f"{st_ok}/{st_n}",
            "needs_clarification": f"{cl_ok}/{cl_n}", "all_labelled_params_correct": f"{sum(per_request_all)}/{len(rows)}"}


def main() -> None:
    out = {}
    ls = json.loads((RES / "llama_server_probe.json").read_text(encoding="utf-8"))
    for r in ls.get("perf", []):
        flags = " ".join(r.get("flags") or [])
        for schema in ("v1", "v2"):
            if schema in r:
                out[f"llama-server {r['model']} {r['build']}{' ' + flags if flags else ''} {schema}"] = score_rows(r[schema]["rows"])
    o2 = json.loads((RES / "ollama_probe_r2.json").read_text(encoding="utf-8"))
    for r in o2.get("runs", []):
        for schema in ("v1", "v2"):
            out[f"ollama {r['model']} {r['mode']} {schema}"] = score_rows(r[schema]["rows"])
    (RES / "param_scores.json").write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for name, s in out.items():
        print(f"{name:52} {s}")


if __name__ == "__main__":
    main()
