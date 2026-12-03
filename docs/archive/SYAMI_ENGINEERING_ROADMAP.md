# Syami Engineering Roadmap

> **Document status (added 2026-11-30): supporting research, non-binding.**
> This roadmap is kept as written on 2026-11-11 and is not maintained. Binding documents are [PRINCIPLES.md](../PRINCIPLES.md), [QUERY_ARCHITECTURE.md](../QUERY_ARCHITECTURE.md) and [IMPLEMENTATION_PLAN.md](../IMPLEMENTATION_PLAN.md); decisions and evidence are in [results.md](../results.md). Where this roadmap and a binding document disagree, the binding document wins. Its measurements were taken with temporary scripts and are **not** established evidence until re-measured under the project harness (see results.md, "Unverified observations").
>
> **Errata** (the text below is left unchanged):
>
> 1. §3.2 and R4 say the production planner has 29 unit tests. It has **27**.
> 2. G4 describes a copy as "detected as a move". The reproduced behaviour is an identity swap: when the copy's name sorts first, the original's id, status and vectors move to the copy, and the original is re-inserted as new. Copies are not collapsed.
> 3. G14 says `st_ctime` is deprecated on Windows with a warning. On Python 3.12.10 no warning is emitted and `st_ctime` equals `st_birthtime`. The documentation deprecation still applies.
> 4. Missed: rename sync rewrites `title` but never recomputes `title_vector`, and writes `document_type` from the extension (`md`, `txt`) while processing writes `text`. Both are fixed in S4 (D-028).
> 5. R2.2 and §9.3 ("one delete for all ids, then one add") and §9.3 item 4 (a retention of minutes) conflict with the safe-failure requirement. Binding rule: write new data before retiring old, with a version-retention floor (D-016).
> 6. §10.6 / R10.6 (automatic LanceDB rebuild on any open or count failure) conflicts with the safe-failure requirement: a single failure is not proof of corruption (D-020).
> 7. R9 names `qwen3.5:4b` as the starting model and describes a non-blocking assist. No model is selected (D-024), and clarification is asked before searching (D-009).
> 8. R7 proposes a resident local server. V1 uses an interactive CLI plus one-shot `--json`, with no server (D-021).
> 9. §11–§12 thresholds and targets are proposals only; binding gates are pre-registered in results.md.
> 10. The format lists here (PDF, DOCX, PPTX, TXT, Markdown) describe 2026-11-11. The content-indexed formats are now those of QUERY_ARCHITECTURE §10 (D-051, D-058).
> 10. Several roadmap recommendations are superseded by later decisions: date default (D-011), last-week handling (D-010), hard quotes (D-007), operators (D-008), result groups (D-014). See results.md for each.

| | |
|---|---|
| Status | Research and planning document. No application code, tests or existing documents were changed to produce it. |
| Baseline | Branch `master`, commit `2e45aff`, inspected 2026-11-11 |
| Supersedes | Nothing. `IMPLEMENTATION_PLAN.md` and `QUERY_ARCHITECTURE.md` remain in force except where a decision record in §12 proposes a change. Each such change needs approval (§18). |
| Measurement machine | Lenovo 83DV, Intel i5-13450HX (10 cores / 16 threads), 23.7 GB RAM, NVIDIA RTX 4050 Laptop (6 GB VRAM), Windows 11, Python 3.12.10 |

## How to read the evidence labels

Every non-trivial claim carries one of these labels.

| Label | Meaning |
|---|---|
| **[Repo]** | Read directly from the Syami source, tests, docs or local data at the baseline commit. |
| **[Measured]** | Result of a benchmark or reproduction run for this document on the measurement machine. Scripts lived outside the repository. Each number is a single-machine, single-run observation. |
| **[External]** | Finding from a paper, official documentation or model card, with a reference in §19. |
| **[Recommendation]** | Engineering judgement of this document. |
| **[Hypothesis]** | Plausible but untested. |
| **[Experiment]** | A decision that must wait for a named experiment (catalogued in §11.8). |
| **[Target]** | A proposed performance or quality target. Not a measured guarantee. |

---

## 1. Executive Summary

Syami has a sound architecture on paper and a working ingestion pipeline, but search does not exist yet. Phases 0–2 of the implementation plan are complete, Phase 3 is partly complete, and Phases 4–8 (ranking, execution, evidence, interface, evaluation) have not been started **[Repo]**. There is no command, entry point or UI that runs a search.

The five findings that most change the plan:

1. **The LanceDB write path will fill the disk.** Writing 300 small documents through the existing `LanceDBVectorStore.replace_document` used 569 MB in 5,282 files for 8.8 MB of vectors, and per-document write time doubled over the run. Compacting with version cleanup reduced it to 10.3 MB **[Measured]**. The store never requests version cleanup **[Repo]**. This must be fixed before any large indexing run.
2. **Three data-loss paths exist in ingestion.** A transient failure to open a LanceDB table leads to the table being recreated with `mode="overwrite"`; an unreadable directory is silently skipped and every document under it is then deleted from the index; a copied file is treated as a move **[Repo]**. Details in §5.1.
3. **The deterministic planner has defects the 60-query benchmark did not detect.** A stale-offset bug corrupts topical text ("presentation slides about system design" becomes "slides abou em design"), apostrophes are parsed as quotation marks, and ordinary words such as "word", "text" and "latest" trigger file-type predicates or recent-files mode **[Measured]**. The benchmark scored two corrupted plans as correct because its scorer barely checks topical text **[Repo]**.
4. **About 2 seconds of the reported 6.3-second LLM latency is a Windows name-resolution delay, not inference.** A request to `http://localhost:11434` takes 2,055 ms before any work starts; the same request to `http://127.0.0.1:11434` takes 16 ms. Server-side time for the benchmarked prompt is about 3.5 s, and about 0.73 s for a three-field output **[Measured]**.
5. **The benchmark does not show that either planner is better than the other.** Experimental-deterministic versus grounded-LLM differ on 14 queries, 8 one way and 6 the other (exact McNemar p ≈ 0.79). The experimental planner's gain over production is real: 6 fixes, 0 regressions (p ≈ 0.03) **[Measured from the stored results]**.

Recommended direction **[Recommendation]**:

- Keep the local-first, SQLite-authoritative, LanceDB-derived design. The measurements support it at the expected scale: at 100,000 chunks, exact vector search takes 97 ms p50 and full-text search 8 ms p50.
- Keep the deterministic planner as the only always-on query interpreter. Rebuild its extraction step around non-overlapping spans, promote the experimental fixes, and stop deleting words from topical text when a predicate is uncertain.
- Keep LLM query interpretation out of V1's default path. Preserve it as an optional, conditional, non-blocking assist behind an experiment gate (§6.7). Do not adopt LangChain or LangGraph.
- Build the evaluation harness before ranking is tuned, not after the interface as the current plan orders it.
- Insert two new phases ahead of ranking: an engineering baseline with data-safety fixes, and a rewrite of the vector-store write path.
- Treat cold start as a product problem: importing the embedding stack and loading the model takes about 12 s **[Measured]**. V1 needs a resident process, and an ONNX runtime path should be evaluated.

The roadmap in §14 has eleven phases, R0 to R10. R0–R2 are corrective, R3 builds evaluation, R4–R7 deliver search, R8 is evidence-gated quality work, R9 is the optional LLM assist, and R10 is productization and release.

---

## 2. Syami Product Vision and Engineering Principles

### 2.1 Product statement

Syami finds a file on the user's own machine from whatever the user remembers about it: a name, a phrase, the subject, the type, roughly when it was touched, or a mixture, some of which may be wrong. The primary output is a ranked list of files with evidence for each. It is a known-item retrieval system first and a question-answering system only later, if ever.

### 2.2 Principles

These are carried forward from the existing documents. This roadmap does not relax any of them.

| # | Principle | Practical consequence |
|---|---|---|
| P1 | Local-first and private | No document content, query text or telemetry leaves the machine. Network use is limited to an explicit, user-initiated model download. |
| P2 | SQLite is authoritative for identity and lifecycle | LanceDB can always be rebuilt from SQLite plus the files. Nothing is stored only in LanceDB. |
| P3 | LanceDB is a derived retrieval store | Its contents are projections. Its loss is an inconvenience, not data loss. |
| P4 | Layered responsibilities | Domain has no I/O. Application orchestrates. Infrastructure talks to SQLite, LanceDB, the filesystem and models. |
| P5 | Results are files, with evidence | Every result can say why it appeared, using only retrieved data. |
| P6 | Retrieval correctness does not depend on generation | No generated text participates in ranking. An LLM, if present, may only shape the query plan, and only within validated bounds. |
| P7 | Uncertain intent never becomes a hard constraint | Only explicit restriction ("only PDFs") filters. Everything else ranks. |
| P8 | Independent testability | Planner, ranking and evidence are pure. Infrastructure is injectable. |
| P9 | No speculative abstraction or dependency | A dependency is added only when a measured need exists. |

### 2.3 One principle made explicit

**P10. Asymmetric caution in interpretation [Recommendation].** Removing a word from the retrieval text or adding a constraint can hide the target file. Leaving an extra word in the retrieval text costs almost nothing, because BM25 down-weights common terms and dense encoders tolerate filler. When the planner is unsure whether a word is a clue about the container or part of the topic, it keeps the word in the topical text and emits at most a soft predicate. P7 already implies this; the current planner violates it (§5.3).

---

## 3. Current-State Repository Audit

### 3.1 Inventory **[Repo]**

42 tracked files. About 5,000 lines of Python under `src/syami`, 2,200 lines of tests, three documents, and a `scratch/` directory holding the planner benchmark.

| Area | Files | State |
|---|---|---|
| Domain | `domain/document.py`, `domain/search.py` | Complete for current needs. |
| Scan and identity | `application/indexing.py`, `infrastructure/filesystem/{scanner,hasher}.py`, `application/exclusion/policy.py` | Works. Correctness defects (§5.1). |
| Extraction | `infrastructure/documents/{pdf,docx,pptx,text}_processor.py` | Works for text-bearing PDF, DOCX, PPTX, TXT, MD. |
| Chunking | `application/documents/chunker.py` | Works. Character-based. |
| Embedding | `infrastructure/embedding/embedder.py` | Works. `all-MiniLM-L6-v2`, 384-d, normalized. |
| Processing lifecycle | `application/documents/{processing,worker,scheduler}.py` | Works on the happy path. No crash recovery. |
| SQLite | `infrastructure/database/db.py` | Schema, identity keys, lookups, metadata candidates. |
| LanceDB | `infrastructure/vector/lancedb_store.py` | Write, delete, metadata update, four search methods. |
| Planner | `application/search/planning.py` | Production deterministic planner. |
| Experiments | `application/search/{experimental_planning,llm_planning}.py`, `scratch/*` | Not promoted. |
| Ranking, execution, evidence, interface | none | Not started. |

### 3.2 Status against `IMPLEMENTATION_PLAN.md` **[Repo]**

| Plan phase | Status | Notes |
|---|---|---|
| 0 Contracts | Complete | `domain/search.py` has plan, probe, predicate, candidate, evidence and result types. |
| 1 SQLite identity and metadata | Complete | Keys, indexes, lookups, hydration, `get_metadata_candidates`. |
| 2 Deterministic planning | Complete, with defects | 29 unit tests pass. Defects in §5.3. |
| 3 LanceDB retrieval infrastructure | Partial | Done: 3.1 search with filter passthrough, 3.2, 3.3, 3.5, 3.6. Missing: 3.4 filter projections (no modified time, created time or size in LanceDB), and the "safe construction" of filters required by 3.1 (callers pass raw strings). |
| 4 Ranking | Not started | No `ranking.py`. |
| 5 Execution | Not started | No `execution.py`. |
| 6 Evidence and degradation | Not started | |
| 7 Interface | Not started | No CLI, no entry point, no composition root. |
| 8 Retrieval evaluation | Not started | Only planner-level evaluation exists. |

### 3.3 Tests **[Measured]**

| Suite | Result |
|---|---|
| `tests/unit` via `unittest discover` | 55 pass. `test_grounding_validator.py` fails to import because it needs `pytest`, which is not installed. |
| `test_grounding_validator.py` with `pytest` stubbed | All 24 functions pass. |
| `tests/integration` | 10 pass in 57 s. The embedding model is reloaded in every `setUp`. |

There is no test for chunking, extraction, the worker, the scheduler, the exclusion policy, deletion reconciliation, or any failure path.

### 3.4 Local data and environment **[Measured]**

- `data/syami.db`: 16 documents (11 completed, 5 unsupported), one scan. It predates Phase 1 and has no identity-key columns until `init_db` runs again. Journal mode `delete`, `user_version` 0.
- `data/lancedb`: 11 document rows and 681 chunk rows in 3.6 MB; 27 and 33 table versions. Full-text indexes on `title` and `text`. No vector index. Vectors are `fixed_size_list<float32>[384]`.
- Chunk lengths: minimum 8, median 523, 90th percentile 993, maximum 1,500 characters. One document owns 512 of the 681 chunks.
- Installed stack: lancedb 0.37.1, pyarrow 25.0.1, sentence-transformers 5.7.0, transformers 5.15.0, torch 2.13.0 **CPU build**, pypdf 6.21.1, python-docx 1.2.0, python-pptx 1.0.2. Ollama 0.40.16 with `qwen3.5:4b`.
- `site-packages` is 1,135 MB: torch 464, lancedb 193, scipy 93, pyarrow 82, transformers 51.

### 3.5 Documentation versus implementation **[Repo]**

| # | Document says | Code does |
|---|---|---|
| D1 | Plan §18: "There are currently no existing tests." | Eight test files exist. |
| D2 | Plan §2 lists dependencies as if declared. | `pyproject.toml` and `uv.lock` declare only `pypdf`. LanceDB, sentence-transformers, python-docx, python-pptx and numpy are installed but undeclared. A fresh install cannot import the package. |
| D3 | Plan 3.4: LanceDB records contain modified time, created time and size. | `processing.py` writes only `document_id`, `title`, vector, `source_path`, `document_type` (plus chunk fields). |
| D4 | Plan 3.1: filters must be safely constructed. | Search methods accept a raw `filter_expr` string. No builder exists. |
| D5 | Architecture §7 and Plan 2.3: created-time predicates are supported. | The planner never emits `created_at`. "files created last month" yields no predicate **[Measured]**. |
| D6 | Architecture §6 lists `IDENTIFIER_SEQUENCE` probes. | The planner emits `STEM` for identifier-like tokens; the enum value is never produced. |
| D7 | Architecture §11: quoted phrases support exact matching. | The full-text index is built without positions; a phrase query raises an error **[Measured]**. |
| D8 | Architecture §16: a failed channel is excluded from the RRF denominator. | Search methods return `[]` when a table cannot be opened, so failure looks like an empty result. |
| D9 | Planner emits `path_prefix` with operator `contains` and a bare folder name. | `get_metadata_candidates` applies a prefix `LIKE` on the absolute `path_key`, which a bare folder name can never match. |
| D10 | SQLite stores `extension` as `.pdf`, `.md`, `.txt`. | LanceDB stores `document_type` as `pdf`, and `text` for both `.txt` and `.md`. |
| D11 | Handoff §4: a wrong extension predicate "completely excludes the target". | Under Architecture §13 a `STRICT_PREFERRED` predicate does not filter; the relaxed lane always runs. The claim cannot be verified because execution is unimplemented. See §6.2. |
| D12 | Handoff: deterministic median latency 0.79 ms. | Warm p50 is 0.11 ms (production) and 0.14 ms (experimental) over 1,200 calls **[Measured]**. The earlier figure includes first-call effects. Immaterial either way. |

---

## 4. Existing Architecture

### 4.1 Layers and data flow **[Repo]**

```mermaid
flowchart TD
    subgraph Application
        IDX["indexing.index_directory"]
        WRK["DocumentProcessingWorker / Scheduler"]
        PRC["DocumentProcessingService"]
        CHK["DocumentChunker"]
        PLN["QueryPlanner"]
        EXC["ExclusionPolicy"]
    end
    subgraph Domain
        DD["document.py"]
        DS["search.py"]
    end
    subgraph Infrastructure
        SCN["scanner + hasher"]
        SQL[("SQLite: scopes, sessions, documents, exclusions")]
        EXT["PDF / DOCX / PPTX / text processors"]
        EMB["SentenceTransformerEmbedder"]
        LDB[("LanceDB: documents, chunks")]
    end
    IDX --> SCN
    IDX --> EXC
    IDX --> SQL
    IDX -. "rename / delete sync" .-> LDB
    WRK --> PRC
    PRC --> EXT
    PRC --> CHK
    PRC --> EMB
    PRC --> LDB
    PRC --> SQL
    PLN --> DS
    MISSING["ranking, execution, evidence, interface: not implemented"]:::gap
    PLN -.-> MISSING
    MISSING -.-> LDB
    MISSING -.-> SQL
    classDef gap stroke-dasharray: 5 5
```

### 4.2 Document lifecycle **[Repo]**

1. `index_directory(root)` creates or finds a scope, opens a scan session, walks the tree with exclusions, and for each file decides: unchanged (size and mtime equal), metadata-only change (hash equal), content change (status back to `pending`), rename or move (same hash as a document not yet seen in this scan), or new.
2. If the scan recorded no errors, documents of that scope not seen in this scan are deleted from SQLite and then from LanceDB.
3. The worker claims `pending` rows atomically with `UPDATE … RETURNING`, sets `processing`, and for each: extract → chunk → embed → `replace_document` in LanceDB → mark `completed`. Unsupported extensions are marked `unsupported`. Exceptions mark `failed`.
4. The scheduler runs the worker every 1,800 s on a daemon thread. Nothing schedules scans.

