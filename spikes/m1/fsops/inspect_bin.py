"""List Recycle Bin entries deleted in the last N minutes (default 60), for spike diagnosis."""
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parents[3]))  # repository root
from spikes.m1.fsops import winshell as ws  # noqa: E402
import datetime
import os
import sys


minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 60
now = datetime.datetime.now(datetime.timezone.utc)
for entry in ws.list_bin():
    if (now - entry.deleted_at).total_seconds() < minutes * 60:
        print(entry.deleted_at.isoformat(timespec="seconds"), entry.size, len(entry.original_path),
              repr(entry.original_path[:90] + ("..." if len(entry.original_path) > 90 else "")),
              os.path.basename(entry.data_path), "data_exists=", os.path.exists(entry.data_path))
