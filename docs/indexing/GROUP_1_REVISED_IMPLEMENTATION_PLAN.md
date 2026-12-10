# Group 1 — revised implementation plan

Date: 2026-12-08. **Not implemented.** This plan supersedes
[GROUP_1_IMPLEMENTATION_PLAN.md](GROUP_1_IMPLEMENTATION_PLAN.md) and rests on the verified findings in
[SYAMI_GROUP_1_REPOSITORY_AUDIT.md](SYAMI_GROUP_1_REPOSITORY_AUDIT.md) (cited as "Audit §n"). Line numbers
refer to the working tree of 2026-12-08.

Each group below is sized to be implemented, reviewed and accepted on its own, with no architectural redesign
between groups. **Nothing starts without the owner's approval** (§2).

## 1. Scope

**Group 1 delivers four things:**
1. one indexing owner per data folder, covering every LanceDB mutation and schema migration;
2. readers that never write;
3. attempt-guarded publication, with fast recovery of interrupted claims;
4. destination-aware, journalled, batched publication, with recovery proven by real process termination.

**It keeps unchanged:**
- the four layers;
- SQLite authority and LanceDB as derived data;
- admission by live version;
- the shared per-user index and workspace semantics;
- extraction, chunking and the embedding model;
- every file-operation safety guarantee and the task journal;
- Group 0's free-space guard;
- the 1-hour retention floor.

**Out of Group 1 (listed in §14–§16 with what would bring each back):**
- maintenance redesign;
- `delete_unverified`;
- shorter retention;
- float16 and other representation changes;
- metadata-first discovery;
- lifting extraction limits;
- the paged reconciler;
- new dependencies.

## 2. Decisions needed before implementation (owner)

| # | Decision | Recommendation |
|---|---|---|
| D1 | Approve this plan and its order | Approve G1.0–G1.4 first; review again before G1.5 |
| D2 | Observer semantics: in a second window, folder and workspace changes are recorded in SQLite at once (searches hide removed files immediately), and the vectors are removed by the owner's next cycle | Accept; it changes only when the vectors physically disappear (Audit §4.A rows 12–13) |
| D3 | SQLite runtime 3.49.1 is in the WAL-reset range (Audit §4.F) | Choose a Python build bundling SQLite ≥ 3.50.7 / 3.51.3 after verifying it (U6), or accept the residual risk explicitly. No new package without approval |
| D4 | Migration 11 (adds a column and two tables; older Syami then refuses the database: `migrations.py:454-458`) | Accept, with the automatic pre-migration backup in G1.3 |
| D5 | Extraction limits vs the "no arbitrary file-size limit" requirement (Audit §6) | Keep them in Group 1 (they are safety limits and visible); schedule §11 item X1 as a separate decision |
| D6 | Representative benchmark corpus (§12.2) | A public-domain text corpus fetched once with approval, or the owner's real folder read-only with only aggregate numbers kept in `eval/local/` |

## 3. Sequence and dependencies

```
G1.0 test/measurement prerequisites ─┬─► G1.1 owner lock + migration ownership ──► G1.2 read-only readers
                                     │                    │
                                     │                    ├─► G1.3 schema 11 + guarded publication ──► G1.4 startup claim recovery
                                     │                    │                                                   │
                                     │                    │                              G1.5 journal + batched publisher (flag off)
                                     │                    │                                                   │
                                     └────────────────────┴──────────────────────────► G1.6 journal recovery + kill matrix → flag on
G1.7 SQLite runtime visibility (any time; runtime change only with D3)
```

| Group | Depends on | Migration | Flag | Parallel with |
|---|---|---|---|---|
| G1.0 | — | none | — | G1.7 |
| G1.1 | G1.0 (two-process harness) | none | none (safety); observer mode is the fallback | G1.7 |
| G1.2 | G1.1 | none (`meta` key) | none | G1.3 |
| G1.3 | G1.1 | **11** | none (guards are strictly safer) | G1.2 |
| G1.4 | G1.1, G1.3 | uses 11 | none | — |
| G1.5 | G1.3, G1.4 | uses 11 | **`indexing.publisher = single \| batched`, default `single`** | — |
| G1.6 | G1.5, G1.0 barriers | uses 11 | flips the default to `batched` only after its acceptance | — |
| G1.7 | — | none | — | any |

**Not safe to split:**
- **G1.5 must not ship enabled before G1.6 passes.** Batching without journal replay leaves leftovers until a
  completed reconcile.
- **G1.3's guards must land before G1.5.** A batch without CAS widens the stale window to a whole batch.

## 4. G1.0 — Prerequisites (test and measurement infrastructure)

**Purpose:** the evidence tools the later groups' acceptance needs. **No behaviour change.**

