"""M1 spike 5: model-store facts on this machine. Read-only towards existing models; no downloads.
Not product code.

- The cached MiniLM: Hugging Face revision, files, sizes, SHA-256 (what a catalog entry would pin).
- SHA-256 throughput, measured by verifying the largest existing Ollama blob against the digest in
  its own file name (read-only).
- Windows file locking: can a memory-mapped model file be deleted or replaced while loaded?
- Path-length budget of the proposed %LOCALAPPDATA%\\Syami\\models layout (LongPathsEnabled = 0 here).

Run from the repository root:  .venv\\Scripts\\python spikes\\m1\\models\\model_store_probe.py
Writes spikes/m1/results/model_store_probe.json.
"""
from __future__ import annotations

import hashlib
import json
import mmap
import os
import shutil
import tempfile
import time
from typing import Any
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results" / "model_store_probe.json"


def sha256(path: Path, block: int = 8 << 20) -> tuple[str, float]:
    digest = hashlib.sha256()
    start = time.perf_counter()
    with open(path, "rb") as handle:
        while chunk := handle.read(block):
            digest.update(chunk)
    return digest.hexdigest(), time.perf_counter() - start


def minilm() -> dict:
    root = Path.home() / ".cache" / "huggingface" / "hub" / "models--sentence-transformers--all-MiniLM-L6-v2"
    if not root.exists():
        return {"present": False}
    ref = (root / "refs" / "main").read_text().strip() if (root / "refs" / "main").exists() else None
    snaps = list((root / "snapshots").iterdir())
    files: list[dict[str, Any]] = []
    for snap in snaps:
        for f in sorted(snap.rglob("*")):
            if f.is_file():
                real = f.resolve()
                files.append({"file": str(f.relative_to(snap)), "bytes": real.stat().st_size,
                              "is_symlink": f.is_symlink(), "sha256": sha256(real)[0][:16] + "…"})
    weights = [f["file"] for f in files if f["file"].endswith((".bin", ".safetensors", ".onnx", ".pt", ".h5", ".msgpack"))]
    return {"present": True, "revision_main": ref, "snapshots": [s.name for s in snaps], "file_count": len(files),
            "total_mb": round(sum(f["bytes"] for f in files) / 1e6, 1), "weight_files": weights,
            "cache_path_length": len(str(snaps[0])) if snaps else None, "files": files}


def ollama_blob_verification() -> dict:
    blobs = Path.home() / ".ollama" / "models" / "blobs"
    if not blobs.exists():
        return {"present": False}
    biggest = max(blobs.iterdir(), key=lambda p: p.stat().st_size)
    expected = biggest.name.split("-", 1)[1]
    actual, seconds = sha256(biggest)
    size = biggest.stat().st_size
    return {"present": True, "blob_gb": round(size / 1e9, 2), "digest_matches_name": actual == expected,
            "seconds": round(seconds, 2), "mb_per_s": round(size / 1e6 / seconds)}


def locking() -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="syami_m1_models_"))
    model = tmp / "model.gguf"
    model.write_bytes(os.urandom(4 << 20))
    out = {}

    def replace_model() -> None:
        (tmp / "new.gguf").write_bytes(b"x")
        os.replace(tmp / "new.gguf", model)

    with open(model, "rb") as handle:
        mm = mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ)
        for name, fn in [("delete_while_mapped", lambda: os.remove(model)),
                         ("rename_while_mapped", lambda: os.rename(model, tmp / "renamed.gguf")),
                         ("replace_while_mapped", replace_model)]:
            try:
                fn()
                out[name] = "allowed"
            except OSError as exc:
                out[name] = f"refused (winerror {exc.winerror})"
        mm.close()
    out["delete_after_unmap"] = "allowed" if (os.remove(model) is None and not model.exists()) else "failed"
    shutil.rmtree(tmp)
    return out


def path_budget() -> dict:
    base = os.path.join(os.environ["LOCALAPPDATA"], "Syami", "models")
    example = os.path.join(base, "llm-qwen3.5-4b-instruct-q4_k_m", "a" * 40, "Qwen3.5-4B-Instruct-Q4_K_M.gguf")
    return {"base": base.replace(os.environ["USERPROFILE"], "%USERPROFILE%"), "base_length": len(base),
            "example_file_length": len(example), "max_path": 260,
            "note": "a longer Windows user name than this machine's; each extra character of the profile path reduces the budget"}


def main() -> None:
    report = {"minilm": minilm(), "hash_throughput": ollama_blob_verification(), "locking": locking(),
              "path_budget": path_budget(),
              "disk_free_gb": round(shutil.disk_usage(os.environ["LOCALAPPDATA"]).free / 1e9, 1)}
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=2), encoding="utf-8")
    slim = dict(report)
    slim["minilm"] = {k: v for k, v in report["minilm"].items() if k != "files"}
    print(json.dumps(slim, indent=2))


if __name__ == "__main__":
    main()
