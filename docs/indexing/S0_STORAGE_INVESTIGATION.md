# S0 — Storage write-amplification investigation

Work Package 1 of the S0 storage follow-up. It explains why the large-tree benchmark of 2026-12-08 grew a
scratch LanceDB to 62.6 GB for about 7,800 documents, and measures what each write does on disk.
Production code was not changed. The redesign is proposed separately in
[S0_STORAGE_ARCHITECTURE_PROPOSAL.md](S0_STORAGE_ARCHITECTURE_PROPOSAL.md).

**Evidence labels used below:** **[M]** directly measured · **[C]** source-code evidence (file:line) ·
**[P]** platform or documentation finding · **[H]** hypothesis · **[R]** recommendation (in the proposal).

## 1. Summary

1. **[M] Root cause, confirmed for the shipped write path.** Syami publishes one document per LanceDB commit
   and, every time a table has ≥ 50 rows missing from its full-text index, runs `table.optimize()`.
   - Each of those optimizes rewrote about **80 % of the live chunk table** as new data files and rebuilt the
     **whole** FTS index (about 35–40 % of the live table size again).
   - None of the replaced files was deleted: `optimize()` with no argument keeps everything newer than
     **7 days** [P].

   For 1,500 documents (6,948 chunks) the folder reached **1,278.8 MB** in 17,724 files, against **21.7 MB**
   of real content after a full cleanup: **59×**. The ratio grows with every document, because each optimize
   copies a larger table. Extrapolated to the 7,800-document large run with its long documents, this matches
   the observed 62.6 GB [H, consistent with M].
2. **[M] Per-document commits alone also grow storage faster than linearly**, through metadata. With
   auto-optimise off, 1,500 documents still produced **453.3 MB**, of which **424.8 MB are manifests**
   (6,006 files). Every version's manifest lists every fragment, so manifests grow as fragments accumulate.
3. **[M] Nothing reclaims space during indexing.**
   - The only cleanup with a short retention is `maintain(SNAPSHOT_RETENTION = 1 h)`, called by the reconciler
     at the end of a completed cycle [C].
   - Run immediately, it reclaimed nothing and **added** 25 MB (it compacts again).
   - `optimize(cleanup_older_than=0)` reduced 1,304 MB to **21.7 MB** (22 files) in 9.5 s.
4. **[M] Batched publication removes the problem without changing the data.** Appending 100 documents per
   commit kept 1,500 documents at **18.3 MB** before any maintenance, published in **0.59 ms per document**
   (versus 133 ms median, 1.29 s p95, as shipped). After one optimize and cleanup it reached the same
   **21.6 MB**.
5. **[M] Minimum viable footprint** for this workload: about **3.1 KB per chunk**, which is **2.6 KB data**
   (384 × float32 vector = 1,536 B, plus about 1.2 KB text and metadata) and **0.5 KB FTS index**. That is
   about **14.5 KB per document** at 4.6 chunks per document.

## 2. Method

- **Instrument:** `eval/indexing/storage_amplification.py` (reports in `eval/local/indexing/storage_amplification_*.json`).
  - It publishes a seeded stream of documents through Syami's own `LanceDBVectorStore`: its schema, FTS
    configuration, `write_document` → `retire`, and `_maybe_auto_optimize`.
  - Chunk counts follow the measured small-corpus shape: 96 % of documents have 1–4 chunks, 3.5 % have 10–60
    and 0.5 % have 150–400; about 4.6 chunks per document on average.
  - Each chunk carries about 1,200 characters of text and a random unit vector.
- **Accounting:** every file in the index folder is listed before and after each step, by category: data
  (`data/*.lance`), deletion files, manifests (`_versions`), transaction files, and indexes (`_indices`).
  - Physical = bytes on disk. Logical = `table.stats()["total_bytes"]`, the data files of the current version
    only.
- **Optimize log:** every `LanceTable.optimize` call is wrapped for timing and accounting only. The log
  records the caller (auto-optimise, maintain or explicit), its `cleanup_older_than`, duration, bytes created
  and removed, and the peak folder size during the call (sampled every 0.2 s).
- **Safety:** each variant ran in its own scratch folder under `disk_guard` (60 GB floor, 7 GB budget,
  independent watchdog), and was deleted afterwards by marker token. Free space never fell below 69 GB.
- **Not modelled:** SQLite writes (accounted separately in §6) and real embeddings (vector bytes are the same
  size).

## 3. Per-document publication (A)

**[C] The path:**
- `processing.py:289` calls `store.write_document`, which makes two LanceDB commits: chunks, then the
  document row (`lancedb_store.py:250-266`).
