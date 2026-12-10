"""S8 (measured: pause took up to 4 s with the single publisher): when the lane must yield (a pause, a user turn),
the single publisher stops after the document it is reading; the rest of its claimed batch goes back to the
queue unchanged, without using an attempt."""
from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.infrastructure.database.db import get_connection
from tests.search_env import BagOfWordsEmbedder


def test_the_single_publisher_yields_between_documents(tmp_path):
    root = tmp_path / "files"
    root.mkdir()
    for number in range(6):
        (root / f"f{number}.txt").write_text(f"text {number}", encoding="utf-8")
    db = tmp_path / "data" / "syami.db"
    ensure_registry(db)
    index_directory(str(root), db_path=db, vector_store=active_store(db))
    embedder = BagOfWordsEmbedder()
    service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=embedder.count_tokens),
                                        embedder=embedder, db_path=db)  # type: ignore[arg-type]
    worker = DocumentProcessingWorker(processing_service=service, db_path=db, publisher="single")
    asked = []

    def will_yield():
        asked.append(True)
        return len(asked) >= 2  # a pause is requested while the second document is read

    stats = worker.run_once(batch_size=6, will_yield=will_yield)
    assert stats["completed"] == 2 and stats["released"] == 4
    connection = get_connection(db)
    try:
        rows = connection.execute("SELECT processing_status, attempt_count FROM documents ORDER BY id").fetchall()
    finally:
        connection.close()
    assert [r["processing_status"] for r in rows] == ["completed"] * 2 + ["pending"] * 4
    assert {r["attempt_count"] for r in rows} == {0}
    assert worker.run_once(batch_size=6)["completed"] == 4  # nothing was lost
