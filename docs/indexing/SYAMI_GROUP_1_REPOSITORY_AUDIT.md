# Syami — Group 1 repository audit (source-backed)

Date: 2026-12-08. Working tree on `master` at `53593c5` with the uncommitted Group 0 changes. **Planning and
investigation only:** no application code, test, schema, dependency, configuration or existing document was
changed. Inputs read in full:
- `docs/indexing/GROUP_0_COMPLETION_REPORT.md`;
- `docs/indexing/GROUP_1_IMPLEMENTATION_PLAN.md` (called "the original plan" below);
- `SYAMI_STORAGE_ARCHITECTURE_RESEARCH.md` ("Astra");
- `SYAMI_INDEXING_PLAN_REVIEW.md` ("the earlier review");
- `docs/SESSION_HANDOFF.md`.

The revised plan is in [GROUP_1_REVISED_IMPLEMENTATION_PLAN.md](GROUP_1_REVISED_IMPLEMENTATION_PLAN.md).

## 0. Evidence labels and what was executed

| Label | Meaning |
|---|---|
| **[C]** | Verified in the source code in this session (file, function, lines) |
| **[T]** | Existing automated test evidence (test files named; **not re-run in this session**) |
| **[M]** | Previously measured: S0 or Group 0 experiment artefacts in `eval/local/indexing/` (re-read in this session, not re-run) |
| **[P]** | Verified by a tiny probe run in this session (see below) |
| **[E]** | External primary documentation, checked in this session |
| **[I]** | Inference from the above |
| **[U]** | Unverified; an investigation is proposed |

**Executed in this session (all read-only for the project):**
- Read the source and the experiment JSON reports.
- Queried installed package versions and the SQLite runtime with `.venv\Scripts\python -I`.
- Fetched `https://sqlite.org/wal.html` and the 3.51.3 release log (no private information sent).
- Ran a **tiny compatibility probe** (`probe_lance.py` in the session scratchpad): about 100 synthetic rows
  through Syami's own `LanceDBVectorStore`, plus two 2,000-row synthetic tables. It used a scratch
  `SYAMI_HOME` inside the session scratchpad, and its folder was deleted afterwards.

**Not run:**
- the test suite;
- any benchmark;
- anything touching the real data folder.

**Unit warning:** every S0 and Group 0 storage figure is file length in **MiB (2^20 bytes)** labelled "MB"
(`storage_amplification.py:89`, `group0_validation.py:82, 95`). In decimal MB, 21.7 MiB is 22.8 MB and
1,278.8 MiB is 1,341 MB. Astra's §6 uses decimal units. They must not be mixed.

## 1. Summary of the most important findings

1. **Commits per document are verified [P].**
   - Publishing one content document is **4 LanceDB commits**: chunks append, filenames append, one
     retire-delete per table.
   - A metadata-only document is **3**, because a delete that matches no rows still creates a table version.
   - Source: `processing.py:288-314` → `lancedb_store.py:267-294`.
2. **The 18.3 MB batched figure is not comparable to the 21.7 / 21.9 MB references [M].**
   - 18.3 MiB was sampled right after the last batched append, **before any optimize**: 15 fragments,
     **0 bytes of full-text index**, no retire deletes.
   - 21.7 / 21.9 MiB is the store compacted, **with about 3.5 MiB of full-text index**, history removed.
   - The data files are the same size in both (18.29 against 18.17–18.19 MiB). The difference is the full-text
     index. See §3.
3. **The original plan's effective batch size would be at most 10, not 64 [C].**
   - The lane's worker claims `batch_size=10` (`scheduler.py:39`) and checks a checkpoint between batches
     (`scheduler.py:266-279`).
   - "Flush at the end of a processing batch and at every checkpoint" (original plan §6) caps every flush at
     10 documents.
4. **The original plan wrongly says the rebuild switch re-validates inside its transaction [C].**
   - `switch_to_build` validates first, on separate connections (`index_rebuild.py:345`).
   - Its transaction (`:357-385`) then copies `rebuild_items` into `documents` without re-checking signatures.
   - The lane serialises this today. Across processes it does not. It needs a guarded switch (§4.B).
5. **The stale publication is real but narrower than "stale content becomes searchable" [C].**
   - A scan that commits between the end-of-prepare re-hash and the publishing `UPDATE` is overwritten
     (`processing.py:292-306` matches on `id` only).
   - Admission still rejects the old chunk rows, because their `content_hash` differs from the document's
     (`admission.py:58-63`).
   - The real damage is **liveness**: the document is marked `completed` with stale content, and nothing
     re-queues it until the file changes again.
   - A narrower **safety** gap exists: the parser and the hash read the file separately (§4.B, "ABA").
6. **Readers and one-shot commands can mutate state today [C].**
   - Any first open of a table without a full-text index creates one (`lancedb_store.py:155-158`), including
     during search.
   - `active_store` calls `ensure_registry` → `init_db` → `migrate` on **every** call
     (`index_registry.py:112-116`, `:69-71`; `db.py:33-41`). So every search, and the one-shot
     `syami search`, can run schema migrations.
7. **The SQLite runtime is affected [C, E].**
   - The runtime is 3.49.1, from the python.org CPython 3.12.10 build.
   - The WAL-reset bug is "likely present in all version of SQLite from 3.7.0 … through 3.51.2". It is fixed
     in 3.51.3, with backports in 3.50.7 and 3.44.6.
   - It needs two or more connections writing or checkpointing at the same instant. Syami opens a new
     connection per operation from several threads (`db.py:20-30`), so **a single owner process does not
     remove the exposure.**
8. **Storage representation [C, P, M]:**
   - Vectors are persisted float32 (`schema.py:23`). Explicit float16 persists and searches in LanceDB 0.37.1
     [P].
   - Data files use Lance format 2.1 [P].
   - SQLite stores no extracted text [C].
   - Per-chunk metadata duplication exists but is small; the 64-character `content_hash` string on every chunk
     is the largest item (§5).
   - Vectors are about 57 % of the compacted reference's bytes [M, I].
