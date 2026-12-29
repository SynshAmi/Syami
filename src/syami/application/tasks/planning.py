"""Selection → operation plan → validation → preview (ASSISTANT_TASKS_MODELS §7–§10.4).

`build_preview()` is deterministic for a given filesystem state: the same spec on the same files gives
the same plan and the same plan hash. Execution re-runs it after approval; any difference (a source
changed, a destination appeared, the Recycle Bin filled up) invalidates the approval.

Rules enforced here (§9; D-063, D-079, D-087; O-025 answered by the owner, 2026-12-05):
- never overwrite: any existing destination, or two operations producing the same name (case-insensitive),
  is a blocking collision; nothing is renamed to avoid it;
- an existing destination folder is used as it is; a missing one is created by an explicit, previewed
  create-folder operation (its parent must exist);
- Windows names, reserved names, path length; protected locations; drive roots as sources; links and
  junctions are not acted on; a folder cannot go into itself or a descendant;
- free space for copies and cross-volume moves;
- the Recycle Bin pre-check for every recycle and for the source side of a cross-volume move;
- an explicitly named path outside every workspace is allowed for this request and stated in the preview;
  nothing is indexed or added to a workspace because of it.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
import os
import uuid

from syami.application.programs import Programs
from syami.application.tasks.ports import Recycler
from syami.domain.tasks import (
    PARTIAL_SUFFIX,
    Fingerprint,
    Issue,
    ItemRef,
    OperationKind,
    PlannedOperation,
    Preview,
    RecycleCheck,
    Selection,
    Severity,
    TaskPlan,
    TaskSpec,
    TaskType,
    MAX_PATH_LENGTH,
    name_problem,
    same_name,
)
from syami.infrastructure.filesystem import cloud
from syami.infrastructure.filesystem import operations as fsops

FREE_SPACE_RESERVE = 100 * 1024 * 1024  # copies leave at least this much free on the destination volume

# Recycling ships (owner, 2026-12-06, D-106): E19 validated P-013 on an NTFS fixed drive. The adapter's pre-check
# refuses every other drive type and file system, and any recycle that would leave less than P-013 of room. With
# False (a test or a future restriction), recycle tasks and moves to another drive (which recycle the original)
# are refused with the reason; same-volume moves, renames, copies and folders still work.
RECYCLING_ENABLED = True
RECYCLING_OFF = "Sending files to the Recycle Bin is turned off in this build."


@dataclass
class TaskEnvironment:
    """What planning and execution need from the outside world (injectable for tests)."""
    recycler: Recycler  # WindowsRecycleBin, or a test double with the same methods
    protected: tuple[str, ...] = ()
    workspace_roots: tuple[str, ...] = ()
    same_volume: Callable[[str, str], bool] = fsops.same_volume
    free_space: Callable[[str], int] = fsops.free_space
    checkpoint: Callable[[str, object], None] = field(default=lambda label, op: None)
    allow_recycle: bool = RECYCLING_ENABLED


def default_protected(home: str | None = None) -> tuple[str, ...]:
    """§9 protected locations (working default): Windows, program folders, ProgramData, Syami's own data."""
    names = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData")
    paths = [os.environ.get(n, "") for n in names]
    if local := os.environ.get("LOCALAPPDATA"):
        paths.append(os.path.join(local, "Programs", "Syami Desktop"))  # the installed app itself
    if home:
        paths.append(home)
    return tuple(_key(p) for p in paths if p)


def _key(path: str) -> str:
    """Protection and collision checks compare real locations (D-112): no alias of a protected place gets through."""
    return os.path.normcase(fsops.real_path(path))


def inside(child: str, parent: str) -> bool:
    child_key, parent_key = _key(child), _key(parent).rstrip("\\/")
    return child_key == parent_key or child_key.startswith(parent_key + os.sep)


def in_protected(path: str, protected: tuple[str, ...]) -> bool:
    """Whether `path` really lies in a protected place (its real location; D-112, D-114). Used when planning and
    again by the executor immediately before each operation."""
    return _special(path) or any(inside(path, p) for p in protected)


def _is_drive_root(path: str) -> bool:
    absolute = os.path.abspath(path)
    return os.path.dirname(absolute.rstrip("\\/")) == absolute.rstrip("\\/") or absolute.rstrip("\\/").endswith(":")


def _special(path: str) -> bool:
    lowered = _key(path)
    return any(part in ("$recycle.bin", "system volume information") for part in lowered.split(os.sep))


