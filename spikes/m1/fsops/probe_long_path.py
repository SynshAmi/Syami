"""Probe: does recycling a path longer than 260 characters reliably reach the Recycle Bin?
Repeats N times; polls the bin for the item's $I record for up to 5 s; reports the bin item the
shell returned. Disposable files only; cleans up its own bin entries."""
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))  # repository root
from spikes.m1.fsops import winshell as ws  # noqa: E402
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
root = tempfile.mkdtemp(prefix="syami_m1_long_")
rows = []
for i in range(N):
    deep = os.path.join(root, f"t{i}", *(["d" * 40] * 6), "long_name_file.txt")
    os.makedirs("\\\\?\\" + os.path.dirname(deep), exist_ok=True)
    Path("\\\\?\\" + deep).write_bytes(b"x" * 64)
    r = ws.recycle(deep)
    found_after = None
    start = time.perf_counter()
    while time.perf_counter() - start < 5:
        if any(ws.normalise(e.original_path) == ws.normalise(deep) for e in ws.list_bin()):
            found_after = time.perf_counter() - start
            break
        time.sleep(0.05)
    bin_item = r.bin_item
    rows.append((i, os.path.exists("\\\\?\\" + deep), hex(r.performed_hr or 0), bin_item is not None,
                 bin_item is not None and os.path.exists(bin_item), found_after))
for row in rows:
    print("run %d: source_exists=%s hr=%s shell_reported_bin_item=%s bin_item_exists=%s $I_found_after_s=%s" % row)
shutil.rmtree("\\\\?\\" + root, ignore_errors=True)
subprocess.run([sys.executable, str(Path(__file__).with_name("cleanup_bin.py"))], cwd=Path(__file__).parent, check=True)
