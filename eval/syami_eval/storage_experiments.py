"""S3b storage experiments E6 (lexical engine) and E7 (metadata execution), time-boxed (D-047).

Effort cap, fixed before the run:
- scales 10k, 50k and 100k chunks (250k dropped); one run;
- the product's current configuration: flat (exact) vector search, no ANN index;
- one matched tokenizer configuration: lower case, ASCII/diacritic folding, stop words kept, positions,
  English stemming (LanceDB Snowball English vs SQLite FTS5 porter);
- quality on the synthetic corpus with gated dev queries only (the test split is not scored here).
Anything not measured within the cap is reported as missing, not estimated.
"""
from collections.abc import Callable
import json
from pathlib import Path
import random
import re
import shutil
import sqlite3
import time
from typing import Any

from syami_eval.corpus import plan_corpus, relevance_for
from syami_eval.metrics import ndcg_at_k, recall_at_k, reciprocal_rank
from syami_eval.perf import latency_summary
from syami_eval.stats import paired_bootstrap_ci

TOKEN = re.compile(r"[a-z0-9]+")
FTS5_TOKENIZER = "porter unicode61 remove_diacritics 2"


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text.lower())


def folded(text: str) -> str:
    return " ".join(tokens(text))


def _dir_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _timed(fn: Callable[[], Any]) -> tuple[Any, float]:
    start = time.perf_counter()
    value = fn()
    return value, (time.perf_counter() - start) * 1000


# --- the two lexical engines over one (chunk_id, document_id, text) collection ------------------------------

class LanceLexical:
    name = "lancedb_fts"

    def __init__(self, directory: Path, rows: list[tuple[int, int, str]]):
        import lancedb
        import pyarrow as pa

        self.directory = directory
        self.table = lancedb.connect(str(directory)).create_table("chunks", data=pa.table({
            "chunk_id": [r[0] for r in rows], "document_id": [r[1] for r in rows], "text": [r[2] for r in rows]}))
        _, self.build_ms = _timed(lambda: self.table.create_fts_index(
            "text", with_position=True, stem=True, remove_stop_words=False, ascii_folding=True, lower_case=True))

    def index_bytes(self) -> int:
        return _dir_bytes(self.directory / "chunks.lance" / "_indices")

    def search(self, words: list[str], limit: int) -> list[int]:
        if not words:
            return []
        return [r["document_id"] for r in self.table.search(" ".join(words), query_type="fts")
                .select(["document_id"]).limit(limit).to_list()]

    def phrase(self, phrase: str, limit: int) -> list[int]:
        from lancedb.query import PhraseQuery

        return [r["chunk_id"] for r in self.table.search(PhraseQuery(folded(phrase), "text"), query_type="fts")
                .select(["chunk_id"]).limit(limit).to_list()]

    def add(self, rows: list[tuple[int, int, str]]) -> dict[str, float]:
        import pyarrow as pa

        _, add_ms = _timed(lambda: self.table.add(pa.table({
            "chunk_id": [r[0] for r in rows], "document_id": [r[1] for r in rows], "text": [r[2] for r in rows]})))
        _, optimize_ms = _timed(self.table.optimize)
        return {"write_ms": add_ms, "reindex_ms": optimize_ms}