9. **Existing per-file extraction limits are a product-requirement conflict to decide (§6) [C].**
   - Examples: 3,000,000 extracted characters, and 200 MiB for PDF.
   - Over a limit, a file becomes metadata-only with a visible reason. That is never silent, but it is a limit
     on content coverage.
   - The limit also bounds a single document's publication (~2,500 chunks), which simplifies Group 1 (§4.C).

## 2. Current implementation, verified

### 2.1 Versions and runtime [C]

| Component | Declared | Installed / runtime |
|---|---|---|
| Python | `>=3.12` (`pyproject.toml:8`) | 3.12.10 (python.org build, MSC v.1943) |
| SQLite | (stdlib) | **3.49.1** (`sqlite3.sqlite_version`; the DLL comes with the base interpreter) |
| lancedb | `lancedb>=0.37.1` (`:13`), pinned `==0.37.1` (`:64`) | 0.37.1 (`uv.lock` agrees) |
| pylance (`lance`) | absent | absent from `uv.lock`; `import lance` not available |
| pyarrow | `==25.0.1` | 25.0.1 |
| sentence-transformers / torch / numpy | 5.7.0 / 2.13.0 / 2.5.2 | same |
| Lance data file format written | — | **2.1** (from the `.lance` file footer) [P] |

### 2.2 SQLite schema (authoritative) [C]

- Migrations 1–10 (`migrations.py:430-443`); `LATEST_SCHEMA_VERSION = 10`.
- `migrate` refuses a newer `user_version` (`:454-458`).
- Each migration commits with its version bump (`:460-471`).
- `documents`:
  - identity: `id`, `path` UNIQUE (normcased), `file_id`, key columns;
  - metadata;
  - `content_hash`: the scan's SHA-256 hex;
  - `processing_status`, with a CHECK over `pending|processing|completed|failed|unsupported` (`:79-88`);
  - `processing_started_at`, `attempt_count`, `next_attempt_at`;
  - `indexed_content_hash`, `content_state` (CHECK, `:132-134`), `deleted_at`, `vector_sync_pending`;
  - `indexed_chunk_version`, `indexed_filename_version` (migration 3);
  - `indexed_pipeline` (4), `attempted_pipeline` (5).
- **No column identifies a processing attempt.** The claim writes only `processing_status` and
  `processing_started_at` (`worker.py:96-101`).
- `vector_indexes`: `building|active|previous|abandoned|discarded`, with unique partial indexes for one active
  and one building index (`:211-225`). `rebuild_items` holds per-file build progress (`:227-243`).
- `scan_sessions.status` CHECK: `running|completed|failed` (`:53-59`); `outcome` is free text (`:275-289`).
- `image_vectors(document_id, model_id, size, modified_at, vector BLOB, error, encoded_at)` (`:413-427`).
  - Visual vectors live **in SQLite**, as float32 512-dimensional blobs (`images.py:80`; `encoder.py:50`).
  - They are valid while `size` and `modified_at` match (`images.py:44`), not keyed on content hash.
- **No extracted text is stored in SQLite.** No column holds document or chunk text.
- **Connections:** `get_connection` opens a **new connection per call**: `foreign_keys=ON`,
  `busy_timeout=5000`, and WAL set in `init_db` (`db.py:20-41`). No `synchronous` pragma is set, so the WAL
  default `FULL` applies [I].

### 2.3 LanceDB tables (derived) [C]

| Table | Columns (`schema.py:31-49`) | Notes |
|---|---|---|
| `chunks` | `document_id` int64, `chunk_index` int32, `row_version` int64, **`content_hash` string (64-char hex on every chunk)**, `text` string, `vector` FixedSizeList<float32, 384>, `extension`, `size`, `created_at`, `modified_at`, `unit_type`, `locator` | Copied metadata is used for prefiltering; folder paths are never copied (D-016) |
| `documents` (filename channel) | `document_id`, `row_version`, `filename_text`, `filename_vector` float32×384, copied metadata | One row per published document, including metadata-only ones (`processing.py:219-225`) |
| FTS | native LanceDB FTS on `text` and `filename_text`: `with_position=True, stem=False, remove_stop_words=False, lower_case=True, ascii_folding=True` (`schema.py:20-21`) | Positions serve phrase candidates (D-048) |
| Vector index | **none**: `create_index` is called only for FTS (`lancedb_store.py:184`); vector search is an exact scan with `prefilter=True` (`:492-499`) and the default metric | Embeddings are L2-normalised (`embedder.py:137`), so L2 order equals cosine order [I] |

- `row_version = time.time_ns()` per write (`lancedb_store.py:279`).
- A document's chunks and its filename row share the version written in one publish. The reconciler's
  `write_filename` can later give the filename row its own version (`:285-289`).

### 2.4 Pipeline [C]

- **Scan** (`indexing.py`):
  - hashes every new file, every file whose size or mtime changed, and every reappeared content-indexed file
    (`:371, 383, 401, 432`);
  - sets `pending` plus `stale_content` when the hash changes (`:213-230`);
  - resolves moves by `file_id`, then by unique hash (`:98-147`);
  - tombstones confirmed-absent or excluded rows (`:527-542`);
  - after committing, updates LanceDB metadata and deletes tombstoned vectors (`_sync_vector_store`,
    `:547-593`).
- **Claim** (`worker.py:57-120`):
  - one atomic `UPDATE … RETURNING id`;
  - claimable: `pending`, `processing` with an expired 30-minute lease (`lifecycle.py:8`), or `failed` with a
    retry due;
  - active-workspace files first.
- **Prepare** (`processing.py:173-240`):
  - extraction, in a spawned child process with a 120 s timeout (`isolation.py:76-93`;
    `limits.py EXTRACTION_TIMEOUT_SECONDS`);
  - chunking with the model's tokenizer: target 200, overlap 40, max 254 tokens (`chunker.py:31, 56-58`), so
    **no silent truncation by the 256-token model**;
  - embedding, with within-document reuse of identical chunk texts (`:199-201`);
  - then a **re-hash of the file** (`:229-231`).
- **Publish** (`processing.py:288-314`):
  - `write_document` (chunks append, then filenames append);
  - SQLite `UPDATE … WHERE id = ?`, then commit;
  - `retire` (one delete per table).
