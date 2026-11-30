"""Build the synthetic evaluation corpus (S3a task 2).

Usage (from the repository root):
    .venv\\Scripts\\python eval\\build_corpus.py [output_dir]

Default output: eval/data/generated/corpus (git-ignored; rebuilt deterministically
from the seed). Refuses to write into a non-empty directory.
"""
from pathlib import Path
import sys

from syami_eval.corpus import build_corpus

DEFAULT = Path(__file__).resolve().parent / "data" / "generated" / "corpus"

if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    docs = build_corpus(target)
    print(f"Wrote {len(docs)} documents and manifest.json to {target}")
