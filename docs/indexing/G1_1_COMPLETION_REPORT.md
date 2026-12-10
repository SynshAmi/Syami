# Group 1, G1.1: one indexing owner per data folder (completion report)

Date: 2026-12-08. Scope: plan §5 of [GROUP_1_REVISED_IMPLEMENTATION_PLAN.md](GROUP_1_REVISED_IMPLEMENTATION_PLAN.md).
**Not committed.** No schema change and no data migration. Rollback: stop taking the lock in
`SessionCoordinator.start` and `init_db`; behaviour returns to before.

## 1. What changed

| Area | Change | Files |
|---|---|---|
| **Lock** | `index.lock` next to `syami.db`: a non-blocking byte-range lock (`msvcrt.locking`) on a handle the owner keeps open, released by the OS when the process ends. `IndexOwnership` (one per data folder per process) records which session owns it, so a second session object in the same process also observes. `FileLock` is the generalised `_SessionLock`, which file tasks now use unchanged | new `infrastructure/runtime/owner_lock.py`; `tasks/service.py` (`_SessionLock = FileLock`) |
| **Schema** | `init_db` only reads `user_version` when the schema is current: no write, no lock. A newer schema is refused as before. An older or new database migrates only under the lock, either the owner's or one taken for the migration; otherwise `SchemaUpgradeBlocked` is raised and nothing changes. The CLI prints its message and exits 1 | `infrastructure/database/db.py`, `interface/cli.py` |
| **Session start** | Order: try `index.lock` → `init_db` (migrate if needed) → task recovery under `tasks.lock` → lane. The lane starts only in the owner. Lock order is `index.lock` before `tasks.lock`; both are try-locks, so no deadlock | `session/coordinator.py` |
| **Observer** | Searches, `/status`, file tasks and folder, workspace and exclusion changes are recorded in SQLite. It never runs the lane (scan, processing, upkeep, reconcile, rebuild, image encoding) and never registers the index. Folder and workspace removal leave tombstones (`sync_scan_scopes(defer_vectors=True)`), which search already hides, and the owner's reconciler deletes their vectors, then the rows. `/scan`, `/pause` and `/resume` say indexing runs in another window. A change that needs a rescan records `meta.rescan_requested`, which the owner picks up at its next check. A complete `/list` is refused with an explanation rather than built from a possibly stale index | `session/coordinator.py`, `workspaces.py`, `interface/copy.py` |
| **Takeover** | A watcher thread retries the lock every `owner_retry_seconds` (default 30). On success it starts the lane and tells the user | `session/coordinator.py` |
| **Status** | `/status` shows "Indexing runs in another Syami window (this one takes over when it closes)"; the start notice says the same | `interface/render.py`, `interface/copy.py` |
| **Diagnostics** | Each LanceDB commit is logged as `<pid> <operation> <table>` to `SYAMI_DEBUG_COMMIT_LOG` when that variable is set; inert otherwise | `infrastructure/vector/lancedb_store.py` |

## 2. Tests (real processes unless noted)

| Plan test | Result | Measured |
|---|---|---|
| T1.1-a exactly one owner | 50 of 50 trials, two processes each | — |
| T1.1-b takeover after a kill | passed | **Lock free 0.22–0.27 s after `taskkill /F`** (5 trials, Audit U1 settled); the observer became owner **0.99 s** after the kill with a 1 s retry, then indexed |
| T1.1-c observer removal (in process) | passed | 8 tombstones, **LanceDB table versions unchanged**, hidden from search; the owner's next cycle deleted vectors and rows |
| T1.1-d extraction child | passed | The lock is free after only the session process is killed. **Audit U2: the extraction child did not outlive its parent** (dead within 2 s) |
| T1.1-e `syami search` path | passed | Ran while another process held the lock. `user_version`, table versions and the LanceDB file list were unchanged, and the commit log was empty |
| T1.1-f older schema plus a running owner | passed | Exit 1 with "needs an update"; database bytes (SHA-256) and `user_version` unchanged; no new files. Without an owner, the same command upgrades |
| T1.1-g lock ordering | passed | 200 random interleavings across 4 threads; no hang, never two holders |
| **Two-window acceptance** | passed | 120 files: **every commit in the log came from the owner's pid**; the observer made 162 searches with **0 errors** and 0 degraded; `user_version` unchanged |
| Unit (`test_owner_lock.py`) | 7 passed | ownership semantics, migration refused and then allowed, observer commands and status, rescan request, takeover |
| Full suite | see §4 | |

## 3. Deviations from the plan, and why

- **No 10-second wait at start.**
  - The plan waited up to 10 s for the lock in case Windows released a killed holder slowly. The release was
    measured at 0.25 s, so waiting would only delay every legitimate second window.
  - A session that cannot take the lock observes at once and retries every 30 s, so takeover after the owner
    ends takes at most about 30 s.
- **`open_schema(owner)` was not split out; `init_db` does the same job.** It reads only when current and
  migrates only under the lock.
  - The schema is read once per call, not cached per process. One existing test lowers `user_version` and
    expects a re-migration, and the read is cheap.
- **The observer does not wait for the owner's rescan.** It records the request; the owner acts within 30 s.
  A complete `/list` in an observer is refused with an explanation instead.
- **`discard_previous` and `abandon_build` have no product caller.** The rebuild runs only in the owner's lane.
  Reordering `discard_previous` (state first, then delete) moves to G1.4, where recovery finishes a part-deleted
  folder.
- **The two-window acceptance was one full indexing run of 120 files**, with the observer searching for 45 s,
  not 10 minutes. A longer run adds time but no new code path.
- **llama-server was not tested.** It is not a Python child, and Python opens the lock file non-inheritable, so
  no child receives the handle. T1.1-d shows the lock frees when the session dies even while a child lives.

## 4. Known limits that remain (and where they are closed)

- **An observer can still write to LanceDB in one narrow case:** opening a table that has no full-text index
  creates one. This happens only in the instant between the owner creating a new table and creating its index,
  or on a damaged store. The two-window test starts searching after the first publication for this reason.
  **G1.2** (read-only readers) closes it.
- **Before the owner has registered the index folder** (a brand-new data folder), an observer's first search
  can register it: an `INSERT OR IGNORE`, which the plan allows, plus a layout check that opens the store. G1.2
  makes that check read-only.
- **Claims of a killed owner still wait out the 30-minute lease** (**G1.4**).
- **The raw scheduler takes no lock**, and neither do tools and tests that drive `DocumentProcessingScheduler`
  directly, as `process_child cycle` does. The product starts indexing only through the session.

## 5. Full suite

**1,636 passed, 6 skipped, 0 failed** (8 min 52 s), including the M4 task-recovery tests unchanged and the G1.0 harness tests. `pyrefly` on the changed source files: no errors.
