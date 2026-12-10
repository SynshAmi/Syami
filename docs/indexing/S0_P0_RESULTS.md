# S0 — P0 baseline results, identity matrix, budgets and recommendation

Consolidated results of stage S0 (`SYAMI_INDEXING_PLAN_REVIEW.md` §3, §6.2) and of the storage follow-up.
Companion documents:
- [S0_AUDIT.md](S0_AUDIT.md): code audit and contract mapping;
- [S0_STORAGE_INVESTIGATION.md](S0_STORAGE_INVESTIGATION.md): why storage exploded;
- [S0_STORAGE_ARCHITECTURE_PROPOSAL.md](S0_STORAGE_ARCHITECTURE_PROPOSAL.md): proposed design, storage
  acceptance criteria, required code changes.

Scripts are in `eval/indexing/` ([README](../../eval/indexing/README.md)); raw JSON reports are in
`eval/local/indexing/` (git-ignored). **Production code was not changed.**

**Labels:** **[M]** measured here · **[C]** source code · **[P]** platform/documentation · **[H]** hypothesis ·
**[R]** recommendation.

## 0. Environment and status of every experiment

- **Machine:**
  - Lenovo laptop, 13th Gen Intel i5-13450HX, 16 logical CPUs, 23.7 GB RAM (5.7 GB available at the start of
    the first run, with other applications open);
  - SK Hynix NVMe SSD, one NTFS volume (C:);
  - Windows 11 10.0.26300, Defender real-time protection on, Balanced power plan, not elevated, Developer
    Mode off, `LongPathsEnabled = 0`.
- **Software:** Python 3.12.10, SQLite 3.49.1, LanceDB 0.37.1, PyArrow 25.0.1, sentence-transformers 5.7.0,
  torch 2.13.0+cpu (10 threads), all-MiniLM-L6-v2 from the local cache (offline).
- **Cache state:** warm file cache unless stated; cold cache not measured (needs a reboot).

| Experiment | Status | Section |
|---|---|---|
| Code audit, ten points | completed | S0_AUDIT.md |
| NTFS identity matrix | completed, with platform gaps | §1 |
| Newer-schema refusal (downgrade enforcement) | completed | §6 |
| End-to-end, small realistic corpus (310 documents) | completed, 3 runs | §2 |
| End-to-end, large mixed tree (≈ 80k entries) | **failed: filled the disk**; not repeated (owner instruction) | §2.3 |
| Storage write amplification (3 variants × 1,500 documents) | completed | S0_STORAGE_INVESTIGATION.md |
| FTS with unindexed rows | completed | S0_STORAGE_INVESTIGATION.md §5 |
| Derived-store scale (10k / 50k / 100k documents) | completed | §5 |
| Catalogue scale (10k / 100k / 1M rows × 3 distributions) | completed | §4 |
| Discovery, unchanged rewalk, resume (100k tree, 100k single folder) | completed | §3 |
| Freshness under controlled changes | completed | §8 |
| SQLite runtime risk | investigated (no reproduction attempted) | §7 |
| Cross-volume moves, removable media, non-NTFS, drive-letter reassignment | **blocked**: one volume; VHD creation needs administrator rights | §1 |
| Symbolic links, per-folder case sensitivity | **blocked**: Developer Mode off; `fsutil setCaseSensitiveInfo` failed without the WSL feature or elevation | §1 |
| Cloud-placeholder transitions | **blocked**: no disposable sync root; the owner's OneDrive deliberately untouched | §1 |
| Real process-kill matrix (review §7.1) | **not in S0**: belongs to S1/S2 gates | — |
| 8 GB / 16 GB hardware | **blocked**: no such machine | — |
| Real editor saves (Word, VS Code) | not run: no GUI automation; equivalent API patterns tested | §1 |

## 1. NTFS identity capability matrix [M]

`identity_matrix.py`; Syami's adapter (`scanner.file_identity` over `os.stat`) compared with a native
`FILE_ID_INFO` diagnostic, on real NTFS.

**Storage width:**
- the adapter value is `"<st_dev hex>:<st_ino hex>"`, with `st_dev` = 64-bit volume serial
  (= `FILE_ID_INFO.VolumeSerialNumber`) and `st_ino` = 128-bit `FileId`;
