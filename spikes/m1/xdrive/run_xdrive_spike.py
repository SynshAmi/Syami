"""M1 round 2: cross-volume filesystem safety on a disposable VHDX (see vhd_setup.ps1).

Run from the repository root, AFTER vhd_setup.ps1 and BEFORE vhd_teardown.ps1, as the normal user:
    .venv\\Scripts\\python spikes\\m1\\xdrive\\run_xdrive_spike.py <path to identity.json>

Every file and folder is created inside <letter>:\\syami_m1_x\\ on the test volumes. Every
destructive step goes through volguard.Guard, which re-identifies the volume (volume GUID + disk
number) first. The real Recycle Bin is used on the test volumes only. Writes
spikes/m1/results/xdrive_spike.json (user name and SID redacted).
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import winreg
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
from spikes.m1.fsops import winshell as ws  # noqa: E402
from spikes.m1.journal import journal_proto as jp  # noqa: E402
from spikes.m1.xdrive.volguard import Guard, NotTestVolume  # noqa: E402

RESULTS = HERE.parent / "results" / "xdrive_spike.json"
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
MOVEFILE_COPY_ALLOWED = 0x2

CHILD = """
import sys, os
sys.path.insert(0, sys.argv[1])
from spikes.m1.journal import journal_proto as jp
from spikes.m1.xdrive.volguard import Guard
jp.GUARD = Guard(sys.argv[4], sys.argv[5])
con = jp.connect(sys.argv[2])
jp.run_task(con, [int(x) for x in sys.argv[3].split(',')])
"""


class Ctx:
    def __init__(self, identity: Path):
        self.identity_path = identity
        self.sid = ws.current_user_sid()
        self.g = Guard(identity, self.sid)
        jp.GUARD = self.g
        os.environ["SYAMI_SPIKE_RECYCLE"] = "real"
        self.n = 0

    def area(self, role: str, name: str) -> Path:
        path = self.g.root(role) / name
        path.mkdir(parents=True)
        return path


def write(path: Path, size: int) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(os.urandom(size))
    return path


def bin_entries(letter: str) -> list[ws.BinEntry]:
    return ws.list_bin(letter + ":") if os.path.isdir(ws.bin_folder(letter + ":")) else []


def bin_entry_for(letter: str, original: Path, wait: float = 2.0) -> ws.BinEntry | None:
    deadline = time.time() + wait
    while True:
        for entry in bin_entries(letter):
            if ws.normalise(entry.original_path) == ws.normalise(str(original)):
                return entry
        if time.time() > deadline:
            return None
        time.sleep(0.02)


def states(con, op_id: int) -> list[str]:
    return [r[0] for r in con.execute("SELECT state FROM trace WHERE op = ? ORDER BY rowid", (op_id,))]


def row(con, op_id: int) -> dict:
    cur = con.execute("SELECT * FROM ops WHERE id = ?", (op_id,))
    return dict(zip([c[0] for c in cur.description], cur.fetchone()))


def max_capacity_mb(volume_guid_path: str) -> int | None:
    guid = volume_guid_path[volume_guid_path.index("{"):volume_guid_path.index("}") + 1]
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume\{guid}")
        return int(winreg.QueryValueEx(key, "MaxCapacity")[0])
    except OSError:
        return None


def fs_name(letter: str) -> str:
    buf = ctypes.create_unicode_buffer(32)
    kernel32.GetVolumeInformationW(f"{letter}:\\", None, 0, None, None, None, buf, 32)
    return buf.value


# --------------------------------------------------------------------------- scenarios
def x0_identity(c: Ctx) -> dict:
    disk = c.g.identity["disk"]
    ps = subprocess.run(["powershell", "-NoProfile", "-Command",
                         f"Get-Disk -Number {int(disk['number'])} | Select-Object Guid,Location,@{{n='Bus';e={{[string]$_.BusType}}}},Size | ConvertTo-Json"],
                        capture_output=True, text=True, check=True)
    live = json.loads(ps.stdout)
    ok = (live["Guid"] == disk["guid"] and live["Location"].lower() == disk["location"].lower()
          and "File Backed Virtual" in live["Bus"] and int(disk["number"]) != 0)
    vols = {}
    for role, v in c.g.volumes.items():
        c.g.verify_volume(v["letter"])
        vols[role] = {"filesystem": fs_name(v["letter"]), "drive_type": kernel32.GetDriveTypeW(f"{v['letter']}:\\"),
                      "st_dev": os.stat(f"{v['letter']}:\\").st_dev, "bin_max_capacity_mb": max_capacity_mb(v["volume_unique_id"])}
    if not ok:
        raise NotTestVolume("live disk does not match the recorded identity")
    return {"disk_identity_verified_unelevated": ok, "disk_number": disk["number"], "bus": live["Bus"], "volumes": vols}


def x1_same_volume_move(c: Ctx) -> dict:
    a = c.area("src", "x1")
    src = write(a / "a.bin", 1 << 20)
    before = os.stat(src)
    dst = a / "sub" / "a.bin"
    dst.parent.mkdir()
    c.g(src)
    t = time.perf_counter()
    os.rename(src, dst)
    took = time.perf_counter() - t
    after = os.stat(dst)
    return {"renamed": dst.exists() and not src.exists(), "file_id_kept": before.st_ino == after.st_ino,
            "mtime_kept": before.st_mtime_ns == after.st_mtime_ns, "ms": round(took * 1000, 3)}


def x2_cross_volume_rename(c: Ctx) -> dict:
    a, b = c.area("src", "x2"), c.area("dst", "x2")
    src = write(a / "a.bin", 4096)
    out: dict = {}
    try:
        c.g(src)
        os.rename(src, b / "a.bin")
        out["os_rename"] = "moved (unexpected)"
    except OSError as exc:
        out["os_rename"] = f"{type(exc).__name__} winerror {exc.winerror}"
    out["MoveFileExW_no_flags"] = f"error {ws.move_no_replace(str(src), str(b / 'a2.bin'))}"
    out["source_intact"] = src.exists()
    out["destination_absent"] = not (b / "a.bin").exists() and not (b / "a2.bin").exists()
    return out


def x3_shutil_move_cross_volume(c: Ctx) -> dict:
    a, b = c.area("src", "x3"), c.area("dst", "x3")
    src = write(a / "demo.bin", 4096)
    content = jp.sha(str(src))
    c.g(src)
    shutil.move(str(src), str(b / "demo.bin"))
    entry = bin_entry_for(c.g.letter("src"), src, wait=1.0)
    return {"destination_has_copy": jp.sha(str(b / "demo.bin")) == content, "source_exists": src.exists(),
            "source_in_recycle_bin": entry is not None,
            "verdict": "source permanently deleted (not recycled)" if not src.exists() and entry is None else "other"}


def x4_movefile_copy_allowed(c: Ctx) -> dict:
    a, b = c.area("src", "x4"), c.area("dst", "x4")
    src = write(a / "demo.bin", 4096)
    c.g(src)
    ok = kernel32.MoveFileExW(str(src), str(b / "demo.bin"), MOVEFILE_COPY_ALLOWED)
    entry = bin_entry_for(c.g.letter("src"), src, wait=1.0)
    return {"returned": bool(ok), "source_exists": src.exists(), "destination_exists": (b / "demo.bin").exists(),
            "source_in_recycle_bin": entry is not None,
            "verdict": "source permanently deleted (not recycled)" if not src.exists() and entry is None else "other"}


def x5_x6_xmove_and_undo(c: Ctx) -> dict:
    a, b = c.area("src", "x5"), c.area("dst", "x5")
    src = write(a / "report.bin", 64 << 20)
    content = jp.sha(str(src))
    dst = b / "report.bin"
    con = jp.connect(str(c.area("src", "x5j") / "journal.db"))
    ids = jp.plan(con, 5, [("xmove", str(src), str(dst))])
    t = time.perf_counter()
    outcome = jp.run_task(con, ids)
    took = time.perf_counter() - t
    r = row(con, ids[0])
    entry = bin_entry_for(c.g.letter("src"), src)
    x5 = {"outcome": outcome, "trace": states(con, ids[0]), "seconds_64MiB": round(took, 2),
          "destination_identical": dst.exists() and jp.sha(str(dst)) == content,
          "source_gone_from_original": not src.exists(),
          "bin_path_journaled": bool(r["bin_path"]) and r["bin_path"].lower().startswith(f"{c.g.letter('src').lower()}:\\$recycle.bin"),
          "bin_record_names_original": entry is not None,
          "journaled_bin_path_matches_record": entry is not None and r["bin_path"] and ws.normalise(entry.data_path) == ws.normalise(r["bin_path"]),
          "bin_item_identical": bool(r["bin_path"]) and jp.sha(r["bin_path"]) == content,
          "st_dev_differs": os.stat(a).st_dev != os.stat(b).st_dev}
    undo = jp.undo_task(con, 5)
    dst_entry = bin_entry_for(c.g.letter("dst"), dst)
    x6 = {"undo": [u[1] for u in undo], "state": row(con, ids[0])["state"],
          "source_restored_identical": src.exists() and jp.sha(str(src)) == content,
          "file_back_in_place_and_not_in_bin": bin_entry_for(c.g.letter("src"), src, wait=0.2) is None,
          "destination_copy_recycled_on_its_volume": dst_entry is not None and not dst.exists()}
    con.close()
    return {"X5_cross_volume_move": x5, "X6_undo": x6}


def x7_collisions(c: Ctx) -> dict:
    out = {}
    a, b = c.area("src", "x7"), c.area("dst", "x7")
    con = jp.connect(str(c.area("src", "x7j") / "journal.db"))
    # (a) destination exists at execution time
    src = write(a / "one.bin", 1 << 20)
    occupant = b / "one.bin"
    ids = jp.plan(con, 71, [("xmove", str(src), str(occupant))])
    occupant.write_bytes(b"occupant")
    out["a_destination_exists_at_execution"] = {"outcome": jp.run_task(con, ids), "detail": row(con, ids[0])["detail"],
                                                "occupant_untouched": occupant.read_bytes() == b"occupant", "source_intact": src.exists()}
    # (b) destination appears while copying (after the copy, before publish)
    src2 = write(a / "two.bin", 4 << 20)
    dst2 = b / "two.bin"
    ids = jp.plan(con, 72, [("xmove", str(src2), str(dst2))])
    jp.HOOKS["after_verified"] = lambda op: dst2.write_bytes(b"appeared")
    try:
        outcome = jp.run_task(con, ids)
    finally:
        jp.HOOKS.clear()
    out["b_destination_appears_before_publish"] = {
        "outcome": outcome, "detail": row(con, ids[0])["detail"], "trace": states(con, ids[0]),
        "occupant_untouched": dst2.read_bytes() == b"appeared", "source_intact": src2.exists(),
        "partial_removed": not Path(str(dst2) + jp.PARTIAL).exists(),
        "source_not_recycled": bin_entry_for(c.g.letter("src"), src2, wait=0.3) is None}
    con.close()
    return out


def x8_x9_verification_and_source_changes(c: Ctx) -> dict:
    out = {}
    a, b = c.area("src", "x8"), c.area("dst", "x8")
    con = jp.connect(str(c.area("src", "x8j") / "journal.db"))

    def corrupt(op: dict) -> None:
        partial = op["dst"] + jp.PARTIAL
        with open(partial, "r+b") as handle:
            handle.seek(12345)
            byte = handle.read(1)
            handle.seek(12345)
            handle.write(bytes([byte[0] ^ 0xFF]))

    cases = {
        "X8_copy_corrupted_before_verification": ("after_copy", corrupt),
        "X9a_source_appended_during_copy": ("mid_copy", lambda op: open(op["src"], "ab").write(b"late write")),
        "X9b_source_changed_after_publish": ("after_publish", lambda op: open(op["src"], "ab").write(b"late write")),
    }
    for i, (name, (label, hook)) in enumerate(cases.items()):
        src = write(a / f"f{i}.bin", 3 << 20)
        dst = b / f"f{i}.bin"
        ids = jp.plan(con, 80 + i, [("xmove", str(src), str(dst))])
        jp.HOOKS[label] = hook
        try:
            outcome = jp.run_task(con, ids)
        finally:
            jp.HOOKS.clear()
        out[name] = {"outcome": outcome, "detail": row(con, ids[0])["detail"], "trace": states(con, ids[0]),
                     "source_present": src.exists(), "destination_present": dst.exists(),
                     "partial_removed": not Path(str(dst) + jp.PARTIAL).exists(),
                     "source_not_recycled": bin_entry_for(c.g.letter("src"), src, wait=0.3) is None}
    con.close()
    return out


def x10_disk_full(c: Ctx) -> dict:
    a, r = c.area("src", "x10"), c.area("full", "x10")
    free_before = shutil.disk_usage(r).free
    src = write(a / "big.bin", 80 << 20)
    content = jp.sha(str(src))
    preflight_refuses = shutil.disk_usage(r).free < os.path.getsize(src)
    con = jp.connect(str(c.area("src", "x10j") / "journal.db"))
    ids = jp.plan(con, 10, [("xmove", str(src), str(r / "big.bin"))])
    outcome = jp.run_task(con, ids)  # preflight deliberately bypassed to exercise the runtime path
    out = {"free_on_target_MB": round(free_before / 2**20, 1), "file_MB": 80, "preflight_would_refuse": preflight_refuses,
           "outcome": outcome, "detail": row(con, ids[0])["detail"], "trace": states(con, ids[0]),
           "source_intact": src.exists() and jp.sha(str(src)) == content,
           "partial_removed": not (r / ("big.bin" + jp.PARTIAL)).exists(), "final_name_absent": not (r / "big.bin").exists(),
           "free_space_recovered_MB": round(shutil.disk_usage(r).free / 2**20, 1),
           "source_not_recycled": bin_entry_for(c.g.letter("src"), src, wait=0.3) is None}
    con.close()
    return out


XMOVE_KILLS = ["after_started", "mid_copy", "after_copy", "after_verified", "after_publish",
               "after_recycle_started", "after_recycle", "after_source_removed"]
DIR_KILLS = ["mid_copy", "after_publish", "after_recycle_started", "after_recycle"]


def make_tree(root: Path) -> None:
    write(root / "a.txt", 2 << 20)
    write(root / "sub" / "b.bin", 3 << 20)
    write(root / "sub" / "deeper" / "c.bin", 1 << 20)
    (root / "empty").mkdir()


def crash_case(c: Ctx, kind: str, kill_at: str) -> dict:
    c.n += 1
    a, b = c.area("src", f"k{c.n}"), c.area("dst", f"k{c.n}")
    if kind == "xmove":
        src = write(a / "file.bin", 6 << 20)
    else:
        src = a / "folder"
        make_tree(src)
    content = jp.content_digest(str(src))
    bystander = write(b / "other.bin", 1000)
    by_hash = jp.sha(str(bystander))
    dst = b / src.name
    db = str(a / "journal.db")
    con = jp.connect(db)
    ids = jp.plan(con, 1, [(kind, str(src), str(dst))])
    con.close()
    env = dict(os.environ, SYAMI_SPIKE_KILL_AT=kill_at, SYAMI_SPIKE_RECYCLE="real")
    code = subprocess.run([sys.executable, "-c", CHILD, str(REPO), db, ",".join(map(str, ids)), str(c.identity_path), c.sid],
                          env=env).returncode
    info_now = bin_entry_for(c.g.letter("src"), src, wait=0)
    info_later = info_now or bin_entry_for(c.g.letter("src"), src, wait=1.5)
    con = jp.connect(db)
    at_crash = row(con, ids[0])["state"]
    jp.recover(con)
    r = row(con, ids[0])
    after = r["state"]
    in_bin = [e for e in bin_entries(c.g.letter("src")) if os.path.lexists(e.data_path) and jp.content_digest(e.data_path) == content]
    orphan_r = [p for p in Path(ws.bin_folder(c.g.letter("src") + ":")).glob("$R*")
                if jp.content_digest(str(p)) == content] if os.path.isdir(ws.bin_folder(c.g.letter("src") + ":")) else []
    copies = [p for p in (src, dst) if p.exists() and jp.content_digest(str(p)) == content] + in_bin + orphan_r
    partials = list(b.rglob("*" + jp.PARTIAL))
    final_ok = (not dst.exists()) or jp.content_digest(str(dst)) == content
    agrees = {
        "done": dst.exists() and not src.exists(),
        "not_done": src.exists() and not dst.exists(),
        "interrupted_both_exist": src.exists() and dst.exists(),
    }.get(after, False)
    result = {
        "kind": kind, "kill_at": kill_at, "child_exit": code, "journal_state_at_crash": at_crash, "state_after_recovery": after,
        "recovery_detail": r["detail"], "bin_record_present_right_after_kill": info_now is not None,
        "bin_record_present_after_1_5s": info_later is not None,
        "no_data_loss": len(copies) >= 1, "no_incomplete_item_under_final_name": final_ok, "no_partial_left": not partials,
        "bystander_untouched": jp.sha(str(bystander)) == by_hash, "journal_agrees_with_disk": agrees,
    }
    if after == "done":
        result["bin_path_known_after_recovery"] = bool(r["bin_path"])
        undo = jp.undo_task(con, 1)
        result["undo_after_recovery"] = undo[0][1] if undo else "nothing to undo"
        result["undo_restored_identical"] = src.exists() and jp.content_digest(str(src)) == content
    result["all_invariants_hold"] = all(result[k] for k in ("no_data_loss", "no_incomplete_item_under_final_name",
                                                             "no_partial_left", "bystander_untouched", "journal_agrees_with_disk"))
    con.close()
    return result


def x12_folder_move_and_undo(c: Ctx) -> dict:
    a, b = c.area("src", "x12"), c.area("dst", "x12")
    src = a / "Project"
    make_tree(src)
    content = jp.tree_digest(str(src))
    dst = b / "Project"
    con = jp.connect(str(c.area("src", "x12j") / "journal.db"))
    ids = jp.plan(con, 12, [("xmove_dir", str(src), str(dst))])
    outcome = jp.run_task(con, ids)
    r = row(con, ids[0])
    moved = {"outcome": outcome, "trace": states(con, ids[0]), "destination_tree_identical": dst.exists() and jp.tree_digest(str(dst)) == content,
             "source_folder_recycled_as_one_item": bin_entry_for(c.g.letter("src"), src) is not None and not src.exists(),
             "bin_path_journaled": bool(r["bin_path"])}
    undo = jp.undo_task(con, 12)
    moved["undo"] = [u[1] for u in undo]
    moved["source_tree_restored_identical"] = src.exists() and jp.tree_digest(str(src)) == content
    moved["destination_recycled"] = not dst.exists() and bin_entry_for(c.g.letter("dst"), dst) is not None
    con.close()
    return moved


def x13_item_larger_than_bin(c: Ctx) -> dict:
    vol = c.g.volumes["src"]
    cap = max_capacity_mb(vol["volume_unique_id"])
    if cap is None:
        return {"tested": False, "reason": "MaxCapacity for the volume not present in HKCU (Explorer creates it lazily)"}
    size_mb = cap + 16
    if size_mb * 2**20 > shutil.disk_usage(f"{vol['letter']}:\\").free - (64 << 20):
        return {"tested": False, "reason": f"bin capacity {cap} MB too large for the test volume"}
    a = c.area("src", "x13")
    big = write(a / "larger_than_bin.bin", size_mb << 20)
    c.g(big)
    res = ws.recycle(str(big), refuse_permanent=True)
    flags = [f for _, f, _ in res.log.pre_delete]
    return {"tested": True, "bin_max_capacity_mb": cap, "file_mb": size_mb, "pre_delete_flags": [hex(f) for f in flags],
            "recycle_bit_set": any(f & ws.TSF_DELETE_RECYCLE_IF_POSSIBLE for f in flags),
            "refused": not any(allowed for _, _, allowed in res.log.pre_delete), "file_kept": big.exists(),
            "performed_hr": hex(res.performed_hr or 0)}


def x14_exfat(c: Ctx) -> dict:
    s = c.area("exfat", "x14")
    out: dict = {"filesystem": fs_name(c.g.letter("exfat"))}
    f = write(s / "a.bin", 4096)
    id0 = os.stat(f).st_ino
    c.g(f)
    os.rename(f, s / "b.bin")
    id1 = os.stat(s / "b.bin").st_ino
    (s / "sub").mkdir()
    c.g(s / "b.bin")
    os.rename(s / "b.bin", s / "sub" / "b.bin")
    id2 = os.stat(s / "sub" / "b.bin").st_ino
    out["file_id_after_rename_same_folder_kept"] = id0 == id1
    out["file_id_after_move_to_other_folder_kept"] = id1 == id2
    target = 1_700_000_000_123_456_789
    os.utime(s / "sub" / "b.bin", ns=(target, target))
    got = os.stat(s / "sub" / "b.bin").st_mtime_ns
    out["mtime_resolution_ns"] = abs(got - target) if got != target else 0
    out["mtime_set_vs_read_ns"] = [target, got]
    g = write(s / "recycle_me.bin", 4096)
    c.g(g)
    res = ws.recycle(str(g), refuse_permanent=True)
    out["recycle"] = {"pre_delete_flags": [hex(fl) for _, fl, _ in res.log.pre_delete], "kept": g.exists(),
                      "bin_item": res.bin_item is not None}
    # cross-volume journaled move NTFS -> exFAT
    a = c.area("src", "x14")
    src = write(a / "to_exfat.bin", 2 << 20)
    con = jp.connect(str(a / "journal.db"))
    ids = jp.plan(con, 14, [("xmove", str(src), str(s / "to_exfat.bin"))])
    out["xmove_ntfs_to_exfat"] = {"outcome": jp.run_task(con, ids), "trace": states(con, ids[0])}
    con.close()
    return out


def c_bin_count() -> int:
    return len(ws.list_bin("C:"))


def redact(obj, ctx: Ctx):
    text = json.dumps(obj)
    text = text.replace(ctx.sid, "<SID>")
    home = os.path.expanduser("~")
    text = text.replace(json.dumps(home)[1:-1], "%USERPROFILE%").replace(home, "%USERPROFILE%")
    return json.loads(text)


def main() -> None:
    identity = Path(sys.argv[1])
    c = Ctx(identity)
    c_bin_before = c_bin_count()
    for role in c.g.volumes:
        root = c.g.root(role)
        if root.exists():
            raise SystemExit(f"{root} already exists; use a fresh VHDX")
        root.mkdir()
    results: dict = {"python": sys.version.split()[0], "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    steps = [
        ("X0_identity", x0_identity), ("X1_same_volume_move", x1_same_volume_move),
        ("X2_cross_volume_rename", x2_cross_volume_rename), ("X3_shutil_move_cross_volume", x3_shutil_move_cross_volume),
        ("X4_MoveFileEx_COPY_ALLOWED", x4_movefile_copy_allowed), ("X5_X6", x5_x6_xmove_and_undo),
        ("X7_collisions", x7_collisions), ("X8_X9", x8_x9_verification_and_source_changes),
        ("X10_disk_full", x10_disk_full), ("X12_folder_move_and_undo", x12_folder_move_and_undo),
        ("X13_item_larger_than_bin", x13_item_larger_than_bin), ("X14_exfat", x14_exfat),
    ]
    for name, fn in steps:
        try:
            results[name] = fn(c)
        except NotTestVolume:
            raise
        except Exception as exc:  # record and continue; a spike reports failures, it does not hide them
            results[name] = {"error": f"{type(exc).__name__}: {exc}"}
        print(name, json.dumps(results[name])[:400])
    matrix = [crash_case(c, "xmove", k) for k in XMOVE_KILLS] + [crash_case(c, "xmove_dir", k) for k in DIR_KILLS]
    for m in matrix:
        print(("OK   " if m["all_invariants_hold"] else "FAIL ") + f"{m['kind']:9} kill@{m['kill_at']:22} {m['journal_state_at_crash']:>16} -> "
              f"{m['state_after_recovery']:22} {m.get('undo_after_recovery', '')}")
    results["X11_crash_matrix"] = matrix
    results["guard_checks"] = c.g.checks
    results["c_drive_recycle_bin_items_before_after"] = [c_bin_before, c_bin_count()]
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(redact(results, c), indent=2), encoding="utf-8")
    print("guard checks:", c.g.checks, "| C: bin items before/after:", c_bin_before, c_bin_count())
    print("report:", RESULTS)


if __name__ == "__main__":
    main()
