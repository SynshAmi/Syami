# Group 0 — completion report (storage safety)

Date: 2026-12-08. Base commit `53593c5` (`master`). **Not committed, not pushed.** Waiting for the owner's
review.

**Status: Group 0 is implemented and tested. Large real-folder indexing remains prohibited until Groups 1 and 2
are implemented and validated (§7).**

## 1. What changed

| Change | Where | Behaviour |
|---|---|---|
| **No optimisation on the write path** | `infrastructure/vector/lancedb_store.py` (`_maybe_auto_optimize` and the `auto_optimize_threshold` parameter removed) | A write no longer compacts or rebuilds the full-text index. Rows written since the last fold are still searched (D-048; tested). |
| **Interim upkeep at batch boundaries** | new `application/documents/upkeep.py`; called by `scheduler._process` and `index_rebuild.build_step` | After every 250 published documents per index folder, the existing `maintain(SNAPSHOT_RETENTION)` runs (compaction, full-text fold, cleanup of snapshots older than the unchanged 1-hour floor). Same writer, same operation and retention as the reconciler, but outside a single document's write. Refused for space: the count is kept and retried at the next boundary. |
| **Free-space guard** | new `infrastructure/runtime/disk_space.py` | One guard per data folder per process. `check(operation, estimated peak)` measures free space fresh each time (one system call) and refuses when `free − estimate < reserve`. Reasons: `insufficient_free_space`, `operation_exceeds_reserve`, `temporary_storage_unavailable` (the temp folder on another drive), `free_space_unknown` (the measurement failed: refuses), `disk_full` (a write failed for space). It remembers the latest refusal per operation and logs state changes only. It never deletes anything. |
| **Reserve setting** | `settings.json` → `"storage": {"min_free_gb": N}` | Default 10 GB; valid from 1 to 10,000. An invalid value (negative, zero, non-number, NaN, out of range) never applies: the default does, and `/status` reports it. Re-read when the file changes. Separate from the benchmark's 60 GB floor (`eval/indexing/disk_guard.py`, unchanged). |
| **Store-level enforcement** | `lancedb_store.py` `_add`, `_create_fts`, `update_document_metadata`, `maintain`, `optimize` | Every LanceDB write that grows storage checks the guard **before writing anything**, and raises `StoragePressure` (new, `vector/errors.py`, a `VectorStoreUnavailable`). A write failing with "disk full" also becomes `StoragePressure`. Deletes are not checked: they are small and are how deleted files leave the index. Maintenance estimate: 1.375 × the table's live bytes (`stats()`), an estimate. |
| **Processing** | `documents/worker.py`, `documents/processing.py` | Nothing is claimed while publication is refused. Each document is checked before its extraction. On a refusal mid-batch, the current document and the rest go back to `pending` **unchanged**: no attempt used, no error recorded, previous live version untouched. |
| **Scans** | `application/indexing.py` `index_directory` | Every caller (the lane, the user-turn complete-list rescan) passes the guard: a scan does not start when refused (nothing recorded), and stops at its next commit, keeping what it committed, when space runs low. |
| **Lane cycle** | `documents/scheduler.py` | Scan and processing checkpoints also check the guard. A refusal ends the cycle (`stopped: "storage"`). It is retried only at the next cycle (lane interval or `/scan`), after a fresh check: no tight retry loop. |
| **Rebuild** | `application/index_rebuild.py` | Per-file check; a refused file stays pending (no failure recorded); upkeep for the building index. |
| **Image vectors** | `session/coordinator.py` `_encode_images` | Skipped while refused. |
| **Storage accounting** | new `infrastructure/runtime/storage_accounting.py` | One walk of the data folder; every file in exactly one category; links and junctions not followed; cached 60 s (`invalidate` available); stops at 300,000 entries and says the report is incomplete. |
| **`/status`** | `application/status.py` (`storage_status`), `session/coordinator.py` (`StatusOutcome.storage`), `interface/render.py` (`storage_lines`) | Shows Syami's total (files, measured bytes, on-disk estimate); search index (table data, full-text, versions and metadata, and "older versions awaiting cleanup", an estimate); other index folders by state; database and write-ahead log; models; temporary data; free space and reserve; each paused operation with its reason and time; and that search still works. A storage-status failure never breaks `/status`. No new command. |

## 2. Files

**Modified, production:**
- `src/syami/application/documents/processing.py`
- `src/syami/application/documents/scheduler.py`
- `src/syami/application/documents/worker.py`
- `src/syami/application/index_rebuild.py`
- `src/syami/application/indexing.py`
- `src/syami/application/session/coordinator.py`
- `src/syami/application/status.py`
- `src/syami/infrastructure/runtime/paths.py` (`data_root_for`)
- `src/syami/infrastructure/vector/errors.py`
- `src/syami/infrastructure/vector/lancedb_store.py`
- `src/syami/interface/render.py`