class _Builder:
    def __init__(self, spec: TaskSpec, env: TaskEnvironment):
        self.spec = spec
        self.env = env
        self.operations: list[PlannedOperation] = []
        self.issues: list[Issue] = []
        self.claimed: dict[str, str] = {}  # destination key -> source, for in-plan collisions
        self.created: set[str] = set()  # folders this plan creates
        self.recycle_checks: list[RecycleCheck] = []
        self.item: str | None = None  # the selected item being planned
        self.without = {_key(path) for path in spec.without}

    def issue(self, code: str, message: str, path: str | None = None, warning: bool = False) -> None:
        self.issues.append(Issue(code, message, path, Severity.WARNING if warning else Severity.BLOCKING, self.item))

    def chosen(self, pages: "dict[str, str] | None" = None) -> Iterator[ItemRef]:
        """The selected items the plan is about, without those left out by hand."""
        items = self.spec.selection.items if self.spec.selection else ()
        for item in items if pages is None else _whole_pages(self, list(items), pages):
            if _key(item.path) not in self.without:
                self.item = (pages or {}).get(_key(item.path), item.path)
                yield item
        self.item = None

    def add(self, **kwargs) -> PlannedOperation:
        op = PlannedOperation(seq=len(self.operations), **kwargs)
        self.operations.append(op)
        return op

    def outside(self, path: str) -> bool:
        return bool(self.env.workspace_roots) and not any(inside(path, root) for root in self.env.workspace_roots)

    # --- checks shared by every operation -----------------------------------------------------------

    def check_path(self, path: str, role: str) -> bool:
        if len(path) > MAX_PATH_LENGTH:
            self.issue("path_too_long", f"The {role} path is too long for Windows.", path)
            return False
        if ":" in os.path.splitdrive(fsops.real_path(path))[1]:  # "report.txt:hidden" names a data stream (D-112)
            self.issue("stream", f"The {role} names a hidden data stream (a \":\" after the drive); Syami's file tasks "
                                 "act on whole files and folders only.", path)
            return False
        if in_protected(path, self.env.protected):
            self.issue("protected", f"The {role} is in a protected location (Windows, program files, the Recycle "
                                    "Bin or Syami's own data); Syami does not change files there.", path)
            return False
        return True

    def source(self, item: ItemRef) -> Fingerprint | None:
        path = item.path
        if not os.path.isabs(path):
            self.issue("not_absolute", "A file must be named by its full path.", path)
            return None
        if not self.check_path(path, "source"):
            return None
        if _is_drive_root(path):
            self.issue("drive_root", "A whole drive cannot be moved, copied or recycled.", path)
            return None
        if fsops.is_reparse_point(path):
            self.issue("link", "This is a link or junction; Syami's file tasks do not act on links.", path)
            return None
        try:
            return fsops.fingerprint(path)
        except FileNotFoundError:
            hint = " (it may have been moved or deleted since it was indexed)" if item.document_id else ""
            self.issue("missing", f"Not found{hint}.", path)
        except PermissionError:
            self.issue("no_access", "Windows denied access to it.", path)
        except OSError as error:
            self.issue("unreadable", f"It could not be read ({error.strerror or error}).", path)
        return None

    def destination_free(self, destination: str, source: str | None) -> bool:
        key = _key(destination)
        if key in self.claimed:
            self.issue("collision_in_plan", f"Two items would get the same name: {os.path.basename(destination)}.",
                       destination)
            return False
        if os.path.lexists(destination) and not (source and _key(source) == key):
            self.issue("collision", f"{os.path.basename(destination)} already exists there. Syami never replaces "
                                    "existing files or folders.", destination)
            return False
        if os.path.lexists(destination + PARTIAL_SUFFIX):
            self.issue("partial_in_way", "A leftover temporary copy from an interrupted task is in the way; "
                                         "restart Syami so recovery removes it.", destination + PARTIAL_SUFFIX)
            return False
        self.claimed[key] = source or ""
        return True

    def destination_folder(self, folder: str) -> bool:
        """Use an existing folder as it is; plan explicit create-folder operations for missing levels."""
        if not os.path.isabs(folder):
            self.issue("not_absolute", "The destination must be a full path, e.g. D:\\Archive.", folder)
            return False
        if not self.check_path(folder, "destination"):
            return False
        if os.path.isdir(folder):
            return True
        if os.path.lexists(folder):
            self.issue("not_a_folder", "The destination exists but is not a folder.", folder)
            return False
        missing = []
        current = os.path.abspath(folder)
        while not os.path.isdir(current):
            if os.path.lexists(current):
                self.issue("not_a_folder", "Part of the destination path is a file, not a folder.", current)
                return False
            parent = os.path.dirname(current)
            if parent == current:
                self.issue("no_drive", "The destination drive does not exist.", folder)
                return False
            missing.append(current)
            current = parent
        for path in reversed(missing):
            problem = name_problem(os.path.basename(path))
            if problem:
                self.issue("bad_name", f"Folder name not allowed: {problem}.", path)
                return False
            if _key(path) not in self.created:
                self.created.add(_key(path))
                self.claimed[_key(path)] = ""
                self.add(kind=OperationKind.CREATE_FOLDER, source=None, destination=path, is_dir=True,
                         outside_workspaces=self.outside(path))
        return True