- **Upkeep (Group 0):** `maintain(SNAPSHOT_RETENTION = 1 h)` every 250 documents published per index folder
  (`upkeep.py:31, 47-71`), called after each worker batch (`scheduler.py:266-279`).
- **Reconciler** (`reconciliation.py:48-98`), at the end of a completed cycle:
  - finish tombstones; repair projections;
  - `version_summary` (a full scan of both tables);
  - remove orphans; retire leftovers; re-queue documents with missing rows;
  - `maintain(1 h)`.
- **Rebuild** (`index_rebuild.py`):
  - builds into `lancedb-<id>`; per-file `rebuild_items` with a signature (`:82-85`);
  - validation runs a smoke test (`:254-331`); switch (`:334-396`); abandon with `rmtree` (`:399-417`);
  - normal processing pauses while building (`scheduler.py:230`).
- **Images** (`images.py:65-88`): encodes pending images in batches of 16 and `INSERT OR REPLACE`s into
  SQLite. It runs in the lane and **in user turns** (visual search, `coordinator.py:904, 926`), outside
  `exclusive()`.

### 2.5 Concurrency model today [C]

- **Within one process,** the lane serialises cycle steps. User-turn writers wait in `lane.exclusive()`
  (`lane.py:141-153`) for the current step to reach a checkpoint. This covers:
  - folder removal and workspace edits (`coordinator.py:1803-1930, 2119`);
  - the complete-list rescan (`:826-829`).
- **Across processes, nothing is serialised.**
  - Every `syami lockin` window starts its own lane (`coordinator.py:394-399`).
  - `syami search` and `syami models` run `SessionCoordinator(background=False)` (`cli.py:60, 98`).
  - The only cross-process lock is `tasks.lock` for file tasks (`tasks/service.py:51-89, 103`), the pattern
    the owner lock should reuse.
- **Search opens a fresh store per query** (`execution.py:551-561` → `index_registry.active_store`), so
  readers never hold an old LanceDB snapshot longer than one query [I]. This matters for cleanup safety (§4.E).

### 2.6 Workspaces and the shared index [C]

- One shared `documents` catalogue. `scan_scopes` are the minimal cover of all workspace roots
  (`workspaces.py:347-403`).
- Nested roots fold into one scope, and rows are re-pointed, not re-extracted (`:381-391`).
- Removing a workspace tombstones only rows whose scope no workspace covers any more (`:394-403`).
- Search restricts results to the active workspace through a SQLite id set, passed to LanceDB as
  `document_id IN (…)` (`execution.py:168-175`; `filters.py:20, 74`). When the workspace covers every live
  document, no prefilter is passed.
- Admission re-checks on SQLite values (`admission.py:45-70`). **A new workspace over indexed files reuses
  their representations with no content work [C].**

## 3. Storage measurement discrepancies, resolved from the artefacts

Sources:
- `storage_amplification_20261208_045555.json` (current, no_auto_optimize);
- `storage_amplification_20261208_050840.json` (batched);
- `group0_validation_20261208_145101.json` (Group 0, scaled retention).

The measuring code is `storage_amplification.py:57-91, 198-324` and `group0_validation.py:82-115, 289`.

### 3.1 What every figure measures [C, M]

| Property | All six figures |
|---|---|
| Boundary | **Only the LanceDB folder of one store**, both tables (`chunks.lance`, `documents.lance`) and their `_indices` (FTS), `_versions` (manifests), `_transactions` and `_deletions` |
| Excluded | SQLite (database, WAL, SHM); `image_vectors`; other index folders; models; temporary files; the Python environment |
| Metric | **Logical file length** (`os.path.getsize` / `st_size`), summed; **not** allocated clusters |
| Unit | MiB (2^20), labelled "MB" |
| History | Included whenever not yet pruned: superseded data files, manifests and FTS segments are counted |
| Workload | Synthetic: random unit float32 vectors (realistic size, incompressible); text of 180 pseudo-words, about 1,200 characters per chunk, from a 6,000-word random vocabulary; **`content_hash = "h{doc}"` (2–5 characters, not the real 64-character hex)**; `locator=""`; seed 42; 1,500 documents, 6,948 chunks |

### 3.2 Each figure, decomposed [M]

| Reported | Exactly what it is | Data | FTS (`_indices`) | Manifests | Files |
|---|---|---:|---:|---:|---:|
| 1,278.8 MiB | as shipped, end of publication | 858.9 | 401.8 | 17.0 | 17,724 |
| 453.3 MiB | per-document writes, no optimise, end of publication | 27.8 | **0** | **424.8** | 15,012 |
| 195.5 MiB | Group 0, 1 h retention, end of publication | — | — | 77.1 | 15,238 |
| 58.7 MiB | Group 0, retention scaled to 20 s | 38.0 | 10.4 | 10.2 | 1,694 |
| 21.7 / 21.9 MiB | any variant after `optimize(cleanup_older_than=0)` | 18.17–18.19 | 3.46–3.53 | ~0 | 16–22 |
| **18.3 MiB** | **batched (100 documents per append), sampled before its single `optimize()`** | 18.29 | **0** | 0.05 | 102 |
| (40.0 MiB) | the same batched store just after that `optimize()` (compacted, FTS folded, nothing pruned) | 36.47 | 3.46 | 0.06 | 124 |

**Conclusions:**
- **18.3 MiB and 21.7/21.9 MiB are not comparable.**
  - 18.3 has no full-text postings (`indices = 0`) and was never compacted or pruned.
  - Its data files equal the compacted reference's (18.29 against 18.19).
  - Adding the ~3.5 MiB full-text index gives ~21.8, which is the reference.
  - The earlier statement "Group 1 target: within ±25 % of 18.3 MB" (original plan §6) compared against a
    store with no lexical index, so it is withdrawn.
- **21.7 (S0) and 21.9 (Group 0) are the same measurement**, taken on different runs. The 0.2 MiB difference
  is in the FTS segment layout (22 against 16 files) [I].
- **The batched variant never retired anything** (`storage_amplification.py:263-273`; `batch_add` only
  appends). Batching with real CAS and retire deletes will add deletion files and commits that 18.3 never
  had [I].
