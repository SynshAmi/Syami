"""Run the time-boxed S3b storage experiments (E6, E7) and write a JSON report.

Usage: .venv\Scripts\python eval\run_storage_experiments.py [scale ...]
Work files go to eval/data/generated/s3b/ (git-ignored); the report to eval/data/generated/s3b/report.json.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from syami_eval.storage_experiments import gated_dev, run_all  # noqa: E402

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    scales = tuple(int(a) for a in sys.argv[1:]) or (10_000, 50_000, 100_000)
    work = ROOT / "data" / "generated" / "s3b"
    report = run_all(work, gated_dev(ROOT), scales)
    (work / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({"wall_clock_s": round(report["wall_clock_s"], 1), "e6_quality": report["e6_quality"]}, indent=1))
