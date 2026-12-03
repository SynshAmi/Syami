"""M1 round 2 (disposable): Recycle Bin capacity on a test VHDX volume.

    .venv\\Scripts\\python spikes\\m1\\xdrive\\probe_bin_capacity.py <identity.json> [nuke]

Default: documented SHQueryRecycleBinW + the per-volume MaxCapacity setting, then a pre-check
decision for items of several sizes. With 'nuke': try one oversize recycle with
FOF_WANTNUKEWARNING in a child process (it may raise a confirmation dialog; the parent kills the
child after 20 s). All files live in <src>:\\syami_m1_x\\cap\\ and pass through the volume guard.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO))
from spikes.m1.fsops import winshell as ws  # noqa: E402
from spikes.m1.xdrive.volguard import Guard  # noqa: E402

CHILD = """
import sys, os, json
sys.path.insert(0, sys.argv[1])
from spikes.m1.fsops import winshell as ws
from spikes.m1.xdrive.volguard import Guard
g = Guard(sys.argv[2], ws.current_user_sid())
p = sys.argv[3]
g(p)
r = ws.recycle(p, refuse_permanent=True, extra_flags=ws.FOF_WANTNUKEWARNING)
print(json.dumps({"flags": [hex(f) for _, f, _ in r.log.pre_delete], "post": [hex(h) for _, h, _ in r.log.post_delete],
                  "bin_item": bool(r.bin_item), "performed_hr": hex(r.performed_hr or 0), "exists_after": r.exists_after}))
"""


def main() -> None:
    identity = sys.argv[1]
    g = Guard(identity, ws.current_user_sid())
    vol = g.volumes["src"]
    letter = vol["letter"]
    guid = vol["volume_unique_id"][vol["volume_unique_id"].index("{"):vol["volume_unique_id"].index("}") + 1]
    size, items = ws.query_bin(f"{letter}:\\")
    settings = ws.bin_settings(guid)
    cap = settings.get("MaxCapacity", 0) << 20
    out: dict = {"bin_bytes": size, "bin_items": items, "settings": settings}
    out["precheck"] = {f"{mb} MB": ("refuse: larger than the Recycle Bin" if (mb << 20) > cap
                                    else "warn: Windows will permanently remove older Recycle Bin items" if size + (mb << 20) > cap
                                    else "ok") for mb in (10, 40, 120, 160)}
    if len(sys.argv) > 2 and sys.argv[2] == "nuke":
        folder = g.root("src") / "cap"
        folder.mkdir(exist_ok=True)
        p = folder / "oversize_nukewarning.bin"
        p.write_bytes(os.urandom((settings["MaxCapacity"] + 16) << 20))
        try:
            res = subprocess.run([sys.executable, "-c", CHILD, str(REPO), identity, str(p)], capture_output=True, text=True, timeout=20)
            out["nuke_warning"] = {"child": res.stdout.strip() or res.stderr.strip()[-300:], "file_kept": p.exists()}
        except subprocess.TimeoutExpired:
            out["nuke_warning"] = {"child": "timed out (a dialog was probably waiting); child killed", "file_kept": p.exists()}
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