- **Maintenance itself grows storage inside the retention window.**
  - On the scaled-retention run, a final `maintain(1 h)` took the folder from 58.7 to 80.6 MiB.
  - Every S0 variant grew by 2–25 MiB at its `maintain(1 h)` step (1,278.8 → 1,304.1; 453.3 → 475.8).
  - Compaction output is retained until pruned [M].

### 3.3 What remains unresolved, and the smallest experiment to settle it [U]

| Question | Why unresolved | Smallest experiment |
|---|---|---|
| Live bytes of the **Group 1 design** (batched + CAS + retire + FTS + 1 h retention) | Never measured; the 18.3 store lacked FTS and deletes | Rerun the S0 workload through the real G1 publisher (after G1.5) and report the §3.4 categories at end of publication, after maintenance, and after two retention windows |
| Effect of **realistic text** on FSST/encoded bytes | Pseudo-random words compress differently from natural language; 64-character hashes are missing | Same harness, text and hashes drawn from a realistic corpus (plan §12.2); compare data bytes per text byte |
| **Allocated** against logical bytes | Every figure is `st_size` | Add cluster-rounded and `GetCompressedFileSizeW` (or `GetFileInformationByHandleEx` allocation) totals to the harness |
| Steady state beyond one retention window | No run lasted more than 1 h; the 20 s scaling is a model | A run of ≥ 2 real retention windows at the 10k-document scale (scratch budget ≤ 5 GB) |
| Whether `optimize()` prunes before or after index maintenance (Astra: Compact → Prune → Index) | Read by Astra in dependency source; not verified here | Instrument one `optimize(cleanup_older_than=…)` on a scratch store and list files created and removed per phase |

### 3.4 Measurement specification for every future storage benchmark

1. **Report bytes (integer) and state units.** Present MiB and decimal MB explicitly. Never write "MB"
   without saying which.
2. **Categories, each measured separately, never summed twice:**
   - (a) SQLite main file; (b) WAL; (c) SHM;
   - (d) per index folder and state (`active`, `building`, `previous`), and within each table: data,
     deletions, manifests, transactions, FTS index, vector index;
   - (e) `image_vectors` payload, estimated as `SUM(length(vector))` (logical);
   - (f) temporary/staging; (g) models; (h) the application environment (installation, reported once, not per
     run).
3. **Two metrics per category:** logical length and allocated size (Windows allocation, not only cluster
   rounding). Links and junctions are never followed.
4. **Time points:**
   - end of publication;
   - after the first maintenance;
   - steady state after ≥ 2 retention windows of sustained indexing and search;
   - after full reclamation (reference only);
   - **peak** during publication, maintenance and rebuild, sampled at ≤ 0.2 s with the walk cost reported.
5. **Live versus retained:**
   - live = LanceDB `stats()["total_bytes"]` plus the current FTS segment files;
   - retained = everything else in the folder, labelled an estimate.
6. **Workload descriptor in every report:**
   - documents, chunks, extracted UTF-8 bytes;
   - token distribution (p50/p95/max per chunk);
   - format mix, image count, duplicate-chunk rate;
   - realistic hash and locator strings;
   - real model embeddings when quality is also measured.
7. **Environment:**
   - Windows build, filesystem, cluster size, drive type, CPU/RAM;
   - Python, **SQLite runtime**, lancedb, pyarrow, Lance file format version;
   - publisher settings (B/R/S/T), retention, maintenance cadence.
8. **Ratios:** bytes/document, bytes/chunk, bytes per extracted text byte, vector share, retained/live,
   peak/live, commits/document, files/document.
9. **Safety:** every run under `disk_guard` (60 GB floor, budget, watchdog, token-only cleanup), on disposable
   data only.

## 4. Group 1 audit against the concerns

### A. Single-writer ownership: every mutation path [C]

