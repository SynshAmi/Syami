"""S0 compatibility check: does the current binary refuse a database whose schema is newer than it supports?

Usage: .venv\\Scripts\\python eval\\indexing\\compat_check.py <empty scratch home>

Creates a fresh database in the scratch home, raises PRAGMA user_version above LATEST_SCHEMA_VERSION
(simulating a catalogue migrated by a future Syami), then runs each entry point against it in a child
process and reports whether it refused, and whether the database file changed. Nothing outside the
scratch home is touched. Interactive `syami lockin` needs a terminal; its startup path is exercised by
constructing SessionCoordinator(background=True) the way the CLI does.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
SYAMI = ROOT / ".venv" / "Scripts" / "syami.exe"

PROBES = {
    "init_db": "from syami.infrastructure.database.db import init_db; init_db()",
    "index_status (/status)": "from syami.application.status import index_status; index_status()",
    "get_connection only (read path)": "from syami.infrastructure.database.db import get_connection; "
                                       "c=get_connection(); print(c.execute('select count(*) from documents').fetchone()[0])",
    "active_store (search/index)": "from syami.application.index_registry import active_store; print(active_store())",
    "reconcile": "from syami.application.reconciliation import reconcile; print(reconcile())",
    "index_directory (scan)": "import os; from syami.application.indexing import index_directory; "
                              "index_directory(os.environ['SYAMI_PROBE_FOLDER'])",
    "SessionCoordinator(background=True) start": "from syami.application.session.coordinator import SessionCoordinator; "
                                                 "c=SessionCoordinator(background=True); c.start(); c.shutdown()",
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else "absent"


def main() -> None:
    home = Path(sys.argv[1]).resolve()
    if home.exists() and any(home.iterdir()):
        raise SystemExit("scratch home must be empty")
    home.mkdir(parents=True, exist_ok=True)
    folder = home.parent / (home.name + "_folder")
    folder.mkdir(exist_ok=True)
    (folder / "a.txt").write_text("probe", encoding="utf-8")
    env = {**os.environ, "SYAMI_HOME": str(home), "HF_HUB_OFFLINE": "1", "SYAMI_PROBE_FOLDER": str(folder)}

    subprocess.run([str(PY), "-c", PROBES["init_db"]], env=env, check=True, capture_output=True)
    sys.path.insert(0, str(ROOT / "src"))
    from syami.infrastructure.database.migrations import LATEST_SCHEMA_VERSION

    db = home / "syami.db"
    future = LATEST_SCHEMA_VERSION + 1
    connection = sqlite3.connect(db)
    connection.execute(f"PRAGMA user_version = {future}")
    connection.commit()
    connection.close()
    print(f"schema raised to {future} (this binary supports up to {LATEST_SCHEMA_VERSION})\n")

    def run(name: str, argv: list[str]) -> None:
        before = digest(db)
        result = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=300)
        after = digest(db)
        text = (result.stderr or result.stdout).strip().splitlines()
        last = text[-1][:150] if text else ""
        refused = "newer than this Syami" in (result.stderr + result.stdout)
        print(f"{name:45s} exit={result.returncode:3d} refused={refused!s:5s} db_changed={before != after!s:5s} | {last}")

    for name, code in PROBES.items():
        run(name, [str(PY), "-c", code])
    run("syami search probe --json", [str(SYAMI), "search", "probe", "--json"])
    run("syami models", [str(SYAMI), "models"])
    run("syami.cmd models", ["cmd", "/c", str(ROOT / "syami.cmd"), "models"])


if __name__ == "__main__":
    main()
