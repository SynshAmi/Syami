# eval/indexing — S0 indexing baseline harness

Reproducible measurements of the **current** indexing implementation, for stage S0 of
`SYAMI_INDEXING_PLAN_REVIEW.md`. Results and their interpretation are in
[docs/indexing/S0_P0_RESULTS.md](../../docs/indexing/S0_P0_RESULTS.md); raw JSON reports are written to
`eval/local/indexing/` (git-ignored).

The later before/after benchmark (D-137, D-138), with its raw data, is in [benchmark/](benchmark/README.md).

Rerun the same scripts after S3, S5 and S8 (review §7.4) to compare against this baseline.

## Disk safety (mandatory)

On 2026-12-08 the first large-tree run filled the disk: its scratch LanceDB reached 62.6 GB (see
`docs/indexing/S0_STORAGE_INVESTIGATION.md`). Since then **every script that writes runs under
`disk_guard.py`**:

- **Floor and budget.** Free space on the scratch drive must stay above **60 GB** (`FLOOR_GB`), and each run
  has its own budget (`--budget-gb`). The budget is lowered automatically to (free − floor). Scripts call
  `guard.check()` before expensive writes and compactions, and stop gracefully with `DiskFloorReached`.
- **Independent watchdog.** A separate process, started with the base interpreter, polls free space every
  second. It kills the benchmark's process tree (sparing itself) if the floor or budget is crossed, or if
  the heartbeat is older than its limit. It writes `WATCHDOG_REASON.txt` before killing.
- **Owned scratch only.** Each run creates `<base>\s0_<label>_<random>` containing a `.syami_s0_scratch`
  marker with a random token, and deletes only a folder whose marker carries that token. Never clean up by
  folder name.
- **One heavy run at a time.** Never start two storage-heavy benchmarks together, and never point a script
  at the real `%LOCALAPPDATA%\Syami` or a real workspace.
- **Do not rerun the original large-tree `e2e_baseline.py --fixture large`** against the current write path.
  It is safe only after the batched publisher and maintenance (storage proposal Groups 0–2) exist, and then
  only under `disk_guard`. Since S8, `e2e_baseline.py` runs the small fixture inside a guard (`--budget-gb`,
  default 2) and refuses `--fixture large`.
- The watchdog counts **all** free-space change on the drive, including other programs' writes. That is
  deliberately conservative.

## Rules

- **Fixtures are disposable.** Every fixture is generated into a folder you name. It must be outside the
  repository, `%TEMP%` and `%LOCALAPPDATA%` (the last two are mandatory scan exclusions), and it is deleted
  afterwards. No user file is read or written.
- **Offline.** The scripts set `HF_HUB_OFFLINE=1`. They use the locally cached all-MiniLM-L6-v2 and the
  synthetic corpus from `eval/build_corpus.py`; nothing is downloaded.
- **No new dependencies.** Process-tree memory, CPU and I/O come from Windows APIs through ctypes
  (`winmetrics.py`).
- **Measurement only.** Timing wrappers in `e2e_baseline.py` measure and never change behaviour. Nothing in
  `src/` depends on this folder.
- **Cache state.** File-cache state is *warm*, because fixtures were just written. Cold-cache figures need a
  reboot or administrator tools and are not claimed.

## Scripts

