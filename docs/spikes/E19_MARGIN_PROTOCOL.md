# E19: Recycle Bin safety-margin experiment (P-013, D-087)

**Status: reduced protocol (owner direction 2026-12-05); harness prepared (`spikes/e19_margin/`); not run.** It replaces the earlier five-volume, ~180-case design, which was disproportionate. The run needs an elevated attach and detach of a disposable VHDX (the owner runs those two scripts).

## 1. The question

Windows has shown two failure modes (M1 round 2, on a 1.5 GB NTFS VHDX with a 153 MB bin):
- recycling into a nearly full bin **evicted** older items;
- an item larger than the bin was **deleted permanently** although announced as recyclable.

Syami refuses a recycle when the item or the batch would leave less than **P-013 = max(5 % of capacity, 50 MB)** of room, then checks after each call that the bin's item count grew by exactly one. P-013 is a guess. The experiment asks one thing: **on a normal NTFS volume, does recycling behave cleanly up to P-013, with some headroom below it?**

Not covered, and not claimed even after a successful run: other file systems and cluster sizes, custom bin sizes and policies, removable/network/OneDrive locations (refused by drive type anyway), other users' bins, races with other programs, future Windows versions. The pre-check never guarantees preservation (D-087); the post-check stays.

## 2. Protocol

**Volume:** one NTFS volume, 1.5 GB, 4 KB clusters, on a disposable 4 GB VHDX; Windows' default bin capacity C (≈153 MB).

**Margins tested** (room left after the call): 0 (at capacity), 1 MB, 10 MB, and P-013 (50 MB at this size).

**Cases** (one recycle call each):
1. **A, empty bin:** one item of size C − m, for each margin.
2. **B, partly full bin:** bin pre-filled to 50 % of C with four markers (oldest first, 2 s apart), then one item bringing it to C − m, for each margin.
3. Boundary behaviour is covered by m = 0 and 1 MB in A and B.
4. **A+, oversized-item control:** one item of C + 1 MB into an empty bin.
5. **B+, overflow control:** bin pre-filled to 80 %, then one item bringing the total to C + 1 MB.

**Repetitions:** 3 per case (30 calls). This checks that the behaviour repeats; it is not a statistical guarantee.

**Recorded for every call:** `SHQueryRecycleBinW` (bytes, count) before and after; the `$I`/`$R` listing before and after (original path, size); whether the source still exists; the shell's reported bin item (recorded only).

**Outcomes, from filesystem state only (never API return codes):**
- **eviction:** a marker's `$I`/`$R` pair present before the call is missing after it;
- **permanent deletion:** the source is gone **and** no `$I` record names it;
- **accounting error:** E = |bin byte delta − the item's logical size|, for clean calls.

**Positive controls:** A+ passes only if the source is gone and no new record names it; B+ passes only if an older marker's pair disappeared. If either fails in any repetition, the run proves nothing.

**Pre-registered verdict** (`protocol.verdict`):
1. Valid only if every positive control passed.
2. **P-013 is supported** if no call at P-013 or at the step below it (10 MB) evicted or deleted anything, and the largest accounting error is below 10 MB.
3. Otherwise not supported: recycling and cross-drive moves stay off; nothing else is blocked.

**Decision after the run:** if supported, the owner may approve P-013 for NTFS fixed drives; then `RECYCLING_ENABLED = True` (`application/tasks/planning.py`), the post-check is extended to compare sizes as well as counts, and the capability prompt is corrected. Results are recorded in `results.md` with the tested environment and these limits.

## 3. Isolation

- The disk is resolved from the VHDX file path and re-verified before every partition and format; disk 0, boot and system disks are refused; disk/partition/volume snapshots are taken before setup and after teardown.
- The runner checks `Guard` (`spikes/m1/xdrive/volguard.py`) before every path it creates, recycles, restores or deletes: only `X:\syami_e19_x\` and that volume's own `$Recycle.Bin\<SID>\`, with the letter still resolving to the recorded volume on the recorded test disk.
- It creates only `*.syami-e19` marker files. It empties the test bin only by restoring and deleting its own records and aborts on any other record. It never calls `SHEmptyRecycleBin`.
- The host C: bin is only read (size and count), before and after; the summary reports `host_bin_unchanged`.
- No registry writes. Windows creates the test volume's per-user `BitBucket\Volume\{GUID}` key on first use; the runner deletes it if it did not exist before.

## 4. What the owner runs (about 10 minutes)

Elevation is needed only to create/attach and to detach/delete the VHDX; the experiment itself runs unelevated.

1. Create an empty folder: `New-Item -ItemType Directory $env:TEMP\syami_e19_vhd`. Needs ≥ 8 GB free on C: and one free drive letter among P–W (the script checks both and refuses otherwise).
2. **Elevated PowerShell**, in the repository folder:
   `powershell -NoProfile -ExecutionPolicy Bypass -File spikes\e19_margin\vhd_setup_e19.ps1 -Root $env:TEMP\syami_e19_vhd`
   It must print `SETUP OK`.
3. **Normal (unelevated) PowerShell**, in the repository folder:
   `.venv\Scripts\python spikes\e19_margin\run_e19_margin.py $env:TEMP\syami_e19_vhd\identity.json`
   It prints the verdict and `host_bin_unchanged`.
4. **Elevated PowerShell:**
   `powershell -NoProfile -ExecutionPolicy Bypass -File spikes\e19_margin\vhd_teardown_e19.ps1 -Root $env:TEMP\syami_e19_vhd`
   It must print `TEARDOWN OK`.
5. Tell the session it is done; it reads `e19_summary.json`, compares `after_teardown.json` with the `before` snapshot in `identity.json`, and records the result.

`--plan` lists the cases without touching anything. If anything fails or aborts, run step 4 anyway.

**Untested until the run:** the elevated scripts (checked statically and derived from the M1 scripts that ran successfully in round 2); the runtime.