1. **Barrier hook** (new `infrastructure/runtime/test_barrier.py`):
   - `barrier(name)` is a no-op unless `SYAMI_TEST_BARRIER_DIR` is set.
   - When set, it writes `<name>.reached`, then waits for `<name>.release` or for the process to be killed.
   - Names are fixed constants. It reads no other input, and production paths pay one environment lookup at
     import time.
2. **Real-process harness** (`tests/process_harness.py`): it starts Syami's lane in a child process against a
   scratch `SYAMI_HOME` and a disposable fixture, waits for a barrier, and kills the process tree with
   `TerminateProcess` (`taskkill /T /F`). It then restarts through the normal start path and never edits
   databases or expires leases by hand.
3. **Two-process harness:** two children on the same data folder, for G1.1.
4. **Storage benchmark update** (`eval/indexing/storage_amplification.py`, `group0_validation.py`):
   - implement the measurement specification (Audit §3.4): categories including SQLite, WAL and SHM;
     allocated and logical bytes; MiB and MB labelled;
   - realistic 64-character hashes and locators;
   - commits per document;
   - flush-size distribution (once G1.5 exists).
   - Keep the S0 variants reproducible.
5. **Baseline re-run** on the S0 workload and the Group 0 lifecycle fixture with the new accounting, so later
   groups compare like with like. Budget: ≤ 5 GB scratch under `disk_guard`.

**Tests:** the harness itself (a barrier reached, a kill, a restart) on a toy fixture.

**Acceptance:**
- One kill at a named barrier is reproducible 5 times out of 5.
- A baseline report exists with every category from Audit §3.4.

## 5. G1.1 — Single indexing owner, including migrations

**Files:**
- new `infrastructure/runtime/owner_lock.py`, generalising `_SessionLock` from `tasks/service.py:51-89`;
- `session/coordinator.py` (`start` `:378-402`, `shutdown` `:404-414`, `_make_cycle` `:2159-2180`,
  `_after_cycle`, `_rescan_scope` `:816-833`, `_encode_images` `:848-862`, folder and workspace handlers
  `:1803-1930, 2119`);
- `session/lane.py` (an observer state);
- `index_registry.py` (`ensure_registry`, `active_store`, `discard_previous`);
- `index_rebuild.py` (`abandon_build`);
- `db.py` (split `init_db` into `open_schema(owner: bool)`);
- `folders.py`, `workspaces.py` (an SQLite-only path for observers);
- `status.py` and `render.py` (an owner line);
- `cli.py` (one-shot commands).

**Behaviour:**
- **Lock:** `index.lock` sits next to `syami.db`. `msvcrt.locking(LK_NBLCK)` on byte 0, on a handle the
  process keeps open. Released on exit. It is acquired **before any migration**.
- **Order:**
  1. acquire `index.lock`;
  2. `open_schema(owner=True)`: migrate, set WAL;
  3. task recovery under `tasks.lock` (unchanged);
  4. G1.4 recovery;
  5. start the lane.

  **Lock order:** `index.lock` before `tasks.lock`, never the reverse.
- **Retry:** if the lock is held, retry for up to 10 s (the release delay after a kill is unknown: Audit U1),
  then become an **observer**.
- **Observer:**
  - **Allowed:** search, `/status`, file tasks (still under `tasks.lock`), and reading image vectors.
  - **Not run:** the lane cycle, image encoding, FTS creation, rebuild, upkeep and reconciliation.
  - It retries the lock every 30 s and becomes the owner when the lock frees.
  - `/status` says: "Indexing runs in another Syami window."
- **Schema in observers and one-shot commands:**
  - `open_schema(owner=False)` never migrates.
  - **Older schema:** the process tries the lock once, without waiting. If it gets it, it migrates and then
    releases it (one-shot) or stays the owner (a window). If it doesn't, it refuses to write and explains that
    another Syami window, of an older version, holds the database.
  - **Newer schema:** the existing refusal applies.
  - `active_store` stops calling `init_db` on every call. The schema is checked once per process (Audit §1.6).
- **User-turn writers in an observer:**
  - Folder removal and workspace edits do the SQLite part (tombstones, scope changes) inside one transaction
    and leave LanceDB deletes to the owner. The reconciler already finishes tombstones:
    `reconciliation.py:101-112`.
  - The complete-list rescan triggers the owner through `meta.rescan_requested`. It waits up to the existing
    turn budget, then reports "the list may be out of date (indexing runs in another window)". It never scans
    as an observer.
- **Owner-only operations:** `discard_previous` and `abandon_build`. `discard_previous` is reordered: state
  `discarded` first, then `rmtree`. Recovery (G1.4) finishes a partly deleted folder whose state is
  `discarded` or `abandoned`.
- **Registry insert:** stays `INSERT OR IGNORE` from any process. Its `_layout_is_current` uses read-only
  opening (G1.2).

