# Group 1 — G1.5 completion report

Date: 2026-12-09. Plan: `GROUP_1_REVISED_IMPLEMENTATION_PLAN.md` §9 (destination-aware journal and batched
publisher, behind a flag, off by default). Nothing is committed, and batching is not enabled.

**Overall:**
- Full suite with the default publisher (`single`): **1,693 passed, 6 skipped, 0 failed** (10 min 13 s). This run
  started before the 16th new test was added; that test passes on its own, in both modes.
- Full suite with the batched publisher (`SYAMI_INDEXING_PUBLISHER=batched`), final run: **1,694 passed,
  6 skipped, 0 failed** (10 min 45 s).
- A second `single` run: **1,693 passed, 1 failed**. The failure is the intermittent G1.1 harness problem
  described under Issues, in code G1.5 does not touch.
- Before this work: 1,678 passed, 6 skipped.
- `pyrefly`: 0 errors in the new and changed files, apart from the 2 `worker.py` errors that were already there.

---

## The flag

- `settings.json` → `{"indexing": {"publisher": "single" | "batched"}}`.
- The default is `single`. A missing file, an unreadable file or an unknown value also means `single`.
- The environment variable `SYAMI_INDEXING_PUBLISHER` overrides the file when it is set to a valid value, so the
  suite and the measurements can run with either publisher.
- The flag is read when a worker or a build step is created (`publisher.publisher_mode`). Nothing else writes the
  setting.

## What changed

**New `application/documents/publisher.py`**

`Publisher(db, mode='active' | 'building', bounds, space_guard, record_failure | build_failure)`.

*Buffer*
- Holds prepared documents (extracted, chunked and embedded, with nothing written). Their rows are already
  converted to Arrow and validated, so a bad column fails at add time, not mid-batch.
- Default bounds: **B** = 64 documents, **R** = 2,000 rows, **S** = 16 MiB of Arrow, **T** = 2 s.
- Before an add that would exceed B, R or S, the buffer is flushed first.
- It is also flushed first when the next document goes to another index or folder, or is already in the buffer.
- A document that is over a bound on its own is flushed alone.
- `due()` reports a flush as due in two cases:
  - **`age`:** the oldest document has been buffered for T. This is checked after each document is prepared,
    so it is cooperative.
  - **`first_result`:** after each document while the active workspace, or the catalogue if there is no
    workspace, has no content-indexed document. The rule ends once there is one.
- Callers flush explicitly on yield, at the end of the cycle, at stop, at the end of a drain, at the end of a
  standalone `run_once`, and at the end of each build batch.
- At most one flush runs at a time (a lock), so there is at most one open journal batch per publisher.

*Flush, in the plan's order*
1. **Space check:** `max(64 MiB, 4 × Arrow bytes)`. If refused, the claims go back to `pending` (guarded by
   `claim_seq`, no attempt used) and nothing is written.
2. **Journal:** a `publication_batches` row (`open`, its index, its mode, `batch_version = time_ns()`) and
   one `publication_items` row per document, committed together.
3. **Append:** all chunk rows in one commit, then all filename rows in one commit, under `batch_version`.
4. **Admit:** one `BEGIN IMMEDIATE` transaction.
   - `active` mode: the G1.3 guard for each document.
   - `building` mode: the rebuild item, only while the index is still `building` and the document still has the
     signature it was built from.
   - Each item's outcome is recorded, and the batch is set to `committed`.
5. **Retire:** one `retire_others` per table for the admitted documents, and one `delete_versions` per table for
   the rejected ones.
6. **Close:** the journal rows are deleted.

*Commits and failures*
- A batch makes 2 appends and at most 4 deletes. `single` makes 4 commits per document.
- **The journal, an append or the admission fails:** the batch's rows are removed (best effort; otherwise the
  reconciler does it), the journal is closed, and each document is handled as `single` would handle the same
  error. Refused for space, it goes back to `pending`. Otherwise it is recorded as a failure under its claim; if
  the claim was superseded meanwhile, it counts as rejected.
- **A retire fails:** this is logged. Those rows are not live, and the reconciler removes them.
- `history` keeps the last 1,000 `FlushReport`s: reason, documents, rows, bytes, admitted, rejected, released,
  failed, commits, seconds, and how long the oldest document waited. These are for tests now and for the G1.6
  measurements.

**`processing.py`**
- `process_document` is split into `prepare_claim(document_id, claim)` and `_publish_one(ready)`.
- `prepare_claim` extracts, chunks and embeds, and records the outcomes that need no new rows (unsupported,
  keep-previous) under the claim. Otherwise it returns a `ReadyDocument`.
