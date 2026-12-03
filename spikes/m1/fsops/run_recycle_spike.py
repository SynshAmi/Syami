"""M1 spike 1: Recycle Bin behaviour on disposable files. Not product code.

Creates a temporary folder under %TEMP%, runs each scenario on files created there, restores or
removes everything it put in the Recycle Bin, deletes the temporary folder, and writes a JSON
report with paths redacted to spikes/m1/results/recycle_spike.json.

Run from the repository root:  .venv\\Scripts\\python spikes\\m1\\fsops\\run_recycle_spike.py

Side effects outside the temporary folder: items briefly appear in the current user's Recycle Bin
(C:) and are restored from it; scenario R5/R6 permanently delete two disposable 1 KB files, on
purpose, to demonstrate the failure mode. Uses \\\\localhost\\C$ (the local admin share) to reach a
path the Recycle Bin cannot serve.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import platform
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # repository root
from spikes.m1.fsops import winshell as ws  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results" / "recycle_spike.json"


def sha(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_hash(root: str) -> str:
    digest = hashlib.sha256()
    for folder, _, files in sorted(os.walk(root)):
        for name in sorted(files):
            full = os.path.join(folder, name)
            digest.update(os.path.relpath(full, root).encode() + b"\0" + Path(full).read_bytes())
    return digest.hexdigest()


def make(path: str, size: int = 1024) -> str:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(os.urandom(size))
    return path


def bin_entry_for(original: str, wait: float = 2.0) -> ws.BinEntry | None:
    """The newest bin entry for an original path. The $I record is written asynchronously,
    tens of milliseconds after PerformOperations returns, so poll for up to `wait` seconds."""
    deadline = time.perf_counter() + wait
    while True:
        entry = _bin_entry_now(original)
        if entry or time.perf_counter() > deadline:
            return entry
        time.sleep(0.05)


def _bin_entry_now(original: str) -> ws.BinEntry | None:
    matches = [e for e in ws.list_bin() if ws.normalise(e.original_path) == ws.normalise(original)]
    return max(matches, key=lambda e: e.deleted_at) if matches else None


def main() -> None:
    root = tempfile.mkdtemp(prefix="syami_m1_recycle_")
    unc_root = "\\\\localhost\\C$" + root[2:]
    redact = lambda s: None if s is None else str(s).replace(unc_root, "<UNC tmp>").replace(root, "<tmp>").replace(ws.bin_folder(), "<bin>")  # noqa: E731
    results = []

    def record(sid, title, expected, observed, ok, **extra):
        row = {"id": sid, "scenario": title, "expected": expected, "observed": observed, "as_expected": ok}
        row.update({k: redact(v) if isinstance(v, str) else v for k, v in extra.items()})
        results.append(row)
        print(("PASS " if ok else "FAIL ") + sid, title, "|", observed)

    # R1 + R2: local file recycled with the refusing sink, then restored by moving $R back
    f1 = make(os.path.join(root, "r1", "report.txt"))
    h1 = sha(f1)
    r = ws.recycle(f1)
    entry = bin_entry_for(f1)
    ok = (not r.exists_after) and entry is not None and sha(entry.data_path) == h1 and r.bin_item is not None
    record("R1", "Recycle a local file (IFileOperation + refusing sink)", "recycled; bin item reported; content intact in bin",
           f"exists_after={r.exists_after}, pre_delete_flags={[hex(x[1]) for x in r.log.pre_delete]}, bin_item_reported={r.bin_item is not None}, bin_content_equal={entry is not None and sha(entry.data_path) == h1}",
           ok, bin_item=r.bin_item)
    if entry:
        err = ws.restore_by_move(entry)
        ok = err == 0 and sha(f1) == h1 and not os.path.exists(entry.info_path) and bin_entry_for(f1) is None
        record("R2", "Restore by moving $R back (no replace) and removing $I", "original path restored, same content, bin entry gone",
               f"error={err}, content_equal={os.path.exists(f1) and sha(f1) == h1}, info_removed={not os.path.exists(entry.info_path)}", ok)

    # R3: folder recycled as a unit and restored
    d3 = os.path.join(root, "r3", "Project")
    for rel in ("a.txt", "sub/b.txt", "sub/deeper/c.bin"):
        make(os.path.join(d3, rel))
    th = tree_hash(d3)
    r = ws.recycle(d3)
    entry = bin_entry_for(d3)
    ok = not r.exists_after and entry is not None and os.path.isdir(entry.data_path)
    record("R3", "Recycle a folder with nested files", "folder recycled as one bin item",
           f"exists_after={r.exists_after}, bin_item_is_dir={entry is not None and os.path.isdir(entry.data_path)}, pre_delete_calls={len(r.log.pre_delete)}", ok)
    if entry:
        err = ws.restore_by_move(entry)
        record("R3b", "Restore the folder by moving $R back", "tree identical",
               f"error={err}, tree_equal={os.path.isdir(d3) and tree_hash(d3) == th}", err == 0 and tree_hash(d3) == th)

    # R4: a path the Recycle Bin cannot serve (UNC to the local admin share) with the refusing sink
    f4 = make(os.path.join(root, "r4", "unc.txt"))
    unc4 = unc_root + f4[len(root):]
    r = ws.recycle(unc4)
    ok = os.path.exists(f4) and r.performed_hr == 0x80004004 and r.log.pre_delete and all(not allowed for *_, allowed in r.log.pre_delete)
    record("R4", "UNC path (no Recycle Bin) with the refusing sink", "PreDeleteItem lacks the recycle flag; sink returns E_ABORT; file kept",
           f"file_kept={os.path.exists(f4)}, aborted={r.aborted}, pre_delete_flags={[hex(x[1]) for x in r.log.pre_delete]}, hr={hex(r.performed_hr or 0)}", ok)

    # R5: same, but the sink only observes (what IFileOperation does by itself)
    f5 = make(os.path.join(root, "r5", "unc.txt"))
    r = ws.recycle(unc_root + f5[len(root):], refuse_permanent=False)
    in_bin = bin_entry_for(f5, wait=1.0) is not None
    ok = not os.path.exists(f5) and not in_bin
    record("R5", "UNC path, FOFX_RECYCLEONDELETE, sink not refusing", "HAZARD: permanently deleted without any prompt",
           f"file_exists={os.path.exists(f5)}, in_bin={in_bin}, pre_delete_flags={[hex(x[1]) for x in r.log.pre_delete]}", ok)

    # R6: the common SHFileOperationW(FOF_ALLOWUNDO | FOF_NOCONFIRMATION) call on the same kind of path
    f6 = make(os.path.join(root, "r6", "unc.txt"))
    code = ws.shfileop_delete_allowundo(unc_root + f6[len(root):])
    in_bin = bin_entry_for(f6, wait=1.0) is not None
    record("R6", "UNC path, SHFileOperationW with FOF_ALLOWUNDO|FOF_NOCONFIRMATION", "HAZARD: permanently deleted, result code 0",
           f"result={code}, file_exists={os.path.exists(f6)}, in_bin={in_bin}", code == 0 and not os.path.exists(f6) and not in_bin)

    # R7: a file held open without sharing (locked)
    f7 = make(os.path.join(root, "r7", "locked.txt"))
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    handle = k32.CreateFileW(f7, 0x80000000, 0, None, 3, 0, None)  # GENERIC_READ, no sharing, OPEN_EXISTING
    try:
        r = ws.recycle(f7)
    finally:
        k32.CloseHandle(ctypes.c_void_p(handle))
    post_hr = [hex(hr) for _, hr, _ in r.log.post_delete]
    record("R7", "Locked file (open with no sharing)", "not deleted; failure reported",
           f"file_kept={os.path.exists(f7)}, post_delete_hr={post_hr}, performed_hr={hex(r.performed_hr or 0)}, aborted={r.aborted}",
           os.path.exists(f7))

    # R8: restore conflict - the original path is occupied again
    f8 = make(os.path.join(root, "r8", "notes.txt"))
    ws.recycle(f8)
    entry = bin_entry_for(f8)
    newer = make(f8, 2048)
    newer_hash = sha(newer)
    err = ws.restore_by_move(entry) if entry else None
    ok = err == 183 and sha(f8) == newer_hash and entry is not None and os.path.exists(entry.data_path)
    record("R8", "Restore when the original path is occupied", "refused (ERROR_ALREADY_EXISTS); occupant untouched; item stays in bin",
           f"error={err}, occupant_unchanged={sha(f8) == newer_hash}, bin_item_kept={entry is not None and os.path.exists(entry.data_path)}", ok)
    if entry and os.path.exists(entry.data_path):  # clean up: take our item back under another name
        ws.move_no_replace(entry.data_path, f8 + ".restored")
        os.remove(entry.info_path)

    # R9: restore through the shell's own verb (Shell.Application, Recycle Bin namespace 10)
    f9 = make(os.path.join(root, "r9", "verb.txt"))
    h9 = sha(f9)
    ws.recycle(f9)
    script = (
        "$sh = New-Object -ComObject Shell.Application; $bin = $sh.Namespace(10); "
        f"$target = '{os.path.dirname(f9)}'; $n = 0; "
        "foreach ($i in @($bin.Items())) { if ($i.ExtendedProperty('System.Recycle.DeletedFrom') -eq $target -and $i.Name -like 'verb*') { $i.InvokeVerb('undelete'); $n++ } }; "
        "Write-Output $n"
    )
    start = time.perf_counter()
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=60)
    for _ in range(20):
        if os.path.exists(f9):
            break
        time.sleep(0.25)
    restored = os.path.exists(f9) and sha(f9) == h9
    time.sleep(3)
    orphan = [e for e in ws.list_bin() if ws.normalise(e.original_path) == ws.normalise(f9) and not os.path.exists(e.data_path)]
    record("R9", "Restore with the shell verb 'undelete' (Shell.Application)", "restored without UI",
           f"invoked={out.stdout.strip()}, restored={restored}, seconds={time.perf_counter() - start:.1f}, stderr={'yes' if out.stderr.strip() else 'no'}, orphaned_$I_after_3s={len(orphan)}", restored)

    # R10: a path longer than MAX_PATH (LongPathsEnabled is 0 on this machine)
    deep = os.path.join(root, "r10", *(["d" * 40] * 6), "long_name_file.txt")
    long_path = "\\\\?\\" + deep
    os.makedirs(os.path.dirname(long_path), exist_ok=True)
    Path(long_path).write_bytes(b"x" * 64)
    try:
        r = ws.recycle(deep)
        outcome = f"exists_after={os.path.exists(long_path)}, performed_hr={hex(r.performed_hr or 0)}, pre_delete_flags={[hex(x[1]) for x in r.log.pre_delete]}"
        kept = os.path.exists(long_path)
    except OSError as exc:
        outcome, kept = f"shell item creation failed: {exc.winerror and hex(exc.winerror & 0xFFFFFFFF)}", os.path.exists(long_path)
    in_bin = bin_entry_for(deep)
    record("R10", f"Path of {len(deep)} characters (> 260)", "either recycled or refused; never permanently deleted",
           outcome + f", in_bin={in_bin is not None}", kept or in_bin is not None)
    if in_bin:
        ws.restore_by_move(in_bin)

    # Clean up: nothing of ours may remain in the bin
    subprocess.run([sys.executable, str(Path(__file__).with_name("cleanup_bin.py"))], cwd=Path(__file__).parent, check=True)
    shutil.rmtree("\\\\?\\" + root, ignore_errors=True)
    report = {
        "machine": {"os": platform.platform(),
                    "python": sys.version.split()[0]},
        "results": results,
        "bin_items_left_behind": len([e for e in ws.list_bin() if "syami_m1_" in e.original_path]),
        "temp_root_removed": not os.path.exists(root),
    }
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("left in bin:", report["bin_items_left_behind"], "| report:", RESULTS)


if __name__ == "__main__":
    main()