**Tests (real processes):**
- **T1.1-a:** two windows, exactly one owner, 50 trials.
- **T1.1-b:** owner killed; the observer becomes the owner within 10 s plus one retry interval; the measured
  delay is recorded.
- **T1.1-c:** observer folder removal leaves tombstones and makes no LanceDB commit (the table version is
  unchanged); the owner finishes it.
- **T1.1-d:**
  - the extraction child (spawned, `isolation.py:110`) and llama-server, alive after the parent's kill, do
    not hold `index.lock`;
  - check whether the child outlives the parent (Audit U2), and record it.
- **T1.1-e:** `syami search` never takes the lock when the schema is current and makes no LanceDB or schema
  write (`user_version`, table versions and file list unchanged).
- **T1.1-f:** an older-schema database plus a running owner of the older version: the newer one-shot command
  refuses and changes nothing.
- **T1.1-g:** lock ordering; no deadlock in 200 randomised task-and-index interleavings.

**Acceptance:**
- In a 10-minute two-window indexing run, every LanceDB commit (logged with the process id behind a debug
  flag) comes from one process.
- No schema change comes from an observer.
- The observer's searches return 0 errors.
- The existing M4 task recovery tests pass unchanged.

**Rollback:** remove the lock acquisition; behaviour returns to today's. No data change.

## 6. G1.2 — Readers never write

**Files:** `lancedb_store.py` (`__init__` gains `read_only: bool`; `_get_db`, `_get_table`, `_verify`,
`_create_table`, `_get_table_for_search`), `index_registry.py` (`_layout_is_current`, `open_store`,
`active_store` for readers), `search/execution.py:551-561`, `status.py`.

**Behaviour:**
- A read-only store:
  - never calls `mkdir`, `_create_table` or `_create_fts`;
  - on a missing FTS index raises `FullTextMissing(ChannelUnavailable)`, so the lexical channels report
    degraded through the existing degradation path, while vector and filename channels still serve;
  - records `meta.fts_repair_requested`.
- The owner repairs at the maintain stage and at startup (G1.4), under the space guard.
- Phrase search keeps its flat scan of unindexed rows (`lancedb_store.py:519-527`).

**Tests:**
- **T1.2-a:** with FTS dropped (on a scratch store), search marks the lexical channel degraded, vector results
  arrive, and **table versions are unchanged**.
- **T1.2-b:** the owner's next start creates it.
- **T1.2-c:** a reader process searching in a loop while the owner runs `maintain`: 0 errors (S0 E-2).
- **T1.2-d:** `_layout_is_current` on a missing-FTS store makes no commit.

**Acceptance:**
- No LanceDB commit from a non-owner in the two-window run.
- S6 acceptance and E16 dev baselines unchanged.

## 7. G1.3 — Schema 11 and attempt-guarded publication

### 7.1 Migration 11 (one `user_version` bump)

- `ALTER TABLE documents ADD COLUMN claim_seq INTEGER NOT NULL DEFAULT 0`. It is under no CHECK, so no table
  rebuild.
- `publication_batches`:
  - `id INTEGER PRIMARY KEY`, `index_id INTEGER NOT NULL REFERENCES vector_indexes(id)`;
  - `mode TEXT NOT NULL CHECK (mode IN ('active','building'))`;
  - `batch_version INTEGER NOT NULL`;
  - `state TEXT NOT NULL CHECK (state IN ('open','committed'))`;
  - `created_at REAL NOT NULL`.
- `publication_items`:
  - `batch_id INTEGER REFERENCES publication_batches(id) ON DELETE CASCADE`, `document_id INTEGER NOT NULL`;
  - `claim_seq INTEGER NOT NULL`, `expected_hash TEXT`, `pipeline TEXT`;
  - `wrote_chunks INTEGER NOT NULL`, `wrote_filename INTEGER NOT NULL`, `chunk_rows INTEGER NOT NULL`;
  - `outcome TEXT CHECK (outcome IS NULL OR outcome IN ('admitted','rejected'))`;
  - `PRIMARY KEY (batch_id, document_id)`.
- Both tables are created now and unused until G1.5, so that one bump serves Group 1.
- **Pre-migration backup (D4):** the owner copies `syami.db` with the SQLite online backup API to
  `syami.db.pre11.bak` in the data folder.
  - It needs the space guard to allow at least the database size.
  - If space is refused, the migration waits.
  - It is kept until the owner removes it. `/status` lists it under storage.

### 7.2 Guards

**Claim** (`worker.py:73-117`):
- Sets `claim_seq = claim_seq + 1` and returns `id, claim_seq, content_hash, attempted pipeline, active
  index_id`.
- The worker carries a `Claim` value through processing. The expected hash comes from the claim, not from a
  later read (`processing.py:245`).

**Stat fingerprint:**
- `prepare` records `(size, st_mtime_ns, file_id)` before extraction (through the existing filesystem
  adapter). It requires equality after embedding, together with the existing re-hash (`processing.py:229-231`).