- `_publish_one` is the unchanged single path. The publish SQL is shared with the publisher (`_PUBLISH_SET`,
  `publish_values`), as is the failure handling (`_attempt_failed`, the new public `record_failure`).
- With `single`, behaviour is unchanged: the same barriers, guards, failure rules and SQL.

**`worker.py`**
- Takes `publisher=` (or reads the flag) and `bounds=`.
- Batched needs a service that has `prepare_claim`. A replacement service without it (tests, tools) keeps
  `single`.
- `run_once` claims `min(batch, B − buffered)`.
- Each document is prepared and handed to the publisher, and outcomes come from flushes: a document counts as
  completed when its batch admits it.
- With `will_yield`, once the lane will yield, the worker flushes and gives back the claims it has not prepared
  yet.
- `keep_buffer=True` (the scheduler's loop and `run`) lets the buffer outlive `run_once`. By default,
  `run_once` and `process_claimed_documents` publish what they claimed before returning, as `single` does.
- `flush(reason)` is new.

**`scheduler.py`**
- `run_cycle(checkpoint, will_yield=None)`.
- In the lane's loop, the scheduler flushes when the lane will yield (before the checkpoint), when processing
  ends for the cycle, when space is refused, and at stop.
- Upkeep is still counted in **documents** (`MAINTAIN_EVERY_DOCUMENTS = 250`).

**`session/lane.py` and `coordinator.py`**
- `BackgroundLane.will_yield()` is true when an interactive turn, a pause, an exclusive section or a stop is
  pending.
- The coordinator's cycle passes it to the scheduler.

**`lancedb_store.py`**
- `arrow_rows(table, records)`.
- `append_rows(table, rows, version)`: one commit for any number of documents.
- `retire_others(table, ids, keep_version)` and `delete_versions(table, ids, version)`: one commit each.
- `_add` now shares `_append` with `append_rows`.
- `table` is `chunks` or `filenames`.

**`index_rebuild.py`**
- With the flag on, `build_step` prepares each due file (`_prepare_build`, recording failures as `_build_one`
  does) and publishes the due batch through a `building`-mode publisher, flushing at the batch's end.
- Rejected items stay due.
- A due batch that only produced rejections ends the step, so a deleted document cannot keep the step looping
  until the next refresh.

**Test barriers (inert in normal use)**
- New: `journal_committed` and `filenames_appended`.
- The batched flush also passes `prepared` (before the journal) and `written` (after both appends, before
  admission). These mean the same as with `single`, so existing barrier tests exercise both publishers.

## Tests: new `tests/integration/test_batched_publisher.py`, 16 passed

| Test | Result |
|---|---|
| Flag | Default `single`; `batched` from `settings.json`; an unknown value and a damaged file both give `single`; the environment variable overrides the file |
| `single` unchanged (T1.5-f) | 5 documents: 10 appends and 10 retires, no batch operations, no journal |
| **T1.5-a: 64 together** | 70 new documents flushed as `bound` (64) then `drained` (6). **4 appends in total**, 0 per-document commits, ≤ 6 commits per batch; with `single` the same 70 documents take 280. All searchable, consistency empty, journal empty |
| **T1.5-a: one over the bound alone** | A 226-row document with R scaled to 150 was flushed alone (`single_over_bound`), and exactly one live version remains |
| **T1.5-b: first result** | Empty workspace: the first flush is `first_result` with 1 document, and that document is searchable at that point. The other 4 were published together, and the rule ended |
| T (age) | With a controlled clock (1 s per document), the first flush is `age` with 3 documents, and no document waited more than 2 s |
| **T1.5-c: user turn** | With a real `BackgroundLane` and scheduler, and 0.15 s per document: entering a user turn with ≥ 3 documents buffered, the lane reached `WAITING` after **281 ms** (one document plus a 125 ms `yield` flush). The buffer was empty, no claim was held, nothing was published during the turn, and the cycle completed all 31 documents afterwards |
| **T1.5-d: mixed outcome** (scan at `journal_committed`, and at `filenames_appended`) | 3 documents admitted and complete (exactly their batch version, all chunks, searchable). The changed document was rejected with no rows, left pending with its new content, and processed in the next run. Consistency empty, journal empty |
| Journal | At `journal_committed`: one `open` batch of the active index with 3 items (claims, hashes and chunk counts recorded). At `admitted`: `committed`, every outcome `admitted`. After: empty |
| Space refused at the flush | 4 claims back to `pending`, attempts unchanged, **0 commits**, no journal |
| Filename append failed | 3 failures recorded (1 attempt each). The appended chunk rows were removed, the journal closed, and all 3 published once retried |
| Journal not writable | Failures recorded, 0 commits |
| **T1.5-e: building mode** | 6 documents built into `rebuild_items` as one batch (one version, 2 appends). The active `documents` pointers, the active index's rows and the journal are unchanged or empty |
| Build item changed mid-batch | Rejected and still due, with no rows of the rejected batch in the new index |
| Upkeep | 20 documents in one batch count as 20 toward the 250-document cadence |

**T1.5-f:** the full suite passes with both values (figures above).

## Deviations from the plan

1. **`run_once` and `process_claimed_documents` keep the buffer only when asked** (`keep_buffer=True`, which
   the scheduler's loop and `run` pass). Otherwise they publish what they claimed before returning.
   - The plan says the publisher outlives `run_once`. It does, in the lane.
   - Callers that use `run_once` on its own (tools and tests) get complete results, as with `single`.
2. **Batched also passes the `prepared` and `written` barriers**, in addition to the plan's new ones, so tests
   written against those barriers run against both publishers.
3. **Three existing tests now inject at the batched equivalent step when the worker is batched**: `write_document`
   → `append_rows`, `retire` → `retire_others`, and the commit wrapper also covers the publisher's admission.
   - Files: `test_e8_failures.py`, where the helper and two tests changed, and
     `test_index_versions.py::test_crash_during_reprocess_leaves_exactly_one_live_version`.
   - With `single` they inject exactly where they did before.
   - Without this change they would pass under `batched` without testing anything, because the injected method
     is never called.
   - **Four tests that count per-document publication boundaries are pinned to `single`:**
     - `test_process_harness.py`: `test_kill_at_a_barrier_then_restart` and
       `test_a_kill_at_a_named_barrier_is_reproducible` ("the third document's `admitted` / `written`");
     - the victim process of `test_startup_recovery.py::test_a_killed_owner_is_recovered…` (its `skip` counts
       documents);
     - `test_storage_safety.py::test_the_lane_runs_upkeep_at_batch_boundaries` (upkeep after batches of 2).

     With batching, those barriers and boundaries come once per batch, so the counts do not apply. Under
     `batched` the first two failed by finishing before a third arrival; nothing was wrong. The restart in the
     recovery test is not pinned, so it runs with whichever publisher the suite uses. Per-batch kills are G1.6's
     kill matrix.
4. **A batch is not journalled for a store given directly** (tools and tests, no registry index), because
   `publication_batches.index_id` must name a registered index. The product always uses registry stores.
5. **Not done (left with the flag off): the `/status` statement that T is cooperative.** The plan asks for it,
   but `/status` says nothing about publication yet. It belongs with G1.6's measurements and the decision to turn
   the flag on.
6. **T1.5-a's "400-chunk document flushes alone" used a 226-row document with R scaled to 150.** The test
   fixture's chunker produced 226 rows, and the rule under test is "over R", not the value 2,000.
7. **Bounds are the plan's provisional values.** They are not tuned: the measured distributions are G1.6's.

## Issues and limits

- **A journal row left by a kill is not replayed yet; that is G1.6.**
  - With the flag on and a kill mid-flush, G1.4's recovery releases the claims, the reconciler removes the
    unadmitted rows, and the journal row stays as an inert record.
  - With the flag off (the default), the journal is never written.
- **Yielding gives back the claims not yet prepared.** A user typing continuously makes the lane claim and
  release repeatedly (`claim_seq` grows). Nothing is lost and no attempt is used.
- **A batch shares one failure.** If an append fails, every document in the batch gets that failure's attempt,
  as each would have with `single` had they all hit it. A store error is rarely about one file.
- **Group 1 acceptance numbers have not been measured yet.** These are commits per document, the batch size
  distribution, latency, search p95, storage and memory. The plan measures them in G1.6 with the full kill
  matrix, before the flag can be turned on.

- **The G1.1 lock test fails intermittently** (`test_index_owner.py::test_exactly_one_process_owns_the_index`).
  - In some trials out of 50, the harness reports "processes … survived the kill" after 15 s: once in one full
    `single` run, once in 3 runs on its own, and probably once in the first `batched` run (that log did not record
    which test).
  - Its children only take and hold the index lock (`hold_lock`). They import nothing G1.5 changed, and it passed
    in every earlier full run.
  - Suspected cause: the harness treats any live process with a recorded id as a survivor, and Windows reuses
    process ids quickly while 100 children start and stop. This is not confirmed.
  - The harness was not changed in G1.5. I suggest a separate fix: compare the process start time, or keep the
    process handles, before calling it alive.

## Not touched

- `docs/SESSION_HANDOFF.md`, the user docs, dependencies, the real data folder, and G1.6 (journal replay, the
  kill matrix, enabling the flag).
- Nothing was committed, pushed, stashed or reset.
