"""Frozen gold set: freeze once, then load only through hash verification (S3a task 6, D-042).

The manifest (`eval/data/gold/FROZEN.json`) records:
- the SHA-256 of every input and output file;
- a split hash over the corpus document split and every query's split, target, stratum and gated status;
- the records excluded from gated metrics, with their reasons.

Excluded from gated metrics: cross-model duplicates (counted once) and records with `provisional`
reasons (unfielded-date clarifications decided by a proxy, and deferred capabilities). Their drafts and
reasons stay in `gold_drafts.jsonl` unchanged.
"""
from collections import Counter
from datetime import date
import hashlib
import json
from pathlib import Path
from typing import Any

from syami_eval.corpus import plan_corpus

DATASET_VERSION = "s3a-m4-v1"
MANIFEST = "FROZEN.json"
GOLD_FILES = ("gold_drafts.jsonl", "review_verdicts.json")


class FrozenGoldError(RuntimeError):
    """The frozen gold set is missing, already frozen, or no longer matches its manifest."""


def _sha256(path: Path) -> str:
    """SHA-256 of the file with CRLF normalised to LF, so a Git checkout's line-ending conversion is not a change."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _records(gold_dir: Path) -> list[dict[str, Any]]:
    lines = (gold_dir / "gold_drafts.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def is_gated(record: dict[str, Any]) -> bool:
    """True when the record counts in gated metrics: not a duplicate and not provisional."""
    return record["duplicate_of"] is None and not record.get("provisional")


def split_hash(records: list[dict[str, Any]]) -> str:
    payload = {
        "documents": sorted([d.doc_id, d.split] for d in plan_corpus()),
        "queries": sorted([r["query_id"], r["split"], r["target"], r["stratum"], is_gated(r)] for r in records),
    }
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode("utf-8")).hexdigest()


def _input_files(eval_dir: Path) -> list[Path]:
    generated = sorted((eval_dir / "data" / "generated_queries").glob("*"))
    pack = sorted((eval_dir / "generation_pack").glob("*"))
    return [p for p in generated + pack if p.is_file()]


def freeze(eval_dir: Path, frozen_on: date) -> dict[str, Any]:
    """Write the manifest. Refuses to run twice: an amendment needs a new dataset version."""
    gold_dir = eval_dir / "data" / "gold"
    if (gold_dir / MANIFEST).exists():
        raise FrozenGoldError(f"{gold_dir / MANIFEST} already exists; the gold set is frozen")
    records = _records(gold_dir)
    kept = [r for r in records if r["duplicate_of"] is None]
    gated = [r for r in kept if is_gated(r)]
    excluded = [{"query_id": r["query_id"], "split": r["split"], "stratum": r["stratum"], "reasons": r["provisional"]}
                for r in kept if not is_gated(r)]

    def by(rows: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
        counts = Counter((r["stratum"], r["split"]) for r in rows)
        return {s: {"dev": counts[(s, "dev")], "test": counts[(s, "test")]} for s in sorted({r["stratum"] for r in rows})}

    manifest = {
        "dataset_version": DATASET_VERSION,
        "frozen_on": frozen_on.isoformat(),
        "hashing": "SHA-256; file hashes normalise CRLF to LF",
        "split_hash": split_hash(records),
        "files": {p.relative_to(eval_dir).as_posix(): _sha256(p)
                  for p in [gold_dir / name for name in GOLD_FILES] + _input_files(eval_dir)},
        "counts": {
            "records": len(records), "duplicates": len(records) - len(kept), "kept": len(kept),
            "gated": len(gated), "excluded_from_gated": len(excluded),
            "kept_by_model": dict(sorted(Counter(r["model"] for r in kept).items())),
            "gated_by_stratum": by(gated), "kept_by_stratum": by(kept),
        },
        "excluded_from_gated": excluded,
    }
    (gold_dir / MANIFEST).write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def load_gold(eval_dir: Path, split: str | None = None, gated_only: bool = True) -> list[dict[str, Any]]:
    """Load the frozen gold records after verifying every hash in the manifest.

    `gated_only=True` (the default for metrics) drops duplicates and provisional records.
    `gated_only=False` returns every record, drafts and reasons included.
    """
    gold_dir = eval_dir / "data" / "gold"
    try:
        manifest = json.loads((gold_dir / MANIFEST).read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise FrozenGoldError("the gold set has not been frozen") from error
    for relpath, digest in manifest["files"].items():
        path = eval_dir / relpath
        if not path.is_file() or _sha256(path) != digest:
            raise FrozenGoldError(f"{relpath} does not match the frozen manifest")
    records = _records(gold_dir)
    if split_hash(records) != manifest["split_hash"]:
        raise FrozenGoldError("split hash does not match the frozen manifest")
    rows = [r for r in records if is_gated(r)] if gated_only else records
    return [r for r in rows if split is None or r["split"] == split]
