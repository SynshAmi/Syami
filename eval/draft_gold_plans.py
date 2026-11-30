"""Regenerate the gold-plan drafts and the review file (S3a milestone 4).

Usage: .venv\\Scripts\\python eval\\draft_gold_plans.py

Reads the generation pack and the generated queries, writes eval/data/gold/gold_drafts.jsonl and
eval/data/gold/review_sample.md, and fills the review verdicts from eval/data/gold/review_verdicts.json.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from syami_eval.gold_drafts import draft_all, write_outputs  # noqa: E402

ROOT = Path(__file__).resolve().parent


def main() -> int:
    gold = ROOT / "data" / "gold"
    if (gold / "FROZEN.json").exists():
        print("the gold set is frozen (FROZEN.json); an amendment needs a new dataset version")
        return 1
    verdicts_path = gold / "review_verdicts.json"
    verdicts = json.loads(verdicts_path.read_text(encoding="utf-8")) if verdicts_path.exists() else {}
    records = draft_all(ROOT / "generation_pack", ROOT / "data" / "generated_queries")
    unknown = sorted(set(verdicts) - {r.query_id for r in records})
    if unknown:
        print(f"verdicts for unknown query ids: {unknown}")
        return 1
    for r in records:
        v = verdicts.get(r.query_id)
        if v and v["source"] == "owner":
            r.provisional = []  # the owner decided this record
        if v and v.get("provisional"):
            r.provisional.append(v["provisional"])
    print(json.dumps(write_outputs(records, gold, verdicts)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