### 4.3 Designed but unbuilt query flow

The design in `QUERY_ARCHITECTURE.md` §3 stands: plan → mandatory eligibility → identity lookup, four topical channels (title BM25, content BM25 with MaxP, title vector, content vector with MaxP) and strict/relaxed metadata lanes → RRF → bounded metadata adjustment → identity-aware ordering → SQLite hydration → evidence. §13 of this document keeps that shape and records the changes.

### 4.4 Existing decisions that could not be verified

| Decision | Why it is unverified |
|---|---|
| Four channels with equal RRF weights and k = 60 | No retrieval run has ever been evaluated. Reasonable default, unproven here. |
| Title vector channel adds value | The "title" is always the filename stem. Whether embedding a filename stem helps beyond lexical filename match is untested. |
| Metadata adjustment caps (+0.08, −0.03) and confidence weights | Stated in the documents as initial values. RRF scores with k = 60 and four channels are at most 4/61 ≈ 0.066, so a +0.08 adjustment can outweigh the entire topical score. See §7.6. |
| Candidate budgets 50 / 200 / 400 | Untested. |
| 5 MB and 100 KB thresholds for "large" and "small" | Arbitrary proxies, acknowledged as such in the handoff. |
| `all-MiniLM-L6-v2` is adequate | Never compared on Syami data. |

---

## 5. Architectural Gaps and Technical Debt

Severity: **S1** can lose or corrupt user-visible index state; **S2** produces wrong search behaviour; **S3** limits scale, maintainability or release readiness.

### 5.1 Data safety and lifecycle **[Repo]** unless noted

| ID | Sev | Finding | Location |
|---|---|---|---|
| G1 | S1 | `_get_table` catches every exception and returns `None`. `_replace_records_in_table` then treats the table as absent and calls `create_table(..., mode="overwrite")`. A transient open failure (file lock, antivirus scan, partial write) replaces the whole table with one document's rows. | `lancedb_store.py:51-56, 104-110` |
| G2 | S1 | `os.walk` is called without `onerror`, so a directory that cannot be listed is skipped silently. The scan is still "clean", and deletion reconciliation removes every document under that directory from SQLite and LanceDB. A disconnected OneDrive or network folder is enough. | `scanner.py:39`, `indexing.py:428-463` |
| G3 | S1 | Storage growth without bound. Each `replace_document` creates at least four table versions; `optimize()` is called without `cleanup_older_than`, so superseded data and index files are kept. 300 documents → 569 MB **[Measured]**. | `lancedb_store.py:28-42, 345-361` |
| G4 | S2 | A copy is detected as a move. `_find_rename_candidate` accepts any same-hash document not yet seen in the current scan without checking that the old path is gone. Whether the original or the copy is visited first decides the outcome. | `indexing.py:71-100` |
| G5 | S2 | Any single file-level error marks the scan failed and skips deletion reconciliation. A permanently locked or unreadable file blocks deletion forever. | `indexing.py:400-422` |
| G6 | S2 | Documents left in `processing` by a crash are never reclaimed. `processing_started_at` is recorded but not used. | `worker.py:18-62` |
| G7 | S2 | Failed documents are never retried and carry no attempt count. A file that was open in Word during processing stays failed until its content changes. | `processing.py:153-173` |
| G8 | S2 | SQLite and LanceDB are updated without a reconciliation mechanism. LanceDB rename updates and deletes run before the SQLite commit, inside a transaction that spans the entire scan. A failure on either side leaves them inconsistent with nothing to detect it. | `indexing.py:326-334, 445-479` |
| G9 | S2 | A document with no extractable text (a scanned PDF) is marked `completed` with zero chunks. It is invisible to content search and indistinguishable from an indexed document. | `processing.py:96-149` |
| G10 | S2 | After a content change, the old chunks stay searchable until the next processing run, up to 30 minutes later. | `indexing.py:231-272` |
| G11 | S3 | Every file in a scope gets a row and a full SHA-256, including executables, images and archives of any size. 5 of the 16 local rows are such files. | `indexing.py:190, 280` |
| G12 | S3 | `DocumentProcessingService` and the worker call `get_connection()` with the default path. They cannot be pointed at a test or alternate database. | `processing.py:46`, `worker.py:26` |
| G13 | S3 | Stored `path` is passed through `os.path.normcase`, which lower-cases it on Windows. All 16 local paths and all 681 chunk titles are lower-case; original casing is lost for display **[Measured]**. | `indexing.py:21-22` |
| G14 | S3 | `st_ctime` is used as creation time. Python 3.12 deprecates that meaning on Windows in favour of `st_birthtime` **[External, ref 21]**. | `scanner.py:78` |
| G15 | S3 | No `scope_id` on `documents`. Scope membership is inferred through `last_seen_scan_id`, which is fragile for overlapping scopes. | `db.py:76-109` |
| G16 | S3 | SQLite runs in rollback-journal mode with no busy timeout and no schema version. A scan holding a long write transaction blocks the worker. | `db.py:10-18` |

### 5.2 Retrieval infrastructure **[Repo]**

| ID | Sev | Finding |
|---|---|---|
| G17 | S2 | Channel failure is indistinguishable from an empty channel (D8). |
| G18 | S2 | Phrase queries are unavailable (D7). The index is also built with stemming and stop-word removal, including for filenames. |
| G19 | S2 | Filter projections and a safe filter builder are missing (D3, D4). Vocabulary mismatch between `extension` and `document_type` (D10). |
| G20 | S2 | `get_metadata_candidates` path semantics do not match the planner (D9); `LIKE` wildcards in user input are not escaped; no created-time or multi-extension support. |
| G21 | S3 | Table schema is inferred from the first write rather than declared. |
| G22 | S3 | Title, path and type are duplicated onto every chunk row; a rename rewrites every chunk row of the document. |
| G23 | S3 | Broad `except Exception: pass` in five places hides index and optimize failures. |
| G24 | S3 | "Title" is always the filename stem. PDF metadata titles, DOCX core properties and first headings are ignored. The two title channels are filename channels. |

### 5.3 Query planner **[Measured]** by direct reproduction on both planners

| ID | Sev | Finding | Reproduction |
|---|---|---|---|
| G25 | S2 | Stale-offset corruption. Extraction loops iterate matches computed on the original string while deleting from it, so later deletions hit the wrong characters. Affects type words, paths, filenames, sizes and folders. | "presentation slides about system design" → topical `slides abou em design`. "slides or pdf about kalman filters" → `pdf t kalman filters`. |
| G26 | S2 | Apostrophes are quote delimiters. | "I'm looking for my friend's notes on calculus" → quoted phrase `m looking for my friend`, topical `I s calculus`. |
| G27 | S2 | Type words always become `STRICT_PREFERRED` extension predicates and are deleted from the topic. | "word embeddings tutorial" → `.docx`, topical `embeddings tutorial`. Same for "text classification survey", "markdown syntax cheat sheet", "presentation skills handbook". |
| G28 | S2 | Recent-files mode triggers on a bare adjective. | "latest research on transformers", "newest iPhone review" → mode `RECENT`. |
| G29 | S2 | Over-stripping of topical text: "notes", "content", "for", "with", "on", "it", "is", "a" and others are deleted; "around" is treated as a hedge. | "IT policy for remote work" → `policy remote work`. "trip around the world itinerary" → `trip world itinerary`. |
| G30 | S2 | A slash makes a path probe. | "notes on A/B testing" → PATH probe `A/B`, topical `testing`. |
| G31 | S3 | Any hyphenated or underscored token becomes a stem probe ("state-of-the-art", "end-to-end", "b-tree"). Low harm: a stem probe only acts on an exact stem match. |
| G32 | S3 | Temporal coverage is narrow: no "last month", "N days ago", month names, years, or created-time. |
| G33 | S3 | `topical_text` and `semantic_text` are always identical, so the two-field contract carries no information. |
| G34 | S3 | Two extension predicates on one query are both `STRICT_PREFERRED`. Conjunction would make the strict lane empty; the intended combination rule is unspecified. |

### 5.4 Project hygiene **[Repo]**

| ID | Finding |
|---|---|
| G35 | Undeclared dependencies (D2). No dev dependency group. No pytest configuration. |
| G36 | No configuration module. Paths, model name, chunk sizes, intervals and thresholds are constructor defaults scattered across files. Data lives under the source tree (`PROJECT_ROOT/data`). |
| G37 | No logging configuration, no log file, no diagnostics command. |
| G38 | No composition root. Services construct their own collaborators by default. |
| G39 | Experimental modules live inside the production package (`application/search/`). |

---

## 6. Query Understanding and LLM Integration Research

### 6.1 What the three approaches actually are **[Repo]**

- **A. Production deterministic planner.** Sequential regular expressions that extract quoted phrases, identity probes and metadata predicates, deleting each match from a working string, then strip scaffolding words to obtain topical text.
- **B. Experimental deterministic planner.** Subclass of A with paths containing spaces, "named X.ext" forms, multi-word folder phrases, longer command prefixes and qualitative size attached to type words. Inherits every defect in §5.3.
- **C. Grounded LLM planner.** One Ollama chat call (`qwen3.5:4b`, temperature 0, thinking disabled, full plan JSON schema, roughly 930 prompt tokens) followed by `GroundingValidator`, a deterministic pass that drops anything not supported by the query text.

### 6.2 Re-reading the 60-query benchmark

The aggregates in the handoff reproduce exactly from `scratch/held_out_benchmark_results.json`: A 41/60 with 6 harmful, B 47/60 with 6 harmful, C 45/60 with 1 harmful **[Measured]**. The per-query records tell a different story from the aggregates.

**The scorer is weak in four ways [Repo].**

1. Topical text is checked only for being null and for seven fixed "scaffolding leak" strings. Corrupted text passes: H29 (`slides abou em design`) and H57 (`Wo emplates`) are scored correct for A and B. H19 passes for B with topical text `need to find explaining how virtual memory paging works`.
2. "Harmful" means any unexpected identity probe, or any unexpected predicate whose enforcement is `mandatory` or `strict_preferred`. Under the documented design neither of those filters anything unless enforcement is `mandatory`.
3. When the field matches, enforcement is not compared. C's H45 emits a `STRICT_PREFERRED` size predicate for "large" where `SOFT_ONLY` was expected, and passes.
4. Labels are inconsistent. H15 expects a probe for "RISC-V"; H13 expects none for "b-tree". H11 expects a quoted filename to be an identity probe and also topical text, which contradicts Plan 2.6; C's `identity_dominant` answer, arguably the best of the three, is marked wrong.

**Classification of every deterministic "harmful" case.**

| Query | Flagged because | Real effect |
|---|---|---|
| H13 "b-tree indexing algorithms" | Stem probe `b-tree` | Harmless. Acts only if a file's stem is exactly `b_tree`, in which case the boost is arguably right. |
| H26 "find scripts in the folder utility_tools" | Stem probe `utility_tools` | Harmless, same reason. The folder predicate was also extracted correctly. |
| H33 "find notes on PDF formatting and rendering" | `.pdf` strict-preferred | Damaging. "PDF" is removed from the topic, leaving `formatting rendering`. The topic loss is worse than the predicate. |
| H47 "document explaining docx file format specification" | `.docx` strict-preferred | Damaging, same mechanism. C fails this one too. |
| H56 "Word document about PDF parsing" | `.pdf` added beside `.docx` | Damaging if predicates are conjoined (G34). |
| H57 "PDF about Word document templates" | `.docx` added beside `.pdf` | Damaging, and the topic is corrupted by G25. |

So the deterministic planner has four genuinely damaging cases in 60, all one phenomenon: a file-type word used as subject matter. The handoff's statement that these "completely exclude the target" (D11) is not supported by the architecture; the damage is topic loss plus a wrong strict lane, and its size can only be measured once execution exists.

**Why C failed 15 queries.**

| Cause | Queries | Fix lies in |
|---|---|---|
| Validator bug drops a correct LLM answer: `SIZE_CUES` cannot match "10MB" (no word boundary between digit and unit) and lacks "larger"/"smaller" | H43, H44 | Validator (`llm_planning.py:221-224`) |
| Validator rejects extension-less or dotfile names | H04, H05 | Validator and labels |
| Schema lets `canonical_value` be any string, so the model writes "presentation", "spreadsheet" or a list, which the validator then drops | H28, H29 | Schema: use an enum |
| Hallucination not caught: a year inside the topic becomes a `modified_at` predicate because the validator accepts any `202x` | H49, H50 | Validator (`llm_planning.py:205-208`) |
| Model error: missed "slides" → `.pptx`; treated a folder as a path probe | H51, H24 | Model or prompt |
| Shared with A and B: "spreadsheets" and "Python scripts" are in no type map | H25, H38 (and H28, H37 for A/B) | Vocabulary |
| Label disputes | H11, H15 | Dataset |
| Genuine semantic miss | H47 | Model |

The raw model output needed correction on 28 of 60 queries **[Measured]**. Many were invented extension predicates on queries with no file-type word at all (H13, H19, H21, H24, H51). The validator is doing most of the work that makes C safe, and six of C's fifteen failures (H04, H05, H28, H29, H43, H44) are the validator's own bugs or the loose schema rather than the model.

**Statistical weight [Measured from stored results].** With 60 queries, a 95 % Wilson interval for 47/60 is roughly 66–87 %, and for 45/60 roughly 63–84 %. B versus C: 8 queries favour B, 6 favour C; exact McNemar p ≈ 0.79. A versus B: 6 favour B, 0 favour A; p ≈ 0.03. The benchmark supports promoting B's fixes. It does not rank B against C.

**Distribution.** Ten of the 60 queries are adversarial by construction. The handoff estimates container/topic collisions at under 1 % of real queries. That estimate has no data behind it **[Hypothesis]**; Syami has no query log. §11.2 proposes collecting a small natural set from the user.

### 6.3 Latency decomposition **[Measured]**

`qwen3.5:4b`, 100 % on GPU, context 4,096, 3.75 GB of 6.1 GB VRAM in use.

| Component | Benchmarked design | Three-field output |
|---|---|---|
| Client `localhost` resolution delay | ~2,050 ms | ~2,050 ms |
| Prompt evaluation | ~420 ms (932 tokens) | ~100 ms |
| Generation | ~3,100 ms (155 tokens at ~51 tok/s) | ~610 ms (30 tokens) |
| **Wall time as coded** | **~5,570 ms** | **~2,770 ms** |
| **Wall time via 127.0.0.1 (server `total_duration`)** | **~3,500 ms** | **~730 ms** |
| Cold model load, first call | +3,300 ms | +3,300 ms |

Three consequences. First, `llm_planning.py:567` should default to `127.0.0.1`; the delay is the well-known Windows behaviour of trying IPv6 `::1` first against a listener bound to IPv4. Second, generation dominates, and the benchmarked schema spends tokens echoing `original_text` and `normalized_text` and emitting fields a validator could derive. Third, schema-constrained decoding adds no measurable latency over free-form or JSON mode at this size.

A CPU-only machine was not measured. The handoff's 15–30 s estimate for CPU inference of the benchmarked design is plausible **[Hypothesis]** and should be measured before any claim is made (E-LLM-2).

### 6.4 An exploratory probe, and what it does and does not show **[Measured]**

A compact "slot" prompt was tried on 15 queries: return `container` (enum), `hedged`, `only`, `topic`. It fixed H33 and the "word embeddings" and "text classification" cases. It also returned `container: none` for "Word document about PDF parsing", "PDF about Word document templates", "presentation slides about system design" and "I think it was a powerpoint about kalman filters", and dropped "java" from "java interview questions". A shorter prompt returned `docx` for the first of these.

This is one untuned prompt on 15 queries. It shows that output quality from a 4B model is sensitive to prompt wording and that a compact schema changes the error profile rather than removing errors. It is not evidence for or against production accuracy.

### 6.5 Options compared

| Criterion | Deterministic only | LLM always on | Deterministic first, conditional LLM assist |
|---|---|---|---|
| Accuracy | 78 % on the benchmark for B; four damaging cases, all one phenomenon that rules can target | 75 % for C; different failure classes; needs a validator to be safe | Upper bound is the union. On this benchmark, 6 of B's 13 failures are fixed by C |
| Latency | 0.1–0.2 ms | 0.7–3.5 s on an RTX 4050; unmeasured and likely tens of seconds on CPU | 0.2 ms for most queries; assist can run without blocking results |
| Resource usage | None | 3.75 GB VRAM held, or CPU saturation; 3.3 GB model download | Same as always-on while loaded, but optional |
| Complexity | One module | Prompt, schema, validator, server lifecycle, timeouts | Both, plus a trigger and a merge rule |
| Maintainability | Rules grow; each is unit-testable | Behaviour shifts with model versions; needs a regression set | Highest surface area; mitigated by keeping the assist narrow |
| Privacy | Local | Local with Ollama; not acceptable with a hosted API (P1) | Local |
| Determinism | Full | Temperature 0 is repeatable per model build, not across builds | Deterministic path unaffected |

### 6.6 Recommended design for query understanding **[Recommendation]**

**Deterministic planner v2 is the always-on interpreter.**

