# Group 1, G1.0: test and measurement infrastructure (completion report)

Date: 2026-12-08. Scope: plan §4 of [GROUP_1_REVISED_IMPLEMENTATION_PLAN.md](GROUP_1_REVISED_IMPLEMENTATION_PLAN.md).
**Not committed.** No production behaviour changed.

## 1. What was built

| Item | Files |
|---|---|
| **Barrier hook.** Named pause points, inert unless `SYAMI_TEST_BARRIER_DIR` is set at import. The names are `claimed`, `prepared`, `chunks_appended`, `written`, `admitted`, `retired` and `before_optimize`. Options: `SYAMI_TEST_BARRIERS` (a filter), `SYAMI_TEST_BARRIER_SKIP` (pass the first n arrivals) and `SYAMI_TEST_BARRIER_TIMEOUT` (default 300 s, so a forgotten barrier never hangs a process) | new `src/syami/infrastructure/runtime/test_barrier.py`; one-line calls in `worker.py` (after the claim commit), `processing.py` (prepared, written, admitted, retired), `lancedb_store.py` (between the two appends in `write_document`; before each `optimize` in `maintain`) |
| **Real-process harness.** A child runs one indexing cycle through `DocumentProcessingScheduler.run_cycle` with the lane checkpoint: real SQLite and LanceDB, real worker, isolated extraction child, upkeep and reconcile. The only substitute is the deterministic bag-of-words embedder. The harness waits at a barrier, kills the whole tree with `taskkill /T /F` and verifies that every pid is gone, then restarts through the same path. It never edits a database or expires a lease. Logs and barrier files are kept per child for diagnosis | new `tests/process_child.py`, `tests/process_harness.py` |
| **Two-process harness.** Two children on one data folder, each with its own barrier folder | same files |
| **Benchmark storage accounting** to the Audit §3.4 specification. One walk puts every file in exactly one category: SQLite main/WAL/SHM/journal; per index folder and table, data, deletions, manifests, transactions and indices; models, staging, temporary, logs, other. Logical bytes and allocated bytes (Windows `AllocationSize`) are both reported. Units are named: bytes as integers, MiB = 2^20, MB = 10^6. LanceDB live bytes, versions and commits are read with lancedb directly, never through Syami's store, which writes on open. SQLite figures are read-only. Peak sampling runs in a separate process | new `eval/indexing/storage_measure.py` |
| **Baseline script** | new `eval/indexing/group1_baseline.py`; `eval/indexing/README.md` rows added |
| **Tests** | new `tests/unit/test_test_barrier.py` (6), `tests/unit/test_storage_measure.py` (4), `tests/integration/test_process_harness.py` (3) |

The product's `/status` accounting (`storage_accounting.py`) is unchanged. The benchmark module is separate, so
measurement work cannot alter what users see.

## 2. Harness evidence

- **5/5 reproducible kill (G1.0 acceptance).**
  `test_a_kill_at_a_named_barrier_is_reproducible`: five fresh data folders, each killed at `written` on the
  third document, and all five post-kill states identical:
  - SQLite has 2 completed and 6 processing;
  - document 3 has one written, never-admitted LanceDB version;
  - no completed document lacks its live version.

  The test file was run three times in all, so 15 identical kills, plus 3 other kills.
- **Kill and restart.** Killed at `admitted` on the third document, the tree held at least 2 processes: the
  child and its extraction process (the launcher too, through the `.venv` trampoline). All were verified dead.
  The restart completed the 2 unclaimed documents.
- **What the harness already shows about today's product** (characterised; the later groups change these
  assertions):
  - **Claims stranded by a kill** wait out the 30-minute lease: 7 documents after the restart. G1.4 fixes
    this.
  - **Two processes indexing one new data folder race to create the same LanceDB table.** One document
    failed with `Table 'chunks' exists but could not be loaded`. It is retried under the normal policy, so
    nothing is lost or left claimed, but it is a real two-writer defect, observed in 1 of 30 documents on the
    first run. G1.1, one indexing owner, removes it; the test then tightens to all 30 completed.
  - **Claims across processes are disjoint**: one atomic `UPDATE … RETURNING`, 20 of 20.

## 3. Baseline (`eval/local/indexing/group1_baseline_20261208_184038.json`)

