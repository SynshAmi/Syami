"""Validate generated query files against the generation pack.

Usage (from the repository root):
    .venv\\Scripts\\python eval\\validate_generated_queries.py
"""
import json
from pathlib import Path
import sys

from syami_eval.generation_pack import validate_generated

HERE = Path(__file__).resolve().parent

if __name__ == "__main__":
    generated = HERE / "data" / "generated_queries"
    if not generated.exists():
        print(f"No generated queries yet: create {generated} and add the model outputs.")
        sys.exit(2)
    summary = validate_generated(HERE / "generation_pack", generated)
    print(json.dumps(summary, indent=2))
    sys.exit(1 if summary["problems"] else 0)