- On a mismatch it raises `FileChangedDuringProcessing` (existing): no attempt is used, and the document goes
  back to pending.

**Publish** (the single path, `processing.py:288-314`):

```sql
UPDATE documents SET … WHERE id = :id AND claim_seq = :claim AND processing_status = 'processing'
  AND content_hash IS :expected AND deleted_at IS NULL
  AND EXISTS (SELECT 1 FROM vector_indexes WHERE id = :index AND state = 'active')
```

- rowcount 0 means a **rejected attempt**:
  - its rows are retired by exact version (`document_id = :id AND row_version = :v`), never by
    `row_version <> keep`;
  - nothing else is changed;
  - no attempt is used.
- Retire after a successful publish keeps today's form (`row_version <> live`). It is safe because only the
  owner writes.

**Other writers given the same guard:**
- **Keep-previous path** (`:272-282`): the same guard.
- **`_record_failure`** (`:339-390`) and **`release_claimed`** (`worker.py:41-55`): `AND claim_seq = :claim
  AND processing_status = 'processing'`. A stale failure never overwrites a newer state.
- **Reconciler** (`reconciliation.py`):
  - `_repair_projections` updates with `AND indexed_filename_version IS :observed AND deleted_at IS NULL`;
  - `_requeue_missing` with `AND indexed_chunk_version IS :observed_c AND indexed_filename_version IS
    :observed_f AND processing_status = 'completed'`;
  - `_retire_leftovers` deletes only the observed extra versions (`row_version IN (…)`), not
    `<> live`.
- **Rebuild switch** (`index_rebuild.py:357-385`): each `UPDATE documents` adds
  `AND content_hash IS :built_hash AND filename IS :f AND extension IS :e AND size = :s AND created_at = :c
  AND modified_at = :m` (the `_signature` fields). If any done item fails, `ROLLBACK` and raise `SwitchRefused`.
  The next step rebuilds the changed files (fixes Audit §1.4).
- **Lease:** 30 minutes stays, as the last resort for a live but hung process. G1.4 removes the need for it
  after a kill.

**Why no `source_rev` column:**
- Every content-invalidating scan transition already resets `processing_status`, and every claim increments
  `claim_seq` (Audit §4.B). Together they reject every stale case.
- **Add `source_rev` when metadata-first discovery lands** (§11 item X4).

### 7.3 Tests

- **T1.3-a:** a scan commits a new hash between the re-hash and the publish (barrier `after_rehash`). The
  document ends `pending` with the new hash, the old attempt's rows are gone, and it is processed next batch.
  **No stranded `completed`** (the bug in Audit §1.5).
- **T1.3-b:** lease-expired double claim (two claims forced in-process). Only the higher `claim_seq` becomes
  live, and the older one's retire deletes nothing live.
- **T1.3-c:** the file is excluded or its folder removed mid-attempt. No publication; the tombstone path
  proceeds.
- **T1.3-d:** a stale failure does not overwrite a newer success or a pending state.
- **T1.3-e:** `_requeue_missing` and `_repair_projections` never touch a document published after the summary.
- **T1.3-f:** fingerprint: content restored to the same bytes but with a new mtime during extraction (ABA) is
  rejected.
- **T1.3-g:** a rebuild switch racing a scan, in one process with a barrier between validation and switch.
  The switch is refused; the next cycle rebuilds the file and switches.
- **T1.3-h:** migration 11:
  - forward on a copy of a 100k-row catalogue fixture (S0 `scale_catalogue`): time ≤ 10 s, backup created;
  - the previous release refuses the migrated database (existing behaviour, re-verified);
  - a migration interrupted by a kill resumes.

**Acceptance:**
- Every `UPDATE` that writes `processing_status`, `indexed_*` or `content_state` in `src/` (grep audit listed
  in the review) is attempt-guarded or explicitly justified.
- T1.3 a–h pass.
- Existing admission, E8, reconciliation and index-version tests pass unchanged.
- On the Group 0 lifecycle fixture with churn (edits during processing), **0 stranded documents**:
  `processing_status = 'completed' AND content_hash IS NOT indexed_content_hash AND content_state =
  'content_indexed'` returns none.

**Rollback:**
- Code can be reverted: the new column is ignored, and the tables are empty.
- The database stays at 11. Older binaries refuse it, so restore `syami.db.pre11.bak` (documented procedure).

## 8. G1.4 — Startup recovery of claims, sessions and folders

**Files:** new `application/recovery.py`; `coordinator.start` (after the lock and migration, after task
recovery, before the lane); `indexing.py` (a scan-session close helper); `index_registry.py` /
`index_rebuild.py` (finishing folder deletion).