- Each `_add` calls `table.add(rows)` and then `_maybe_auto_optimize` (`lancedb_store.py:214-233`).
- `processing.py:311` calls `store.retire`, a `table.delete` per table (`lancedb_store.py:235-248, 274-277`).
- So **one document makes at least four commits**, more when an optimize fires.

**[M] As shipped, 1,500 documents:**

| Documents | Chunks | Disk (MB) | Data | FTS indexes | Files | Logical chunks (MB) | Optimize calls |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 433 | 10.6 | 4.9 | 4.6 | 1,150 | 1.6 | 8 |
| 300 | 1,333 | 60.4 | 32.8 | 24.0 | 3,502 | 4.2 | 24 |
| 500 | 2,624 | 181.1 | 108.6 | 66.6 | 5,920 | 7.8 | 43 |
| 800 | 3,878 | 411.6 | 257.7 | 144.2 | 9,470 | 11.4 | 68 |
| 1,000 | 5,246 | 620.3 | 398.9 | 209.3 | 11,822 | 14.8 | 84 |
| 1,200 | 5,891 | 854.2 | 562.0 | 277.7 | 14,174 | 16.5 | 100 |
| 1,500 | 6,948 | **1,278.8** | 858.8 | 401.8 | 17,724 | **19.5** | 125 |

At the end: 3,287 table versions for chunks and 3,092 for documents; 6,381 manifests (17.0 MB); 6,379
transaction files (1.1 MB). Publication latency was 132.7 ms median and **1,286.8 ms at p95** (the
documents that triggered an optimize).

**[M] Auto-optimise off (same per-document writes):**

| Documents | Disk (MB) | Data | Manifests | Files | Fragments (chunks) |
|---:|---:|---:|---:|---:|---:|
| 500 | 58.3 | 10.0 | ≈ 48 | 5,012 | 500 |
| 1,000 | 210.1 | 19.9 | ≈ 190 | 10,012 | 1,000 |
| 1,500 | **453.3** | 27.8 | **424.8** | 15,012 | 1,500 |

- Each document creates its own physical data file: **writes are not grouped**, and there is one fragment
  per document.
- The ten files per document are data, manifest and transaction files for both tables, from the add and the
  retire.
- Manifests average about 70 KB at the end and grow with the fragment count. Total manifest bytes therefore
  grow with the square of the document count.
- Publication latency was 178 ms median at the end, rising as manifests grow.

## 4. Compaction (B)

**[C] Trigger:**
- `_maybe_auto_optimize` runs after **every** append. If any FTS index reports `num_unindexed_rows ≥ 50`, it
  calls `table.optimize()` with no arguments (`lancedb_store.py:184-199`, threshold `auto_optimize_threshold=50`, `:68`).
- **[P]** `optimize()` = compaction + "prune" (cleanup of versions older than `cleanup_older_than`, **default
  7 days**) + index update (LanceDB 0.37.1 docstring). Files from failed transactions newer than 7 days are
  kept unless `delete_unverified=True`.

**[M] What each compaction did** (chunks table, every 6th call shown):

| Live table before (MB) | Fragments | New data written (MB) | New FTS files (MB) | Files removed | Seconds |
|---:|---:|---:|---:|---:|---:|
| 1.68 | 10 | 1.03 | 1.20 (14 files) | 0 | 0.39 |
| 4.22 | 21 | 3.09 | 2.12 | 0 | 0.67 |
| 7.48 | 20 | 5.75 | 3.40 | 0 | 0.98 |
| 10.21 | 20 | 7.96 | 4.41 | 0 | 1.32 |
| 15.25 | 21 | 12.38 | 5.57 | 0 | 1.65 |

- **Compaction writes a near-full replacement copy.** The table never exceeds LanceDB's target fragment
  size, so every fragment is "small" and gets merged. About 80 % of the live bytes were rewritten each time.
- **It is triggered far too often.** 98 compactions of the chunks table and 33 of the documents table for
  1,500 documents: about one per 15 documents.
- **Its latency grows linearly with table size** (0.1 s to 1.65 s here). Total compaction work over a first
  index therefore grows with the square of the data.
- In total, the optimizes created **1,279 MB** of new files, and every replaced file stayed on disk.

## 5. Full-text index (C)

- **[C] Creation and update:**
  - FTS indexes are created with the table (`_create_table` → `_create_fts`, `lancedb_store.py:152-176`) and
    recreated on open if missing (`_verify`, `:128-142`).
  - They are brought up to date only by `optimize()`.
  - Configuration: `FTS_CONFIG`, with positions, `schema.py`.
