# Group 1 — G1.4 completion report

Date: 2026-12-09. Plan: `GROUP_1_REVISED_IMPLEMENTATION_PLAN.md` §8 (start-up recovery of claims, sessions and
folders). Nothing is committed.

**Overall:** full suite **1,678 passed, 6 skipped, 0 failed** (12 min 22 s). Before this work it was 1,664 passed, 6 skipped. `pyrefly` reports
0 errors on the changed source files.

---

## What changed

**New `application/recovery.py`: `recover_index_state(db, owner_since, repair_fulltext)`**

It runs only in the process that holds the index lock. Each step is idempotent and logged with its counts. A
failing step is logged, the next step still runs, and recovery never stops Syami from starting.

1. **Orphaned claims.** Every row still `processing` goes back to `pending`: `processing_started_at = NULL`,
   `claim_seq + 1`, and no attempt used. Only the owner claims, and this process has just become the owner, so
   every such row belongs to a process that ended without finishing. The `claim_seq` increment means anything the
   dead attempt could still publish is rejected by the G1.3 guards.
2. **Interrupted scans.** Scan sessions still `running` that started before this process became the owner get
   `status = 'failed', outcome = 'stopped'`, the existing record for a scan stopped part-way. Sessions this
   process started itself after taking the lock are left alone.
3. **Interrupted folder deletions.** The folders of `abandoned` or `discarded` indexes that still exist are
   deleted. Before deleting, it applies the registry's path checks: the folder must be in the data folder and named
   `lancedb…`, and no live index may name it. A folder that cannot be deleted now (for example a file held open)
   is reported and retried at the next start.
4. **Full-text repair request.** If a reader asked for a missing full-text index (`meta.fts_repair_requested`,
   G1.2), recovery creates it under the space guard. If space is refused or the repair fails, the request stays
   and the lane's maintain stage retries every cycle.

**`session/coordinator.py`**
- The order at start is: index lock, then migration (`init_db`), then file-task recovery, then
  `recover_index(owner_since)`, then the lane.
- An observer that takes over runs `recover_index` after taking the lock and before starting its lane.
- An observer never runs recovery.
- The report is kept as `coordinator.recovery_report`.

**`index_registry.py`**
- `discard_previous` now records `discarded` first and deletes the folder after it. A deletion cut short is
  finished by step 3. (This was moved here from G1.1.)
- New `finish_folder_deletions(db)` and a shared path check, `_deletable_folder`.

**`indexing.py`**
- New `close_interrupted_scans(connection, started_before)`.

**Test barriers (inert in normal use)**
- `extracting`: in the isolated extraction child, before a file is read.
- `recovering`: after step 1 is committed.

**`/status` (follow-up from G1.3)**
- While `syami.db.pre11.bak` exists, `/status` shows a "Backup" line with its name and size. The line says it is
  the database from before the last update, kept in case you go back to an older Syami version, and that you can
  delete it once you no longer need it.
- Files: `status.py` (`StorageStatus.backup`) and `render.py`.

**Harness and evaluation**
- In `tests/process_child.py`, the session's `started` and `owner` events carry the recovery report.
- `eval/indexing/group0_validation.py` has a new `--recovery` option for the kill part. With it, no lease is
  expired by hand: each restart runs `recover_index_state`, and the report records what each start released.
- New `eval/indexing/g1_4_recovery_timing.py`.
- The `README.md` rows for both scripts are updated.

## Tests: new `tests/integration/test_startup_recovery.py`, 14 passed

| Test | Result |
|---|---|
| **T1.4-a, after a claim** (real kill, `claimed`, second batch) | 10 orphaned claims. At restart, recovery released 10 and the first claim came **2.0 s** after the process started. After the first cycle: 24/24 completed, nothing left `processing`, no missing live rows, no leftover versions, consistency empty |
| **T1.4-a, during extraction** (`extracting`, in the extraction child; the kill takes the whole tree) | 7 orphaned claims, all released. First claim at **2.1 s**. The end state is the same |
| **T1.4-a, after the chunk append, before the commit** (`chunks_appended`) | 8 orphaned claims, all released. First claim at **2.5 s**. The dead attempt's appended chunk rows were removed by the first cycle's reconcile (no leftover versions) |
| **T1.4-b** (kill during recovery) | The setup is an owner killed with claims outstanding, plus a scan session left `running` and an index folder whose deletion was cut short. A restart killed at `recovering` had already released the claims (committed) but not removed the folder. The next start released 0 claims, removed the folder and completed everything, with consistency empty: **it converges** |
| **T1.4-c** (order) | Task recovery, then index recovery, then the lane. The M4 recovery tests (`test_session_tasks.py`, `test_tasks_e19.py`) pass unchanged |
| An observer never recovers | The owner's in-progress claim is untouched while the observer observes. When it takes over, it recovers before its lane starts and releases that claim |
| Step 1 | Claims go back to pending: `claim_seq + 1`, attempts unchanged. The killed attempt's own `process_document` call is rejected (`AttemptRejected`). The documents are claimed at once. A second run releases 0 |
| Step 2 | A session started before the owner took the lock is closed as failed/stopped. This process's own later session is left running |
| Step 3 | Leftover `discarded` and `abandoned` folders are removed and the active index is untouched. A second run removes nothing. A record pointing outside the data folder, or at a folder not named `lancedb…`, is never deleted |
| `discard_previous` order | With the deletion forced to fail, the state is already `discarded` and the folder remains. Recovery reports it as left while the failure persists, then removes it |
| Step 4 | A requested full-text index is created and the request is cleared. Refused for space, it stays requested (`waiting_for_space`) and nothing is created |
| `/status` backup line | Shown while the copy exists; gone when it is deleted |

