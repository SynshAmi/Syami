# Group 1 — implementation plan (ownership, compare-and-set publication, batched writes)

Readiness audit after Group 0. **Nothing here is implemented.** Every file and function named below was read
in the working tree on 2026-12-08 (after the Group 0 changes; line numbers refer to that tree). Statements are
labelled **[C]** (read in the code), **[M]** (measured: S0 or the Group 0 experiments), **[P]** (platform
documentation) or **[R]** (recommendation).

Sources: [S0_AUDIT.md](S0_AUDIT.md), [S0_STORAGE_INVESTIGATION.md](S0_STORAGE_INVESTIGATION.md),
[S0_STORAGE_ARCHITECTURE_PROPOSAL.md](S0_STORAGE_ARCHITECTURE_PROPOSAL.md), [S0_P0_RESULTS.md](S0_P0_RESULTS.md),
[GROUP_0_COMPLETION_REPORT.md](GROUP_0_COMPLETION_REPORT.md), `SYAMI_INDEXING_PLAN_REVIEW.md`.

## 1. Summary

| # | Change | Migration | Depends on |
|---|---|---|---|
| G1.0 | Schema 11: `documents.claim_seq` and a `publication_batches` journal | yes (one bump) | — |
| G1.1 | Single indexing owner (`index.lock`), observer mode for other windows, owner-only routing of index writes | no | — |
| G1.2 | Readers never write: read-only table opening; full-text index repair moves to the owner | no | G1.1 |
| G1.3 | Claim identity and compare-and-set publication (processing and reconciler repairs) | uses G1.0 | G1.0 |
| G1.4 | Batched publisher (B/R/S/T bounds, first result at once, one LanceDB commit per table per batch, batched retire) | uses G1.0 | G1.3 |
| G1.5 | Startup recovery (bounded, resumable, owner-only, before the lane) | uses G1.0 | G1.1, G1.2, G1.3, G1.4 |
| G1.6 | `delete_unverified` cleanup at owner start-up only | no | G1.1, G1.5 |
| G1.7 | SQLite checkpoint discipline (owner) | no | G1.1 |

**Sequential spine:** G1.0 → G1.3 → G1.4 → G1.5 → G1.6.
**Can proceed in parallel with the spine:** G1.1, then G1.2 and G1.7 once G1.1's interface exists. Section 9
spells this out.

## 2. Who writes today (after Group 0)

### 2.1 Processes

- **Every `syami lockin` window runs its own background lane** (`coordinator.py:388-400`, `start`). There is no
  cross-process indexing lock **[C]**.
- **`syami search` and `syami models`** run `SessionCoordinator(background=False)` (`cli.py:51-64, 76-95`): no
  lane. They can still write through the read path (2.3) **[C]**.
- **Extraction children** (`documents/isolation.py`) read files and return text. They open no database
  **[C]**.
- **llama-server** is started with its own handles (`llm/process.py:140-144`). It never touches Syami's data
  **[C]**.

### 2.2 SQLite writers (`documents` and the index registry)

| Writer | Where | Thread / process | Serialised by |
|---|---|---|---|
| Scan: per-file update, insert, tombstone, delete | `indexing.py:289, 301, 535, 540, 566, 587` | lane; **user turn** for the complete-list rescan (`coordinator.py:815-832`) | in-process `lane.exclusive()` only |
| Claim | `worker.py:57-120` (atomic `UPDATE … RETURNING`) | lane | SQLite |
| Release under storage pressure (Group 0) | `worker.py:41-55` | lane | SQLite (conditional on `processing`) |
| Publish, keep-previous, unsupported | `processing.py:252, 274, 294` | lane | none (**not compare-and-set**, §5) |
| Failure and retry, storage requeue | `processing.py:339-390` | lane | none |
| Re-queue outdated pipelines | `processing.py:398-432` | lane (cycle start) | none |
| Reconciler: finish tombstones, projections, re-queue missing | `reconciliation.py:110, 150, 157, 208` | lane | none |
| Rebuild: start, items, switch, abandon | `index_rebuild.py:94-150, 334-418` | lane (`maintain_indexes`) | one SQLite transaction for the switch |
| Registry first use | `index_registry.py:65-89` (`INSERT OR IGNORE`) | warm-up thread, lane, **any search** | `OR IGNORE` |
| Discard a previous index | `index_registry.py:119-136` | user turn | none |
| Folder and workspace removal, scope sync | `folders.py:192-207`; `workspaces.py:385-436` | user turn inside `exclusive()`; lane (`sync_scan_scopes` at cycle start) | in-process only |
| Image vectors | `images.py` `encode_pending` | lane; user turn (visual search) | SQLite |
| Migrations | `init_db` → `migrate` (12 call sites) | any process, any entry point | per-migration transaction; refuses a newer `user_version` (S0 §6) |

