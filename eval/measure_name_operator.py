"""D-036 gate for the `name:` operator: p95 of a SQLite filename substring query over 100,000 rows.

Builds a temporary database with Syami's real schema (all migrations) and synthetic filenames,
then times `filename_key LIKE '%term%' ESCAPE '\\'` for terms of different lengths and frequencies.
Nothing outside the temporary folder is read or written.

Usage (from the repository root): .venv\\Scripts\\python eval\\measure_name_operator.py
"""
import json
from pathlib import Path
import random
import sys
import tempfile
import time

from syami.infrastructure.database.db import get_connection, init_db

ROWS = 100_000
QUERIES = 300
GATE_P95_MS = 50.0
WORDS = ("report notes budget draft final kalman filter thesis lecture slides invoice summary plan raft "
         "consensus resume letter photo scan travel itinerary tax return project proposal review backup "
         "meeting minutes design spec chapter homework lab results data export").split()


def escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def main() -> int:
    rng = random.Random(0)
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "name_gate.db"
        init_db(db)
        connection = get_connection(db)
        rows = []
        for i in range(ROWS):
            name = "_".join(rng.choice(WORDS) for _ in range(rng.randint(1, 4))) + f"_{i}" + rng.choice(
                [".pdf", ".docx", ".pptx", ".txt", ".md", ".jpg", ".py"])
            rows.append((f"C:\\data\\f{i // 1000}\\{name}", name, name.rsplit(".", 1)[1], 1000, 0.0, 0.0, name.lower()))
        connection.executemany("INSERT INTO documents (path, filename, extension, size, created_at, modified_at, "
                               "filename_key) VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
        connection.commit()
        terms = [rng.choice(WORDS)[: rng.randint(3, 8)] for _ in range(QUERIES // 2)] + \
                [f"{rng.randint(0, ROWS)}" for _ in range(QUERIES // 4)] + ["zzzz_absent"] * (QUERIES // 4)
        timings = []
        for term in terms:
            start = time.perf_counter()
            connection.execute("SELECT id FROM documents WHERE deleted_at IS NULL AND filename_key LIKE ? ESCAPE '\\'",
                               (f"%{escape_like(term.lower())}%",)).fetchall()
            timings.append((time.perf_counter() - start) * 1000)
        connection.close()
    timings.sort()
    p50, p95 = timings[len(timings) // 2], timings[int(0.95 * len(timings)) - 1]
    result = {"rows": ROWS, "queries": len(timings), "p50_ms": round(p50, 2), "p95_ms": round(p95, 2),
              "max_ms": round(timings[-1], 2), "gate_p95_ms": GATE_P95_MS, "passes": p95 <= GATE_P95_MS}
    print(json.dumps(result, indent=1))
    return 0 if result["passes"] else 1


if __name__ == "__main__":
    sys.exit(main())
