# S0 — Storage architecture proposal

Work Packages 4 and 5 of the S0 storage follow-up. This is a **proposal for review**: nothing here is
implemented, and production code is unchanged. It rests on the measurements in
[S0_STORAGE_INVESTIGATION.md](S0_STORAGE_INVESTIGATION.md) and [S0_P0_RESULTS.md](S0_P0_RESULTS.md), and fits
the staged plan in `SYAMI_INDEXING_PLAN_REVIEW.md` (S0–S8).

**Labels:** **[M]** measured · **[C]** source code · **[P]** platform/documentation · **[H]** hypothesis ·
**[R]** recommendation.

## 1. Decision summary

| # | Recommendation | Evidence |
|---|---|---|
| 1 | **Keep LanceDB and SQLite.** The amplification comes from how Syami writes and maintains LanceDB, not from LanceDB itself. | Same data: 1,278.8 MB as shipped vs 18.3 MB batched; 21.7 MB after cleanup in every variant [M] |
| 2 | **Remove compaction and index updates from the write path.** No `optimize()` after appends. | 125 optimizes for 1,500 documents; each rewrote ~80 % of the table plus the whole FTS index; nothing freed [M] |
| 3 | **Publish in micro-batches**, one LanceDB commit per table per batch, with a maximum delay so the first results still appear quickly. | 0.59 ms vs 133 ms per document; 102 vs 17,724 files [M] |
| 4 | **Reclaim old versions as owner-run maintenance during indexing**, with a short explicit retention, never only at the end of a completed cycle. | `maintain(1 h)` at cycle end reclaimed nothing; `optimize(cleanup=0)` reclaimed 98 % [M][C] |
| 5 | **Fold rows into the FTS index periodically** (by row threshold or at idle), not every 50 rows. | +2 ms FTS latency per 1,000 unindexed rows; 2.8 s to fold in 50,000 [M] |
| 6 | **Enforce a disk budget.** A free-space floor plus a reserve for the next maintenance step; indexing pauses before either is crossed, and the user is told why. | The large run filled the disk with no warning [M] |
| 7 | **Page the reconciler.** | `reconcile` took +493 MB of memory at 500k chunks, linear in index size [M] |
| 8 | Defer quantisation, separate FTS and ANN indexes until S8 measurements justify them. Plan an ANN evaluation because exact vector search scales linearly. | Flat vector search 297 ms at 500k chunks [M]; no vector index exists [C] |

## 2. Target write path

```
processing (unchanged: extract → chunk → embed, validated per S1 publication guard)
   └─ PreparedDocument
        └─ Publisher (owner process only)                                           [R]
             accumulate until: ≥ B documents  OR ≥ R rows  OR ≥ S MB  OR  age ≥ T
             (first batch of an empty or index-empty workspace: publish at once)
             1 LanceDB append per table, all rows under their documents' new row_versions
             1 SQLite transaction: compare-and-set live versions for every document in the batch
             1 retire delete per table for the batch (or leave to maintenance; both are safe:
               admission ignores non-live rows)
maintenance slice (owner lane, bounded, independent of scans)                        [R]
   compact     when fragments_since_compaction ≥ F  OR  deleted-row ratio ≥ d
   fold FTS    when unindexed_rows ≥ U  OR  lane idle  OR  before compaction finishes
   cleanup     optimize(cleanup_older_than = r) after every compaction/fold, r = short (minutes)
   unverified  delete_unverified=True only at owner startup, before any write (no transaction in flight)
   budget      before each batch and each maintenance step: free − floor ≥ reserve(next step)
```

The live-version contract is unchanged: write new rows, then SQLite points at them, then old ones are
retired. Batching changes how many documents share one commit, not the order of the steps.

## 3. Publication strategy (A)

- **Batch bounds [R]:** B = 64 documents, R = 2,000 rows, S = 16 MB, T = 2 s.
  - **Basis:**
    - the batched variant used 100 documents per commit (≈ 460 rows, ≈ 1.3 MB) and grew linearly at
      0.84× of live size [M];
    - T bounds how long a processed document waits to become searchable;
    - the e2e baseline processed about 5 documents/s, so B = 64 fills in about 13 s on the small corpus, and
      T (2 s) governs at that rate.
  - S8 tunes these values; the shape matters more than the numbers.
- **First results first [R]:** while the active workspace has no searchable content, the first batch is
  published as soon as it holds one document. This keeps the e2e "first content result" at about 6–7 s [M]
  instead of waiting for B.
- **Interactive publication:** a single re-index triggered by the user (an edited file, `/scan`) uses the
  same path with T as its bound. There is no separate code path.
