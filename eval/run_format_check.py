"""S7b format check (D-058): every supported format through the real pipeline.

Builds one file per format (tests/format_fixtures.py, each with a word no other file contains),
plus password-protected, damaged, empty and Office lock files, into eval/local/format_check/.
Then:
- scans the folder;
- processes it as the scheduler does: extraction in the isolated child process (time limit),
  the real embedding model loaded offline (D-057);
- searches each file's word with SearchCoordinator and checks the file is the top result.

Prints a per-format table and writes it to eval/local/reports/ (git-ignored). Exit code 1 if any
check fails. Nothing outside eval/local/ is read or written.
"""
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from syami.application.documents.processing import DocumentProcessingService  # noqa: E402
from syami.application.documents.worker import DocumentProcessingWorker  # noqa: E402
from syami.application.index_registry import active_store, ensure_registry  # noqa: E402
from syami.application.indexing import index_directory  # noqa: E402
from syami.application.search.execution import SearchCoordinator  # noqa: E402
from syami.infrastructure.database.db import get_connection  # noqa: E402
from syami.infrastructure.documents.isolation import IsolatedExtractor  # noqa: E402
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder  # noqa: E402
from tests import format_fixtures as F  # noqa: E402

WORK = HERE / "local" / "format_check"
REPORTS = HERE / "local" / "reports"


