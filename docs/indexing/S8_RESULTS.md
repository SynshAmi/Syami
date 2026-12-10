# S8 — Scale acceptance and measured tuning

Stage S8 of `SYAMI_INDEXING_PLAN_REVIEW.md`: rerun the P0 measurements on the finished S1–S7 engine, tune only
what the measurements require, and record what was not measured and why. Raw reports are in
`eval/local/indexing/` (git-ignored); this file is the record. Date: 2026-12-10.

## 0. Conditions

- **Machine:** the same Lenovo laptop as S0. It has a 13th Gen i5-13450HX with 16 logical CPUs, 23.7 GB RAM
  (6.8 GB available at the start), Windows 11 (10.0.26300), Python 3.12.10, SQLite 3.49.1, LanceDB 0.37.1,
  and CPU-only torch 2.13.0. Its file cache was warm. **This is not an 8 GB machine** (§5).
- **Disk:** free space on C: was 53.9–56.4 GB, below the benchmark harness's 60 GB floor. For these runs only,
  the owner approved lowering `disk_guard.FLOOR_GB` to 50 GB:
  - each run had a budget of 2–3 GB and ran alone, under the guard's independent watchdog;
  - the lowest free space during any run was 53.9 GB;
  - every run's scratch folder was removed by the guard;
  - the floor is back at 60 GB (`git diff` shows no change to `disk_guard.py`).
- **Comparison caution:** the same unchanged S0 code paths ran slower on this day than in S0. For example, a
  nested workspace count at 1M rows took 390–480 ms against 276–285 ms in S0. Compare relative changes within
  this record rather than absolute values against S0.

## 1. Catalogue scale (`scale_catalogue.py`, 10k / 100k / 1M rows × 3 distributions)

### Claim

| 1M rows | S0 (before S7) | S8, before tuning | S8, final |
|---|---|---|---|
| Claim (10), all pending, p50 | 803 ms | 1,291 ms | **17 ms** |
| Claim (10), ready-heavy, p50 | 147 ms | 312 ms | **20 ms** |
| Claim (10), changed-heavy, p50 | 466 ms | 785 ms | **20 ms** |
| Claim p95 (all three) | 344–815 ms | 467–1,372 ms | 278–306 ms (the first claim after the build, cold cache) |

- The figures include the benchmark putting the claimed rows back after each claim (about 4 ms).
- A per-claim profile at 1M rows measured:
  - **first claim:** 255 ms, with nothing cached yet;
  - **the next 15 claims:** 8–11 ms each.
- The S0 budget is a claim of 20 ms or less at 1M rows. **It is met in steady state.**

**What changed:**
- **Schema 14:** two partial, covering indexes over the claimable rows only (`idx_documents_claim_id`,
  `idx_documents_claim_path`).
- **The claim query:** it reads those indexes instead of sorting the whole table.
  - First it looks through the 2,000 oldest claimable rows (`CLAIM_WINDOW`). This is exact whenever those rows
    hold enough files from the active workspace.
  - Otherwise it reads each workspace folder's range of the path index.
- **Ordering:** unchanged. The active workspace's files come first, oldest first; every fourth claim takes
  other workspaces' files first (S7).

### `/status`

| 1M rows | S0 | S8, before tuning | S8, final |
|---|---|---|---|
| all pending | 1,496 ms | 4,209 ms | **680 ms** |
| ready-heavy | 1,436 ms | 3,931 ms | **943 ms** |
| changed-heavy | 1,473 ms | 3,757 ms | **1,000 ms** |

- **Cause of the regression:** S7 added a coverage count and a measured-pace estimate, each a full pass over the
  table.
- **Fix:**
  - a single grouped pass over a narrow covering index (`idx_documents_state`);
  - per-folder counts from `idx_documents_scope_live`, which replaces `idx_documents_scope_id`;
  - the pace estimate reads the newest values from `idx_documents_processed_at`.

### `queue_outdated` (requeueing after a pipeline change)

- **The fixture is a worst case.** Its synthetic "completed" rows have no recorded pipeline, so 60–95 % of rows
  are requeued on every call.