The task journal (`tasks/journal.py`) is guarded by `tasks.lock` (`tasks/service.py:55-89`). File tasks never
write `documents` (`grep` of `UPDATE|DELETE|INSERT … documents` in `src/`) **[C]**.

### 2.3 LanceDB writers

| Writer | Where | Lane? |
|---|---|---|
| Publish (`write_document`, then `retire`) | `processing.py:288-315` → `lancedb_store.py:267-295` | yes |
| Interim upkeep (Group 0): `maintain(1 h)` every 250 documents | `upkeep.py`, called from `scheduler.py:253-279` and `index_rebuild.py:151-195` | yes |
| Scan follow-up: metadata update, tombstone delete | `indexing.py:547-597` | lane, or the user turn (rescan) |
| Reconciler: deletes, metadata, filename re-embed, retire, `maintain` | `reconciliation.py:48-221` | yes |
| Rebuild into the building index | `index_rebuild.py:118-330` | yes |
| Folder and workspace removal deletes | `folders.py:201`, `workspaces.py:430` | user turn |
| **Full-text index creation on open** | `_get_table` → `_verify` → `_create_fts` (`lancedb_store.py:131-199`) | **any reader**: search, `syami search`, `ensure_registry` → `_layout_is_current` (`index_registry.py:56-63`) |
| Folder deletion: discard previous, abandon build | `index_registry.py:119-136`, `index_rebuild.py:399-418` (`shutil.rmtree`) | user turn / lane |

**Conclusion [C]:**
- Within one process, the lane and `exclusive()` serialise everything except the read-path index creation and
  the registry's first-use insert.
- Across processes, nothing is serialised.
- A lock around "processing" alone would leave four classes of writer outside it:
  - the reconciler;
  - the rebuild;
  - user-turn deletes and rescans;
  - readers that create indexes.

## 3. G1.1 — Single indexing owner

**Existing behaviour [C]:** as §2.1; each window runs a lane.

**Intended behaviour [R]:**
- **`index.lock`** sits in the data folder next to `syami.db`. It reuses the `_SessionLock` pattern
  (`tasks/service.py:46-89`: `msvcrt.locking(LK_NBLCK)` on byte 0 of a file opened by the process),
  generalised into `infrastructure/runtime/owner_lock.py`.
- **The owner** is the process holding the lock. Only the owner runs:
  - the lane's cycle (scan, maintain/rebuild, process, upkeep, reconcile, images);
  - start-up recovery (G1.5);
  - full-text index creation and repair (G1.2);
  - `delete_unverified` (G1.6);
  - index discard and abandon.
- **Other windows are observers:**
  - they search, show `/status` and run file tasks (still under `tasks.lock`);
  - their lane does not run cycles;
  - `/status` says "indexing runs in another Syami window";
  - an observer retries the lock every 30 s and becomes the owner when the owner exits.
- **User-turn index writes:**
  - In the owner, they stay as today (inside `exclusive()`).
  - In an observer, SQLite-only intent is recorded:
    - folder removal disables its scope and tombstones its rows;
    - a workspace change updates its roots.
  - The vector deletes are left to the owner's reconciler, which already finishes tombstones
    (`reconciliation.py:101-113`).
  - The complete-list rescan (`coordinator.py:815-832`) asks the owner by triggering its lane through a SQLite
    `meta` flag. If no owner exists, the observer becomes the owner first. It never scans as an observer.