| Script | Measures | Typical run |
|---|---|---|
| `identity_matrix.py <empty folder>` | NTFS identity: Syami's adapter vs native `FILE_ID_INFO`, across rename, move, copy, hard links, delete/recreate, atomic saves, unreadable paths, `subst`, directory replacement, junctions; Part B runs the current scan on the same operations | ~10 s |
| `compat_check.py <empty folder>` | whether every entry point refuses a newer `user_version` and leaves the database unchanged | ~1 min |
| `e2e_baseline.py --fixture small\|large --base <folder> [--runs N] [--pause-every S]` | real lane + real model: time to first content result (independent reader process), first publication, stage timeline, per-format extraction, embedding rate, hash passes, process-tree resources, reader latency busy/idle, pause latency, storage and LanceDB file counts | small ≈ 1 min/run; large ≈ 30–60 min |
| `reader_probe.py` | started by `e2e_baseline.py`: a separate long-lived process searching like `syami search` | — |
| `scale_catalogue.py <folder> [--sizes …]` | claim, workspace filters, status, image-pending query and `queue_outdated` at 10k / 100k / 1M rows, three distributions | ~15 min |
| `scale_store.py <folder> [--docs …]` | `version_summary` and `reconcile()` time and memory at 10k–100k documents; search latency; write amplification of per-document publication and `maintain()` | ~20 min |
| `rewalk_resume.py <folder> [--files N] [--session S]` | discovery cost split (enumeration / hashing / SQLite), unchanged rewalk, repeated short sessions on a tree and on one huge directory | ~15 min |
| `freshness_churn.py <folder> [--wait S]` | edit, delete, same-size/same-mtime and while-closed changes: time to invalidation and to current content | ~5 min |
| `storage_amplification.py <folder> [--docs N] [--variants …]` | (`current` re-applies the as-shipped optimise-after-append that Group 0 removed, so the S0 numbers stay reproducible) physical vs logical LanceDB bytes by category after per-document or batched publication; every optimize call (bytes created and removed, peak, duration); reclamation by `maintain(1 h)` and `optimize(cleanup=0)` | ~10 min for 1,500 documents × 3 variants |
| `fts_unindexed.py <folder>` | FTS and vector search latency as unindexed rows accumulate; cost of one fold-in | ~2 min |
| `group0_validation.py <folder> [--parts storage lifecycle kill] [--recovery]` | Group 0: the S0 workload through the Group 0 store and interim upkeep (storage, files, manifests, publication latency); the real scheduler with a simulated low-space pause and resume, a search thread, accounting and `/status` lines before and after; a child indexer killed three times, then resumed and reconciled. With `--recovery` (G1.4) the kill part expires no lease by hand: each restart runs the owner's start-up recovery | ~10 min |
| `group1_baseline.py <folder> [--parts s0_store pipeline]` | Group 1 G1.0 baseline with the Audit §3.4 accounting: the S0 workload at store level (S0 hashes and realistic 64-character hashes and locators) at end of publication, after `maintain(1 h)` and after full reclamation, with peak, commits per document and publish latency; the 400-file lifecycle fixture through the real scheduler with every category (SQLite main/WAL/SHM, index parts, temporary), commits, timings, search latency and channel failures. Its pipeline part points `LOCALAPPDATA`/`APPDATA` at scratch folders (as `tests/conftest.py` does), so a scratch base under `%TEMP%` can be indexed | ~10 min |
| `storage_measure.py` | the Audit §3.4 measurement (imported): one walk, every file in one category, logical and allocated bytes (`AllocationSize`), MiB and MB named; LanceDB live data, versions and commits read with lancedb directly; SQLite figures read-only. `ProcessPeakSampler` samples peak size from a separate process: sampling inside the measured process slowed the pipeline run 2.5× (measured 2026-12-08) | — |
| `real_folder_run.py <real folder> --base <folder> [--first-minutes 25] [--second-minutes 15] [--known-items 40] [--floor-gb N]` | D-124: a **real** folder, read only, indexed by `SessionCoordinator()` as `syami lockin` builds it into a scratch data folder; session A is killed (taskkill /T /F), session B resumes and stops normally. Every 5 s: process-tree CPU and memory, catalogue counts by state and format family, the `/status` estimate. Then: rows left `processing`, the consistency check, `/status` as rendered, known-item searches (a read file's own 8-word passage, quoted first to see whether other files share it; a file's exact name and `name:`, with how many files share the name), and the folder's metadata snapshot before and after (must be identical). Records ranks, counts and extensions only, never names or text; the folder path is written as `<FOLDER>`. Needs the owner's consent for the folder | ~45 min |
| `disk_guard.py` | the guard and watchdog described above (imported by the scripts) | — |

Example (repository root, PowerShell):

```text
$base = "<TESTING_DIRECTORY>\Syami_S0_fixtures"
.venv\Scripts\python eval\indexing\e2e_baseline.py --fixture small --base "$base\e2e" --runs 3 --pause-every 6
```

## Limits of this harness

- **Hardware:** one machine (i5-13450HX, 16 logical CPUs, 23.7 GB RAM, NVMe SSD, Windows 11, Defender
  real-time on, Balanced power plan). Not an 8 GB machine.
- **Single volume:** cross-volume moves, removable media, drive-letter reassignment and non-NTFS media
  could not be tested.
- **Not elevated:** no VHD creation, no per-directory case sensitivity, no symbolic links (Developer Mode
  off; junctions were tested).
- **Long paths:** `LongPathsEnabled` is 0, and paths over 260 characters are invisible to plain-path
  `os.scandir`/`os.stat` (measured).
- **Cloud placeholders:** no disposable sync root was available, and the owner's OneDrive was deliberately
  not touched.
- **Model:** the e2e uses the real embedding model, but synthetic documents. The corpus formats are real
  PDF/DOCX/PPTX/TXT/MD; no OCR images are in the default fixtures.
- **Crash testing:** process kills are not part of S0. From Group 1 (G1.0) they are done by the test harness
  `tests/process_harness.py` (real `taskkill /T /F` of the whole tree at named barriers, then a normal restart),
  exercised by `tests/integration/test_process_harness.py`. Power loss is out of scope (review §7.1).