# A web page saved with everything in it: "Trip.html" and a folder beside it, named by the browser's language
_PAGE_FOLDERS = ("_files", "-Dateien", "_fichiers", "_archivos", "_bestanden", "_arquivos", "-filer", ".files")


def _page_folder(path: str) -> str | None:
    stem, ending = os.path.splitext(path)
    if ending.lower() not in (".html", ".htm"):
        return None
    return next((folder for tail in _PAGE_FOLDERS if os.path.isdir(folder := stem + tail) and not fsops.is_reparse_point(folder)), None)


def _page_of(path: str) -> str | None:
    """The saved page whose folder `path` lies in: it needs that file to look as it did."""
    folder = os.path.dirname(path)
    while (parent := os.path.dirname(folder)) != folder:
        name = os.path.basename(folder)
        for tail in _PAGE_FOLDERS:
            if name.lower().endswith(tail.lower()):
                for ending in (".html", ".htm"):
                    if os.path.isfile(page := os.path.join(parent, name[:-len(tail)] + ending)):
                        return page
        folder = parent
    return None


def _whole_pages(builder: _Builder, items: list[ItemRef], pages: dict[str, str]) -> list[ItemRef]:
    """`items` with every saved web page kept whole: its folder comes right after it, and its parts are never taken one by one.
    `pages`: filled with each such folder and its page. One item picked by hand is taken as it is."""
    asked = {_key(item.path) for item in items}
    if len(items) < 2 and not any(_page_folder(item.path) for item in items):
        return items
    made, stay, homes, out = [], 0, {}, False
    for item in items:
        home = os.path.dirname(item.path)
        if home not in homes:
            homes[home] = _page_of(item.path)
        page = homes[home]
        if page is not None and builder.spec.selection is not None and (_key(page) in asked or builder.spec.selection.source == "handle"):
            stay += _key(page) not in asked
            continue
        folder = _page_folder(item.path)
        if _key(item.path) in builder.without or folder is not None and _key(folder) in builder.without:
            out = True  # both or neither, also when one of them is left out by hand
            continue
        made.append(item)
        if folder is not None and _key(folder) not in asked:
            pages[_key(folder)] = item.path
            made.append(ItemRef(folder))
    if not made and not out:
        return items  # nothing else was picked, so these are meant
    if pages:
        n = len(pages)
        builder.issue("web_page", f"{n} saved web page{'' if n == 1 else 's'} and {'its' if n == 1 else 'their'} folder{'' if n == 1 else 's'} of pictures and "
                                  "styles stay together.", warning=True)
    if stay:
        builder.issue("web_page_parts", f"{stay:,} file{'' if stay == 1 else 's'} belong{'s' if stay == 1 else ''} to saved web pages that are not part of this, "
                                        "and stay with them.", warning=True)
    return made