**Environment:**
- Windows 11 (10.0.26300), NTFS, fixed NVMe drive, 4,096-byte clusters;
- 16 logical CPUs, 23.7 GB RAM, 6.5 GB available at start;
- Python 3.12.10, SQLite 3.49.1, lancedb 0.37.1, pyarrow 25.0.1;
- publisher `single` (today's only path), retention 1 h, upkeep every 250 documents, lane batch 10.

**Scratch:**
- every part ran under `disk_guard` (60 GB floor, independent watchdog, token-owned cleanup);
- free space 75.7 GB at start, 75.47 GB at the lowest, 75.7 GB at the end;
- budget 2 GB per store run and 1 GB for the pipeline, so the plan's ≤ 5 GB is met.

### 3.1 S0 workload, store level (Group 0 product path)

**Workload:**
- 1,500 documents and 6,948 chunks (seed 42);
- 8,337,600 bytes of chunk text, pseudo-words of about 1,200 characters per chunk;
- random unit float32 × 384 vectors.

**Boundary:** the LanceDB folder only. This is a store-level run, so it has no SQLite.

| Variant | Point | Logical | Allocated | Files |
|---|---|---:|---:|---:|
| S0 hashes (`h{doc}`, empty locator) | end of publication | 204,977,840 B = 195.48 MiB = 204.98 MB | 210.67 MiB | 15,238 |
| | after `maintain(1 h)` | 217.38 MiB | 232.62 MiB | 15,262 |
| | after full reclamation (reference only) | 21.89 MiB | 21.94 MiB | 22 |
| Realistic hashes (64-hex, `paragraph_index=n`) | end of publication | 196.17 MiB | 211.09 MiB | 15,238 |
| | after `maintain(1 h)` | 218.13 MiB | 233.10 MiB | 15,262 |
| | after full reclamation (reference only) | 21.96 MiB | 22.00 MiB | 22 |

**End of publication by category, S0 hashes** (MiB logical; chunks / documents):

| Category | Chunks | Documents |
|---|---:|---:|
| data | 78.11 | 13.02 |
| manifests | 40.20 | 36.87 |
| transactions | 0.50 | 0.48 |
| indices (FTS) | 25.75 | 0.55 |
| deletions | 0 | 0 |

Manifests are 77.07 MiB, 39 % of the folder. Live data from `stats()` is 19.56 + 2.34 MiB; the retained-data
estimate is the 91.1 MiB of data files minus those 21.9 MiB.

**Commits and maintenance:**
- 3,020 versions per table: 6,004 publication commits, **4.003 per document**, plus 36 maintenance commits
  (6 per upkeep);
- upkeep took 0.86 → 3.4 s, growing with history.

**Findings:**
- **Continuity:** the S0-hash variant reproduces Group 0's 195.5 MiB exactly. The new accounting agrees with the
  old where the old one measured.
- **Realistic hashes and locators cost almost nothing:**
  - +0.69 MiB (+0.35 %) at end of publication;
  - +0.07 MiB after reclamation;
  - for 537,570 more raw hash and locator bytes, which LanceDB's encodings largely absorb.

  This settles the hash half of Audit U4. The text half needs realistic text (D6).
- **Allocated vs logical:**
  - +7.8 % for the many-file history states (15k small manifests round up to clusters);
  - +0.2 % compacted.
- **Maintenance grows the folder inside the retention window** (+21.9 MiB), as in Audit §3.2.

### 3.2 Pipeline (400-file lifecycle fixture, real scheduler)

**Workload:**
- 400 `.txt` files, 687,794 bytes of UTF-8, giving 400 documents and 635 chunks;
- chunk length in whitespace words, used as the bag-of-words tokenizer: p50 194, p95 232, max 254;
- the embedder is bag-of-words, so this measures storage and timing, not retrieval quality.

**Boundary:** the whole `SYAMI_HOME`.

| Category (end of cycle) | Logical | Allocated |
|---|---:|---:|
| SQLite main | 720,896 B (0.69 MiB) | 0.69 MiB |
| SQLite WAL / SHM / journal | 0 / 0 / 0 (see note) | 0 |
| LanceDB `lancedb` total | 25,289,882 B (24.12 MiB) | 28.27 MiB (+17 %) |
| of which chunk data / manifests / FTS | 4.13 / 9.06 / 0.24 MiB | |
| of which document data / manifests / FTS | 2.08 / 8.30 / 0.05 MiB | |
| image vectors (SQLite payload) | 0 (no images in this corpus) | |
| models, temporary, logs, other | 0 | |
| **Whole home** | 26,010,778 B (24.81 MiB) | |

After `maintain(1 h)`, LanceDB reaches 26.00 MiB.

**Other measurements:**

| Measure | Value |
|---|---|
| Commits | 808 versions per table: 1,600 publication commits, **4.0 per document**, plus 16 maintenance commits |
| Manifests | 17.4 of 24.1 MiB, **72 %** of the LanceDB folder |
| Index bytes | 63,225 per document; 39,827 per chunk; 36.8 per source byte (history included) |
| Files | 10.15 per document |
| Timing | 400 documents in 93.3 s (4.3 per second) |
| `write_document` | p50 73 ms, p95 102 ms |
| `retire` | p50 105 ms, p95 142 ms |
| `maintain` | 0.85–1.09 s, 3 calls |
| Search during indexing | 534 searches, 0 errors, 0 channel failures; p50 136 ms, **p95 189 ms**, max 366 ms |

**Notes:**
- **WAL and SHM are 0 at the end** because every connection was closed, which checkpoints and removes the WAL.
  The WAL peak during the run was not isolated: the folder peak counts it inside the total. A per-file WAL peak
  is a small addition if G1.3 needs it.
- **Search baseline:** Group 0's 135 ms p95 came from a run that paused indexing half-way, simulating low
  disk, so many of its searches ran while indexing was idle. **The comparable baseline is 189 ms**, from a
  continuously indexing run. Plan §10's "≤ 1.2 × 135 ms" should therefore read "≤ 1.2 × 189 ms on this
  fixture", about 227 ms. This needs the owner's agreement; the plan's table is unchanged until then.

### 3.3 Measurement cost (a finding about the method, not the product)

- **Sampling inside the measured process distorted the run.** Folder-size sampling every 0.2 s inside the
  benchmark's own process slowed the pipeline run from 83 s to 210 s and tripled search p95 (540 against
  190 ms). The cause is contention for the Python interpreter.