- **Atomicity:** the LanceDB append for a batch is one commit per table. The SQLite transaction then
  publishes all documents in the batch, or none.
  - A crash between the two leaves non-live rows; admission ignores them, and maintenance removes them
    (existing reconciler logic, `_retire_leftovers`) [C].
  - **A document whose compare-and-set fails** (its source changed meanwhile, S1) is simply not made live.
    Its rows become leftovers. Batching must not weaken the S1 guard.
- **Retire:** batch the per-document deletes into one `delete` per table per batch:
  `document_id IN (…) AND row_version NOT IN (live)`.
  - Per-document deletes also created versions and manifests [M].
  - Deferring retirement entirely to maintenance is acceptable, because non-live rows are never admitted
    [C]. But it raises storage between maintenance steps, so batching is preferred.

## 4. Compaction strategy (B)

- **Trigger [R]:** compact a table when `num_fragments − fragments_at_last_compaction ≥ F` (F = 32 batches),
  or when deleted rows exceed d = 20 % of the table.
  - **Never** compact after a single append. The as-shipped trigger fired about every 15 documents [M].
- **Cost bound [M/H]:**
  - [M] Compaction merged every fragment because all were below LanceDB's target fragment size, so its
    temporary space was about **+1× the table** until cleanup (37.7 MB peak for 18.3 MB).
  - [H] Once fragments reach the target size (LanceDB default ≈ 1M rows), only small fragments are merged,
    so the temporary space is bounded by the small-fragment bytes, not the whole table. This must be
    verified before relying on it (§9, experiment E-1).
  - **The budget model assumes the worst case (+1× the largest table) until E-1 proves otherwise.**
- **Usability:** compaction runs as a maintenance slice in the owner lane, never inside a user turn.
  - Search keeps working on the previous version during compaction (LanceDB versioning).
  - The measured time was 0.35 s for 7k chunks and about 2.8 s to fold FTS for 100k rows [M].
  - A cleanup with a short retention r (not 0) protects readers that are mid-query on the previous version.

## 5. FTS strategy (C)

- **Fold-in policy [R]:** fold unindexed rows into the FTS index when `unindexed_rows ≥ U` (U = 5,000:
  +10.5 ms FTS p50 at 50k indexed rows [M]), when the lane goes idle, or as part of a scheduled compaction.
  - The search contract is preserved: unindexed rows are still searched by flat scan (D-048), so results are
    complete at any moment; only latency varies [M].
- **Old index versions:** they are ordinary old-version files. The cleanup after each fold (retention r)
  removes them; measured, 1,718 index files became 14 [M].
  - There is never more than one superseded index generation beyond retention r.
- **Interrupted rebuild:**
  - a fold is a LanceDB commit, so an interrupted one leaves the previous index current;
  - its partial files are "unverified" and are removed by the owner's startup cleanup
    (`delete_unverified=True`, safe only with no writer active, i.e. under the S1 owner lock) [P];
  - the existing self-repair (create the index if missing, `lancedb_store.py:128-142`) must move from the
    read path to the owner (audit §3.4), so a reader never writes.

## 6. Storage budget model (D)

**Quantities**, read cheaply from `table.stats()` and a folder walk [M]:
- L = live LanceDB bytes;
- H = retained history (physical − live);
- Q = SQLite database + WAL;
- M = Syami's model store;
- F_free = free bytes on the data volume.

**Unit costs to project growth** [M, synthetic text]:
- about 3.1 KB per chunk (2.6 data + 0.5 FTS) with 1,200-character chunks; about 1.9 KB per chunk with
  400-character chunks;
- about 1.5 KB per document row;
- SQLite about 0.5 KB per catalogue row at scale (measured: 472–495 MB per 1M rows; about 2 KB per row at 310 rows, where fixed overhead dominates).

**Proposed policy [R]:**

| Item | Proposal | Basis |
|---|---|---|
| User floor | Syami never lets free space fall below **max(5 GB, 5 % of the volume)** | Owner decision needed. Windows Update, pagefile and temp space need headroom. The value is a product choice, not a measurement. |
| Maintenance reserve | Before a compaction or fold: free − floor ≥ **1.1 × (bytes of the table being rewritten + its FTS index)** | Measured peak ≈ 2× live during compaction [M]; worst case until E-1 |
| Publication reserve | Before each batch: free − floor ≥ 4 × S (64 MB) | Bound on one batch's data + manifests [M] |
| History bound | Run cleanup when H > 25 % of L or every 10 lane-minutes of publishing, whichever comes first | Measured history reached 59× L with no cleanup [M] |
| On reaching the budget | Stop publication and maintenance at the next batch boundary; keep search running; reclaim history first (cleanup needs no extra space); if still short, **pause indexing** with a visible reason | — |
| User visibility | `/status` shows: Syami data total, live index, reclaimable history, SQLite, models, free space and the floor; a warning when indexing pauses for space; a projection before a first index (pending supported files × measured bytes per document) | Requirement 10 |
| Never | silently deleting live data or source files, or interpreting "low disk" as deletion | Review §5.4 |

