"""M1 round 2 (E22): Syami's own process footprint, for the hardware-profile estimates.
Read-only use of the production embedder (local files only, no network); not product code.

Each stage runs in a FRESH child process so import order and caches do not leak between stages:
  python      bare interpreter
  syami       import of the Syami package's search and indexing modules (no model)
  torch       import torch
  embedder    load MiniLM (the shipped embedding model) and embed one query
  embed_batch embed 256 synthetic chunks (indexing-like load)

    .venv\\Scripts\\python spikes\\m1\\resources\\footprint_probe.py
Writes spikes/m1/results/footprint_probe.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results" / "footprint_probe.json"

CHILD = r"""
import ctypes, ctypes.wintypes as wt, json, os, sys, time
os.environ["HF_HUB_OFFLINE"] = "1"
class PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD)] + [(n, ctypes.c_size_t) for n in (
        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
        "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]
def mem():
    p = PMC(); p.cb = ctypes.sizeof(p)
    k32 = ctypes.WinDLL("kernel32"); k32.GetCurrentProcess.restype = wt.HANDLE  # pseudo-handle -1, pointer-sized
    psapi = ctypes.WinDLL("psapi"); psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
    if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(p), p.cb):
        raise OSError("GetProcessMemoryInfo failed")
    return {"working_set_mb": round(p.WorkingSetSize / 2**20), "peak_working_set_mb": round(p.PeakWorkingSetSize / 2**20),
            "private_mb": round(p.PrivateUsage / 2**20)}
stage = sys.argv[1]
t = time.perf_counter()
if stage in ("syami",):
    import syami.application.search, syami.application.indexing  # noqa
if stage in ("torch",):
    import torch  # noqa
if stage in ("embedder", "embed_batch"):
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder
    e = SentenceTransformerEmbedder()
    e.embed_query("notes about transformers")
    load_s = time.perf_counter() - t
    if stage == "embed_batch":
        t2 = time.perf_counter()
        e.embed_chunks(["chunk %d about quarterly budgets, lecture notes and travel plans " % i * 8 for i in range(256)])
        print(json.dumps({"stage": stage, "load_and_first_query_s": round(load_s, 2), "embed_256_chunks_s": round(time.perf_counter() - t2, 2), **mem()}))
        sys.exit()
print(json.dumps({"stage": stage, "seconds": round(time.perf_counter() - t, 2), **mem()}))
"""


def main() -> None:
    rows = []
    for stage in ("python", "syami", "torch", "embedder", "embed_batch"):
        out = subprocess.run([sys.executable, "-c", CHILD, stage], capture_output=True, text=True)
        line = (out.stdout.strip().splitlines() or [""])[-1]
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            rows.append({"stage": stage, "error": (out.stderr or out.stdout)[-400:]})
        print(rows[-1])
    RESULTS.write_text(json.dumps({"python": sys.version.split()[0], "stages": rows}, indent=2), encoding="utf-8")
    print("report:", RESULTS)


if __name__ == "__main__":
    main()
