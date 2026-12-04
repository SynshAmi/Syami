"""Model catalog types and validation (ASSISTANT_TASKS_MODELS §13.2; D-065). Pure: no I/O.

Each catalog entry pins every file by relative path, size and SHA-256. `parse_catalog` validates the
data so that a malformed entry fails loudly, never silently.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re
from typing import Any

CAPABILITIES = ("embedding", "conversation", "vision", "ocr", "runtime")  # runtime: the LLM engine (D-072)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[a-z0-9][a-z0-9.\-]*$")


class CatalogError(ValueError):
    """The catalog file is malformed."""


@dataclass(frozen=True)
class ModelFile:
    path: str  # relative, "/"-separated
    size: int
    sha256: str


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    capability: str
    name: str
    model_id: str  # the id the rest of Syami uses (the embedding index records it; D-050)
    revision: str
    licence: str
    status: str
    runtime: str
    source: dict[str, Any]
    files: tuple[ModelFile, ...]
    estimates: dict[str, int] = field(default_factory=dict)
    decision: str = ""

    @property
    def total_size(self) -> int:
        return sum(f.size for f in self.files)

    @property
    def single_file(self) -> bool:
        return len(self.files) == 1


@dataclass(frozen=True)
class Catalog:
    version: str
    entries: tuple[CatalogEntry, ...]

    def get(self, model: str) -> CatalogEntry | None:
        """An entry by catalog id or by the model id it provides (case-insensitive)."""
        wanted = model.strip().lower()
        return next((e for e in self.entries if wanted in (e.id, e.model_id.lower())), None)

    def for_capability(self, capability: str) -> tuple[CatalogEntry, ...]:
        return tuple(e for e in self.entries if e.capability == capability)


def _file(raw: dict[str, Any], entry_id: str) -> ModelFile:
    path = str(raw["path"])
    parts = PurePosixPath(path).parts
    if not path or path.startswith("/") or "\\" in path or ".." in parts or ":" in path:
        raise CatalogError(f"{entry_id}: unsafe file path {path!r}")
    size, digest = raw["size"], str(raw["sha256"]).lower()
    if not isinstance(size, int) or size <= 0:
        raise CatalogError(f"{entry_id}: {path} has no valid size")
    if not _SHA256.match(digest):
        raise CatalogError(f"{entry_id}: {path} has no valid SHA-256")
    return ModelFile(path, size, digest)


def parse_catalog(data: dict[str, Any]) -> Catalog:
    if data.get("schema") != 1:
        raise CatalogError("unsupported catalog schema")
    entries, seen = [], set()
    for raw in data.get("models", []):
        entry_id = str(raw.get("id", ""))
        if not _ID.match(entry_id) or entry_id in seen:
            raise CatalogError(f"invalid or duplicate model id {entry_id!r}")
        seen.add(entry_id)
        if raw.get("capability") not in CAPABILITIES:
            raise CatalogError(f"{entry_id}: unknown capability")
        files = tuple(_file(f, entry_id) for f in raw.get("files", []))
        if not files or len({f.path.lower() for f in files}) != len(files):
            raise CatalogError(f"{entry_id}: no files, or duplicate file paths")
        entries.append(CatalogEntry(
            id=entry_id, capability=raw["capability"], name=raw["name"], model_id=raw["model_id"],
            revision=raw["revision"], licence=raw["licence"], status=raw.get("status", "experimental"),
            runtime=raw["runtime"], source=dict(raw.get("source", {})), files=files,
            estimates=dict(raw.get("estimates", {})), decision=raw.get("decision", "")))
    return Catalog(str(data.get("catalog_version", "")), tuple(entries))
