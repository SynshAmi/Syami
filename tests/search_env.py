"""A small indexed corpus for S6 search tests: real SQLite, real LanceDB, real processing, and a
deterministic bag-of-words embedder (texts sharing words have close vectors)."""
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
from pathlib import Path
import re

import numpy as np

from syami.application.documents.chunker import DocumentChunker
from syami.application.documents.processing import DocumentProcessingService
from syami.application.documents.names import publish_name_rows
from syami.application.documents.worker import DocumentProcessingWorker
from syami.application.index_registry import active_store, ensure_registry
from syami.application.indexing import index_directory
from syami.application.search.execution import SearchCoordinator
from syami.application.search.planning import QueryPlanner
from syami.infrastructure.database.db import get_connection
from syami.infrastructure.vector.schema import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL_ID
from syami_eval.corpus import _set_times

REFERENCE = datetime(2026, 12, 2, 12, 0).astimezone()  # a Wednesday


class BagOfWordsEmbedder:
    model_id = EMBEDDING_MODEL_ID

    def __init__(self, fail: BaseException | None = None):
        self.fail = fail
        self.queries: list[str] = []

    def count_tokens(self, text):
        return len(text.split())

    def embed_text(self, text):
        vector = np.zeros(EMBEDDING_DIMENSIONS, dtype="float32")
        for word in re.findall(r"\w+", text.lower()):
            vector[int(hashlib.sha256(word.encode()).hexdigest()[:8], 16) % EMBEDDING_DIMENSIONS] += 1.0
        if not vector.any():
            vector[0] = 1.0
        return (vector / np.linalg.norm(vector)).tolist()

    def embed_chunks(self, texts):
        return [self.embed_text(t) for t in texts]

    def embed_query(self, text):
        self.queries.append(text)
        if self.fail is not None:
            raise self.fail
        return self.embed_text(text)


@dataclass
class SearchEnv:
    root: Path
    db: Path
    ids: dict[str, int] = field(default_factory=dict)
    embedder: BagOfWordsEmbedder = field(default_factory=BagOfWordsEmbedder)

    def write(self, relative: str, text: str | bytes, created: datetime | None = None,
              modified: datetime | None = None) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            path.write_bytes(text)
        else:
            path.write_text(text, encoding="utf-8")
        if created or modified:
            _set_times(path, created or modified or REFERENCE, modified or created or REFERENCE)
        return path

    def index(self) -> None:
        ensure_registry(self.db)
        index_directory(str(self.root), db_path=self.db, vector_store=active_store(self.db))
        service = DocumentProcessingService(chunker=DocumentChunker(count_tokens=self.embedder.count_tokens),
                                            embedder=self.embedder, db_path=self.db)  # type: ignore[arg-type]
        DocumentProcessingWorker(processing_service=service, db_path=self.db).run(batch_size=100)
        store = active_store(self.db)
        assert store is not None
        publish_name_rows(self.db, store, self.embedder)  # as the indexing cycle does after processing (D-122)
        store.optimize()
        connection = get_connection(self.db)
        try:
            self.ids = {Path(row["display_path"]).relative_to(self.root).as_posix(): row["id"]
                        for row in connection.execute("SELECT id, display_path FROM documents WHERE deleted_at IS NULL")}
        finally:
            connection.close()

    def coordinator(self, **options) -> SearchCoordinator:
        options.setdefault("embedder", self.embedder)
        return SearchCoordinator(self.db, QueryPlanner(REFERENCE), **options)

    def search(self, query: str, **kwargs):
        return self.coordinator().search(query, **kwargs)

    def sql(self, statement: str, *args) -> None:
        connection = get_connection(self.db)
        try:
            connection.execute(statement, args)
            connection.commit()
        finally:
            connection.close()

    def names(self, response) -> list[str]:
        by_id = {v: k for k, v in self.ids.items()}
        return [by_id[r.document_id] for r in response.results]
