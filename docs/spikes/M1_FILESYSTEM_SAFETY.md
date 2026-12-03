# M1 Spikes 1 and 3: Windows filesystem safety and operation consistency

| | |
|---|---|
| Status | Spike report, 2026-12-03, three rounds. Round 1 (§1–§10): one NTFS volume. **Round 2 (§11): cross-volume tests on a disposable VHDX, which corrected one round-1 conclusion (§11.4).** Round 3 (§12–§13): analysis for O-033 and O-031, **decided on 2026-12-04 by D-087 and D-085**. Evidence for O-024, O-025 and ASSISTANT_TASKS_MODELS §9–§11. **Decided on 2026-12-03 by D-071** (mechanism §9, Recycle Bin safety policy, journal §6–§7 with round 2's additions); the binding text is ASSISTANT_TASKS_MODELS §10–§11. Sub-question O-033 was decided on 2026-12-04 (D-087: refuse). |
| Machine | Windows 11 Home 10.0.26200, NTFS, one volume (C:), `LongPathsEnabled = 0`, Python 3.12.10 (python.org build). Round 2 added a temporary 10 GB VHDX with four volumes (§11.1), removed afterwards. |
| Code | `spikes/m1/fsops/` (Recycle Bin, rename/copy semantics), `spikes/m1/journal/` (journal, crash injection), `spikes/m1/xdrive/` (round 2: VHDX setup/teardown, identity guard, cross-volume suite, bin-capacity probe) |
| Raw results | `spikes/m1/results/recycle_spike.json`, `fsops_spike.json`, `crash_spike.json`; round 2: `xdrive_spike.json`, `bin_capacity_probe.json`, `vhd_lifecycle.json` |

All tests used disposable files in fresh `%TEMP%\syami_m1_*` folders, deleted afterwards. Items the tests sent to the Recycle Bin were restored or removed again by the scripts (checked: 0 left behind). Scenarios R5 and R6 permanently deleted two disposable 1 KB files on purpose, to demonstrate the failure mode.

---

## 1. Summary

1. **Recycling can be made refusal-safe for paths without a Recycle Bin.** `IFileOperation` with `FOFX_RECYCLEONDELETE` plus a progress sink that returns `E_ABORT` from `PreDeleteItem` when the shell says it will *not* recycle (`TSF_DELETE_RECYCLE_IF_POSSIBLE` absent) kept the file on a path with no bin (R4, a UNC path). Without that refusal, both `IFileOperation` (R5) and the widespread `SHFileOperationW(FOF_ALLOWUNDO | FOF_NOCONFIRMATION)` call (R6) **permanently deleted the file, silently, and reported success**. The common "send to Recycle Bin" call is unsafe for Syami. **Round 2 correction (§11.4):** the sink is *not* sufficient on its own. An item larger than the drive's Recycle Bin capacity is announced *with* the recycle bit and then deleted permanently. Syami also needs a capacity pre-check.
2. **The shell tells Syami exactly where the item went.** `PostDeleteItem` returns the item's Recycle Bin path (`…\$Recycle.Bin\<SID>\$R…`), so the journal can record it. Its result code is a *success* code (`0x00270008`), not `S_OK`; checks must test `SUCCEEDED`.
3. **The bin's `$I` record is written asynchronously**, about 20–25 ms after the operation returns (6 of 6 runs). Anything that looks the item up by scanning the bin must wait for it.
4. **Restore works and refuses to overwrite.** Moving the `$R` item back with a no-replace `MoveFileExW` and removing its `$I` record restored files and a nested folder exactly (R2, R3b), and refused with `ERROR_ALREADY_EXISTS` when the original path was occupied again, leaving both untouched (R8). The shell's own `undelete` verb also restored a file without UI (R9), but left an orphaned `$I` record behind and took 0.6–3.5 s.
5. **The standard library has one safe move primitive and two unsafe ones.** `os.rename` / `MoveFileExW` without `MOVEFILE_REPLACE_EXISTING` refuses to overwrite (F1, F15). `os.replace` overwrites (F2). `shutil.move` **silently overwrote an existing file** (F3) and silently moves *into* an existing folder (F3b).
6. **Windows changes names silently.** `trailing.` and `trailing ` were both created as `trailing`, so the second write overwrote the first (F7). On this build `CON.txt`, `aux` and `nul.txt` became ordinary files. Syami must validate names itself, identically on every Windows version.
7. **The proposed journal state machine survived a crash at every step.** 14 kill points across rename, copy and cross-volume move: every case recovered to a consistent, reported state with no data loss, no incomplete file under a final name, no leftover partial file, and an untouched bystander file. A batch skipped a changed source and an occupied destination and continued; undo restored the four completed moves exactly.

---

## 2. Recycle Bin results (`run_recycle_spike.py`)

| ID | Scenario | Observed |
|---|---|---|
| R1 | Recycle a local file (IFileOperation + refusing sink) | Recycled; `PreDeleteItem` flags `0x282` (recycle bit set); bin path reported by `PostDeleteItem`; bin copy identical |
| R2 | Restore by moving `$R` back (no replace) + removing `$I` | Restored, identical content, bin entry gone |
| R3/R3b | Folder with nested files | Recycled as one bin item (one `PreDeleteItem` call); restored with an identical tree |
| R4 | UNC path (`\\localhost\C$\…`, no Recycle Bin), refusing sink | Flags `0x202` (no recycle bit); sink returned `E_ABORT`; `PerformOperations` returned `0x80004004`; **file kept**. `GetAnyOperationsAborted` stays false, so the sink's own log is the reliable signal. |
| R5 | Same path, sink only observing | **Permanently deleted, no prompt** |
| R6 | Same path, `SHFileOperationW` with `FOF_ALLOWUNDO \| FOF_NOCONFIRMATION` | **Permanently deleted, return code 0** |
| R7 | File open with no sharing | Not deleted; `COPYENGINE_E_SHARING_VIOLATION_SRC` (`0x80270027`) reported per item |
| R8 | Restore while the original path is occupied | Refused (183); occupant unchanged; item still in the bin |
| R9 | Restore with the shell verb `undelete` (`Shell.Application` namespace 10) | Restored without UI; an orphaned `$I` remained (invisible in the shell, but on disk) |
| R10 | Path of 329 characters (> 260, long paths disabled) | Recycled (6 of 6 repeats in `probe_long_path.py`); `$I` stores the path with the `\\?\` prefix |

---

## 3. Rename, copy and name results (`run_fsops_spike.py`)

| ID | Scenario | Observed | Consequence |
|---|---|---|---|
| F1 | `os.rename` onto an existing file | `FileExistsError` (183); destination unchanged | The no-overwrite primitive |
| F2 | `os.replace` onto an existing file | Overwritten | Never use on user files |
| F3 | `shutil.move` onto an existing file | **Overwritten**, source removed | Never use |
| F3b | `shutil.move` onto an existing folder | Moved *into* the folder | Never use |
| F4 | Case-only rename | One rename; `Report.TXT` | Supported directly |
| F5 | Rename `b.txt` → `A.TXT` while `a.txt` exists | Refused (183) | Collision checks are case-insensitive |
| F6 | Swap two files | Three renames through a temporary name | Journal each step |
| F7 | Invalid or normalised names | `trailing.` and `trailing ` → one file `trailing` (second write overwrote the first); `CON.txt`, `aux`, `nul.txt` created as files; `a<b.txt` and `a:b.txt` rejected | Syami validates names itself (ASSISTANT_TASKS_MODELS §9) |
| F8 | Rename a file held open | `PermissionError` (32) | Skip as "in use" |
| F9 | Rename a folder with an open file inside | `PermissionError` (5); nothing moved | Folder moves are all-or-nothing on one volume |
| F10 | Move a folder into its own subfolder | Refused (5) | Validate earlier anyway |
| F11 | File id across operations | Kept by rename and move; new on copy; `copy2` keeps mtime; atomic save (temp + replace) gives a new id | Fingerprint must include the file id |
| F12 | Same-size edit with mtime restored | id, size and mtime all unchanged; hash differs | Hash where content equality matters |
| F13 | Copy → fsync → SHA-256 verify → no-replace publish | Works; 8 MiB in 0.05 s | The copy primitive |
| F14 | Copy process killed mid-copy | Final name absent; 22 MiB of 64 MiB left under `.syami-partial` | Crash never exposes a partial file under the final name |
| F16 | Cross-volume rename | **Not testable: only C: exists** | Test plan in §8 |

---

## 4. Failure-mode table

| Failure | Where | Detected by | Syami's response |
|---|---|---|---|
| Item cannot be recycled (network/UNC path, drive without a bin, bin disabled for the drive) | Recycle | Sink: `PreDeleteItem` without `TSF_DELETE_RECYCLE_IF_POSSIBLE` | Refuse; keep the item; report "cannot be sent to the Recycle Bin". Pre-check drive type to refuse before asking for approval. Only the UNC case was reproduced (R4); a disabled bin is still untested. |
| **Item larger than the drive's Recycle Bin capacity** (round 2) | Recycle | **Not by the sink**: the recycle bit is set (`0x282`) and the item is then deleted permanently (X13). Detectable before: `SHQueryRecycleBinW` + the volume's `MaxCapacity`; after: `PostDeleteItem` reports no new bin item. | Pre-check every item against the capacity and refuse before approval: "too large for the Recycle Bin on D:". A post-check that finds no bin item reports "permanently deleted by Windows", which should never happen after the pre-check. |
| **Recycling pushes older items out of the bin** (round 2) | Recycle | `SHQueryRecycleBinW` size + item size > capacity | Windows permanently removes the *oldest* bin items, which may be the user's own earlier deletions. The preview says so, and Syami asks before going ahead. |
| Shell would delete permanently without asking | Any non-refusing recycle call | — | Never use `SHFileOperationW`, `send2trash`-style helpers, or `IFileOperation` without the refusing sink (R5, R6) |
| Locked / in-use file | Move, rename, recycle, copy source | `PermissionError` 32; `0x80270027` | Skip and report; never retry blindly |
| Open file inside a folder being moved | Folder move | `PermissionError` 5 | Whole folder skipped; nothing half-moved (F9) |
| Destination exists (including case-only and normalised-name collisions) | Move, copy, rename, restore | Validation; `ERROR_ALREADY_EXISTS` from the no-replace primitive | Conflict in preview; at execution, skip as `conflict` |
| Name silently normalised by Windows | Create, rename | Syami's own validation | Reject trailing dot/space, reserved device names (with any extension), forbidden characters |
| Source changed since preview (content, size, mtime or file id) | Every operation | Fingerprint recheck; hash for copies | Skip as `changed` |
| Content changed with timestamps reset | Every operation | Only a hash detects it (F12) | Accepted limit for moves and renames (the item moved is the item the user chose); hashes used for copy verification and duplicates |
| Crash mid-copy | Copy, cross-volume move | `.syami-partial` file + journal `started` | Recovery removes Syami's partial file; source untouched |
| Crash after the copy is published, before the source is removed | Cross-volume move | Journal `verified`; both exist | `interrupted_both_exist`: reported; the user chooses finish or undo |
| Crash after recycling, before journaling it | Cross-volume move, recycle | Journal `recycle_started`; source absent | Recovery finds the item by its `$I` record (original path + time window), falling back to the content digest; marks done with the bin path, so undo still works. **Round 2: verified with a real Recycle Bin on a second volume, for a file and a folder (X11).** |
| `$I` record not yet written | Recycle lookups | Polling | Wait for it (≈25 ms observed); prefer the path from `PostDeleteItem` |
| Restore target occupied | Undo of recycle | `ERROR_ALREADY_EXISTS` | Refuse that step; item stays in the bin; report |
| Item no longer in the bin (emptied, Storage Sense, size limit) | Undo of recycle | `$R` missing | Undo impossible for that item; report |
| Path longer than 260 characters | All | — | Use `\\?\` extended paths internally; IFileOperation accepted a 329-character path |
| Disk full during copy | Copy | `OSError` errno 28 (`winerror` is `None`: it comes from the C runtime) | Remove partial; report; source untouched. **Round 2: reproduced on a 64 MB volume (X10).** A free-space pre-check refuses it before approval. |
| Destination appears between verification and publish | Copy, cross-volume move | `FileExistsError` (183) from the no-replace publish | Remove partial; the occupant is untouched; the source is not recycled (X7b, round 2) |

---

## 5. Atomicity: what Windows provides

| Case | Atomic? | Mechanism | Evidence |
|---|---|---|---|
| Same-volume rename/move of one file | **Yes** (one directory entry change) | `MoveFileExW` without replace | F1, F15, crash matrix |
| Same-volume rename/move of a folder | **Yes**, or refused as a whole | Same | F9 |
| Copy of a file | **Not atomic**; made safe by publish-after-verify | temp name → fsync → verify → no-replace rename | F13, F14 |
| Copy of a folder | Not atomic; same pattern into a temporary folder name, then one rename | copy tree → verify tree digest → one no-replace folder rename | Round 2: cross-volume folder move, success, undo and 4 crash points (X11, X12) |
| Cross-volume move | **Not atomic** | copy → verify → publish → recheck source → journal `recycle_started` → recycle | Round 1 simulated on one volume; **round 2 on two real volumes with the real Recycle Bin** (X5, X11) |
| Recycle | Atomic per item from Syami's view (the shell either recycles or reports failure) | IFileOperation + sink | R1–R10 |
| Multi-operation batch | **Not atomic** | Per-operation journal; stop on failure; report; undo | Batch test |
| Restore from the bin | Per item, no-replace | `MoveFileExW` + remove `$I` | R2, R3b, R8 |

Syami can promise: **no overwrite, no permanent deletion, no partial file under a final name, no lost data, and a precise report**. It cannot promise that a batch, a folder copy or a cross-volume move completes all-or-nothing.

---

## 6. Proposed operation state machine

```mermaid
stateDiagram-v2
    [*] --> planned: preview built
    planned --> skipped: precondition fails (changed / conflict)
    planned --> started: journaled before touching disk
    started --> done: rename / folder create succeeded
    started --> copied: data written + fsync (copy, cross-volume)
    copied --> verified: SHA-256 equal
    copied --> failed: mismatch (partial removed)
    verified --> done: published (copy)
    verified --> source_removed: source recycled (cross-volume), bin path recorded
    source_removed --> done
    started --> failed: OS error (reported)
    done --> undone: inverse applied with preconditions
    state recovery <<choice>>
    started --> recovery: crash
    copied --> recovery: crash
    verified --> recovery: crash
    recovery --> done: filesystem shows it completed
    recovery --> not_done: source intact, destination absent (partial removed)
    recovery --> interrupted_both_exist: cross-volume copy published, source still present
    recovery --> anomaly: neither state matches (reported, nothing touched)
```

Recovery never continues a destructive step. `interrupted_both_exist` waits for the user to choose "finish (recycle the source)" or "undo (recycle the copy)".

---

## 7. Journal requirements

1. **Durable before acting.** The `started` state is committed (SQLite WAL, `synchronous = FULL`) before the filesystem is touched. Measured cost: 0.95 ms per journaled rename vs 0.17 ms bare (300 renames), so about 1 s per 1,000 operations.
2. **Per operation:** kind; source and destination (full paths); the source fingerprint at preview (volume serial, file id, size, mtime); the source SHA-256 for copies; the temporary name used; the Recycle Bin path when recycled; state; detail; timestamps; task id and sequence.
3. **Per task:** the approved plan and its hash, approval time, outcome summary.
4. **Recycle:** journal `recycle_started` with the original path *before* the call, and the bin path from `PostDeleteItem` after, so a crash between the two can be resolved by a bounded `$I` scan (original path + time window).
5. **Recovery at start-up** runs before any new request (ASSISTANT_TASKS_MODELS §11.3).
6. **Retention** of journal rows decides how long undo is possible (O-031). `$R` items can disappear independently of the journal (emptied bin); undo checks first.
7. The journal contains private paths: local only, excluded from logs (CODING_RULES §4.1).

---

## 8. Not tested here, with a test plan

| Gap | Why | Plan |
|---|---|---|
| ~~True cross-volume moves~~ | **Done in round 2 (§11)** on a VHDX | — |
| Removable drives (FAT32/exFAT) | A VHDX is a *fixed* disk; round 2's exFAT volume was fixed and **had** a Recycle Bin (X14), so it says nothing about removable media | On a USB stick: recycle a disposable file; expect the refusing sink to abort (no bin on removable drives by default) |
| Mapped network drive letters (`net use`) | Not configured | Same as R4 with a drive letter; add a `GetDriveTypeW` pre-check |
| Bin disabled for a drive (`NukeOnDelete = 1`) | Would change user settings | On a test account or VM, set the drive's bin to "remove immediately"; check whether the sink sees the recycle bit (the oversize case shows it may not) |
| ~~Item larger than `MaxCapacity`~~ | **Done in round 2 (§11.4): deleted permanently despite the sink** | — |
| OneDrive online-only placeholders | Testing inside the user's OneDrive would sync to the cloud | Use a dedicated test account with OneDrive; check recycle (goes to the OneDrive bin?), move and hash behaviour |
| ~~Folder copy with crash injection~~ | **Done in round 2** (folder cross-volume move, X11/X12) | — |
| ~~Disk full during copy~~ | **Done in round 2** (X10) | — |
| Real power loss / storage-stack failure | The kill tests end the process; the OS and its file cache keep running | On a VM: hard-reset during a cross-volume move and check that recovery holds when cached writes were lost (it relies on `fsync` and SQLite `synchronous = FULL`) |
| Antivirus holding new files | Not observed | Re-run the suites with Defender real-time protection on (default) on a slow disk |
| Storage Sense emptying the bin | Time-based | Document; undo reports "no longer in the Recycle Bin" |

---

## 9. Recommended implementation strategy (O-024; **adopted by D-071**, 2026-12-03)

1. **Primitives** (standard library + `ctypes`, no new package):
   - rename/move on one volume: `MoveFileExW` without `MOVEFILE_REPLACE_EXISTING` (equivalently `os.rename`);
   - copy: create the temporary file exclusively (`CREATE_NEW` / `open(..., "xb")`), stream, `fsync`, SHA-256 verify, copy timestamps, no-replace rename to the final name;
   - recycle: `IFileOperation` with the refusing progress sink, one item per operation, recording the bin path;
   - restore: validated no-replace move of `$R` back plus removal of `$I`, **only** when the `$I` record parses (format version 2), names the journaled original path and size, and the `$R` item still matches the fingerprint recorded at deletion. Otherwise undo reports the item and asks the user to restore it from the Recycle Bin.
2. **Never use:** `os.replace`, `shutil.move`, `shutil.copy*` onto an existing path, `SHFileOperationW`, `MOVEFILE_COPY_ALLOWED`, or any helper library that recycles without the refusal check.
3. **Detect volume changes** by comparing `st_dev` of the source and the destination folder; a different volume uses the cross-volume path.
4. **Use `\\?\` extended paths** for every filesystem call, since `LongPathsEnabled` is off by default.
5. **Name validation** in Syami (reserved names with any extension, trailing dots and spaces, forbidden characters, length), independent of the Windows version.
6. **Pre-checks before approval:** drive type (refuse network and removable drives for `Recycle` unless the sink later proves otherwise), free space, protected locations.
7. **Batch policy:** skips (`changed`, `conflict`, `in use`) do not stop a batch; an OS failure stops it (working default in ASSISTANT_TASKS_MODELS §10.2, confirmed workable here).
8. **Recycle Bin capacity (round 2):**
   - Before approval, check every item to be recycled (including the source of a cross-volume move, and the copy removed by an undo) against its drive's bin: current size from the documented `SHQueryRecycleBinW`, capacity and the "don't use the bin" setting from the per-volume `MaxCapacity` / `NukeOnDelete` values.
   - Refuse items larger than the capacity.
   - When the bin would overflow, warn that Windows will permanently remove its oldest items, and ask.
   - After every recycle, treat "no new bin item reported" as a permanent deletion and report it as such.
   - The settings location is undocumented: if it cannot be read, refuse (fail safe).
9. **Source recheck before recycling (round 2):** after the copy is verified, re-hash the source (not just its fingerprint) before recycling it, as the prototype does. A change detected here leaves both copies and reports `interrupted_both_exist` (X9b).
10. **Partial-file cleanup on every failure path (round 2):** the publish step can fail after verification (a destination appeared, X7b); round 1's prototype left the partial file behind in that case. The cleanup itself passes through the same path checks as any destructive step.

**Risk of the restore method:** the `$Recycle.Bin` layout (`$I`/`$R`, format version 2) is not a documented API. It has been stable since Windows 10, and the validation above makes a mismatch fail safe (the item stays in the bin). The documented-ish alternative, the shell verb, worked but left an orphaned `$I` record and its behaviour on a name conflict was not established; it should not be the primary path.

---

## 10. Explicit safety limitations

- Undo of a recycle depends on the item still being in the Recycle Bin; Windows, the user or Storage Sense can remove it at any time.
- Cross-volume moves are not atomic; after a crash, both copies can exist until the user decides.
- Batches are not atomic; partial completion is reported, and undo covers what completed.
- A content change that keeps size, mtime and file id identical is invisible to the fingerprint for moves and renames.
- Results on removable, network and OneDrive paths are expectations until the §8 tests run. Second-volume results (round 2) come from a VHDX on the same physical SSD, not from separate hardware.
- Recycling can permanently remove *other*, older items from the Recycle Bin when it overflows. That is Windows' behaviour, not Syami's, but Syami triggers it, so it must say so before acting (round 2).
- Recovery was tested by ending the process, not by power loss: the OS file cache survived every test.

---

## 11. Round 2: cross-volume tests on a disposable VHDX (2026-12-03)

Authorised by the owner for this round: a temporary, dynamically expanding VHDX with a 10 GB maximum. Administrator rights were used only to create, attach, partition, detach and delete it (two UAC prompts). Every test ran as the normal user.

### 11.1 Environment and procedure

| Step | What happened |
|---|---|
| Location | `%TEMP%\syami_m1_vhd\syami_m1_test.vhdx`, outside the repository and personal folders; 78.5 GB free on C: beforehand |
| Setup (`spikes/m1/xdrive/vhd_setup.ps1`, elevated) | Refuses if the folder isn't the dedicated one, the file exists, or C: has < 20 GB free. `diskpart create vdisk … maximum=10240 type=expandable` (New-VHD needs Hyper-V, absent on Windows Home). Attach without a drive letter, then identify the disk **from the file** (`Get-DiskImage → Get-Disk`). It checks `Location` = the VHDX path, bus type *File Backed Virtual*, size 10 GB, not boot/system, not disk 0, a number that did not exist before attach, and RAW. Then GPT and four partitions; the disk GUID is re-checked before each one. |
| Volumes | P: `SYAMI_M1_SRC` NTFS 1.5 GB · Q: `SYAMI_M1_DST` NTFS 1.5 GB · R: `SYAMI_M1_FUL` NTFS 64 MB · S: `SYAMI_M1_EXF` exFAT 256 MB, on disk 1 (GUID `{675a362c-…b61b}`). All four were seen as *fixed* drives (`GetDriveTypeW` = 3). |
| Identity guard (`volguard.py`) | Called before **every** destructive step: delete, recycle, restore, publish and partial cleanup (44 checks in the main run). It requires the path to be inside `<letter>:\syami_m1_x\` or that volume's own `$Recycle.Bin\<SID>\`. The letter must still resolve to the recorded volume GUID, and the volume must still sit on the recorded disk and partition number (`IOCTL_STORAGE_GET_DEVICE_NUMBER`). It refused C:, unknown letters, `..` escapes and the test root itself in a pre-check. |
| Tests (`run_xdrive_spike.py`, `probe_bin_capacity.py`) | All files were created inside the test volumes; nothing was copied from personal or project folders |
| Teardown (`vhd_teardown.ps1`, elevated) | Re-identifies the disk by GUID, detaches it, confirms `Attached = False` and that no disk with that GUID or path remains, deletes the VHDX and confirms it is gone. The VHDX had grown to 1.09 GB. |

### 11.2 Results

| ID | Scenario | Result |
|---|---|---|
| X0 | Identity | Re-verified unelevated: GUID, location and bus type match; volumes have distinct `st_dev` |
| X1 | Same-volume move | One rename, 0.15 ms; file id and mtime kept |
| X2 | `os.rename` / `MoveFileExW` across volumes | Refused with `ERROR_NOT_SAME_DEVICE` (17); source intact |
| X3 | `shutil.move` across volumes | Copied, then **deleted the source permanently** (not in the Recycle Bin) |
| X4 | `MoveFileExW(MOVEFILE_COPY_ALLOWED)` | Same: **source deleted permanently** |
| X5 | Journaled cross-volume move, 64 MiB, real Recycle Bin | `planned → started → copied → verified → recycle_started → source_removed → done` in 0.76 s. Destination identical. The source is in P:'s bin; the journaled bin path matches its `$I` record, and the bin item is identical. |
| X6 | Undo of X5 | Validated restore from P:'s bin (`$I` names the original path; content digest matches; no-replace move back). The copy went to Q:'s own bin. Source identical in its original place; state `undone`. |
| X7a | Destination exists at execution | `skipped` ("destination exists"); occupant and source untouched |
| X7b | Destination appears after verification, before publish | No-replace publish refused (183). Partial removed, occupant untouched, source **not** recycled; `failed` with the reason |
| X8 | Copy corrupted before verification (one byte flipped) | `failed` ("verification mismatch"); partial removed; source untouched and not recycled; no destination |
| X9a | Source appended to during the copy | Same as X8: the copy no longer matches the digest taken at planning |
| X9b | Source changed after publish, before recycling | `interrupted_both_exist`; source kept, not recycled; the user decides |
| X10 | Disk full: 80 MB file to a volume with 52 MB free | `failed`, errno 28. Partial removed, free space back to 52.2 MB, source untouched and not recycled. A free-space pre-check would have refused it before approval. |
| X12 | Cross-volume **folder** move (3 files, nested folders, an empty folder) and undo | Done. Destination tree identical; the source folder is one bin item; undo restored an identical tree and recycled the copy. |
| X13 | Item larger than the bin (169 MB vs P:'s 153 MB capacity) | **Deleted permanently. The refusing sink did not stop it** (§11.4). |
| X14 | exFAT (fixed) | Recycle Bin present and used (flags `0x282`, bin item created). The file id is kept by a rename in the same folder but **changes when the file moves to another folder**. mtime set to …00.123456789 s read back as …02.000 s, a **2-second granularity, rounded up**. An NTFS → exFAT cross-volume move completed normally. |

### 11.3 Crash matrix with two real volumes and the real Recycle Bin (X11)

Each case: plan in the parent, execute in a child process killed (`os._exit`) at the step, recover in the parent, check invariants, then undo every recovered `done` operation.

| Kind | Killed at | Journal at crash | After recovery | Undo after recovery |
|---|---|---|---|---|
| file | after `started` | started | not_done | — |
| file | mid-copy | started | not_done | — |
| file | after copy | started | not_done | — |
| file | after `verified` | verified | not_done | — |
| file | after publish | verified | interrupted_both_exist | — (user decides) |
| file | after `recycle_started` (before the shell call) | recycle_started | interrupted_both_exist | — (user decides) |
| file | **after the recycle, before journaling it** | recycle_started | done; **bin path found by its `$I` record** | restored, identical |
| file | after `source_removed` | source_removed | done | restored, identical |
| folder | mid-copy | started | not_done | — |
| folder | after publish | verified | interrupted_both_exist | — |
| folder | after `recycle_started` | recycle_started | interrupted_both_exist | — |
| folder | **after the recycle, before journaling it** | recycle_started | done; bin path found by `$I` | restored, identical |

All 12 cases held every invariant:
- no data loss;
- no incomplete item under a final name;
- no partial left;
- bystander untouched;
- journal agrees with the disk.

**The round-1 gap is closed**: with `recycle_started` journaled before the shell call, a crash between the call and recording its result is recoverable *and undoable*. In both such cases the `$I` record already existed when the process died. That is 2 observations, not a guarantee, so the content-digest fallback in `find_in_bin` stays.

Round 1's single-volume crash matrix (`run_crash_spike.py`, fake bin) was re-run with the extended prototype: 14/14 still hold, and the batch-and-undo check still passes. Journaling cost in that re-run was 2.3 ms per rename, against 0.95 ms in round 1 (§7). The prototype now writes every state change twice (`ops` plus the new `trace` table), and a 1.3 GB model download was running at the time. Treat 1–2.5 ms per operation as the range until it is measured on an idle machine.

### 11.4 Recycle Bin capacity: correction to round 1

| Probe | Observed |
|---|---|
| Capacity of P: (1.5 GB) | `MaxCapacity` = 153 MB (≈10 %), `NukeOnDelete` = 0. The per-volume key appeared only after the first recycle on that volume. |
| 3 × 20 MB recycled, then 100 MB (total 162 MB > 153 MB) | The 100 MB item was recycled, and **Windows permanently removed the two oldest bin items** to make room |
| 169 MB item (> capacity) with the refusing sink | `PreDeleteItem` flags `0x282`, **with** the recycle bit. `PostDeleteItem` result `0x00270008` (success), **no bin item**. The file is **gone: deleted permanently**. |
| Same with `FOF_WANTNUKEWARNING` | The call waited, almost certainly for a confirmation dialog, until the probe killed it after 20 s; the file was kept. The shell does know it is about to delete permanently. A blocking dialog is not a usable control path for Syami, but this flag could serve as a last-resort backstop. |
| `SHQueryRecycleBinW` (documented) | Returned the bin's size and item count. Combined with `MaxCapacity`, a pre-check classified 10 MB as ok, 40 MB and 120 MB as "older items will be removed", and 160 MB as "refuse" |

**Consequence:** `TSF_DELETE_RECYCLE_IF_POSSIBLE` means "*if possible*", not "will". The refusing sink stops the no-bin case (UNC) but not the too-large case. Strategy items 8–10 (§9) add the pre-check, the eviction warning and the post-check. A disabled bin (`NukeOnDelete = 1`) is still untested and may behave like either case.

### 11.5 Cleanup verification

| Check | Result |
|---|---|
| Teardown script (elevated) | `DETACHED: Attached=False`, `VHDX DELETED: True`, `TEARDOWN OK` (exit 0) |
| Unelevated re-check | VHDX file absent; no disk with the test GUID; no *File Backed Virtual* disk; letters P–S unassigned; only disk 0 (the NVMe) present |
| Elevated snapshots before setup vs after teardown | Disks, partitions (number, offset, size, GUID) and volumes (id, letter, label, file system, size): **identical** |
| Temporary folder | Removed after copying a redacted record to `spikes/m1/results/vhd_lifecycle.json`; verified absent |
| C: Recycle Bin | 3 items before and after the suite; never touched (every bin operation was on a test volume) |

The test files and bin entries on the test volumes were destroyed with the VHDX. Nothing was written outside `%TEMP%\syami_m1_vhd` (now removed) and the repository's `spikes/` folder.

### 11.6 Still untested after round 2

Removable media (a VHDX is fixed), mapped network drives, OneDrive placeholders, a disabled bin (`NukeOnDelete = 1`), a real power loss, antivirus interference on slow media, two separate physical disks (throughput), and files locked during a cross-volume copy (covered on one volume in round 1). Test plans are in §8.

---

## 12. Round 3: can Syami know that a recycle would purge older Recycle Bin items? (O-033)

> **Decided 2026-12-04 (D-087):** option A, refuse. There is no "proceed anyway" option and no making room. The safety margin is validated experimentally in M4 (E19): the 5 % or 50 MB in §12.4 is not a proven threshold. Binding text: ASSISTANT_TASKS_MODELS §10.4.

Evidence:
- the round-2 VHDX tests (§11.4);
- read-only checks on C: (`spikes/m1/results/bin_accounting_probe.json`);
- a measurement on C: with disposable items, restored and deleted afterwards. The C: bin was empty before and after; no eviction was possible at 26 GB capacity.

No new virtual disk was created in this round.

### 12.1 What Syami can check before recycling

| Fact | Source | Reliability |
|---|---|---|
| Current bin size and item count for a drive | `SHQueryRecycleBinW` (documented) | **Exact:** it changes by the item's logical size immediately after the recycle call returns (1,000, 4,097 and 100,000 bytes measured; a folder counts as one item with its total size). |
| The drive's bin capacity | `HKCU\…\Explorer\BitBucket\Volume\{GUID}\MaxCapacity` (MB) | **Undocumented location.** It matched Windows' default formula on both volumes measured: 10 % of the first 40 GB plus 5 % of the rest (153 MB for 1.5 GB; 26,353 MB for 475 GB). The key appeared only after the first recycle on a new volume (§11.4). |
| "Don't use the bin" for the drive | Same key, `NukeOnDelete` | Undocumented location; untested when set |
| Group Policy overrides | `…\Policies\Explorer` `RecycleBinSize`, `NoRecycleFiles` (HKCU/HKLM) | None set on this machine. Where set they override the per-volume values, so the pre-check must read them too. |
| The item's own size | The filesystem (sum of contents for a folder) | Exact at preview time |
| Drive type | `GetDriveTypeW` | Reliable. Removable and network drives have no bin by default. |

**Prediction.** If `bin size + item size > capacity`, Windows will remove older items. Round 2 removed them **oldest first** until the new item fitted. That order is observed behaviour, not documented. Syami could list the probable victims from the bin's records (deletion time and size), but the list is a prediction, not a guarantee.

### 12.2 What cannot be predicted reliably

- **No veto exists.** Windows evicts older items silently inside the same recycle call. In round 2 the progress sink received exactly **one** `PreDeleteItem`, for the new item, and none for the evicted ones, so Syami cannot abort the eviction while it happens.
- **The eviction order** (oldest first) is undocumented and could change.
- **Races between the check and the call:**
  - another program or Explorer recycles something;
  - the user empties the bin or changes its size;
  - Storage Sense runs.

  A pre-check is true only at the moment it runs.
- **Undocumented settings locations** (`MaxCapacity`, `NukeOnDelete`) could move in a future Windows version. A failed read must mean "refuse".
- **The bin is per user and per drive.** A batch that recycles on two drives needs two checks. Items on one drive never evict items on another.
- **Differences by drive and filesystem:**
  - NTFS: eviction measured;
  - exFAT (fixed): had a bin and recycled normally; eviction there is **untested**;
  - removable and network drives: no bin by default, so they are refused before this question arises;
  - OneDrive folders: untested.

### 12.3 Post-operation verification (reliable, documented)

1. Before each recycle, read `SHQueryRecycleBinW` (size, count) for the drive.
2. Recycle **one item per call**.
3. Read it again. The expected result is exactly `+1 item` and `+item size`. Anything else means older items were removed, or something changed concurrently.
4. `PostDeleteItem` must report the new bin item (T10). The bin records before and after identify *which* items left. This uses the undocumented `$I` layout, or the shell's documented Recycle Bin folder enumeration.

**This detects eviction after the fact; it cannot undo it.**

### 12.4 Safest possible behaviours (as presented for the owner's decision; A was chosen, D-087)

Common to every option:
- one item per recycle call;
- a fresh capacity check immediately before each call, with a safety margin (**proposal:** 5 % of capacity, or 50 MB, whichever is larger) for rounding and races;
- the post-check of §12.3 after each call;
- the batch stops at the first unexpected change, and the report lists exactly what Windows removed.

| Option | Behaviour when an overflow is predicted | Protects older bin items | Cost |
|---|---|---|---|
| **A. Refuse** | The item is not recycled. Alternatives offered: skip it; move it to a folder the user chooses; or the user empties or enlarges the bin themselves and retries. | **Fully**, apart from the race window, which the post-check reports | Friction when the bin is nearly full; the user must act outside Syami |
| **B. Ask with an explicit consequence** | As A, plus "proceed": the preview names the predicted victims (count, total size, oldest dates, labelled "predicted") and requires a typed confirmation of that loss | Only if the user declines | The prediction can be wrong, and the user approves losing items they may not remember |
| **C. Make room first** | Not proposed. Syami would delete old bin items itself, which is a permanent deletion. | — | Contradicts T2 and D-071 |

**Technical assessment:** A is the only option that never permanently removes anything through Syami's own action without a prediction the user must trust. B is technically feasible, but rests on undocumented ordering. Neither can remove the race; the post-check makes it visible. **The choice between A and B is the owner's (O-033).**

---

## 13. Round 3: undo when Recycle Bin items disappear (O-031)

> **Decided 2026-12-04 (D-085):** 30-day retention, an explicit clear-history mechanism, the four undo states of §13.3, no default quarantine. Binding text: ASSISTANT_TASKS_MODELS §11.2.

### 13.1 Which undos depend on the Recycle Bin

| Operation | Inverse | Depends on the bin? |
|---|---|---|
| Rename, same-volume move | Rename back | No |
| Copy | Recycle the copy | No; it *uses* the bin, it does not need an old item |
| Create folder | Remove it only if still empty | No |
| **Recycle** (delete) | Restore the item from the bin | **Yes:** if the item has gone, this undo is impossible |
| **Cross-volume move** | Planned (§11.2): restore the source from the bin, then recycle the copy | **Not necessarily.** If the source has left the bin, the move can still be undone by **moving the destination copy back** (copy → verify → publish → recycle the copy), as long as the copy is unchanged. Only the *original* file object (file id, creation time) is lost. |

### 13.2 Why bin items disappear before Syami's retention ends

- the user empties the bin, or restores or deletes items in Explorer;
- **Storage Sense**: on this machine it is on and set to remove bin items older than **30 days**, run when disk space is low (registry values read in §12; their meanings are commonly documented, not verified with Microsoft);
- **eviction** when later recycles overflow the bin (§11.4, §12);
- other cleanup tools.

### 13.3 Recommended undo model (proposal)

| Undo state | When | Offered as |
|---|---|---|
| **Available** | Every inverse step's preconditions hold now | "Undo task T7: 12 operations" |
| **Partially available** | Some steps can run and others cannot (an item has left the bin, a destination changed, an original path is occupied) | "Undo task T7: 9 of 12 can be undone; 3 cannot (listed, with reasons)." Running it undoes the 9 and reports the 3. |
| **Unavailable** | No step can run | Shown in history with the reasons; no undo button |
| **Expired** | Past the retention period | The history line stays; the undo data is gone |

Rules:
- Availability is computed **when undo is offered and again immediately before each step**, never from the journal alone.
- A missing bin item is reported precisely: "*report.docx* is no longer in the Recycle Bin (it may have been emptied or removed by Windows); it cannot be restored."
- For a cross-volume move, the move-back fallback of §13.1 is offered only when the destination copy still matches its recorded digest.
- An item the **user restored manually** (it is back at its original path with the recorded fingerprint) counts as "already undone", not as a conflict.

### 13.4 Retention and storage

- **Journal size:** about 1 KB per operation (two full paths, fingerprints, a SHA-256 and the state trace), so 10,000 operations take about 10 MB. Storage is not the constraint.
- **Privacy is the constraint:** the journal holds full private paths, and it is local and excluded from logs. Long retention keeps a detailed history of the user's file activity.

Options for the owner (O-031):

| Option | Undo data kept | After expiry |
|---|---|---|
| 1 | The last N tasks (for example 50) | Paths removed; a counts-only summary stays |
| 2 | 30 days, matching this machine's Storage Sense bin setting | Same |
| 3 | Until the user clears history (`/history clear`) | — |

**Technical recommendation:** a time limit no longer than the bin's realistic lifetime. Thirty days matches Storage Sense's default bin cleanup, plus a count cap, plus an explicit clear command. Longer retention mostly yields "unavailable" undos for recycle tasks, while keeping private paths. **The retention value is the owner's decision.** No quarantine store is introduced (D-071).
