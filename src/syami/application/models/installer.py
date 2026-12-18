"""One-step installs of the optional models (D-129): "the language model" or "visual search", without the user
handling engines, model files or imports.

A pack names catalog entries; for each one not installed yet:
1. a copy already on this computer is used when there is one (Ollama's store, the Hugging Face cache), so nothing
   is downloaded twice;
2. otherwise it is downloaded from the source the catalog pins: the llama.cpp release archive from GitHub (its
   SHA-256 pinned; only the catalog's files are taken out of it), the model weights from Ollama's registry by their
   SHA-256 digest, or each pinned file of the Hugging Face repository at its pinned revision, over plain HTTPS with
   the same resumable downloader (D-134);
3. it is imported into Syami's model store through the same verified import as `/models import` (every file
   checked against its pinned size and SHA-256), and the downloaded copy is removed.
Free space for the download and the store copy is checked before anything starts. A download interrupted (a lost
connection, Ctrl+C) keeps its partial file and continues on the next run.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import shutil
import threading
import zipfile

from syami.application.models.manager import ModelManager, ModelManagerError, known_local_copy
from syami.domain.model_catalog import CatalogEntry
from syami.infrastructure.models.download import DownloadError, Progress, download

PACKS: dict[str, tuple[str, ...]] = {
    "search": ("all-minilm-l6-v2",),  # search by meaning: not optional; setup installs the copy in the ZIP (D-134)
    "language": ("llama-cpp-b12774-cpu", "qwen3.5-4b-q4km"),
    "visual": ("clip-vit-b-32-laion2b",),
}
ALIASES = {"search": "search", "search-model": "search", "meaning": "search",
           "language": "language", "llm": "language", "language-model": "language", "assistant": "language",
           "visual": "visual", "vision": "visual", "visual-search": "visual", "photos": "visual"}
PURPOSE = {
    "search": "finds files by what they mean, not only by the words in them. Syami needs it.",
    "language": "understands requests in everyday words (\"put the first two in my Pictures folder\"), follow-up "
                "wording and style instructions. Search works without it.",
    "visual": "finds photos by what they show (\"photos of a beach\", \"similar to 3\"). Other searches work "
              "without it.",
}
MARGIN = 512 * 1024 * 1024  # room beyond the download and the store copy


def pack_name(word: str) -> str | None:
    return ALIASES.get(word.strip().lower())


@dataclass(frozen=True)
class InstallStep:
    entry: CatalogEntry
    how: str  # "installed" (nothing to do), "local" (a copy on this computer), "download"
    download_bytes: int
    store_bytes: int


@dataclass(frozen=True)
class InstallPlan:
    pack: str
    steps: tuple[InstallStep, ...]
    free_bytes: int

    @property
    def download_bytes(self) -> int:
        return sum(step.download_bytes for step in self.steps)

    @property
    def needed_bytes(self) -> int:
        """Free space the install needs: the downloads, the store copies, and a margin."""
        return sum(step.download_bytes + step.store_bytes for step in self.steps if step.how != "installed") + MARGIN

    @property
    def nothing_to_do(self) -> bool:
        return all(step.how == "installed" for step in self.steps)


def _files_bytes(entry: CatalogEntry) -> int:
    return sum(f.size for f in entry.files)


def plan_install(manager: ModelManager, pack: str) -> InstallPlan:
    if pack not in PACKS:
        raise ModelManagerError("Install the language model or visual search: /models install language, or "
                                "/models install visual.")
    steps = []
    for model in PACKS[pack]:
        entry = manager.entry(model)
        size = _files_bytes(entry)
        if manager.store.installed(entry) is not None:
            steps.append(InstallStep(entry, "installed", 0, 0))
        elif known_local_copy(entry) is not None:
            steps.append(InstallStep(entry, "local", 0, size))
        else:
            steps.append(InstallStep(entry, "download", size, size))
    manager.store.root.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(manager.store.root).free
    return InstallPlan(pack, tuple(steps), free)


def source_url(entry: CatalogEntry) -> tuple[str, str, int | None]:
    """(URL, SHA-256, size or None) of what the catalog says to download for `entry` (not Hugging Face ones)."""
    source = entry.source
    kind = source.get("kind")
    if kind == "ollama_registry_blob":
        name = source["repository"].split()[0].split(":")[0]  # "library/qwen3.5:4b (model layer)" -> library/qwen3.5
        digest = source["revision"]
        return f"https://registry.ollama.ai/v2/{name}/blobs/{digest}", digest.split(":", 1)[1], entry.files[0].size
    if kind == "llama_cpp_release":
        return (f"https://github.com/ggml-org/llama.cpp/releases/download/{source['build']}/{source['archive']}",
                source["archive_sha256"], None)
    raise ModelManagerError(f"{entry.name} has no direct download in the catalog.")


def _extract(archive: Path, entry: CatalogEntry, folder: Path) -> Path:
    """Only the catalog's files, by their pinned paths: nothing else in the archive is written (no path tricks)."""
    wanted = {f.path.replace("\\", "/").lower(): f.path for f in entry.files}
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    with zipfile.ZipFile(archive) as bundle:
        for info in bundle.infolist():
            name = info.filename.replace("\\", "/")
            key = name.split("/", 1)[1].lower() if "/" in name and name.lower() not in wanted else name.lower()
            path = wanted.get(key) or wanted.get(name.lower())
            if path is None or info.is_dir():
                continue
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(info) as data, open(target, "wb") as out:
                shutil.copyfileobj(data, out)
    return folder