- **[M] Each update rebuilt the whole index:** 14 new files per call, sized at about 35–40 % of the live
  table, never an increment. 1,718 index files (401.8 MB) were on disk at 1,500 documents; after cleanup,
  14 files (3.53 MB) remained.
- **[M] Unindexed rows are still searched,** by a flat scan (D-048). Latency grows about linearly with them
  (`fts_unindexed.py`, 50,000 indexed rows):

  | Unindexed rows | 0 | 1,000 | 5,000 | 20,000 | 50,000 |
  |---|---:|---:|---:|---:|---:|
  | FTS search p50 (ms) | 6.3 | 8.6 | 16.8 | 46.2 | 104.8 |
  | Vector search p50 (ms) | 30.1 | 30.0 | 32.1 | 33.7 | 42.1 |

  Folding 50,000 unindexed rows into the index took **2.8 s** (one `optimize(cleanup_older_than=0)` on a
  100,000-row table) and brought FTS back to 6.5 ms.
- **Eligibility for removal [P][M]:** old index files are ordinary old-version files. They become removable
  only when their version is older than `cleanup_older_than`, and they are physically deleted by that cleanup
  (measured: 1,718 → 14 files).
- **[M] Stale handles:** a `LanceTable` handle opened before later appends stayed on its old version. An
  `optimize()` through it found nothing to do (0.006 s, no change). Syami's store reopens the table on every
  call (`_get_table`, §3.6 of the audit), so the product is not affected. Any future long-lived handle must
  refresh (`checkout_latest`).

## 6. Maintenance and reclamation (D)

**[C] Lifecycle of an old version today:**
1. A replaced data or index file stays on disk, still referenced by the older manifest.
2. `_maybe_auto_optimize` never removes it: it uses the 7-day default.
3. `reconcile()` → `vector_store.maintain(SNAPSHOT_RETENTION)` (`reconciliation.py:84`, retention **1 hour**,
   `:45`) removes versions older than 1 hour.
4. `reconcile` runs only as the **last** step of a cycle, after every scope's scan **and** all processing
   (`scheduler.py:208-216`). A cycle stopped anywhere earlier returns before it (`scheduler.py:166-178`).

**Consequences:**
- **[C][M] No reclamation during a long first index.** Processing drains the whole queue before reconcile.
  Every byte written during the first index stays until that index finishes, and anything younger than 1 hour
  survives even then.
- **[C] Interrupted sessions keep everything.** A session that ends mid-scan or mid-processing skips
  reconcile. Old versions survive until some later cycle completes, which on the owner's real workspace has
  not happened since 2026-12-05 (log).
- **[P] Failed transactions** (such as the disk-full failures of the large run) leave files that `optimize`
  keeps for 7 days unless `delete_unverified=True`. That flag is safe only when no other writer can be active
  (LanceDB docstring), which today is not guaranteed (two windows, §3.5 of the audit).

**[M] Reclamation measured right after publication** (as shipped, 1,500 documents):

| Step | Before (MB) | After (MB) | Peak during (MB) | Files after | Seconds |
|---|---:|---:|---:|---:|---:|
| `maintain(1 h)`, as the reconciler | 1,278.8 | 1,304.1 | 1,304.1 | 17,758 | 7.6 |
| `optimize(cleanup_older_than=0)` | 1,304.1 | **21.7** | 1,323.2 | 22 | 9.5 |
| `… delete_unverified=True` | 21.7 | 21.7 | 21.7 | 22 | 0.1 |

The batched variant's single optimize needed a peak of **37.7 MB for 18.3 MB live**: compaction temporarily
holds the old and the new copy, about 2× the live table, until cleanup.

## 7. Storage accounting (E)

**[M] 1,500 documents, 6,948 chunks:**

| Quantity | As shipped | Auto-optimise off | Batched (100 per commit) |
|---|---:|---:|---:|
| Logical live data (chunks + documents) | 21.8 MB | 24.6 MB | 21.6 MB |
| Physical after publication | 1,278.8 MB | 453.3 MB | 18.3 MB (40.0 MB right after its optimize) |
| of which data files | 858.8 | 27.8 | 18.3 |
| of which FTS indexes | 401.8 | 0 (never built) | 0 → 3.5 |
| of which manifests and transactions | 18.1 | 425.5 | < 0.1 |
| Peak during compaction | 1,323.2 (cleanup) | 475.8 | 40.0 |
| Final after `optimize(cleanup=0)` | 21.7 | 21.7 | 21.6 |
| Files on disk after publication | 17,724 | 15,012 | 102 |
| Physical ÷ final (amplification on disk) | **59×** | **21×** | **0.84×** (1.8× peak) |
| Publication time per document (p50) | 132.7 ms | 178.2 ms | 0.59 ms |