## 7. Scale projections (E)

**[M] where measured; [H] extrapolation, labelled. Batched-and-maintained layout; synthetic text sizes.**

| Documents | Chunks (4.6/doc, synthetic mix) | LanceDB live | Peak during maintenance (worst case +1× chunks table) | SQLite catalogue | Reconcile memory as written today | Exact vector search p50 |
|---:|---:|---:|---:|---:|---:|---:|
| 10,000 | 46k | **≈ 145 MB** [M-derived: 3.1 KB × chunks + 1.5 KB × docs] | ≈ 290 MB | **5 MB** [M] | +34 MB (50k chunks) [M] | 41 ms (50k) [M] |
| 100,000 | 460k | **≈ 1.4 GB** [H, linear] | ≈ 2.9 GB [H] | **47–49 MB** [M] | +493 MB (500k chunks) [M] | 297 ms (500k) [M] |
| 1,000,000 | 4.6M | **≈ 14 GB** [H, linear; unverified] | ≈ 28 GB worst case [H]; may be far lower if E-1 confirms partial compaction | **472–495 MB** [M] | ≈ 4.5 GB [H, linear] → must be paged | ≈ 3 s [H, linear] → needs an ANN index |

**For comparison, the as-shipped write path:** 1,278.8 MB at 1,500 documents [M], growing with the square of
the data; no projection is meaningful except "unbounded until the disk fills" (62.6 GB at about 7,800
documents [M]).

**Extrapolation limits:**
- the 1M-document row is linear arithmetic on measurements at 10k–100k;
- LanceDB compaction behaviour above the target fragment size, FTS index size at millions of rows and
  reconcile behaviour with paging are **not measured**;
- real chunk counts per document depend on the user's files (1.9 per document in the real-format small
  corpus).

## 8. Alternatives (F)

| Alternative | Assessment | Recommendation |
|---|---|---|
| Improve the current LanceDB write and maintenance strategy | Reaches about 1× live storage with bounded history in measurement [M]. No schema change, no new dependency. | **Adopt** |
| Different vector layout (per-workspace tables, partitioning) | Not motivated by the evidence; workspaces are logical views over shared rows (review §5.6). | Reject |
| Separate FTS into SQLite FTS5 (available: ENABLE_FTS5) | Would remove LanceDB FTS rebuilds. But it duplicates chunk text in SQLite, changes BM25 behaviour (risk to the frozen S6/E16 baselines), and splits lexical and vector admission. Periodic LanceDB folds measured acceptable (2.8 s per 50k rows). | Not now; revisit if folds at 1M rows measure too slowly |
| int8 or PQ vector storage | Vectors are 1,536 B of ≈ 2.6 KB data per chunk [M], so up to ≈ 40 % storage saving. But it is a retrieval-quality change, needing an eval against the frozen baselines. | Defer to S8, as part of the ANN decision |
| ANN vector index (e.g., IVF_PQ) | Exact search is linear: 297 ms at 500k chunks [M]. An index adds storage and build/maintenance cost and approximates results (D-064: semantic results are ranked, never exhaustive). | **Evaluate in S8** at ≥ 250k chunks with recall measured; not a storage fix |
| Another database | No evidence it is needed. | Reject |

## 9. Experiments still needed before or during implementation

| ID | Question | Why it matters | Smallest safe experiment |
|---|---|---|---|
| E-1 | Does compaction rewrite only small fragments once fragments reach the target size? Can `target_rows_per_fragment` be lowered through the pylance API? | Bounds temporary space at 1M documents | 2M-row table under disk_guard, measure bytes created per compaction |
| E-2 | Is cleanup with retention r safe for a concurrent reader process mid-query? | Correctness of short retention | Reader process looping searches while the owner compacts and cleans |
| E-3 | FTS fold time and index size at 1M–5M rows | U and maintenance budget at scale | Grow the `fts_unindexed.py` table to 1M rows (≈ 3 GB) |
| E-4 | Real bytes per document on a real-format corpus with OCR/PDF | Projection accuracy | S8 rerun of e2e with the batched publisher |

## 10. Product-level storage requirements (Work Package 5)

