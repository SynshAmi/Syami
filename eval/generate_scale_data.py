"""Generate synthetic LanceDB scale data (E6, E7, E13).

Usage (from the repository root):
    .venv\\Scripts\\python eval\\generate_scale_data.py 100000 eval\\data\\generated\\scale_100k

The output directory must be new or empty; eval/data/generated/ is git-ignored.
"""
from pathlib import Path
import sys
import time

from syami_eval.scale_data import generate_chunks_table

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    start = time.perf_counter()
    table = generate_chunks_table(Path(sys.argv[2]), int(sys.argv[1]))
    print(f"{table.count_rows()} rows in {time.perf_counter() - start:.1f}s -> {sys.argv[2]}")