| # | Mutation | Where | Runs from | Process-safe today? | Needs owner |
|---|---|---|---|---|---|
| 1 | Publish (append, SQLite, retire) | `processing.py:288-314` | lane | no | yes |
| 2 | Claim / release / failure / storage requeue | `worker.py:41-120`; `processing.py:339-390` | lane | claim atomic; the rest not attempt-guarded | yes (SQLite, guarded by G1.3) |
| 3 | Pipeline re-queue | `processing.py:398-432` | lane, cycle start | yes (idempotent) | yes |
| 4 | Scan: SQLite rows, LanceDB metadata update and tombstone delete | `indexing.py:352-593` | lane; **user-turn complete-list rescan** (`coordinator.py:816-833`) | no | yes |
| 5 | Reconciler: tombstones, projection repair (update, `write_filename`, retire), orphans, leftovers, re-queue, `maintain` | `reconciliation.py:48-221` | lane | **no: `retire(keep=stale live)` deletes another process's new live version** (`:186-187`; `lancedb_store.py:257-261`) | yes |
| 6 | Interim upkeep `maintain(1 h)` | `upkeep.py:47-71` | lane | no | yes |
| 7 | Rebuild: start, items, build writes, validation deletes and retires, switch, abandon `rmtree` | `index_rebuild.py:94-417` | lane (`maintain_indexes`) | no (§4.D) | yes |
| 8 | Registry first-use insert | `index_registry.py:69-87` | warm-up thread, lane, every `active_store` (search) | yes (`INSERT OR IGNORE`) | no, but its `_layout_is_current` opens tables through `_get_table` and **can create FTS** (`:58-66`) |
| 9 | `discard_previous` (`rmtree`) | `index_registry.py:119-136` | user turn | no | yes |
| 10 | **FTS creation on open** | `lancedb_store.py:155-158`, `181-199`, `205` | **any reader** (search, `syami search`, registry check) | no (the race is handled after the fact, `:186-196`) | yes |
| 11 | Table creation on first write | `lancedb_store.py:201-207, 241-242` | lane | — | yes |
| 12 | Folder removal (SQLite tombstones, then LanceDB deletes) | `folders.py:186-212` | user turn (in `exclusive`) | no | SQLite part: any process; LanceDB deletes: owner |
| 13 | Workspace scope sync (SQLite, `_delete_tombstoned`) | `workspaces.py:347-436` | user turn; lane cycle start (`remove=False`, `coordinator.py:2172`) | no | same split as 12 |
| 14 | `purge_removed_folders` | `folders.py:218`; `coordinator.py:2182-2185` | lane, after cycle; workspace sync | yes (SQLite) | owner (consistency) |
| 15 | Image vectors | `images.py:65-88` | lane **and user turns** | yes (`OR REPLACE`), but duplicate CPU work | owner for encoding; observers read only |
| 16 | **Schema migration** | `db.py:33-41` via `init_db` in `coordinator.start`, `scheduler._enabled_scope_paths`, `ensure_registry`, `reconcile` | **any process, including every search** | per-migration transaction; refuses newer | yes: ownership before migration |
| 17 | Status measurement | `status.py:142` → `live_bytes` (`lancedb_store.py:446-461`) | any | read-only (uses `open_table`, not `_get_table`; no `mkdir`) | no |
| 18 | File tasks | `tasks/*` | under `tasks.lock` | yes | unchanged (separate lock; never writes `documents`, per the original plan's grep, not repeated here) |

**Conclusions:**
- **A lock around the worker alone is insufficient.** Rows 4, 5, 7, 9, 10, 12, 13 and 16 sit outside it.
- **Ownership must be process-wide** (an OS lock file next to `syami.db`). It must also be **acquired before
  `init_db`/`migrate`**. Today `coordinator.start` calls `init_db` first (`coordinator.py:384`), and so does
  every `active_store`.
- **Lock ordering:** acquire `index.lock` before `tasks.lock`.
  - No path currently takes both.
  - The coordinator acquires `tasks.lock` lazily (`tasks/service.py:110`).
  - A fixed order prevents a future deadlock [I].

### B. Source-revision-aware publication [C, I]

**What exists:**
- The expected hash is read when processing starts (`processing.py:245`), not at the claim.
- After extraction and embedding, the file is re-hashed and compared (`:229-231`).
- Publication matches on `id` only (`:292-306`).
- Every scan transition that invalidates content also sets `processing_status = pending`:
  - changed hash: `indexing.py:437-441` via `_needs_processing_fields`, `:213-230`;
  - reappearance: `:384-389`;
  - cloud change: `:422-425`.
- Deletion and exclusion set `deleted_at` (`:527-537`; `folders.py:192`; `workspaces.py:399`).

| Case | Today | Needed guard |
|---|---|---|
| File changes during extraction or embedding | Caught by the re-hash unless it changes back (ABA) | Re-hash, plus a stat fingerprint (below) |
| Scan commits between the re-hash and the `UPDATE` | `completed` overwrites the scan's `pending`. Admission rejects the old chunks (hash mismatch, `admission.py:58-63`), but **the document is stranded**: `completed` with `content_state = content_indexed`, `indexed_content_hash ≠ content_hash`, and never re-queued [C] | `AND processing_status = 'processing' AND claim_seq = :claim AND content_hash IS :expected` |
| File becomes excluded or ineligible | Publication marks a tombstoned row `completed`; admission hides it; the reconciler deletes it | `AND deleted_at IS NULL` |
| Lease expires, another claim takes over, the older attempt finishes later | Last writer wins, and its `retire` deletes the newer version | `claim_seq` (attempt identity) |
| Workspace scope or policy change | Workspace visibility is query-time (`execution.py:168-175`), so publication need not know about workspaces. Global exclusions and folder removal tombstone rows | `deleted_at IS NULL` covers it; **no workspace policy generation is needed for publication** [I] |
| Pipeline or index changes | Rebuild pauses processing (`scheduler.py:230`) | `AND attempted_pipeline = :pipeline`, and the claimed `index_id` is still active (checked in the same transaction) |
| Stale failure overwrites a newer state | `_record_failure` matches on `id` (`processing.py:380-389`) | the same `claim_seq` / `processing` guard |
| Reconciler repairs from an old summary | `_repair_projections` writes `indexed_filename_version` unguarded (`reconciliation.py:149-152`); `_requeue_missing` resets live pointers to NULL (`:206-219`) | `AND indexed_filename_version IS :observed` (and chunk version) |
| Rebuild switch after a concurrent scan | Not re-validated inside the transaction (§1.4) | `UPDATE documents … WHERE id = ? AND content_hash IS :built AND <signature columns> = …`; roll back if any row fails |

**Is a separate `source_rev` counter needed?**
- **Not with one owner** [I]. Every content-invalidating scan transition resets `processing_status`, and every
  claim increments `claim_seq`. So `claim_seq` + `processing` + `content_hash` + `deleted_at` rejects every
  case in the table.
- It **becomes necessary** if metadata-first discovery (the earlier review's P9) records a change before hashing
  (`content_hash = NULL` with a "dirty" state). That is not Group 1.

**Stable input (ABA):**
- The parser opens the file in a child process (`isolation.py:87-93`); the hasher opens it separately
  (`hasher.py`). A before/after hash does not prove what the parser read if the file changed and changed back.
- **A practical guard:**
  - Record `(size, st_mtime_ns, file_id)` immediately before extraction.
  - Require equality immediately after, as well as the hash match.
  - An ordinary save changes `st_mtime_ns`. Defeating the guard needs a writer that restores the size and the
    nanosecond mtime within the extraction window.
- Python 3.12's `os.stat` on Windows does not expose the NTFS change time [U: verify with
  `GetFileInformationByHandleEx(FileBasicInfo)` if a stronger guard is wanted].
- **A copied snapshot** (hash and extract the same immutable copy) is the full fix. It costs disk equal to the
  file (up to the 500 MiB pptx limit) and a second read. **Defer it** unless the fingerprint guard proves
  insufficient.

### C. Batched publication [C, P, I]

- **Commits per document today:** 4 for a content document, 3 for metadata-only [P]. The reconciler's
  projection repair adds metadata updates on both tables, `write_filename` and two retires [C].
- **Safe to batch:**
  - chunks append and filenames append, across documents;
  - retire deletes, as `document_id IN (…) AND row_version <> :v`, bounded by B;
  - the SQLite admission, one transaction for the CAS-passing subset;
  - metadata-only documents, whose filenames-only rows join the same append.
- **Not batched:** maintenance (separate), tombstone deletes (already per scan), and reconciler repairs (rare).
- **Effective size is bounded by the lane, not by B:**
  - the worker claims 10 (`scheduler.py:39`);
  - the checkpoint between batches (`:278`) is where a user turn takes over.
  - **Required:** the publisher buffer must survive worker batches. Flush at a checkpoint **only when the lane
    will actually yield** (an interactive turn, pause, `exclusive`, stop), not at every checkpoint. Otherwise B
    is never reached.
- **Large documents:** extraction is capped at 3,000,000 characters, about 2,500 chunks (`limits.py`
  `MAX_EXTRACTED_CHARS`). At about 2.9 KB of Arrow per chunk, one document is at most ≈ 7–8 MB of rows [T].
  - That is **below** S = 16 MB. So with today's limits, "a document larger than S" cannot occur.
  - A document larger than R (2,000 rows) can, and is flushed **alone**, bounded by the extraction limit.
  - Streaming staging is needed **only if** the extraction limit is lifted (§6). This resolves Astra's G1.4
    contradiction without new machinery.
- **Partial success:**
  - One SQLite transaction admits the CAS-passing subset.
  - Rejected documents' new rows are non-live (admission requires the live version, `admission.py:54-57`).
  - They are deleted by `document_id IN (rejected) AND row_version = :batch_version`.
  - The journal records each item's outcome **before** that delete, so recovery never needs to infer it.
- **Visibility:**
  - A document's chunks and filename row both carry the batch version, and SQLite points both pointers at it
    in one transaction. A **complete document revision** becomes visible at once.
  - **Two tables are not atomic with each other.** A reader may see the new filename row before it can see
    the new chunks in LanceDB, or the reverse. Admission never admits a version SQLite does not point at, so
    this shows up as a short omission, never as stale content.
  - Readers open a fresh store per query, so the omission lasts until the next query [I].

### D. Journal and crash windows [C, I]

**The journal needs:**
- destination `index_id` and mode (`active` → admits into `documents`; `building` → admits into
  `rebuild_items`);
- `batch_version`;
- per item: `document_id`, `claim_seq`, expected hash, pipeline, whether a chunks row set and a filename row
  were written, expected chunk row count, and outcome (`admitted` / `rejected` / NULL);
- batch state (`open` → `committed` → deleted).

**Crash windows** (the new publisher; the ordering keeps SQLite authoritative):

| Crash after | LanceDB | SQLite | Searchable? | Recovery class |
|---|---|---|---|---|
| journal committed, before any append | nothing new | claims `processing` | old versions only | **startup**: reset claims (bump `claim_seq`), close the journal |
| chunks appended | non-live chunk rows | same | no (not the live version) | **startup**: delete `row_version = batch_version` for the journalled ids in the **journalled destination**; reset claims |
| filenames appended | non-live rows in both tables | same | no | same |
| SQLite admission committed (the subset) | new and old versions | admitted items point at the batch version; rejected items' outcome recorded in the same transaction | yes: admitted documents only, complete | **startup or bounded background**: retire older versions for admitted items, and batch rows for rejected items |
| retire done, journal not closed | clean | — | yes | startup: delete the journal row |
| during `maintain` (compaction, FTS, prune) | engine-level partial files (unverified "orphans") | none | previous version stays current | **background**: retry maintenance; unverified files are left alone (§E) |
| during a rebuild switch | — | one transaction | old or new index, never both | none (atomic) |
| during `abandon_build` / `discard_previous` `rmtree` | partial folder | state updated first (abandon) or after (discard, `index_registry.py:130-134`) | no | **owner startup**: finish deleting a folder whose registry state is `abandoned`/`discarded`; for `discard`, reorder to state-then-delete |

- **Must run at startup, before the lane:** claim reset, journal replay, scan-session close. They are bounded
  by journal rows, of which there is at most one open batch at a time.
- **Bounded background:** leftover sweep (the reconciler), FTS repair, maintenance.

### E. Cleanup and retention safety [C, M, E, I]

| Operation | Today | Safe when |
|---|---|---|
| 1. Unpublished staging cleanup (non-live rows) | Reconciler `_retire_leftovers` by `version_summary` | Owner only. Today `retire(keep=live)` deletes every other version; under the journal, delete **exactly the journalled batch version** |
| 2. Obsolete-version pruning | `optimize(cleanup_older_than=1 h)` inside `maintain` | Queries open a fresh store and finish in seconds [I], so a 1 h floor is far above reader lifetime. Shortening it needs a measured bound on query and lane-handle lifetime. Rebuild and `previous` indexes are separate folders, never pruned by another folder's cleanup |
| 3. Fragment compaction | the same `optimize` | Needs free space (Group 0 estimate 1.375 × live, `lancedb_store.py:47, 437-444`); measured peak 2.06× for 18.3 MiB live [M] |
| 4. FTS maintenance | the same `optimize`; FTS creation on open | Owner only (§A row 10) |
| 5. SQLite maintenance | none (auto-checkpoint default) | §F |

- **`delete_unverified=True`:**
  - **No evidence it is needed.** In every S0 variant it removed **0 bytes** (21.7 → 21.7; 21.6 → 21.6) [M].
  - The Group 0 kills did not land inside a write, so no unverified files have been observed.
  - It is only available combined with `optimize` (compaction) in 0.37.1 without pylance.
  - **Recommendation: not in Group 1.** Revisit only with (a) a kill test that demonstrably leaves unverified
    files, (b) the owner lock, and (c) proof that no other writer exists. See plan §14, item M4.

### F. SQLite WAL runtime [C, E]

- **Runtime:** SQLite 3.49.1, bundled with the base CPython 3.12.10.
  - **Exposed:** "likely present in all version of SQLite from 3.7.0 (2010-07-21) through 3.51.2", fixed in
    3.51.3, with backports 3.44.6 and 3.50.7 [E].
  - The conditions are two or more connections on the same file, in separate threads or processes, writing or
    checkpointing at the same instant.
  - Syami has several threads with their own connections (lane, user turn, warm-up, image encoding), so a
    single owner process does not remove the exposure. SQLite rates it "not an emergency", and the developers
    "were unable to reproduce the bug organically".
- **Checkpoint discipline is not a fix** (the original plan's G1.7 framing is withdrawn).
- **Options** (an owner decision; none is applied in Group 1 without approval):
  1. Run on a Python build whose bundled SQLite is ≥ 3.50.7 or ≥ 3.51.3. Which python.org 3.12.x build ships
     which SQLite is **[U]**; verify by running `sqlite3.sqlite_version` on the candidate installer before
     choosing.
  2. A SQLite binding package with its own library: a **new dependency**, so it needs approval and a licence
     check.
  3. Replacing `sqlite3.dll` in the interpreter folder: fragile and not recommended.
- **Group 1 can do safely without approval:**
  - report the runtime version and an "affected" flag in the log and `/status`;
  - add a startup test that fails CI-style checks when the version is in the affected range (informational);
  - keep transactions short.

## 5. Storage representation [C, P, M, I]

- **Duplication across stores:**
  - Extracted text is stored once, in `chunks.text`. The FTS index holds postings with positions, not a copy
    of the text [C].
  - SQLite holds no text.
  - Text overlap exists only inside units split for length: 40 tokens out of a 200-token target
    (`chunker.py:17-19, 234-256`).
  - Spreadsheet chunks repeat the sheet name and header row by design (`chunker.py:126-184`); that repetition is
    retrieval context.
- **Per-chunk metadata, raw:**
  - `content_hash`: 64 bytes, verified by `processing.py:212` and `hasher.py`;
  - `extension`: ~4 bytes;
  - `size`, `created_at`, `modified_at`: 3 × 8 bytes;
  - `unit_type`, `locator`: ~10–30 bytes;
  - `document_id`, `chunk_index`, `row_version`: 20 bytes.

  That is ≈ 130–150 bytes, against 1,536 bytes of vector and ≈ 800–1,200 bytes of text: **about 5 % of raw
  row bytes** [T].
  - Per-chunk `content_hash` is **logically redundant**: `row_version` already identifies the published
    version, and SQLite's `indexed_content_hash` records which hash it came from.
  - Removing it changes admission (`admission.py:58-63`) and needs a `VECTOR_SCHEMA_VERSION` bump, which means
    a rebuild. Its encoded cost is **[U]**: S0 used 2–5-character hashes, so it is not in the measurements.
- **Vectors:**
  - 6,948 chunk vectors + 1,500 filename vectors × 1,536 B = 12.38 MiB raw [M]. That is **57 % of the
    21.7 MiB compacted reference**, with FTS 16 % and the rest text and metadata [I].
  - float16 would save ≈ 6.2 MiB there (−28.5 %), **not half**.
  - Image vectors (SQLite, 2,048 B each) are a separate channel; float16 would save 1,024 B per image.
- **float16 compatibility probe [P]:**
  - `pa.list_(pa.float16(), 384)` persisted as `fixed_size_list<halffloat>[384]`.
  - It is searchable with a float32 query; the default metric was not overridden.
  - Folder size halved (1.54 against 3.08 MB for 2,000 vectors).
  - On 2,000 random unit vectors, 20 random queries gave identical top-10 order.
  - **This is not a retrieval-quality result** (random vectors, no real queries).
  - Unverified:
    - Syami's `pa.Table.from_pylist` path with Python floats into a float16 schema;
    - `chunk_embeddings` reuse returning float16 values (`processing.py:85-87` checks `isinstance(x, float)`,
      which numpy float16 scalars fail; Python floats pass);
    - rebuild conversion;
    - FTS and prefilter interaction;
    - quality on the frozen evaluation sets.
- **Text encoding:**
  - Lance format 2.1 is written [P]; per Astra, FSST is available in 2.1 layouts [E via Astra, not re-checked].
  - Whether Syami's `text` column is FSST-encoded is **[U]**: no field metadata is set in `schema.py`, and
    inspecting the encoding needs pylance or a file-format reader.
  - Indirect evidence: compacted data was 18.2 MiB for ≈ 12.4 MiB of vectors plus ≈ 8.3 MiB of pseudo-word
    text plus metadata. Text stored at well under its raw size implies some encoding, but this was on
    pseudo-random words [I].

## 6. Coverage-related findings for the product requirement [C]

The storage target must never be met by silently omitting files. What exists today:
- **Visible extraction limits** (`limits.py`, D-051, P-012). Over a limit, a file stays findable by name and
  metadata with a reason (`NoIndexableText`, `domain/document.py:87-120`). It is not silent, but it is a
  content-coverage limit:
  - 200 MiB PDF/DOCX/XLSX, 500 MiB PPTX, 20 MiB text;
  - `MAX_EXTRACTED_CHARS = 3,000,000`;
  - 2,000,000 spreadsheet cells;
  - zip-bomb limits;
  - a 120 s extraction timeout;
  - per the handoff, scanned PDFs are OCR'd for their first 50 pages.
- **Reasons and nature:** these exist for memory, time and zip-bomb safety, not storage. Group 1 does not
  change them. Lifting `text_limit`, `too_large` (for non-bomb reasons) and `cell_limit` needs streaming
  extraction and staged publication. That is a separate, owner-approved item (plan §16, item X1).
- **The storage walk's 300,000-entry cap** (`storage_accounting.py:37`) limits reporting only, never indexing.
- **Unsupported and failed files have no filename row** (handoff D-006), so they are found by exact name only.
  That is a coverage gap, unrelated to storage.

## 7. Existing test and benchmark evidence

- **[T] Relevant suites** (counts of `def test_`; **not re-run in this session**):

  | Suite | Tests |
  |---|---:|
  | `test_index_versions.py` (rebuild, switch, registry) | 23 |
  | `test_lancedb_search.py` | 22 |
  | `test_storage_safety.py` | 21 |
  | `test_workspaces.py` | 14 |
  | `test_background_lane.py` | 11 |
  | `test_chunker.py` | 9 |
  | `test_e8_failures.py` (failure injection) | 8 |
  | `test_reconciliation.py` | 7 |
  | `test_processing_lifecycle.py` | 5 |
  | `test_lancedb_safety.py` | 4 |
  | `test_folder_consistency.py` | 4 |
  | `test_scan_lane_concurrency.py` | 3 |
  | `test_scheduler_checkpoint.py` | 3 |
  | `test_lancedb_fts_race.py` | 2 |
  | `test_storage_guard.py` (functions; 41 cases with parametrisation) | 29 |

  The last full-suite result is from Group 0: 7 failed (mascot, pre-existing), 1,599 passed, 6 skipped.
- **No test covers:**
  - two processes;
  - real process termination at a write boundary;
  - attempt identity;
  - the rebuild switch racing a scan.

  `test_scan_lane_concurrency.py` covers in-process lane concurrency only [C: by name; contents not re-read].
- **[M] Benchmarks:**
  - S0: storage amplification, FTS unindexed tail, scale store/catalogue, rewalk, identity matrix, e2e small.
  - Group 0: storage, lifecycle and kills (`eval/local/indexing/*.json`; units and boundaries in §3).
  - The kills used `taskkill /T /F` and **expired leases by hand**. None landed demonstrably inside a LanceDB
    write.

## 8. Conflicts between Astra's recommendations and the implementation

| Astra statement | Finding |
|---|---|
| "Group 0 still used four LanceDB commits per document" | **Confirmed** [P]; 3 for metadata-only documents |
| Visual vectors may or may not be in LanceDB | **In SQLite** (`image_vectors`, float32 × 512); outside every LanceDB measurement |
| "Stream large representations into bounded non-live staging" | **Not needed under current limits.** The extraction cap bounds one document to ≈ 2,500 chunks (≈ 7–8 MB of rows, below S). Needed only if limits are lifted |
| Ownership must cover migrations (check-then-act race) | **Confirmed and worse than described:** migrations run from every `active_store` call, including search (`index_registry.py:114` → `:71`) |
| "Guard the exact source revision and eligibility state" | With one owner, `claim_seq` + `processing` + `content_hash` + `deleted_at` is equivalent. A `source_rev` is needed only with metadata-first discovery. **Workspace policy generation is not needed for publication** (visibility is query-time) |
| Reader-aware cleanup is required before shortening retention | **Agreed.** Mitigating fact: search opens a fresh store per query, so reader lifetime is one query |
| 21.9 MB "fully cleaned" against 18.3 MB batched: "unresolved" | **Resolved:** 18.3 has no FTS and no compaction (§3.2) |
| Text "may already be FSST-encoded" | Format 2.1 confirmed [P]; FSST on the text column **[U]** |
| `cleanup_old_versions` requires pylance | Consistent: `pylance` absent from `uv.lock`, not importable [C] |
| SQLite 3.49.1 is affected; checkpointing is not a fix | **Confirmed** [C, E]; single-process ownership does not remove the exposure (several threads) |
| "A configured reserve is not a reservation" | Agreed. Group 0 also maps disk-full at write to `StoragePressure` (`lancedb_store.py:177-179, 247`). `optimize()` (`:562-569`) does **not** map disk-full; minor |
| Astra §6 projections (0.98 GB for 100k mixed files, etc.) | Decimal units; calculations, not measurements. Its 800 B/file metadata and FTS = 0.5 × text assumptions are **[U]**. On S0's synthetic corpus, FTS was 3.5 MiB for ≈ 8.3 MiB of text (≈ 0.42) [M] |

## 9. Discrepancies in Syami's own documents

1. The original plan §3/§5 says `switch_to_build` "re-validates" inside its transaction. **It does not**
   (§1.4).
2. The original plan §6 acceptance "within ±25 % of 18.3 MB" compares with a store without FTS (§3.2).
3. The original plan §6 "flush at the end of a processing batch" caps batches at 10 (§1.3).
4. The original plan §8 G1.6 assumes `delete_unverified` is needed; the measurements show 0 bytes reclaimed
   (§4.E).
5. The original plan §8 G1.7 treats checkpointing as mitigation; it is not (§4.F).
6. The Group 0 report shows "MB" for MiB values (§0).
7. `disk_space.py:139` renders GB as 10^9 but MB as 2^20 within one display. Minor; consistent units are
   proposed in the plan.

## 10. Unresolved questions and the smallest safe investigation

| # | Question | Investigation |
|---|---|---|
| U1 | Real Windows lock release delay after `TerminateProcess` for `msvcrt.locking` | Two-process test in G1.1 (scratch home) |
| U2 | Does a killed parent leave the spawned extraction child alive, and does it hold any lock? | The same test; also confirm the child has no inherited `index.lock` handle |
| U3 | Do LanceDB appends and deletes survive `TerminateProcess` mid-commit with only unverified leftovers? | Barrier-instrumented kill matrix (plan G1.6) |
| U4 | FSST and encodings of `text`; encoded cost of the 64-character `content_hash` | Representation experiment R2 (plan §15), on a copied scratch store |
| U5 | float16 quality on the frozen sets (S6, E16 dev, M2) | Experiment R1 |
| U6 | Which CPython 3.12.x builds bundle SQLite ≥ 3.50.7 | Check installers offline: run `sqlite3.sqlite_version` before choosing; owner decision |
| U7 | Real chunk and token distributions on realistic text | Experiment R3 (chunker statistics only; no reprocessing) |
| U8 | Cost of `document_id IN (…)` prefilters at 100k ids | Scale experiment after Group 1 (out of scope here) |
| U9 | `optimize` phase order and the files it creates and removes | One instrumented scratch call (§3.3) |

## 11. Risks and recommendations (summary)

- **Highest risks:**
  - cross-process writers: the reconciler's `retire` destroying another process's live version; migrations
    run from search;
  - the stranded-document liveness bug;
  - the SQLite runtime;
  - the rebuild switch race (cross-process only).
- **Recommendation:**
  - Do Group 1 as revised: owner lock first, covering every row of §4.A and migrations.
  - Then guarded publication (CAS) and fast claim recovery, **without** batching.
  - Then the destination-aware journal and batched publisher behind a flag.
  - Keep cleanup conservative (1 h floor, no `delete_unverified`).
  - Treat float16 and lean-schema changes as separate, quality-gated experiments.
- **Do not** set a storage acceptance number from the 18.3 MiB figure.
