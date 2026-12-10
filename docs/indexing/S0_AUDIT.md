# S0 — Indexing architecture and lifecycle audit

Stage S0 of the indexing plan in `SYAMI_INDEXING_PLAN_REVIEW.md` (the review, "Astra"). This document is the
repository-backed audit (deliverables 1–3 and 7). Measurements, the NTFS identity matrix, budgets and the
S0 recommendation are in [S0_P0_RESULTS.md](S0_P0_RESULTS.md).

- **Code audited:** `master` at `53593c5` (working tree clean apart from untracked owner files). No production
  code was changed in S0.
- **Evidence rule:** every statement cites the source line it rests on, or the experiment in `eval/indexing/`
  that demonstrated it. "Not verified" marks what neither establishes.
- **Existing documents unchanged:** ARCHITECTURE.md, TECHNICAL_OVERVIEW.md, SETUP.md and results.md still
  contain statements this audit contradicts; §8 lists them for a later, explicit documentation decision.

## 1. Runtime facts (verified on the development machine, 2026-12-08)

| Item | Value | Source |
|---|---|---|
| Python | 3.12.10 (64-bit, MSC v.1943) | `sys.version` |
| SQLite runtime | **3.49.1** | `sqlite3.sqlite_version` |
| LanceDB / PyArrow | 0.37.1 / 25.0.1 | package versions |
| `lancedb.connect` `read_consistency_interval` default | `None` | `inspect.signature` |
| sentence-transformers / torch | 5.7.0 / 2.13.0+cpu, torch threads 10 | package versions |
| SQLite pragmas set by Syami | `foreign_keys=ON`, `busy_timeout`, `journal_mode=WAL` (init_db); `synchronous` not set (driver default) | `infrastructure/database/db.py:20-40` |
| Volumes | one fixed NTFS volume (C:); no second volume, no removable media | `Get-Volume` |
| Privileges | not elevated; Developer Mode off; `LongPathsEnabled = 0` | registry, token |

SQLite 3.49.1 is older than 3.51.3, the release the review cites for a WAL-reset race fix (E5).

**sqlite.org/wal.html §11 (read 2026-12-08):**
- the bug is "likely present" in 3.7.0 through 3.51.2;
- it is fixed in 3.51.3 and later, with backports in 3.50.7 and 3.44.6; no 3.49.x release is named;
- it needs WAL mode with two or more connections writing or checkpointing at the same instant;
- the page calls it a rare, tight-timing race and "not an emergency".

So 3.49.1 is presumably affected, and Syami is exposed in principle: lane, search and other-window
connections all use WAL. It was not reproduced here. It is a dependency question for S1 (§7), not a schema
question.

## 2. Current lifecycle, end to end

```
SessionCoordinator.start (session/coordinator.py:385-398)
  BackgroundLane (session/lane.py): one thread, run at start / trigger / every 1800 s
    cycle (coordinator.py:2154-2164): sync_scan_scopes(remove=False)
      DocumentProcessingScheduler.run_cycle (documents/scheduler.py:142-210), strictly sequential:
        1 for each enabled scan_scope: index_directory (application/indexing.py:598-765)
            scan_directory (infrastructure/filesystem/scanner.py:91-171): os.scandir depth-first,
              listing closed before yielding; links/loops skipped; cloud-only from listing data
            _record_seen_file (indexing.py:352-442): SELECT by path; size+mtime fast path;
              SHA-256 for new / reappeared / changed supported files
            batch commit + checkpoint every 0.5 s or 500 files (indexing.py:44-47, 663-707)
            only if the walk completes: _reconcile_scope (moves, buffered new files, deletions)
        2 maintain_indexes (index_rebuild.py:400-414)
        3 queue_outdated (processing.py:388-422); worker batches (documents/worker.py)
            process_document (processing.py:242-323): isolated extraction -> chunk -> embed ->
              re-hash -> LanceDB write_document -> SQLite commit (live versions) -> retire
        4 reconcile (reconciliation.py:48-98)
      then _encode_images (CLIP), only if the cycle was not stopped
Search: execution.py -> LanceDB candidates -> admission.py (SQLite is the authority)
```