1. **Span-based extraction.** Annotators run over the unmodified normalized string and each returns spans with a role (quote, path, filename, identifier, type word, date, size, folder, hedge, restriction, command prefix). A resolver removes overlaps by priority and then derives everything else. No annotator mutates the string. This removes G25 as a class and makes source spans trustworthy for evidence.
2. **Quotes.** Double quotes always delimit. A single quote delimits only when it is not between two word characters and has a matching partner under the same rule. Fixes G26.
3. **Container versus topic for type words.** A type word is a *container* when it is the head of the request ("PDF about X", "X slides", "the Word document where…", "only PDFs", "as a pdf"). It is *topic* when it follows a topical preposition ("about", "on", "regarding", "explaining"), when it is followed by a noun it modifies ("PDF parsing", "word embeddings", "text classification", "markdown syntax", "presentation skills"), or when another type word already holds the container role. If the rules do not decide, emit `SOFT_ONLY`, keep the word in the topical text, and record an ambiguity diagnostic. `GroundingValidator` already contains a version of these rules (`TOPICAL_PRECEDING`, `TOPICAL_FOLLOWING`); they belong in the planner.
4. **Retention (P10).** Words are removed from topical text only for high-confidence roles: command prefixes, resolved date and size expressions, folder phrases, and container type words. `semantic_text` is the query minus command prefix, quotes and extracted metadata phrases, with function words left in. `topical_text` is the same with a short stop list applied. The two fields then differ for a reason (G33).
5. **Modes.** `RECENT` requires a recency adjective directly governing a generic noun or type word ("recent files", "latest PDFs") and no other content words. Fixes G28.
6. **Paths.** A path probe requires a drive letter, a leading separator or dot, or at least two separators. Fixes G30.
7. **Vocabulary.** Add spreadsheets/Excel → `.xlsx`, "Python script(s)" → `.py`, images, and legacy `.doc`/`.ppt`/`.xls` as distinct extensions inside a type family.
8. **Type families and combination.** A predicate value may be a set (`MetadataPrecision.SET` already exists). Predicates on different fields conjoin; multiple values on one field disjoin. Resolves G34.
9. **Temporal.** Add "last month", "this year", "N days/weeks/months ago", month names with optional year, bare years after "from/in", and "created". Bare years with no preposition stay topical.
10. **Promote B's fixes** into the new structure with their 16 tests.

**Enforcement semantics, stated once.** `MANDATORY` filters. `STRICT_PREFERRED` adds a strict lane and a positive adjustment; it never removes a relaxed-lane candidate. `SOFT_ONLY` adjusts only. A plan is *harmful* only if it filters out or materially demotes the target; this is measured at retrieval level (§11.4).

### 6.7 LLM assist: optional, conditional, non-blocking **[Recommendation]**, gated by **[Experiment]** E-LLM-1

Not part of V1's default path. If built (phase R9), it has this shape:

```mermaid
flowchart TD
    Q["Query"] --> DP["Deterministic planner v2"]
    DP --> PLAN["Plan + ambiguity diagnostics"]
    PLAN --> SRCH["Search runs immediately"]
    SRCH --> RES["Results shown"]
    PLAN --> TRIG{"Assist enabled AND trigger fired?"}
    TRIG -- no --> DONE["Done"]
    TRIG -- yes --> CACHE{"Cached?"}
    CACHE -- hit --> MERGE
    CACHE -- miss --> LLM["Local model, compact enum schema, hard timeout"]
    LLM --> VAL["Grounding validator"]
    VAL --> MERGE["Merge under monotonic rules"]
    MERGE --> DIFF{"Plan changed?"}
    DIFF -- no --> DONE
    DIFF -- yes --> RERUN["Re-run search, update results, show notice"]
    LLM -. "timeout / error / invalid" .-> DONE
```

- **Triggers.** Only the planner's own ambiguity diagnostics: an undecided type-word role, an unresolved temporal phrase, or a long conversational query from which no structure was extracted. Target invocation rate under 10 % of queries **[Target]**.
- **Task.** Role disambiguation over spans the planner already found, not free plan generation. Output is a small object of enums and booleans, plus span indices. The model cannot introduce a value that is not a planner-detected span.
- **Monotonic merge.** The assist may demote or remove a predicate, re-label a span as topic or container, and add a `STRICT_PREFERRED` or `SOFT_ONLY` predicate grounded in a span. It may never produce `MANDATORY`, never delete topical words, and never create identity probes.
- **Non-blocking.** Deterministic results appear first. If the validated assist changes the plan, results refresh. Perceived latency stays at the deterministic level.
- **Failure handling.** Timeout (proposed 1,500 ms **[Target]**), connection error, invalid JSON, schema violation or validator rejection all end silently with a diagnostic; the deterministic result stands. Each outcome is counted (§11.5).
- **Caching.** Keyed on normalized query, model digest and prompt version; stored in SQLite; bounded size.
- **Runtime.** Direct HTTP to a local Ollama at `127.0.0.1`. Syami does not bundle or manage the model in V1; it detects Ollama and the model and offers the feature only when both are present.
- **Model.** Start with the installed `qwen3.5:4b`; test the 2B and 0.8B variants of the same family, which were released together in March 2026 **[External, ref 25]**, for the latency and VRAM trade-off (E-LLM-3).
- **External APIs.** Rejected for query interpretation. They violate P1 and add a network dependency to a file-search keystroke.

**Query rewriting and expansion.** Not recommended for V1. HyDE-style generation **[External, ref 22]** and multi-query expansion add an LLM call per query and move ranking toward dependence on generated text, which P6 forbids. Deterministic expansion is limited to type families (item 8 above).

**Go/no-go gate (E-LLM-1).** Build the assist only if, on the retrieval-level evaluation set and after planner v2 ships: (a) the deterministic system has a residual failure slice attributable to interpretation of at least 3 % of natural queries, and (b) the assist fixes at least half of that slice with a harmful-change rate under 1 % and p95 added wall time under 1.5 s on the measurement machine. Otherwise it stays deferred.

### 6.8 LLM frameworks and orchestration

The whole LLM interaction is one stateless request with a schema and a timeout. `llm_planning.py` already does it with `urllib` in about 50 lines **[Repo]**.

| Criterion | Direct HTTP to Ollama (stdlib or httpx) | `ollama` Python client | LangChain | LangGraph |
|---|---|---|---|---|
| What it adds | Nothing | Typed wrapper over the same endpoints | Prompt templates, output parsers, model adapters, retriever interfaces | Stateful graph execution, checkpoints, human-in-the-loop |
| Fit to Syami's need | Exact | Exact | Adapters for providers Syami will not use; its retriever abstraction would wrap a pipeline Syami must own for P5 and P6 | Solves multi-step agent state; Syami has one step |
| Dependencies | None | One small package | Large transitive tree, frequent releases | LangChain core plus graph runtime |
| Latency | Network only | Same | Negligible overhead, but more import time at cold start, which is already 12 s | Same |
| Observability | Whatever Syami logs; full control | Same | Callbacks; best experience assumes a hosted tracing service, which conflicts with P1 | Same |
| Maintainability | 50 lines Syami owns | Small | Upgrades can change behaviour outside Syami's tests | Same |
| Privacy | Local | Local | Local if configured carefully; telemetry defaults must be audited | Same |

**Recommendation.** Direct HTTP, with a Pydantic model as the single source of the JSON schema and the parser (Pydantic is already installed as a LanceDB dependency and would be declared). Libraries that constrain decoding inside the process, such as Outlines **[External, ref 17]**, are unnecessary because Ollama already constrains output to a JSON schema server-side **[External, ref 16]**. Note that format constraints can reduce reasoning quality on some tasks **[External, ref 18]**; for a slot-labelling task with enum outputs this is acceptable and is what E-LLM-1 measures.

**When this should change.** If a post-V1 conversational mode needs multi-turn state with tool calls and resumability, re-evaluate. Even then, a hand-written state machine over the same HTTP call is the first candidate; a graph framework is justified only when the number of steps and branches makes that state machine hard to test.

---

## 7. Retrieval and Ranking Algorithm Research

### 7.1 Measured baseline for the engine **[Measured]**

LanceDB 0.37.1, 384-d float32, random unit vectors, text sampled from the 681 real chunks, bulk-written, no vector index, top-200.

| Chunks | Disk | Exact vector p50 / p95 | With type prefilter p50 / p95 | Full-text p50 / p95 |
|---|---|---|---|---|
| 10,000 | 19 MB | 20.5 / 22.5 ms | 22.5 / 27.3 ms | 6.9 / 8.6 ms |
| 50,000 | 95 MB | 61.3 / 86.3 ms | 79.3 / 98.3 ms | 8.1 / 10.2 ms |
| 100,000 | 193 MB | 97.0 / 123.4 ms | 117.0 / 129.5 ms | 7.9 / 22.0 ms |

With an `IVF_HNSW_SQ` index at 100,000 chunks: build 15.8 s, search p50 10 ms, +61 MB. Query embedding on CPU: p50 6.2 ms, p95 8.1 ms. Random vectors make the ANN recall and the text statistics unrepresentative; the exact-search latencies are representative because exact search cost does not depend on vector content.

A rough sizing guide: the local corpus averages 62 chunks per completed document, skewed by one 512-chunk file. At 20–60 chunks per document, 100,000 chunks is 1,700–5,000 documents **[Hypothesis]**; a real personal corpus should be measured (E-SCALE-1).

### 7.2 Lexical retrieval: BM25

BM25 **[External, ref 4]** remains the strongest zero-training baseline for exact terms, identifiers and rare words, and on the BEIR benchmark it is a hard baseline for dense models to beat out of domain **[External, ref 5]**. For known-item search over personal files, where users recall distinctive words, it is the most important channel **[Hypothesis]** to be confirmed by the lexical-only ablation.

Changes needed **[Recommendation]**:

- **Content index:** build with `with_position=True` so phrase queries work, and `remove_stop_words=False`, because stop-word removal can empty a quoted clue such as "what is IOC in Spring" **[External, ref 14]**. Keep stemming and ASCII folding. Measure the index-size cost (E-FTS-1).
- **Filename index:** build with `stem=False`, `remove_stop_words=False`. Index a normalized form of the filename in which separators and camel-case boundaries become spaces ("IAI_Endsem" → "iai endsem", "TransformersNotes" → "transformers notes"), alongside the display name. Evaluate an n-gram tokenizer for partial-name recall (E-FTS-2).
- **Quoted clues:** one `PhraseQuery` per clue. If a phrase returns nothing, fall back to a term match on the same clue and mark the evidence as approximate. LanceDB 0.37.1 exposes `MatchQuery`, `PhraseQuery`, `BoostQuery`, `MultiMatchQuery` and `BooleanQuery` **[Repo, installed package]**.
- **No forced conjunction** across topical terms, as the architecture already states.

### 7.3 Dense retrieval

Dense retrieval covers paraphrase and conceptual recall, where the user's words do not appear in the file. Its known weaknesses are exact identifiers, numbers and out-of-domain vocabulary **[External, ref 5]**, which is why it is paired with BM25 rather than used alone. Exact search is adequate to about 100,000 chunks on this machine (§7.1). Model choice is in §8.

### 7.4 Rank fusion

| Criterion | RRF, k = 60, equal weights | Weighted RRF | Convex combination of normalized scores |
|---|---|---|---|
| Accuracy | Robust default with no training data **[External, ref 1]** | Can favour stronger channels | Outperformed RRF in and out of domain in one careful study, with one interpretable parameter **[External, ref 2]** |
| Data needed | None | Judged queries to set weights | A small judged set; the same study found it sample-efficient |
| Latency | Negligible | Negligible | Negligible |
| Complexity | Minimal | One weight per channel | Score normalization per channel; BM25 scores are unbounded |
| Risk | The same study found RRF more parameter-sensitive than commonly assumed **[External, ref 2]** | Overfitting four weights to a small set | Normalization choices on very small candidate lists |
| Privacy | n/a | n/a | n/a |

**Recommendation.** Ship RRF with k = 60 and equal weights as the V1 baseline, because there is no judged data yet. Implement fusion behind a small pure function interface so that weighted RRF and convex combination can be evaluated as ablations once R3 provides at least 100 judged queries (E-FUSE-1). Change the default only on a statistically supported gain.

LanceDB ships its own hybrid query and rerankers, including an RRF reranker **[Repo, installed package]**. Syami should not use them for fusion: they fuse chunk lists within one table, whereas Syami fuses four document-level lists across two tables after MaxP, with identity and metadata handled outside. Keeping fusion in `application/search/ranking.py` preserves P4 and P8.

### 7.5 Chunk-to-document aggregation

MaxP, scoring a document by its best passage, was shown to work well for document ranking with passage-level models **[External, ref 3]**, and it prevents long documents from collecting multiple fusion votes. Keep it. Two refinements to evaluate, not adopt blind:

- **Clue coverage.** For multi-clue queries, a document matching three distinct quoted clues should outrank one matching a single clue three times. The plan already calls for bounded accumulation. Proposed form: content-BM25 rank is computed per clue with MaxP, and a document's lexical evidence is the RRF-style sum over distinct clues, capped. Ablation E-AGG-1.
- **Top-2 mean** instead of max for the dense channel, as a robustness check against a single spurious chunk. Ablation only.

### 7.6 Metadata adjustment scale

With four channels and k = 60, the largest possible topical score is 4/61 ≈ 0.066, and a document ranked first in one channel only scores 0.016. The documented positive cap of +0.08 exceeds the maximum topical score, so a metadata match could outrank any topical evidence. That contradicts Architecture §9 ("a weakly remembered clue must not overpower strong retrieval evidence").

**Recommendation.** Express the adjustment relative to the score scale: normalize the fused score by the active-channel maximum (so it lies in 0–1), then apply caps as fractions of that range. Proposed starting caps: +0.15 and −0.05 of the normalized range for `HIGH`, scaled by the existing confidence weights **[Target, to be tuned in E-META-1]**. This is a correction to parameters the documents already label as provisional.

### 7.7 Reranking

| Criterion | No reranker | Cross-encoder on top-N best passages | Late-interaction (ColBERT-style) |
|---|---|---|---|
| Accuracy | Baseline | Typically the largest single precision gain in hybrid pipelines; in one published pipeline, adding a reranker reduced top-20 retrieval failures further after hybrid search **[External, ref 7]** | Strong, but needs a multi-vector index |
| Latency | 0 | One transformer forward pass per candidate; unmeasured here | Index-time and storage cost |
| Resource usage | None | A second model in memory (22M parameters for MiniLM-L6 class **[External, ref 30]**) | Many vectors per chunk |
| Complexity | None | One stage, pure function over (query, passage) pairs | New index type |
| P6 compliance | Yes | Yes; it scores, it does not generate | Yes |

**Recommendation.** Not in V1. The existing non-goal stands. It is the first candidate for post-V1 quality work, gated by E-RERANK-1: measure nDCG@10 and MRR gain against added p95 latency on CPU for N = 20. Adopt only if the gain is significant and p95 stays within the search budget.

### 7.8 Contextual retrieval and neighbour expansion

Anthropic's contextual retrieval prepends LLM-written context to each chunk before embedding and BM25 indexing, and reports a 35 % reduction in top-20 retrieval failures with contextual embeddings, 49 % with contextual BM25 added, and 67 % with reranking **[External, ref 7; figures confirmed through secondary coverage this session, primary post not re-read]**. The mechanism requires an LLM call per chunk at index time, which on local hardware is prohibitive: at roughly 1 s per chunk, 100,000 chunks is over a day **[Hypothesis from §6.3 timings]**.

A deterministic variant captures part of the benefit at no model cost **[Hypothesis]**: prefix each chunk's indexed text with a short header built from the filename and, where available, the section heading or slide title. Evaluate as E-CTX-1. Late chunking **[External, ref 8]** is an alternative that needs a long-context embedding model and is deferred.

Neighbour expansion (returning adjacent chunks) is useful for showing evidence and for future question answering. It does not affect ranking and costs one lookup by `(document_id, chunk_index)`. Include it in evidence assembly.

### 7.9 Query expansion and multi-query

Not recommended for V1 (§6.7). Pseudo-relevance feedback is a deterministic alternative with known drift risks; defer.

### 7.10 Metadata-aware retrieval and the two lanes

Keep the strict and relaxed lanes. Clarifications **[Recommendation]**:

- `MANDATORY` predicates on extension, time and size become LanceDB prefilters over projected columns (§9.3). Path predicates are resolved in SQLite to a document-id set and applied as `document_id IN (…)` when the set is small (proposed limit 1,000), otherwise as a post-filter with an enlarged candidate budget.
- The strict lane doubles the number of engine queries. Run all channel queries concurrently on a thread pool, so wall time approaches the slowest query rather than the sum. Measure whether the strict lane changes results often enough to justify its cost (ablation 4 versus 5 in the existing plan).
- For metadata-dominant and recent modes, SQLite alone answers; no engine query is issued.

### 7.11 Assessment of the four-channel architecture

| Element | Verdict | Basis |
|---|---|---|
| Content BM25 + content vector, MaxP, RRF | Keep | Standard, well-supported hybrid design **[External, refs 1, 3, 5]**; engine latency is adequate **[Measured]**. |
| Title BM25 | Keep, but treat as a filename channel with its own tokenization | "Title" is the filename stem **[Repo]**. |
| Title vector | Keep provisionally; most likely to be removed | Embedding a short filename stem has unverified value. Ablation E-CHAN-1 decides. Removing it saves one query and one embedding per document. |
| Identity outside RRF | Keep | Exact-name matches should not be diluted by fusion. |
| Metadata outside RRF | Keep, with rescaled caps | §7.6. |
| Equal weights | Keep until data exists | §7.4. |
| Document-internal titles | Add as data, not as a channel | Extract PDF and DOCX titles and first headings into the filename-channel text when present (E-TITLE-1). |

---

## 8. Embedding and Chunking Research

### 8.1 Current embedding model

`all-MiniLM-L6-v2`: 22M parameters, 6 layers, 384 dimensions, trained with a 256-token input limit **[External, ref 11]**.

