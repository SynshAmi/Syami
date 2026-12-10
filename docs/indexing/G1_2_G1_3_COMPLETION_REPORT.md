# Group 1 — G1.2 and G1.3 completion report

Date: 2026-12-09. Plan: `GROUP_1_REVISED_IMPLEMENTATION_PLAN.md` §6 (G1.2) and §7 (G1.3), implemented in parallel
after G1.1. Nothing is committed.

**Overall:** full suite **1,664 passed, 6 skipped, 0 failed** (9 min 53 s). Before this work it was 1,636 passed,
6 skipped. `pyrefly` reports no new errors on the changed files; the two `worker.py` errors about `stats["storage"]`
were there before.

---

## G1.2 — Readers never write

### What changed

**`lancedb_store.py`**
- A new `read_only` option. A read-only store:
  - never creates the index folder, a table or a full-text index;
  - refuses every write with `VectorStoreError`;
  - never creates a missing full-text index. Searching by meaning and by filename still works. Word-match
    searches on that table raise `FullTextMissing`, and the store calls `on_fts_missing(table)`.
- `repair_fts()` is for the owner: it creates any missing full-text index.

**`errors.py`**
- `FullTextMissing` is a subclass of `ChannelUnavailable`, so the existing degradation path reports it: only the
  affected word-match channel is marked degraded.

**`index_registry.py`**
- `reader_store(db)` opens the active index read-only, never registers anything, and records
  `meta.fts_repair_requested`.
- On a fresh data folder it reads the default folder as it is. During a rebuild with no active index it returns
  `None`.
- `_layout_is_current` now uses a read-only store.
- `active_store` stays the owner's write path.

**Readers**
- Search (`search/execution.py`) uses `reader_store`.
- Status (`status.py`) measures the index with a read-only store.

**`scheduler.py`**
- At the start of the maintain stage of every cycle, the owner repairs missing full-text indexes and clears the
  repair request.
- The lane runs a cycle at start-up, so this covers "the owner's next start".

### Tests: `tests/integration/test_readers_read_only.py`, 7 passed

| Test | Result |
|---|---|
| T1.2-a | Full-text index dropped: the content word channel is the only one degraded, the right file is still the top result, table versions are unchanged, and a repair is requested |
| T1.2-b | The owner's next cycle creates the index, the request is cleared, and searches are no longer degraded |
| T1.2-c | A separate reader process searched in a loop for 25 s (word, quoted-phrase and meaning queries) while the owner added rows and ran `maintain` with the product retention: **0 errors, 0 degraded** |
| T1.2-d | `_layout_is_current` on a store with a missing full-text index makes no commit |
| Read-only store | Every write is refused |
| Fresh data folder | A reader creates no index folder and no registry row |
| Status | Measuring creates no folder |

**Acceptance: no LanceDB commit from a non-owner.** The existing two-window test checks this, from the G1.1
commit log: only the owner's process commits. It passes.

---

## G1.3 — Schema 11 and attempt-guarded publication

### Migration 11

**Schema changes**
- `documents.claim_seq INTEGER NOT NULL DEFAULT 0`, with no table rebuild.
- New tables `publication_batches` and `publication_items`, as in plan §7.1. They stay empty until G1.5.

**Pre-migration backup**
- Before migrating an existing database (version 1–10), `init_db` copies it with SQLite's backup API to
  `syami.db.pre11.bak`.
- The copy is written to `.partial` and then renamed. A partial copy left by a kill is discarded and redone.
- An existing `.bak` is kept.
- The backup is checked by the space guard (new operation `backup`). If the copy does not fit, the migration
  waits: it raises `MigrationBackupRefused`, a subclass of `SchemaUpgradeBlocked`, so the command line prints it,
  and nothing changes.

### Guards