## Acceptance

**Restart to first claim on a 10k-document catalogue** (``eval/local/indexing/g1_4_recovery_timing_20261209_021214.json``)

Setup:
- The data was 10,000 synthetic text files in a `disk_guard` scratch folder (60 GB floor), with scratch
  `LOCALAPPDATA` and `APPDATA`. The real data folder was not used.
- Indexing used real sessions (index lock, lane, isolated extraction child) with the tests' bag-of-words embedder,
  so there is no model to load and the plan's "plus model load" is zero here.
- Before each kill, 40 files were edited so there was work to claim.
- The restart's first cycle scans all 10,000 files before it claims, so the time includes that scan.

Initial indexing of the 10,000 files took 2,888 s (10,000 completed).

| Kill point | Orphaned claims | Released at restart | Restart → first claim | Restart → end of first cycle | After the first cycle |
|---|---|---|---|---|---|
| After a claim | 10 | 10 | **3.44 s** | 31.1 s | 10,000 completed; 0 processing; consistency empty |
| During extraction | 7 | 7 | **3.38 s** | 33.4 s | same |
| After the chunk append, before the commit | 8 | 8 | **3.38 s** | 33.7 s | same, with no leftover versions |

- **Acceptance (≤ 5 s plus model load) is met.** The 3.4 s includes Python start-up, the lock, the migration
  check, both recoveries (0.0–0.02 s) and a scan of all 10,000 unchanged files.
- A real start also loads the embedding model, which is not measured here.
- The `disk_guard` scratch folder was removed afterwards.

**Group 0 kill experiment, repeated with no manual lease expiry**
(`eval/local/indexing/group0_validation_20261209_020931.json`, `--parts kill --recovery`)

| Kill at | State after the kill | Released at the next start |
|---|---|---|
| ≥ 60 completed | 61 completed, 9 processing, 530 pending | 9 |
| ≥ 250 completed | 251 completed, 0 processing | 0 |
| ≥ 430 completed | 431 completed, 0 processing | 0 |

- **End: 600/600 completed**, with no inconsistencies before or after reconcile, no document with several
  versions and no live version missing.
- Only the first of the three kills landed mid-batch. The other two landed between batches, because the
  experiment kills when it sees a count, not at a barrier. The deterministic mid-batch kills are T1.4-a above.

## Deviations from the plan

1. **Step 4 serves the reader's request only.** An active table that lacks a full-text index *without* a request
   is created by the first cycle's maintain stage, which runs before that cycle's first claim (G1.2). Recovery does
   not open LanceDB unless asked, so a normal start stays quick.
2. **Recovery runs in the start-up path itself**, synchronously, before the lane starts. Steps 1, 2 and 4 are
   small SQL updates, 0.0–0.14 s in these runs. Step 3 deletes folders only after a cut-short deletion, which is
   rare. A large leftover folder would make that one start slower.
3. **Step 2 only closes sessions that started before this process took the lock** (`owner_since`). The plan says
   "running sessions", but the owner's own user-turn rescan could otherwise be closed by a takeover racing it.
4. **T1.4-b's extra leftovers are fixture state.** The running scan session and the cut-short folder deletion were
   written into the scratch database and folder. The claims and the interrupted recovery come from real kills.
5. **Two new inert barriers**, `extracting` and `recovering`. The plan named a `during_extraction` kill point but
   no barrier existed for it.
6. **One existing test's comment changed.** `test_process_harness.py::test_kill_at_a_barrier_then_restart` says
   the claims wait out the lease "today". That is still true for its raw `cycle` mode, which runs no recovery, and
   the comment now says so. Its assertions are unchanged.

## Issues and limits

- **A file that kills the whole process is retried at every start.** Recovery uses no attempt for an orphaned
  claim. A file that crashes the interpreter inside the extraction child is already handled, but one that crashes
  the main process (none is known) would be claimed again at each start. Before G1.4 the 30-minute lease slowed
  this down. A crash counter would fix it, but it is not in the plan.
- **The 30-minute lease remains** for a live but hung owner, as the plan says.
- **Restoring the backup is not yet in the user docs.** Proposed text for `SETUP.md` (troubleshooting), to add
  once you agree:
  > To go back to a Syami version from before the 11th database update: close every Syami window. In the data
  > folder, rename `syami.db`, `syami.db-wal` and `syami.db-shm` (the last two only if present) to `syami.db.new`,
  > `syami.db.new-wal` and `syami.db.new-shm`, so the newer log files stay with their own database. Then rename
  > `syami.db.pre11.bak` to `syami.db`. Changes made after the update are not in the restored copy, so the older
  > version indexes those files again.
  >
  > The newer log files must never stay next to the restored copy.
- **No removal command for the backup.** You can delete it by hand, and `/status` says so. A command would be
  new scope.

## Not touched

- `docs/SESSION_HANDOFF.md`, the user docs, the real data folder (`%LOCALAPPDATA%\Syami`), dependencies, and
  G1.5 or batching work.
- Nothing was committed, pushed, stashed or reset.