**[Measured]**: import of the embedding stack 6.2 s, model load 5.6 s, 76 chunks/s on CPU for the real chunks (batch 32; batch 64 no faster), query embedding p50 6.2 ms, process memory about 560 MB steady and 1 GB peak. 5.9 % of real chunks exceed 256 tokens and are silently truncated; the longest is 1,159 tokens.

At 76 chunks/s, 100,000 chunks take about 22 minutes of pure embedding on this CPU. That is acceptable for a first index and irrelevant for incremental updates.

### 8.2 Alternatives

Retrieval scores below are the averages over the BEIR-derived MTEB retrieval tasks **as reported by model authors [External, ref 9]**. They are not measured on Syami data, and models released after 2023 may have been exposed to these corpora in training, so cross-model comparisons are indicative only.

| Model | Params | Dim | Max tokens | Reported retrieval nDCG@10 | Notes |
|---|---|---|---|---|---|
| all-MiniLM-L6-v2 (current) | 22M | 384 | 256 | 41.95 | Fastest. General-purpose sentence similarity training. |
| bge-small-en-v1.5 | 33M | 384 | 512 | 51.68 | 12 layers. Query instruction prefix recommended **[External, ref 10]**. |
| snowflake-arctic-embed-s | 33M | 384 | 512 | 51.98 | 12 layers. Query prefix required **[External, ref 9]**. |
| snowflake-arctic-embed-xs | 22M | 384 | 512 | 50.15 | Same size class as the current model. |
| EmbeddingGemma | ~300M | 768, truncatable | 2,048 | Reported top-3 among sub-1B models on MTEB English **[External, ref 12]** | An order of magnitude larger; multilingual. |

Observations:

- The 384-d candidates are drop-in for storage: no schema change, only a re-embed.
- A 12-layer model is expected to embed at roughly half the speed of the 6-layer model **[Hypothesis]**. `arctic-embed-xs` keeps the 6-layer cost with a much higher reported score and is the most interesting candidate.
- A ten-point gap on a public benchmark does not guarantee a gain on known-item search over personal documents, where BM25 carries much of the load. The decision needs Syami's own evaluation.
- Models with query prefixes need `embed_query` to differ from `embed_text`. The boundary already exists **[Repo, `embedder.py:51`]**; today both do the same thing.
- Larger models (EmbeddingGemma, Qwen3-Embedding, 768-d and up) are not justified without evidence of a recall problem that small models cannot fix. Multilingual need is an open question (§18).

**Recommendation.** Keep the current model for the V1 baseline so that R4–R7 are not blocked. Run a bake-off in R8 (E-EMB-1) over the current model, `arctic-embed-xs`, `arctic-embed-s` and `bge-small-en-v1.5`, measuring MRR@10, Recall@10, indexing throughput and query latency on the Syami evaluation corpus. Switch only on a significant retrieval gain with indexing throughput no worse than half the current rate.

### 8.3 Dimensionality and quantization

At 384 dimensions, 100,000 chunks occupy 154 MB of raw vectors and 193 MB on disk including text **[Measured]**. Matryoshka truncation **[External, ref 23]** and vector quantization solve a storage problem Syami does not have at this scale. Not recommended for V1. Scalar quantization arrives implicitly if an `IVF_HNSW_SQ` index is added later.

Model-weight quantization is a separate matter. Sentence Transformers supports ONNX and OpenVINO backends and int8-quantized ONNX models, with reported CPU speedups of roughly 1.4–3× depending on precision **[External, ref 13]**. For Syami the larger prize is cold start and package size: torch alone is 464 MB of the 1,135 MB environment **[Measured]**. `onnxruntime` is not installed, so nothing was measured. Experiment E-ONNX-1: compare cold start, throughput, query latency, retrieval metrics and installed size for the torch backend against ONNX fp32 and ONNX int8.

GPU embedding is out of scope for V1. The installed torch is a CPU build, a CUDA build adds roughly 2.5 GB **[Hypothesis]**, and most target machines have no discrete GPU.

### 8.4 Current chunking **[Repo]**

| Type | Unit | Behaviour |
|---|---|---|
| PDF | Page | One chunk per page; pages over 1,500 characters are split by paragraph, then sentence, then fixed windows. No merging across pages. |
| PPTX | Slide | One chunk per slide; same split for oversized slides. |
| DOCX | Paragraph | Paragraphs are grouped up to 1,000 characters. Heading styles are ignored. Tables are not extracted. |
| TXT / MD | Line | Lines are grouped up to 1,000 characters. Markdown headings are ignored. |

Overlap of 100 characters exists only in the sentence-level and fixed-window fallbacks. Limits are in characters, while the model's limit is in tokens.

### 8.5 Chunking options

| Criterion | Fixed-size windows | Recursive character splitting | Structure-aware (current approach, refined) | Semantic or LLM chunking |
|---|---|---|---|---|
| Accuracy | Splits mid-thought | Better boundaries | Boundaries match pages, slides, headings; best evidence display | Mixed published results; no consistent win over good structural splitting **[Hypothesis; no single authoritative source]** |
| Latency | Fastest | Fast | Fast | Embedding or LLM calls per boundary |
| Complexity | Minimal | Low | Moderate; per-format logic already exists | High |
| Evidence quality (P5) | Poor: no page or slide reference | Poor | Good: page, slide, heading path | Poor |
| Maintainability | High | High | Moderate | Low |

**Recommendation.** Keep structure-aware chunking and fix its measured problems:

1. **Token-aware budget.** Size chunks with the embedding model's tokenizer. Target about 200 tokens with a hard cap at the model limit minus the header (256 for the current model). This removes the 5.9 % truncation.
2. **Minimum size.** Merge chunks under about 30 tokens into a neighbour within the same structural unit. The local index has chunks as short as 8 characters.
3. **Consistent overlap.** One sentence of overlap between consecutive chunks split from the same unit. None across pages or slides.
4. **Heading path.** For DOCX use paragraph heading styles; for Markdown use `#` headings; record a `heading_path` per chunk. PDF heading detection is deferred.
5. **Chunk header.** Optional deterministic header (§7.8), gated by E-CTX-1.
6. **Locators.** Store page, slide, paragraph or line range per chunk as typed columns for evidence. Today only `unit_type` reaches LanceDB.
7. **Extraction gaps.** DOCX tables, PPTX speaker notes and tables, and non-UTF-8 text files (encoding detection with a fallback) are low-cost additions. PDF tables and OCR are deferred.

Record a `chunker_version` and `embedding_model_id` in SQLite so that a change triggers a controlled rebuild (§9.5).

### 8.6 Parent-child retrieval

Small chunks for matching with larger parents for context is valuable when the output is a generated answer. Syami returns files and short passages. The structural unit (page, slide, section) already serves as a natural parent and can be fetched by neighbour expansion. No separate parent index is recommended for V1.

---

## 9. Storage and Infrastructure Research

### 9.1 SQLite

Suitable and should stay. It is transactional, single-file, built into Python, and the local build includes FTS5 and R-Tree **[Measured]**. Required changes **[Recommendation]**:

- `PRAGMA journal_mode=WAL` and a `busy_timeout`, so the worker and a search can read while a scan writes **[External, ref 20]**. One writer at a time remains a hard limit; keep write transactions short by committing the scan in batches of a few hundred files.
- `PRAGMA user_version` with ordered, idempotent migration functions. This replaces the ad hoc `PRAGMA table_info` check and still avoids a migration framework.
- New columns: `scope_id`, `display_path` (original case), `file_id` (volume serial and file index), `attempt_count`, `next_attempt_at`, `indexed_content_hash`, `vector_state`, `text_chars`, `chunk_count`. New status `no_text`. A `meta` table for `embedding_model_id`, `chunker_version`, `vector_schema_version`, `app_version`.
- Index on `(extension, modified_at)` for metadata-dominant queries.

### 9.2 LanceDB

| Criterion | LanceDB (current) | SQLite FTS5 + sqlite-vec | Separate engines (e.g. Tantivy + FAISS/hnswlib) |
|---|---|---|---|
| Accuracy | BM25 full-text with phrase support when configured; exact and ANN vector search | FTS5 BM25 **[External, ref 20]**; sqlite-vec is brute-force in stable releases, ANN indexes are alpha **[External, ref 19]** | Best-in-class individually |
| Latency | 97 ms exact at 100k chunks, 8 ms full-text **[Measured]** | Unmeasured here; brute force at 100k × 384 should be the same order **[Hypothesis]** | Unmeasured |
| Resource usage | 193 MB package + 82 MB pyarrow **[Measured]** | A few MB extension | Two libraries |
| Consistency with identity store | Separate store; needs reconciliation | Same file and same transaction as identity. Removes the whole class of cross-store inconsistency | Three stores |
| Complexity | One embedded engine for both modalities; versioned storage needs maintenance | One database; vector search is a virtual table | Highest |
| Maintainability | Active project; API has shifted between releases (deprecation warning seen on `create_index`) **[Measured]** | sqlite-vec is pre-1.0 **[External, ref 19]** | Two upgrade tracks |
| Privacy | Local | Local | Local |
| Migration cost | None | Rewrite of the store and its tests | Rewrite |

**Recommendation.** Keep LanceDB. It works, the retrieval infrastructure and tests exist, and measured query performance is comfortably inside the budget. Its problem is the write path, which is Syami's code, not the engine.

The SQLite-only alternative has one real advantage: transactional consistency between identity and retrieval data. It is recorded as the fallback, to be evaluated (E-STORE-1) only if LanceDB's package size or storage maintenance becomes a release blocker. P3 makes such a switch safe: the vector store is rebuildable.

### 9.3 Vector-store write path v2 **[Recommendation]**

The 569 MB result came from four habits: one small write per document, a delete before every add, re-optimizing the full-text index every 50 unindexed rows, and never pruning versions. Lance keeps every version's files until cleanup is requested, and compaction alone increases disk use until old versions are removed **[External, ref 15]**.

1. **Explicit Arrow schema** for both tables, created once. Never infer.
2. **Never overwrite on open failure.** Distinguish "table does not exist" (create) from "table failed to open" (raise). Remove G1.
3. **Batch by run, not by document.** The worker accumulates rows for a batch of documents (proposed: up to 2,000 chunks or 50 documents), then performs one delete for all their ids and one add.
4. **One maintenance step per run:** `optimize(cleanup_older_than=<short retention>)` after the last batch, and on a schedule. With a single writer process a retention of minutes is safe; LanceDB's default protects concurrent writers Syami does not have **[External, ref 15]**.
5. **Errors surface.** Search methods raise a typed `ChannelUnavailable`; the coordinator converts it to a degraded channel. No bare `except`.
6. **Projections.** Chunks: `document_id`, `chunk_index`, `text`, `vector`, `extension`, `modified_at`, `size`, locators, `heading_path`. Documents: `document_id`, `name_text`, `name_vector` (if E-CHAN-1 keeps it), `extension`, `modified_at`, `size`. Drop `title`, `source_path` and `document_type` from chunks; they are hydrated from SQLite. A rename then touches one row in `documents` and none in `chunks`.
7. **Filter builder.** A function from validated predicate objects to a filter string, with whitelisted column names, typed literals and escaped strings. No raw strings cross the boundary.
8. **Indexes.** Full-text as in §7.2. Scalar indexes on `document_id` (for deletes and `IN` filters) and `extension`. Vector index only above a threshold (§9.4).

### 9.4 Vector index selection

Exact search needs no build, no tuning and gives perfect recall. Keep it while content-vector p95 stays under 150 ms **[Target]**, which on this machine holds to about 100,000 chunks. Above that, build `IVF_HNSW_SQ` (measured: 15.8 s build, 10 ms p50). Before enabling, measure recall@200 against exact search on real embeddings (E-ANN-1), because the measurement here used random vectors. Slower machines reach the threshold sooner; the trigger is latency, not row count.

### 9.5 Consistency, rebuild and synchronization **[Recommendation]**

SQLite decides what should exist; LanceDB is brought into line. No two-phase commit is needed, only idempotent operations and a reconciler.

```mermaid
stateDiagram-v2
    [*] --> pending: discovered or content changed
    pending --> processing: claimed (lease with timestamp)
    processing --> completed: vectors written, then SQLite commit
    processing --> no_text: extraction produced no text
    processing --> failed: error, attempt_count + 1
    processing --> pending: lease expired (crash recovery)
    failed --> pending: backoff elapsed and attempts remain
    completed --> pending: content hash changed
    completed --> deleted_pending: file gone (tombstone committed)
    deleted_pending --> [*]: vectors deleted, then row removed
    pending --> unsupported: no extractor for this type
```

- **Write order for processing:** replace vectors for the document id (idempotent), then commit `completed` with `indexed_content_hash`. A crash between the two leaves `processing`; the lease expires and the work repeats harmlessly.
- **Delete order:** mark the row `deleted_pending` and commit; delete from LanceDB; remove the row. A crash leaves a tombstone the reconciler finishes.
- **Rename:** commit SQLite; update the one `documents` row in LanceDB; on failure set `vector_state = stale_projection` for the reconciler.
- **Reconciler:** at startup and after each run, compare the set of document ids in SQLite `completed` with the ids in each LanceDB table. Delete orphans, re-queue missing, refresh stale projections. Report counts. This is also the index-consistency metric (§11.6).
- **Content change:** delete the document's chunks when the change is detected, not when reprocessing finishes, so stale text is never served (G10). The filename remains searchable.
- **Rebuild:** `syami rebuild-index` drops both LanceDB tables and sets every supported document to `pending`. Triggered automatically when `embedding_model_id`, `chunker_version` or `vector_schema_version` in `meta` differ from the running code.

### 9.6 Scanning and incremental updates **[Recommendation]**

- **Directory errors.** Pass `onerror` to the walk (or use `os.scandir` recursion, which was three times faster: 126,000 against 42,600 files/s **[Measured]**). A subtree that could not be listed is recorded, and deletion reconciliation skips documents under that subtree only. Fixes G2 and G5 together: errors are scoped, not global.
- **Move detection.** Use the NTFS file identity (`st_dev`, `st_ino`) as the primary signal **[External, ref 21]**: same identity at a new path is a move. Fall back to content hash only when the old path no longer exists at decision time. Fixes G4. Resolve moves at the end of the scan, after all paths are known.
- **Hash policy.** Hash only files with a supported extension, and only when size or mtime changed. SHA-256 runs at 1.9 GB/s in memory **[Measured]**, so disk read speed is the real cost; skipping unsupported files removes most of it. Unsupported files keep a metadata row so name and metadata search still find them. This preserves identity reliability for every file Syami can process.
- **Scan transaction.** Commit every few hundred files.
- **Triggers.** V1: scan at startup, on a configurable interval, and on demand. A filesystem watcher (`ReadDirectoryChangesW`, usually through the `watchdog` package **[External, ref 26]**) is deferred: it adds a dependency, buffer-overflow handling and a rescan fallback anyway.

### 9.7 Scaling characteristics

| Dimension | Expected behaviour | Basis |
|---|---|---|
| Vector storage | ~1.9 KB per chunk including text | **[Measured]** 193 MB / 100k |
| Exact vector latency | Linear in chunk count | **[Measured]** |
| Full-text latency | Near-flat to 100k chunks | **[Measured]** |
| Embedding time | Linear; 76 chunks/s on this CPU | **[Measured]** |
| SQLite | Millions of rows are routine; identity lookups are indexed | **[External, ref 20]** |
| Practical V1 ceiling | About 100k chunks before an ANN index is needed on this class of machine | **[Measured]**, slower CPUs lower |

---

## 10. Performance Engineering Strategy

### 10.1 Measured baseline **[Measured]**

| Stage | Result |
|---|---|
| Directory walk + stat | 42,600 files/s (`os.walk`), 126,000 files/s (`os.scandir`), warm cache |
| SHA-256 | 1.9 GB/s in memory |
| Embedding stack import + model load | 6.2 s + 5.6 s |
| Chunk embedding, CPU | 76 chunks/s |
| Query embedding, CPU | p50 6.2 ms, p95 8.1 ms |
| LanceDB bulk add | 100,000 rows in under 1 s |
| Full-text index build | 1.2 s at 100,000 chunks |
| Existing per-document write | 131 ms p50, 837 ms p95, degrading with table size; 104 ms p50 with auto-optimize off |
| Exact vector search, top-200 | 20 / 61 / 97 ms p50 at 10k / 50k / 100k chunks |
| Full-text search, top-200 | 7–8 ms p50 |
| Deterministic planning | 0.11 ms p50 |
| LLM planning (benchmarked design, GPU) | ~3.5 s server time; +2 s `localhost` delay as coded; +3.3 s cold |
| Process memory with model and LanceDB | ~650 MB steady, ~1 GB peak |
| LLM VRAM | 3.75 GB |

Not measured: extraction and chunking time per format, end-to-end search (no search exists), behaviour on a CPU-only or 8 GB machine, cold-cache disk scans, ANN recall on real vectors.

### 10.2 Estimated end-to-end search budget **[Hypothesis]**

Composed from measured parts for 50,000 chunks, warm, sequential: planning 0.2 ms + query embedding 6 ms + two full-text queries 16 ms + content vector 61 ms + filename vector ~5 ms + SQLite identity, metadata and hydration ~5 ms + ranking ~1 ms ≈ 95 ms. The strict lane adds up to the same again if run sequentially; running channels concurrently should bring the total near the slowest single query. This is an estimate until R6 exists.

### 10.3 Proposed targets **[Target]**

Reference machine: the measurement machine without GPU use. A second, lower reference (4 cores, 8 GB RAM, no GPU, SATA SSD) must be defined and measured before release; targets for it are to be set from data.

