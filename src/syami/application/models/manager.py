"""The model manager (D-065, D-089; ASSISTANT_TASKS_MODELS §13): what Syami can install, what is
installed and verified, and local import with SHA-256 verification.

Downloading is not part of this step. A model reaches Syami's store only by **local import**: from
a file or folder the user names, or from a copy Syami finds in a known local location (the Hugging
Face cache, Ollama's store). Every import shows its consent details first and is verified against the
catalog before it counts as installed (D-089, Q3).
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import threading

from syami.application.models.catalog import load_catalog
from syami.domain.model_catalog import Catalog, CatalogEntry
from syami.infrastructure.models.store import InstalledModel, ModelStore, ModelStoreError, Progress, VerifyResult
from syami.infrastructure.runtime.paths import CODE_ROOT


class ModelManagerError(ValueError):
    """A model request that cannot be done; the message is shown to the user."""


@dataclass(frozen=True)
class ModelInfo:
    entry: CatalogEntry
    installed: InstalledModel | None
    legacy_copy: Path | None  # an unverified copy in a known location, not yet imported
    usable: bool = True  # installed with every file there and no failed verification

    @property
    def state(self) -> str:
        """What every interface says about it: "installed" (Syami's own verified copy), "damaged", "shared" (not in
        Syami's store, but it works: search by meaning and visual search also load the pinned files from the Hugging
        Face cache, where another program put them), "found" (a copy that has to be installed before it is used) or
        "missing"."""
        if self.installed is not None:
            return "installed" if self.usable else "damaged"
        if self.legacy_copy is None:
            return "missing"
        return "shared" if self.entry.capability in ("embedding", "vision") else "found"

    @property
    def works(self) -> bool:
        return self.state in ("installed", "shared")


@dataclass(frozen=True)
class ImportPlan:
    """What an import will do: shown to the user before they confirm (§13.2's consent details)."""
    entry: CatalogEntry
    source: Path
    discovered: bool  # found by Syami in a known location, rather than named by the user
    free_bytes: int
    destination: Path


def huggingface_cache() -> Path:
    if os.environ.get("HF_HUB_CACHE"):
        return Path(os.environ["HF_HUB_CACHE"])
    if os.environ.get("HF_HOME"):
        return Path(os.environ["HF_HOME"]) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def ollama_models() -> Path:
    return Path(os.environ["OLLAMA_MODELS"]) if os.environ.get("OLLAMA_MODELS") else Path.home() / ".ollama" / "models"


def known_local_copy(entry: CatalogEntry) -> Path | None:
    """A copy of exactly this catalog revision in a known local location, if one exists. Unverified:
    import checks every hash. A Hugging Face snapshot counts only when every pinned file is there at its size: a
    failed download leaves a partial one (D-134)."""
    source = entry.source
    locations = source.get("local_locations", [])
    folders = [CODE_ROOT / "models" / entry.id]  # the copy a release brings with it (the search model, D-134)
    if "huggingface_cache" in locations and source.get("repository"):
        folders.append(huggingface_cache() / ("models--" + source["repository"].replace("/", "--"))
                       / "snapshots" / source.get("revision", ""))
    for folder in folders:
        if all((file := folder.joinpath(*f.path.split("/"))).is_file() and file.stat().st_size == f.size
               for f in entry.files):
            return folder
    if entry.single_file and entry.capability == "conversation":
        wanted = entry.files[0]
        candidates = [ollama_blob(entry)]
        cache = huggingface_cache()
        if cache.is_dir():  # any repository may hold the same file: named by its SHA-256, or by its size here
            candidates += [*cache.glob(f"models--*/blobs/{wanted.sha256}"),
                           *cache.glob("models--*/snapshots/*/*" + Path(wanted.path).suffix)]
        return next((c for c in candidates if c.is_file() and c.stat().st_size == wanted.size), None)
    return None


def ollama_blob(entry: CatalogEntry) -> Path:
    """Where Ollama keeps the file with `entry`'s contents (it names files by their SHA-256)."""
    return ollama_models() / "blobs" / f"sha256-{entry.files[0].sha256}"


class ModelManager:
    def __init__(self, store: ModelStore | None = None, catalog: Catalog | None = None):
        self.store = store or ModelStore()
        self.catalog = catalog or load_catalog()
        self._cancel = threading.Event()

    def entry(self, model: str) -> CatalogEntry:
        entry = self.catalog.get(model)
        if entry is None:
            names = ", ".join(e.id for e in self.catalog.entries)
            raise ModelManagerError(f"There is no model '{model}' in Syami's catalog. Available: {names}.")
        return entry

    def models(self) -> list[ModelInfo]:
        infos = []
        for entry in self.catalog.entries:
            installed = self.store.installed(entry)
            infos.append(ModelInfo(entry, installed, None if installed else known_local_copy(entry),
                                   installed is not None and self.store.quick_check(entry)))
        return infos

    def plan_import(self, model: str, source: str | None = None) -> ImportPlan:
        entry = self.entry(model)
        if source:
            path, discovered = Path(source.strip().strip('"')).expanduser(), False
        else:
            found = known_local_copy(entry)
            if found is None:
                raise ModelManagerError(f"I didn't find a local copy of {entry.name}. Give its path: "
                                        f"/models import {entry.id} <file or folder>.")
            path, discovered = found, True
        try:
            self.store.resolve_sources(entry, path)  # existence, file set and sizes, before asking
            free = self.store.check_space(entry)
        except ModelStoreError as error:
            raise ModelManagerError(str(error)) from error
        return ImportPlan(entry, path, discovered, free, self.store.model_dir(entry))

    def run_import(self, plan: ImportPlan, progress: Progress | None = None) -> InstalledModel:
        self._cancel.clear()
        try:
            return self.store.import_model(plan.entry, plan.source, progress, self._cancel)
        except ModelStoreError as error:
            raise ModelManagerError(str(error)) from error

    def verify(self, model: str, progress: Progress | None = None) -> tuple[CatalogEntry, VerifyResult]:
        entry = self.entry(model)
        self._cancel.clear()
        try:
            return entry, self.store.verify(entry, progress, self._cancel)
        except ModelStoreError as error:
            raise ModelManagerError(str(error)) from error

    def remove(self, model: str) -> CatalogEntry:
        entry = self.entry(model)
        if not self.store.remove(entry):
            raise ModelManagerError(f"{entry.name} is not installed in Syami's store.")
        return entry

    def cancel(self) -> None:
        """Stop a running import or verification at its next chunk; nothing half-done is kept."""
        self._cancel.set()