**Claim (`worker.py`)**
- The claim increments `claim_seq` and returns `Claim(document_id, claim_seq, content_hash)`.
- The worker passes the claim to `process_document`. The hash the attempt must describe comes from the claim.
- `claim_pending_documents` still returns ids, so existing callers are unchanged.

**Stat fingerprint (`processing.py`)**
- `(size, st_mtime_ns, st_dev, st_ino)` is recorded before extraction.
- After the re-hash it must be unchanged; otherwise `FileChangedDuringProcessing` is raised.

**Publish**
- `UPDATE … WHERE id AND claim_seq AND processing_status='processing' AND content_hash IS expected AND
  deleted_at IS NULL AND <that index is still active>`.
- If the update changes no row, the attempt is rejected:
  - only that attempt's rows are removed (`retire_version`, by exact version);
  - `AttemptRejected` is raised;
  - the worker counts it as `rejected`, not `failed`.
- After a successful publish, the retire step is unchanged.

**The same guard on the other writers**
- The keep-previous and unsupported paths.
- `_record_failure`, which only records if the attempt still holds the claim. A failure from an attempt that was
  already superseded becomes `AttemptRejected`.
- The free-space release in `_record_failure`.
- `release_claimed`.
- Direct `process_document` calls (tools and tests) take their own claim (`take_claim`).

**Reconciler**
- `_repair_projections` only records if `indexed_filename_version` is unchanged and the document is not deleted.
  Otherwise it removes only the row it wrote.
- `_requeue_missing` only re-queues if the observed versions and `completed` still hold.
- `_retire_leftovers` removes exactly the observed extra versions (`retire_versions`), never "everything except
  the live version".

**Rebuild switch**
- It takes the write lock first (`BEGIN IMMEDIATE`) and re-checks every built file's signature against the
  document.
- Any change, or a deletion, rolls the switch back and raises `SwitchRefused`.
- `maintain_indexes` then reports `building`; the next step rebuilds the file and switches.

**Lease:** unchanged (30 minutes).

**New barriers:** `after_rehash` and `before_switch`.

### Write audit (acceptance)

Every `UPDATE documents` in `src/` that writes `processing_status`, `indexed_*` or `content_state` was checked.

**Guarded**
- All of the above.

**Justified without the claim guard**
- **The scan (`indexing.py:289`):** it is the invalidating writer. Its reset to `pending` is what rejects attempts
  that are in progress.
- **`queue_outdated`:** it only touches `completed` and `failed` rows, never `processing`.
- **The switch's failed/unavailable branch:** normal processing is paused while a build exists, and the branch
  runs inside the same locked transaction.
- **Migrations:** they run once.

### Tests: `tests/integration/test_attempt_guards.py`, 21 passed

| Test | Result |
|---|---|
| T1.3-a | A scan commits new content at `after_rehash`, `prepared` or `written`. The document ends `pending` with the new hash, the attempt's rows are gone, it is rejected and not failed, nothing is stranded, and the next batch indexes the new content |
| T1.3-b | Two claims after the lease expired: only the higher `claim_seq` is live, and the older attempt's rejection deletes nothing live |
| T1.3-c | File deleted at `written`, or its folder removed at `prepared`: nothing is published, and the tombstone path finishes |
| T1.3-d | A stale failure overwrites neither a newer success nor a scan's reset to `pending`. A stale release leaves a newer claim alone |
| T1.3-e | `_requeue_missing`, `_repair_projections` (racing a real publication) and `_retire_leftovers` never touch a document published after their observation |
| T1.3-f | The same bytes rewritten with a new time during extraction (ABA) are rejected, no attempt is used, and the file is indexed after the next scan |
| T1.3-g | A switch racing a scan at `before_switch` is refused, and the next maintain rebuilds the file and switches. `maintain_indexes` reports `building` when the switch is refused |
| T1.3-h: speed | A 100,000-row schema-10 catalogue migrates with its backup in well under 10 s (1.49 s including building the fixture). The backup holds 100,000 rows at version 10 |
| T1.3-h: older release | The previous release refuses the migrated database |
| T1.3-h: interrupted migration | A migration interrupted inside its transaction resumes |
| T1.3-h: interrupted backup | A partial backup is redone |
| T1.3-h: no space | The migration waits when the backup does not fit |
| T1.3-h: new database | A new database makes no backup |