class Fts5Lexical:
    name = "sqlite_fts5"

    def __init__(self, path: Path, rows: list[tuple[int, int, str]]):
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.execute(f"CREATE VIRTUAL TABLE chunks USING fts5(text, document_id UNINDEXED, "
                        f"tokenize='{FTS5_TOKENIZER}', detail=full)")

        def build() -> None:
            with self.db:
                self.db.executemany("INSERT INTO chunks(rowid, text, document_id) VALUES (?, ?, ?)",
                                    [(r[0], r[2], r[1]) for r in rows])
        _, self.build_ms = _timed(build)

    def index_bytes(self) -> int:
        size = self.db.execute("SELECT sum(length(block)) FROM chunks_data").fetchone()[0] or 0
        return int(size) + int(self.db.execute("SELECT sum(length(sz)) FROM chunks_docsize").fetchone()[0] or 0)

    def search(self, words: list[str], limit: int) -> list[int]:
        if not words:
            return []
        match = " OR ".join(f'"{w}"' for w in words)
        return [row[0] for row in self.db.execute(
            "SELECT document_id FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?", (match, limit))]

    def phrase(self, phrase: str, limit: int) -> list[int]:
        return [row[0] for row in self.db.execute(
            "SELECT rowid FROM chunks WHERE chunks MATCH ? ORDER BY bm25(chunks) LIMIT ?",
            (f'"{folded(phrase)}"', limit))]

    def add(self, rows: list[tuple[int, int, str]]) -> dict[str, float]:
        def write() -> None:
            with self.db:
                self.db.executemany("INSERT INTO chunks(rowid, text, document_id) VALUES (?, ?, ?)",
                                    [(r[0], r[2], r[1]) for r in rows])
        _, write_ms = _timed(write)
        return {"write_ms": write_ms, "reindex_ms": 0.0}

    def close(self) -> None:
        self.db.close()


# --- E6 quality on the synthetic corpus -----------------------------------------------------------------------

def corpus_rows() -> tuple[list[tuple[int, int, str]], list, dict[int, str]]:
    docs = plan_corpus()
    rows, names = [], {}
    for number, d in enumerate(docs):
        names[number] = d.doc_id
        for paragraph in [d.title] + d.paragraphs:
            rows.append((len(rows), number, paragraph))
    return rows, docs, names


def _max_p(document_ids: list[int], limit: int) -> list[int]:
    ranked: list[int] = []
    for doc in document_ids:  # chunk hits arrive best first; keep each document's best chunk (MaxP)
        if doc not in ranked:
            ranked.append(doc)
    return ranked[:limit]


def e6_quality(work: Path, gold_dev: list[dict[str, Any]]) -> dict[str, Any]:
    rows, docs, names = corpus_rows()
    by_id = {d.doc_id: d for d in docs}
    engines = [LanceLexical(work / "corpus_lance", rows), Fts5Lexical(work / "corpus.sqlite", rows)]
    per_engine: dict[str, dict[str, dict[str, float]]] = {}
    for engine in engines:
        scores = {}
        for record in gold_dev:
            hits = [names[i] for i in _max_p(engine.search(tokens(record["query"]), 500), 50)]
            relevance = relevance_for(by_id[record["target"]], docs)
            scores[record["query_id"]] = {"ndcg@10": ndcg_at_k(hits, relevance, 10),
                                          "mrr@10": reciprocal_rank(hits, record["target"], 10),
                                          "recall@50": recall_at_k(hits, relevance, 50)}
        per_engine[engine.name] = scores

    # Phrase candidates: every planted phrase must reach every chunk that contains it (before verification).
    text_by_chunk = {r[0]: folded(r[2]) for r in rows}
    phrases = sorted({d.phrase for d in docs})
    phrase_stats = {}
    for engine in engines:
        found = expected = candidates = verified = 0
        for phrase in phrases:
            truth = {cid for cid, text in text_by_chunk.items() if f" {folded(phrase)} " in f" {text} "}
            got = set(engine.phrase(phrase, 1000))
            found += len(truth & got)
            expected += len(truth)
            candidates += len(got)
            verified += sum(1 for cid in got if f" {folded(phrase)} " in f" {text_by_chunk[cid]} ")
        phrase_stats[engine.name] = {"phrases": len(phrases), "candidate_recall": found / expected,
                                     "precision_before_verification": verified / candidates if candidates else 1.0,
                                     "precision_after_verification": 1.0}
    if hasattr(engines[1], "close"):
        engines[1].close()

    summary: dict[str, Any] = {"queries": len(gold_dev), "phrases": phrase_stats, "engines": {}}
    a, b = (per_engine[e.name] for e in engines)
    for metric in ("ndcg@10", "mrr@10", "recall@50"):
        for engine in engines:
            values = [per_engine[engine.name][q][metric] for q in a]
            summary["engines"].setdefault(engine.name, {})[metric] = sum(values) / len(values)
        mean, lower, upper = paired_bootstrap_ci([b[q][metric] - a[q][metric] for q in a], seed=20261201)
        summary.setdefault("fts5_minus_lance", {})[metric] = {"mean": mean, "ci95": [lower, upper]}
    return summary