**New, production:**
- `src/syami/application/documents/upkeep.py`
- `src/syami/infrastructure/runtime/disk_space.py`
- `src/syami/infrastructure/runtime/storage_accounting.py`

**Tests:**
- New: `tests/storage_fakes.py`, `tests/unit/test_storage_guard.py` (41), `tests/integration/test_storage_safety.py`
  (21).
- Modified, **call signatures only, no assertion removed or weakened:**
  - `auto_optimize_threshold=0` was removed from 8 constructor calls, because 0 is now the only behaviour.
    Files: `test_e8_failures.py`, `test_exclusion_verification.py`, `test_lancedb_safety.py`,
    `test_lancedb_search.py`, `test_reconciliation.py`.
  - `test_lancedb_fts_race.py` calls `_create_fts` on an instance. It gains an assertion that the failure is not
    a storage refusal.

**Docs:**
- `docs/USER_GUIDE.md`: the `/status` meaning.
- `docs/SETUP.md`: the setting, and a troubleshooting row.
- `docs/ARCHITECTURE.md`: `settings.json` and the safety table.
- `docs/TECHNICAL_OVERVIEW.md`: §6 storage safety.
- This report and `GROUP_1_IMPLEMENTATION_PLAN.md`.

**Eval:**
- New `eval/indexing/group0_validation.py`.
- `eval/indexing/storage_amplification.py`: its `current` variant now re-applies the removed behaviour, so S0
  stays reproducible.
- `eval/indexing/fts_unindexed.py`: the removed argument.
- `eval/indexing/README.md`.

**Migration:** none. No schema change; `user_version` is unchanged.

## 3. Tests (actual results)

| Run | Result |
|---|---|
| Baseline, clean worktree of `53593c5` (my edits excluded) | **7 failed, 1538 passed, 5 skipped** |
| After Group 0, full suite | **7 failed, 1599 passed, 6 skipped** |
| New storage tests alone | 41 unit (1 skipped: symbolic links need elevation here; the junction test runs) + 21 integration, all passed |

- **The 7 failures are identical in both runs**, all `tests/integration/test_mascot.py` (terminal drawing). They
  predate Group 0.
- **The extra skip** is the symbolic-link test.
- **Covered by the new tests:**
  - **Settings:** default, invalid values, valid values, unreadable file, re-read on change.
  - **Guard thresholds:** above the reserve, at it exactly, below it.
  - **Guard edge cases:**
    - an estimate crossing the reserve;
    - a failed or missing volume;
    - space vanishing between checks;
    - per-operation memory of refusals;
    - the temporary folder on another drive;
    - disk-full detection, including wrapped errors;
    - one log line per state change.
  - **Accounting:**
    - empty, missing and partial data folders;
    - WAL and SHM files;
    - every category;
    - no double counting (the total equals the sum of files on disk);
    - links and junctions not followed;
    - the entry cap;
    - cache and invalidation.
  - **Indexing:**
    - publish with space;
    - nothing claimed below the reserve;
    - pause keeps committed work searchable;
    - resume adds the rest once, with exactly one live version per document;
    - mid-batch exhaustion;
    - a store-level refusal;
    - a disk-full write;
    - no tight loop;
    - lane cycle stop and resume;
    - rebuild, maintenance, repair and image paths guarded;
    - scans guarded at start and mid-walk;
    - no optimisation on write, with unfolded rows still found;
    - an edited file never returns its old text;
    - upkeep cadence and retry;
    - `/status` paused and unpaused;
    - `/status` survives a storage failure.

## 4. Controlled experiments (synthetic data, disk_guard: 60 GB floor, budget, watchdog, token cleanup)

Reports: `eval/local/indexing/group0_validation_20261208_145101.json` (storage), `…_145843.json`
(lifecycle), `…_145959.json` (kill). All scratch folders were removed by their tokens. C: had 74.6 GB free
throughout; 80.06 GB free at the end.

### 4.1 Storage, S0 workload (1,500 documents, 6,948 chunks, same seed and machine)

| Write path | Bytes on disk after 1,500 docs | Files | Manifests | Source |
|---|---:|---:|---:|---|
| As shipped (optimise every ~50 unindexed rows) | 1,278.8 MB | 17,724 | — | S0 [M] |
| No optimisation, per-document writes | 453.3 MB | — | 424.8 MB | S0 [M] |
| **Group 0** (no write-path optimise; upkeep every 250; 1 h retention) | **195.5 MB** | 15,238 | 77.1 MB | this run [M] |
| Group 0, retention scaled to 20 s (a model of a run longer than 1 h) | 58.7 MB | 1,694 | 10.2 MB | this run [M, scaled] |
| Any of them after `optimize(cleanup_older_than=0)` | 21.9 MB | 22 | — | [M] |