**Unit costs (final, after cleanup) [M]:**
- bytes per chunk ≈ **3.1 KB** (2.6 KB data + 0.5 KB FTS);
- bytes per embedding (raw float32, 384 dimensions) = **1,536 B**, about 58 % of a chunk's data bytes;
- the filename row (document table) ≈ 1.5 KB per document;
- bytes per document ≈ **14.5 KB** at 4.6 chunks per document.

These are for the synthetic text sizes above. Real chunks from the small corpus averaged 1.9 per document
(e2e baseline), so real per-document figures will be lower for short files and higher for long ones.
**Bytes per GB of source** is not meaningful for this synthetic corpus and is not claimed. It needs a real
mixed corpus (S8).

**SQLite [M]:**
- 0.62 MB for 310 documents in the e2e baseline, about **2 KB per document row** including indexes;
- catalogue-scale database sizes at 10k / 100k / 1M rows are in S0_P0_RESULTS.md §4;
- the WAL grows with rewalk writes (rewalk results).

**Logical versus physical:** `table.stats()["total_bytes"]` reported 19.5 MB while the folder held
1,278.8 MB. **Deleting rows or replacing versions does not free disk.** Only a cleanup older than the
retention removes the files [M].

## 8. What the 62.6 GB large run was

**[M] Observed** before its scratch data was deleted:
- 49.5 GB in 9,856 chunk data files (about 5 MB each);
- 0.93 GB of document-table data;
- 1,994 retained FTS index versions;
- about 34,000 manifests and transaction files;
- 7,758 documents completed and 850 failed with "not enough space on the disk";
- then a 20-minute stall with seven documents stuck in `processing`.

**[H] Explanation (consistent with §3–§6, not separately reproduced):**
- the fixture's 20 multi-megabyte text documents produced thousands of chunks each;
- the chunk table therefore reached hundreds of MB of live data;
- every subsequent auto-optimize wrote a near-full copy (about 5 MB per data file) plus a full FTS rebuild,
  and nothing was cleaned up during the 2.7-hour processing phase;
- the stall's cause (a LanceDB write retrying on a full disk, or the extraction child) was not determined.

The large run is **not** being repeated (owner instruction); the bounded experiments above reproduce the
mechanism at 1/5 scale with a 59× ratio.

## 9. Answers to the six questions

| Question | Answer |
|---|---|
| What consumes storage? | Retained old versions: compacted data copies (67 %), full FTS rebuilds (31 %), manifests (1–2 % with compaction; 94 % without it). Live data is under 2 %. |
| Why does it grow so much? | Per-document commits plus an optimize every ~50 unindexed rows that rewrites the whole small table and the whole FTS index, with a 7-day retention. Work grows with the square of the data. |
| Which writes amplify? | `_maybe_auto_optimize` → `optimize()` (data and index copies); per-document `add` and `delete` (fragments and manifests). |
| When are old versions reclaimed? | Only by `maintain(1 h)` at the end of a completed indexing cycle. Never during a first index; never after interrupted sessions until a later cycle completes; failed-transaction files only after 7 days. |
| Minimum viable footprint? | About 3.1 KB per chunk (2.6 KB data, 0.5 KB FTS), about 14.5 KB per document for this mix, plus about 2× the largest table, briefly, during compaction. |
| How should publication, compaction and cleanup work? | See the proposal: micro-batched commits, compaction and FTS updates by measured thresholds, cleanup with a short retention as an owner-run maintenance step independent of scan completion, and a disk budget that pauses indexing. |

## 10. Uncertainties

- **[H]** LanceDB's compaction options (`target_rows_per_fragment`, deferred index remap) were not tuned. The
  defaults merged everything because every fragment was small. Behaviour once fragments reach the target
  size, at millions of rows, was not measured (see S0_P0_RESULTS.md §5 for 100k documents).
- **[H]** Whether LanceDB's FTS can update incrementally rather than rebuild was not established. Every
  measured update produced a full-size index.
- Cleanup with retention 0 is safe only while no reader holds an older version. Reader behaviour during
  cleanup was not tested; with the product's reopen-per-call store it is expected to be safe [H].
- Real document mixes (OCR images, large PDFs) change the bytes per document, not the mechanism.