def _transfer(builder: _Builder, kind: str) -> None:
    spec, env = builder.spec, builder.env
    folder = spec.destination
    if not folder:
        builder.issue("no_destination", "A destination folder is needed, e.g. to D:\\Archive.")
        return
    folder = os.path.abspath(os.path.expanduser(folder))
    if not builder.destination_folder(folder):
        return
    totals: dict[int, int] = {}
    recycle_items: list[tuple[str, int]] = []
    for item in builder.chosen({}):
        fp = builder.source(item)
        if fp is None:
            continue
        source = os.path.abspath(item.path)
        destination = os.path.join(folder, os.path.basename(source.rstrip("\\/")))
        if fp.is_dir and inside(folder, source):
            builder.issue("cycle", "A folder cannot go into itself or one of its own folders.", source)
            continue
        if _key(os.path.dirname(source)) == _key(folder) and kind == "move":
            builder.issue("already_there", "It is already in that folder.", source)
            continue
        if fp.is_dir and fsops.tree_summary(source).reparse_points and (kind == "copy" or not env.same_volume(source, folder)):
            builder.issue("link_inside", "The folder contains links or junctions, which Syami does not copy.", source)
            continue
        if not builder.destination_free(destination, None):
            continue
        cross = kind == "move" and not env.same_volume(source, folder)
        if cross and not env.allow_recycle:
            builder.issue("cross_volume_disabled", "Moving to another drive is turned off in this build: it removes "
                                                   "the original through the Recycle Bin. Copy it instead; the original "
                                                   "stays where it is.", source)
            continue
        if kind == "copy" or cross:
            totals[fsops.volume_serial(folder)] = totals.get(fsops.volume_serial(folder), 0) + fp.size
            if not fp.is_dir and cloud.is_cloud_only(source):
                builder.issue("cloud_only", "This file is online-only; copying it makes OneDrive (or your cloud "
                                            "provider) download it first.", source, warning=True)
        if cross:
            recycle_items.append((source, fp.size))
        builder.add(kind=OperationKind.COPY if kind == "copy" else OperationKind.MOVE, source=source,
                    destination=destination, is_dir=fp.is_dir, size=fp.size, fingerprint=fp, cross_volume=cross,
                    document_id=item.document_id, reference=item.reference,
                    outside_workspaces=builder.outside(source) or builder.outside(destination))
    for _volume, total in totals.items():
        try:
            available = env.free_space(folder)
        except OSError:
            builder.issue("free_space_unknown", "Free space at the destination could not be checked.", folder)
            continue
        if total + FREE_SPACE_RESERVE > available:
            builder.issue("no_space", "There is not enough free space at the destination for this.", folder)
    if recycle_items:
        builder.recycle_checks = _recycle_checks(builder, recycle_items, cross_move=True)
    if spec.then_remove and kind == "move" and builder.check_path(spec.then_remove, "source"):
        # Last, after every move: the executor removes it only if nothing is left inside (D-135), never its content.
        fp = fsops.try_fingerprint(spec.then_remove)
        if fp is None or not fp.is_dir:
            builder.issue("missing", "The folder to remove is not there.", spec.then_remove)
        else:
            builder.add(kind=OperationKind.REMOVE_EMPTY_FOLDER, source=spec.then_remove, destination=None, is_dir=True,
                        fingerprint=fp, outside_workspaces=builder.outside(spec.then_remove))


def _recycle_checks(builder: _Builder, items: list[tuple[str, int]], cross_move: bool) -> list[RecycleCheck]:
    try:
        checks = list(builder.env.recycler.check(items))
    except OSError as error:
        checks = [RecycleCheck(fsops.volume_root(items[0][0]), False, f"the Recycle Bin could not be checked ({error})")]
    for check in checks:
        if not check.ok:
            what = ("the originals cannot safely go to the Recycle Bin after copying" if cross_move
                    else "these items cannot safely go to the Recycle Bin")
            builder.issue("recycle_refused", f"On {check.drive} {what}: {check.reason}. Nothing will be removed. "
                                             "Alternatives: leave these items out, or move them to a folder on the "
                                             "same drive.", check.drive)
    return checks


def _recycle(builder: _Builder) -> None:
    if not builder.env.allow_recycle:
        builder.issue("recycling_disabled", RECYCLING_OFF + " Nothing was changed.")
        return
    items = []
    for item in builder.chosen():
        fp = builder.source(item)
        if fp is None:
            continue
        key = _key(item.path)
        if key in builder.claimed:
            builder.issue("duplicate_item", "The same item is selected twice.", item.path)
            continue
        builder.claimed[key] = item.path
        builder.add(kind=OperationKind.RECYCLE, source=os.path.abspath(item.path), destination=None, is_dir=fp.is_dir,
                    size=fp.size, fingerprint=fp, document_id=item.document_id, reference=item.reference,
                    outside_workspaces=builder.outside(item.path))
        items.append((os.path.abspath(item.path), fp.size))
    if items:
        builder.recycle_checks = _recycle_checks(builder, items, cross_move=False)