The barrier: steps 2–4 run only after every scope's scan completes in the same cycle; a stopped scan ends the
cycle (`scheduler.py:166-178`). Later scans (any scope that already has rows) buffer new files in memory and
insert them only when the walk completes (`indexing.py:693-711`); a stopped later scan discards them.

## 3. The ten verification points

### 3.1 Document identity and volume identity

- **Document identity** is the SQLite row id. `documents.path` is `NOT NULL UNIQUE` (`migrations.py:71`),
  normalised with `os.path.normcase(os.path.abspath())` (`indexing.py:154-155`). One row per path.
- **Filesystem identity** is `documents.file_id TEXT` (`migrations.py:127`), written as
  `f"{st_dev:x}:{st_ino:x}"` (`scanner.py:41-50`) from `os.stat` (`scanner.py:163`). It is `None` for
  cloud-only placeholders (`scanner.py:153-158`) and when `st_ino == 0` (non-NTFS, some shares).
- **Measured width** (identity matrix, real NTFS, this Python build):
  - `st_dev` is the **64-bit** volume serial (equal to `FILE_ID_INFO.VolumeSerialNumber`, e.g. `b88488298487e868`);
  - `st_ino` is the **128-bit** `FILE_ID_INFO.FileId`. On NTFS its high 64 bits are zero and its low 64 bits
    equal the classic file reference: a 48-bit MFT record number plus a 16-bit sequence number.
- **Storage is lossless.** TEXT hex has no integer-range limit; nothing truncates it into a signed integer.
  No storage change is needed.
- **Volume binding:** the identity carries the volume serial, so a drive letter is not part of it (`subst` test:
  the same identity through two letters). Scan scopes, however, are bound to **paths**
  (`scan_scopes.path`, `migrations.py:20`). There is no volume binding on a scope, so a different volume
  mounted at the same letter is not detected as different (not testable here: one volume).
