# Syami V1: what is left before people can use it (2026-12-09)

Target: a reliable Syami in people's hands within 5 days, with a few extra days only for release-critical
fixes.

## 1. Group 1: finished

| Item | State |
|---|---|
| G1.0–G1.5 | Done (reports in this folder) |
| **G1.6** journal recovery | Done. Owner start-up recovery finishes every journalled batch against the index it names: an open batch's rows are deleted; a committed batch keeps admitted documents whose live pointer still names it and deletes the rest of its rows; a gone index drops the entry; an index that cannot be opened keeps the entry for the next start |
| G1.6 batch-wide failures | A failed multi-document batch charges nobody. Its claims go back to pending and the next documents are published one at a time, so only a document that fails alone is charged |
| **G1.6** kill matrix | Real kills (whole tree) at the five batch boundaries: **25/25 passed** (5 rounds each). After the restart: journal empty, nothing left processing, all 30 files completed, consistency empty, no leftover versions. In process: mixed outcomes, building mode, abandoned build, unreadable index |
| **G1.7** SQLite visibility | The version is logged at start. While it is in the affected range, `/status` shows "Database engine: SQLite 3.49.1: a version affected by a rare database corruption bug, fixed in SQLite 3.51.3". No runtime change (D3 deferred, §3) |
| G1.1 intermittent test | Root cause found and fixed in the test harness (`winmetrics.process_tree`, `process_harness.kill`). Windows reuses process ids and keeps a dead parent's id on its children, so unrelated processes were counted as "children", killed and reported as survivors. A child is now followed only if it was created after its parent, and the harness checks survival through handles, not ids |
| **Batching decision** | **On by default since D-122 (2026-12-11).** Measured on 1,000 small text files: `single` 4.87 files/s and 10,174 LanceDB files (72.7 MB), `batched` 15.51 files/s and 420 files (12.3 MB). The G1.6 kill matrix passed 25 of 25 again with it as the default. `single` stays selectable (`indexing.publisher`) for diagnostics. (Until then: stayed off, because the measurement could not run, §4.) |