# Extensions a user means when typing a new name ("report.docx"): every type Syami reads, plus common others. A
# new name ending in anything else ("Offer_2026", "notes.v2", "draft.final") keeps the file's own extension (D-131).
_COMMON_EXTENSIONS = frozenset({
    ".doc", ".ppt", ".xls", ".odg", ".pages", ".key", ".numbers", ".zip", ".7z", ".rar", ".tar", ".gz", ".exe", ".msi",
    ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".mp4", ".mkv", ".mov", ".avi", ".webm", ".heic", ".svg", ".ico",
    ".psd", ".ai", ".dwg", ".iso", ".apk", ".msg", ".vcf", ".ics", ".lnk", ".url", ".bak", ".log", ".db", ".sqlite"})


def keep_extension(new_name: str, source: str) -> str:
    """The name a file is renamed to: `new_name` as typed when it ends in a known extension, otherwise with the
    file's own extension added ("Offer_2026" -> "Offer_2026.pdf", "notes.v2" -> "notes.v2.pdf")."""
    from syami.domain.document import CONTENT_INDEXED_EXTENSIONS

    own = os.path.splitext(source)[1]
    typed = os.path.splitext(new_name)[1].lower()
    if not own or typed == own.lower() or typed in CONTENT_INDEXED_EXTENSIONS or typed in _COMMON_EXTENSIONS:
        return new_name
    return new_name + own


def _rename(builder: _Builder) -> None:
    spec = builder.spec
    items = spec.selection.items if spec.selection else ()
    if len(items) != 1:
        builder.issue("rename_one", "Rename works on exactly one file or folder; pick one item.")
        return
    new_name = (spec.destination or "").strip().strip('"')
    source = os.path.abspath(items[0].path)
    if os.path.isabs(new_name) or os.sep in new_name or "/" in new_name:
        if _key(os.path.dirname(os.path.abspath(new_name))) != _key(os.path.dirname(source)):
            builder.issue("rename_moves", "A rename keeps the item in its folder; use move to put it elsewhere.")
            return
        new_name = os.path.basename(new_name)
    problem = name_problem(new_name)
    if problem:
        builder.issue("bad_name", f"That name is not allowed: {problem}.", new_name)
        return
    fp = builder.source(items[0])
    if fp is None:
        return
    if not fp.is_dir:
        new_name = keep_extension(new_name, source)
    destination = os.path.join(os.path.dirname(source), new_name)
    if new_name == os.path.basename(source):
        builder.issue("same_name", "It already has that name.", source)
        return
    case_only = same_name(new_name, os.path.basename(source))
    if not builder.destination_free(destination, source if case_only else None):
        return
    old_ext, new_ext = os.path.splitext(source)[1], os.path.splitext(new_name)[1]
    if not fp.is_dir and old_ext.lower() != new_ext.lower():
        builder.issue("extension_change", f"The extension changes from '{old_ext or 'none'}' to '{new_ext or 'none'}'; "
                                          "the file may open with a different program.", source, warning=True)
    builder.add(kind=OperationKind.MOVE, source=source, destination=destination, is_dir=fp.is_dir, size=fp.size,
                fingerprint=fp, document_id=items[0].document_id, reference=items[0].reference,
                outside_workspaces=builder.outside(source))


_SKIP_NAMES = frozenset({"desktop.ini", "thumbs.db"})


def folder_files(folder: str) -> list[str]:
    """The files directly in `folder` that sorting acts on: not subfolders, links, hidden or system files."""
    paths = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.lower() in _SKIP_NAMES or entry.name.startswith(".") or entry.name.endswith(PARTIAL_SUFFIX):
                continue
            try:
                if not entry.is_file(follow_symlinks=False) or fsops.is_reparse_point(entry.path):
                    continue
                attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
            except OSError:
                continue
            if attributes & 0x6:  # FILE_ATTRIBUTE_HIDDEN | FILE_ATTRIBUTE_SYSTEM
                continue
            paths.append(entry.path)
    return sorted(paths, key=str.lower)


def _single_types(items: list[ItemRef], root: str) -> frozenset[str]:
    """The extensions with one file each, when there are so many that their folders would hide the others. A type whose folder is
    there already goes into it."""
    count = Counter(os.path.splitext(item.path)[1].lower() for item in items if not os.path.isdir(item.path))
    alone = frozenset(e for e, n in count.items() if n == 1 and not os.path.isdir(os.path.join(root, e[1:].upper() or "No extension")))
    return alone if len(alone) >= 4 else frozenset()