- **Use today:** `file_id` is used only for after-walk move resolution within one scope (`resolve_moves`,
  `indexing.py:98-149`, fed by `_reconcile_scope`'s `WHERE scope_id = ?`, `indexing.py:470-479`). A move
  between scopes is a delete plus a new document (identity matrix, Part B: row 3 deleted, row 9 new).
- **Identity is not a change signal today.** On an unchanged size and mtime, the scan rewrites `file_id`
  without invalidating content (`indexing.py:406-414`). In the identity matrix, Part B, a file deleted and
  recreated with the same size and restored mtime was reported `unchanged` while its `file_id` changed.

### 3.2 Processing claims, publication ordering, stale-attempt protection

- **Claim:** an atomic `UPDATE … WHERE id IN (candidate CTE) RETURNING id` sets `processing` and
  `processing_started_at` (`worker.py:37-83`). Candidates:
  - `pending`;
  - `processing` with an expired lease (`LEASE_SECONDS = 1800`, `lifecycle.py:8`);
  - `failed` with attempts left and a retry due.

  Order: active workspace first, then `id` (`worker.py:56-61`). There is **no attempt identifier**; the lease
  is the only abandonment rule.
- **Publication** (`processing.py:288-315`):
  1. `store.write_document` appends rows under a new `row_version = time.time_ns()`, first to the chunks
     table, then to the names table: two LanceDB commits (`lancedb_store.py:250-266`);
  2. one SQLite `UPDATE … WHERE id = ?` sets `completed`, `indexed_content_hash`, `indexed_chunk_version`,
     `indexed_filename_version` and `indexed_pipeline`, then commits;
  3. `store.retire` deletes every other version of that document.
- **Stale-attempt protection:**
  - the re-hash at the end of `prepare` must equal `documents.content_hash` as read **at the start** of the
    attempt (`processing.py:229-231`);
  - the publishing `UPDATE` is **not a compare-and-set**: it has no `WHERE content_hash = ?`, no status or
    revision check (`processing.py:292-304`).

  Within one process the single lane makes this safe: no scan runs between read and publish. Across processes
  (two windows each run a lane, §3.5), a scan in window B can change `content_hash` between window A's
  re-hash and A's commit. A then records `indexed_content_hash` = old bytes over a row whose `content_hash`
  is new. Admission rejects that pair (hash mismatch, `admission.py:58-62`), so stale content is not shown,
  but the row is left `completed` and stuck until another change. Not reproduced in S0; it follows from the
  code.
- **Retries:** `FileChangedDuringProcessing` counts as an ordinary failed attempt with exponential backoff
  (`processing.py:355-360`, `lifecycle.py:43-47`). A frequently saved file can exhaust its five attempts
  without any parser fault. Review §4.3 asks for a quiet-period state instead.

### 3.3 Stable-input validation during extraction and embedding

- Extraction runs in a long-lived child process that receives the **path** and opens it itself
  (`infrastructure/documents/isolation.py:76-90`). The parent hashes and embeds.
- Validation is one post-hoc check: the SHA-256 of the file after extraction and embedding must equal the
  hash recorded by the scan (`processing.py:229-231`).
- **Gap:** a file changed and changed back during extraction passes the check while the parser read other
  bytes (an ABA change). Neither a stable handle nor a snapshot is used. Probability is low; the review asks
  that it be closed or documented (§2.7).
- **Hash passes measured:** 2 SHA-256 passes per new supported file in the indexing process (scan and
  verification), plus the extraction read in the child (e2e small baseline: 620 opens for 310 files).
- Embedding has no input of its own beyond the extracted text; no further validation applies.

### 3.4 Every code path that writes to LanceDB or maintains it

| Writer | Call | Process / thread | Under the lane? |
|---|---|---|---|
| Processing | `write_document`, `retire` (`processing.py:289, 311`) | lane thread | yes |
| Scan after walk | `update_document_metadata`, `delete_document` (`indexing.py:562, 577`) | lane thread, **or the user's turn** (below) | partly |
| Reconciler | `delete_document`, `update_document_metadata`, `write_filename`, `retire`, `maintain` (`reconciliation.py:84-187`) | lane thread | yes |
| Rebuild | `delete_document`, `write_document`, `retire` (`index_rebuild.py:146-280`) | lane thread (`maintain_indexes`) | yes |
| Folder removal | `delete_document` (`folders.py:201`) | user turn, inside `lane.exclusive()` | serialised in-process |
| Workspace / root removal | `delete_document` (`workspaces.py:430`) | user turn, inside `lane.exclusive()` | serialised in-process |
| Auto-optimise | `table.optimize()` (`lancedb_store.py:184-199`) | any writer, after an append | follows the writer |
| Table creation | `create_table` + FTS (`lancedb_store.py:170-176`) | first writer | follows the writer |
| **FTS self-repair on open** | `_verify` → `_create_fts` (`lancedb_store.py:128-142`) | **any reader**, including `syami search` and a second window | **no** |
| **Complete-list rescan** | `index_directory` with a store (`coordinator.py:815-830`) | **user turn**, inside `exclusive()` | serialised in-process, no checkpoint |
| Index discard | `shutil.rmtree` of a previous index (`index_registry.py:122-136`) | user turn | n/a (not the active index) |

- **Readers can write.** A search that opens a table whose FTS index is missing creates it
  (`_get_table` → `_verify` → `_create_fts`). The code already handles the commit conflict with a concurrent
  creator (`lancedb_store.py:155-167`), which confirms the cross-process path is real.
- **A user turn can run an unbounded scan.** "Complete list" rescans every covering scope synchronously with
  no checkpoint (`coordinator.py:815-830`). On "My user files" (about 136k entries) the turn would block for
  the whole walk.

### 3.5 Cross-process locks

- **The only cross-process lock is `tasks.lock`** (`application/tasks/service.py:60-103`, `msvcrt.locking`).
  It guards file-task execution and task recovery, nothing else.
- There is **no indexing lock**. Every interactive window starts its own lane (`coordinator.py:393-398`).
  Two windows run two scanners, two workers and two reconcilers on one database and one LanceDB folder.
  Claims are atomic in SQLite; LanceDB writes from two processes rely on LanceDB's optimistic commits;
  `retire` and `delete` race the other process's appends. Untested.
- **In-process coordination** is `lane.exclusive()` (`lane.py:141-153`). It serialises folder, workspace,
  exclusion and task changes with the **same process's** lane only. Window B's task execution does not pause
  window A's lane (`coordinator.py:1408-1420` uses B's own `_exclusive`).