def build(files: Path, scratch: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Files with their unique word, and files with the state they must end in."""
    files.mkdir(parents=True)
    scratch.mkdir(parents=True)
    tokens: dict[str, str] = {}

    def sheet(token):
        return {"Data": [["Item", "Note"], ["row", f"{token} entry"]]}

    for name, writer in (("book.xlsx", F.write_xlsx), ("legacy.xls", F.write_xls), ("sheet.ods", F.write_ods)):
        token = name.split(".")[1] + "uniqword"
        writer(files / name, sheet(token))
        tokens[name] = token
    for extension in (".xlsm", ".xltx", ".xltm"):
        token = extension[1:] + "uniqword"
        F.retype(F.write_xlsx(scratch / f"b{extension}.xlsx", sheet(token)), files / f"book{extension}")
        tokens[f"book{extension}"] = token
    for extension in (".csv", ".tsv"):
        token = extension[1:] + "uniqword"
        F.write_csv(files / f"data{extension}", [["item", "note"], ["row", f"{token} entry"]],
                    delimiter="\t" if extension == ".tsv" else ",")
        tokens[f"data{extension}"] = token
    for extension in (".docx", ".docm", ".dotx", ".dotm"):
        token = extension[1:] + "uniqword"
        base = F.write_docx(scratch / f"w{extension}.docx", f"Word body with {token}")
        if extension == ".docx":
            shutil.copy(base, files / "word.docx")
        else:
            F.retype(base, files / f"word{extension}")
        tokens[f"word{extension}"] = token
    for extension in (".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm"):
        token = extension[1:] + "uniqword"
        base = F.write_pptx(scratch / f"p{extension}.pptx", f"Slide about {token}")
        if extension == ".pptx":
            shutil.copy(base, files / "deck.pptx")
        else:
            F.retype(base, files / f"deck{extension}")
        tokens[f"deck{extension}"] = token
    F.write_odt(files / "notes.odt")
    tokens["notes.odt"] = "narwhalgain"
    shutil.copy(files / "notes.odt", files / "template.ott")
    tokens["template.ott"] = "narwhalgain"
    F.write_odp(files / "talk.odp")
    tokens["talk.odp"] = "quolltimeout"
    shutil.copy(files / "talk.odp", files / "template.otp")
    tokens["template.otp"] = "quolltimeout"
    F.write_epub(files / "owls.epub")
    tokens["owls.epub"] = "tawnyquill"
    for extension in (".srt", ".vtt", ".bib", ".rmd", ".qmd", ".org", ".cu", ".tf", ".proto", ".sol"):
        token = extension[1:] + "uniqword"
        (files / f"text{extension}").write_text(f"first line\n{token} second line\n", encoding="utf-8")
        tokens[f"text{extension}"] = token

    expected: dict[str, str] = {}
    for name in ("password_protected.xlsx", "password_protected.docx", "password_protected.pptx"):
        shutil.copy(F.ENCRYPTED / name, files / name)
        expected[name] = "metadata_only:encrypted"
    (files / "empty.xlsx").write_bytes(b"")
    expected["empty.xlsx"] = "failed:extraction_failed"
    (files / "damaged.ods").write_bytes((files / "sheet.ods").read_bytes()[:200])
    expected["damaged.ods"] = "failed:extraction_failed"
    F.write_epub(files / "drm.epub", rights=True)
    expected["drm.epub"] = "metadata_only:encrypted"
    (files / "binary.csv").write_bytes(b"\x00\x01\x02" * 100)
    expected["binary.csv"] = "metadata_only:undecodable"
    for name in ("~$ook.xlsx", "~$rd.docx", ".~lock.notes.odt#"):
        (files / name).write_bytes(b"\x08Somebody" + b"\x00" * 150)
        expected[name] = "excluded"
    return tokens, expected


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    files, db = WORK / "files", WORK / "syami.db"
    tokens, expected = build(files, WORK / "scratch")
    started = time.perf_counter()
    ensure_registry(db)
    report = index_directory(str(files), db_path=db, vector_store=active_store(db))
    embedder = SentenceTransformerEmbedder()  # offline: the local cache only (D-057)
    extractor = IsolatedExtractor()
    try:
        service = DocumentProcessingService(embedder=embedder, db_path=db, isolated_extractor=extractor)
        stats = DocumentProcessingWorker(processing_service=service, db_path=db).run(batch_size=50)
    finally:
        extractor.close()
    indexed_seconds = time.perf_counter() - started

    connection = get_connection(db)
    try:
        rows = {row["filename"]: dict(row) for row in connection.execute("SELECT * FROM documents WHERE deleted_at IS NULL")}
    finally:
        connection.close()
    coordinator = SearchCoordinator(db, embedder=embedder)
    results, failures = [], []
    for name, token in sorted(tokens.items()):
        row = rows.get(name)
        state = f"{row['processing_status']}:{row['content_state']}" if row else "missing"
        response = coordinator.search(token)
        names = [r.document.filename for r in response.results if r.document]
        same_token = {n for n, t in tokens.items() if t == token}
        ok = state == "completed:content_indexed" and bool(names) and names[0] in same_token
        results.append({"file": name, "state": state, "top": names[:2], "ok": ok})
        if not ok:
            failures.append(name)
    for name, want in sorted(expected.items()):
        row = rows.get(name)
        if want == "excluded":
            got = "excluded" if row is None else "present"
        elif want.startswith("failed"):
            # Retried under P-010; listed as metadata-only meanwhile (E12 graceful failure).
            got = f"{row['processing_status']}:{row['content_state_reason']}" if row and row["content_state"] == "metadata_only" else "missing"
        else:
            got = f"{row['content_state']}:{row['content_state_reason']}" if row else "missing"
        ok = got == want
        results.append({"file": name, "state": got, "expected": want, "ok": ok})
        if not ok:
            failures.append(name)

    for item in results:
        print(f"{'ok ' if item['ok'] else 'BAD'} {item['file']:28} {item['state']:32} {item.get('top', item.get('expected'))}")
    summary = {"generated": datetime.now().isoformat(timespec="seconds"), "files": len(tokens) + len(expected),
               "excluded": report.excluded, "processing": stats, "seconds": round(indexed_seconds, 1), "failures": failures,
               "results": results, "passed": not failures}
    REPORTS.mkdir(parents=True, exist_ok=True)
    out = REPORTS / f"format_check_{datetime.now():%Y%m%d_%H%M%S}.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(results) - len(failures)}/{len(results)} checks passed in {indexed_seconds:.1f} s; report: {out}")
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