- on NTFS the high 64 bits are zero and the low 64 bits are the 48-bit MFT record plus a 16-bit sequence
  number;
- stored as TEXT: **lossless, no change needed**.

| Operation | Variant | Result |
|---|---|---|
| Rename | same folder · case-only · 389-character path via `\\?\` | identity kept in all three |
| Rename | plain-path access to that long path | `FileNotFoundError` (WinError 3): **Syami's scanner cannot see paths over 260 characters on this machine** |
| Same-volume move | across folders · whole folder renamed | file and folder identity kept |
| Copy | `shutil.copy2` (same bytes, same mtime) | new identity; equal SHA-256 and mtime, so **bytes and metadata cannot distinguish a copy; identity can** |
| Hard link | both present | same identity on both paths, link count 2 |
| Hard link | link added, original deleted | survivor keeps the identity: **indistinguishable from a rename** |
| Delete and recreate | same path, same size, mtime restored | **new identity**, while size and mtime are identical and the bytes differ |
| Delete and recreate | 3,000 cycles at one path | 3,000 distinct identities, no full-value reuse; NTFS reused **2 MFT records** with up to 2,445 sequence numbers each (wrap at 65,536 is possible in principle) |
| Atomic save | `os.replace` of a temp file (MoveFileEx) | **identity changes at the same path** |
| Atomic save | `ReplaceFileW` | **identity changes at the same path** |
| Atomic save | in-place truncate and rewrite | identity kept |
| Atomic save | delete original, rename temp | identity changes |
| Unreadable | read denied on the file (ACL) | `stat` OK, read `PermissionError` |
| Unreadable | listing denied on the parent | listing `PermissionError` (5); `stat` of an existing child OK; **`stat` of a missing child returns `FileNotFoundError`** |
| Unreadable | sharing violation | `stat` OK, read `PermissionError` |
| Volume | the same file through `subst Q:` | identity equal: the drive letter is not part of identity |
| Folder replacement | folder deleted and recreated at the same path | new folder identity |
| Junction | created without privilege | scanner skips it (Part B: `links_skipped = 1`) |
| Case sensitivity | `fsutil … setCaseSensitiveInfo` | failed: **blocked** |

**Part B, today's scan on the same operations [M]:**
- rename in scope → move (identity kept);
- move between two scopes → **delete + new document**;
- copy → new;
- hard link → new row with the same `file_id` as the original;
- deleted and recreated with the same size and mtime → **`unchanged`**: its `file_id` changed, its content
  was not invalidated;
- junction → skipped.

**S0 conclusion for identity [R], from review §3.3's three options: enable with conservative exclusions.**
- Use volume-qualified identity to transfer a document between paths only when:
  - the identity is unique among live and held rows;
  - the old path is confirmed absent by a successful listing of its parent (never `stat` alone, given the
    measured denied-parent result);
  - neither side is a hard link with another live alias;
  - the volume serial matches.
- An identity change at an unchanged path (atomic saves, delete and recreate) **must count as a change**.
- Cross-volume transfer stays disabled (untestable here, and a hash match is not identity proof).
- Failing to verify any condition means separate rows (extra processing, never wrong data).

## 2. End-to-end baseline, current implementation

### 2.1 Small realistic corpus [M]

310 documents: 105 PDF, 62 DOCX, 61 PPTX, 42 TXT, 40 MD; 4.2 MB. Three runs; values given as min–max:

| Measure | Result |
|---|---|
| Total time to fully indexed (scan + process + reconcile) | 61.5–62.4 s |
| Discovery (scan session) | 0.4 s |
| First SQLite publication after workspace acceptance | **6.3–7.4 s** |
| First content-searchable result, independent reader process | **14.0–15.0 s** (the first known-query document's own publication was 13.3–14.2 s) |
| Known queries found (early / nested / spread / late) | 21–22 / 14–15 / 17–46 / 59–60 s |
| Reader lag behind each document's publication | **0.12–0.75 s** (the independent process does see new rows) |
| Hash passes per document (indexing process) | **2** (620 opens for 310 files; extraction reads in the child on top) |
| Extraction p95 (per format) | PDF 7 ms, DOCX 14 ms, PPTX 15 ms, TXT/MD 1 ms; max 0.44 s (PDF) |
| Embedding | 55–60 texts/s overall; first call 6.5–7.7 s (model load) |
| Stage time | scanning 0.5 s, processing 58–59 s, reconciling 0.8–1.0 s |
| Indexing process tree (parent + extraction child) | peak private **1.86 GB**, working set 0.67 GB, CPU 419–430 s (≈ 7 cores average), read 483–493 MB, write 24 MB |
| Independent reader process | peak private **1.54 GB** (loads MiniLM for queries) |
| Reader search latency, during indexing | p50 69–71 ms, p95 97–101 ms, p99 0.22–0.25 s |
| Reader search latency, idle | p50 54–57 ms, p95 79–93 ms, p99 0.09–0.11 s |
| Pause request → paused (24 samples, all while processing) | p50 0.9 s, max **2.59 s** |
| Storage after the run | SQLite 0.62 MB; LanceDB 18 MB in 654 data files and 1,301 manifests |

**Interpretation:**
- Processing time is dominated by per-document publication: extraction and embedding total about 15 s of the
  58 s, and S0_STORAGE_INVESTIGATION.md §3 measured 133 ms per document of LanceDB writes.
- Content becomes searchable only after the scan completes (§3 of the audit). On this corpus the scan took
  0.4 s, so the barrier is invisible here; on a large root it is the whole scan (§3).

### 2.2 First useful search

- On the small corpus, the first known content query was answered at 14–15 s and the last at about 60 s.
  Order follows processing order (folder walk order), with an active-workspace preference.
- No priority mechanism exists for discovery, so a nested folder's files wait for their turn in the walk.

### 2.3 Large mixed tree [M], failed

Fixture: 81,312 files (≈ 8,950 supported, 48,000 unsupported, 7,000 in excluded folders), 0.67 GB.

- Scan: about 145 s.
- After about 7,800 documents, the scratch LanceDB was **62.6 GB**; free space fell from about 69 GB to
  1.15 GB.
- 850 documents failed with "not enough space on the disk"; processing then stalled for over 20 minutes.
- The run was stopped and its data deleted; free space recovered to 69.8 GB. Root cause:
  S0_STORAGE_INVESTIGATION.md.
- **Measured before failure:** discovery about 145 s for 81k entries; processing about 0.8 documents/s
  overall, slowing as the store grew. These are not baseline figures for a healthy write path.

## 3. Discovery, unchanged rewalk and resume [M]

`rewalk_resume.py`, scan only (`index_directory`), warm cache:

| Measure | 100k-file tree (all supported, tiny) | 100k-entry single folder (10 % supported) |
|---|---|---|
| Enumeration only (`scan_directory`) | 1.45 s | 1.18 s |
| First scan, complete | 77.0 s (100k hashes; ≈ 1,300 files/s) | 15.7 s (10k hashes) |
| Unchanged rewalk | **8.3 s** (12,100 files/s); 0 hashes; 100k rows rewritten (`last_seen_scan_id`) | 7.6 s (13,100 files/s) |
| Repeated 30-second sessions on a fresh catalogue | session 1 inserted 39,000 rows (first scan); **sessions 2–5 each walked 39,000 unchanged rows, hashed about 40,000 new files and discarded them; rows stayed at 39,000** | completed in session 1 (19 s) |
| One uninterrupted scan afterwards | 44.4 s, 61,000 new | — |

- **Reproduces the real-workspace stall** (audit §2): once a scope has rows, a scan that cannot finish in one
  session adds nothing, however many sessions run.
- **Antivirus first-touch effect:** hashing freshly written files in a separate pass cost about 11 ms per file
  (1,104 s for 100k), against about 0.8 ms per file in the scan that followed. The first read of a newly
  created file is dominated by an on-access scan (Defender real-time on) [H]. This invalidates the intended
  cost split; it is reported as an observation, not as hashing cost.
- **Large single folder:** listing 100k entries took 1.2 s; a single folder of this size is not a bottleneck
  on this machine. Restart-by-relisting is affordable at this size [M].

## 4. Catalogue scale [M]

`scale_catalogue.py`; synthetic rows on the real schema; real functions:

| Rows | Distribution | Claim (10) p50 / p95 | Workspace count, nested / whole | Folder-prefix query | `/status` | `queue_outdated` | DB size |
|---:|---|---:|---:|---:|---:|---:|---:|
| 10k | all pending | 17.9 / 20.7 ms | 4.1 / 4.2 ms | 3.8 ms | 20 ms | 13 ms | 5 MB |
| 10k | ready-heavy | 10.4 / 17.9 | 4.2 / 4.2 | 4.1 | 17 | 96 | 5 |
| 100k | all pending | 88.1 / 91.9 | 29.1 / 28.9 | 25.5 | 157 | 117 | 47 |
| 100k | ready-heavy | 23.9 / 26.6 | 30.4 / 30.4 | 26.6 | 142 | 880 | 49 |
| 100k | changed-heavy | 55.1 / 59.9 | 30.0 / 30.8 | 27.3 | 150 | 707 | 49 |
| 1M | all pending | **803.5 / 815.4** | 276 / 275 | 239 | **1,496** | 1,162 | 472 |
| 1M | ready-heavy | 146.5 / 344.1 | 285 / 285 | 253 | 1,436 | **9,326** | 495 |
| 1M | changed-heavy | 466.0 / 672.5 | 285 / 285 | 253 | 1,473 | 7,005 | 493 |

- **[M] Claim plan:**
  `SCAN documents · CORRELATED SCALAR SUBQUERY · USE TEMP B-TREE FOR ORDER BY`. Every claim scans and sorts
  the whole table: ≈ 80 ms of overhead per claimed document at 1M pending.
- Workspace filters and folder-prefix queries are full scans (≈ 0.28 µs per row).
- `/status` scans several times.
- The image-pending query stayed at 1.4 ms (index-backed).
- `queue_outdated` at 1M: **the synthetic completed rows had no recorded pipeline, so 600k–950k rows were
  queued**. That is the cost of a pipeline-version bump, not of an ordinary cycle (ordinary cycles queue
  nothing and cost a full scan, ≈ 1.2 s).
- The process's private memory did not grow with catalogue size (≈ 730 MB, mostly imports).
- **Catalogue storage:** ≈ **0.5 KB per row** at scale.

## 5. Derived-store scale [M]

`scale_store.py`; LanceDB in Syami's schema, bulk-loaded and compacted, 5 chunks per document, about
400-character chunks; matching SQLite:

| Documents / chunks | LanceDB | `version_summary` | Full `reconcile()` | Vector search p50 / p95 | FTS p50 / p95 |
|---|---:|---:|---:|---:|---:|
| 10k / 50k | 96 MB | 0.11 s, +26 MB | 0.27 s, +34 MB | 41 / 44 ms | 5.9 / 6.7 ms |
| 50k / 250k | 480 MB | 0.58 s, +156 MB | 1.13 s, +180 MB | 157 / 169 ms | 7.7 / 8.1 ms |
| 100k / 500k | 960 MB | 1.12 s, +264 MB | 2.37 s, **+493 MB** | **297 / 327 ms** | 9.0 / 10.1 ms |

- Reconcile memory is linear in the index (≈ 1 KB per chunk row): **it must be paged** before it moves onto
  the startup path (review §2.7, S2).
- **Exact vector search is linear** in chunks (≈ 0.6 µs per chunk). Syami creates no vector index [C]
  (`lancedb_store.py:154` creates only FTS). At about 5M chunks this extrapolates to about 3 s [H]. This is a
  search-scaling limit for S8, separate from storage.

## 6. Compatibility enforcement [M]

`compat_check.py`; `user_version` raised above the supported version:

- `init_db`, `/status`, the active store, `reconcile`, scan, session start, `syami search`, `syami models` and
  `syami.cmd models` all **refused and left the database byte-identical**.
- A bare `get_connection` (not an entry point) opens it.
- The refusal exists since `232785a` and is in the published `07da54b`.
- **Consequence:** every stage that changes the meaning of stored data must bump `user_version`. That alone
  makes older binaries refuse the catalogue.

## 7. SQLite runtime risk (Work Package 3)

- **[M] Runtime:**
  - the only SQLite in use is Python's `DLLs\sqlite3.dll` + `_sqlite3.pyd`, **3.49.1**;
  - no other SQLite runtime exists in the virtual environment (LanceDB is native Rust and does not use
    SQLite);
  - compile options: `THREADSAFE=1`, `DEFAULT_WAL_AUTOCHECKPOINT=1000`, `DEFAULT_SYNCHRONOUS=2`, FTS5 enabled.
- **[C] Usage:**
  - WAL mode is set by `init_db` and persists in the file (`db.py:38`);
  - no code calls `wal_checkpoint`, so every connection that commits may auto-checkpoint at 1,000 pages;
  - connections are opened per operation (55 call sites);
  - the task journal uses `synchronous = FULL` (`tasks/journal.py:96`).
- **[P] sqlite.org/wal.html §11:**
  - the WAL-reset bug is "likely present" in 3.7.0–3.51.2;
  - it is fixed in 3.51.3, with backports in 3.50.7 and 3.44.6;
  - it needs two or more connections writing or checkpointing at the same instant;
  - the page describes it as a rare race with tight timing and "not an emergency".
- **Exposure [C]:**
  - within a session, the lane thread and the interactive turn open separate connections that can commit and
    auto-checkpoint concurrently;
  - a second window or `syami search` adds another process.
  - So the trigger conditions are possible. **Not reproduced; neither presence nor absence is claimed.**
- **Interpreters on this machine [M]:** Python 3.12.10 bundles 3.49.1; Python 3.13.15 bundles **3.50.4**,
  also inside the affected range. The CPython changelogs available did not confirm a Windows build bundling
  ≥ 3.50.7 [P, inconclusive].
- **[R] Recommendations:**
  1. **Runtime:** move Syami to an interpreter whose bundled SQLite is ≥ 3.51.3 (or 3.50.7), verified with
     `sqlite3.sqlite_version` before adoption. This is a platform change and a download, so it needs owner
     approval.
     - A `pysqlite3`-style wheel is the alternative, but it is a new dependency with its own licence and
       maintenance review.
     - Do not replace `sqlite3.dll` inside a Python installation by hand.
  2. **Checkpoint discipline in S1:**
     - with one indexing owner, set `PRAGMA wal_autocheckpoint = 0` on non-owner connections;
     - run checkpoints (`PASSIVE`) only from the owner's maintenance step, at a single point.
     - This removes concurrent checkpointers, one precondition of the race, without a dependency.
  3. **Targeted regression test:** a multi-process stress test (several writers and readers, forced
     checkpoints, `PRAGMA integrity_check` and row-count invariants afterwards). It detects corruption if it
     happens; it cannot prove absence, because the race needs a test-only hook to reproduce reliably [P].
  4. Keep transactions short (already the case) and never hold a transaction across model or parser work.

## 8. Freshness under controlled changes [M]

`freshness_churn.py`, small corpus, the real lane and model, the product search path:

| Case | Result |
|---|---|
| A: file edited, **no trigger**, 90 s wait | **old content still returned as current**; new content not found. The lane rescans only at start, on `/scan` or folder changes, and every 30 minutes [C]. |
| B: edit, then `/scan` | invalidation after **0.42 s**; new content searchable after **0.48 s** |
| C: delete, then `/scan` | no longer returned after **1.04 s** |
| D: same size, same mtime, different bytes, then `/scan` | **old content still returned after the scan.** Undetectable by the size/mtime fast path; the identity change at the path is also ignored today (§1) |
| E: edited while Syami was closed, then restart | invalidated **0.49 s** after restart; new content after **1.31 s** |

**Interpretation:**
- These latencies are for a 310-file root whose whole scan takes about 0.4 s.
- On a large root, invalidation waits until the walk reaches the file. A deletion waits for a **complete**
  scan, which a short session may never reach (§3).
- Between observations, stale content is admitted as current (A).
- The size/mtime fast path cannot see same-size, same-mtime edits (D). Treating an identity change as a
  change would catch the atomic-save and recreate forms of D, but not an in-place rewrite that restores the
  mtime.
- Freshness should be reported as observation age plus backlog, not promised as a bound (review §2.8).

## 9. Provisional budgets for the tested machine [R from M]

These are the initial values S1–S7 should start from, derived from measured tails. S8 retunes them.

| Budget | Value | Basis |
|---|---|---|
| Discovery slice | ≤ 0.5 s or 500 entries (unchanged: the existing `BATCH_SECONDS` / `BATCH_ENTRIES`) | unchanged rewalk 12k files/s; first-scan hashing 1.3k files/s; tails are the hashing of one large file, bounded later by metadata-first discovery (S5) |
| Processing claim batch | ≤ 4 documents or 1 s of work, checked between documents | pause latency up to 2.59 s with 10-document batches; per-document processing ≈ 190 ms average including the current publication |
| Embedding batch | ≤ 32 texts per call (≈ 0.5 s at 55–60 texts/s) | the measured max call (6.5–7.7 s) was the model's first load |
| Publication micro-batch | B = 64 documents / R = 2,000 rows / S = 16 MB / T = 2 s; first result published at once | storage proposal §3 |
| Maintenance page | ≤ 50k documents per `version_summary` page (≈ 25 MB) | +264 MB per 100k documents [M] |
| Compaction / FTS fold | F = 32 batches since the last compaction; U = 5,000 unindexed rows; cleanup retention r = minutes | storage proposal §4–5 |
| Resource envelope | indexing tree ≈ 1.9 GB private; plus ≈ 1.5 GB per additional search process; ≈ 7 cores busy while processing | §2.1 |
| Interactive latency | search p95 ≤ 150 ms during indexing up to 100k chunks; pause ≤ 1 s p95 | measured busy p95 ≈ 100 ms on the small store; vector search grows with chunks (§5) |
| Claim at scale | ≤ 20 ms per claim at 1M rows, needing an index or priority materialisation (S7/S8) | 800 ms full-scan claim at 1M pending [M] |
| Disk | floor max(5 GB, 5 %) (owner); maintenance reserve 1.1 × (table + FTS) | storage proposal §6 |

A universal "time to index" promise is not supported by these data. Estimates must come from the measured
per-stage rates on the user's own machine (review §2.1).

## 10. S0 recommendation and unresolved decisions

**Recommendation:**
1. **Stop using the current release on large real folders** until the storage Group 0 changes exist (proposal
   §11–12). The as-shipped write path grows storage with the square of the data and does not reclaim it
   during indexing [M].
2. **Adopt the review's S1–S8 sequence**, with the storage changes integrated:
   - Group 0 before or with S1;
   - batched publication (Group 1) in S1;
   - bounded maintenance and paged reconcile (Group 2) in S2.
3. **Identity:** enable transfer only under the conservative conditions in §1; treat an identity change at a
   path as a change.
4. **Keep LanceDB and SQLite.** Plan an ANN-index evaluation in S8 for exact-search latency at scale.

**Decisions needed from the owner:**

| Decision | Options | Evidence |
|---|---|---|
| Approve storage Group 0 as the first production change | approve / fold into S1 | §2.3, storage investigation |
| Disk floor and reserve values | e.g. max(5 GB, 5 %) | proposal §6 (product choice) |
| SQLite runtime | newer interpreter (download) / pysqlite3 wheel (dependency) / checkpoint discipline only | §7 |
| Long paths | support `\\?\` paths in the scanner, or document the 260-character limit | §1 |
| Documentation corrections | SETUP.md, TECHNICAL_OVERVIEW.md, ARCHITECTURE.md statements | audit §8 |
| The owner's real index | keep, or rebuild once the new write path exists | it holds 9,178 rows and an empty LanceDB folder; no storage risk today because nothing was ever published |

**Unresolved risks:** cross-volume and removable-media identity (untested); cloud-placeholder transitions
(untested); compaction behaviour above LanceDB's target fragment size (E-1); FTS at millions of rows (E-3);
cleanup-versus-reader safety (E-2); 8 GB machines; power-loss durability (out of scope for process-kill
tests).