- **Child processes:** extraction children use multiprocessing `spawn` on Windows. Python file handles are
  non-inheritable by default (PEP 446), so the children should not inherit `tasks.lock`; a future indexing
  lock would rely on the same property. Not tested in S0.

### 3.6 Reader-handle refresh and independent-process visibility

- `LanceDBVectorStore` caches the connection (`_get_db`, `lancedb_store.py:88-92`; `read_consistency_interval`
  not passed, default `None`). It **opens the table on every call** (`_get_table`, `lancedb_store.py:110-126`),
  and each search obtains a fresh store via `active_store` (`index_registry.py:112-116`).
- **Measured:** the independent reader process (one long-lived `SessionCoordinator(background=False)`, as a
  second window) found newly published content. Its lag behind SQLite publication is in S0_P0_RESULTS.md
  §2. A permanently stale handle was not observed.
- The mechanism behind that refresh (re-open per call) is an implementation property, not a configured
  consistency policy. S1 should pin it with a two-process test rather than rely on it implicitly.

### 3.7 Tombstones, cleanup, rebuild and migration

- **Tombstone:** `documents.deleted_at` means "confirmed deleted, vectors not yet removed"
  (`migrations.py:136`). Every reader filters `deleted_at IS NULL` (24 sites in `src/`).
- **Destructive consumers of `deleted_at`:**
  - `_finish_tombstones` deletes vectors and then the row for **every** row with `deleted_at` set
    (`reconciliation.py:101-113`);
  - `_sync_vector_store` after a scan (`indexing.py:575-589`);
  - folder and workspace removal (`folders.py:192-207`, `workspaces.py:399-440`);
  - `purge_removed_folders`.

  Overloading `deleted_at` for reversible absence would therefore let the reconciler destroy held vectors.
  This confirms review §2.3.
- **Missing versus unreadable store:**
  - an unreadable store raises `VectorStoreUnavailable`, and reconcile changes nothing (`reconciliation.py:63-68`);
  - a **missing** table (index folder deleted) makes `version_summary` return `{}`, and `_requeue_missing`
    then resets every completed document to `pending` (`reconciliation.py:194-221`). A deleted index becomes a
    silent full re-index rather than a reported degraded state (review §5.5 asks for a typed state).
- **Rebuild:**
  - separate index folder; work list in `rebuild_items`, refreshed from `documents WHERE deleted_at IS NULL`
    (`index_rebuild.py:116-147`);
  - the per-file signature includes `content_hash` (`index_rebuild.py:80-83`);
  - normal processing pauses while a build is in progress (`scheduler.py:200-206`);
  - the switch happens in one SQLite transaction.

  Null or deferred hashes (S5) and hidden rows (S4) both change the rebuild's inputs.
- **Migrations:** ordered migrations 1–10 keyed on `PRAGMA user_version`. Each migration and its version bump
  commit together (`migrations.py:446-474`). Several state columns are enumerated by CHECK constraints:
  `scan_sessions.status` (`migrations.py:52-59`), `processing_status` (`:78-87`), `content_state`
  (`:133-134`). **A new value in any of these needs a table rebuild, not an `ALTER`.**
- **Downgrade enforcement (measured):** a database whose `user_version` is newer than the binary supports is
  refused, and left unchanged, by every product entry point:
  - `init_db`, status, the active store, reconcile, scan and session start;
  - `syami search`, `syami models` and `syami.cmd models`.

  `compat_check.py`, see S0_P0_RESULTS.md §6. The refusal exists since `232785a` and is present in the
  published `07da54b`. Only a bare `get_connection` (not an entry point) bypasses it. **Any semantic schema
  change must therefore bump `user_version`. A change in meaning without a bump would not be blocked.**

### 3.8 Workspace membership, path filtering and scope folding

- **Membership** is computed at query time from path prefixes (`workspace_predicate`, `workspaces.py:136-160`).
  The prefix always ends with a separator (`_prefix`, `workspaces.py:78-79`), so `Documents` does not match
  `DocumentsOld`. Paths are compared after `normcase`.
