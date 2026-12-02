"""Exclusion verification (D-043), shared by the automated test and the local run.

Checks (numbering from D-043):
  1 metadata   - no SQLite row for a path under an excluded folder
  2 processing - no excluded path or marker token reached extraction, chunking or embedding
  3 index      - no LanceDB row points into an excluded folder; marker tokens are not
                 found by full-text search or in stored chunk text
  4 search     - queries for the marker tokens and the marker filenames never return an excluded
                 file, in any result group, normal or broader (S6)
  6 logs       - no excluded path appears in the INFO-level log
Check 5 (exclusion added later) is exercised by the caller re-running checks 1 and 3.

Recorded texts are kept in memory only and never written to reports.
"""
from dataclasses import dataclass, field
import os
from pathlib import Path
import time
from typing import Any

from syami.infrastructure.database.db import get_connection, init_db


@dataclass
class CheckResult:
    check: str
    passed: bool
    detail: str


@dataclass
class ProcessingLog:
    paths: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)


class RecordingProcessor:
    def __init__(self, inner: Any, log: ProcessingLog):
        self._inner, self._log = inner, log

    def process(self, document_id, source_path):
        self._log.paths.append(str(source_path))
        return self._inner.process(document_id=document_id, source_path=source_path)


class RecordingChunker:
    def __init__(self, inner: Any, log: ProcessingLog):
        self._inner, self._log = inner, log

    def chunk(self, document):
        self._log.paths.append(str(document.source_path))
        chunks = self._inner.chunk(document)
        self._log.texts.extend(chunk.text for chunk in chunks)
        return chunks


class RecordingEmbedder:
    def __init__(self, inner: Any, log: ProcessingLog):
        self._inner, self._log = inner, log

    def embed_chunks(self, texts, *args, **kwargs):
        self._log.texts.extend(texts)
        return self._inner.embed_chunks(texts, *args, **kwargs)

    def embed_text(self, text):
        self._log.texts.append(text)
        return self._inner.embed_text(text)

    def embed_query(self, text):
        self._log.texts.append(text)
        return self._inner.embed_query(text)


def instrument_processors(service: Any, log: ProcessingLog) -> None:
    """Wrap a DocumentProcessingService's extractors so every extracted path is recorded.

    Uses the service's internal processor map; evaluation tooling only.
    """
    service._processors = {
        extension: RecordingProcessor(processor, log)
        for extension, processor in service._processors.items()
    }