def _sort(builder: _Builder) -> None:
    """M6: files into subfolders named by type, extension, year, month or size. A single folder sorts the
    files directly inside it, into subfolders of it; picked items go into subfolders of the named folder (or
    of their common folder). Only create-folder and same-drive moves: undo moves them back and removes the
    new folders while empty."""
    from syami.domain.organise import SORT_KEYS, sort_folder

    spec, env = builder.spec, builder.env
    if spec.sort_by not in SORT_KEYS:
        builder.issue("sort_key", "Sort by type, extension, year, month or size.")
        return
    items = list(spec.selection.items) if spec.selection else []
    if len(items) > 1 and spec.selection and spec.selection.source == "paths" and not spec.destination \
            and all(os.path.isdir(item.path) for item in items):
        for item in items:  # the folders of a workspace: each within itself, no file goes from one to another
            builder.spec = replace(spec, selection=replace(spec.selection, items=(item,)))
            _sort(builder)
        builder.spec = spec
        return
    root = os.path.abspath(os.path.expanduser(spec.destination)) if spec.destination else None
    if len(items) == 1 and os.path.isdir(items[0].path) and spec.selection and spec.selection.source == "paths":
        folder = os.path.abspath(items[0].path)
        if not builder.check_path(folder, "folder") or fsops.is_reparse_point(folder):
            if fsops.is_reparse_point(folder):
                builder.issue("link", "This is a link or junction; Syami's file tasks do not act on links.", folder)
            return
        root = root or folder
        try:
            items = [ItemRef(path) for path in folder_files(folder)]
        except OSError as error:
            builder.issue("unreadable", f"The folder could not be read ({error.strerror or error}).", folder)
            return
        if any(os.path.isdir(entry) for entry in os.scandir(folder)):
            builder.issue("sort_scope", "Only files directly in this folder are sorted; its subfolders stay as they are.", folder, warning=True)
        if not items:
            builder.issue("nothing_to_sort", "There are no files directly in this folder to sort (subfolders, hidden "
                                             "and system files are left alone).", folder)
            return
    if root is None:
        parents = {_key(os.path.dirname(os.path.abspath(i.path))) for i in items}
        if len(parents) != 1:
            builder.issue("sort_needs_destination", "These items are in different folders; say where to sort them, "
                                                    "e.g. sort R2 by year into D:\\Photos.")
            return
        root = os.path.dirname(os.path.abspath(items[0].path))
    if not builder.destination_folder(root):
        return
    in_place = 0
    pages: dict[str, str] = {}
    alone = _single_types(items, root) if spec.sort_by == "extension" else frozenset()  # leaving files out never moves the others elsewhere
    items = [item for item in _whole_pages(builder, items, pages) if _key(item.path) not in builder.without]
    if alone:
        builder.issue("sorted_other", f"{len(alone)} types with a single file go together into the folder Other.", warning=True)
    for item in items:
        page = pages.get(_key(item.path))
        builder.item = page or item.path
        fp = builder.source(item)
        if fp is None:
            continue
        if fp.is_dir and page is None:
            builder.issue("sort_folder_item", "Folders are not sorted; only files are.", item.path, warning=True)
            continue
        source = os.path.abspath(item.path)
        judged = fp if page is None else fsops.try_fingerprint(page) or fp  # a page's folder goes where its page goes
        name = os.path.basename(page or source)
        target = os.path.join(root, "Other" if os.path.splitext(name)[1].lower() in alone else
                              sort_folder(spec.sort_by, name, judged.size, judged.mtime_ns / 1e9))
        if _key(os.path.dirname(source)) == _key(target):
            in_place += 1
            continue
        if not env.same_volume(source, root):
            builder.issue("cross_volume_disabled", "Sorting moves files within one drive; this file is on another "
                                                   "drive. Copy it instead.", source)
            continue
        if not builder.destination_folder(target):
            continue
        destination = os.path.join(target, os.path.basename(source))
        if not builder.destination_free(destination, None):
            continue
        builder.add(kind=OperationKind.MOVE, source=source, destination=destination, is_dir=fp.is_dir, size=fp.size,
                    fingerprint=fp, document_id=item.document_id, reference=item.reference,
                    outside_workspaces=builder.outside(source))
    builder.item = None
    if in_place:
        what = f"{in_place} files are" if in_place != 1 else "1 file is"
        builder.issue("already_sorted", f"{what} already in the right folder and left where it is.", warning=True)