# --- scale data: E6 latency and cost, E7 strategies ------------------------------------------------------------

def _scale_table(work: Path, n: int):
    from syami_eval.scale_data import generate_chunks_table

    directory = work / f"scale_{n}"
    if directory.exists():
        shutil.rmtree(directory)
    return generate_chunks_table(directory, n)


def e6_scale(work: Path, n: int, query_words: list[list[str]], phrases: list[str]) -> dict[str, Any]:
    table = _scale_table(work, n)
    data = table.to_arrow().select(["document_id", "text"]).to_pydict()
    rows = [(i, d, t) for i, (d, t) in enumerate(zip(data["document_id"], data["text"]))]
    out = {}
    for engine in (LanceLexical(work / f"lex_lance_{n}", rows), Fts5Lexical(work / f"lex_{n}.sqlite", rows)):
        engine.search(query_words[0], 50)  # warm
        latencies = [_timed(lambda w=w: engine.search(w, 50))[1] for w in query_words]
        phrase_latencies = [_timed(lambda p=p: engine.phrase(p, 200))[1] for p in phrases]
        next_doc = max(data["document_id"]) + 1
        update = engine.add([(n + i, next_doc, rows[i][2]) for i in range(20)])  # one 20-chunk document
        out[engine.name] = {"build_ms": engine.build_ms, "index_mb": engine.index_bytes() / 2**20,
                            "query": latency_summary(latencies), "phrase": latency_summary(phrase_latencies),
                            "one_document_update": update}
        if isinstance(engine, Fts5Lexical):
            engine.close()
    return out