- **Totals at 1M rows:** 42–54 s, against 9.3 s in S0. The new indexes make each requeued row cost more.
- **Change:** this used to be **one write transaction** of 28–46 s. It now commits in pages of 20,000 rows
  (`QUEUE_PAGE`), so other writers wait for one page, not the whole run. An interrupted run is finished by the
  next cycle.
- **In practice:** a real catalogue reaches this only when a pipeline version changes. With nothing to requeue,
  the call costs about 1.8 s at 1M rows per cycle.

### Unchanged

- **Image-pending query:** about 2 ms at every size.
- **Nested-workspace count:** 390–480 ms at 1M rows. Its SQL was not changed. It is not on the claim or status
  path; it is used for workspace listings and "found elsewhere" counts.
- **Memory:** process private bytes did not grow with catalogue size.

## 2. Discovery, rewalk and resume (`rewalk_resume.py`, 100k files)

| | S0 | S8 |
|---|---|---|
| First scan, 100k-file tree | about 77 s of hashing alone | **14.6 s, 0 hashes** (metadata only, S5) |
| First scan, 100k entries in one folder | — | 12.8 s, 0 hashes |
| Unchanged rewalk | 8.3 s (12,100 files/s) | 9.9–12.0 s (8,300–10,100 files/s), 0 hashes, no WAL growth |
| Repeated 3 s sessions, tree | S0, 30 s sessions: no progress after session 1 | **+16,500 files per session**, 20–40 entries listed again, then completed in 2.5 s |
| Repeated 3 s sessions, one 100k-entry folder | — | 18,000, then +5,000, +1,500, +500, +0: **no progress**; completed in 12.5 s once uninterrupted |

The last row is the plan's known limit (§5.3), now measured:

- A folder that is cut off part-way is listed again from its start.
- So a single folder that needs longer than one run is never finished while every run is cut short.
- The lane does not cut a folder off for time: a time slice ends only after a folder finishes.
- A run is cut short only by quitting Syami or by low disk space.
- So this applies only if Syami keeps being closed within roughly the time one listing takes (about 13 s for a
  100k-entry folder on this machine).
- Persisting a listing offset was rejected as unsafe (review §5.3). **Not fixed; documented.**

## 3. End to end, real model (`e2e_baseline.py --fixture small`)

The small fixture has 310 mixed documents (PDF, DOCX, PPTX, TXT, MD). Three runs, plus two with pause requests
every 5 s.

| Measure | S0 | S8 |
|---|---|---|
| First publication after workspace acceptance | 6.3–7.4 s | 6.6–7.9 s |
| First content-searchable result, independent reader process | 14.0–15.0 s | 13.6–16.0 s |
| Total to fully indexed | 61.5–62.4 s | 60.3–68.5 s |
| Indexing process tree, peak private | 1.86 GB | 1.86 GB |
| Reader search, p95 during indexing | 97–101 ms | 140–153 ms |
| Reader search, p95 idle | 79–93 ms | 68–98 ms |
| Reader lag behind each publication | 0.12–0.75 s | 0.12–0.85 s |
| Pause latency while processing | p50 0.9 s, max 2.59 s | first S8 run max 4.15 s; **after the fix: 0.06–0.22 s (11 samples)** |
| Pause latency during cleanup and reconciliation | — | 2.68 s (1 sample) |

Notes on the table:

- **Pause fix:** the default (single) publisher processed its whole claimed batch of 10 before checking for a
  pause. It now checks between documents, as the batched publisher did. The rest of the batch goes back to the
  queue without using an attempt (`test_yield_between_documents.py`).
- **Reader p95 during indexing:** 140–153 ms, at the edge of the 150 ms provisional budget. It was also higher
  than S0, on a day when unchanged code was slower overall.
- **The small fixture cannot show prioritisation.** Its scan takes 0.14 s, so first-result times are set by
  model load and per-document publication, not by discovery order. Ordering and fairness are shown by the S6/S7
  tests, not by a timing.
- **Hash passes:** still 2 per document (620 opens for 310 files). These are the stable-content checks at
  processing time; the scan itself reads no file contents.
- **Storage:** 624 LanceDB data files and 1,256 manifests for 310 documents. This is the default single
  publisher; the write path is unchanged since Group 1.

## 4. Non-benchmark acceptance work