def _batch_rename(builder: _Builder) -> None:
    """M6: one rename rule over several items, each staying in its folder. Extensions are kept; a new name
    that already exists (including another selected item's current name: no swaps) blocks the task."""
    from syami.domain.organise import new_name

    spec = builder.spec
    rule = spec.rename_rule
    items = [item for item in spec.selection.items if _key(item.path) not in builder.without] if spec.selection else []
    if rule is None:
        builder.issue("rename_rule", "Say how to rename them: add prefix, add suffix, replace, number or add date.")
        return
    seen: set[str] = set()
    unchanged = 0
    for index, item in enumerate(items, 1):
        if _key(item.path) in seen:
            builder.issue("duplicate_item", "The same item is selected twice.", item.path)
            continue
        seen.add(_key(item.path))
        fp = builder.source(item)
        if fp is None:
            continue
        source = os.path.abspath(item.path)
        old = os.path.basename(source)
        name = new_name(rule, old, index, len(items), fp.mtime_ns / 1e9, fp.is_dir)
        if name == old:
            unchanged += 1
            continue
        problem = name_problem(name)
        if problem:
            builder.issue("bad_name", f"{old} → {name}: not allowed: {problem}.", source)
            continue
        destination = os.path.join(os.path.dirname(source), name)
        if not builder.destination_free(destination, source if same_name(name, old) else None):
            continue
        builder.add(kind=OperationKind.MOVE, source=source, destination=destination, is_dir=fp.is_dir, size=fp.size,
                    fingerprint=fp, document_id=item.document_id, reference=item.reference,
                    outside_workspaces=builder.outside(source))
    if unchanged:
        builder.issue("rename_unchanged", f"{unchanged} item{'s keep their names' if unchanged != 1 else ' keeps its name'}"
                                          " (the rule does not change them).", warning=True)


def _create(builder: _Builder) -> None:
    targets = builder.spec.new_paths
    if not targets:
        builder.issue("no_destination", "Name the folder to create, e.g. D:\\Projects\\Thesis.")
        return
    for target in targets:
        path = os.path.abspath(os.path.expanduser(target))
        if not os.path.isabs(target):
            builder.issue("not_absolute", "Name the folder by its full path, e.g. D:\\Projects\\Thesis.", target)
            continue
        problem = name_problem(os.path.basename(path.rstrip("\\/")))
        if problem:
            builder.issue("bad_name", f"That folder name is not allowed: {problem}.", path)
            continue
        if os.path.isdir(path):
            builder.issue("exists", "That folder already exists; it is used as it is and never re-created.", path)
            continue
        if os.path.lexists(path):
            builder.issue("collision", "A file with that name already exists there.", path)
            continue
        builder.destination_folder(path)


_UNDO_NOTES = {
    TaskType.CREATE_FOLDER: "Undo removes the new folder while it is still empty.",
    TaskType.RENAME: "Undo renames it back, if nothing has taken the old name.",
    TaskType.COPY: "Undo sends the copies to the Recycle Bin, if they are unchanged.",
    TaskType.MOVE: "Undo moves the items back, if nothing has taken their old places.",
    TaskType.SORT: "Undo moves the files back and removes the new folders while they are empty.",
    TaskType.BATCH_RENAME: "Undo gives the items their old names back, if nothing has taken them.",
    TaskType.RECYCLE: ("Undo restores the items from the Recycle Bin while they are still there; Windows or "
                       "you can remove Recycle Bin items at any time, and then they cannot be restored."),
}


def undo_note(plan: TaskPlan, allow_recycle: bool = True) -> str:
    note = _UNDO_NOTES.get(plan.task_type, "")
    if plan.task_type is TaskType.COPY and not allow_recycle:
        note = "Undo can't remove copies in this build (the Recycle Bin is turned off); delete them yourself if needed."
    if any(op.cross_volume for op in plan.operations):
        note += (" Moves to another drive copy, verify, then recycle the original; undo restores the original "
                 "from the Recycle Bin and recycles the copy.")
    return note.strip()


