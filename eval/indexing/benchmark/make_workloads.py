"""Copies deterministic samples of real folders into benchmark workloads (originals are only read).

    python make_workloads.py <new folder> <fixtures> <code project> <website build> <driving photos and labels> <Syami repository>

The 2026-12 runs used the owner's own folders, so other sources give other files: compare versions on your own copies.
"""
import json, shutil, sys
from pathlib import Path

OUT, E2E, CODE, SITE, ADS, REPO = map(Path, sys.argv[1:7])
EVAL = REPO / "eval"
if OUT.exists():
    raise SystemExit(f"{OUT} already exists")
SKIP = ("\\.venv\\", "\\site-packages\\", "\\node_modules\\", "\\__pycache__\\", "\\lancedb\\", "\\.git\\")


def pick(root, exts, n, stride=1, offset=0):
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in exts
                   and not any(s in str(p) for s in SKIP))
    return files[offset::stride][:n]


def copy(workload, label, files):
    manifest = []
    for i, f in enumerate(files):
        dest = OUT / workload / label / f"{i:04d}_{f.name}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest)
        manifest.append(str(f))
    return manifest


m = {}
m["text"] = (copy("text", "notes_txt", pick(E2E, {".txt"}, 600, 8))
             + copy("text", "notes_md", pick(E2E, {".md"}, 400, 4))
             + copy("text", "tables_csv", pick(E2E, {".csv"}, 200, 7))
             + copy("text", "code_py", pick(CODE, {".py"}, 150, 40))
             + copy("text", "code_js", pick(E2E, {".js"}, 100, 50))
             + copy("text", "docs_md", pick(REPO / "docs", {".md"}, 60)))
m["documents"] = (copy("documents", "pdf", pick(EVAL, {".pdf"}, 550))
                  + copy("documents", "docx", pick(EVAL, {".docx"}, 332))
                  + copy("documents", "pptx", pick(EVAL, {".pptx"}, 323)))
m["images"] = (copy("images", "photos", pick(ADS / "nuscenes/sweeps/CAM_FRONT", {".jpg"}, 300, 6))
               + copy("images", "screens", pick(CODE, {".png"}, 120, 2)))
m["mixed"] = (copy("mixed", "docs", pick(EVAL, {".pdf", ".docx", ".pptx"}, 300, 4, 1))
              + copy("mixed", "notes", pick(E2E, {".txt", ".md"}, 300, 15, 3))
              + copy("mixed", "photos", pick(ADS / "nuscenes/sweeps/CAM_BACK", {".jpg"}, 150, 12))
              + copy("mixed", "labels_json", pick(ADS / "iddaw/IDDAW/train", {".json"}, 200, 19))
              + copy("mixed", "site_js", pick(SITE, {".js"}, 80, 2)))
# The repeated text A/B: the first 400 notes and the first 100 tables of "text".
for label, n in (("notes_txt", 400), ("tables_csv", 100)):
    (OUT / "textab" / label).mkdir(parents=True)
    for f in sorted((OUT / "text" / label).iterdir())[:n]:
        shutil.copy2(f, OUT / "textab" / label / f.name)
(OUT / "manifest.json").write_text(json.dumps(m, indent=1))
print({k: len(v) for k, v in m.items()})