- **Scopes** are the minimal cover of all roots (`sync_scan_scopes`, `workspaces.py:347-413`):
  - a nested root adds nothing;
  - a containing root absorbs inner scopes: rows re-pointed, `last_seen_scan_id = NULL`, the inner scope row
    deleted (`:384-389`);
  - a root inside an existing scope, once its parent root has left the cover, takes its rows over
    (`_move_rows_under`, `:416-419`).
- **Consequence of absorbing a scope:** the absorbing scope already has rows, so its first scan is treated as
  a later scan (`first_scan` is false, `indexing.py:636-638`). Every new file in it is buffered until the walk
  completes. Not reproduced in S0; it follows from the code.
- **Exclusions:**
  - a scan skips a path only if every covering workspace excludes it (`exclusion/policy.py:11-13`, 280-310);
  - workspace-only exclusions apply at query time;
  - global exclusions re-evaluate at each scan checkpoint (`indexing.py:673`);
  - a newly excluded file stays visible until the next *completed* scan removes it (`_reconcile_scope`,
    `indexing.py:496-497`).

  Review §2.8 asks for immediate visibility.
- **No volume or policy generation** is recorded on a scope or scan, so nothing invalidates an old scan's
  meaning after a fold or a rule change.

### 3.9 Interrupted scans, errors and processing states

