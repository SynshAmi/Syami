# E19: Recycle Bin safety-margin experiment (P-013, D-087)

**Status: run 2026-12-06 (third attempt): valid, P-013 supported (exit code 0); decision D-106 in `docs/results.md`, recycling enabled on NTFS fixed drives only.** Capacity C = 160,432,128 bytes, P-013 = 50 MiB; 30/30 calls; no eviction or permanent deletion at any margin down to 0; accounting error 0; A+ and B+ detected 3/3; host bin unchanged. Reduced protocol (owner direction 2026-12-05); harness corrected after the owner's review (2026-12-05) and after two failed attempts (2026-12-06: ctypes signatures; deferred eviction, rule 0). It replaces the earlier five-volume, ~180-case design, which was disproportionate. The run needs an elevated attach and detach of a disposable VHDX (the owner runs those two scripts).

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

**Recorded for every call:** `SHQueryRecycleBinW` (bytes, count) before and after; every `$I` record before and after (original path, size, and whether its `$R` data exists); whether the source still exists; the shell's reported bin item (recorded only).

**Starting state, verified before every measured call** (`protocol.check_start`): A and A+ start from an empty bin; B and B+ from exactly the four prefill markers, each a complete `$I`/`$R` pair, no other record, and occupancy within 5 % (at least 1 MB) of the target. Otherwise the run aborts; no call is measured on an invalid start.

**Outcomes, from filesystem state only (never API return codes):**
- **eviction (loss):** a marker's complete `$I`/`$R` pair present before the call is missing or incomplete after it (an `$I` without its `$R` counts as lost);
- **permanent deletion:** the source is gone **and** no complete `$I`/`$R` pair holds it (an `$I` record alone is not a successful recycle);
- **accounting error:** E = |bin byte delta − the item's logical size|, for clean calls.

**Positive controls:** A+ passes only if the source is gone and no new record names it; B+ passes only if an older marker's pair disappeared. If either fails in any repetition, the run proves nothing.

**Pre-registered verdict** (`protocol.verdict`):
0. **Deferred eviction (found in run 2, 2026-12-06):** Windows evicts older items seconds *after* the recycle call returns. The "after" state is therefore read once the bin listing has been unchanged for 10 s (at most 120 s, else the run aborts), and any item found missing later, at clean-up, is a late loss that makes the run INVALID (never ignored).
1. Valid only if no late loss occurred, and every planned call ran exactly once in each of the 3 repetitions (10 cases × 3), every positive control passed in every repetition, and the host C: bin's size and count are unchanged. A partial or malformed run is invalid and cannot support P-013.
2. **P-013 is supported** if no call at P-013 or at the step below it (10 MB) evicted or deleted anything, and the largest accounting error is below 10 MB.
3. Otherwise not supported: recycling and cross-drive moves stay off; nothing else is blocked.

**Decision after the run:** if supported, the owner may approve P-013 for NTFS fixed drives; then `RECYCLING_ENABLED = True` (`application/tasks/planning.py`), the post-check is extended to compare sizes as well as counts, and the capability prompt is corrected. Results are recorded in `results.md` with the tested environment and these limits.

## 3. Isolation

- The disk is resolved from the VHDX file path and re-verified before every partition and format; disk 0, boot and system disks are refused; disk/partition/volume snapshots are taken before setup and after teardown.
- The runner checks `Guard` (`spikes/m1/xdrive/volguard.py`) before every path it creates, recycles, restores or deletes: only `X:\syami_e19_x\` and that volume's own `$Recycle.Bin\<SID>\`, with the letter still resolving to the recorded volume on the recorded test disk.
- It creates only `*.syami-e19` marker files. It empties the test bin only by restoring and deleting its own records and aborts on any other record. It never calls `SHEmptyRecycleBin`.
- The host C: bin is only read (size and count), before and after. If it changed, the verdict is INVALID (it may be another program's activity, but the result cannot be accepted); the runner never restores or modifies it.
- No registry writes. Windows creates the test volume's per-user `BitBucket\Volume\{GUID}` key on first use; the runner deletes it if it did not exist before.

## 4. What the owner runs

Elevation is needed only to create/attach and to detach/delete the VHDX; the experiment runs unelevated. Every window starts in the repository folder: `cd "C:\1st year learning programs\AI File Management\Syami"`.

1. **Normal PowerShell:** `New-Item -ItemType Directory "$env:TEMP\syami_e19_vhd"` (must be new and empty).
2. **Elevated PowerShell** (same Windows account):
   `powershell -NoProfile -ExecutionPolicy Bypass -File .\spikes\e19_margin\vhd_setup_e19.ps1 -Root "$env:TEMP\syami_e19_vhd"`
   Expect `SETUP OK disk=<n> guid=<…> letters=P` (n is never 0). Close this window.
3. **Normal PowerShell:**
   `.\.venv\Scripts\python.exe .\spikes\e19_margin\run_e19_margin.py "$env:TEMP\syami_e19_vhd\identity.json"; "exit code: $LASTEXITCODE"`
   Takes roughly 5–15 minutes. Exit code 0 = valid, P-013 supported; 1 = valid, not supported; 2 = invalid (the reason is printed); 3 = aborted (nothing outside the test volume was touched).
4. **Elevated PowerShell:**
   `powershell -NoProfile -ExecutionPolicy Bypass -File .\spikes\e19_margin\vhd_teardown_e19.ps1 -Root "$env:TEMP\syami_e19_vhd"`
   Expect `DETACHED`, `VHDX DELETED: True`, `TEARDOWN OK`.
5. Give the session the console output; it reads `e19_summary.json`, `e19_calls.jsonl` and compares `after_teardown.json` with the `before` snapshot in `identity.json`.

**If something fails:**
- Setup refuses before changing anything (folder not empty, < 8 GB free, no free letter): fix that and rerun step 2 with a new empty folder.
- Setup fails after creating the VHDX (`SETUP FAILED`, then `RECOVERY: …` and `Next: run vhd_teardown_e19.ps1`): run step 4. Without `identity.json` it runs in recovery mode, identifies the disk from the VHDX path alone (path, file-backed bus, 4 GB, never disk 0/boot/system), detaches it and deletes only that file. If it prints `RECOVERY FAILED` or `TEARDOWN FAILED`, stop and send the output; do not detach or delete disks by number in Disk Management.
- The runner aborts or reports invalid: run step 4 anyway, then send the output.

**Tested by the 2026-12-06 run:** the elevated setup and teardown (teardown left the disks and volumes as in the pre-setup snapshot).
