"""One-step installs of the optional models (D-129): "the language model" or "visual search", without the user
handling engines, model files or imports.

A pack names catalog entries; for each one not installed yet:
1. a copy already on this computer is used when there is one (files in Syami's own store without a record, Ollama's
   store, the Hugging Face cache), so nothing is downloaded twice. Ollama's file is shared by a hard link where the
   drive allows it, else copied; it is only ever read. A copy that fails its check is left alone and downloaded instead;
2. otherwise it is downloaded from the source the catalog pins: the llama.cpp release archive from GitHub (its
   SHA-256 pinned; only the catalog's files are taken out of it), the language model from Syami's own release in parts
   that are joined again (GitHub's limit is 2 GiB a file), or each pinned file of the Hugging Face repository at its pinned revision, over plain HTTPS with
   the same resumable downloader (D-134);
3. it is imported into Syami's model store through the same verified import as `/models import` (every file
   checked against its pinned size and SHA-256), and the downloaded copy is removed.
Each piece is installed on its own: one that fails doesn't stop or undo the others (`InstallIncomplete` says which),
and the next run does only what is missing or damaged. Pieces on this computer go first.
Free space for the download and the store copy is checked before anything starts. A download interrupted (a lost
connection, Ctrl+C) keeps its partial file and continues on the next run.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import shutil
import threading
import zipfile

from syami.application.models.manager import ModelInfo, ModelManager, ModelManagerError, known_local_copy, ollama_blob
from syami.domain.model_catalog import CatalogEntry
from syami.infrastructure.models.download import DownloadCancelled, DownloadError, Progress, download, sha256_of
from syami.infrastructure.models.store import ImportCancelled, ModelStoreError

logger = logging.getLogger(__name__)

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


@dataclass(frozen=True)
class Component:
    """One thing the user can have or not have, whatever pieces it is made of (`PACKS`)."""
    pack: str
    state: str  # a `ModelInfo.state`, or "incomplete": only a part of it is there
    model: ModelInfo  # the model itself
    runs_on: str = ""  # language: "processor" or "graphics card and processor"; the program that runs the model is there


def components(models: Iterable[ModelInfo]) -> tuple[Component, ...]:
    """The models as the user knows them. The language model needs its weights and a program that runs them; there is
    one build for the processor and one for graphics cards, and either will do, so they are not models of their own."""
    models = tuple(models)
    by_id = {info.entry.id: info for info in models}
    found = []
    for pack, ids in PACKS.items():
        parts = [by_id[i] for i in ids if i in by_id]
        model = next((p for p in parts if p.entry.capability != "runtime"), None)
        if model is None:
            continue
        if pack != "language":
            found.append(Component(pack, model.state, model))
            continue
        engines = [info for info in models if info.entry.capability == "runtime" and info.installed is not None]
        working = [info.entry.id for info in engines if info.usable]
        if model.state == "damaged" or engines and not working:
            state = "damaged"
        elif model.works and working:
            state = "installed"
        else:
            state = "incomplete" if model.works or working else "missing"
        runs_on = "graphics card and processor" if any("vulkan" in i for i in working) else "processor" if working else ""
        found.append(Component(pack, state, model, runs_on))
    return tuple(found)


def pack_name(word: str) -> str | None:
    return ALIASES.get(word.strip().lower())


@dataclass(frozen=True)
class InstallStep:
    entry: CatalogEntry
    how: str  # "installed" (nothing to do), "local" (a copy on this computer), "download"
    download_bytes: int
    store_bytes: int
    source: Path | None = None  # for "local"
    shared: bool = False  # "local", and expected to take no more space (a hard link to Ollama's file, or already ours)


class InstallIncomplete(ModelManagerError):
    """Some pieces of a pack could not be installed; the others are installed and stay."""

    def __init__(self, installed: list[CatalogEntry], failed: list[tuple[CatalogEntry, str]], cancelled: bool = False):
        super().__init__(" ".join(reason for _, reason in failed))
        self.installed, self.failed, self.cancelled = installed, failed, cancelled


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
    try:
        manager.store.root.mkdir(parents=True, exist_ok=True)
        for model in PACKS[pack]:
            entry = manager.entry(model)
            size = _files_bytes(entry)
            if manager.store.quick_check(entry):
                steps.append(InstallStep(entry, "installed", 0, 0))
            elif manager.store.installed(entry) is None and manager.store.files_present(entry):
                steps.append(InstallStep(entry, "local", 0, 0, manager.store.model_dir(entry), True))
            elif (found := known_local_copy(entry)) is not None:
                shared = _is_ollamas(entry, found) and os.stat(found).st_dev == os.stat(manager.store.root).st_dev
                steps.append(InstallStep(entry, "local", 0, 0 if shared else size, found, shared))
            else:
                steps.append(InstallStep(entry, "download", _download_bytes(entry), size))
        free = shutil.disk_usage(manager.store.root).free
    except (ModelStoreError, OSError) as error:
        raise ModelManagerError(f"Syami's model folder can't be used: "
                                f"{error if isinstance(error, ModelStoreError) else type(error).__name__}.") from error
    return InstallPlan(pack, tuple(steps), free)


def _download_bytes(entry: CatalogEntry) -> int:
    return entry.source.get("archive_size") or _files_bytes(entry)


def missing_bytes(models: Iterable[ModelInfo], pack: str) -> int:
    """About how much installing `pack` downloads now: its pieces that are neither installed nor found on this computer
    (in Ollama, say)."""
    return sum(_download_bytes(info.entry) for info in models
               if info.entry.id in PACKS[pack] and not info.usable and info.legacy_copy is None)


def _is_ollamas(entry: CatalogEntry, path: Path) -> bool:
    return entry.single_file and path == ollama_blob(entry)


def source_url(entry: CatalogEntry) -> tuple[str, str, int | None]:
    """(URL, SHA-256, size or None) of what the catalog says to download for `entry` (the engine's archive)."""
    source = entry.source
    kind = source.get("kind")
    if kind == "llama_cpp_release":
        return (f"https://github.com/ggml-org/llama.cpp/releases/download/{source['build']}/{source['archive']}",
                source["archive_sha256"], source.get("archive_size"))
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


def part_url(entry: CatalogEntry, name: str) -> str:
    return f"https://github.com/{entry.source['repository']}/releases/download/{entry.source['release']}/{name}"


def _joined_parts(entry: CatalogEntry, whole: Path, fetch: Callable, progress: Progress | None,
                  cancel: threading.Event | None) -> Path:
    """The entry's one file, from the release's parts: each is downloaded, checked, added to `whole` and deleted, so
    no more than one part takes space twice. Run again, it goes on after the last part that was added completely."""
    whole.parent.mkdir(parents=True, exist_ok=True)
    total, start = entry.files[0].size, 0
    for part in entry.source["parts"]:
        end = start + part["size"]
        if not whole.exists() or whole.stat().st_size < end:
            def show(done: int, _: int, name: str, before: int = start) -> None:
                if progress is not None:
                    progress(before + done, total, name)
            piece = fetch(part_url(entry, part["name"]), whole.with_name(part["name"]), sha256=part["sha256"],
                          size=part["size"], progress=show, cancel=cancel)
            try:
                with open(whole, "r+b" if whole.exists() else "wb") as out, open(piece, "rb") as data:
                    out.truncate(start)  # what an interrupted run left of this part
                    out.seek(start)
                    shutil.copyfileobj(data, out, 1 << 20)
            except OSError as error:
                raise ModelManagerError(f"{entry.name} couldn't be saved: Windows refused the write "
                                        f"[{type(error).__name__} {error.errno}]. Run the install again to continue."
                                        ) from error
            Path(piece).unlink(missing_ok=True)
        start = end
    if whole.stat().st_size != total or sha256_of(whole) != entry.files[0].sha256:
        whole.unlink()
        raise ModelManagerError(f"{entry.name} did not match its published checksum, so it was deleted. Run the "
                                "install again.")
    return whole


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
    """Do the plan; the entries installed now. Raises ModelManagerError with a plain reason when nothing was started,
    and InstallIncomplete when some pieces failed: those that succeeded stay installed."""
    if plan.free_bytes < plan.needed_bytes:
        raise ModelManagerError(f"Not enough free space: this needs about {plan.needed_bytes / 2**30:.1f} GB free and "
                                f"there is {plan.free_bytes / 2**30:.1f} GB. Free some space and try again.")
    staging = manager.store.root.parent / "downloads"
    done: list[CatalogEntry] = []
    failed: list[tuple[CatalogEntry, str]] = []
    cancelled = False
    todo = sorted((step for step in plan.steps if step.how != "installed"), key=lambda step: step.how != "local")
    for step in todo:
        entry = step.entry
        if cancelled:
            failed.append((entry, "Not started."))
            continue
        try:
            if step.how != "local" or not _from_this_computer(manager, step, progress, cancel):
                _from_the_network(manager, entry, staging, progress, cancel, fetch, hugging_face)
            if not manager.store.quick_check(entry):
                raise ModelStoreError(f"{entry.name} isn't complete after installing it. Run the install again.")
        except (DownloadCancelled, ImportCancelled) as error:
            cancelled = True
            failed.append((entry, str(error)))
        except Exception as error:  # the downloader's and the store's own errors carry a plain message
            plain = isinstance(error, (DownloadError, ModelStoreError, ModelManagerError))
            failed.append((entry, str(error) if plain else f"Something went wrong ({type(error).__name__})."))
            logger.warning("Install of %s failed (%s).", entry.id, type(error).__name__)
        else:
            done.append(entry)
            logger.info("Installed %s (%s).", entry.id, step.how)
    if failed:
        raise InstallIncomplete(done, failed, cancelled)
    return done


def _from_this_computer(manager: ModelManager, step: InstallStep, progress: Progress | None,
                        cancel: threading.Event | None) -> bool:
    """Import the copy the plan found, or the next one if it fails its check. False: none is usable, so download it."""
    entry = step.entry
    tried: list[Path] = []
    for source in (step.source, known_local_copy(entry)):
        if source is None or source in tried:
            continue
        tried.append(source)
        try:
            manager.store.import_model(entry, source, progress, cancel, link=_is_ollamas(entry, source))
            return True
        except ImportCancelled:
            raise
        except (ModelStoreError, OSError) as error:
            logger.warning("A local copy of %s was not used (%s).", entry.id, type(error).__name__)
    return False


def _from_the_network(manager: ModelManager, entry: CatalogEntry, staging: Path, progress: Progress | None,
                      cancel: threading.Event | None, fetch: Callable, hugging_face: Callable) -> None:
    """Download `entry`, import it, then delete the downloaded copy. Stopped or failed on the way, what was downloaded
    stays for the next run."""
    archive: Path | None = None
    if shutil.disk_usage(manager.store.root).free < _download_bytes(entry) + _files_bytes(entry) + MARGIN:
        raise ModelManagerError(f"Not enough free space to download {entry.name}.")
    if entry.source.get("kind") == "huggingface":
        staged = hugging_face(entry, staging / entry.id, fetch, progress, cancel)
    elif entry.source.get("kind") == "release_parts":
        staged = _joined_parts(entry, staging / f"{entry.id}.gguf", fetch, progress, cancel)
    else:
        url, sha256, size = source_url(entry)
        archive = fetch(url, staging / entry.source["archive"], sha256=sha256, size=size, progress=progress, cancel=cancel)
        staged = _extract(archive, entry, staging / entry.id)
    manager.store.import_model(entry, Path(staged), progress, cancel)
    shutil.rmtree(staged) if staged.is_dir() else staged.unlink(missing_ok=True)
    if archive is not None:
        archive.unlink(missing_ok=True)