One product change came out of the reassessment because it is release-critical. **Pending work is read before
each scan** (the session's lane, for at most 2 minutes per cycle).
- Before this, a cycle scanned the whole user folder (about 90 s for 10k files) before reading anything.
- On the owner's real data folder, about 5,000 documents were never read, because every session ended during the scan
  (handoff §5.2).
- Now every session makes reading progress from its first minutes.
- Tools and tests are unchanged (the option is off by default; only the session turns it on).
- Tests: `tests/integration/test_pending_first.py`.

## 2. S2–S8 against the five-day target

| Stage | Decision | Why |
|---|---|---|
| S2 fast recovery and bounded maintenance | **Recovery: done** (G1.4, G1.6). **Paged reconciler and measured maintenance: defer** | Restart to first claim was 3.4 s on 10k documents. Paging only matters well beyond the scale V1 users will have on day one |
| S3 early useful results | **Essential, simplified, done** (pending-first slice above). Remaining: the *very first* run still reads only after its first scan | The first scan of 10k files takes about 90 s, which is acceptable if the user is told. Interleaving reading into the scan (the plan's bridge) has re-entrancy risk: defer |
| S4 immediate observations and reversible absence (volume-qualified moves, absence holds) | **Defer.** The guarantee that matters for V1 is already tested: a missing root fails the scan without deleting anything, an unlistable subfolder protects only itself, and an unreadable file protects only itself (`test_scan_lifecycle.py`) | Deletion and moves already use tombstones and the reconciler, with tested identity rules (S0 identity matrix). The full absence-hold machinery is large and high-risk |
| S5 metadata-first discovery | **Defer** | Speed only. The current hash-on-scan is correct |
| S6 durable traversal and final scheduler | **Defer** | Large redesign. The pending-first slice plus the restartable scan covers the real user problem |
| S7 workspace priority and status | **Defer**, except existing behaviour: the active workspace's files are claimed first (already in the claim). At most, small wording fixes to `/status` if testing shows confusion | |
| S8 scale acceptance | **Replace for V1** with a clean-install test and one real-folder run (§3). Large-scale runs come after V1, when disk allows | |
| Group 1 M1–M7, R1–R4, X1–X10 | **Defer all** | Optimisations, each gated on evidence we don't have yet |
| D3 (newer SQLite through a newer Python) | **Defer** | The bug is rare and needs specific concurrent WAL-reset conditions. One writer process (G1.1) narrows them. Changing Python now risks the pinned environment days before release. It is visible in `/status` |

All guarantees are kept: no silent loss (guarded publication, journal, recovery, backups before migration),
identity, freshness and deletion handling as tested, search during indexing (read-only readers), workspace
isolation, and file-task safety (unchanged).

## 3. Five-day sequence

**Release blockers (must be done):**

| Day | Work | Done when |
|---|---|---|
| 1 | **Owner review and commit** of Groups 0–1 and this work, in reviewable commits, by the owner (I do not commit). **Real-folder validation** (read-only): one session on the real "My user files" until `/status` shows nothing waiting. Record time, failures, `/status` counts and a few real searches. Optionally, unplug a USB folder mid-run to confirm the tested no-deletion behaviour on real hardware | The real folder is fully read and searchable; no blocker found, or blockers fixed |
| 2 | **One-step setup:** `setup.cmd` next to `syami.cmd`. It checks for 64-bit Python 3.12 and uv (with instructions if either is missing), runs `uv sync --frozen --no-dev`, downloads and verifies the search model, then runs `syami models verify`. No new dependencies. SETUP.md becomes "run `setup.cmd`, then `syami.cmd`". **Release archive:** a script that builds a zip of a tagged commit without `eval/`, `experiments/`, `spikes/`, `scratch/` or the dev group | A new folder unzipped and set up with two double-clicks |
| 3 | **Clean-install test** on a fresh Windows account or VM (no uv, Hugging Face or Ollama caches), following SETUP exactly: first run, folder choice, the first scan, reading, search, `/status`, quit and restart (recovery), uninstall. A double-click start in a real desktop window. 8 GB RAM if available | Every step works as written, or the fixes are in |
| 4 | **First outside users** (2–3 people) with USER_GUIDE. **Error reporting:** a failure prints where the log is and what to send (already partly there; check it). Fix what they hit | No blocking issue open |
| 5 | **Release:** version number, a short changelog, README quick start, known limitations (Windows only, terminal only, unreadable files found by name, the language model is optional and slow on CPU, batching off, the SQLite note). Full suite, tag, archive | The archive is published to the first users |

**Improvements that can wait until after first users** (do only if a day ends early, and only if testing shows
the need):
- `/status` wording for the first run ("scanning… reading starts after the scan; leave Syami open");
- turning batching on, after the benchmark below;
- a removal command for `syami.db.pre11.bak`, and the restore procedure in SETUP (text proposed in
  `G1_4_COMPLETION_REPORT.md`);
- an installer or standalone exe (D-059 stays deferred: large, fragile, unsigned);
- everything deferred in §2.

## 4. Blockers and decisions for the owner

1. **Disk:** C: free space fell from 72 GB to **58 GB** during the session, below the 60 GB benchmark floor. The
   folders I used are small (scratch 1.6 MB, pytest temp 29 MB, eval reports 67 MB; the guarded runs removed
   their scratch folders), so I could not find the cause. I deleted nothing. Benchmarks stay blocked until the
   space is back or you change the floor. This only delays the batching decision, not V1.
2. **Distribution format:** I recommend source plus `setup.cmd` (a two-double-click install) for V1. An
   installer or exe stays deferred.
3. **Real-folder validation** on day 1 needs your consent to run a session on `<USER_HOME>`. It only reads;
   no file tasks are run.
4. **Outside testers** for day 4.
5. **Commits:** the working tree holds Groups 0–1 uncommitted. They need your review and commits before the
   release build.