**Steps (owner only, each idempotent and logged with counts):**
1. **Orphaned claims:** `UPDATE documents SET processing_status = 'pending', processing_started_at = NULL,
   claim_seq = claim_seq + 1 WHERE processing_status = 'processing'`. Only the owner claims, and it has just
   started, so every such row is orphaned.
2. **Interrupted scans:** `running` scan sessions get `status = 'failed', outcome = 'stopped'`. The
   `scan_sessions.status` CHECK forbids new values (`migrations.py:53-59`); `outcome` is free text.
3. **Interrupted folder deletions:** finish the `rmtree` of index folders whose registry state is `abandoned`
   or `discarded`, after the existing path checks (`index_registry.py:127-129`).
4. **FTS repair request:** if `meta.fts_repair_requested` is set, or an active table lacks FTS, create it under
   the guard. If space is refused, it stays requested and is reported.
5. Start the lane. The reconciler stays the safety net for leftovers.

**Tests:**
- **T1.4-a (real kill)** at barriers `after_claim`, `during_extraction` and `after_append_before_commit`,
  followed by a normal restart:
  - no row left `processing`;
  - the pending documents are claimed in the first cycle **without waiting for the lease**;
  - consistency empty after the cycle.
- **T1.4-b:** a kill during recovery, then a restart: it converges.
- **T1.4-c:** task recovery runs first; M4 recovery tests unchanged.

**Acceptance:**
- After any kill in T1.4-a, time from restart to the first claim ≤ 5 s plus model load, on a 10k-document
  catalogue (measured).
- The Group 0 kill experiment repeated with **no manual lease expiry** completes 600/600.

## 9. G1.5 — Destination-aware journal and batched publisher (flag, default off)

**Files:**
- new `application/documents/publisher.py`;
- `processing.py` (`process_document` split into `prepare_claim` (unchanged `prepare`) and the publisher's
  admission);
- `worker.py` (feeds the publisher; the publisher outlives `run_once`);
- `scheduler.py` (`_process`: flush on yield or stop);
- `session/lane.py` (`will_yield()`: true when an interactive turn, pause, `exclusive` or stop is pending);
- `lancedb_store.py`:
  - `append_rows(table, rows_arrow)`: one commit;
  - `retire_versions(document_ids, keep: dict | None)`;
  - `delete_versions(document_ids, version)`;
- `index_rebuild.py` (`build_step` uses the publisher with `mode='building'`);
- `upkeep.py` (unchanged cadence, see below).

**Flush policy:**
- **Bounds** (provisional; tuned on measured distributions):
  - **B** = 64 documents;
  - **R** = 2,000 rows;
  - **S** = 16 MiB of Arrow;
  - **T** = 2 s since the oldest buffered document.
- **When it flushes:**
  - when adding would exceed B, R or S (the buffer is flushed first, then the document is added);
  - when the oldest entry is older than T. That is checked after each document is prepared, which makes T
    **cooperative**: a 60 s extraction delays the flush of earlier documents by up to that long. This is
    stated in status, and the prepared-to-visible latency is measured;
  - when `lane.will_yield()` is true at a checkpoint, at cycle end, and at stop;
  - **first result:** while the active workspace has no `content_indexed` document, after each document.
- **A single document over R:** flushed alone. It is bounded by the existing extraction limit (≈ 2,500 chunks,
  ≈ 7–8 MB; Audit §4.C). Staging is not needed unless X1 lifts that limit.
- **Worker claim size:** the worker claims `min(B − buffered, 10)` at a time, so a claim never sits in the
  buffer longer than one batch.
- **Memory:** buffer ≤ S plus one document's rows.

**Flush order** (one batch):
1. **Space:** `guard.check("publish", max(64 MiB, 4 × arrow_bytes))`. If refused: release the claims
   (`claim_seq`-guarded), write nothing.
2. **Journal:** insert the `publication_batches` row (`state = 'open'`, `index_id`, `mode`,
   `batch_version = time_ns()`) and its `publication_items`; commit. `barrier("journal_committed")`.
3. **Append:**
   - `chunks` once (`barrier("chunks_appended")`);
   - `documents` once (`barrier("filenames_appended")`).

   Rows carry `row_version = batch_version`, which is unique per (document, version): a document appears once
   per batch.
4. **Admit:** one SQLite transaction.
   - `mode = 'active'`: per item, the §7.2 guarded `UPDATE documents`.
   - `mode = 'building'`: the guarded `UPDATE rebuild_items`, matching `status <> 'done'` or a stale
     signature.
   - Record each item's `outcome`; set `state = 'committed'`; commit. `barrier("admitted")`.
5. **Retire:**
   - one delete per table for admitted items' older versions
     (`document_id IN (…) AND row_version <> :batch_version`);
   - one delete per table for rejected items (`document_id IN (…) AND row_version = :batch_version`).
   - `barrier("retired")`.
