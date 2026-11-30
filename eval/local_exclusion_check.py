"""Local exclusion check on the configured test roots (D-043, S3a task 11).

Usage (from the repository root):
    .venv\\Scripts\\python eval\\local_exclusion_check.py

Reads eval/local/config.toml (git-ignored). Indexes only the configured roots
into a separate local data root (eval/local/index). Creates a dummy-content
fixture folder `_syami_exclusion_check/` inside the first root if it is not
there yet; it is never deleted by this script. Real files are processed locally
with the real embedding model; nothing leaves the machine. The report contains
counts and pass/fail only (no file contents) and is written to
eval/local/reports/.
"""
from datetime import datetime
import json
import logging
import os
from pathlib import Path
import sys
import tomllib

HERE = Path(__file__).resolve().parent
LOCAL = HERE / "local"
CONFIG = LOCAL / "config.toml"
os.environ["SYAMI_HOME"] = str(LOCAL / "index")  # before any syami import resolves paths

from syami.application.documents.chunker import DocumentChunker  # noqa: E402
from syami.application.documents.processing import DocumentProcessingService  # noqa: E402
from syami.application.documents.worker import DocumentProcessingWorker  # noqa: E402
from syami.application.indexing import index_directory  # noqa: E402
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder  # noqa: E402
from syami.infrastructure.runtime.logging_setup import configure_logging  # noqa: E402
from syami.infrastructure.runtime.paths import resolve_paths  # noqa: E402
from syami.infrastructure.vector.lancedb_store import LanceDBVectorStore  # noqa: E402
from syami_eval.exclusion_check import (  # noqa: E402
    ProcessingLog,
    RecordingChunker,
    RecordingEmbedder,
    add_directory_exclusions,
    check_index,
    check_logs,
    check_metadata,
    check_processing,
    instrument_processors,
    remove_directory_exclusions,
)

FIXTURE_DIR = "_syami_exclusion_check"
MARKERS = {
    "explicit": "syamilocalexclalpha",
    "nested": "syamilocalexclbeta",
    "late": "syamilocallategamma",
    "control": "syamilocalcontroldelta",
}


def _write_if_missing(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(text, encoding="utf-8")


def create_fixture(root: Path) -> dict[str, Path]:
    base = root / FIXTURE_DIR
    folders = {
        "explicit": base / "excluded_explicit",
        "nested": base / "included" / "nested_excluded",
        "late": base / "included" / "late_excluded",
        "control": base / "included" / "control",
    }
    _write_if_missing(base / "README.txt",
                      "Dummy files created by Syami's local exclusion check (D-043). Safe to delete.")
    for key, folder in folders.items():
        marker = MARKERS[key]
        _write_if_missing(folder / f"{key}_{marker}.txt", f"Dummy {key} file containing {marker}.")
        _write_if_missing(folder / f"{key}_notes.md", f"# Dummy {key}\n{marker} in markdown.")
    return folders


def main() -> int:
    if not CONFIG.exists():
        print(f"Missing {CONFIG}. Create it with `roots = [...]` and optional `exclusions = [...]`.")
        return 2
    config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    roots = [Path(r) for r in config.get("roots", [])]
    owner_exclusions = [str(Path(e)) for e in config.get("exclusions", [])]
    if not roots or not all(r.is_dir() for r in roots):
        print("Every configured root must be an existing folder.")
        return 2

    paths = resolve_paths()
    fixture = create_fixture(roots[0])
    excluded = [str(fixture["explicit"]), str(fixture["nested"])] + owner_exclusions

    log_file = configure_logging(level=logging.INFO)
    store = LanceDBVectorStore()
    log = ProcessingLog()
    embedder = SentenceTransformerEmbedder()
    service = DocumentProcessingService(
        chunker=RecordingChunker(DocumentChunker(count_tokens=embedder.count_tokens), log),
        embedder=RecordingEmbedder(embedder, log),
        vector_store=store,
    )
    instrument_processors(service, log)
    worker = DocumentProcessingWorker(processing_service=service)

    # Phase A: explicit and nested exclusions in force; the "late" folder starts included.
    remove_directory_exclusions(paths.sqlite_path, [str(fixture["late"])]) if paths.sqlite_path.exists() else None
    add_directory_exclusions(paths.sqlite_path, excluded)
    scans = [index_directory(str(root), vector_store=store) for root in roots]
    processing = worker.run(batch_size=25)

    control_found = bool(store.search_chunks_lexical(MARKERS["control"], limit=5))
    late_indexed_before = bool(store.search_chunks_lexical(MARKERS["late"], limit=5))
    markers = [MARKERS["explicit"], MARKERS["nested"]]
    results = [
        check_metadata(paths.sqlite_path, excluded),
        check_processing(log, excluded, markers),
        check_index(paths.sqlite_path, store, excluded, markers),
    ]

    # Phase B (check 5): exclude the "late" folder after it was indexed, rescan.
    add_directory_exclusions(paths.sqlite_path, [str(fixture["late"])])
    for root in roots:
        index_directory(str(root), vector_store=store)
    late = [str(fixture["late"])]
    results.append(check_metadata(paths.sqlite_path, late))
    results[-1].check = "5 later exclusion: metadata"
    results.append(check_index(paths.sqlite_path, store, late, [MARKERS["late"]]))
    results[-1].check = "5 later exclusion: index"
    results.append(check_logs(log_file, excluded + late))

    passed = control_found and late_indexed_before and all(r.passed for r in results)
    report = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "roots": len(roots),
        "owner_configured_exclusions": len(owner_exclusions),
        "scans": [{"status": s.status, "new": s.new, "errors": s.errors, "deleted": s.deleted} for s in scans],
        "processing": processing,
        "control_found": control_found,
        "late_folder_indexed_before_exclusion": late_indexed_before,
        "checks": [{"check": r.check, "passed": r.passed, "detail": r.detail} for r in results],
        "passed": passed,
    }
    reports = LOCAL / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    out = reports / f"exclusion_check_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(json.dumps(report, indent=2))
    print(f"Report: {out}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
