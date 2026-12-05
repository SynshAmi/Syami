# E19: Recycle Bin safety-margin experiment (P-013, D-087)

**Status: protocol agreed by the owner with five amendments (2026-12-05); harness prepared (`spikes/e19_margin/`); not run.** Written 2026-12-05. The run needs an elevated attach and detach of a disposable VHDX, which the implementation session did not have (Medium integrity).

## 1. Audit: what exists and what it proves

**Implementation** (`infrastructure/filesystem/recycle_bin.py`, `WindowsRecycleBin`):
- Pre-check per drive: refuse non-fixed drives, `NukeOnDelete = 1`, the `NoRecycleFiles` policy, and an unreadable capacity (the per-volume `MaxCapacity` key, or the `RecycleBinSize` policy). Read the current bin size with `SHQueryRecycleBinW`. Refuse if the largest item > capacity − margin, or current + batch + margin > capacity. Margin = max(5 % of capacity, 50 MB) (P-013).
- Before each call the check runs again for that item. One item per call.
- Post-check: a bin item must be reported and the path gone; the bin's **item count** must grow by exactly one, else the task stops ("Windows may have removed older items").

**What is proven:**
- The decision logic, given the inputs (stubbed tests, eight cases, `test_tasks_e19.py`).
- The full engine against a capacity-modelling double.
- One real round trip of a tiny file on C: (recycle, `$I`-validated restore).
- M1 round 2, on one 1.5 GB NTFS VHDX volume (capacity 153 MB): recycling 100 MB into a bin holding 60 MB (162 MB total) evicted the two oldest items; a 169 MB item was deleted permanently although announced as recyclable. `MaxCapacity` matched Windows' default formula on two volumes.

