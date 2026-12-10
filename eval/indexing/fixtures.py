"""Deterministic disposable fixtures for the S0 indexing baseline (SYAMI_INDEXING_PLAN_REVIEW.md §3.1).

Fixtures are written to a folder the caller names, which must be outside %TEMP% and %LOCALAPPDATA%
(mandatory scan exclusions) and outside the repository (editor file watchers would churn on 100k files).
No user file is read or written. The synthetic evaluation corpus (eval/build_corpus.py, seed 20261130) is
the source of realistic PDF/DOCX/PPTX/TXT/MD documents; each corpus document carries a unique
content-only phrase, which the probes use as a known query.
"""
from __future__ import annotations

import json
import os
import random
import shutil
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "eval" / "data" / "generated" / "corpus"

WORDS = ("analysis budget kernel lecture invoice gradient sensor ledger thesis cluster pipeline semester "
         "harvest quarterly vendor protocol syllabus matrix tensor archive receipt warranty itinerary recipe "
         "chapter outline journal contract appendix figure dataset estimate forecast summary portfolio "
         "assignment manuscript transcript catalogue inventory mileage payroll calendar schedule").split()


@dataclass
class KnownQuery:
    query: str  # content-only text (never part of the file or folder name)
    relpath: str  # one file expected to answer it (relative to the fixture root)
    position: str  # early | late | nested (where its folder sits in the walk)


@dataclass
class Fixture:
    root: Path
    files: int = 0
    supported: int = 0
    unsupported: int = 0
    excluded: int = 0
    bytes: int = 0
    queries: list[KnownQuery] = field(default_factory=list)

    def save(self) -> None:
        data = {"files": self.files, "supported": self.supported, "unsupported": self.unsupported,
                "excluded": self.excluded, "bytes": self.bytes, "queries": [q.__dict__ for q in self.queries]}
        (self.root.parent / (self.root.name + ".fixture.json")).write_text(json.dumps(data, indent=1), encoding="utf-8")


def _ensure_corpus() -> list[dict]:
    manifest = CORPUS / "manifest.json"
    if not manifest.exists():
        raise SystemExit("Build the evaluation corpus first: .venv\\Scripts\\python eval\\build_corpus.py")
    return json.loads(manifest.read_text(encoding="utf-8"))["documents"]


def _new(root: Path) -> Path:
    root = root.resolve()
    if root.exists() and any(root.iterdir()):
        raise SystemExit(f"{root} must be empty or absent")
    temp = Path(os.environ.get("TEMP", "")).resolve()
    local = Path(os.environ.get("LOCALAPPDATA", "")).resolve()
    def within(path: Path, parent: Path) -> bool:  # component-aware ("Syami_S0" is not inside "Syami")
        try:
            return os.path.commonpath([os.path.normcase(str(path)), os.path.normcase(str(parent))]) == os.path.normcase(str(parent))
        except ValueError:
            return False

    if any(within(root, parent) for parent in (temp, local, ROOT)):
        raise SystemExit(f"{root} is inside %TEMP%, %LOCALAPPDATA% or the repository")
    root.mkdir(parents=True, exist_ok=True)
    return root


_SYLLABLES = ("bra", "cel", "dor", "fen", "gal", "hiv", "jor", "kel", "lum", "mav", "nor", "pel", "quin", "rav",
              "sol", "tam", "ulv", "ven", "wis", "yar", "zon", "thal", "mir", "dex")


def phrase(index: int, salt: int) -> str:
    """A unique three-pseudo-word phrase (letters only, so the planner reads it as words, not an identifier)."""
    words = []
    value = index * 7919 + salt * 104729
    for _ in range(3):
        a, value = value % len(_SYLLABLES), value // len(_SYLLABLES)
        b, value = value % len(_SYLLABLES), value // len(_SYLLABLES)
        c, value = (value + index) % len(_SYLLABLES), value // len(_SYLLABLES) + index + 1
        words.append(_SYLLABLES[a] + _SYLLABLES[b] + _SYLLABLES[c])
    return " ".join(words)


