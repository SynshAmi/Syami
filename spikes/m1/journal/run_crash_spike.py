"""M1 spike 3: kill the executor at every step of every operation kind, recover, and check the
invariants. Also: a batch with a failure, undo after partial completion, and journaling cost.

Run from the repository root:  .venv\\Scripts\\python spikes\\m1\\journal\\run_crash_spike.py
Writes spikes/m1/results/crash_spike.json. Disposable files in %TEMP% only.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))  # repository root
from spikes.m1.journal import journal_proto as jp  # noqa: E402

RESULTS = HERE.parent / "results" / "crash_spike.json"
KILL_POINTS = {
    "rename": ["after_started", "after_rename"],
    "copy": ["after_started", "mid_copy", "after_copy", "after_verified", "after_publish"],
    "xmove": ["after_started", "mid_copy", "after_copy", "after_verified", "after_publish", "after_recycle", "after_source_removed"],
}

CHILD = """
import sys, os
sys.path.insert(0, sys.argv[1])
from spikes.m1.journal import journal_proto as jp
con = jp.connect(sys.argv[2])
jp.run_task(con, [int(x) for x in sys.argv[3].split(',')])
"""


def scenario(kind: str, kill_at: str) -> dict:
    root = Path(tempfile.mkdtemp(prefix="syami_m1_crash_"))
    os.environ["SYAMI_SPIKE_FAKE_BIN"] = str(root / "bin")
    src = root / "src" / "file.bin"
    src.parent.mkdir()
    src.write_bytes(os.urandom(3 * 1024 * 1024 + 17))
    content = jp.sha(str(src))
    bystander = root / "dst" / "other.bin"
    bystander.parent.mkdir()
    bystander.write_bytes(b"do not touch")
    dst = root / "dst" / "file.bin"
    db = str(root / "journal.db")
    con = jp.connect(db)
    ids = jp.plan(con, 1, [(kind, str(src), str(dst))])
    con.close()
    env = dict(os.environ, SYAMI_SPIKE_KILL_AT=kill_at)
    code = subprocess.run([sys.executable, "-c", CHILD, str(HERE.parents[2]), db, ",".join(map(str, ids))], env=env).returncode
    con = jp.connect(db)
    state_before = con.execute("SELECT state FROM ops").fetchone()[0]
    changes = jp.recover(con)
    state_after = con.execute("SELECT state FROM ops").fetchone()[0]
    # Invariants
    bin_files = list((root / "bin").glob("*")) if (root / "bin").exists() else []
    copies = [p for p in [src, dst, *bin_files] if p.exists() and jp.sha(str(p)) == content]
    partials = list(root.rglob("*" + jp.PARTIAL))
    final_ok = (not dst.exists()) or jp.sha(str(dst)) == content
    fs_matches_state = {
        "done": dst.exists() and (kind == "copy" or not src.exists()),
        "not_done": src.exists() and not dst.exists(),
        "interrupted_both_exist": src.exists() and dst.exists(),
    }.get(state_after, False)
    row = {
        "kind": kind, "kill_at": kill_at, "child_exit": code, "journal_state_at_crash": state_before,
        "state_after_recovery": state_after,
        "no_data_loss": len(copies) >= 1,
        "no_incomplete_file_under_final_name": final_ok,
        "no_partial_left": not partials,
        "bystander_untouched": bystander.read_bytes() == b"do not touch",
        "journal_agrees_with_disk": fs_matches_state,
    }
    row["all_invariants_hold"] = all(v for k, v in row.items() if k.startswith(("no_", "bystander", "journal_agrees")))
    con.close()
    shutil.rmtree(root)
    return row


def batch_and_undo() -> dict:
    root = Path(tempfile.mkdtemp(prefix="syami_m1_batch_"))
    os.environ["SYAMI_SPIKE_FAKE_BIN"] = str(root / "bin")
    (root / "bin").mkdir()
    src_dir, dst_dir = root / "Downloads", root / "Sorted"
    src_dir.mkdir(); dst_dir.mkdir()
    names = [f"f{i}.pdf" for i in range(6)]
    for n in names:
        (src_dir / n).write_bytes(os.urandom(1000))
    (dst_dir / "f3.pdf").write_bytes(b"pre-existing")  # appears after planning in reality; here it exists before execution
    before = {p.name: jp.sha(str(p)) for p in src_dir.iterdir()}
    con = jp.connect(str(root / "j.db"))
    ids = jp.plan(con, 7, [("rename", str(src_dir / n), str(dst_dir / n)) for n in names])
    (src_dir / "f4.pdf").write_bytes(os.urandom(1000))  # changed after preview
    outcomes = jp.run_task(con, ids, stop_on_failure=True)
    undo = jp.undo_task(con, 7)
    after = {p.name: jp.sha(str(p)) for p in src_dir.iterdir()}
    restored = all(after.get(n) == h for n, h in before.items() if n not in ("f3.pdf", "f4.pdf"))
    occupant_ok = (dst_dir / "f3.pdf").read_bytes() == b"pre-existing"
    changed_kept = (src_dir / "f4.pdf").exists()
    con.close()
    shutil.rmtree(root)
    return {"outcomes": outcomes, "undo": [u[1] for u in undo], "undone_files_restored_exactly": restored,
            "pre_existing_destination_untouched": occupant_ok, "changed_source_left_in_place": changed_kept}


def journal_cost(n: int = 300) -> dict:
    root = Path(tempfile.mkdtemp(prefix="syami_m1_cost_"))
    for i in range(n):
        (root / f"a{i}").write_bytes(b"x")
    start = time.perf_counter()
    for i in range(n):
        os.rename(root / f"a{i}", root / f"b{i}")
    bare = (time.perf_counter() - start) / n * 1000
    con = jp.connect(str(root / "j.db"))
    ids = jp.plan(con, 1, [("rename", str(root / f"b{i}"), str(root / f"c{i}")) for i in range(n)])
    start = time.perf_counter()
    jp.run_task(con, ids)
    journaled = (time.perf_counter() - start) / n * 1000
    con.close()
    shutil.rmtree(root)
    return {"renames": n, "ms_per_rename_bare": round(bare, 3), "ms_per_rename_journaled_sync_full": round(journaled, 3)}


def main() -> None:
    rows = [scenario(kind, point) for kind, points in KILL_POINTS.items() for point in points]
    for r in rows:
        print(("OK   " if r["all_invariants_hold"] else "FAIL ") + f"{r['kind']:6} kill@{r['kill_at']:22} {r['journal_state_at_crash']:>10} -> {r['state_after_recovery']}")
    batch = batch_and_undo()
    print("batch:", batch)
    cost = journal_cost()
    print("cost:", cost)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps({"python": sys.version.split()[0], "crash_matrix": rows, "batch_and_undo": batch,
                                   "journal_cost": cost}, indent=2), encoding="utf-8")
    print("report:", RESULTS)


if __name__ == "__main__":
    main()
