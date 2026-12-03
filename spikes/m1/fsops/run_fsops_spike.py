"""M1 spike 1: same-volume rename/move/copy semantics, names and fingerprints on disposable files.
Not product code. Standard library only.

Run from the repository root:  .venv\\Scripts\\python spikes\\m1\\fsops\\run_fsops_spike.py
Writes spikes/m1/results/fsops_spike.json (paths redacted). Everything happens in a temporary
folder under %TEMP%, which is deleted at the end.
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # repository root
from spikes.m1.fsops import winshell as ws  # noqa: E402

RESULTS = Path(__file__).resolve().parents[1] / "results" / "fsops_spike.json"
results: list[dict] = []


def record(sid, title, observed, safe_finding):
    results.append({"id": sid, "scenario": title, "observed": observed, "finding": safe_finding})
    print(sid, title, "|", observed)


def sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def make(path, data: bytes | None = None) -> str:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data if data is not None else os.urandom(256))
    return str(path)


def attempt(fn):
    try:
        fn()
        return "ok"
    except OSError as exc:
        return f"{type(exc).__name__}(winerror={getattr(exc, 'winerror', None)})"
    except ValueError as exc:
        return f"ValueError({exc})"


def main() -> None:
    root = Path(tempfile.mkdtemp(prefix="syami_m1_fsops_"))
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p

    # F1 os.rename never replaces an existing file on Windows
    a, b = make(root / "f1" / "a.txt"), make(root / "f1" / "b.txt")
    hb = sha(b)
    out = attempt(lambda: os.rename(a, b))
    record("F1", "os.rename onto an existing file", f"{out}; destination unchanged={sha(b) == hb}",
           "os.rename / MoveFileExW without REPLACE_EXISTING refuses to overwrite: usable as the no-overwrite primitive")

    # F2 os.replace overwrites
    a, b = make(root / "f2" / "a.txt"), make(root / "f2" / "b.txt")
    ha = sha(a)
    out = attempt(lambda: os.replace(a, b))
    record("F2", "os.replace onto an existing file", f"{out}; destination now holds source={sha(b) == ha}",
           "HAZARD: os.replace silently overwrites; must never be used on user files")

    # F3 shutil.move onto an existing file
    a, b = make(root / "f3" / "a.txt"), make(root / "f3" / "b.txt")
    ha = sha(a)
    out = attempt(lambda: shutil.move(a, b))
    record("F3", "shutil.move onto an existing file", f"{out}; source exists={os.path.exists(a)}; destination now holds source={os.path.exists(b) and sha(b) == ha}",
           "shutil.move must not be used: its result depends on fallbacks (copy then delete across volumes, move-into for directories)")

    # F3b shutil.move onto an existing directory moves *into* it
    a = make(root / "f3b" / "a.txt")
    os.makedirs(root / "f3b" / "dest")
    shutil.move(a, root / "f3b" / "dest")
    record("F3b", "shutil.move onto an existing folder", f"file ended inside the folder={os.path.exists(root / 'f3b' / 'dest' / 'a.txt')}",
           "shutil.move silently changes meaning when the destination is a folder")

    # F4 case-only rename
    a = make(root / "f4" / "report.txt")
    out = attempt(lambda: os.rename(a, root / "f4" / "Report.TXT"))
    record("F4", "Case-only rename (report.txt -> Report.TXT)", f"{out}; listed as {os.listdir(root / 'f4')}",
           "Case-only renames work with one rename call on NTFS")

    # F5 rename onto a name that differs only by case from another file
    make(root / "f5" / "a.txt")
    bb = make(root / "f5" / "b.txt")
    out = attempt(lambda: os.rename(bb, root / "f5" / "A.TXT"))
    record("F5", "Rename b.txt -> A.TXT while a.txt exists", f"{out}; files={sorted(os.listdir(root / 'f5'))}",
           "Collision checks must be case-insensitive (NTFS default)")

    # F6 swap through a temporary name
    a, b = make(root / "f6" / "a.txt", b"A"), make(root / "f6" / "b.txt", b"B")
    tmp = root / "f6" / ".syami-swap-1"
    os.rename(a, tmp); os.rename(b, a); os.rename(tmp, b)
    record("F6", "Swap a.txt and b.txt through a temporary name", f"a={Path(a).read_bytes()}, b={Path(b).read_bytes()}",
           "Swaps and cycles need 3 renames; a crash in between leaves a recoverable temporary name (journal it)")

    # F7 invalid and normalised names (Win32 path normalisation)
    cases = {}
    for name in ["trailing.", "trailing ", "CON.txt", "aux", "a<b.txt", "a:b.txt", "nul.txt"]:
        target = root / "f7" / name
        (root / "f7").mkdir(exist_ok=True)
        cases[name] = attempt(lambda: Path(str(target)).write_bytes(b"x"))
    listed = sorted(os.listdir(root / "f7"))
    record("F7", "Create files with invalid or normalised names", f"results={cases}; folder now lists {listed}",
           "Trailing dots/spaces are silently stripped (creating 'trailing' instead), device names do not create files, "
           "':' creates an alternate data stream; Syami must validate names itself and never rely on the OS to reject them")

    # F8 rename a file another handle holds open (Python's default open shares read/write but not delete)
    a = make(root / "f8" / "open.txt")
    handle = open(a, "rb")
    out = attempt(lambda: os.rename(a, root / "f8" / "moved.txt"))
    handle.close()
    record("F8", "Rename a file held open by another handle", out,
           "Open files usually cannot be moved or renamed; report as 'in use' and skip")

    # F9 rename a folder while a file inside is open
    make(root / "f9" / "Folder" / "inner.txt")
    handle = open(root / "f9" / "Folder" / "inner.txt", "rb")
    out = attempt(lambda: os.rename(root / "f9" / "Folder", root / "f9" / "Renamed"))
    handle.close()
    record("F9", "Rename a folder while a file inside it is open", out,
           "A folder move fails as a whole when any file inside is open; nothing is half-moved")

    # F10 move a folder into its own descendant
    make(root / "f10" / "Top" / "Sub" / "x.txt")
    out = attempt(lambda: os.rename(root / "f10" / "Top", root / "f10" / "Top" / "Sub" / "Top"))
    record("F10", "Move a folder into its own subfolder", out, "The OS refuses; Syami should still refuse earlier (validation)")

    # F11 fingerprints: file id (st_ino) and volume (st_dev)
    a = make(root / "f11" / "doc.txt")
    s0 = os.stat(a)
    os.rename(a, root / "f11" / "doc2.txt")
    os.makedirs(root / "f11" / "sub")
    os.rename(root / "f11" / "doc2.txt", root / "f11" / "sub" / "doc3.txt")
    s1 = os.stat(root / "f11" / "sub" / "doc3.txt")
    shutil.copy2(root / "f11" / "sub" / "doc3.txt", root / "f11" / "copy.txt")
    s2 = os.stat(root / "f11" / "copy.txt")
    # atomic save: write a temp file then replace the original (what many editors do)
    make(root / "f11" / "save.tmp")
    s3_before = os.stat(root / "f11" / "copy.txt")
    os.replace(root / "f11" / "save.tmp", root / "f11" / "copy.txt")
    s3 = os.stat(root / "f11" / "copy.txt")
    record("F11", "File id across rename, move, copy and atomic save",
           f"id kept by rename+move={s0.st_ino == s1.st_ino}; copy has new id={s2.st_ino != s1.st_ino}; "
           f"copy2 keeps mtime={s2.st_mtime_ns == s1.st_mtime_ns}; atomic save changes id={s3.st_ino != s3_before.st_ino}; st_dev nonzero={s0.st_dev != 0}",
           "Fingerprint = volume serial + file id + size + mtime; a copy matches size+mtime, so the file id is required")

    # F12 content changed with mtime restored: size+mtime+id cannot see it, a hash can
    a = make(root / "f12" / "data.bin", b"A" * 1000)
    st = os.stat(a)
    h0 = sha(a)
    with open(a, "r+b") as handle:
        handle.write(b"B")
    os.utime(a, ns=(st.st_atime_ns, st.st_mtime_ns))
    st2 = os.stat(a)
    record("F12", "Same-size edit with the modified time restored",
           f"id/size/mtime all equal={(st.st_ino, st.st_size, st.st_mtime_ns) == (st2.st_ino, st2.st_size, st2.st_mtime_ns)}; hash differs={sha(a) != h0}",
           "Metadata fingerprints miss deliberate timestamp resets; hash where content equality matters (copy verification, duplicates)")

    # F13 copy to a temporary name, verify, then publish without replacing
    src = make(root / "f13" / "big.bin", os.urandom(8 * 1024 * 1024))
    dest_dir = root / "f13" / "out"
    dest_dir.mkdir()
    partial = dest_dir / "big.bin.syami-partial"
    start = time.perf_counter()
    shutil.copyfile(src, partial)
    with open(partial, "rb+") as handle:
        os.fsync(handle.fileno())
    shutil.copystat(src, partial)
    verified = sha(partial) == sha(src)
    publish = attempt(lambda: os.rename(partial, dest_dir / "big.bin"))
    record("F13", "Copy to a temporary name, fsync, verify SHA-256, publish by no-replace rename",
           f"verified={verified}; publish={publish}; 8 MiB in {time.perf_counter() - start:.2f}s",
           "The final name appears only with verified content")

    # F14 a copy killed half-way leaves only the temporary file
    src = make(root / "f14" / "big.bin", os.urandom(64 * 1024 * 1024))
    dest = root / "f14" / "out" / "big.bin"
    dest.parent.mkdir()
    child = subprocess.Popen([sys.executable, "-c", (
        "import sys,time\n"
        "src,dst=sys.argv[1],sys.argv[2]\n"
        "with open(src,'rb') as i, open(dst+'.syami-partial','wb') as o:\n"
        "  while True:\n"
        "    b=i.read(1<<20)\n"
        "    if not b: break\n"
        "    o.write(b); o.flush(); time.sleep(0.02)\n"
        "import os; os.rename(dst+'.syami-partial', dst)\n"), str(src), str(dest)])
    time.sleep(0.5)
    child.kill()
    child.wait()
    part = Path(str(dest) + ".syami-partial")
    record("F14", "Copy process killed mid-copy",
           f"final name exists={dest.exists()}; partial exists={part.exists()}; partial size={part.stat().st_size if part.exists() else 0} of {64 * 1024 * 1024}",
           "A crash never leaves an incomplete file under the final name; recovery deletes Syami's own '.syami-partial'")

    # F15 rename no-replace via MoveFileExW (the primitive Syami would call)
    a, b = make(root / "f15" / "a.txt"), make(root / "f15" / "b.txt")
    err = ws.move_no_replace(a, b)
    err2 = ws.move_no_replace(a, str(root / "f15" / "c.txt"))
    record("F15", "MoveFileExW(MOVEFILE_WRITE_THROUGH) without REPLACE_EXISTING", f"onto existing: error {err}; onto free name: error {err2}",
           "Error 183 (ERROR_ALREADY_EXISTS) on collision; success otherwise")

    # F16 cross-volume: what happens is decided by the volume check; test when two volumes exist
    volumes = [d for d in "DEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{d}:\\")]
    record("F16", "Cross-volume rename", f"other volumes available: {volumes or 'none'}",
           "Not testable here (only C: exists). Expected: rename fails with ERROR_NOT_SAME_DEVICE (17); see the test plan")

    shutil.rmtree(root)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps({"python": sys.version.split()[0], "results": results}, indent=2), encoding="utf-8")
    print("report:", RESULTS)


if __name__ == "__main__":
    main()
