"""M1 round 3 (O-033): how the Recycle Bin accounts for a recycled item, measured on C:.

Recycles three disposable files and one small folder from a fresh %TEMP%\\syami_m1_binacct_* folder,
reads SHQueryRecycleBinW before, immediately after and 300 ms after, then restores each item at once
and deletes the temp folder. Aborts unless the C: bin is empty, so no user item is ever involved.
Run as executed on 2026-12-03 (it was first run inline and saved here unchanged for reproducibility):

    .venv\\Scripts\\python spikes\\m1\\fsops\\probe_bin_accounting.py
Writes spikes/m1/results/bin_accounting_probe.json.
"""
import sys, os, time, tempfile, shutil, json
from pathlib import Path
sys.path.insert(0, ".")
from spikes.m1.fsops import winshell as ws
size0, n0 = ws.query_bin("C:\\")
assert n0 == 0, "bin not empty: aborting to avoid touching user items"
root = Path(tempfile.mkdtemp(prefix="syami_m1_binacct_"))
cases = {"1000 B file": 1000, "4097 B file": 4097, "100000 B file": 100000, "folder 3 x 10000 B": None}
out = {}
for name, n in cases.items():
    if n is None:
        item = root / "folder"; item.mkdir()
        for i in range(3): (item / f"f{i}.bin").write_bytes(os.urandom(10000))
        logical = 30000
    else:
        item = root / f"{n}.bin"; item.write_bytes(os.urandom(n)); logical = n
    before = ws.query_bin("C:\\")
    t = time.perf_counter(); r = ws.recycle(str(item)); took = time.perf_counter() - t
    immediately = ws.query_bin("C:\\")
    time.sleep(0.3)
    later = ws.query_bin("C:\\")
    out[name] = {"logical_bytes": logical, "recycle_ms": round(took * 1000, 1),
                 "bin_size_delta_immediately": immediately[0] - before[0], "bin_count_delta_immediately": immediately[1] - before[1],
                 "bin_size_delta_after_300ms": later[0] - before[0], "bin_count_delta_after_300ms": later[1] - before[1],
                 "bin_item_reported": bool(r.bin_item)}
    # restore immediately (validated as in round 1), then the test item is deleted with its temp folder
    entry = None
    for _ in range(40):
        entry = next((e for e in ws.list_bin("C:") if ws.normalise(e.original_path) == ws.normalise(str(item))), None)
        if entry: break
        time.sleep(0.05)
    assert entry is not None
    out[name]["$I_size_field"] = entry.size
    assert ws.restore_by_move(entry) == 0
shutil.rmtree(root)
print(json.dumps(out, indent=1))
print("bin after:", ws.query_bin("C:\\"), "| temp root exists:", root.exists())
json.dump(out, open("spikes/m1/results/bin_accounting_probe.json", "w", encoding="utf-8", newline="\n"), indent=2)