**What is not proven:**
1. **Any margin value.** No run measured behaviour between "comfortably below" and "over" capacity. 5 % / 50 MB is the M1 analysis's guess.
2. **Which size Windows counts.** The pre-check adds logical sizes (a folder's files summed). Whether Windows' eviction threshold uses logical size, allocated size (clusters), or adds per-item overhead (`$I` records, folder entries) is unmeasured. A folder of many small files could be much larger on disk than logically.
3. **Whether eviction begins exactly at capacity, or earlier.**
4. **Other configurations:** larger volumes, other cluster sizes, exFAT (the bin existed there in M1, eviction untested), a custom `MaxCapacity`, the policy overrides.
5. **Detection completeness.** The post-check compares item counts, not sizes: an eviction coinciding with another program recycling would be missed or misattributed.
6. **Races** (another program recycling between the check and the call): inherent, never removable; only detectable afterwards.

## 2. Proposed protocol

**Safety (unchanged from M1 round 2):**
- A dedicated VHDX created by `spikes/e19_margin/vhd_setup_e19.ps1` (adapted from M1's `vhd_setup.ps1`; owner runs it **elevated**), identified from its file path, with an identity guard (`volguard.py`) checked before every destructive call.
- Only marker files created on the test volumes. The C: Recycle Bin is read (count and size) before and after, never written.
- Per-volume registry keys created by Windows (and any `MaxCapacity` the protocol sets) are deleted at teardown.
- Before/after disk, partition and volume snapshots are compared; `vhd_setup.ps1`'s teardown (elevated) must report the VHDX detached and deleted.
- The experiment itself runs unelevated between setup and teardown.

**Configurations (each a volume on the VHDX):**
- C1 NTFS 1.5 GB, 4 KB clusters (default capacity, ≈153 MB);
- C2 NTFS 4 GB, 4 KB clusters (≈410 MB);
- C3 NTFS 1.5 GB, 64 KB clusters (allocation overhead);
- C4 exFAT 1 GB;
- C5 NTFS 1.5 GB with `MaxCapacity` set to 50 MB (a user-shrunk bin).

**Before each case:** empty the test volume's bin by restoring-then-deleting **only Syami's own markers** on that test volume (never `SHEmptyRecycleBin`), and verify count = 0. Then pre-fill with marker items M1…Mk (known sizes, recycled oldest first, 2 s apart), so eviction can be identified by which `$I`/`$R` pairs disappear.

**Cases** (capacity C, margin under test m, as remaining room after the new item):
- **A. Single item, empty bin:** item size = C − m for m ∈ {0, 1 cluster, 1 MB, 10 MB, 2.5 %, 5 %, 10 % of C}; plus C + 1 MB (positive control: expect permanent deletion, which is detected).
- **B. Pre-filled bin:** current = 50 %, 80 %, 95 % of C; new item chosen so current + item = C − m over the same m grid; plus a total of C + 1 MB (positive control: expect eviction).
- **C. Batch:** k = 5 items recycled one per call totalling C − m. The full state (below) is recorded **after every individual call**, not only after the batch.
- **D. Accounting:** a folder of 2,000 × 1 KB files and a single file of the same logical size: record the `SHQueryRecycleBinW` delta against the logical and the allocated size.
- **Repetition:** every case R = 5 times per configuration. This is an **initial deterministic validation run**: it checks whether Windows behaves the same way every time under fixed conditions. It is not a statistical guarantee, and five clean repetitions do not bound the probability of an eviction.

**Recorded per call** (every call, including each call of a batch): `SHQueryRecycleBinW` before and after (bytes, count); the `$I`/`$R` listing before and after (each record's original path, size and deletion time); the `PostDeleteItem` result and bin path; whether the source path still exists; the logical and allocated sizes of the item.

**Outcomes** (from filesystem state, not API return codes):
- **eviction:** an older marker's `$I`/`$R` pair, present before the call, is missing after it;
- **permanent deletion:** the source path is gone **and** no `$I` record in the bin names it;
- **accounting error:** E = |`SHQueryRecycleBinW` byte delta − the item's logical size|.

**Positive controls, verified independently through the filesystem:**
- **Oversized item (case A, C + 1 MB):** passes only if the source path no longer exists *and* the bin folder holds no `$I` record naming that path (and no new `$R` item). The shell's return code and `PostDeleteItem` are recorded but never used to decide it.
- **Pre-filled overflow (case B, total C + 1 MB):** passes only if at least one older marker's `$I`/`$R` pair, listed before the call, is gone from the bin folder after it.

**Margin calculation (per configuration, then common):**
1. Grid in bytes: for a configuration with capacity C, each grid entry is converted to bytes (1 cluster = that volume's cluster size; percentages × C). The values are sorted ascending and duplicates merged. A margin m means the room left after the call, C − (bin size before + item size), is m.
2. **m\*** = the smallest grid value such that every case run at that value or above had **0 evictions and 0 permanent deletions in all R repetitions**, and the configuration's largest accounting error E is **below m\***.
3. **n** = the next grid value above m\* (one step of headroom). Report n in bytes and as a percentage of C (n / C). If m\* is the largest grid value, there is no next step: that configuration has no defensible margin (rule 4).
4. **Common recommendation:**
   - f = the largest n / C over all configurations;
   - floor = the largest n_c over the configurations where f × C_c < n_c (0 if there are none);
   - margin(C) = max(f × C, floor).

   This covers every tested configuration: each gets at least its own n. Both f and the floor are reported with the configuration that set them.

**Pre-registered decision rule:**
1. The run is valid only if every positive control passes its filesystem verification above. Otherwise it proves nothing, and P-013 stays provisional.
2. m\* and n per configuration as defined above.
3. The recommended margin is the common formula above.
4. If any configuration shows an eviction or a permanent deletion at m = 10 % of C, has no next step above m\*, or has accounting errors that keep growing across repetitions, **no defensible margin exists for that configuration**: recommend refusing recycling on that volume type.
5. Whatever the result, the pre-check is not claimed to guarantee preservation (D-087). The post-check (extended to compare sizes as well as counts) stays.

**Not covered even after a successful run:** separate physical disks; removable, network and OneDrive locations (refused by drive type today); Storage Sense; other users' bins on the same volume; races with other programs; future Windows versions changing the undocumented settings location or the eviction order.

## 3. Prepared harness, and what remains for the manual run

**Prepared (2026-12-05, nothing executed):** `spikes/e19_margin/`
- `vhd_setup_e19.ps1`: the M1 setup with the same safeguards (disk resolved from the VHDX path and re-verified before every partition and format; disk 0, boot and system disks refused; snapshots before), changed to the five volumes c1–c5, a 12 GB maximum and the `syami_e19_vhd` folder. It records each volume's allocation unit in `identity.json`.
- `vhd_teardown_e19.ps1`: the M1 teardown for `syami_e19_vhd` (GUID check, detach, verify gone, delete, after-snapshot).
- `protocol.py`: the grid, cases, outcomes from filesystem state, positive-control verification, m\*, n, the common margin and the decision rule (pure; tested in `tests/unit/test_e19_margin_harness.py`).
- `run_e19_margin.py`: the unelevated runner.
  - Safety: it checks `Guard` (M1's `volguard.py`, now with a configurable test folder `syami_e19_x`) before every path it creates, recycles, restores or deletes. It creates only `*.syami-e19` markers. It empties a test bin only by restoring and deleting its own records, and aborts on any other record. It never calls `SHEmptyRecycleBin`.
  - Host and registry: it only reads the C: bin, before and after. It writes C5's per-user `MaxCapacity` and deletes the per-volume keys it created.
  - Output: `e19_calls.jsonl` (one record per call, every batch call included) and `e19_summary.json`.
  - `--plan` lists the cases without touching anything.

**What remains (manual, in this order):**
1. Create an empty `%TEMP%\syami_e19_vhd` folder; make sure at least 20 GB are free on C: and five drive letters among P–W are free.
2. **Elevated PowerShell:** `powershell -NoProfile -ExecutionPolicy Bypass -File spikes\e19_margin\vhd_setup_e19.ps1 -Root %TEMP%\syami_e19_vhd`, and check it prints `SETUP OK`.
3. **Unelevated:** `.venv\Scripts\python spikes\e19_margin\run_e19_margin.py %TEMP%\syami_e19_vhd\identity.json`. It is long: about 180 cases × 5 repetitions, with items up to ≈410 MB on c2.
4. **Elevated:** `vhd_teardown_e19.ps1 -Root %TEMP%\syami_e19_vhd`; check `TEARDOWN OK`. Then compare `after_teardown.json` with `identity.json`'s `before` snapshot, and check `e19_summary.json` shows `host_bin_unchanged: true`.
5. Review `e19_summary.json` against the decision rule, then decide P-013 and whether recycling is re-enabled (`RECYCLING_ENABLED` in `application/tasks/planning.py`). P-013 stays **provisional** until then.

**Untested by the harness until the run:** the elevated scripts themselves (checked statically only); whether Windows honours a `MaxCapacity` written while the volume is mounted (c5's positive control shows it); the runtime on this machine.
