"""Measure chunk-level embedding reuse (S4 M3c) on synthetic documents with the real model.

For each format, a document is indexed, then edited ten times at different places, in three ways:
- a word replaced in one paragraph (the paragraph keeps its length);
- a sentence added to one paragraph (about 10 tokens more);
- a long passage added to one paragraph (about 60 tokens more).
Changing a paragraph's length can move later chunk boundaries in formats whose chunks merge several
paragraphs or lines (Markdown, Word). After each edit, the file is processed again. The script
reports the average number of texts embedded (changed chunks plus a changed filename) and reused,
and the average time to prepare the file with and without reuse.

Everything runs in a temporary folder with generated text; no user files are read.

    .venv\\Scripts\\python eval\\measure_embedding_reuse.py
"""
from pathlib import Path
import random
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from syami.application.documents.processing import DOCUMENT_COLUMNS, DocumentProcessingService, ReuseSource  # noqa: E402
from syami.application.documents.worker import DocumentProcessingWorker  # noqa: E402
from syami.application.index_registry import active_store, ensure_registry  # noqa: E402
from syami.application.indexing import index_directory  # noqa: E402
from syami.infrastructure.database.db import get_connection  # noqa: E402
from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder  # noqa: E402

VOCABULARY = ("the team reviewed quarterly budget forecast against actual spending and noted several "
              "variances in travel equipment training licences contractors while planning next steps for "
              "migration testing rollout documentation support onboarding risk mitigation schedule review "
              "meeting minutes decisions owners deadlines dependencies customers suppliers contract renewal "
              "inventory warehouse shipping delays quality audit findings corrective actions").split()


def sentence(rng: random.Random) -> str:
    words = rng.choices(VOCABULARY, k=rng.randint(8, 22))
    return " ".join(words).capitalize() + "."


def paragraph(rng: random.Random) -> str:
    return " ".join(sentence(rng) for _ in range(rng.randint(2, 6)))


def write(fmt: str, path: Path, paragraphs: list[str]) -> None:
    if fmt == "md":
        path.write_text("\n\n".join(paragraphs), encoding="utf-8")
    elif fmt == "docx":
        from docx import Document

        document = Document()
        for text in paragraphs:
            document.add_paragraph(text)
        document.save(str(path))
    elif fmt == "pptx":
        from pptx import Presentation
        from pptx.util import Inches

        deck = Presentation()
        for text in paragraphs:
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(5)).text_frame.text = text
        deck.save(str(path))


def measure(service, db, name: str) -> dict:
    connection = get_connection(db)
    try:
        document = connection.execute(f"SELECT {DOCUMENT_COLUMNS}, indexed_chunk_version, indexed_filename_version "
                                      "FROM documents WHERE filename = ?", (name,)).fetchone()
    finally:
        connection.close()
    store = active_store(db)
    started = time.perf_counter()
    with_reuse = service.prepare(document, ReuseSource(store, document["indexed_chunk_version"],
                                                       document["indexed_filename_version"]))
    reuse_seconds = time.perf_counter() - started
    started = time.perf_counter()
    service.prepare(document)
    full_seconds = time.perf_counter() - started
    return {"chunks": len(with_reuse.chunk_records), "embedded": with_reuse.embedded, "reused": with_reuse.reused,
            "reuse_s": reuse_seconds, "full_s": full_seconds}


def main() -> None:
    embedder = SentenceTransformerEmbedder()
    print(f"{'format':6} {'edit':16} {'chunks':>6} {'embedded':>8} {'reused':>6} {'with reuse':>10} {'without':>8}")
    for fmt, count in (("md", 120), ("docx", 120), ("pptx", 60)):
        rng = random.Random(7)
        paragraphs = [paragraph(rng) for _ in range(count)]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "files"
            root.mkdir()
            db = Path(folder) / "syami.db"
            ensure_registry(db)
            service = DocumentProcessingService(embedder=embedder, db_path=db)
            worker = DocumentProcessingWorker(processing_service=service, db_path=db)
            name = f"report.{fmt}"
            write(fmt, root / name, paragraphs)
            index_directory(str(root), db_path=db, vector_store=active_store(db))
            worker.run()
            edits = {
                "word replaced": lambda p: p.replace(p.split()[3], "renegotiated", 1),
                "sentence added": lambda p: p + " The supplier confirmed a revised delivery window.",
                "passage added": lambda p: p + " " + " ".join(sentence(rng) for _ in range(4)),
            }
            for edit_name, change in edits.items():
                results = []
                for position in range(5, count - 5, (count - 10) // 10)[:10]:
                    paragraphs[position] = change(paragraphs[position])
                    write(fmt, root / name, paragraphs)
                    index_directory(str(root), db_path=db, vector_store=active_store(db))
                    results.append(measure(service, db, name))
                    worker.run()  # record the edit so the next one starts from it
                mean = {key: sum(r[key] for r in results) / len(results) for key in results[0]}
                print(f"{fmt:6} {edit_name:16} {mean['chunks']:>6.0f} {mean['embedded']:>8.1f} {mean['reused']:>6.1f} "
                      f"{mean['reuse_s']:>9.2f}s {mean['full_s']:>7.2f}s")


if __name__ == "__main__":
    main()