- **Migrations:**
  - `migrate()` changes the schema only in a process that holds `index.lock`, or when no process holds it.
  - An observer finding an older `user_version` than it needs runs read-only and says why.
  - The existing newer-version refusal stays unchanged; it covers downgrade (S0 §6).
- **The registry's first-use insert** stays `INSERT OR IGNORE`. That is idempotent and safe from any
  process [C].

**Windows specifics [P/C]:**
- `msvcrt.locking` byte-range locks are released when the handle closes or the process ends. The Win32
  `LockFileEx` documentation warns that release after an abnormal end may be delayed ("depends upon available
  system resources"). The new owner must therefore retry for a bounded time (for example 10 s) before
  concluding that another owner is alive.
- Python file handles are non-inheritable (PEP 446).
- Extraction children use `spawn`.
- llama-server is a `Popen` child; on Windows, `close_fds` defaults to true since Python 3.7.
- No child should hold `index.lock` after its parent dies. **This is not tested yet: test T1.1-d.**
- **A killed owner leaves no lock**, but it can leave:
  - claimed rows (`processing`);
  - non-live LanceDB rows;
  - unverified files;
  - `running` scan sessions.

  G1.5 handles all four.

| Item | Content |
|---|---|
| Files / functions | new `infrastructure/runtime/owner_lock.py`; `session/coordinator.py` `start`, `shutdown`, `_make_cycle`, `_rescan_scope`, folder/workspace handlers (`:1803-1930`); `session/lane.py` (observer state); `folders.py` `remove_folder`/`purge_removed_folders`; `workspaces.py:399-440`; `status.py` (owner line); `cli.py` (one-shot commands stay observers) |
| Migration | none (a file lock) |
| Failure cases | owner killed (lock released by the OS, maybe late); two windows started together (one wins `LK_NBLCK`); lock file on a read-only or full volume (then no owner: index read-only, reported); antivirus holding the file (acquisition retries, then observer) |
| Recovery | the next owner runs G1.5 before its first cycle |
| Tests | T1.1-a: two processes, exactly one owner (real processes, not mocks). T1.1-b: owner killed with `TerminateProcess`, the observer becomes owner within the retry bound. T1.1-c: an observer's folder removal leaves tombstones and no LanceDB write; the owner finishes them. T1.1-d: extraction child and llama-server alive after the parent's kill do not hold the lock. T1.1-e: one-shot `syami search` never acquires the lock and never writes LanceDB |
| Acceptance | with two windows open for 10 minutes of indexing, LanceDB commit authorship (from a debug log of the process id per write) shows one process only; the observer's searches never error |

## 4. G1.2 — Readers never write (full-text index lifecycle, part 1)

**Existing behaviour [C]:**
- `_get_table` verifies every newly opened table once per store instance. When the FTS index is missing, it
  creates it (`lancedb_store.py:149-164`).
- `_create_fts` already tolerates a concurrent creator (`:181-199`), which proves the race is real.
- Search obtains a fresh store per query (`index_registry.active_store`), so every reader can be a writer.
- `ensure_registry` → `_layout_is_current` opens tables the same way.

**Intended behaviour [R]:**
- `LanceDBVectorStore(read_only=True)` for every store opened outside the owner's lane (search, status,
  registry checks):
  - `_verify` checks the schema and FTS configuration;
  - a missing index raises a typed `FullTextMissing(ChannelUnavailable)`, so the lexical channel reports
    degraded (as for any unavailable channel) and records `meta.fts_repair_requested`.
- The owner's store creates or repairs the index, at start-up (G1.5) and when the flag is set (checked at
  the maintain stage).
- Phrase and all-words search keep their flat scan of unindexed rows (`lancedb_store.py:511-541`, D-048), so
  results stay complete while a fold is pending [C/M].

