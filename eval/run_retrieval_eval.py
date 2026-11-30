"""One command: evaluate any `query record -> ranked ids` callable.

Usage (from the repository root):
    .venv\\Scripts\\python eval\\run_retrieval_eval.py package.module:function queries.jsonl results.json
"""
import json
from pathlib import Path
import sys

from syami_eval.retrieval_runner import run

if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(2)
    result = run(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
    print(json.dumps({"overall": result["overall"], "by_stratum": result["by_stratum"]}, indent=2))