- **New: a real process kill in the middle of a folder sweep (review §7.1 barriers 1, 2 and 9).**
  - Test: `test_sweep_kill.py`, using the new barrier `scan_committed`.
  - A real process is killed right after a discovery batch commits, while files are added and removed in an
    already-listed folder during the downtime.
  - A fresh session:
    - resumes the same sweep (`runs = 2`);
    - revalidates in a second sweep;
    - finds the new file, and holds (does not destroy) the removed one;
    - leaves every file read once, nothing claimed and no frontier rows.
  - **Finding:** the raw `process_child cycle` tool path does not resume a killed sweep, because it runs no
    owner start-up recovery. That sweep is left `running` and a new one starts. Interactive sessions, the
    product path, do resume. Tools and tests only; the raw cycle path also takes no owner lock.
- **New: workspace folders merged or split while a sweep is suspended (review §7.2).**
  - Test: `test_sweep_topology.py`.
  - Files keep their ids and data.
  - The abandoned sweep is neither resumed nor allowed to finish the new arrangement.
  - Nothing unvisited is deleted.
- **Already covered by earlier stages:**
  - claim, extraction, LanceDB-append, publication and recovery kills (`test_startup_recovery.py`,
    `test_process_harness.py`, `test_attempt_guards.py`);
  - two windows on one data folder (`test_index_owner.py`);
  - S4 absence and move scenarios (`test_absence.py`);
  - S6 traversal (`test_durable_traversal.py`, `test_fair_scheduler.py`);
  - S7 priority and status (`test_workspace_priority.py`);
  - SQLite runtime check (G1.7).
- **Crash-test flake, cause found and fixed.**
  - What happened: twice (`test_a_killed_owner_is_recovered_at_the_next_start_without_the_lease`, and
    `test_a_kill_at_a_named_barrier_is_reproducible` in one of 4 repetitions) a document ended `failed`.
  - The recorded error was `PermissionError: [WinError 5]` on the **test barrier's own counter file**. The
    barrier replaces it while the test process reads it, and Windows refuses the replace.
  - This was a race in the test harness, not in indexing. `test_barrier` now retries the replace briefly. The
    barrier only runs when the crash-test environment variables are set.

## 5. Not measured, and why

| Measurement | Status |
|---|---|
| 8 GB / 16 GB machine | **Blocked:** no such machine. Do not infer 8 GB suitability from this 24 GB laptop. |
| Large mixed tree end to end (`e2e_baseline.py --fixture large`) | **Not run** (owner rule: the large-tree run filled the disk on 2026-12-08). The script now refuses it, and the small run is guarded. |
| Content-heavy subset and OCR at scale | Not run: needs a real corpus and more disk than the 2–3 GB budget. |
| `scale_store.py`, `storage_amplification.py`, `fts_unindexed.py` | Not rerun: the LanceDB write path and maintenance are unchanged since Group 1, so their S0/Group 1 numbers stand. |
| `freshness_churn.py` | Not rerun: S5's short content-search gap for touched files is an accepted decision, and its correctness is covered by tests. |
| Cold-cache figures, power-loss durability | Not claimed (they need a reboot or a VM hard-reset experiment). |
| Pause during cleanup and reconciliation | Measured once (2.68 s): that step has no internal checkpoints. Not changed in S8. |

## 6. Budgets after S8 (this machine)

| Budget | Value | Status |
|---|---|---|
| Claim at 1M rows | ≤ 20 ms | met in steady state (8–20 ms); first claim on a cold cache about 0.25–0.3 s |
| `/status` at 1M rows | — | 0.7–1.0 s |
| Pause while processing | ≤ 1 s p95 | met (≤ 0.22 s) with the single publisher; not during reconciliation |
| Search p95 during indexing | ≤ 150 ms | 140–153 ms: at the edge |
| Discovery slice | ≤ 0.5 s or 500 entries | unchanged; the scan reads metadata only |
| Resume | progress in every run | met for trees; not for a single folder whose listing outlasts every run |
| Resource envelope | about 1.9 GB indexing tree, plus about 1.55 GB per search process | unchanged |

No universal time-to-index promise is supported. Estimates in `/status` come only from the measured recent pace
(S7).