**Safe replacement and retention [P/M]:**
- A fold or rebuild (`optimize`, or `create_index(replace=True)`) is a LanceDB commit. Readers on the previous
  version keep working, and the old index files become old-version files.
- They are reclaimed by cleanup with the existing 1 h retention (Group 0 keeps that floor).
- An interrupted build leaves unverified files, removed only by G1.6.
- **Repeated full rebuilds are not a Group 1 concern once Group 0 is in:**
  - writes no longer fold;
  - folds happen only in maintenance (every 250 documents, and at reconcile).
- The fold threshold (U) and idle folds are Group 2.

| Item | Content |
|---|---|
| Files / functions | `lancedb_store.py` `__init__`, `_get_table`, `_verify`, `_create_fts`, `_get_table_for_search`; `index_registry.py` `_layout_is_current`, `active_store`, `open_store`; `search/execution.py:557` (store for search) |
| Migration | none (`meta` key) |
| Failure cases | index missing at search time (degraded lexical channel, repair requested); repair interrupted (old version stays current; unverified files left for G1.6); configuration mismatch (unchanged: `VectorSchemaMismatch` → rebuild) |
| Recovery | owner start-up creates missing indexes before the lane runs |
| Tests | T1.2-a: with the FTS index dropped, a search returns vector and filename results with the lexical channel marked degraded, and the table's version does not change (no commit by the reader). T1.2-b: the owner's next start creates it. T1.2-c: a reader process in a loop during an owner fold sees no errors (E-2 from S0) |
| Acceptance | no LanceDB commit originates from a non-owner process in the two-window test; lexical search completeness unchanged against the frozen S6/E16 baselines |

## 5. G1.3 — Claim identity and compare-and-set publication

**Existing fields [C]:**
- `content_hash`: the scan's digest, i.e. the desired content;
- `processing_status`, `processing_started_at`: claim and lease;
- `attempt_count`, `next_attempt_at`;
- `attempted_pipeline`, `indexed_pipeline`;
- `indexed_content_hash`, `indexed_chunk_version`, `indexed_filename_version`: the published representation;
- `deleted_at`: tombstone;
- `vector_sync_pending`.

**The publishing `UPDATE` matches on `id` only** (`processing.py:292-306`).

**Stale-attempt cases and what detects them [C/R]:**