- **Moving the sampler to a separate process fixed it:** 86 s, against 83 s without sampling.
- **No remaining effect on the S0 store run.** With the separate-process sampler, per-document publication
  (`write_document` + `retire`) was p50 172 / p95 210 ms. A timing-only rerun with no sampling gave p50 169 /
  p95 211 ms and 331 s (`group1_baseline_20261208_185407.json`), so the sampler costs nothing measurable there.
- **Group 0's 137 ms p50 (same workload, 4 hours earlier) is faster than today's 169 ms.**
  - The new code does not explain it: an inert barrier call costs 45 ns, and there are at most five per
    document.
  - It is run-to-run machine variance; only 6.5 GB of RAM was free at the start of this run.
  - **Rule for later groups:** compare timing only against an A/B run in the same session (the `single` and
    `batched` publishers back to back). Storage figures reproduce exactly across runs (195.48 against
    195.51 MiB), so cross-session comparison is fine for storage.
- **Rule:** timings and fine-grained peaks are reported from runs whose method is stated, and this report
  never mixes them silently.

## 4. Not measured here (stated, not estimated)

- **Text and embeddings:** realistic natural-language text and real-model embeddings need the D6 corpus
  decision.
- **Other workloads:** images, PDFs and Office formats; rebuilds; steady state over two 1 h retention windows
  (plan §12.2, medium corpus).
- **FTS vs vector index split:** Syami creates no vector index, so `indices` is all full-text (verified in
  code, Audit §2.3). The category stays separate for later.
- **Lance file-format version:** not re-read; the audit probed 2.1.

## 5. Tests run

| Run | Result |
|---|---|
| `tests/unit/test_test_barrier.py` | 6 passed |
| `tests/unit/test_storage_measure.py` | 4 passed |
| `tests/integration/test_process_harness.py`, run 3 times | 3 passed each time (about 45 s per run) |
| Full suite, `pytest -q -x` | **1,619 passed, 6 skipped, 0 failed** (7 min 44 s) |
| `pyrefly` on the four changed source files | 2 errors, both in pre-existing Group 0 lines (`worker.py` 141 and 187, `stats["storage"]` typed `int`); none from G1.0; not changed here |

Raw reports in `eval/local/indexing/`:
- `group1_baseline_20261208_184038.json` (the baseline);
- `…185407.json` (timing-only rerun);
- `…183110.json` (in-process sampler) and `…183506.json` (no sampler), which are the sampler-cost evidence;
- `…183008`, `…183658` and `…183857`, which are smoke runs.

## 6. Issues found, and whether they block G1.1

| Issue | Evidence | Effect | Blocks G1.1? |
|---|---|---|---|
| Two processes race to create a new LanceDB table | Two-process harness test; failed document's `processing_error` | One document fails and is retried; no loss | No: it is G1.1's own target and gives G1.1 a ready-made failing case to turn green |
| Claims of a killed process wait for the 30-minute lease | Kill-and-restart test | Documents are delayed, not lost | No (G1.4) |
| Group 0's 135 ms search reference is not comparable | §3.2 | Plan §10 acceptance number | No; owner to confirm the new reference |
| In-process sampling distorts timing | §3.3 | Method only | No; fixed in the method |

Nothing found makes G1.1 unsafe or calls for a design change.
