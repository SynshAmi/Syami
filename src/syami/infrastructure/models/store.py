"""Syami's model store (D-065; ASSISTANT_TASKS_MODELS §13.2).

Layout under the data root (D-022): `models/<catalog id>/<revision>/<file paths>` plus
`models/manifest.json`, the record of what is installed and verified.

**Import** copies a model from a local source (a file or a folder) into the store, never touching
the source:
1. every expected file is found, and its size checked first (a cheap reject);
2. free disk space is checked;
3. each file is copied into a private staging folder while its SHA-256 is computed from the bytes
   written; a mismatch stops the import. With `link` (Ollama's content-named files) the store gets a hard
   link to the same data instead, when both are on one drive that supports it, and the link is hashed the same
   way; otherwise it is copied. Syami never writes to a file in its store, so the shared data stays as it is, and
   removing Syami's copy removes only Syami's name for it;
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
    source_kind: str  # "local_import" (a copy) or "shared" (a hard link to a file another program also has)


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
        except json.JSONDecodeError:  # damaged: an install checks the files that are there and records them again
            return {"schema": 1, "models": {}}
        except OSError as error:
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
        """Every file present with its catalog size, and no failed verification since (no hashing): used before
        loading, and to tell an installed model from a damaged one."""
        return (self.installed(entry) is not None and not self._read_manifest()["models"][entry.id].get("damaged")
                and self.files_present(entry))

    def files_present(self, entry: CatalogEntry) -> bool:
        """The store's folder holds every file at its catalog size, whether or not the manifest records it."""
        folder = self.model_dir(entry)
        return all((target := folder.joinpath(*f.path.split("/"))).is_file() and target.stat().st_size == f.size
                   for f in entry.files)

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
                     cancel: threading.Event | None = None, *, link: bool = False) -> InstalledModel:
        """`source` into the store, verified. `source` may be the store's own folder for `entry`: files that are
        there without a record (a lost manifest) are checked in place."""
        with self._lock:
            found = self.resolve_sources(entry, source)
            final = self.model_dir(entry)
            if self.files_present(entry) and not self._problems(entry, final, progress, cancel):
                return self._record(entry, "local_import")  # already right: only its record can be missing
            if Path(source) == final:
                raise ModelStoreError(f"Syami's copy of {entry.name} is damaged.")
            if not link:
                self.check_space(entry)
            staging = self.root / f"{STAGING_PREFIX}{entry.id}-{uuid.uuid4().hex[:8]}"
            staging.mkdir(parents=True)
            old = staging.with_name(staging.name + "-old")
            try:
                shared = link and all(_hard_link(found[f.path], staging.joinpath(*f.path.split("/")))
                                      for f in entry.files)
                if shared:
                    if self._problems(entry, staging, progress, cancel):
                        raise ModelStoreError(f"The copy of {entry.name} found on this computer does not match the "
                                              "catalog's SHA-256. It was left as it is, and not used.")
                else:
                    if link:  # not possible on this drive: a copy, which needs the space
                        shutil.rmtree(staging)
                        staging.mkdir()
                        self.check_space(entry)
                    done = 0
                    for f in entry.files:
                        done = self._copy_verified(f, found[f.path], staging, done, entry.total_size, progress, cancel)
                final.parent.mkdir(parents=True, exist_ok=True)
                if final.exists():  # a damaged copy: moved aside whole (refused while in use), then replaced
                    os.rename(final, old)
                try:
                    os.rename(staging, final)
                except OSError:
                    if old.exists():
                        os.rename(old, final)
                    raise
            except PermissionError as error:
                shutil.rmtree(staging, ignore_errors=True)
                raise ModelStoreError(f"{entry.name} couldn't be put in place: its files are in use or protected. "
                                      "Close other Syami windows and try again.") from error
            except BaseException:
                shutil.rmtree(staging, ignore_errors=True)
                raise
            shutil.rmtree(old, ignore_errors=True)
            return self._record(entry, "shared" if shared else "local_import")

    def _record(self, entry: CatalogEntry, source_kind: str) -> InstalledModel:
        """Write what was just verified into the manifest."""
        now = time.time()
        manifest = self._read_manifest()
        manifest["models"][entry.id] = {"model_id": entry.model_id, "capability": entry.capability,
                                        "revision": entry.revision, "installed_at": now, "verified_at": now,
                                        "source_kind": source_kind,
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
        problems = self._problems(entry, installed.path, progress, cancel)
        manifest = self._read_manifest()
        if (record := manifest["models"].get(entry.id)) is not None:
            if problems:
                record["damaged"] = True  # not used until an install or import repairs it
            else:
                record.pop("damaged", None)
                record["verified_at"] = time.time()
            self._write_manifest(manifest)
        return VerifyResult(not problems, tuple(problems))

    @staticmethod
    def _problems(entry: CatalogEntry, folder: Path, progress: Progress | None = None,
                  cancel: threading.Event | None = None) -> list[str]:
        """What is wrong with `folder`'s files, each hashed against the catalog."""
        problems, done = [], 0
        for f in entry.files:
            target = folder.joinpath(*f.path.split("/"))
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
        return problems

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
            if record.get("model_id") != model_id or record.get("damaged"):
                continue
            folder = self.root / catalog_id / _safe_revision(record.get("revision", ""))
            files = record.get("files") or []
            if folder.is_dir() and files and all(
                    folder.joinpath(*f["path"].split("/")).is_file()
                    and folder.joinpath(*f["path"].split("/")).stat().st_size == f["size"] for f in files):
                return folder
        return None

    def clean_staging(self) -> int:
        """Remove staging folders left by an import that was interrupted (Syami's own partial data). One that
        another window or setup is filling right now can't be renamed (a file in it is open), and stays."""
        if not self.root.is_dir():
            return 0
        stale = [p for p in self.root.iterdir() if p.is_dir() and p.name.startswith(STAGING_PREFIX)]
        removed = 0
        for path in stale:
            gone = path.with_name(f"{STAGING_PREFIX}gone-{uuid.uuid4().hex[:8]}")
            try:
                os.rename(path, gone)
            except OSError:
                continue
            shutil.rmtree(gone, ignore_errors=True)
            removed += 1
        return removed


def _hard_link(source: Path, target: Path) -> bool:
    """A second name for the same data; False where that isn't possible (another drive, a file system without hard
    links, a symbolic link)."""
    try:
        if source.is_symlink() or not os.access(source, os.W_OK):  # read-only: removing Syami's name for it would
            return False                                             # clear that mark on the shared file too
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(source, target)
        return True
    except (OSError, NotImplementedError):
        return False


def _safe_revision(revision: str) -> str:
    return revision.replace(":", "-").replace("/", "-")