6. **Close:** delete the journal row (cascade); commit.

- **Commits per batch:** 2 appends + at most 4 deletes, against 4 × documents today. At most one open journal
  batch exists at a time (single-flight), so the journal is bounded by B rows.
- **Upkeep:** keep `MAINTAIN_EVERY_DOCUMENTS = 250`, counted in **documents**. Astra warned that counting
  batches would change the frequency 64-fold. The cadence is measured in G1.6 and replaced by measured triggers
  in M1 (§14).

**Tests:**
- **T1.5-a:** bounds: 64 small documents flush together, and a 400-chunk document flushes alone.
- **T1.5-b:** first-result rule: an empty workspace's first content document is visible after one document.
- **T1.5-c:** a user turn during processing waits ≤ one document's preparation plus one flush.
- **T1.5-d:** mixed CAS outcome in one batch (one document changed by a scan mid-batch). The admitted subset
  is visible and complete; the rejected document has no rows; it is reprocessed next.
- **T1.5-e:** `mode = 'building'` admits into `rebuild_items`; the active `documents` pointers are untouched.
- **T1.5-f:** the flag set to `single` keeps today's path, and the full suite passes with either value.

## 10. G1.6 — Journal recovery and the real kill matrix (turns the flag on)

**Recovery additions to G1.4**, before the lane, for each `publication_batches` row in id order, against
**its recorded `index_id`** (never assuming the active store):
- **`open`:**
  - delete `row_version = batch_version` rows of its items in that destination;
  - reset its claims (`claim_seq`-guarded, bump);
  - delete the journal row.
- **`committed`:**
  - for `admitted` items, retire older versions (`row_version <> batch_version`), but only where that
    destination's authoritative pointer (`documents` or `rebuild_items`) still equals `batch_version`;
  - for `rejected` items, delete `row_version = batch_version`;
  - delete the journal row.
- **Destination unusable:**
  - an `abandoned` build: drop the journal row; the folder is deleted by G1.4 step 3;
  - an unreadable store: stop before LanceDB steps, keep the journal, log the reason, and process nothing
    this cycle (D-020).

**Kill matrix** (real `TerminateProcess`; normal restart; no manual edits). Barriers:
1. `journal_committed`;
2. `chunks_appended`;
3. `filenames_appended`;
4. `admitted` with a mixed outcome;
5. `retired`;
6. during `maintain` (`before_optimize`, and a timed kill 0.2–2 s into the optimize);
7. during FTS creation;
8. `building`-mode equivalents of 1–5;
9. between `validate_build` and the switch;
10. during G1.6 recovery itself (a second kill).

Each runs ≥ 5 times.

**Assertions:**
- no row `processing` after recovery;
- no journal row;
- `find_inconsistencies` empty;
- exactly one admitted live version per document and channel;
- every admitted document's chunk count equals its journalled `chunk_rows`;
- no stale-known admission: a chunk with `content_hash ≠ documents.content_hash` is never returned by normal
  search;
- previously live data survives;
- duplicate computation counted per source version, not per document id.

**Power loss:** process kills do not prove power-loss durability. That claim needs a separate VM hard-reset
test (§11 item X7).

**Group 1 acceptance** (measured on the S0 workload and the lifecycle fixture, all under `disk_guard`; numbers
are provisional and are fixed in the G1.0 baseline report before G1.5 starts):