| Metric | Proposed target |
|---|---|
| Warm search, no LLM, 50k chunks | p50 ≤ 150 ms, p95 ≤ 400 ms |
| Warm search, no LLM, 100k chunks | p95 ≤ 600 ms |
| Time to first result from a resident process | Same as warm |
| Cold start of the resident process to ready | ≤ 15 s with torch; ≤ 5 s is the goal for an ONNX path |
| Scan of 50,000 unchanged files | ≤ 10 s warm cache |
| Indexing throughput, CPU | ≥ 60 chunks/s end to end |
| First index of 2,000 documents (~60k chunks) | ≤ 30 minutes, resumable |
| Resident memory, idle with model loaded | ≤ 800 MB |
| Index size on disk after maintenance | ≤ 3 KB per chunk |
| Disk growth during indexing | ≤ 2× the final size at any moment |
| LLM assist, when enabled | added p95 ≤ 1.5 s, never blocking first results |

### 10.4 Instrumentation **[Recommendation]**

- **Stage timers.** A small context manager records `perf_counter_ns` spans into a per-request trace object: `plan`, `embed_query`, each channel, `maxp`, `fuse`, `metadata`, `hydrate`, `evidence`, `total`. The trace is attached to `SearchResult` diagnostics and written to the log at debug level. No external tracing dependency.
- **Indexing counters.** Per run: files seen, hashed, new, changed, moved, deleted; per document: extract, chunk, embed and write milliseconds, chunk count, bytes. Stored in a `run_stats` table so throughput history survives.
- **Resource sampling.** Working-set and peak via the Windows process API (as used for the measurements here), GPU memory via `nvidia-smi` when present, index size by directory walk. Sampled at run boundaries, not continuously.
- **Benchmark harness.** `benchmarks/` with a synthetic-scale generator, fixed seeds and a JSON result file per run, including machine description, package versions and git commit. Cold and warm runs are separated: cold means a new process and, for disk, a note that the OS cache state is uncontrolled.
- **Percentiles.** Report p50, p90, p95 and max with the sample count. At least 200 samples per configuration for latency claims. The measurements in this document used 20–80 samples and are indicative.
- **Regression guard.** A fast subset (10k chunks) runs in CI-style checks with generous thresholds; the full set runs before a release.

### 10.5 Known optimization opportunities, in priority order

1. Vector-store write path (§9.3): the largest indexing-time and disk win.
2. Resident process so the model is loaded once (§13.3).
3. Concurrent channel execution.
4. Skip hashing of unsupported files; `os.scandir`.
5. ONNX backend for cold start and package size (E-ONNX-1).
6. Select only needed columns in search (the store currently returns vectors with every hit; cost measured as small, about 4 ms at 100k).
7. `127.0.0.1` for any local model endpoint.

---

## 11. Evaluation and Benchmarking Framework

### 11.1 Structure

Four datasets, kept under `eval/` with versioned manifests. Results are written as JSON with the dataset version, git commit, configuration and machine.

| Dataset | Purpose | Size | Location |
|---|---|---|---|
| **P-set** planner queries | Query interpretation | ≥ 200 queries | In repo |
| **C-pub** public corpus + qrels | Retrieval quality, reproducible | 300–500 documents, ≥ 150 queries | Manifest and qrels in repo; documents fetched or generated by script |
| **C-priv** private corpus + qrels | Retrieval quality on real files | The user's own documents, ≥ 60 queries | Outside the repo, never committed |
| **S-syn** synthetic scale | Performance | 10k / 50k / 100k / 250k chunks | Generated |

### 11.2 Ground-truth construction

**P-set.** Start from the existing 60. Re-label under a written labelling guide that resolves the inconsistencies in §6.2 (hyphenated tokens, quoted filenames, dotfiles). Each label records, per span, its role and, per predicate, the field, value set and enforcement. Add: (a) a *natural* slice of at least 80 queries written by the user from memory about real files, before looking at them, to estimate the real distribution; (b) regression cases for every defect in §5.3; (c) the adversarial slice, kept separate. Report every metric per slice and never as a single blended number. Freeze a held-out third that is not inspected during rule development.

**C-pub.** A script assembles openly licensed documents across PDF, DOCX, PPTX, Markdown and text: papers, lecture slides, reports, manuals, notes. File modification times are set by the script so date predicates are testable. Include near-duplicates, same-topic clusters, files with uninformative names (`scan0001.pdf`, `Document1.docx`) and files with informative names. Queries follow the categories already listed in Plan §13 and each names its target file or files. Known-item queries have one relevant document; topical queries have graded relevance (2 = target, 1 = on-topic). Queries are written by a person. LLM-drafted queries are allowed only if each is reviewed and marked as such, because synthetic queries tend to reuse document wording and flatter lexical retrieval.

**C-priv.** The user writes queries about their own files and records the target path. This is the only set that reflects the real task. Qrels reference content hashes so that renames do not break them.

**Incorrect-memory cases.** For metadata escape, take known-item queries and add a deliberately wrong type, date or size. The target is unchanged.

### 11.3 Retrieval quality metrics

For each: what, why, how, acceptable.

| Metric | What it measures | Why it matters | Calculation | Proposed acceptable result **[Target]** |
|---|---|---|---|---|
| Success@1 (identity) | Whether an exact filename, stem or path query puts the file first | The cheapest promise a file finder makes | Fraction of identity queries with the target at rank 1 | ≥ 0.98 |
| MRR@10 | How high the first relevant file is | Primary metric for known-item search **[External, ref 28]** | Mean of 1/rank of first relevant, 0 beyond 10 | ≥ 0.75 on C-pub known-item; baseline to be set on C-priv |
| Recall@10, Recall@20 | Whether the target is on the first screen or two | A file not shown is a failed search | Fraction of relevant documents in the top K, averaged over queries | Recall@10 ≥ 0.90, Recall@20 ≥ 0.95 known-item |
| Precision@5 | How much of the first screen is relevant | Matters for topical queries with several relevant files | Relevant in top 5 divided by 5 | Report only; depends on relevant-set size |
| nDCG@10 | Graded ranking quality | Rewards putting the best file above merely related ones **[External, ref 29]** | DCG with gains 2^rel − 1 and log2 discount, divided by ideal DCG | ≥ 0.70 on topical queries |
| Metadata-escape Recall@20 | Whether a wrong remembered type, date or size hides the file | Direct test of P7 | Recall@20 on the incorrect-memory slice | Within 0.05 of the same queries without the wrong clue |
| Zero-result rate | Queries returning nothing although a target exists | Silent failure | Count / queries with a target | ≤ 0.01 |
| Evidence accuracy | Whether stated evidence is true | P5 | For sampled results, each evidence item is checked mechanically against stored data (phrase present, predicate true) | 1.00; any false evidence is a defect |

Report 95 % bootstrap confidence intervals over queries. Compare configurations with a paired test on per-query differences (paired bootstrap or randomization). Do not claim an improvement the interval does not support.

### 11.4 Query interpretation metrics

| Metric | What | Why | Calculation | Proposed acceptable **[Target]** |
|---|---|---|---|---|
| Constraint extraction precision | Share of emitted predicates and probes that are labelled | False constraints mislead ranking | Micro-averaged over (field, value-set) pairs | ≥ 0.97 natural slice |
| Constraint extraction recall | Share of labelled constraints emitted | Missed clues waste what the user remembered | Same pairs | ≥ 0.85 natural slice |
| Enforcement accuracy | Whether enforcement matches the label | Wrong enforcement is how a clue becomes a filter | Exact match on emitted-and-labelled predicates | ≥ 0.95; over-enforcement to `MANDATORY` must be 0 |
| Topical fidelity | Whether topical text keeps the content words | Topic loss was the main real harm found | Token-level recall and precision against labelled topic tokens after normalization | Recall ≥ 0.98, precision ≥ 0.85 |
| Plan correctness | All of the above hold for a query | Summary only | Conjunction with stated thresholds per component | Report per slice; not a release gate by itself |
| Harmful-plan rate (structural) | Plans with an unlabelled `MANDATORY` predicate, or a labelled topic token removed | Fast proxy | Count / queries | 0 unlabelled mandatory; ≤ 0.01 topic loss |
| Harmful-plan rate (retrieval) | Plans that push the target out of the top 10 when the reference plan keeps it in | The definition that matters | Run retrieval with the system plan and with the gold plan; count queries where rank goes from ≤ 10 to > 10 | ≤ 0.01 natural slice |
| Ambiguity handling accuracy | Whether ambiguous inputs are flagged and left unconstrained | P7, P10 | On queries labelled ambiguous: no hard or strict constraint from the ambiguous span, and a diagnostic is present | ≥ 0.95 |

The distinction between a harmless plan difference and a harmful one is made by the last-but-one row, not by field comparison.

### 11.5 LLM reliability metrics (only if R9 is built)

| Metric | Calculation | Proposed acceptable **[Target]** |
|---|---|---|
| Invocation frequency | Assist calls / queries, natural slice | ≤ 0.10 |
| Structured-output validity | Responses that parse and satisfy the schema / calls | ≥ 0.995 |
| Hallucinated-constraint rate (raw) | Raw outputs with a constraint not grounded in a query span / calls | Report; this is the validator's workload. 28 of 60 needed correction in the existing run |
| Hallucinated-constraint rate (post-validation) | Same after validation | ≤ 0.01 |
| Harmful-change rate | Queries where the merged plan lowers the target from ≤ 10 to > 10 relative to the deterministic plan | ≤ 0.01 |
| Beneficial-change rate | The reverse | Must exceed harmful-change rate with a supported interval |
| Timeout rate | Calls exceeding the budget / calls | ≤ 0.05 warm |
| Fallback rate | Calls ending in any non-merge outcome / calls | Report by cause |
| Latency | p50, p90, p95 added wall time, cold and warm | p95 ≤ 1.5 s warm |
| Stability | Same input, same model digest, 5 runs: identical output share | ≥ 0.99 at temperature 0 |

### 11.6 Performance and system-reliability metrics

Performance metrics and targets are in §10.3. Procedure: S-syn at each scale, 200 queries drawn from C-pub, cold and warm, three repetitions, report median of medians and worst p95.

| Reliability metric | What and how | Proposed acceptable **[Target]** |
|---|---|---|
| Index consistency | After any run: ids in SQLite `completed` versus ids in each LanceDB table. Count orphans and missing | 0 and 0 after reconciliation |
| Stale-record rate | Searchable chunks whose document's `indexed_content_hash` differs from the current file hash, sampled | 0 after a completed run |
| Failure recovery | Kill the process at injected points (after claim, mid-embed, after vector write, mid-delete, mid-scan) and restart | Every case converges to a consistent state with no manual step |
| Reprocessing correctness | Modify, rename, move, copy, delete and restore files in a fixture tree; assert SQLite rows, LanceDB rows and search results after each step | All assertions pass |
| False-deletion safety | Make a subtree unreadable during a scan | No document under it is deleted |
| Storage hygiene | Table versions and file count after maintenance | ≤ 5 versions, size within §10.3 |

### 11.7 Required ablations

The five in Plan §15 stand. Add: title-vector channel on/off (E-CHAN-1); content index with and without positions and stop words (E-FTS-1); chunk header on/off (E-CTX-1); metadata caps old versus rescaled (E-META-1); fusion variants (E-FUSE-1).

### 11.8 Experiment catalogue

| ID | Question | Decides |
|---|---|---|
| E-SCALE-1 | Chunks per document and total chunks on a real personal corpus | Scale assumptions, ANN threshold |
| E-FTS-1 | Size and latency cost of positions and stop-word retention | Content index configuration |
| E-FTS-2 | Does an n-gram filename index improve partial-name recall without flooding results | Filename tokenizer |
| E-CHAN-1 | Does the filename vector channel change MRR@10 | Keep or remove the channel |
| E-TITLE-1 | Do document-internal titles improve known-item metrics | Extraction scope |
| E-AGG-1 | Clue-coverage aggregation versus plain MaxP on multi-clue queries | Aggregation rule |
| E-META-1 | Metadata caps and weights | Parameters |
| E-FUSE-1 | RRF versus weighted RRF versus convex combination | Fusion default |
| E-CTX-1 | Deterministic chunk header | Chunk text format |
| E-EMB-1 | Embedding model bake-off | Model |
| E-ONNX-1 | Torch versus ONNX fp32 versus ONNX int8 | Runtime and package |
| E-ANN-1 | ANN recall@200 on real embeddings | Index type and parameters |
| E-RERANK-1 | Cross-encoder gain versus CPU latency | Post-V1 reranker |
| E-STORE-1 | SQLite FTS5 + sqlite-vec parity | Only if LanceDB blocks release |
| E-LLM-1 | Residual interpretation failures and assist benefit | Whether R9 is built |
| E-LLM-2 | CPU-only LLM latency | Whether the assist is offered without a GPU |
| E-LLM-3 | Smaller models of the same family | Assist model |
| E-LOWSPEC-1 | All performance targets on the lower reference machine | Release targets |

---

## 12. Technology and Algorithm Decision Records

Each record gives the recommendation, rationale, evidence, limits and the conditions for change. Comparison tables are in the sections cited and are not repeated.

### DR-1 Query interpretation: deterministic always-on; LLM as optional conditional assist

- **Existing decision.** V1 has no LLM gatekeeper (Architecture §4). The handoff reopened the question.
- **Original rationale.** Latency, determinism, no hallucinated constraints.
- **Limitation.** Fixed rules misread file-type words used as topics.
- **Recommendation.** Deterministic planner v2 (§6.6). LLM assist deferred to R9 behind E-LLM-1 (§6.7). Comparison: §6.5.
- **Rationale and evidence.** The damaging deterministic failures are one phenomenon that rules can address, and the validator that makes the LLM path safe already encodes those rules. The benchmark does not separate B from C (p ≈ 0.79). LLM server time is 0.7–3.5 s on a GPU most users lack. 28 of 60 raw LLM plans needed correction.
- **Limitations.** Rules will still miss constructions nobody anticipated. The natural query distribution is unknown.
- **Change when.** E-LLM-1's gate is met.
- **Migration.** None for V1. The experimental LLM module moves out of the production package (§14, R0).

### DR-2 LLM integration: direct HTTP to local Ollama; no orchestration framework

- **Recommendation.** §6.8. Use `127.0.0.1`. Pydantic for schema and parsing.
- **Evidence.** One stateless call; existing implementation is ~50 lines; 2 s `localhost` delay measured.
- **Limitations.** Syami depends on the user installing Ollama for the optional feature.
- **Change when.** A multi-step conversational mode is approved, and a hand-written state machine proves inadequate.

### DR-3 Planner structure: span annotation and resolution instead of sequential mutation

- **Existing decision.** Sequential regex extraction over a mutating string.
- **Limitation.** G25 corruption; source spans are unreliable; ordering of rules changes results.
- **Recommendation.** §6.6 item 1.
- **Trade-off.** A rewrite of `planning.py` internals. The `SearchQueryPlan` contract and public `plan()` signature are unchanged, and the existing 29 + 16 planner tests carry over as the regression suite.
- **Change when.** Not expected.

### DR-4 Topical text: retain uncertain words (P10)

- **Existing decision.** Strip every recognized metadata word and a long list of function words.
- **Limitation.** G27, G29: topic loss on common queries.
- **Recommendation.** §6.6 items 3–4.
- **Evidence.** Reproductions in §5.3; H33, H47 analysis in §6.2.
- **Limitation.** Slightly noisier BM25 queries. To be confirmed harmless by ablation on the natural slice.
- **Change when.** The ablation shows retained words reduce MRR@10.

### DR-5 Fusion: RRF k = 60, equal weights, as the V1 baseline

- **Recommendation and comparison.** §7.4.
- **Change when.** E-FUSE-1 shows a supported gain for an alternative.

### DR-6 Aggregation: MaxP, with clue-coverage for multi-clue queries under evaluation

- §7.5. **Change when** E-AGG-1 decides.

### DR-7 Metadata adjustment: rescale to the fused-score range

- **Existing decision.** +0.08 / −0.03 absolute.
- **Limitation.** Exceeds the maximum possible RRF score of 0.066 (§7.6).
- **Recommendation.** Normalize, then apply fractional caps. Parameters from E-META-1.
- **Migration.** None; ranking is unimplemented.

### DR-8 Reranking: none in V1

- §7.7. **Change when** E-RERANK-1 passes after V1.

### DR-9 Embedding model: keep `all-MiniLM-L6-v2` for the V1 baseline; bake-off in R8

- **Comparison.** §8.2.
- **Rationale.** No evidence yet on Syami data; switching costs a full re-embed; candidates are drop-in at 384-d.
- **Limitations.** 256-token limit; lower public retrieval scores than newer small models.
- **Change when.** E-EMB-1 shows a significant gain within the throughput bound.
- **Migration.** `embedding_model_id` in `meta` triggers an automatic rebuild.

### DR-10 Chunking: structure-aware, token-budgeted

- **Comparison.** §8.5. **Recommendation.** §8.5 items 1–7.
- **Evidence.** 5.9 % truncation; 8-character chunks; locators lost.
- **Migration.** `chunker_version` triggers a rebuild.

### DR-11 Identity store: SQLite, with WAL, versioned migrations and lifecycle columns

- §9.1. **Change when.** Not expected.
- **Migration.** Ordered migrations keyed on `user_version`. The existing column-detection logic becomes migration 1.

### DR-12 Retrieval store: keep LanceDB; rewrite the write path

- **Comparison.** §9.2. **Recommendation.** §9.3.
- **Evidence.** Query latency adequate; 569 MB → 10 MB with batching and cleanup.
- **Limitations.** Two stores require reconciliation; 275 MB of packages.
- **Change when.** E-STORE-1 is triggered by packaging or maintenance problems.
- **Migration.** New explicit schema means existing local LanceDB data is rebuilt, which P3 permits. The local index holds 11 documents.

