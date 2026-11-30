"""Freeze the reviewed gold set and split (S3a task 6). Runs once; see syami_eval.frozen_gold.

Usage: .venv\\Scripts\\python eval\\freeze_gold.py
"""
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from syami_eval.frozen_gold import freeze, load_gold  # noqa: E402

ROOT = Path(__file__).resolve().parent


def main() -> int:
    manifest = freeze(ROOT, date.today())
    load_gold(ROOT)  # verify the manifest round-trips
    print(json.dumps({k: manifest[k] for k in ("dataset_version", "frozen_on", "split_hash")} |
                     {"counts": {k: v for k, v in manifest["counts"].items() if not isinstance(v, dict)}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