- **`scan_sessions`:** `status ∈ {running, completed, failed}` (CHECK); `outcome ∈ {completed, unreadable,
  stopped, failed}` (`migrations.py:275-290`).
  - a lane stop writes `failed/stopped`;
  - an exception writes `failed/failed`;
  - a **killed process leaves `running` forever** (the real database has scan #2 in that state).
- **Scan errors** live only in memory (`_ScanErrors`, `indexing.py:158-176`). They protect deletion decisions
  within one completed walk and are lost at the end of the process.
- **Processing states:**
  - `processing_status ∈ {pending, processing, completed, failed, unsupported}`;
  - `content_state ∈ {content_indexed, metadata_only, unsupported, stale_content}`;
  - with `content_state_reason`, `processing_error`, `attempt_count`, `next_attempt_at` and the
    unavailable-source retry (`lifecycle.py`).
- **Unavailable sources** (`FileNotFoundError`, `PermissionError`, cloud-only) and a missing model are retried
  hourly **without** using an attempt (`lifecycle.py:28-41`).
- **Measured:** a denied-listing parent still lets `os.stat` of a **non-existent** child return
  `FileNotFoundError` (identity matrix, "unreadable"). Absence proven by `stat` alone is therefore unsafe
  under an unreadable parent. Today's code is protected only because the in-memory error set is consulted
  first (`indexing.py:484-487`).

### 3.10 Existing fields versus the review's contracts

See §4.

## 4. Mapping existing fields to the review's required contracts (§4.1 of the review)

| Review concept | Existing field / mechanism | Equivalent? | Gap |
|---|---|---|---|
| Stable document id | `documents.id` | yes | — |
| Normalised path + parent key | `path` (normcase, UNIQUE); `path_key` is the **whole** path's search key (`domain/search.py:43-48`) | partly | **no parent-directory key** (`dir_key`) |
| Volume-qualified source identity | `file_id = vol64:ino128` (TEXT, lossless) | yes for NTFS | not a change signal (§3.1); `None` for cloud-only and zero ids |
| Presence / availability | `deleted_at` only (confirmed deleted); unavailable sources are a processing reason | **no** | no `absent_pending` or `unavailable` presence state; `deleted_at` is destructive (§3.7) |
| Observed metadata | `size`, `modified_at`, `created_at`, `file_id`, `last_seen_scan_id` | yes | no observation timestamp per row beyond the scan id |
| Source/desired revision (monotonic) | `content_hash` (the scan's digest) acts as the desired-content token | **partly** | a digest cannot say "dirty, not yet hashed" (S5); no monotonic counter, so A→B→A changes are indistinguishable; publication is not compare-and-set |
| Published representation | `indexed_chunk_version`, `indexed_filename_version` (`row_version`), `indexed_content_hash`, `indexed_pipeline`, `content_state(_reason)` | yes | — |
| Visual validity | `image_vectors.size/modified_at` must equal the row's (`images.py:1-60`) | metadata-only | same-size/same-mtime image edits are not detected (as for text) |
| Processing claim | `processing_status`, `processing_started_at` (lease), `attempt_count`, `next_attempt_at`, `attempted_pipeline` | partly | **no attempt id**; no expected revision recorded with the claim |
| Scope configuration | `scan_scopes(path, enabled)`; roots in `workspace_roots`; exclusions | partly | no policy/topology generation; no volume binding |
| Sweep (logical scan) | `scan_sessions` (one row per execution) | **no** | session and sweep are the same row; a killed process leaves `running` |
| Directory work | none | **no** | no durable frontier, no per-directory attempt or enumeration evidence |
| Error/coverage evidence | in-memory `_ScanErrors` | **no** | lost when the process ends |
| Absence hold | none | **no** | — |
| Maintenance progress | none (reconcile is all-at-once) | **no** | no cursor; `version_summary` loads the whole store |
| Single owner | none (`tasks.lock` covers tasks only) | **no** | §3.5 |
| Schema compatibility gate | `user_version` refusal in `migrate()` | **yes** (measured) | must be bumped for every semantic change |

**Equivalences S1 can document instead of adding fields:**
- the existing row id (identity);
- `row_version` plus the live-version columns (the published revision);
- `indexed_pipeline` with `attempted_pipeline` (pipeline signature);
- the `user_version` refusal (compatibility gate);
- `file_id` (volume-qualified identity: no new encoding needed).

**Genuinely missing:**
- an owner lock;
- an attempt identity and a compare-and-set publication guard;
- a dirty-before-hash representation;
- a reversible presence state;
- a parent key;
- durable directory and error evidence;
- sweep/session separation;
- bounded maintenance.

## 5. Destructive-path inventory (for S4 and S6)

Every path that can destroy derived data or catalogue rows, and what it trusts:

| Path | Trusts | Risk if absence holds are introduced |
|---|---|---|
| `_reconcile_scope` delete/tombstone (`indexing.py:481-542`) | completed walk + in-memory errors + `stat` | must not finalise held rows from one scope's completion |
| `_sync_vector_store` (`indexing.py:575-589`) | tombstones it just created | — |
| `_finish_tombstones` (`reconciliation.py:101-113`) | every `deleted_at` row | would destroy held vectors if `deleted_at` were reused |
| `_remove_orphans` / `_retire_leftovers` (`reconciliation.py:166-191`) | whole-store summary vs SQLite | a held row must keep its live version referenced |
| `_requeue_missing` (`reconciliation.py:194-221`) | summary of a possibly missing store | a missing store resets everything |
| Folder / workspace removal (`folders.py:186-215`, `workspaces.py:394-440`) | explicit user action | must also cover held rows of the removed area |
| Rebuild `gone` deletion (`index_rebuild.py:140-147, 277`) | `deleted_at IS NULL` set | held rows must remain in the work list or be explicitly excluded |
| `purge_removed_folders` (`folders.py:218-230`) | no rows left | — |

## 6. Corrections to the previous P0–P11 plan

Confirmed by code or measurement. The review's own corrections are not repeated unless S0 adds evidence.

1. **"Identity is unique, so match it" (P4).** NTFS identity is lossless and sequence-qualified, but the code
   does not treat an identity change at a path as a change (§3.1). An atomic save via `os.replace`,
   `ReplaceFileW`, or delete-then-rename **changes** the identity at the same path (identity matrix). A
   same-path identity change must be a meaningful change, not "unchanged".
2. **"Confirm absence with `os.stat`" (P4, P5).** Under a denied parent, `stat` of a missing child returns
   `FileNotFoundError` (measured). Absence needs a successful parent listing plus durable error evidence,
   not `stat` alone.
3. **"P1: lock the lane".** The writer inventory (§3.4) adds two non-lane writers: FTS creation on read, and
   complete-list rescans in a user turn. Both need owner coordination.
4. **"P2: close `running` scans as interrupted".** `scan_sessions.status` is CHECK-constrained to three values
   (§3.7). The session/sweep split needs a table change, and a killed process must not be confused with a
   resumable sweep (review §2.6).
5. **"P9 changes `content_hash` only".** The rebuild signature uses `content_hash` (`index_rebuild.py:80-83`),
   visual validity uses size and mtime only, and `_requeue_missing` resets on a missing store. All three must
   be handled with deferred hashing.
6. **"Process within the scan's checkpoint" (P3).** The scan's connection has no open transaction at a
   checkpoint (it commits first, `indexing.py:665`). But the *complete-list* rescan runs `index_directory`
   without a checkpoint in a user turn, so the bridge cannot assume every scan passes through the lane
   (§3.4).
7. **"Discovery throughput ≈ hashing".** The measured split (S0_P0_RESULTS.md §3) apportions discovery time
   between enumeration, hashing and SQLite; the earlier plan's figures were estimates.
8. **"A user waits at most one document".** Measured pause latency depends on the stage. See S0_P0_RESULTS.md
   §2 for tails during scanning, extraction and embedding.

## 7. Migration and compatibility risk assessment (deliverable 7)

| Risk | Evidence | Assessment / required handling |
|---|---|---|
| Older binary opens a migrated catalogue | refusal measured on all entry points, present in `07da54b` | **Low, if every stage that changes meaning bumps `user_version`.** An older binary refuses and writes nothing. The rollback is restoring a backup plus the matching binary, never running old code on new data. |
| New state values blocked by CHECK | `migrations.py:52-59, 78-87, 133-134` | Table-rebuild migrations (create, copy, swap, re-index) inside the migration transaction. Prefer new **orthogonal** columns (presence, dirty) over widening existing enums where the review's axes allow it. |
| Backfilling `dir_key` on large catalogues | 1M-row catalogue build and query costs measured (S0_P0_RESULTS.md §4) | Restartable batches. Absence logic must stay disabled until the backfill completes. |
| Legacy scans without evidence | `running` rows from killed processes; no directory or error tables | Abandon them; never synthesise directory completion from file counts. |
| Existing `content_hash` values | written by scans from bytes at that time | Keep them as recorded digests of a past observation, not as freshly verified bytes. |
| Live migration backup | WAL database; LanceDB folder | Use the SQLite backup API or `VACUUM INTO` under the owner lock, plus a copy of the quiesced LanceDB folder. A raw file copy of a live database is insufficient. |
| Task journal vs index rollback | tasks and documents share `syami.db` | Index rollback must not restore an older `tasks`/`task_operations` state over executed tasks. Back up and restore the index tables separately, or rebuild derived state instead of restoring. |
| SQLite runtime 3.49.1 | inside the 3.7.0–3.51.2 "likely present" range; no 3.49.x backport (sqlite.org/wal.html §11) | Rare race, but Syami uses several WAL connections, and S1's single owner reduces only the writer count, not reader checkpoints. Options for an owner decision: a Python build bundling SQLite ≥ 3.51.3 (or 3.50.7), or a `pysqlite3`-style wheel (a new dependency needs approval). Until then, keep transactions short and avoid concurrent manual checkpoints. |

## 8. Documentation statements contradicted by the code (not edited in S0)

| Document | Statement | Finding |
|---|---|---|
| SETUP.md:47 | "a whole user folder with about 10,000 files took about 90 s … the next start continues" | that scan never completed; a later stopped scan discards new files (§2) |
| TECHNICAL_OVERVIEW.md:54 | "Moves are detected, not re-indexed" | cross-scope moves are re-indexed; renames are re-hashed (§3.1, identity matrix Part B) |
| TECHNICAL_OVERVIEW.md:56 | "`/quit` stops at a safe point and the next cycle continues" | true for first-scan batches only (§2) |
| TECHNICAL_OVERVIEW.md:71 | "A stale vector can therefore never produce a wrong result" | relative to SQLite only; an unobserved change keeps old content admitted (freshness results) |
| ARCHITECTURE.md (scanning row) | "Walk, identity, moves, confirmed deletion, checkpoints" | moves within one scope only; identity changes at a path ignored |

These need an owner decision. The S0 rule is not to change existing architecture documents silently.