- **Group 0 growth with 1 h retention** (500 / 1,000 / 1,500 documents): 45.1 / 113.7 / 195.5 MB. Within one
  retention window, history is still kept, and growth is still **faster than linear**: each upkeep compaction
  rewrites the whole (small) table, and per-document manifests accumulate.
- **With the retention scaled down:** 25.2 / 47.0 / 58.7 MB, with the file count flat at about 1,700. Once
  history older than the retention is reclaimed, storage tracks the live data plus one window.
- **Interpretation [H]:**
  - In a real first index lasting hours, history should stay bounded by roughly one hour of writes.
  - It is not bounded by the size of the folder.
  - At about 5 documents/s, one hour of writes is about 18,000 documents, and each compaction rewrites a
    table that grows with the data. So the bound is **not small for large folders**.
  - Not measured at that scale (the large run is prohibited).
- **Publication time per document:** p50 137 ms, p95 149 ms, max 165 ms.
  - As shipped: p50 133 ms, p95 1.29 s (S0).
  - The spikes are gone; the cost of four LanceDB commits per document remains (Group 1).
  - Each upkeep took 0.6 → 2.7 s, growing with the table.

### 4.2 Lifecycle through the real scheduler (400 files, simulated free space, search thread)

| Step | Result |
|---|---|
| Free space falls to 9 GB (reserve 10 GB) after 12 batches | cycle `stopped: storage`; **110 completed, 290 pending**; the log names the reason once per state change |
| A second cycle while still low | **no change**: counts identical; LanceDB bytes identical (4,058,416 before and after) |
| Space returns | third cycle completes: **400 completed** |
| Consistency (`find_inconsistencies`) | **none** |
| Versions | **0 documents with more than one stored version, 0 live versions missing** |
| Own-phrase search, 40 sampled files | **40/40** return exactly their file |
| Searches during the whole run (pause included) | **474 searches, 0 errors**, p50 75 ms, p95 135 ms |

**`/status` while paused** (rendered rows, from the report):

```
Storage       Syami uses 4.7 MB in 1,113 files (about 7.65 MB on disk, an estimate): search index 4.06 MB,
              database 643 KB; measured just now
Search index  4.06 MB: table data 1.28 MB, full-text index 1.96 KB, versions and metadata 2.78 MB (1,112 files)
Free space    C: 9 GB free of 1000 GB; Syami keeps at least 10 GB free
Paused        Reading and indexing files is paused: free space on C: (9 GB) is below the 10 GB reserve.
              Since 2026-12-08 14:59.
              Search still works on what is already indexed. Free up space on C:, then type /scan; Syami also
              checks again at its next scheduled scan.
```

**`/status` after completion:**

```
Storage       Syami uses 26 MB in 4,063 files (about 36.8 MB on disk, an estimate): search index 25.3 MB,
              database 725 KB; measured just now
Search index  25.3 MB: table data 6.51 MB, full-text index 302 KB, versions and metadata 18.5 MB (4,062 files);
              about 4.52 MB of table data is older versions awaiting cleanup (estimate)
Free space    C: 400 GB free of 1000 GB; Syami keeps at least 10 GB free
```

**Notes on these figures:**
- The free and total figures come from the simulated disk.
- The accounting walk took 14 ms for 4,063 files.

### 4.3 Interrupted publication (real process kills)

A child process indexed 600 files and was killed with `taskkill /T /F` at about 60, 250 and 430 completed
documents; the parent then resumed it and reconciled.

| Kill at | Completed / pending / processing | Inconsistencies | Several versions / live missing |
|---|---|---|---|
| ~60 | 62 / 530 / **8** | none | 0 / 0 |
| ~250 | 252 / 348 / 0 | none | 0 / 0 |
| ~430 | 431 / 168 / **1** | none | 0 / 0 |
| End (resumed, reconciled) | 600 / 0 / 0 | none before and after reconcile | 0 / 0 |

- **No kill demonstrably landed inside a LanceDB write.** No leftover versions were observed.
  - So this shows that interrupted batches leave consistent, admissible state, and that resume duplicates
    nothing.
  - It does not prove every write boundary. Group 1's fault-injection matrix (T1.4-a, T1.5-a) is designed to.
- **The documents left `processing` (8 and 1) are claimable again only after the 30-minute lease.** The
  experiment expired their lease explicitly to continue.
  - This is an existing limitation, not introduced by Group 0.
  - Group 1's start-up recovery (G1.5) removes it.

## 5. Disk-guard behaviour, summarised

- Checks happen before:
  - every claim, and every document's extraction;
  - every LanceDB append, metadata update, full-text creation and maintenance;
  - every scan start and scan commit;
  - every rebuild file and image batch.
