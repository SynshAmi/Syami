"""Syami's model store (D-065; ASSISTANT_TASKS_MODELS §13.2).

Layout under the data root (D-022): `models/<catalog id>/<revision>/<file paths>` plus
`models/manifest.json`, the record of what is installed and verified.

**Import** copies a model from a local source (a file or a folder) into the store, never touching
the source:
1. every expected file is found, and its size checked first (a cheap reject);
2. free disk space is checked;
3. each file is copied into a private staging folder while its SHA-256 is computed from the bytes
   written; a mismatch stops the import;
4. only when every file matches its catalog hash is the staging folder renamed into place, and the
   manifest updated.

A failure or cancellation at any point removes the staging folder: nothing half-imported is ever
visible. No network is used.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import threading
import time
import uuid

from syami.domain.model_catalog import CatalogEntry, ModelFile
from syami.infrastructure.runtime.paths import resolve_home

CHUNK = 8 * 1024 * 1024
SPACE_MARGIN = 100 * 1024 * 1024  # keep at least this much free after an import
MANIFEST = "manifest.json"
STAGING_PREFIX = ".staging-"

Progress = Callable[[int, int, str], None]  # bytes done, bytes total, current file


class ModelStoreError(Exception):
    """An import, verification or removal that could not be done; the message says why."""


class ImportCancelled(ModelStoreError):
    pass


@dataclass(frozen=True)
class InstalledModel:
    id: str
    revision: str
    path: Path
    installed_at: float
    verified_at: float
    source_kind: str  # "local_import" (downloads are not enabled yet)


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    problems: tuple[str, ...]  # one per bad file: "missing", "size", "hash"


def default_models_root() -> Path:
    return resolve_home() / "models"


class ModelStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root is not None else default_models_root()
        self._lock = threading.Lock()

    # --- manifest ------------------------------------------------------------------------------

    def _manifest_path(self) -> Path:
        return self.root / MANIFEST

    def _read_manifest(self) -> dict:
        try:
            data = json.loads(self._manifest_path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"schema": 1, "models": {}}
        except (OSError, json.JSONDecodeError) as error:
            raise ModelStoreError(f"the model manifest cannot be read ({type(error).__name__})") from error
        return data if isinstance(data.get("models"), dict) else {"schema": 1, "models": {}}

    def _write_manifest(self, data: dict) -> None:
        """Write a new manifest beside the old one, then switch (Syami's own file, D-016 pattern)."""
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.root / f".{MANIFEST}.{uuid.uuid4().hex}.tmp"
        with open(temporary, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self._manifest_path())

    def model_dir(self, entry: CatalogEntry) -> Path:
        return self.root / entry.id / _safe_revision(entry.revision)

    def installed(self, entry: CatalogEntry) -> InstalledModel | None:
        """The installed copy of exactly this catalog revision, if its folder is present."""
        record = self._read_manifest()["models"].get(entry.id)
        if not record or record.get("revision") != entry.revision:
            return None
        path = self.model_dir(entry)
        if not path.is_dir():
            return None
        return InstalledModel(entry.id, entry.revision, path, record.get("installed_at", 0.0),
                              record.get("verified_at", 0.0), record.get("source_kind", "local_import"))

    def quick_check(self, entry: CatalogEntry) -> bool:
        """Every file present with its catalog size (no hashing): used before loading."""
        installed = self.installed(entry)
        if installed is None:
            return False
        for f in entry.files:
            target = installed.path / f.path
            if not target.is_file() or target.stat().st_size != f.size:
                return False
        return True

    # --- sources --------------------------------------------------------------------------------

    def resolve_sources(self, entry: CatalogEntry, source: Path) -> dict[str, Path]:
        """Map each catalog file to a file in `source`. A single-file model may be given as the file
        itself, under any name (an Ollama blob is named by its digest). Sizes are checked here."""
        source = Path(source)
        found: dict[str, Path] = {}
        if source.is_file():
            if not entry.single_file:
                raise ModelStoreError(f"{entry.name} has {len(entry.files)} files: give the folder that holds them.")
            found[entry.files[0].path] = source
        elif source.is_dir():
            for f in entry.files:
                candidate = source.joinpath(*f.path.split("/"))
                if candidate.is_file():
                    found[f.path] = candidate
            missing = [f.path for f in entry.files if f.path not in found]
            if missing:
                raise ModelStoreError(f"Not found in that folder: {', '.join(missing[:5])}"
                                      + (" ..." if len(missing) > 5 else ""))
        else:
            raise ModelStoreError("That file or folder does not exist.")
        for f in entry.files:
            size = found[f.path].stat().st_size
            if size != f.size:
                raise ModelStoreError(f"{f.path} is {size} bytes; the catalog expects {f.size}. "
                                      "It is a different file or an incomplete copy.")
        return found

    def check_space(self, entry: CatalogEntry) -> int:
        """Free bytes where the store lives; raises if the model does not fit with a margin."""
        self.root.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(self.root).free
        if free < entry.total_size + SPACE_MARGIN:
            raise ModelStoreError(f"Not enough disk space: {entry.total_size + SPACE_MARGIN} bytes needed, "
                                  f"{free} free.")
        return free

    # --- import, verify, remove -------------------------------------------------------------------

    def import_model(self, entry: CatalogEntry, source: Path, progress: Progress | None = None,
                     cancel: threading.Event | None = None) -> InstalledModel:
        with self._lock:
            found = self.resolve_sources(entry, source)
            existing = self.installed(entry)
            if existing is not None and self.verify(entry).ok:
                return existing
            self.check_space(entry)
            staging = self.root / f"{STAGING_PREFIX}{entry.id}-{uuid.uuid4().hex[:8]}"
            staging.mkdir(parents=True)
            try:
                done = 0
                for f in entry.files:
                    done = self._copy_verified(f, found[f.path], staging, done, entry.total_size, progress, cancel)
                final = self.model_dir(entry)
                if final.exists():  # a previous copy that failed verification: replaced by the verified one
                    shutil.rmtree(final)
                final.parent.mkdir(parents=True, exist_ok=True)
                os.rename(staging, final)
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
            now = time.time()
            manifest = self._read_manifest()
            manifest["models"][entry.id] = {"model_id": entry.model_id, "capability": entry.capability,
                                            "revision": entry.revision, "installed_at": now, "verified_at": now,
                                            "source_kind": "local_import",
                                            "files": [{"path": f.path, "size": f.size, "sha256": f.sha256}
                                                      for f in entry.files]}
            self._write_manifest(manifest)
            installed = self.installed(entry)
            assert installed is not None
            return installed

    def _copy_verified(self, expected: ModelFile, source: Path, staging: Path, done: int, total: int,
                       progress: Progress | None, cancel: threading.Event | None) -> int:
        target = staging.joinpath(*expected.path.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        with open(source, "rb") as reader, open(target, "xb") as writer:
            while chunk := reader.read(CHUNK):
                if cancel is not None and cancel.is_set():
                    raise ImportCancelled("Import cancelled; nothing was installed.")
                writer.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total, expected.path)
            writer.flush()
            os.fsync(writer.fileno())
        if digest.hexdigest() != expected.sha256:
            raise ModelStoreError(f"{expected.path} does not match the catalog's SHA-256: it is not the "
                                  "pinned file. Nothing was installed.")
        return done

    def verify(self, entry: CatalogEntry, progress: Progress | None = None,
               cancel: threading.Event | None = None) -> VerifyResult:
        """Re-hash every installed file against the catalog."""
        installed = self.installed(entry)
        if installed is None:
            return VerifyResult(False, ("not installed",))
        problems, done = [], 0
        for f in entry.files:
            target = installed.path.joinpath(*f.path.split("/"))
            if not target.is_file():
                problems.append(f"{f.path}: missing")
                continue
            if target.stat().st_size != f.size:
                problems.append(f"{f.path}: size")
                continue
            digest = hashlib.sha256()
            with open(target, "rb") as stream:
                while chunk := stream.read(CHUNK):
                    if cancel is not None and cancel.is_set():
                        raise ImportCancelled("Verification cancelled.")
                    digest.update(chunk)
                    done += len(chunk)
                    if progress is not None:
                        progress(done, entry.total_size, f.path)
            if digest.hexdigest() != f.sha256:
                problems.append(f"{f.path}: hash")
        if not problems:
            manifest = self._read_manifest()
            if entry.id in manifest["models"]:
                manifest["models"][entry.id]["verified_at"] = time.time()
                self._write_manifest(manifest)
        return VerifyResult(not problems, tuple(problems))

    def remove(self, entry: CatalogEntry) -> bool:
        """Delete Syami's own copy of a model (not any source it was imported from)."""
        with self._lock:
            manifest = self._read_manifest()
            had = manifest["models"].pop(entry.id, None) is not None
            self._write_manifest(manifest)
            folder = self.root / entry.id
            if folder.is_dir():
                shutil.rmtree(folder)
                had = True
            return had

    def location_for(self, model_id: str) -> Path | None:
        """The installed folder of the model that provides `model_id`, when every recorded file is present
        with its recorded size (a cheap check before loading; `verify` re-hashes). None otherwise."""
        try:
            models = self._read_manifest()["models"]
        except ModelStoreError:
            return None
        for catalog_id, record in models.items():
            if record.get("model_id") != model_id:
                continue
            folder = self.root / catalog_id / _safe_revision(record.get("revision", ""))
            files = record.get("files") or []
            if folder.is_dir() and files and all(
                    folder.joinpath(*f["path"].split("/")).is_file()
                    and folder.joinpath(*f["path"].split("/")).stat().st_size == f["size"] for f in files):
                return folder
        return None

    def clean_staging(self) -> int:
        """Remove staging folders left by an import that was interrupted (Syami's own partial data)."""
        if not self.root.is_dir():
            return 0
        stale = [p for p in self.root.iterdir() if p.is_dir() and p.name.startswith(STAGING_PREFIX)]
        for path in stale:
            shutil.rmtree(path, ignore_errors=True)
        return len(stale)


def _safe_revision(revision: str) -> str:
    return revision.replace(":", "-").replace("/", "-")
