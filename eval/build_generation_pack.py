"""Write the query-generation pack (S3a task 3, D-044 option A).

Usage (from the repository root):
    .venv\\Scripts\\python eval\\build_generation_pack.py

Output: eval/generation_pack/ (committed; synthetic descriptions only).
"""
import json
from pathlib import Path

from syami_eval.generation_pack import write_pack

if __name__ == "__main__":
    summary = write_pack(Path(__file__).resolve().parent / "generation_pack")
    print(json.dumps(summary, indent=2))
