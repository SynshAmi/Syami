# E19: Recycle Bin safety-margin experiment (P-013, D-087)

**Status: proposed protocol, awaiting the owner's review. Not run.** Written 2026-12-05. The run needs an elevated attach and detach of a disposable VHDX, which the implementation session did not have (Medium integrity).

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
- A dedicated VHDX created by `spikes/m1/xdrive/vhd_setup.ps1` (owner runs it **elevated**), identified from its file path, with an identity guard (`volguard.py`) checked before every destructive call.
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
- **C. Batch:** k = 5 items recycled one per call totalling C − m.
- **D. Accounting:** a folder of 2,000 × 1 KB files and a single file of the same logical size: record the `SHQueryRecycleBinW` delta against the logical and the allocated size.
- **Repetition:** every case R = 5 times per configuration.

**Recorded per call:** `SHQueryRecycleBinW` before and after (bytes, count); the `$I`/`$R` listing before and after; the `PostDeleteItem` result and bin path; whether the source still exists; the logical and allocated sizes.

**Outcomes:**
- **eviction:** any older marker missing after a call;
- **permanent deletion:** source gone with no bin item;
- **accounting error:** the bin's size delta minus the item's logical size.

**Pre-registered decision rule:**
1. The run is valid only if every positive control behaves as expected (an eviction and a permanent deletion were each observed and detected). Otherwise it proves nothing, and P-013 stays provisional.
2. For each configuration, m\* = the smallest tested margin such that every case at m ≥ m\* had **0 evictions and 0 permanent deletions in all R repetitions**, and the largest accounting error seen is below m\*.
3. Recommended margin = max over configurations of the next grid step above m\*, so there is one step of headroom. It is expressed as a fraction of capacity, with a floor in bytes if small volumes need it.
4. If any configuration shows an eviction at m = 10 % of C, or accounting errors that are unbounded across repetitions, **no defensible margin exists for that configuration**: recommend refusing recycling on that volume type.
5. Whatever the result, the pre-check is not claimed to guarantee preservation (D-087). The post-check (extended to compare sizes as well as counts) stays.

**Not covered even after a successful run:** separate physical disks; removable, network and OneDrive locations (refused by drive type today); Storage Sense; other users' bins on the same volume; races with other programs; future Windows versions changing the undocumented settings location or the eviction order.

## 3. What the owner needs to decide or do

1. Approve or amend this protocol: configurations, margin grid, R, and the decision rule.
2. Run `vhd_setup.ps1` elevated (it creates `%TEMP%\syami_m1_vhd\…`, a VHDX of 10 GB maximum), and later the elevated teardown. The configuration list above needs the setup script extended to five volumes; that change would be reviewed before the run.
3. P-013 stays **provisional** until the result is reviewed.