def e7_scale(work: Path, n: int, seed: int = 7, queries: int = 20, k: int = 50) -> dict[str, Any]:
    import numpy as np

    import lancedb

    table = lancedb.connect(str(work / f"scale_{n}")).open_table("chunks")
    meta = table.to_arrow().select(["document_id", "created_at", "extension", "folder_id"]).to_pydict()
    documents: dict[int, tuple[float, str, int]] = {}
    for doc, created, ext, folder in zip(meta["document_id"], meta["created_at"], meta["extension"], meta["folder_id"]):
        documents[doc] = (created, ext, folder)
    sqlite = sqlite3.connect(":memory:")  # the authoritative metadata store's role
    sqlite.execute("CREATE TABLE files(id INTEGER PRIMARY KEY, created REAL, ext TEXT, folder INTEGER)")
    sqlite.executemany("INSERT INTO files VALUES (?, ?, ?, ?)", [(d, *v) for d, v in documents.items()])
    sqlite.execute("CREATE INDEX files_created ON files(created)")
    created_sorted = sorted(v[0] for v in documents.values())
    rng = np.random.default_rng(seed)
    vectors = rng.standard_normal((queries, 384)).astype("float32")
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)

    def run(vector, where: str | None, limit: int) -> list[dict]:
        builder = table.search(vector).select(["document_id", "created_at"]).limit(limit)
        if where:
            builder = builder.where(where, prefilter=True)
        return builder.to_list()

    run(vectors[0], None, k)  # warm
    result: dict[str, Any] = {"documents": len(documents), "selectivity": {}}
    for selectivity in (0.5, 0.1, 0.01, 0.001):
        threshold = created_sorted[max(0, int(len(created_sorted) * (1 - selectivity)) - 1)]
        cell: dict[str, Any] = {}
        copied, truth = [], []
        for v in vectors:
            hits, ms = _timed(lambda v=v: run(v, f"created_at >= {threshold!r}", k))
            copied.append(ms)
            truth.append(hits)
        satisfied = all(h["created_at"] >= threshold for hits in truth for h in hits)
        cell["copied_columns"] = {"latency": latency_summary(copied), "hard_satisfaction": satisfied, "recall": 1.0}
        id_latency, id_recall, id_ok = [], [], True
        for v, exact in zip(vectors, truth):
            def by_ids(v=v):
                ids = [r[0] for r in sqlite.execute("SELECT id FROM files WHERE created >= ?", (threshold,))]
                return run(v, f"document_id IN ({','.join(map(str, ids))})", k), len(ids)
            (hits, id_count), ms = _timed(by_ids)
            id_latency.append(ms)
            id_ok &= all(h["created_at"] >= threshold for h in hits)
            id_recall.append(len({(h["document_id"], h["_distance"]) for h in hits} &
                                 {(h["document_id"], h["_distance"]) for h in exact}) / max(1, len(exact)))
        cell["id_set"] = {"ids": id_count, "latency": latency_summary(id_latency), "hard_satisfaction": id_ok,
                          "recall": sum(id_recall) / len(id_recall)}
        check_latency, check_recall = [], []
        for v, exact in zip(vectors, truth):
            hits, ms = _timed(lambda v=v: [h for h in run(v, None, 4 * k) if h["created_at"] >= threshold][:k])
            check_latency.append(ms)
            check_recall.append(len({h["_distance"] for h in hits} & {h["_distance"] for h in exact}) / max(1, len(exact)))
        cell["retrieve_then_check_4k"] = {"latency": latency_summary(check_latency),
                                          "recall": sum(check_recall) / len(check_recall),
                                          "note": "soft and strict-preferred only; never for hard constraints"}
        result["selectivity"][str(selectivity)] = cell

    # P-007 hybrid: type copied, folder resolved to an id set in SQLite (one folder of 200 = 0.5 %).
    hybrid = []
    for v in vectors:
        def combined(v=v):
            ids = [r[0] for r in sqlite.execute("SELECT id FROM files WHERE folder = ?", (3,))]
            return run(v, f"extension = '.pdf' AND document_id IN ({','.join(map(str, ids))})", k)
        hits, ms = _timed(combined)
        hybrid.append(ms)
    result["p007_hybrid_type_plus_folder"] = {"latency": latency_summary(hybrid)}

    # Write cost: a rename that changes the extension rewrites the copied column on one document's chunks;
    # a move (folder change) costs no LanceDB write under P-007 because folders are not copied.
    target = next(iter(documents))
    _, update_ms = _timed(lambda: table.update(where=f"document_id = {target}", values={"extension": ".md"}))
    columns = table.to_arrow().select(["extension", "created_at", "modified_at", "size"])
    result["write_cost"] = {"rename_with_type_change_ms": update_ms, "move_lancedb_writes": 0,
                            "copied_columns_mb": columns.nbytes / 2**20}
    sqlite.close()
    return result


def run_all(work: Path, gold_dev: list[dict[str, Any]], scales=(10_000, 50_000, 100_000)) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    report: dict[str, Any] = {"cap": __doc__.split("Effort cap, fixed before the run:")[1].strip(),
                              "e6_quality": e6_quality(work, gold_dev), "scales": {}}
    picker = random.Random(20261201)
    query_words = [tokens(r["query"]) for r in picker.sample(gold_dev, min(100, len(gold_dev)))]
    from syami_eval.scale_data import SENTENCES
    phrases = [" ".join(s.split()[1:4]) for s in picker.sample(SENTENCES, 30)]
    for n in scales:
        report["scales"][str(n)] = {"e6": e6_scale(work, n, query_words, phrases), "e7": e7_scale(work, n)}
    report["wall_clock_s"] = time.perf_counter() - started
    return report


def gated_dev(eval_dir: Path) -> list[dict[str, Any]]:
    from syami_eval.frozen_gold import load_gold

    return [r for r in load_gold(eval_dir, split="dev") if r["query"].strip()]