### DR-13 Vector index: exact search until latency requires ANN

- §9.4. **Change when.** Content-vector p95 exceeds 150 ms on the user's machine.

### DR-14 Move detection: file identity first, hash second

- **Existing decision.** Content hash only.
- **Limitation.** G4; hashing cost on every new path.
- **Recommendation.** §9.6.
- **Limitations.** File identity is stable on NTFS; on FAT/exFAT and some network shares it is not, so the hash fallback remains. Cross-volume moves are always hash-detected.
- **Change when.** Testing shows unstable identities on a common configuration.

### DR-15 Cross-store consistency: idempotent operations plus a reconciler

- §9.5. Alternative considered: an outbox table of pending LanceDB operations. Rejected for V1 as more machinery than a set-difference reconciler, given that every operation is idempotent by document id.

### DR-16 Process model: resident local process with a thin client

- §13.3. **Evidence.** 12 s cold start.
- **Change when.** E-ONNX-1 brings cold start low enough that a one-shot process is acceptable.

### DR-17 Evaluation before tuning

- **Existing decision.** Evaluation is Phase 8, after the interface.
- **Limitation.** Ranking, evidence and parameters would be built without measurement.
- **Recommendation.** Build datasets and metrics in R3, in parallel with corrective work, so R5–R6 land with numbers.

---

## 13. Recommended Target Architecture

### 13.1 Components

```mermaid
flowchart TD
    subgraph Interface
        CLI["syami CLI (thin client)"]
        SVC["syami serve (resident process, 127.0.0.1 only)"]
    end
    subgraph Application
        COORD["SearchCoordinator"]
        PLAN["QueryPlanner v2 (spans -> resolver)"]
        RANK["ranking.py (MaxP, fusion, metadata, ordering) - pure"]
        EVID["evidence.py - pure"]
        SCAN["ScanService"]
        PROC["ProcessingService + Worker"]
        RECON["Reconciler"]
        ASSIST["PlanAssist (optional, R9)"]
    end
    subgraph Domain
        DOM["search.py, document.py, config types"]
    end
    subgraph Infrastructure
        SQL[("SQLite (authoritative)")]
        VS[("LanceDB (derived)")]
        EMB["Embedder (torch or ONNX)"]
        FS["Scanner, hasher, file identity"]
        EXT["Extractors"]
        OLL["Ollama client (optional)"]
        CFG["Config + paths + logging"]
    end
    CLI --> SVC --> COORD
    COORD --> PLAN
    COORD --> RANK
    COORD --> EVID
    COORD --> SQL
    COORD --> VS
    COORD --> EMB
    COORD -. optional .-> ASSIST -.-> OLL
    SVC --> SCAN --> FS
    SCAN --> SQL
    SVC --> PROC --> EXT
    PROC --> EMB
    PROC --> VS
    PROC --> SQL
    SVC --> RECON
    RECON --> SQL
    RECON --> VS
    PLAN --> DOM
    RANK --> DOM
```

### 13.2 Query path

```mermaid
sequenceDiagram
    participant U as Client
    participant C as SearchCoordinator
    participant P as Planner v2
    participant S as SQLite
    participant E as Embedder
    participant V as LanceDB
    participant R as Ranking / Evidence
    U->>C: query text
    C->>P: plan(query)
    P-->>C: SearchQueryPlan + diagnostics
    alt identity, metadata or recent mode
        C->>S: identity / metadata query
    else standard mode
        C->>S: identity probes, mandatory path ids
        C->>E: embed_query(semantic_text)
        par channels, relaxed and strict lanes
            C->>V: filename BM25
            C->>V: content BM25 (terms + one phrase query per clue)
            C->>V: filename vector
            C->>V: content vector
        end
    end
    C->>R: MaxP, fuse, metadata adjust, identity ordering
    C->>S: hydrate top results
    C->>R: assemble evidence (with neighbour passages from V)
    C-->>U: SearchResult list + trace + degradations
```

Each engine call returns either a list or a typed failure. A failure becomes a degradation entry and the channel leaves the fusion denominator. SQLite failure is fatal for the request.

### 13.3 Process model **[Recommendation]**

Loading the embedding stack takes about 12 s **[Measured]**, so a process started per query is not usable. V1 runs one resident process, `syami serve`, that owns the model, the SQLite writer connection, the LanceDB handle, the scan schedule and the worker. It listens on `127.0.0.1` on a user-configurable port with a per-install random token in a user-only file, and never binds to another interface. The CLI is a thin client; `syami search` starts the server on demand if it is not running. Single-instance is enforced with a lock file in the data directory. A graphical front end, if approved (§18), talks to the same local API.

### 13.4 Configuration and data locations

- Data root: `%LOCALAPPDATA%\Syami\` with `syami.db`, `lancedb\`, `logs\`, `models\`, `config.toml`. Overridable by `SYAMI_HOME` for tests and portable use. Nothing is written beside the source or the executable.
- One typed, frozen config object built at the composition root from defaults, then `config.toml`, then environment. Components receive values through constructors. No module-level path constants.
- Parameters that §7 and the plan call provisional (budgets, k, caps, thresholds, chunk sizes) live in one `search_params` section with their evaluation status noted in comments.

### 13.5 Module layout (target)

```text
src/syami/
  domain/            document.py, search.py, config.py
  application/
    indexing/        scan.py, reconcile.py
    documents/       chunker.py, processing.py, worker.py, scheduler.py, processor.py
    exclusion/       policy.py
    search/          planning/ (annotators.py, resolver.py, planner.py),
                     ranking.py, execution.py, evidence.py, assist.py (R9)
  infrastructure/
    database/        db.py, migrations.py
    vector/          lancedb_store.py, schema.py, filters.py
    embedding/       embedder.py
    documents/       *_processor.py
    filesystem/      scanner.py, hasher.py, identity.py
    llm/             ollama_client.py (R9)
    runtime/         config_loader.py, paths.py, logging_setup.py
  interface/         cli.py, server.py, api_types.py
experiments/         former experimental_planning.py, llm_planning.py, benchmark scripts
eval/                datasets, scorers, runners
benchmarks/          performance harness
```

---

## 14. Phased Implementation Roadmap

### 14.1 Mapping from the existing plan

| Existing phase | Status | Disposition |
|---|---|---|
| 0 Contracts | Complete | Keep. Small additions in R2 and R5 (typed channel failure, locators, set-valued predicates). |
| 1 SQLite identity | Complete | Keep. Extended by R0 and R1 through migrations. Not rebuilt. |
| 2 Deterministic planning | Complete with defects | Revised in R4. Contract and tests kept; extraction internals replaced (DR-3). |
| 3 LanceDB infrastructure | Partial | Revised in R2. Search methods kept; write path, schema, filters and error semantics replaced (DR-12). |
| 4 Ranking | Not started | R5, with DR-7. |
| 5 Execution | Not started | R6. |
| 6 Evidence and degradation | Not started | R6. |
| 7 Interface | Not started | R7. |
| 8 Evaluation | Not started | Moved earlier as R3 (DR-17). |

Justification for touching working components: Phase 2 produces corrupted output on ordinary queries (G25–G30); Phase 3's write path is unusable at scale (G3) and can destroy a table (G1). Everything else that works is extended, not rebuilt.

### 14.2 Dependency graph

```mermaid
flowchart LR
    R0["R0 Baseline + safety"] --> R1["R1 Lifecycle correctness"]
    R0 --> R2["R2 Vector store v2"]
    R0 --> R3["R3 Evaluation harness"]
    R0 --> R4["R4 Planner v2"]
    R2 --> R5["R5 Ranking"]
    R3 --> R5
    R4 --> R6["R6 Execution + evidence"]
    R5 --> R6
    R1 --> R6
    R6 --> R7["R7 Interface + resident process"]
    R7 --> R8["R8 Quality iteration"]
    R3 --> R8
    R8 -. gate E-LLM-1 .-> R9["R9 LLM assist (optional)"]
    R7 --> R10["R10 Productization + release"]
    R8 --> R10