**Acceptance: 0 stranded documents.** The stranded query (`completed AND content_hash IS NOT
indexed_content_hash AND content_indexed`) returns none in every churn test above.

---

## Deviations from the plan

1. **A file changed during processing goes to `failed` without using an attempt, retried after 1 hour or at the
   next scan, instead of going straight back to `pending`.**
   - Going straight back to `pending` makes the worker's drain loop reclaim the file at once and fail it again
     and again, because the stored hash only changes at the next scan.
   - Today's behaviour is unchanged otherwise, except that no attempt is used. Before this change it used one.
2. **The index-active guard applies only to stores opened from the registry.**
   - These stores now carry `index_id`.
   - Stores passed in directly by tools and tests have no registry row, so they are not checked.
   - Product processing always opens its store from the registry.
3. **The switch guard compares the stored build signature under `BEGIN IMMEDIATE`** instead of a per-row
   `UPDATE … WHERE` with six columns. The two are equivalent because the write lock is held, and the signature uses
   the same six fields.
4. **The interrupted-migration test simulates the kill in-process.** A `BaseException` is raised inside the
   migration transaction and the connection is closed. No real process was killed mid-migration.
5. **The 0-stranded acceptance used the targeted churn tests (T1.3-a, -c, -f)**, not a separate run on the Group 0
   lifecycle fixture.
6. **Existing tests changed: one in total.**
   - `test_search_execution.py::test_a_rebuild_without_an_active_index_is_labelled` stubbed `active_store`, which
     search no longer calls.
   - It now creates the real "no active index" state in the registry, and the assertion is unchanged.
   - No other existing test was changed.
7. **`tests/process_child.py` gained a `search_loop` mode** for T1.2-c.

## Issues and limits

- **A reader on a never-registered data folder** whose `lancedb` folder has an older layout now reports the
  channels as unavailable (layout mismatch). Before, it registered the folder as `previous` itself. This only
  applies until the owner's first start registers the folder.
- **Word matches stay degraded** while a full-text index is missing, until the owner's next cycle repairs it (at
  most one lane interval, or `/scan`). An observer window has no way to speed this up.
- **The 30-minute lease remains.** Removing the wait after a kill is G1.4.
- **`syami.db.pre11.bak`:** `/status` does not list it yet, and there is no command to remove it. The plan says
  `/status` lists it. This was left out to keep the change focused and can be added in G1.4.
- **The rollback procedure** (restore `syami.db.pre11.bak` for an older build) is not yet written in the user docs,
  because I did not edit the docs in this run.

## Files

**New**
- `tests/integration/test_readers_read_only.py`
- `tests/integration/test_attempt_guards.py`
- `docs/indexing/G1_2_G1_3_COMPLETION_REPORT.md`

**Changed**
- `infrastructure/vector/lancedb_store.py`, `infrastructure/vector/errors.py`
- `application/index_registry.py`, `application/search/execution.py`, `application/status.py`
- `application/documents/scheduler.py`, `application/documents/processing.py`, `application/documents/worker.py`
- `application/reconciliation.py`, `application/index_rebuild.py`
- `infrastructure/database/migrations.py`, `infrastructure/database/db.py`
- `infrastructure/runtime/owner_lock.py`, `infrastructure/runtime/disk_space.py`,
  `infrastructure/runtime/test_barrier.py`
- `tests/process_child.py`, `tests/integration/test_search_execution.py`

**Not touched**
- `docs/SESSION_HANDOFF.md`, the real data folder, dependencies, and G1.4/G1.5 work.