def _text(rng: random.Random, words: int, token: str) -> str:
    body = " ".join(rng.choice(WORDS) for _ in range(words))
    lines = [body[i:i + 90] for i in range(0, len(body), 90)]
    lines.insert(rng.randrange(len(lines) + 1), f"Reference marker {token} appears only inside this file.")
    return "\n".join(lines) + "\n"


def _write(path: Path, data: bytes | str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    path.write_bytes(data)
    return len(data)


def build_small(root: Path) -> Fixture:
    """The 310-document synthetic corpus as-is: realistic formats, folders and known queries."""
    root = _new(root)
    documents = _ensure_corpus()
    fixture = Fixture(root)
    for document in documents:
        source = CORPUS / document["relpath"]
        target = root / document["relpath"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        fixture.files += 1
        fixture.supported += 1
        fixture.bytes += source.stat().st_size
    ordered = sorted(documents, key=lambda d: d["relpath"].lower())
    picks = [("early", ordered[0]), ("late", ordered[-1])]
    nested = [d for d in ordered if d["relpath"].lower().startswith("college/") and d["relpath"].count("/") >= 2]
    if nested:
        picks.append(("nested", nested[len(nested) // 2]))
    picks += [("spread", ordered[i]) for i in (len(ordered) // 4, len(ordered) // 2, 3 * len(ordered) // 4)]
    fixture.queries = [KnownQuery(d["phrase"], d["relpath"], pos) for pos, d in picks]
    fixture.save()
    return fixture


def build_large(root: Path, seed: int = 7, scale: float = 1.0) -> Fixture:
    """A large mixed tree (about 80k entries at scale 1): deep and wide folders, one flat folder of 20k
    entries, unsupported binaries, excluded dependency/VCS folders, a few multi-megabyte text files,
    three copies of the realistic corpus, and generated text documents with unique markers."""
    root = _new(root)
    rng = random.Random(seed)
    fixture = Fixture(root)
    n = lambda k: max(1, int(k * scale))  # noqa: E731

    def add(path: Path, data: bytes | str, kind: str) -> None:
        fixture.bytes += _write(path, data)
        fixture.files += 1
        if kind == "supported":
            fixture.supported += 1
        elif kind == "unsupported":
            fixture.unsupported += 1
        else:
            fixture.excluded += 1

    documents = _ensure_corpus()
    for copy in range(3):
        base = root / ("Archive" if copy == 0 else "Backup") / f"set{copy}"
        for document in documents:
            target = base / document["relpath"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(CORPUS / document["relpath"], target)
            fixture.files += 1
            fixture.supported += 1
            fixture.bytes += target.stat().st_size

    # Deep tree of generated documents: Projects/p{i}/s{j}/... up to 7 levels.
    markers: list[tuple[str, str]] = []
    for i in range(n(6000)):
        depth = rng.randint(1, 7)
        parts = ["Projects"] + [f"lvl{d}_{rng.randrange(6)}" for d in range(depth)]
        ext = rng.choice([".txt", ".md", ".txt", ".csv"])
        token = phrase(i, 1)
        relpath = Path(*parts) / f"note_{i:05d}{ext}"
        add(root / relpath, _text(rng, rng.randint(150, 2500), token), "supported")
        markers.append((token, str(relpath).replace(os.sep, "/")))
    # Wide folder: Media/ with many unsupported binaries.
    for i in range(n(30000)):
        add(root / "Media" / f"g{i // 1000:02d}" / f"blob_{i:05d}{rng.choice(['.bin', '.dat', '.dll', '.mp3'])}",
            rng.randbytes(rng.randint(256, 32768)), "unsupported")
    # One flat folder of 20k entries (the large-single-directory shape).
    for i in range(n(20000)):
        if i % 10 == 0:
            token = phrase(i, 2)
            add(root / "Downloads" / "flat" / f"file_{i:05d}.txt", _text(rng, rng.randint(80, 600), token), "supported")
            markers.append((token, f"Downloads/flat/file_{i:05d}.txt"))
        else:
            add(root / "Downloads" / "flat" / f"file_{i:05d}.bin", rng.randbytes(512), "unsupported")
    # Excluded folders: dependencies and version control.
    for i in range(n(5000)):
        add(root / "Projects" / "webapp" / "node_modules" / f"pkg{i // 50}" / f"index{i % 50}.js",
            "module.exports = 1;\n", "excluded")
    for i in range(n(2000)):
        add(root / "Projects" / "webapp" / ".git" / "objects" / f"{i // 100:02x}" / f"obj{i}", rng.randbytes(200), "excluded")
    # A few large text documents (2-8 MB).
    for i in range(n(20)):
        token = phrase(i, 3)
        add(root / "Documents" / "big" / f"large_{i:03d}.txt", _text(rng, rng.randint(300_000, 1_100_000), token), "supported")
        markers.append((token, f"Documents/big/large_{i:03d}.txt"))
    # Known queries: corpus phrases in an early and a late folder, generated markers spread through the walk.
    ordered = sorted(markers, key=lambda m: m[1].lower())
    corpus_sorted = sorted(documents, key=lambda d: d["relpath"].lower())
    fixture.queries = [
        KnownQuery(corpus_sorted[0]["phrase"], "Archive/set0/" + corpus_sorted[0]["relpath"], "early"),
        KnownQuery(ordered[len(ordered) // 2][0], ordered[len(ordered) // 2][1], "middle"),
        KnownQuery(ordered[-1][0], ordered[-1][1], "late"),
        KnownQuery(next(m for m in ordered if m[1].startswith("Downloads/flat"))[0],
                   next(m for m in ordered if m[1].startswith("Downloads/flat"))[1], "flat-folder"),
        KnownQuery(next(m for m in ordered if "/lvl6_" in m[1])[0], next(m for m in ordered if "/lvl6_" in m[1])[1], "nested"),
    ]
    fixture.save()
    return fixture


def build_flat(root: Path, files: int, supported_every: int = 1, seed: int = 11) -> Fixture:
    """One directory with `files` entries (small text, every `supported_every`-th supported)."""
    root = _new(root)
    rng = random.Random(seed)
    fixture = Fixture(root)
    for i in range(files):
        if i % supported_every == 0:
            fixture.bytes += _write(root / f"f{i:06d}.txt", f"flat file {i} {rng.choice(WORDS)}\n")
            fixture.supported += 1
        else:
            fixture.bytes += _write(root / f"f{i:06d}.bin", rng.randbytes(64))
            fixture.unsupported += 1
        fixture.files += 1
    fixture.save()
    return fixture


def build_tree(root: Path, files: int, fanout: int = 40, seed: int = 13) -> Fixture:
    """A balanced tree of `files` small supported text files (`fanout` files per folder, 40 folders per level)."""
    root = _new(root)
    rng = random.Random(seed)
    fixture = Fixture(root)
    for i in range(files):
        folder = i // fanout
        path = root / f"a{folder // 1600:02d}" / f"b{(folder // 40) % 40:02d}" / f"c{folder % 40:02d}" / f"t{i:06d}.txt"
        fixture.bytes += _write(path, f"tree file {i} {rng.choice(WORDS)} {rng.choice(WORDS)}\n")
        fixture.files += 1
        fixture.supported += 1
    fixture.save()
    return fixture


def remove(root: Path) -> None:
    import subprocess

    if root.exists():
        subprocess.run(["icacls", str(root), "/reset", "/T", "/Q"], capture_output=True)
        shutil.rmtree("\\\\?\\" + str(root.resolve()), ignore_errors=True)
    meta = root.parent / (root.name + ".fixture.json")
    if meta.exists():
        meta.unlink()