def _describe(spec: TaskSpec, operations: list[PlannedOperation]) -> str:
    changed = [op for op in operations if op.kind is not OperationKind.CREATE_FOLDER]
    count, kinds = len(changed), {op.is_dir for op in changed}
    thing = "item" if len(kinds) != 1 else "folder" if True in kinds else "file"
    if not count and spec.selection is not None:
        count, thing = len(spec.selection.items), "file" if all(os.path.isfile(item.path) for item in spec.selection.items) else "item"  # nothing could be planned: describe what was asked
    noun = f"{count} {thing}{'s' if count != 1 else ''}"
    if spec.task_type is TaskType.CREATE_FOLDER:
        made = [op.destination for op in operations if op.kind is OperationKind.CREATE_FOLDER]
        return f"Create folder {made[-1]}" if len(made) == 1 else f"Create {len(made)} folders"
    if spec.task_type is TaskType.SORT:
        moved = [op for op in operations if op.kind is OperationKind.MOVE]
        made = sum(1 for op in operations if op.kind is OperationKind.CREATE_FOLDER)
        return (f"Sort {len(moved)} file{'s' if len(moved) != 1 else ''} by {spec.sort_by}"
                + (f" ({made} new folder{'s' if made != 1 else ''})" if made else ""))
    if spec.task_type is TaskType.BATCH_RENAME and spec.rename_rule is not None:
        return f"Rename {noun}: {spec.rename_rule.describe()}"
    if spec.task_type is TaskType.RENAME and operations:
        last = operations[-1]
        return f"Rename {os.path.basename(last.source or '')} to {os.path.basename(last.destination or '')}"
    verb = {TaskType.COPY: "Copy", TaskType.MOVE: "Move", TaskType.RECYCLE: "Recycle"}.get(spec.task_type, "Change")
    where = f" to {spec.destination}" if spec.destination and spec.task_type in (TaskType.COPY, TaskType.MOVE) else ""
    return f"{verb} {noun}{where}"


def build_preview(spec: TaskSpec, env: TaskEnvironment, token: str | None = None) -> Preview:
    """Plan and validate `spec` against the filesystem as it is now."""
    builder = _Builder(spec, env)
    if spec.task_type is TaskType.CREATE_FOLDER:
        _create(builder)
    elif spec.task_type in (TaskType.COPY, TaskType.MOVE):
        _transfer(builder, spec.task_type.value)
    elif spec.task_type is TaskType.RENAME:
        _rename(builder)
    elif spec.task_type is TaskType.RECYCLE:
        _recycle(builder)
    elif spec.task_type is TaskType.SORT:
        _sort(builder)
    elif spec.task_type is TaskType.BATCH_RENAME:
        _batch_rename(builder)
    else:
        raise ValueError(f"not a planned task type: {spec.task_type}")
    if spec.selection is not None and not spec.selection.items and spec.task_type is not TaskType.CREATE_FOLDER:
        builder.issue("nothing_selected", "Nothing is selected.")
    if spec.without and not any(op.source for op in builder.operations) and not any(i.severity is Severity.BLOCKING for i in builder.issues):
        builder.issue("all_left_out", "Everything is left out, so there is nothing to do.")
    if spec.task_type is not TaskType.COPY and spec.task_type is not TaskType.CREATE_FOLDER:
        programs = Programs(env.workspace_roots)
        inside_one = [top for op in builder.operations if op.source and not op.is_dir and op.kind is not OperationKind.CREATE_FOLDER
                      and (top := programs.folder_of(op.source)) is not None]
        if inside_one:
            n, places = len(inside_one), list(dict.fromkeys(os.path.basename(p) for p in inside_one))
            builder.issue("inside_program", f"{n:,} of these files {'is' if n == 1 else 'are'} inside a program's folder ({', '.join(places[:3])}"
                                            f"{' and others' if len(places) > 3 else ''}). It may stop working without {'it' if n == 1 else 'them'}.",
                          warning=True)
    if any(op.outside_workspaces for op in builder.operations):
        builder.issue("outside_workspaces", "Some paths are outside your workspaces. Syami acts on them for this "
                                            "request only; they are not indexed or added to a workspace.",
                      warning=True)
    plan = TaskPlan(spec.task_type, tuple(builder.operations), spec.selection, spec.destination,
                    _describe(spec, builder.operations))
    return Preview(token or uuid.uuid4().hex, plan, tuple(builder.issues),
                   tuple(builder.recycle_checks), undo_note(plan, env.allow_recycle))


def explicit_selection(paths: list[str] | tuple[str, ...]) -> Selection:
    return Selection(tuple(ItemRef(os.path.abspath(os.path.expanduser(p))) for p in paths), "paths",
                     description="named paths")