| Metric | Target |
|---|---|
| LanceDB commits per published document (bulk, no user activity) | ≤ 0.15 mean (≤ 6 per batch at a median batch ≥ 40); distribution reported |
| Batch size distribution | median ≥ 40 documents during uninterrupted bulk indexing; flush reasons reported |
| Prepared-to-visible latency | p95 ≤ T + p95 flush time, excluding documents behind a long extraction (reported separately) |
| Time to first content-searchable result, empty workspace | ≤ first document's prepare + one single-document flush |
| Publication cost (flush time ÷ documents) | p95 ≤ 5 ms per document amortised; per-batch p95 reported as well |
| Search during indexing (lifecycle fixture, independent search thread and a second process) | 0 errors; p95 ≤ 1.2 × the G1.0 baseline (189 ms on that fixture during continuous indexing, so ≤ ~227 ms; owner decision 2026-12-08, replacing Group 0's 135 ms, which came from a run with an idle pause: G1_0_COMPLETION_REPORT.md §3.2) |
| Storage at 1,500 documents (Audit §3.4 categories) | reported at end of publication, after maintenance and steady; **no pass/fail number from the 18.3 MiB figure**. Gate: manifests ≤ 5 % of the LanceDB folder at end of publication (S0 per-document: 94 %) |
| Memory | publisher buffer ≤ S + one document; process-tree peak RSS ≤ Group 0 + 100 MB |
| Recovery | the full kill matrix passes; restart-to-first-claim ≤ 5 s plus model load on 10k documents |
| Quality | S6 acceptance and E16 dev unchanged (no representation change in Group 1) |
| Workspaces | the existing workspace suite passes; a new workspace over indexed files triggers 0 extractions (counted) |

Only after all of these does `indexing.publisher` default to `batched`. The `single` path is kept for one
release as rollback.

## 11. G1.7 — SQLite runtime visibility

- Log `sqlite3.sqlite_version` at start. `/status` shows "SQLite 3.49.1: affected by a rare corruption bug
  fixed in 3.51.3" when the version is in the affected range (< 3.44.6; 3.45–3.50.6; 3.51.0–3.51.2).
- No runtime change without D3. If D3 chooses a new Python build:
  - verify its bundled SQLite offline;
  - rebuild `.venv` with `uv sync --frozen`;
  - run the full suite;
  - update SETUP.
- Keep transactions short, which they already are.

## 12. Test strategy and corpora

### 12.1 Layers

- **Unit:** guards, flush policy, journal state machine, lock wrapper.
- **Integration:** a real SQLite and LanceDB store on a scratch home; barriers set from tests, in-process.
- **Real-process:** the G1.0 harness for G1.1, G1.4 and G1.6.
- **Regression:** the full suite; S6 acceptance; E16 dev; M2 frozen set only if the interpreter path changes
  (it does not); the existing E8 failure injection.

### 12.2 Corpora and scratch budgets (never the real workspace; nothing like the failed large-tree run)

| Size | Corpus | Purpose | Scratch budget |
|---|---|---|---|
| Small | Group 0 lifecycle fixture (400 files) plus 200 realistic documents | first result, user-turn latency, kills | ≤ 2 GB |
| Medium | S0 workload (1,500 documents / 6,948 chunks), plus a 10k-document mixed corpus (D6) with realistic text, PDFs, slides, spreadsheets and some images | batching, storage categories, 2 retention windows (≥ 2 h run) | ≤ 10 GB |
| Large (after G1.6 only) | 50k documents of the D6 corpus, progressively, stopping at checkpoints of 5k / 10k / 25k / 50k | storage-to-coverage curve, catalogue scale, restart cost | ≤ 25 GB with the 60 GB floor; a run of ≥ 100k waits for the maintenance follow-up (M1) |

**Cleanup:**
- token-marked scratch folders only (`disk_guard`); no directory-name-based deletion;
- each run's report records the start and end free space.

### 12.3 Storage-to-coverage curve (after G1.6)

- **Report against:**
  - documents;
  - chunks;
  - extracted UTF-8 bytes;
  - format mix;
  - images (SQLite visual channel separately);
  - retained/live;
  - maintenance peaks.
- **Fit:** bytes per chunk and bytes per document slopes, with their spread.
- **Forecast:** 100k- and 500k-file projections are published as **ranges**, labelled forecasts. There is no
  stop-at-N rule; coverage continues while the free-space reserve allows.
- **Footprint categories, kept separate in every report:**
  - persistent index;
  - application environment;
  - models;
  - peak temporary;
  - retained history.

## 13. Migration, rollback and risks

| Risk | Containment |
|---|---|
| Migration 11 on a large real catalogue | Additive; backup first; tested at 100k rows; resumable per migration |
| Older binary on the migrated database | Refused by the existing check; rollback = restore the backup (documented) |
| Lock never released after a kill (Windows delay) | Bounded retry, then observer; measured in T1.1-b; `/status` explains |
| A hung (not dead) owner | No lock stealing; the user closes that window; `/status` names the condition |
| Batching delays visibility | First-result rule; cooperative T measured; the flag allows rollback |
| Journal replay against the wrong store | The `index_id` is recorded and required; building-mode tests |
| Observers' delayed vector deletion | Admission already hides tombstones; D2 |
| Test barrier code in production | No-op unless an environment variable is set; names are constants; reviewed |
| Extraction child survives a parent kill (U2) | Recorded in T1.1-d; if it does, a Job Object for the child is a follow-up (llama-server already uses one) |
| SQLite WAL-reset | D3; visibility only in Group 1 |

## 14. Separate follow-up maintenance work (not Group 1)

| # | Item | Why separate | Start condition |
|---|---|---|---|
| M1 | Measured maintenance triggers (fragment count, unindexed rows, retained bytes) instead of every 250 documents; separate prune, compact and FTS-fold decisions | Needs Group 1's batch distributions and steady-state data | G1.6 accepted; 2-window run data |
| M2 | Reader-lifetime proof, then a shorter retention floor | Pruning safety depends on reader and lane handle lifetimes (today: fresh store per query; lane store per cycle) | A measured bound and a multi-process reader test spanning pruning |
| M3 | Cleanup-only route (`cleanup_old_versions`) through pylance | **New dependency**: needs approval, a version pinned to Lance 10.0.0, licence and size checks, and format compatibility | Owner approval; shows value only if M1 still leaves the guard unable to reclaim under pressure |
| M4 | `delete_unverified` | 0 bytes reclaimed in every measurement (Audit §4.E) | A kill test that leaves unverified files, plus the owner lock, plus a proof of no other writer |
| M5 | Paged, journal-aware reconciler (no full `version_summary` per cycle) | Scale; not a correctness prerequisite with the journal | Profile at 50k documents |
| M6 | Maintenance peak accounting and admission (the compaction estimate is 1.375 × live; measured 2.06×) | Group 0's estimate may be low | M1 data |
| M7 | SQLite maintenance (checkpoint truncation at idle, WAL size in `/status`) | Operational only; not a fix for the WAL bug | Any time |

## 15. Storage representation experiments (separate, quality-gated)

Each experiment is on a copied scratch store, with the model and inference unchanged, measured by the Audit
§3.4 specification, and with no product change until its gate passes and the owner approves.

| # | Experiment | Gate |
|---|---|---|
| R1 | **float16 base vectors**, per channel (content, filename; the SQLite image blob separately). Cast the normalised float32 at persistence. Verify persisted dtype, query path, `_valid_vector` reuse, rebuild conversion (reusing stored vectors, no re-embedding) and the prefilter | S6 acceptance unchanged; E16 dev Recall@k and nDCG loss ≤ 1 point overall and ≤ 2 points per subset (provisional, the earlier review's proposal); bytes saved reported against the whole footprint (≈ 28 % of the compacted LanceDB reference by calculation; Audit §5) |
| R2 | **Encoding audit:** FSST and compression on `text`; encoded cost of the per-chunk `content_hash`, `locator` and copied metadata | Report only; leads to R4 if material |
| R3 | **Chunk and token statistics** on the D6 corpus: distribution, overlap bytes, near-empty chunks, spreadsheet context repetition | Report only; no chunker change |
| R4 | **Lean chunk row:** drop per-chunk `content_hash` (admission uses `indexed_content_hash` via the live version), if R2 shows it is material | Needs `VECTOR_SCHEMA_VERSION` 3, a rebuild through the existing machinery, and admission tests rewritten to preserve the stale-content proposition |

## 16. Deferred optimisations, and the evidence that would justify revisiting each

| # | Item | Revisit when |
|---|---|---|
| X1 | Lift extraction limits (text, cell, file size) through streaming extraction and staged publication | Owner decision D5; the R3 corpus shows meaningful content lost to `text_limit`/`too_large` |
| X2 | Snapshot-copy extraction (immutable input) | The fingerprint guard is shown to miss real cases (a T1.3-f variant on real editors) |
| X3 | int8, PQ, binary or shorter embeddings | R1 passes and storage is still far from target on the D6 curve, with vectors still the dominant category |
| X4 | `source_rev` and metadata-first discovery (the earlier review's P9) | Scheduled indexing-architecture stage; needed when changes are recorded before hashing |
| X5 | Text-once with offsets, or SQLite FTS5 external content | R2 and R3 show text plus FTS dominating after R1 |
| X6 | ANN vector index | Exact search p95 at the measured target scale exceeds the agreed latency |
| X7 | Power-loss durability claims | A disposable VM hard-reset test exists |
| X8 | Alternative storage engine | After R1–R4 and M1, still ≥ 30 % above target on the D6 curve, at equal coverage, quality and recovery |
| X9 | Cross-file deduplication | Measured duplicate-chunk rate on D6 is large |
| X10 | Large `document_id IN (…)` workspace prefilters | U8 shows latency problems at 100k ids |

## 17. What the original plan keeps, changes and drops

| Original | Revised |
|---|---|
| G1.0 schema with `claim_seq` and `publication_batches` | Kept; the journal becomes destination-aware with per-item outcomes (G1.3 §7.1) |
| G1.1 lock "when no process holds it" for migrations | Changed: the lock is acquired **before** migration; search no longer migrates |
| G1.2 read-only readers | Kept |
| G1.3 CAS | Extended: failure, release, keep-previous, reconciler and **rebuild switch** guards; fingerprint |
| G1.4 publisher | Changed: the buffer outlives worker batches, flush on actual yield, single-document bound from extraction limits, partial-success semantics, building mode, upkeep stays per 250 documents |
| G1.5 recovery | Split: claim and session recovery early (G1.4); journal replay later (G1.6), per destination |
| G1.6 `delete_unverified` | **Dropped** from Group 1 (M4) |
| G1.7 checkpoint discipline | **Replaced** by runtime visibility and decision D3 (checkpointing moves to M7 as operations only) |
| Acceptance "±25 % of 18.3 MB" | **Withdrawn** (Audit §3.2); replaced by category reporting and a manifest-share gate |
