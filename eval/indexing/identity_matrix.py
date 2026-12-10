"""S0 NTFS identity experiments (SYAMI_INDEXING_PLAN_REVIEW.md §3.3).

Usage:
    .venv\\Scripts\\python eval\\indexing\\identity_matrix.py <empty fixture folder> [--out <json>]

The fixture folder must be disposable, on a local NTFS volume and outside %TEMP% and %LOCALAPPDATA%
(both are mandatory scan exclusions). Everything is created inside it and removed at the end; no user
file is read or written.

For every observation it records Syami's own identity adapter (scanner.file_identity over os.stat, the
value stored in documents.file_id) next to a native handle-based diagnostic
(GetFileInformationByHandleEx(FileIdInfo): 64-bit volume serial, 128-bit file id;
GetFileInformationByHandle: 32-bit volume serial, 64-bit file index, link count), plus size, mtime and
SHA-256. Part B runs Syami's current scan (application.indexing.index_directory) over the same
operations to record today's behaviour. The native API is a diagnostic only, not a production change.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from syami.infrastructure.filesystem.scanner import file_identity  # noqa: E402

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
GENERIC_NONE = 0
FILE_READ_ATTRIBUTES = 0x80
FILE_SHARE_ALL = 0x7
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
FileIdInfo = 0x12


class FILE_ID_INFO(ctypes.Structure):
    _fields_ = [("VolumeSerialNumber", ctypes.c_ulonglong), ("FileId", ctypes.c_ubyte * 16)]


class BY_HANDLE_FILE_INFORMATION(ctypes.Structure):
    _fields_ = [("dwFileAttributes", wt.DWORD), ("ftCreationTime", wt.FILETIME), ("ftLastAccessTime", wt.FILETIME),
                ("ftLastWriteTime", wt.FILETIME), ("dwVolumeSerialNumber", wt.DWORD), ("nFileSizeHigh", wt.DWORD),
                ("nFileSizeLow", wt.DWORD), ("nNumberOfLinks", wt.DWORD), ("nFileIndexHigh", wt.DWORD),
                ("nFileIndexLow", wt.DWORD)]


_k32.CreateFileW.restype = wt.HANDLE
_k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
_k32.GetFileInformationByHandleEx.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
_k32.GetFileInformationByHandle.argtypes = [wt.HANDLE, ctypes.POINTER(BY_HANDLE_FILE_INFORMATION)]
_k32.CloseHandle.argtypes = [wt.HANDLE]
INVALID = wt.HANDLE(-1).value


def native(path: Path) -> dict:
    handle = _k32.CreateFileW(str(path), FILE_READ_ATTRIBUTES, FILE_SHARE_ALL, None, OPEN_EXISTING,
                              FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT, None)
    if handle == INVALID or handle is None:
        return {"native_error": ctypes.get_last_error()}
    try:
        out: dict = {}
        info = FILE_ID_INFO()
        if _k32.GetFileInformationByHandleEx(handle, FileIdInfo, ctypes.byref(info), ctypes.sizeof(info)):
            out["vol64"] = f"{info.VolumeSerialNumber:x}"
            out["fileid128"] = bytes(reversed(bytes(info.FileId))).hex()  # little-endian struct -> big-endian hex
        bh = BY_HANDLE_FILE_INFORMATION()
        if _k32.GetFileInformationByHandle(handle, ctypes.byref(bh)):
            index = (bh.nFileIndexHigh << 32) | bh.nFileIndexLow
            out.update(vol32=f"{bh.dwVolumeSerialNumber:x}", index64=f"{index:x}", links=bh.nNumberOfLinks,
                       mft_record=index & ((1 << 48) - 1), sequence=index >> 48)
        return out
    finally:
        _k32.CloseHandle(handle)


def observe(path: Path, root: Path) -> dict:
    rel = str(path.relative_to(root))
    try:
        st = os.stat(path)
    except OSError as error:
        return {"path": rel, "stat_error": f"{type(error).__name__} winerror={getattr(error, 'winerror', None)}"}
    obs = {"path": rel, "adapter_file_id": file_identity(st), "st_dev": f"{st.st_dev:x}", "st_ino": f"{st.st_ino:x}",
           "st_ino_bits": st.st_ino.bit_length(), "st_nlink": st.st_nlink, "size": st.st_size,
           "mtime_ns": st.st_mtime_ns, **native(path)}
    try:
        obs["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else None
    except OSError as error:
        obs["read_error"] = f"{type(error).__name__} winerror={getattr(error, 'winerror', None)}"
    return obs


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def same_identity(a: dict, b: dict) -> bool:
    return a.get("adapter_file_id") is not None and a.get("adapter_file_id") == b.get("adapter_file_id")


def experiments(root: Path) -> list[dict]:
    results: list[dict] = []

    def record(name: str, variant: str, before: list[dict], after: list[dict], finding: str) -> None:
        results.append({"experiment": name, "variant": variant, "before": before, "after": after, "finding": finding})

    # 1. Rename
    d = root / "rename"
    p = write(d / "a.txt", "rename me")
    b0 = observe(p, root)
    q = d / "b.txt"
    os.rename(p, q)
    a0 = observe(q, root)
    record("rename", "same directory", [b0], [a0], f"identity kept: {same_identity(b0, a0)}")
    p = write(d / "Case.txt", "case")
    b0 = observe(p, root)
    os.rename(p, d / "CASE.TXT")
    a0 = observe(d / "CASE.TXT", root)
    record("rename", "case-only", [b0], [a0], f"identity kept: {same_identity(b0, a0)}")
    # Long path (> MAX_PATH). Created through the \\?\ prefix because LongPathsEnabled may be 0; observed
    # both through the prefix and through the plain path that Syami's scanner would use.
    long_dir = Path("\\\\?\\" + str(d)) / ("L" * 120) / ("M" * 120)
    os.makedirs(long_dir, exist_ok=True)
    p = long_dir / ("n" * 60 + ".txt")
    p.write_text("long", encoding="utf-8")
    plain = Path(str(p)[4:])
    try:
        os.stat(plain)
        plain_stat = "ok"
    except OSError as error:
        plain_stat = f"{type(error).__name__} winerror={getattr(error, 'winerror', None)}"
    try:
        listed = [e.name for e in os.scandir(Path(str(long_dir)[4:]))]
        plain_list = f"ok ({len(listed)} entries)"
    except OSError as error:
        plain_list = f"{type(error).__name__} winerror={getattr(error, 'winerror', None)}"
    b0 = {"path": "long", "adapter_file_id": file_identity(os.stat(p))}
    q = long_dir / ("o" * 60 + ".txt")
    os.rename(p, q)
    a0 = {"path": "long", "adapter_file_id": file_identity(os.stat(q))}
    record("rename", f"long path ({len(str(plain))} chars, LongPathsEnabled off)", [b0], [a0],
           f"identity kept via \\\\?\\ prefix: {same_identity(b0, a0)}; plain-path stat: {plain_stat}; "
           f"plain-path listing of its folder: {plain_list}")

    # 2. Same-volume move
    p = write(root / "move" / "src" / "m.txt", "move me")
    b0 = observe(p, root)
    q = root / "move" / "dst" / "deep" / "m.txt"
    q.parent.mkdir(parents=True)
    os.rename(p, q)
    a0 = observe(q, root)
    record("same-volume move", "across directories", [b0], [a0], f"identity kept: {same_identity(b0, a0)}")
    p = write(root / "move" / "dirsrc" / "inner" / "f.txt", "dir move")
    b0, bd = observe(p, root), observe(p.parent, root)
    os.rename(root / "move" / "dirsrc", root / "move" / "dirdst")
    a0, ad = observe(root / "move" / "dirdst" / "inner" / "f.txt", root), observe(root / "move" / "dirdst" / "inner", root)
    record("same-volume move", "whole directory renamed", [b0, bd], [a0, ad],
           f"file identity kept: {same_identity(b0, a0)}; directory identity kept: {same_identity(bd, ad)}")

    # 3. Copy
    p = write(root / "copy" / "orig.txt", "copy me")
    b0 = observe(p, root)
    q = root / "copy" / "dup.txt"
    shutil.copy2(p, q)
    a0, a1 = observe(p, root), observe(q, root)
    record("copy", "same volume, shutil.copy2 (bytes and mtime preserved)", [b0], [a0, a1],
           f"copy has a new identity: {not same_identity(a0, a1)}; same sha: {a0.get('sha256') == a1.get('sha256')}; "
           f"same mtime: {a0.get('mtime_ns') == a1.get('mtime_ns')}")

    # 4. Hard links
    p = write(root / "links" / "one.txt", "linked")
    q = root / "links" / "two.txt"
    os.link(p, q)
    a0, a1 = observe(p, root), observe(q, root)
    record("hard link", "both links present", [], [a0, a1],
           f"same identity on both paths: {same_identity(a0, a1)}; link count {a0.get('links')}/{a0.get('st_nlink')}")
    os.remove(p)
    a2 = observe(q, root)
    record("hard link", "create link then delete original (looks like a rename)", [a0], [a2],
           f"surviving link keeps identity: {same_identity(a0, a2)}; links now {a2.get('links')}")
    r = root / "links" / "three.txt"
    os.rename(q, r)
    a3 = observe(r, root)
    record("hard link", "rename a link", [a2], [a3], f"identity kept: {same_identity(a2, a3)}")

    # 5. Delete/recreate
    p = write(root / "recreate" / "same.txt", "version A")
    b0 = observe(p, root)
    stamp = os.stat(p)
    os.remove(p)
    write(p, "version B")  # same size as "version A"
    os.utime(p, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    a0 = observe(p, root)
    record("delete/recreate", "same path, same size, mtime restored", [b0], [a0],
           f"new identity: {not same_identity(b0, a0)}; size+mtime identical: "
           f"{(b0['size'], b0['mtime_ns']) == (a0['size'], a0['mtime_ns'])}; bytes differ: {b0.get('sha256') != a0.get('sha256')}")
    cycles, ids, mft, seq_by_mft = 3000, set(), {}, {}
    cyc_dir = root / "recreate" / "cycle"
    cyc_dir.mkdir(parents=True)
    t0 = time.perf_counter()
    reused_same_path = 0
    previous = None
    for i in range(cycles):
        f = cyc_dir / "c.txt"
        f.write_bytes(b"x")
        n = native(f)
        st_id = file_identity(os.stat(f))
        if st_id in ids:
            reused_same_path += 1
        ids.add(st_id)
        mft.setdefault(n.get("mft_record"), 0)
        mft[n.get("mft_record")] += 1
        seq_by_mft.setdefault(n.get("mft_record"), set()).add(n.get("sequence"))
        previous = st_id
        f.unlink()
    distinct_records = len(mft)
    record("delete/recreate", f"{cycles} create/delete cycles at one path", [], [],
           f"distinct adapter ids: {len(ids)} of {cycles} (full-value reuse: {reused_same_path}); distinct MFT records "
           f"used: {distinct_records}; max sequence numbers seen on one record: {max(len(s) for s in seq_by_mft.values())}; "
           f"elapsed {time.perf_counter() - t0:.1f}s")

    # 6. Atomic save patterns
    def atomic(variant: str, action) -> None:
        slug = "".join(c if c.isalnum() else "_" for c in variant)[:40]
        target = write(root / "atomic" / f"{slug}.txt", "original text")
        before = observe(target, root)
        action(target)
        after = observe(target, root)
        record("atomic save", variant, [before], [after],
               f"identity kept: {same_identity(before, after)}; content changed: {before.get('sha256') != after.get('sha256')}")

    def via_replace(t: Path) -> None:
        tmp = write(t.with_suffix(".tmp"), "new text via os.replace")
        os.replace(tmp, t)

    def via_replacefile(t: Path) -> None:  # ReplaceFileW, as Office and many editors use
        tmp = write(t.with_suffix(".new"), "new text via ReplaceFileW")
        _k32.ReplaceFileW.argtypes = [wt.LPCWSTR, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_void_p, ctypes.c_void_p]
        if not _k32.ReplaceFileW(str(t), str(tmp), None, 0, None, None):
            raise OSError(ctypes.get_last_error(), "ReplaceFileW failed")

    def in_place(t: Path) -> None:
        with open(t, "r+b") as handle:
            handle.seek(0)
            handle.write(b"rewritten in place!!")
            handle.truncate()

    def delete_then_rename(t: Path) -> None:
        tmp = write(t.with_suffix(".tmp2"), "new text after delete")
        os.remove(t)
        os.rename(tmp, t)

    atomic("os.replace of a temp file (MoveFileEx REPLACE_EXISTING)", via_replace)
    atomic("ReplaceFileW (replacement file takes the name)", via_replacefile)
    atomic("in-place truncate and rewrite", in_place)
    atomic("delete original then rename temp", delete_then_rename)

    # 7. Unreadable paths (ACL deny for the current user, restored afterwards; sharing violation)
    user = os.environ.get("USERNAME", "")
    p = write(root / "unreadable" / "denied.txt", "secret-ish fixture")
    subprocess.run(["icacls", str(p), "/deny", f"{user}:(R)"], check=True, capture_output=True)
    obs = observe(p, root)
    subprocess.run(["icacls", str(p), "/remove:d", user], check=True, capture_output=True)
    record("unreadable", "read denied on the file (ACL)", [], [obs],
           f"stat: {'ok' if 'stat_error' not in obs else obs['stat_error']}; read: {obs.get('read_error', 'ok')}")
    d = root / "unreadable" / "denied_dir"
    write(d / "inside.txt", "inside")
    subprocess.run(["icacls", str(d), "/deny", f"{user}:(RD)"], check=True, capture_output=True)
    try:
        list(os.scandir(d))
        listing = "ok"
    except OSError as error:
        listing = f"{type(error).__name__} winerror={getattr(error, 'winerror', None)}"
    inner = observe(d / "inside.txt", root)
    gone = observe(d / "never_existed.txt", root)
    subprocess.run(["icacls", str(d), "/remove:d", user], check=True, capture_output=True)
    record("unreadable", "listing denied on the parent folder (ACL)", [], [inner, gone],
           f"listing: {listing}; stat of a real child: {inner.get('stat_error', 'ok')}; stat of a missing child: "
           f"{gone.get('stat_error', 'ok')} (the absence check must not read this as 'absent')")
    p = write(root / "unreadable" / "locked.txt", "locked")
    lock = _k32.CreateFileW(str(p), 0x80000000, 0, None, OPEN_EXISTING, 0, None)  # GENERIC_READ, no sharing
    try:
        obs = observe(p, root)
    finally:
        _k32.CloseHandle(lock)
    record("unreadable", "sharing violation (another handle with no sharing)", [], [obs],
           f"stat: {obs.get('stat_error', 'ok')}; read: {obs.get('read_error', 'ok')}")

    # 8. Volume / drive letter (subst: same volume under another letter)
    letter = next((f"{c}:" for c in "QRSTUVWXYZ" if not os.path.exists(f"{c}:\\")), None)
    p = write(root / "volume" / "v.txt", "volume")
    if letter:
        subprocess.run(["subst", letter, str(root / "volume")], check=True, capture_output=True)
        try:
            via_letter = observe(Path(f"{letter}\\v.txt"), Path(f"{letter}\\"))
        finally:
            subprocess.run(["subst", letter, "/d"], capture_output=True)
        direct = observe(p, root)
        record("volume lifecycle", f"same file via subst {letter}", [direct], [via_letter],
               f"identity equal across letters: {same_identity(direct, via_letter)} (the letter is not identity)")

    # 9. Directory replacement and junction substitution
    d = root / "dirrep" / "folder"
    write(d / "x.txt", "x")
    b0 = observe(d, root)
    shutil.rmtree(d)
    write(d / "x.txt", "x")
    a0 = observe(d, root)
    record("attribute/path hazards", "directory deleted and recreated at the same path", [b0], [a0],
           f"directory identity changed: {not same_identity(b0, a0)}")
    target = root / "dirrep" / "elsewhere"
    write(target / "y.txt", "y")
    j = root / "dirrep" / "junction"
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(j), str(target)], capture_output=True)
    if made.returncode == 0:
        jo = observe(j, root)
        record("attribute/path hazards", "junction created (no privilege needed)", [], [jo],
               "scanner skips name-surrogate reparse points (verified in Part B)")
        os.rmdir(j)
    d = root / "casesens"
    d.mkdir()
    cs = subprocess.run(["fsutil", "file", "setCaseSensitiveInfo", str(d), "enable"], capture_output=True, text=True)
    record("attribute/path hazards", "per-directory case sensitivity", [], [],
           f"fsutil exit {cs.returncode}: {(cs.stdout or cs.stderr).strip()[:160]}")
    return results


def current_scan_behaviour(root: Path) -> list[dict]:
    """Part B: what Syami's current scan does with the same operations (scratch database)."""
    os.environ["SYAMI_HOME"] = str(root / "_home")
    from syami.application.indexing import index_directory
    from syami.infrastructure.database.db import get_connection

    db = root / "_home" / "syami.db"
    out: list[dict] = []

    def rows(prefix: Path) -> list[dict]:
        key = os.path.normcase(str(prefix))
        c = get_connection(db)
        try:
            return [dict(r) for r in c.execute(
                "SELECT id, substr(path, ?) AS rel, file_id, content_hash, processing_status, deleted_at FROM documents "
                "WHERE path LIKE ? ORDER BY id", (len(key) + 2, key + "%"))]
        finally:
            c.close()

    def scan(*folders: Path) -> list[str]:
        return [f"{r.outcome}: new={r.new} moved={r.moved} changed={r.content_changed} meta={r.metadata_updated} "
                f"unchanged={r.unchanged} deleted={r.deleted} kept={r.kept_uncertain} errors={r.errors} links={r.links_skipped}"
                for r in (index_directory(str(f), db_path=db) for f in folders)]

    base = root / "B"
    s1, s2 = base / "scopeA", base / "scopeB"
    write(s1 / "r.txt", "rename target")
    write(s1 / "m.txt", "moves to scope B")
    write(s1 / "keep.txt", "original for copy")
    write(s1 / "h1.txt", "hard linked")
    write(s1 / "same.txt", "version A")
    write(s2 / "placeholder.txt", "b")
    scan(s1, s2)
    before = rows(base)
    os.rename(s1 / "r.txt", s1 / "r2.txt")
    os.rename(s1 / "m.txt", s2 / "m.txt")
    shutil.copy2(s1 / "keep.txt", s1 / "keep_copy.txt")
    os.link(s1 / "h1.txt", s1 / "h2.txt")
    stamp = os.stat(s1 / "same.txt")
    os.remove(s1 / "same.txt")
    write(s1 / "same.txt", "version B")
    os.utime(s1 / "same.txt", ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    j = s1 / "junction_to_B"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(j), str(s2)], capture_output=True)
    reports = scan(s1, s2)
    after = rows(base)
    out.append({"operations": ["rename r->r2 in scope A", "move m from scope A to scope B", "copy keep->keep_copy",
                               "hard link h1->h2", "delete+recreate same.txt with same size and restored mtime",
                               "junction inside scope A pointing at scope B"],
                "scan_reports": reports, "rows_before": before, "rows_after": after})
    os.rmdir(j)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture")
    parser.add_argument("--out")
    args = parser.parse_args()
    root = Path(args.fixture).resolve()
    if root.exists() and any(root.iterdir()):
        raise SystemExit(f"{root} must be empty or absent")
    root.mkdir(parents=True, exist_ok=True)
    try:
        report = {"python": sys.version, "fixture_volume": os.path.splitdrive(str(root))[0],
                  "part_a": experiments(root), "part_b": current_scan_behaviour(root)}
    finally:
        subprocess.run(["icacls", str(root), "/reset", "/T", "/Q"], capture_output=True)
        shutil.rmtree("\\\\?\\" + str(root), ignore_errors=True)
    text = json.dumps(report, indent=1, default=str)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    for item in report["part_a"]:
        print(f"[{item['experiment']}] {item['variant']}: {item['finding']}")
    for item in report["part_b"]:
        print("PART B scans:", *item["scan_reports"], sep="\n  ")


if __name__ == "__main__":
    main()