def hugging_face_url(entry: CatalogEntry, path: str) -> str:
    return f"https://huggingface.co/{entry.source['repository']}/resolve/{entry.source['revision']}/{path}"


def _hugging_face(entry: CatalogEntry, folder: Path, fetch: Callable, progress: Progress | None,
                  cancel: threading.Event | None) -> Path:
    """Each pinned file of the pinned revision into `folder` (D-134). Syami's own downloader, not huggingface_hub's:
    one that shows bytes, retries, resumes and names the server that failed (its CDN can be unreachable while
    huggingface.co is not). A file finished in an earlier run is kept; the import checks every SHA-256."""
    for f in entry.files:
        target = folder.joinpath(*f.path.split("/"))
        if target.is_file() and target.stat().st_size == f.size:
            continue
        fetch(hugging_face_url(entry, f.path), target, sha256=f.sha256, size=f.size, progress=progress, cancel=cancel)
    return folder


def run_install(manager: ModelManager, plan: InstallPlan, progress: Progress | None = None,
                cancel: threading.Event | None = None, *, fetch: Callable = download,
                hugging_face: Callable = _hugging_face) -> list[CatalogEntry]:
    """Do the plan; the entries installed now. Raises ModelManagerError with a plain reason."""
    if plan.free_bytes < plan.needed_bytes:
        raise ModelManagerError(f"Not enough free space: this needs about {plan.needed_bytes / 1e9:.1f} GB free and "
                                f"there is {plan.free_bytes / 1e9:.1f} GB. Free some space and try again.")
    staging = manager.store.root.parent / "downloads"
    done = []
    for step in plan.steps:
        if step.how == "installed":
            continue
        entry = step.entry
        staged: Path | None = None
        try:
            if step.how == "local":
                source = known_local_copy(entry)
                if source is None:
                    raise ModelManagerError(f"The copy of {entry.name} on this computer is gone; run the install again.")
            elif entry.source.get("kind") == "huggingface":
                source = staged = hugging_face(entry, staging / entry.id, fetch, progress, cancel)
            else:
                url, sha256, size = source_url(entry)
                if entry.source.get("kind") == "llama_cpp_release":
                    archive = fetch(url, staging / entry.source["archive"], sha256=sha256, size=size,
                                    progress=progress, cancel=cancel)
                    source = staged = _extract(archive, entry, staging / entry.id)
                    archive.unlink()
                else:
                    source = staged = fetch(url, staging / f"{entry.id}.{entry.files[0].path.rsplit('.', 1)[-1]}",
                                            sha256=sha256, size=size, progress=progress, cancel=cancel)
            manager.store.import_model(entry, Path(source), progress, cancel)
        except DownloadError as error:
            raise ModelManagerError(str(error)) from error
        except ModelManagerError:
            raise
        except Exception as error:  # the store's own errors carry a plain message
            raise ModelManagerError(str(error) or type(error).__name__) from error
        if staged is not None:
            shutil.rmtree(staged) if staged.is_dir() else staged.unlink(missing_ok=True)
        done.append(entry)
    return done