These are acceptance criteria for the implementation stages. Thresholds come from the measurements;
values marked (owner) need a product decision.

| # | Requirement | Measurable acceptance criterion |
|---|---|---|
| 1 | Index growth is predictable and measured | Outside a maintenance step, LanceDB physical bytes ≤ **1.5 × live** (batched measured 0.84×); per-document cost reported in `/status`; the S8 rerun of the storage benchmark stays within ±25 % of the projection |
| 2 | Temporary space is bounded | Peak during any compaction or fold ≤ **live + 1.1 × (table rewritten + its FTS)**, measured by the storage benchmark at 1,500 and ≥ 100k documents (measured 2.06× for 18.3 MB) |
| 3 | Old versions have a safe reclamation lifecycle | During continuous indexing, history H ≤ **25 % of L** and is reclaimed at least every 10 lane-minutes; cleanup never removes a live version (verified by the S1/S2 consistency tests) |
| 4 | Interrupted indexing does not accumulate storage | After a forced kill mid-batch and a restart, the first maintenance step brings H ≤ 25 % of L and removes unverified leftovers (owner startup) |
| 5 | Low disk pauses or stops indexing safely | With a synthetic floor 1 GB above current free space, indexing pauses at the next batch boundary, search keeps working, nothing is deleted, and the reason is shown; resumes when space returns |
| 6 | Search stays consistent during publication and maintenance | A reader process searching throughout publication, compaction, fold and cleanup gets only admitted rows, never an error caused by cleanup (E-2) |
| 7 | SQLite remains authoritative | Unchanged admission tests pass; batched publication commits live versions in SQLite after the LanceDB append |
| 8 | LanceDB remains derived | Deleting the index folder yields a typed degraded state and a rebuild, not a silent full reset (audit §3.7) |
| 9 | Cleanup never destroys referenced data | Live and held (S4) versions survive every maintenance step in the restart matrix (review §7.1) |
| 10 | The user can see Syami's space use | `/status` and the first-index projection show Syami's total, live index, reclaimable history, SQLite, models, free space and floor; a disk-full pause is never silent |

## 11. Production-code changes required (grouped by dependency)

**Group 0 — no dependency, small, reversible (can precede S1)**
- 0.1 `lancedb_store._maybe_auto_optimize`: stop calling `optimize()` after appends (threshold 0 or remove).
  FTS completeness is unaffected (flat scan of unindexed rows) [M].
- 0.2 Storage accounting helper (live via `table.stats()`, physical by folder walk) and `/status` lines.
- 0.3 Free-space floor check before each processing batch, with a visible pause (no deletion).

**Group 1 — needs S1 (single owner, compare-and-set publication)**
- 1.1 Batched publisher (§3), including batched retire.
- 1.2 Move FTS self-repair from the read path to the owner (audit §3.4).
- 1.3 `delete_unverified` cleanup at owner startup only.

**Group 2 — needs S2 (recovery independent of scans)**
- 2.1 Maintenance slice in the lane: compaction trigger F, FTS fold U, cleanup retention r, budget check.
- 2.2 Paged reconciler (`version_summary` by document-id ranges).
- 2.3 Typed state for a missing versus unreadable index (no silent `_requeue_missing` reset).

**Group 3 — needs Group 2 plus S6/S7**
- 3.1 Budget-aware scheduling and the first-index projection in the product status.
- 3.2 Held-version protection (S4 absence holds) in every cleanup.

**Group 4 — S8 evaluation**
- 4.1 ANN index and/or vector quantisation decision with recall measured.
- 4.2 Final tuning of B, R, S, T, F, U, r from the S8 rerun.

**Separate: SQLite runtime** (see S0_P0_RESULTS §7): checkpoint discipline in S1; runtime upgrade decision
(owner).

## 12. Recommended sequence

1. **Before anyone indexes a large real folder:** Group 0. It is small, removes the quadratic growth source
   and adds a floor. Until then, the current release **should not be used on a large workspace**: measured
   growth was 59× at 1,500 documents and 62.6 GB at about 7,800.
2. **S1** (owner lock, writer inventory incl. read-path FTS creation, compare-and-set publication) together
   with **Group 1**.
3. **S2** with **Group 2** (bounded maintenance and paged reconcile become part of "recovery independent of
   scans").
4. **S3–S7** as in the review, with Group 3 folded into S6/S7.
5. **S8** reruns the full harness: storage benchmark, e2e on small and large fixtures (the large one is now
   safe to run under disk_guard with the new write path) and Group 4 decisions.

Group 0 is a production change and needs the owner's approval like any other. It is listed first because
the current write path is unsafe for large folders, not because it is urgent to implement without review.