def _normalize(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _under(path: str, folders: list[str]) -> bool:
    candidate = _normalize(path)
    for folder in folders:
        prefix = _normalize(folder).rstrip(os.sep) + os.sep
        if candidate == _normalize(folder) or candidate.startswith(prefix):
            return True
    return False


def add_directory_exclusions(db_path, folders: list[str]) -> None:
    init_db(db_path=db_path)
    connection = get_connection(db_path)
    try:
        for folder in folders:
            connection.execute(
                """
                INSERT OR IGNORE INTO user_exclusions (pattern, match_type, enabled, created_at)
                VALUES (?, 'directory', 1, ?)
                """,
                (str(Path(folder).resolve()), time.time()),
            )
        connection.commit()
    finally:
        connection.close()


def remove_directory_exclusions(db_path, folders: list[str]) -> None:
    connection = get_connection(db_path)
    try:
        for folder in folders:
            connection.execute(
                "DELETE FROM user_exclusions WHERE pattern = ? AND match_type = 'directory'",
                (str(Path(folder).resolve()),),
            )
        connection.commit()
    finally:
        connection.close()


def check_metadata(db_path, excluded: list[str]) -> CheckResult:
    connection = get_connection(db_path)
    try:
        paths = [row["path"] for row in connection.execute("SELECT path FROM documents")]
    finally:
        connection.close()
    leaked = [p for p in paths if _under(p, excluded)]
    return CheckResult("1 metadata", not leaked, f"{len(leaked)} of {len(paths)} rows under excluded folders")


def check_processing(log: ProcessingLog, excluded: list[str], markers: list[str]) -> CheckResult:
    leaked_paths = [p for p in log.paths if _under(p, excluded)]
    lowered = [m.lower() for m in markers]
    leaked_texts = sum(1 for text in log.texts if any(m in text.lower() for m in lowered))
    return CheckResult(
        "2 processing",
        not leaked_paths and leaked_texts == 0,
        f"{len(leaked_paths)} excluded paths and {leaked_texts} marker texts reached extraction/chunking/embedding "
        f"({len(log.paths)} path events, {len(log.texts)} texts recorded)",
    )


def check_index(db_path, vector_store: Any, excluded: list[str], markers: list[str]) -> CheckResult:
    """LanceDB rows carry no paths (D-016): each row's document id is resolved to its path in SQLite.

    A row whose id SQLite does not know cannot be shown to be outside the excluded folders, so it
    counts as a failure too.
    """
    connection = get_connection(db_path)
    try:
        paths = {row["id"]: row["path"] for row in connection.execute("SELECT id, path FROM documents")}
    finally:
        connection.close()
    leaked_sources = 0
    untraceable = 0
    marker_rows = 0
    rows_scanned = 0
    for table_name in ("documents", "chunks"):
        table = vector_store._get_table(table_name)
        if table is None:
            continue
        columns = ["document_id", "text"] if table_name == "chunks" else ["document_id"]
        data = table.search().select(columns).limit(None).to_arrow()
        ids = data.column("document_id").to_pylist()
        rows_scanned += len(ids)
        untraceable += sum(1 for i in ids if i not in paths)
        leaked_sources += sum(1 for i in ids if i in paths and _under(paths[i], excluded))
        if table_name == "chunks":
            lowered = [m.lower() for m in markers]
            marker_rows += sum(
                1 for text in data.column("text").to_pylist()
                if text and any(m in text.lower() for m in lowered)
            )
    fts_hits = sum(len(vector_store.search_chunks_lexical(marker, limit=10)) for marker in markers)
    passed = leaked_sources == 0 and untraceable == 0 and marker_rows == 0 and fts_hits == 0
    return CheckResult(
        "3 index",
        passed,
        f"{leaked_sources} rows belong to files in excluded folders, {untraceable} rows have no SQLite record, "
        f"{marker_rows} chunks contain markers, "
        f"{fts_hits} full-text hits for markers ({rows_scanned} rows scanned)",
    )


def check_search_results(coordinator: Any, excluded: list[str], markers: list[str],
                         marker_filenames: list[str]) -> CheckResult:
    """Check 4: every marker token, quoted marker and marker filename, searched normally and as a
    broader search, returns no file under an excluded folder and no text containing a marker."""
    queries = [*markers, *(f'"{m}"' for m in markers), *marker_filenames]
    leaked_files = 0
    marker_texts = 0
    lowered = [m.lower() for m in markers]
    for query in queries:
        for broader in (False, True):
            for result in coordinator.search(query, broader=broader).results:
                if result.document is None or _under(result.document.path, excluded):
                    leaked_files += 1
                texts = [p.text for p in result.passages] + [e.snippet or "" for e in result.evidence]
                marker_texts += sum(1 for t in texts if any(m in t.lower() for m in lowered))
    return CheckResult("4 search", leaked_files == 0 and marker_texts == 0,
                       f"{leaked_files} results in excluded folders, {marker_texts} result texts contain markers "
                       f"({len(queries)} queries, normal and broader)")


def check_logs(log_file: Path, excluded: list[str]) -> CheckResult:
    if not log_file.exists():
        return CheckResult("6 logs", True, "no log file written")
    content = log_file.read_text(encoding="utf-8", errors="replace")
    lowered = content.lower()
    leaked = [f for f in excluded if str(Path(f).resolve()).lower() in lowered or _normalize(f) in lowered]
    return CheckResult("6 logs", not leaked, f"{len(leaked)} excluded folders mentioned in the log")