- Free space is measured fresh each time; nothing is cached but the settings file.
- **A refusal:**
  - never deletes anything;
  - leaves nothing partially live (the check precedes the write; admission ignores non-live rows);
  - uses no retry attempt;
  - is shown in `/status` with its reason;
  - is logged once.
- **Resume** happens only at the next cycle after a fresh check. It is idempotent: refused documents are simply
  pending.

## 6. Known limitations

1. **Not a scale fix.** Per-document publication (4 LanceDB commits each) remains, and history within the
   1-hour retention still grows faster than linearly (§4.1). The guard stops Syami at the reserve instead of
   filling the disk. It does not make large first indexes efficient: that is Groups 1 and 2.
2. **The guard can only stop growth; it cannot reclaim.**
   - While paused below the reserve, maintenance (which needs temporary space to compact) is refused too.
   - LanceDB 0.37 offers no cleanup-only call without the `pylance` package. That would be a new dependency,
     so it was not used.
   - Space Syami already used comes back only when the user frees space and maintenance runs, or after Group 2.
3. **Estimates.**
   - Publication: 64 MB, or 4 × the rows' bytes if larger.
   - Scan: 64 MB.
   - Maintenance: 1.375 × the table's live bytes.

   A write that exceeds its estimate is still bounded by the reserve. A disk that fills anyway becomes a
   `disk_full` refusal, not a file failure.
4. **Deletes are not checked** (by design, §1).
5. **Retry timing.** A paused lane retries at its next interval (30 minutes) or on `/scan`. There is no faster
   automatic recheck.
6. **Remembered refusals.** A refusal stays visible until that operation is checked again. A maintenance
   refusal can therefore remain in `/status` after space returns, until the next upkeep or reconcile (it shows
   its time).
7. **Not yet fixed by Group 0:**
   - **Cross-process writers and the 30-minute lease after a kill.** The read path can still create a missing
     full-text index (now space-checked). Group 1 fixes both.
8. **"Older versions awaiting cleanup" is an estimate:** data files minus LanceDB's logical size of the latest
   version.
9. **The temporary-folder check is precautionary:** Syami's own indexing code writes no temporary files. It
   covers libraries that might, which is not verified.

## 7. Unresolved safety concerns

- **Large real-folder indexing remains prohibited.** Group 0 turns "fills the disk" into "pauses at the
  reserve", but storage per document is still far above the batched design (195.5 MB versus 18.3 MB at 1,500
  documents).
- **Proposed sentence for SETUP and the User Guide (owner decision, not added):** "Until the next storage
  update, index folders of up to a few thousand files; Syami pauses before its drive has less than the reserve
  free."
- The SQLite WAL-reset exposure (S0_P0_RESULTS §7) is unchanged (Group 1, G1.7; runtime upgrade is an owner
  decision).

## 8. Git state

- Branch `master` at `53593c5`, the same as before. **No commit and no push** were made.
- `docs/SESSION_HANDOFF.md`, `SYAMI_INDEXING_PLAN_REVIEW.md` and the S0 files are preserved, untouched by Group 0
  except as listed in §2.
- A temporary worktree used for the clean baseline was created and removed (`git worktree list` shows only the
  main tree).
- `git status --short` at the end:

```
 M docs/ARCHITECTURE.md
 M docs/SETUP.md
 M docs/TECHNICAL_OVERVIEW.md
 M docs/USER_GUIDE.md
 M src/syami/application/documents/processing.py
 M src/syami/application/documents/scheduler.py
 M src/syami/application/documents/worker.py
 M src/syami/application/index_rebuild.py
 M src/syami/application/indexing.py
 M src/syami/application/session/coordinator.py
 M src/syami/application/status.py
 M src/syami/infrastructure/runtime/paths.py
 M src/syami/infrastructure/vector/errors.py
 M src/syami/infrastructure/vector/lancedb_store.py
 M src/syami/interface/render.py
 M tests/integration/test_e8_failures.py
 M tests/integration/test_exclusion_verification.py
 M tests/integration/test_lancedb_safety.py
 M tests/integration/test_lancedb_search.py
 M tests/integration/test_reconciliation.py
 M tests/unit/test_lancedb_fts_race.py
?? SYAMI_INDEXING_PLAN_REVIEW.md
?? docs/SESSION_HANDOFF.md
?? docs/indexing/
?? eval/indexing/
?? src/syami/application/documents/upkeep.py
?? src/syami/infrastructure/runtime/disk_space.py
?? src/syami/infrastructure/runtime/storage_accounting.py
?? tests/integration/test_storage_safety.py
?? tests/storage_fakes.py
?? tests/unit/test_storage_guard.py
```