| Case | Today | With CAS |
|---|---|---|
| Source changed during the attempt | The re-hash at the end of `prepare` (`processing.py:229-231`) catches a change before publication. A scan committed between that re-hash and the `UPDATE` is overwritten: `completed` over the scan's `pending`, so the new content is never processed (S0 §3.2) | `WHERE content_hash IS :expected AND processing_status = 'processing'`: the scan set `pending` and a new hash, so the update matches nothing and the rows become leftovers |
| A newer scan saw the file unchanged | Harmless | Unchanged: the hash still matches |
| Pipeline changed (another Syami version) | Possible only with two processes of different versions | `AND attempted_pipeline = :pipeline` (set at claim); G1.1 also removes the case |
| Policy changed (newly excluded, folder removed) | A publish can mark a tombstoned row `completed`; admission still hides it (deleted rows are never admitted) and the reconciler removes it | `AND deleted_at IS NULL`; a row deleted by the purge matches nothing |
| Lease expired, so a second claim publishes, then the first, slower attempt publishes too | Last writer wins: the older attempt can overwrite the newer live versions | `AND claim_seq = :claimed`: only the latest claim can publish |
| Recovery reset a claim (G1.5) while a zombie attempt still runs | Not possible after G1.1 (the zombie's process holds no lock), but defended anyway | Recovery increments `claim_seq`, so the zombie's CAS fails |

**Why a new column [R]:**
- `processing_started_at` is a float from `time.time()`. Two claims within one clock tick are
  indistinguishable, and recovery must be able to invalidate a claim without inventing a time.
- `attempt_count` resets on success and does not change on a claim.
- No existing field identifies an attempt (S0 §4 lists "no attempt id" as genuinely missing).

**Schema (G1.0) [R]:**
- `ALTER TABLE documents ADD COLUMN claim_seq INTEGER NOT NULL DEFAULT 0`. It sits under no CHECK
  constraint, so no table rebuild is needed (S0 §3.7).
- The claim sets `claim_seq = claim_seq + 1` and returns it (`RETURNING id, claim_seq, content_hash`).
- The same migration adds `publication_batches` (G1.4).
- One `user_version` bump; older Syami refuses the new database (measured, S0 §6).

**Other writers that need the same guard [C/R]:**
- **Reconciler `_repair_projections`** (`reconciliation.py:115-164`): it writes
  `indexed_filename_version = new` from a summary read earlier. Add
  `AND indexed_filename_version IS :observed`.
- **`_requeue_missing`** (`:194-221`): it resets a document whose live rows were missing at summary time.
  Add `AND indexed_chunk_version IS :observed AND indexed_filename_version IS :observed_name`, so a document
  published after the summary is never reset.
- **Rebuild `_build_one`** (`index_rebuild.py:197-238`) **needs no new guard.**
  - It records the signature of the document **as read at the start** of the build.
  - A change during the build therefore leaves a stale signature. `_refresh_items` and `validate_build`
    compare it with the current document (`:136-141`, `:262-266`) and send the file back to `pending` before
    any switch.
  - The switch is one transaction that re-validates (`:334-397`).
  - With G1.1, no second process builds concurrently. No change beyond G1.4's batching.
- **`switch_to_build`** already runs in one transaction with validation inside it (`:334-397`). Unchanged.

| Item | Content |
|---|---|
| Files / functions | `infrastructure/database/migrations.py` (migration 11); `worker.py` `claim_pending_documents` (return claim tuples), `process_claimed_documents`; `processing.py` `process_document`, `_record_failure` (also conditional: a stale attempt's failure must not overwrite a newer state), `_keeps_previous` path; `reconciliation.py` `_repair_projections`, `_requeue_missing` |
| Migration | 11 (shared with G1.4) |
| Failure cases | CAS fails: the attempt's rows are non-live leftovers, the document keeps the scan's state (pending), no attempt is used; a crash between LanceDB append and the CAS commit leaves leftovers (as today) |
| Recovery | leftovers retired by G1.5 (journal) or the reconciler |
| Tests | T1.3-a: a scan changes the file between the re-hash and the CAS (injected): the document ends `pending` with the new hash and is processed next batch; no stale content admitted. T1.3-b: lease-expired double claim: only the latest claim's versions become live. T1.3-c: a file excluded mid-attempt: no publication. T1.3-d: a stale failure does not overwrite a newer success. T1.3-e: the reconciler's `_requeue_missing` never resets a document published after its summary. T1.3-f: migration 11 forward on a copy of a real-size database (S0 catalogue fixture, 100k rows), and refusal by the previous release |
| Acceptance | every write of `indexed_*` columns in `src/` is a compare-and-set (`grep` audit listed in the PR); T1.3 a–f pass; the admission tests and E8 failure-injection tests pass unchanged |

## 6. G1.4 — Batched publisher

**Existing behaviour [C, M]:**
- Each document is 4 LanceDB commits:
  - chunks append;
  - names append;
  - one retire delete per table.
- Then one SQLite commit (`processing.py:288-315`).
- Measured: 133 ms per document as shipped; 0.59 ms per document batched (S0). Manifests grew faster than
  linearly with per-document commits (453 MB at 1,500 documents without optimisation).

**Intended behaviour [R]:**
- A `Publisher`, owned by the lane (new `application/documents/publisher.py`), collects `PreparedDocument`s
  together with their claim (`id`, `claim_seq`, expected hash, pipeline).
- **Flush bounds:** B = 64 documents, R = 2,000 rows, S = 16 MB of Arrow bytes, T = 2 s since the oldest
  entry. The first three are checked on add, T at each worker step.
- **The buffer is always flushed:**
  - before any lane checkpoint returns control (a user turn, a pause, a stop, an exclusive section), so
    nothing waits in memory across a yield;
  - at the end of a processing batch.
- **First result first:** while the active workspace has no `content_indexed` document, flush at one document.
- **Flush, in order:**
  1. **Space check:** `guard.check("publish", 4 × S + manifest margin)` (Group 0's guard). If refused, the
     claims go back to pending; nothing is written.
  2. **Journal:** `INSERT INTO publication_batches (batch_version, document_ids, created_at)`, then commit.
     This makes recovery targeted instead of a full-table scan.
  3. **LanceDB:** one chunks append and one names append for the whole batch. Every row carries
     `row_version = batch_version`, which is unique per (document, version) because a document appears at
     most once per batch.
  4. **SQLite:** one transaction. A CAS `UPDATE` per document (§5); documents whose CAS fails are listed.
     Commit.
  5. **Retire:** one delete per table, for the published documents and their older versions:
     `document_id IN (…) AND row_version <> :batch_version`. For the CAS-failed documents, delete
     `row_version = :batch_version` (their non-live rows).
  6. **Close the journal:** delete the `publication_batches` row, then commit.

**Failure boundaries [R]:**

| Crash after | State | Visible to search? | Recovery |
|---|---|---|---|
| 2 (journal only) | claims `processing`, no LanceDB rows | no (no new rows) | G1.5: no rows to retire, delete the journal row, reset claims |
| 3a (chunks appended) | non-live chunk rows | no: admission needs the SQLite live version (`admission.py:53-58`) | G1.5: retire `batch_version` rows of the journalled ids whose live version ≠ batch; reset claims |
| 3b (names appended) | same | no | same |
| 4 (SQLite committed) | all documents in the batch live at once; old versions present | **yes**: the whole batch, atomically (one SQLite transaction) | G1.5: retire older versions for the journalled ids |
| 5 (retired) | journal row left | yes | G1.5: delete the journal row |

- **A partially published batch is never visible.** Visibility is decided by one SQLite commit, and LanceDB rows
  without it are never admitted [C].
- **No duplicates on resume.**
  - Before step 4, the CAS-guarded claims are reset and re-claimed with a new `claim_seq`. Their old rows are
    retired.
  - After step 4, the documents are `completed` and are not claimed again.
- **Batches cannot grow without bound.** B, R and S are hard bounds; T bounds latency; flush happens at every
  checkpoint.
- **SQLite stays authoritative.** The order "LanceDB rows, then SQLite points at them, then old rows go" is
  unchanged. Batching changes how many documents share each step, not the order (S0 proposal §2).

**Also on the publisher:**
- **Rebuild** (`index_rebuild.build_step`): the same publisher, targeting the building store and committing
  `rebuild_items` instead of `documents`.
- **Reconciler filename repairs** (`write_filename`): rare and single-row. They may stay per-document, behind
  the same CAS.
- **Interim upkeep:** Group 0's upkeep counts published documents. After batching, its counter counts batches
  (the measured unit of fragment growth); Group 2 replaces it with measured triggers.

| Item | Content |
|---|---|
| Files / functions | new `application/documents/publisher.py`; `processing.py` (split `process_document` into prepare + publish; `prepare` unchanged); `worker.py` (feeds the publisher, flushes at batch end); `scheduler.py` `_process`, `proceed` (flush before yielding); `lancedb_store.py` new `append_batch(table, records_by_document, version)`, `retire_batch(ids, keep)`; `index_rebuild.py` `build_step`, `_build_one`; `upkeep.py` (count batches) |
| Migration | 11 (`publication_batches`) |
| Failure cases | as in the failure-boundaries table above; a batch refused by the guard; a CAS failure for some documents in a batch; a document too large for S on its own (published alone) |
| Recovery | G1.5 replays the journal |
| Tests | T1.4-a: real process killed at each step boundary (fault-injection hooks in the publisher; no mocks of LanceDB): consistency empty after recovery, no document admitted with two versions. T1.4-b: first result published within one document on an empty workspace. T1.4-c: bounds respected (a 400-chunk document flushes alone; 64 small ones flush together). T1.4-d: a user turn during processing never waits for more than one batch. T1.4-e: storage benchmark (S0 workload) under disk_guard |
| Acceptance | S0 proposal acceptance criteria 1, 3 (with Group 2), 6, 7; storage at 1,500 documents within ±25 % of the batched measurement (18.3 MB before cleanup); publication p95 per document ≤ 5 ms excluding extraction and embedding |

## 7. G1.5 — Start-up recovery

**Incomplete states that survive a termination [C/M]:**

| State | Where it comes from | Today | Measured |
|---|---|---|---|
| Rows left `processing` | kill during a batch | claimable only after the 30-minute lease (`lifecycle.py:8`, `worker.py:66-71`) | Group 0 kill experiment: rows left `processing` after each kill |
| Non-live LanceDB rows | kill between append and SQLite commit, or between commit and retire | removed by the reconciler's full `version_summary` scan at a completed cycle's end (`reconciliation.py:176-191`) | Group 0 kill experiment |
| Unverified LanceDB files | kill during an append, compaction or index build | kept 7 days by LanceDB; removed only with `delete_unverified=True` [P] | not measured (no file-level check in S0) |
| `scan_sessions` left `running` | kill during a scan | stays `running` forever (S0 §3.9) | the real database has one |
| Missing FTS index | interrupted creation | created by the next reader (§4) | — |
| Publication journal rows (after G1.4) | kill inside a flush | — | — |
| Interrupted file tasks | kill during a task | resolved at start-up by `recover_tasks` under `tasks.lock` (`coordinator.py:376`) | M4 tests |

**Intended procedure [R].** The owner runs it after acquiring `index.lock`, after `init_db`, and before the
lane's first cycle. Each step is idempotent, bounded and logged with counts.
1. **File-task recovery:** unchanged; it runs first, under `tasks.lock`.
2. **Orphaned claims:** `UPDATE documents SET processing_status='pending', claim_seq = claim_seq + 1 WHERE
   processing_status='processing'`.
   - Only the owner can have a live claim, and the owner is just starting, so every such row is orphaned.
   - Raising `claim_seq` defeats any late publisher.
3. **Interrupted scans:** mark `running` scan sessions `failed` / `interrupted`. (`outcome` has no
   `interrupted` value yet; `stopped` is reused, and adding a value would need the CHECK rebuild described in
   S0 §3.7, so it is deferred.)
4. **Journal replay:** for each `publication_batches` row, in order:
   - retire the `batch_version` rows of documents whose live version is not `batch_version`;
   - retire the older versions of documents whose live version is `batch_version`;
   - delete the journal row.

   This is bounded by the journal (at most a few batches), with no full-table scan.
5. **Missing indexes:** create missing FTS indexes (G1.2), under the space guard.
6. **Unverified files:** G1.6.
7. **Start the lane.** The reconciler's full pass remains the safety net and becomes paged in Group 2.

- **Does not destroy valid live data [R]:**
  - every delete is restricted to `row_version` values that SQLite does not hold as live;
  - SQLite is read in the same step, under the owner lock, so no concurrent publication can change the live
    versions.
- **Resumable:** a kill during recovery leaves the journal and claims as they were. The next start repeats
  the steps.
- **Preserves the task journal:** recovery never touches `tasks`, `task_operations` or user files.

| Item | Content |
|---|---|
| Files / functions | new `application/recovery.py` (index recovery); `session/coordinator.py` `start` (order: tasks → index recovery → lane); `indexing.py` (scan-session close helper); `lancedb_store.py` (`retire_versions(document_ids, version)`) |
| Migration | uses 11 |
| Failure cases | store unreadable (recovery stops before LanceDB steps, records why, the lane does not process: the same rule as `reconcile`, D-020); low space (FTS creation and G1.6 skipped and reported; claims and journal still handled because they only delete) |
| Recovery | repeat at the next start |
| Tests | T1.5-a: real kill matrix (owner killed during scan, claim, each publisher step, maintenance, FTS build), each followed by restart: no row left `processing`, no journal row, consistency empty, every document's live version present. T1.5-b: recovery killed and restarted. T1.5-c: task recovery still runs first and its tests pass unchanged |
| Acceptance | S0 proposal criteria 4 and 9; resume after a kill does not wait for the 30-minute lease |

## 8. G1.6 and G1.7

**G1.6 — `delete_unverified` at owner start-up only.**
- `optimize(delete_unverified=True)` removes files of failed transactions regardless of age. LanceDB warns
  that it is safe only when no other process works on the dataset [P].
- Owner-only, in G1.5 step 6, under the space guard (compaction needs space; skipped and reported when
  refused).
- **Group 0 limitation:** without the `pylance` package (a new dependency, not approved), there is no
  cleanup-only call. This step therefore compacts as well.
- Tests: a kill during an append leaves unverified files (counted by the storage accounting walk). The next
  owner start removes them, and live data is intact.

**G1.7 — SQLite checkpoint discipline.**
- S0 found SQLite 3.49.1, which is inside the WAL-reset bug range (S0_P0_RESULTS §7).
- Short of a runtime upgrade (owner decision), the owner reduces the race window:
  - `PRAGMA wal_autocheckpoint` stays on;
  - the owner runs `PRAGMA wal_checkpoint(PASSIVE)` at lane idle;
  - the owner runs `TRUNCATE` at shutdown.
- Each needs a test that the WAL file shrinks.
- Files: `infrastructure/database/db.py`, `session/lane.py` (idle hook), `coordinator.shutdown`.

## 9. Order and parallel work

```
G1.0 schema 11 ──► G1.3 CAS ──► G1.4 publisher ──► G1.5 recovery ──► G1.6 unverified cleanup
G1.1 owner lock ──► G1.2 read-only readers ─────────────┘
              └──► G1.7 checkpoints
```

**Strictly sequential:**
- **G1.0 before any code that reads `claim_seq` or `publication_batches`.** A single migration keeps one
  `user_version` bump.
- **G1.3 before G1.4.** The publisher's SQLite transaction is the CAS.
- **G1.5 after G1.1, G1.2 and G1.4.** Recovery assumes the owner lock, read-only readers and the journal.
- **G1.6 after G1.5.**

**Safe in parallel:**
- G1.1 with G1.0/G1.3 (different files; the lock does not change schema);
- G1.2 after G1.1's owner interface exists;
- G1.7 any time after G1.1.

**Not safe to split:**
- G1.4 must not be released without G1.3. A batch without CAS widens the stale-publish window to a whole
  batch.
- G1.4 must not be released without G1.5's journal replay. Leftovers would then accumulate until a completed
  reconcile, the condition that Group 0 had to work around.

**Out of Group 1 (Group 2):**
- measured compaction and fold triggers (F, U);
- short cleanup retention (needs E-2);
- the paged reconciler;
- the typed missing-versus-unreadable index state;
- removing Group 0's interim upkeep.

## 10. Risks and open questions

1. **Lock release delay after a kill [P].** Bounded retry, measured in T1.1-b. If it is long on some machines,
   `/status` must say "waiting for the previous Syami to finish closing".
2. **Observer semantics for user-turn writes.** Recording intent and letting the owner finish changes when a
   removed folder's vectors disappear (next owner cycle, not immediately). Admission already hides tombstoned
   rows [C], so results are unaffected. The timing difference needs owner agreement.
3. **`claim_seq` and S2.** The review's later stages add presence and revision fields. `claim_seq` identifies
   attempts only; it is not a content revision and must not be reused as one.
4. **LanceDB transaction behaviour on Windows under a kill** is not documented in detail [P]. T1.4-a and
   T1.5-a are the evidence; until they pass, the publisher stays behind a feature flag defaulting to the
   per-document path.
5. **Interim upkeep interplay.** With batches of 64, 250 documents is about 4 batches. The upkeep counter
   should count batches (fragments) after G1.4, or upkeep would run too rarely to bound the per-batch
   manifests. G1.4's PR changes it and records a measurement.