```

R1, R2, R3 and R4 can proceed in parallel after R0. The execution protocol in Plan §21 (one step at a time, report changed files, stop) continues to apply.

### R0. Engineering baseline and data-safety fixes

| Field | Content |
|---|---|
| Objective | Make the project installable, testable and safe to run against real folders. |
| Existing components | `pyproject.toml`, `db.py`, `lancedb_store.py`, `processing.py`, `worker.py`, `scanner.py`, tests. |
| Architectural changes | Composition root and typed config (§13.4). Data root moves to `%LOCALAPPDATA%\Syami`. Experimental modules move to `experiments/`. |
| Technologies | pytest as a dev dependency; declared runtime dependencies with lower bounds matching the installed versions; stdlib `tomllib`, `logging`. No new runtime dependency. |
| Milestones | **R0.1** Declare dependencies; add dev group; `pytest` config; `tests/conftest.py` with a session-scoped embedder fixture and temp data root. **R0.2** Config, paths, logging setup. **R0.3** Injectable `db_path`/connection factory in processing and worker (G12). **R0.4** Remove overwrite-on-open-failure; typed store errors; remove bare excepts (G1, G23). **R0.5** `os.walk(onerror=…)` and scoped deletion guard (G2, interim form). **R0.6** WAL, busy timeout, `user_version` migrations (G16). **R0.7** Move experiments out of the package (G39). |
| Files | `pyproject.toml`, `uv.lock`, `infrastructure/runtime/*` (new), `database/db.py`, `database/migrations.py` (new), `vector/lancedb_store.py`, `documents/processing.py`, `documents/worker.py`, `filesystem/scanner.py`, `tests/conftest.py`. |
| Depends on | Nothing. |
| Unit tests | Config precedence; migration from a pre-Phase-1 database (the local `syami.db` shape) to current; store raises on simulated open failure and does not create a table; scanner reports directory errors. |
| Integration tests | Fresh-environment install and import; full existing suite under pytest; scan of a tree with an unreadable subdirectory deletes nothing beneath it. |
| Evaluation | None. |
| Performance | Integration suite under 20 s (currently 57 s) through the shared embedder fixture. |
| Acceptance | `uv sync` on a clean machine followed by `pytest` passes. No code path can overwrite an existing LanceDB table. No test or run writes under the source tree. |
| Definition of done | Acceptance met; G1, G2 (interim), G12, G16, G23, G35–G39 closed; changed files reported. |

### R1. Indexing and lifecycle correctness

| Field | Content |
|---|---|
| Objective | Make scan, processing and deletion converge to a correct state after any interruption. |
| Existing components | `indexing.py`, `scanner.py`, `hasher.py`, `processing.py`, `worker.py`, `scheduler.py`, `db.py`. |
| Architectural changes | Lifecycle state machine of §9.5; `Reconciler`; scan split into walk, classify and end-of-scan move resolution; per-subtree error scoping. |
| Technologies | `os.scandir`; `st_dev`/`st_ino` file identity; `st_birthtime`; SHA-256 retained as fallback and content identity. |
| Milestones | **R1.1** Schema migration: `scope_id`, `display_path`, `file_id`, `attempt_count`, `next_attempt_at`, `indexed_content_hash`, `vector_state`, `no_text` status, `meta` table. **R1.2** Scanner: scandir, error scoping, original-case path, birth time (G2, G5, G13, G14). **R1.3** Move versus copy by file identity with hash fallback, resolved at end of scan (G4). **R1.4** Hash and process gating by supported extension; metadata rows for the rest (G11). **R1.5** Batched scan commits. **R1.6** Lease expiry and retry with backoff, capped attempts (G6, G7). **R1.7** `no_text` status (G9). **R1.8** Tombstoned deletes and reconciler (G8). **R1.9** Drop chunks on content change (G10). **R1.10** Scheduler also triggers scans. |
| Files | `application/indexing/scan.py`, `application/indexing/reconcile.py` (new), `filesystem/scanner.py`, `filesystem/identity.py` (new), `documents/processing.py`, `documents/worker.py`, `documents/scheduler.py`, `database/db.py`, `database/migrations.py`. |
| Depends on | R0. Reconciler's LanceDB side needs R2's id-listing method; land R1.8 after R2.2. |
| Unit tests | Classification table (unchanged, metadata-only, content change, move, copy, new) with a fake filesystem; backoff schedule; lease expiry; reconciler set arithmetic. |
| Integration tests | Fixture tree driven through create, modify, rename, move across folders, copy, delete, restore, case-only rename, locked file, unreadable subtree; kill-and-restart at each injected point of §11.6. |
| Evaluation | Reliability metrics of §11.6 all at target. |
| Performance | Rescan of 50,000 unchanged files ≤ 10 s warm **[Target]**; no hashing of unsupported files. |
| Acceptance | Every scenario converges without manual action; a copy never steals identity; an unreadable subtree never causes deletion; a crashed document is reprocessed on restart. |
| Definition of done | G2–G11, G13–G15 closed; reliability suite green. |

### R2. Vector store v2

| Field | Content |
|---|---|
| Objective | Bounded storage, safe filters, phrase search, honest failures. |
| Existing components | `lancedb_store.py`, `processing.py`, `test_lancedb_search.py`, `domain/search.py`. |
| Architectural changes | §9.3 in full. Typed `ChannelUnavailable`. Projections replace denormalized title/path. |
| Technologies | LanceDB 0.37.x, explicit pyarrow schema, `FTS(with_position=True, remove_stop_words=False)` for content, non-stemmed filename index, scalar index on `document_id`, `optimize(cleanup_older_than=…)`. |
| Milestones | **R2.1** `schema.py`; create-if-absent; `vector_schema_version` in `meta`. **R2.2** Batch writer API: `replace_documents(batch)`, `delete_documents(ids)`, `list_document_ids()`. **R2.3** Maintenance: `maintain()` with cleanup; called per run and on schedule. **R2.4** Projections and rename path touching one row. **R2.5** `filters.py` builder from predicates. **R2.6** FTS configuration and phrase/terms query methods taking multiple clues. **R2.7** Column selection in searches; typed failures. **R2.8** Worker batches across documents. **R2.9** `rebuild-index` operation. |
| Files | `vector/lancedb_store.py`, `vector/schema.py`, `vector/filters.py` (new), `documents/processing.py`, `documents/worker.py`, `domain/search.py`, tests. |
| Depends on | R0. |
| Unit tests | Filter builder: every operator, set values, escaping of quotes and wildcards, rejection of unknown columns. Schema round-trip. |
| Integration tests | Existing nine search tests adapted; phrase query hit and miss with fallback; filtered search on extension, time and size; rename updates one row; delete; 300-document write followed by maintenance; search during a write. |
| Evaluation | E-FTS-1 run and recorded. |
| Performance | 300 documents × 20 chunks: total write ≤ 10 s excluding embedding, disk ≤ 15 MB after maintenance, ≤ 5 versions **[Target]** (baseline 85.8 s, 569 MB, 897 versions). No degradation of per-batch time across the run. |
| Acceptance | Targets met; phrase queries work; no raw filter string accepted; a simulated table failure yields a typed error. |
| Definition of done | G3, G17–G23 closed; existing local index rebuilt through the new path. |

### R3. Evaluation harness

| Field | Content |
|---|---|
| Objective | Datasets, scorers and runners that make every later decision measurable. |
| Existing components | `scratch/` benchmark files, planner tests. |
| Architectural changes | `eval/` and `benchmarks/` trees. Scorers are pure functions with their own unit tests. |
| Technologies | Plain Python; numpy for bootstrap. No evaluation framework dependency. |
| Milestones | **R3.1** Labelling guide; re-label the 60; fix scorer (topical fidelity, enforcement, structural harm). **R3.2** Natural slice (≥ 80, user-written) and regression slice. **R3.3** C-pub builder script, manifest, ≥ 150 queries with qrels. **R3.4** Retrieval metric implementations with bootstrap intervals and paired tests. **R3.5** Runner that takes any `plan → ranked ids` callable, so it can score channel-level baselines before R6 exists. **R3.6** Performance harness and S-syn generator. **R3.7** C-priv tooling (query file format, qrels by content hash, results stored outside the repo). |
| Files | `eval/**`, `benchmarks/**`, `experiments/` (moved scripts). |
| Depends on | R0. R3.5 baselines need R2. |
| Unit tests | Each metric against hand-computed examples; scorer flags the H29 and H57 corruptions; bootstrap determinism with a seed. |
| Integration tests | End-to-end run on a 20-document mini-corpus committed to the repo. |
| Evaluation | Publish baseline numbers for: production planner and experimental planner on the re-labelled P-set; lexical-only and dense-only channel baselines on C-pub. |
| Performance | Full C-pub evaluation run under 5 minutes excluding indexing. |
| Acceptance | A single command produces a results file with all §11.3 and §11.4 metrics, per slice, with intervals. |
| Definition of done | Baselines recorded in the repo; the old scorer retired. |

### R4. Query planner v2

| Field | Content |
|---|---|
| Objective | A planner that does not corrupt, over-constrain or over-strip. |
| Existing components | `planning.py`, `experimental_planning.py`, `GroundingValidator` rules, planner tests. |
| Architectural changes | DR-3 and DR-4. Annotators and resolver. Set-valued predicates. Ambiguity diagnostics as structured objects, not strings. |
| Algorithms | §6.6 items 1–10. |
| Milestones | **R4.1** Span model, annotator interface, overlap resolver. **R4.2** Port quotes, paths, filenames, identifiers with experimental fixes. **R4.3** Type-word role rules and vocabulary. **R4.4** Temporal and size grammar extensions, `created_at`. **R4.5** Topical and semantic text construction under P10. **R4.6** Mode rules. **R4.7** Structured diagnostics. **R4.8** Remove the old extraction code. |
| Files | `application/search/planning/*`, `domain/search.py`, `tests/unit/test_query_planner.py`, `tests/unit/test_planner_regressions.py` (new). |
| Depends on | R0. Uses R3.1 scorer for acceptance. |
| Unit tests | All 29 production and 16 experimental planner tests; one regression test per reproduction in §5.3; property test: every emitted span lies inside the query and spans do not overlap; property test: every labelled topic token of the natural slice survives. |
| Integration tests | None. The planner has no I/O. |
| Evaluation | P-set, all slices. Targets of §11.4 on the natural slice; no slice worse than the production planner. |
| Performance | p95 ≤ 2 ms **[Target]** (baseline 0.17 ms; headroom for the span model). |
| Acceptance | §11.4 structural targets met; zero corrupted topical strings on the full P-set; held-out third scored once at the end. |
| Definition of done | G25–G34 closed; D5, D6 resolved; experimental planner retired. |

### R5. Ranking (pure)

| Field | Content |
|---|---|
| Objective | Deterministic, I/O-free ranking. |
| Existing components | `domain/search.py` candidate and result types. |
| Architectural changes | `ranking.py` as specified in Plan Phase 4, with DR-7 normalization and a fusion-function parameter. |
| Algorithms | MaxP; per-clue lexical aggregation with cap; RRF (k = 60, equal weights, failed channels excluded, healthy-empty included); normalized metadata adjustment; query-aware identity tiering; deterministic tie-breaks from the plan. |
| Milestones | **R5.1** MaxP and clue aggregation. **R5.2** Fusion interface and RRF. **R5.3** Metadata match functions and adjustment. **R5.4** Identity tier policy. **R5.5** Final ordering and ties. |
| Files | `application/search/ranking.py`, `tests/unit/test_ranking.py`. |
| Depends on | R2 (candidate shapes), R3 (for parameter work). |
| Unit tests | Everything listed in Plan Phase 4 acceptance, plus: adjustment can never lift a document with zero topical evidence above one ranked first in every channel; multi-clue coverage ordering; property test: output order is invariant to input list order. |
| Integration tests | None. |
| Evaluation | Offline replay: feed recorded channel outputs from R3.5 into ranking and report MRR@10 and Recall@10 against the single-channel baselines. |
| Performance | ≤ 2 ms for 1,000 candidates **[Target]**. |
| Acceptance | Fused ranking is at least as good as the best single channel on C-pub MRR@10, within the confidence interval. |
| Definition of done | Tests green; parameters in config with status comments. |

### R6. Search execution, evidence and degradation

| Field | Content |
|---|---|
| Objective | The first end-to-end search. |
| Existing components | Planner, store, `db.py`, embedder, ranking. |
| Architectural changes | `SearchCoordinator` (Plan Phase 5) and evidence assembly (Plan Phase 6) as in §13.2. Concurrent channels. Per-request trace. |
| Algorithms | Lanes per §7.10; candidate budgets from the plan as initial config; passage selection of at most two non-adjacent passages; neighbour lookup for display. |
| Milestones | **R6.1** SQLite metadata query matching planner semantics: path-contains on a segment, escaped `LIKE`, set-valued extension, created time (G20). **R6.2** Coordinator for identity, metadata-dominant and recent modes (SQLite only). **R6.3** Standard mode, relaxed lane, concurrent channels. **R6.4** Strict lane. **R6.5** Hydration and `no_text`/unsupported handling (name and metadata results still returned). **R6.6** Evidence and passages. **R6.7** Degradation mapping for each failure in Architecture §23. **R6.8** Trace. |
| Files | `application/search/execution.py`, `application/search/evidence.py`, `database/db.py`, tests. |
| Depends on | R1, R2, R4, R5. |
| Unit tests | Evidence builders against fixed inputs; degradation mapping table. |
| Integration tests | The flow in Plan Phase 5 acceptance; one test per failure mode with the fault injected at the infrastructure boundary; determinism (same query twice, identical output); evidence accuracy check on every returned item. |
| Evaluation | Full §11.3 metrics on C-pub and C-priv; the five plan ablations plus E-CHAN-1 and E-META-1. First retrieval-level harmful-plan measurement for R4. |
| Performance | §10.3 warm search targets at 50k chunks on S-syn. |
| Acceptance | §11.3 targets on C-pub, or a documented shortfall with a named cause; evidence accuracy 1.00; every failure mode yields a truthful partial result. |
| Definition of done | Results file committed; shortfalls logged as inputs to R8. |

### R7. Interface and resident process

| Field | Content |
|---|---|
| Objective | A usable product surface. |
| Existing components | Scheduler, worker, coordinator. |
| Architectural changes | §13.3. `interface/` layer with no search logic. |
| Technologies | Stdlib `argparse` and `http.server`, or a minimal ASGI stack if approved (§18). JSON API types defined once. |
| Milestones | **R7.1** `syami serve` with lifecycle, lock and token. **R7.2** CLI: `add-folder`, `remove-folder`, `exclude`, `scan`, `status`, `search`, `rebuild-index`, `doctor`. **R7.3** Result formatting with evidence, passages and locators; `--json`. **R7.4** Progress and status reporting for indexing. **R7.5** Auto-start and graceful shutdown; scheduler wiring. |
| Files | `interface/*`, composition root, tests. |
| Depends on | R6. |
| Unit tests | Argument parsing; API type serialization. |
| Integration tests | Start server, add a fixture folder, wait for indexing, search, stop; second instance refuses to start; unauthenticated request rejected. |
| Evaluation | None beyond R6. |
| Performance | CLI round trip overhead ≤ 50 ms over the coordinator time **[Target]**; cold start within §10.3. |
| Acceptance | A new user can index a folder and find a file using only documented commands. |
| Definition of done | Commands documented; smoke test scripted. |

### R8. Evidence-gated quality iteration

| Field | Content |
|---|---|
| Objective | Spend effort only where the evaluation shows a deficit. |
| Existing components | Chunker, embedder, extractors, ranking parameters. |
| Changes | Each is an experiment from §11.8 with a keep-or-revert decision recorded in the repo. |
| Milestones (ordered by expected value) | **R8.1** Token-aware chunking, minimum size, overlap, locators, heading paths (DR-10). **R8.2** Extraction gaps: DOCX tables, PPTX notes, text encodings, document-internal titles (E-TITLE-1). **R8.3** E-CHAN-1, E-META-1, E-AGG-1, E-FUSE-1 decisions. **R8.4** E-CTX-1 chunk header. **R8.5** E-EMB-1 model bake-off. **R8.6** E-ONNX-1 runtime. **R8.7** E-ANN-1 and automatic index threshold. |
| Files | `documents/chunker.py`, `infrastructure/documents/*`, `embedding/embedder.py`, config, eval records. |
| Depends on | R3, R7. |
| Unit tests | Chunker: no chunk exceeds the token cap; no chunk under the minimum except single-chunk units; locators correct; deterministic output. Extractors against small fixture files. |
| Integration tests | Rebuild triggered by `chunker_version` and `embedding_model_id` changes. |
| Evaluation | Each change reports the §11.3 metrics before and after with a paired test. |
| Performance | No change may breach §10.3 targets. |
| Acceptance | Every adopted change has a recorded, supported gain or fixes a measured defect. |
| Definition of done | Decision log complete; defaults updated. |

### R9. LLM plan assist (optional, gated)

| Field | Content |
|---|---|
| Objective | Resolve residual interpretation ambiguity without affecting default latency. |
| Gate | E-LLM-1 (§6.7). If the gate is not met, this phase is not built. |
| Existing components | `experiments/llm_planning.py`, `GroundingValidator`, planner diagnostics. |
| Architectural changes | §6.7. `assist.py` (pure merge rules) and `infrastructure/llm/ollama_client.py`. |
| Technologies | Ollama HTTP at `127.0.0.1`; Pydantic schema with enums; SQLite cache. |
| Milestones | **R9.1** Fix validator defects found in §6.2 and port it to operate on spans. **R9.2** Compact schema and prompt; offline evaluation on the P-set ambiguous slice. **R9.3** Client with timeout, health check, model-digest capture. **R9.4** Trigger and monotonic merge. **R9.5** Non-blocking refresh in the server and CLI. **R9.6** Cache. **R9.7** Settings: off by default, enabled only when Ollama and the model are detected. |
| Depends on | R4, R6, R7, R8. |
| Unit tests | Merge rules (cannot create `MANDATORY`, cannot remove topic tokens, cannot add ungrounded values); validator regression for H43, H44, H49, H50; cache keying. |
| Integration tests | Fake Ollama server: valid, invalid JSON, schema violation, slow, refused connection. Each ends in the documented outcome. |
| Evaluation | All of §11.5. |
| Performance | §10.3 assist targets; VRAM and cold-load figures recorded. |
| Acceptance | Beneficial-change rate exceeds harmful-change rate with a supported interval; harmful ≤ 1 %; default-off behaviour identical to R8. |
| Definition of done | Feature documented as optional with hardware guidance. |

### R10. Productization and release closure

This phase takes feature-complete software to something that can be handed to another person. Items marked **Essential** block the V1.0 release. Items marked **Optional** are post-V1.

#### R10.1 Installation and setup

| Item | Class | Detail |
|---|---|---|
| Per-user installer, no administrator rights | Essential | Installs under `%LOCALAPPDATA%\Programs\Syami`. Data under `%LOCALAPPDATA%\Syami`. Uninstaller removes the program and asks before removing data. |
| Bundled Python runtime | Essential | Users must not need Python. Freeze with PyInstaller in one-folder mode **[External, ref 27]**; one-file mode unpacks on every start and would worsen cold start **[Hypothesis]**. |
| Embedding model availability offline | Essential | Decide between bundling the model (about 90 MB for the current one **[Measured]**) and a first-run download with checksum (§18). Bundling is recommended: it keeps the P1 statement simple. |
| Package size budget | Essential to measure | Current environment is 1.1 GB, of which torch is 464 MB **[Measured]**. E-ONNX-1 may remove torch. State the installer size in release notes. |
| Code signing | Optional for a private beta, Essential for public distribution | Unsigned installers trigger SmartScreen warnings. |
| MSIX or winget distribution | Optional | |
| Auto-update | Optional | V1 ships a manual installer upgrade that preserves data. |

#### R10.2 Configuration and first-run experience

| Item | Class | Detail |
|---|---|---|
| First-run flow | Essential | Explain what is indexed and that nothing leaves the machine; choose folders (suggest Documents, Desktop, Downloads; none selected by default); show default exclusions; start indexing; show progress with counts and an estimate. |
| Search before indexing completes | Essential | Name and metadata search work immediately; content results appear as documents complete. The status line says how many documents are pending. |
| Settings | Essential | Folders, exclusions, scan interval, start with Windows (off by default), pause indexing, data location, log level. |
| Indexing on battery or under load | Optional | Pause on battery; low-priority worker thread. |
| Honest states | Essential | `no_text` documents are listed as "no searchable text (scanned?)", failed documents with reason and retry control. |

#### R10.3 Windows compatibility

| Item | Class | Detail |
|---|---|---|
| Supported versions | Essential | Windows 10 22H2 and Windows 11, x64. State it. ARM64 untested. |
| Long paths | Essential | Paths over 260 characters: use extended-length handling and test **[External, ref 32]**. |
| Path edge cases | Essential | Unicode names, trailing dots and spaces, reserved names, case-only renames, junctions and symlinks (do not follow by default; detect cycles). |
| Cloud placeholders | Essential | OneDrive files-on-demand: do not trigger downloads. Detect the offline/recall attributes and index metadata only. |
| Locked files | Essential | Retry with backoff (R1.6). |
| Removable and network drives | Essential behaviour | A missing root never causes deletion (R1.2). Indexing such roots is allowed but flagged. |
| Antivirus interaction | Essential to test | Frozen executables and many small file writes can be slowed or flagged. Test with Microsoft Defender on. |
| Sleep, hibernate, shutdown mid-run | Essential | Covered by R1 recovery tests; add a resume-from-sleep test. |
| Lower reference machine | Essential | E-LOWSPEC-1. |

#### R10.4 Logging and diagnostics

| Item | Class | Detail |
|---|---|---|
| Rotating log files in `logs\` | Essential | Size-capped. Default level INFO. |
| Log privacy | Essential | At INFO: no query text, no document text, no full paths (document ids instead). DEBUG may include them and says so when enabled. |
| `syami doctor` | Essential | Versions, data root, disk free, database integrity check, row and chunk counts, consistency check, model presence, last scan and run results, Ollama detection. |
| Diagnostic bundle | Essential | A command that writes a zip of logs, config and doctor output for the user to inspect and choose to share. Never sent automatically. |
| Crash handling | Essential | Unhandled exceptions are logged with traceback; the resident process restarts the worker, not itself in a loop. |
| Telemetry | Not in V1 | None of any kind. |

#### R10.5 Privacy guarantees

A short, testable statement shipped with the product (Essential):

1. Syami makes no network connection during indexing or search. Verified by a release test that runs the full workflow with networking disabled and by a socket-level test asserting only loopback connections.
2. The only optional network use is a model download the user starts, if models are not bundled.
3. Third-party telemetry is disabled: `HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1` and `TRANSFORMERS_OFFLINE=1` set at process start. The measurement run showed the Hugging Face client attempting hub access when loading the model by name **[Measured: unauthenticated-request warning observed]**; loading from a local path with offline mode prevents it.
4. The local API binds to `127.0.0.1` only and requires a per-install token.
5. Default exclusions cover credential and system directories (already in `ExclusionPolicy`) and should be extended with common secret file patterns (`*.pem`, `*.key`, `.env*`, password-manager databases).
6. The index contains extracted text of the user's documents. It is stored unencrypted in the user profile and inherits the profile's protection. This is stated plainly. Index encryption is Optional, post-V1.
7. Uninstall offers complete removal of the index.
8. If the LLM assist is enabled, query text is sent only to the local Ollama process.

#### R10.6 Recovery and backup

| Item | Class | Detail |
|---|---|---|
| Rebuild from scratch | Essential | `rebuild-index` (R2.9) and a full reset that keeps settings. Documented as the universal repair. |
| SQLite integrity | Essential | `PRAGMA integrity_check` in `doctor` and at startup after an unclean shutdown. On failure: move the database aside, recreate, rescan. Folder list and exclusions are also kept in `config.toml` so they survive. |
| LanceDB corruption | Essential | Detected by open or count failure; handled by automatic rebuild of the derived store with a notice. |
| Schema upgrades | Essential | Migrations run inside a transaction after an automatic copy of `syami.db` to `syami.db.bak-<version>`. |
| Downgrade | Documented limitation | Not supported; the backup allows manual rollback. |
| User backup | Optional | The index is derived and need not be backed up; export and import of settings is enough. |
| Disk-full behaviour | Essential | Check free space before a run; pause indexing below a threshold with a visible status. |

#### R10.7 Documentation

Essential: installation and uninstallation; quick start; how search interprets a query, with examples of each clue type and of "only"; what is and is not indexed; privacy statement; settings reference; troubleshooting keyed to `doctor` output; known limitations; changelog. For contributors: architecture overview (this document's §13 kept current), development setup, how to run tests, evaluation and benchmarks. Optional: screenshots, video, FAQ.

#### R10.8 Release testing

| Test | Class |
|---|---|
| Full automated suite on the frozen build, not only from source | Essential |
| Install, first run, index, search, upgrade over previous version, uninstall on a clean Windows 10 and Windows 11 virtual machine | Essential |
| Networking-disabled workflow | Essential |
| Soak: index the lower reference corpus, then 24 h of periodic scans with file churn; memory, disk and version counts stay bounded | Essential |
| Reliability suite of §11.6 | Essential |
| Performance suite against §10.3 on both reference machines | Essential |
| Retrieval evaluation on C-pub and C-priv; numbers published in release notes | Essential |
| Corpus torture set: zero-byte files, encrypted PDFs, corrupt archives renamed as documents, very large PDFs, deeply nested folders | Essential |
| Beta with a few external users | Optional before 1.0, recommended |

#### R10.9 Versioning

Semantic versioning for the application. Four independent integers stored in `meta`: SQLite `user_version`, `vector_schema_version`, `chunker_version`, and an `embedding_model_id` string. A change to the last three triggers a rebuild; the release notes say when an upgrade will re-index and roughly how long it takes. The local API carries a version prefix. A changelog is maintained per release.

#### R10.10 Known limitations to state at V1

English-centric models and tokenization. No OCR: scanned PDFs and images are found by name and metadata only. Legacy `.doc`/`.ppt`/`.xls`, spreadsheets, email and archives are not content-indexed. Content changes are picked up on the next scan, not instantly. One user profile per index. Unencrypted index. No semantic understanding of query intent beyond the documented rules.

#### R10 summary fields

| Field | Content |
|---|---|
| Depends on | R7, R8. |
| Files | `packaging/` (spec, installer script), `interface/` (first run, doctor), `docs/user/*`, release checklist. |
| Unit tests | Log redaction; config migration; free-space guard. |
| Integration tests | R10.8 list. |
| Acceptance | Final checklist in §15.4 fully checked. |
| Definition of done | Signed-off checklist, tagged release, published notes with measured numbers. |

---

## 15. Testing and Acceptance Criteria

### 15.1 Test layers

| Layer | Scope | Rules |
|---|---|---|
| Unit | Pure functions and classes: planner, ranking, evidence, chunker, filter builder, scorers, merge rules | No disk, no network, no model. Milliseconds each. Property tests where invariants exist. |
| Integration | One real infrastructure boundary at a time: SQLite, LanceDB, extractors on fixture files, embedder | Temp data root per test. Shared embedder per session. |
| Scenario | Scan, process, search, reconcile across a fixture tree, including fault injection | Deterministic; no sleeps. |
| Evaluation | Quality on datasets | Not pass/fail per query; thresholds per metric and slice. |
| Performance | Benchmarks | Thresholds with tolerance; machine recorded. |
| Release | Frozen build on clean VMs | Manual plus scripted. |

### 15.2 Standing rules

- A defect fix lands with a test that fails before it.
- No test writes outside its temp directory or touches `%LOCALAPPDATA%\Syami`.
- No broad `except` without re-raise or a typed result.
- Parameters marked provisional are changed only with an evaluation record.
- The held-out P-set third and C-priv are never used for rule or parameter development.

### 15.3 Cross-phase acceptance gates

| Gate | Condition |
|---|---|
| G-A Safe to index real folders | R0 and R1 done; reliability suite green. |
| G-B Safe to index at scale | R2 done; storage targets met. |
| G-C Search is measurable | R3 baselines recorded. |
| G-D Search works | R6 targets met or shortfalls documented. |
| G-E Feature complete for V1 | R7 done; R8 decisions recorded. |
| G-F Releasable | §15.4 checklist complete. |

### 15.4 Final release checklist

- [ ] Clean-machine install without administrator rights, without Python.
- [ ] First run completes; folder selection defaults to nothing selected.
- [ ] Full workflow succeeds with networking disabled.
- [ ] Only loopback sockets opened; API rejects requests without the token.
- [ ] Automated suite green on the frozen build.
- [ ] Reliability suite green: crash points, unreadable subtree, copy versus move, locked files.
- [ ] Index consistency 0 orphans, 0 missing after soak.
- [ ] Storage within targets after soak; table versions bounded.
- [ ] Performance targets met on both reference machines, or exceptions listed in release notes.
- [ ] Retrieval metrics on C-pub and C-priv published; no target missed without a documented cause.
- [ ] Planner structural targets met on the held-out slice.
- [ ] Evidence accuracy 1.00 on the evaluation run.
- [ ] Logs contain no query or document text at default level.
- [ ] `doctor` and diagnostic bundle work.
- [ ] Upgrade from the previous build preserves folders, exclusions and index or rebuilds with notice.
- [ ] Uninstall removes program; data removal offered and effective.
- [ ] Long-path, Unicode, OneDrive placeholder and removable-drive cases pass.
- [ ] Microsoft Defender enabled during install and indexing without blocking.
- [ ] User documentation, privacy statement, known limitations and changelog complete.
- [ ] Dependency licences reviewed and third-party notices included.
- [ ] Version numbers and schema versions set; release tagged.
- [ ] Open decisions of §18 closed or explicitly deferred.

---

## 16. V1 Scope and Deferred Features

### 16.1 Core V1

- Folder selection, exclusions, scheduled and on-demand scanning with correct handling of change, move, copy and deletion.
- Content indexing of text-bearing PDF, DOCX, PPTX, TXT and Markdown; name and metadata indexing of everything else.
- Deterministic query planning (v2).
- Identity lookup, four-channel hybrid retrieval, MaxP, RRF, bounded metadata adjustment, strict and relaxed lanes.
- Evidence and passages with locators; truthful degradation.
- Resident local process and CLI.
- Evaluation and performance harnesses with published numbers.
- Installer, diagnostics, privacy statement, documentation.

Incremental indexing in the sense of "only changed files are reprocessed" already exists and is in V1. Background processing through the scheduler is in V1.

### 16.2 Explicit V1 non-goals

Carried from Architecture §24 and unchanged: LLM gatekeeper in the default path, LLM query expansion or rewriting, cross-encoder reranking, learned ranking, neural metadata classification, automatic synonym expansion, raw score addition across channels, hard intersection of lexical and semantic results, global recency boost, MMR.

Added: hosted or remote APIs of any kind; telemetry; conversational search; generated answers or summaries; OCR; multi-user or shared indexes; index encryption; real-time filesystem watching; auto-update; GPU acceleration.

### 16.3 Deferred capabilities

| Capability | Assessment | Prerequisite |
|---|---|---|
| LLM plan assist | R9, gated | E-LLM-1 |
| Cross-encoder reranking | Highest-value quality addition after V1 | E-RERANK-1 |
| Real-time watching | Improves freshness; needs overflow handling and rescan fallback | R1 stable |
| OCR for scanned PDFs and images | High user value; heavy dependency and CPU cost | `no_text` counts from real use |
| More formats: XLSX, legacy Office, EPUB, HTML, email | Incremental; each is an extractor | Demand |
| Related-file discovery | Cheap: nearest neighbours of a document's chunk centroid, already in the index | V1 index |
| Search history and contextual follow-ups | History is a local table; follow-ups need a session model and a rule for carrying constraints | Privacy review of stored queries |
| Evidence-backed answers over documents | Retrieval already returns passages with locators; an answer step would cite them. Must remain separate from ranking (P6) and optional | Reranking, local LLM capacity, a faithfulness evaluation |
| Document summarization | On demand per file through a local LLM; slow on CPU | Local LLM policy |
| Conversational search | The largest step. Needs dialogue state, clarification questions and the pieces above | All of the above; this is where an orchestration layer would be reconsidered (DR-2) |
| Graphical interface | Product decision (§18) | R7 API |
| Multilingual retrieval | Model and tokenizer change | Language requirement confirmed |
| Index encryption | Protects extracted text at rest | Threat model |

---

## 17. Risks and Mitigation Strategies

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| K1 | Index data loss or disk exhaustion from the current store before R0/R2 land | High if run at scale now | High | Do not run large indexing before G-B. R0.4 first. |
| K2 | False deletions from scan errors | Medium | High | R0.5, R1.2; false-deletion test in the reliability suite. |
| K3 | Evaluation sets too small or unrepresentative, leading to tuning on noise | High | Medium | Natural slice from the user; confidence intervals; held-out data; paired tests. |
| K4 | Planner rules overfit the 60 queries | Medium | Medium | Held-out third; regression plus natural slices; P10 limits damage when rules misfire. |
| K5 | Public corpus does not resemble personal files | Medium | Medium | C-priv is the deciding set for defaults. |
| K6 | Cold start and package size make the product feel heavy | High | Medium | Resident process; E-ONNX-1; size budget in release notes. |
| K7 | Low-end machines miss performance targets | Medium | Medium | E-LOWSPEC-1 early in R8; latency-triggered ANN index; indexing throttles. |
| K8 | LanceDB API or storage-format changes across versions | Medium | Medium | Pin a minor range; store behind one module; P3 makes rebuild the upgrade path; E-STORE-1 as fallback. |
| K9 | Dependency drift in transformers, torch and sentence-transformers | Medium | Low | Lock file; frozen build tested as the unit of release. |
| K10 | Scanned or image-only documents make content search look broken | High for some users | Medium | `no_text` status surfaced; documented limitation; OCR deferred with a measured trigger. |
| K11 | LLM assist degrades results or stalls | Low while off by default | Medium | Gate, monotonic merge, non-blocking, hard timeout, full metric set. |
| K12 | Privacy regression through a dependency's network call | Medium | High | Offline environment flags; socket-level release test. |
| K13 | Antivirus or SmartScreen blocks the frozen build | Medium | Medium | One-folder build; signing before public release; Defender-on tests. |
| K14 | Extraction quality limits retrieval regardless of ranking (multi-column PDFs, tables) | Medium | Medium | Measure per-format recall on C-pub; evaluate an alternative PDF extractor only if PDF is the weak slice. Check licences before adopting one. |
| K15 | Scope growth toward conversational features before search is proven | Medium | High | §16.2 non-goals; gates G-D and G-F. |
| K16 | Single-developer capacity | High | Medium | Phases are independently shippable; R9 and most of R8 can be dropped without blocking release. |

---

## 18. Open Questions and Decisions Requiring Human Approval

Decisions that change an earlier document are marked **(changes prior decision)**.

| # | Decision | Recommendation | Why approval is needed |
|---|---|---|---|
| Q1 | Reorder the plan: evaluation before ranking, and two corrective phases first **(changes prior decision)** | Approve §14 ordering | Supersedes Plan §19. |
| Q2 | Rebuild planner extraction around spans; promote experimental fixes **(changes prior decision)** | Approve DR-3, DR-4 | Rewrites a completed phase's internals. |
| Q3 | Keep the LLM out of V1's default path; R9 only if E-LLM-1 passes | Approve DR-1 | Closes handoff open decisions 1–3. |
| Q4 | No LangChain, LangGraph or similar | Approve DR-2 | Closes handoff open decision 4. |
| Q5 | Rescale metadata adjustment **(changes prior decision)** | Approve DR-7 | Alters documented parameters. |
| Q6 | Vector-store schema change and rebuild of the local index **(changes prior decision)** | Approve DR-12 | Drops and recreates derived data. |
| Q7 | Move detection by file identity with hash fallback; hash only supported types **(changes prior decision)** | Approve DR-14 | Changes identity mechanics. |
| Q8 | V1 interface | CLI plus resident process for 1.0; decide separately whether a graphical front end is required for the first public release | Product scope. Not derivable from the repository. |
| Q9 | Bundle the embedding model or download on first run | Bundle | Installer size versus a network step. |
| Q10 | Languages | Confirm whether non-English documents and queries matter | Drives model and tokenizer choice (E-EMB-1 candidates are English). |
| Q11 | Reference low-end machine | Define it | Sets release targets. |
| Q12 | Private evaluation corpus | Agree which folders and who writes the queries | Uses personal data; stays outside the repo. |
| Q13 | Data root relocation to `%LOCALAPPDATA%\Syami` | Approve | Moves existing local data. |
| Q14 | Distribution channel and code signing | Private beta unsigned; sign before public release | Cost and identity. |
| Q15 | Treatment of unsupported files | Keep metadata rows so name search finds them | Index size versus coverage. |
| Q16 | Proposed performance and quality targets (§10.3, §11) | Review and adjust | They are proposals. |
| Q17 | Disposition of the three existing documents | Keep as historical; add a pointer to this roadmap once approved | This task was not permitted to edit them. |

Open technical questions with no recommendation yet: whether the filename vector channel survives (E-CHAN-1); the best embedding model on Syami data (E-EMB-1); whether ONNX can replace torch (E-ONNX-1); real-corpus scale (E-SCALE-1); the true rate of container/topic collisions in natural queries.

---

## 19. References and Further Reading

Links marked † were located or confirmed by web search during this work on 2026-11-11. Unmarked links to classic papers and standard documentation are given from prior knowledge and were not re-opened; verify before citing elsewhere. Where a figure was confirmed only through secondary coverage, the text says so.

**Retrieval and ranking**

1. Cormack, Clarke, Büttcher. *Reciprocal Rank Fusion outperforms Condorcet and individual rank learning methods.* SIGIR 2009. https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf
2. † Bruch, Gai, Ingber. *An Analysis of Fusion Functions for Hybrid Retrieval.* ACM TOIS 2023. https://arxiv.org/abs/2210.11934
3. Dai, Callan. *Deeper Text Understanding for IR with Contextual Neural Language Modeling.* SIGIR 2019 (FirstP / MaxP / SumP). https://arxiv.org/abs/1905.09217
4. Robertson, Zaragoza. *The Probabilistic Relevance Framework: BM25 and Beyond.* 2009. https://www.staff.city.ac.uk/~sbrp622/papers/foundations_bm25_review.pdf
5. Thakur et al. *BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval Models.* 2021. https://arxiv.org/abs/2104.08663
6. Muennighoff et al. *MTEB: Massive Text Embedding Benchmark.* 2022. https://arxiv.org/abs/2210.07316
7. † Anthropic. *Introducing Contextual Retrieval.* 2024. https://www.anthropic.com/news/contextual-retrieval
8. Günther et al. *Late Chunking: Contextual Chunk Embeddings Using Long-Context Embedding Models.* 2024. https://arxiv.org/abs/2409.04701
22. Gao et al. *Precise Zero-Shot Dense Retrieval without Relevance Labels* (HyDE). 2022. https://arxiv.org/abs/2212.10496
28. Manning, Raghavan, Schütze. *Introduction to Information Retrieval*, ch. 8, Evaluation. https://nlp.stanford.edu/IR-book/html/htmledition/evaluation-in-information-retrieval-1.html
29. Järvelin, Kekäläinen. *Cumulated gain-based evaluation of IR techniques.* ACM TOIS 2002. https://dl.acm.org/doi/10.1145/582415.582418
30. Cross-encoder MS MARCO MiniLM model card. https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2

**Embeddings**

9. † Merrick et al. *Arctic-Embed: Scalable, Efficient, and Accurate Text Embedding Models.* 2024. https://arxiv.org/abs/2405.05374 ; model card with comparison table: https://huggingface.co/Snowflake/snowflake-arctic-embed-s
10. BAAI bge-small-en-v1.5 model card. https://huggingface.co/BAAI/bge-small-en-v1.5
11. all-MiniLM-L6-v2 model card. https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2
12. † *EmbeddingGemma: Powerful and Lightweight Text Representations.* 2025. https://arxiv.org/abs/2509.20354
13. † Sentence Transformers. *Speeding up Inference* (ONNX, OpenVINO, quantization). https://sbert.net/docs/sentence_transformer/usage/efficiency.html
23. Kusupati et al. *Matryoshka Representation Learning.* 2022. https://arxiv.org/abs/2205.13147

**Storage**

14. † LanceDB. *FTS index* and *Full-text search*. https://docs.lancedb.com/indexing/fts-index ; https://docs.lancedb.com/search/full-text-search
15. † LanceDB / Lance. *Lance format, versioning and compaction*; `cleanup_old_versions`. https://docs.lancedb.com/lance ; https://lancedb.github.io/lance/api/python/LanceDataset.cleanup_old_versions.html
19. † sqlite-vec. https://github.com/asg017/sqlite-vec
20. SQLite. *FTS5* and *Write-Ahead Logging*. https://www.sqlite.org/fts5.html ; https://www.sqlite.org/wal.html

**LLM integration**

16. † Ollama. *Structured outputs.* https://ollama.com/blog/structured-outputs ; https://docs.ollama.com/capabilities/structured-outputs
17. Willard, Louf. *Efficient Guided Generation for Large Language Models* (Outlines). 2023. https://arxiv.org/abs/2307.09702
18. Tam et al. *Let Me Speak Freely? A Study on the Impact of Format Restrictions on Performance of Large Language Models.* 2024. https://arxiv.org/abs/2408.02442
24. LangChain and LangGraph documentation. https://python.langchain.com/ ; https://langchain-ai.github.io/langgraph/
25. † Artificial Analysis. *Qwen3.5 small models* (0.8B, 2B, 4B, 9B; March 2026). https://artificialanalysis.ai/articles/qwen3-5-small-models

**Platform**

21. Python documentation. `os.stat_result` (`st_ino`, `st_dev`, `st_birthtime`, `st_ctime` on Windows). https://docs.python.org/3/library/os.html#os.stat_result
26. Microsoft. `ReadDirectoryChangesW`. https://learn.microsoft.com/windows/win32/api/winbase/nf-winbase-readdirectorychangesw ; watchdog: https://github.com/gorakhargosh/watchdog
27. PyInstaller. https://pyinstaller.org/ ; Inno Setup: https://jrsoftware.org/isinfo.php ; MSIX: https://learn.microsoft.com/windows/msix/overview
32. Microsoft. *Maximum Path Length Limitation.* https://learn.microsoft.com/windows/win32/fileio/maximum-file-path-limitation

**Syami sources**

- `docs/IMPLEMENTATION_PLAN.md`, `docs/QUERY_ARCHITECTURE.md`, `docs/QUERY_PLANNER_EVALUATION_HANDOFF.md`
- `scratch/held_out_benchmark_dataset.json`, `scratch/held_out_benchmark_results.json`, `scratch/run_held_out_benchmark.py`
- Source and tests at commit `2e45aff`

### Appendix A. Reproducing the measurements

All measurements were taken with throwaway scripts outside the repository against temporary directories, plus read-only access to `data/`. To reproduce after R3.6 exists, the benchmark harness should cover the same cases:

| Measurement | Method |
|---|---|
| Planner reproductions (§5.3) | Call `QueryPlanner().plan(q)` and `ExperimentalQueryPlanner().plan(q)` on the quoted queries. |
| Planner latency | 60 benchmark queries × 20 repetitions after 3 warm-up passes, `perf_counter_ns`. |
| Benchmark re-analysis (§6.2) | Per-query pass/fail and plans read from `scratch/held_out_benchmark_results.json`; McNemar exact test on discordant pairs. |
| Embedding | `SentenceTransformer("all-MiniLM-L6-v2")` on CPU over the 681 stored chunk texts, batch 32 and 64; 80 single-query encodes. |
| LanceDB scale | Explicit schema; random unit vectors; text from stored chunks; 10,000-row bulk adds to 10k/50k/100k; `FTS()` default index; 40 queries per configuration, top-200. |
| Store write path | `LanceDBVectorStore.replace_document` for 300 documents × 20 chunks, with `auto_optimize_threshold` 50 and 0; directory size and file count; then `optimize()` and `optimize(cleanup_older_than=0)`. |
| Ollama | `/api/chat`, `qwen3.5:4b`, temperature 0, `think: false`; existing prompt and schema on 15 queries; server-reported `prompt_eval_duration`, `eval_duration`, `total_duration` against client wall time; `GET /api/version` through `localhost` and `127.0.0.1`. |
| Memory | Windows `GetProcessMemoryInfo` working set and peak. |

Sample sizes were small (20–80 per latency figure, one run each). Treat every number as indicative of magnitude, to be replaced by the harness.
