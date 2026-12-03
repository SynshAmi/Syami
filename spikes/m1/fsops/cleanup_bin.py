"""Remove this spike's own leftovers from the Recycle Bin: entries whose original path contains
the spike's temporary-folder marker. Nothing else in the bin is touched."""
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))  # repository root
from spikes.m1.fsops import winshell as ws  # noqa: E402
import os
import shutil


MARKER = "syami_m1_"
removed = 0
for entry in ws.list_bin():
    if MARKER in entry.original_path:
        if os.path.isdir(entry.data_path):
            shutil.rmtree("\\\\?\\" + entry.data_path)
        elif os.path.exists(entry.data_path):
            os.remove(entry.data_path)
        os.remove(entry.info_path)
        removed += 1
print("removed spike entries:", removed)
