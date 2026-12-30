"""File-task contracts (ASSISTANT_TASKS_MODELS §6–§11; D-063, D-071, D-079, D-085, D-087).

Pure types and pure functions only: no I/O, nothing that renders text for a terminal.

Pipeline: `TaskSpec` (what the user asked, structured) → `Selection` (the resolved items) →
`TaskPlan` (ordered primitive operations with fingerprints) → validation issues → `Preview`
(plan + issues, approvable or not) → explicit approval → journaled execution → `TaskReport`.

Exactly four primitives exist (§7.2): create folder, copy, move-or-rename, recycle. A cross-volume
move is a move whose execution is staged (copy → verify → publish → journal → recheck → recycle).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
import re

from syami.domain.organise import RenameRule


class TaskType(str, Enum):
    CREATE_FOLDER = "create_folder"
    COPY = "copy"
    MOVE = "move"
    RENAME = "rename"
    RECYCLE = "recycle"
    SORT = "sort"  # M6: files into subfolders by type, extension, date or size (create folder + move)
    BATCH_RENAME = "batch_rename"  # M6: a rename rule over several items (moves within their folders)
    UNDO = "undo"
    FINISH = "finish"  # complete an interrupted cross-volume move (recycle the kept source)


class OperationKind(str, Enum):
    CREATE_FOLDER = "create_folder"
    COPY = "copy"
    MOVE = "move"  # move or rename; `cross_volume` selects the staged mechanism
    RECYCLE = "recycle"
    RESTORE = "restore"  # undo of a recycle: a validated no-replace move out of the Recycle Bin
    REMOVE_EMPTY_FOLDER = "remove_empty_folder"  # undo of a create folder, only while it is still empty


class OpState(str, Enum):
    """§11.1. Forward states, final states, and the states recovery resolves to."""
    PLANNED = "planned"
    STARTED = "started"
    COPIED = "copied"
    VERIFIED = "verified"
    PUBLISHED = "published"
    RECYCLE_STARTED = "recycle_started"
    SOURCE_REMOVED = "source_removed"
    DONE = "done"
    SKIPPED = "skipped"
    FAILED = "failed"
    NOT_STARTED = "not_started"  # the batch stopped before reaching it
    UNDONE = "undone"
    NOT_DONE = "not_done"  # recovery: the interrupted operation had not taken effect
    INTERRUPTED_BOTH_EXIST = "interrupted_both_exist"  # recovery: copy published, source kept
    ANOMALY = "anomaly"  # recovery: the filesystem matches no expected state; nothing touched
    PERMANENTLY_DELETED = "permanently_deleted"  # T10: Windows removed the item although asked to recycle


IN_FLIGHT = frozenset({OpState.STARTED, OpState.COPIED, OpState.VERIFIED, OpState.PUBLISHED,
                       OpState.RECYCLE_STARTED, OpState.SOURCE_REMOVED})
NEEDS_USER = frozenset({OpState.INTERRUPTED_BOTH_EXIST, OpState.ANOMALY})
FINAL = frozenset({OpState.DONE, OpState.SKIPPED, OpState.FAILED, OpState.NOT_STARTED, OpState.UNDONE,
                   OpState.NOT_DONE, OpState.PERMANENTLY_DELETED})


class TaskState(str, Enum):
    RUNNING = "running"
    DONE = "done"  # every operation done
    PARTIAL = "partial"  # some done, some skipped or failed
    FAILED = "failed"  # nothing done
    INTERRUPTED = "interrupted"  # found in flight at start-up; resolved by recovery
    NEEDS_ATTENTION = "needs_attention"  # recovery left an item for the user to decide
    UNDONE = "undone"
    PARTLY_UNDONE = "partly_undone"


class UndoAvailability(str, Enum):
    """D-085: checked when undo is requested."""
    AVAILABLE = "available"
    PARTLY_AVAILABLE = "partly_available"
    UNAVAILABLE = "unavailable"
    EXPIRED = "expired"


RETENTION_DAYS = 30  # D-085: user-visible history and undo information
PARTIAL_SUFFIX = ".syami-partial"  # Syami's temporary copy output; never a user file (§10.2, §11.3)


# --- what was asked ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class ItemRef:
    """One item the user selected: a resolved path, with the document id and result reference it came
    from when it came from search results (§5.1). `path` is what is validated, never display text."""
    path: str
    document_id: int | None = None
    reference: str | None = None  # "R2.3"
    workspace: str | None = None  # the workspace the document belongs to, when known


@dataclass(frozen=True)
class Selection:
    """The resolved items of a task (§8). `complete` is True only for a complete set (an explicit list of
    paths, a complete handle); picks from a ranked handle are explicit picks, never "all matches"."""
    items: tuple[ItemRef, ...]
    source: str  # "paths" | "handle" | "undo"
    handle: str | None = None
    handle_kind: str | None = None  # "complete" | "ranked"
    description: str = ""  # how it was chosen, e.g. "R2 items 1-3"


@dataclass(frozen=True)
class Step:
    """One action of a plan made in /plan. Every step is about all the files of the plan, in the order given; after a copy
    the later steps are about the copies."""
    action: str  # "move" | "copy" | "rename" | "sort"
    text: str = ""  # move, copy: the folder's full path; rename: the new name, without an ending
    by: str = ""  # sort: "type" | "name" | "year" | "size"


STEP_KEYS = ("type", "name", "year", "size")


def steps_fit(actions: tuple[str, ...]) -> bool:
    """Which actions make sense together: each once, and no move after a copy (which has its folder already) or after sorting
    (which it would undo). The page offers only these."""
    return bool(actions) and len(set(actions)) == len(actions) and set(actions) <= {"move", "copy", "rename", "sort"} and \
        not ("move" in actions and set(actions[:actions.index("move")]) & {"copy", "sort"})


def steps_type(actions: tuple[str, ...]) -> TaskType:
    """What such a plan is in the history: a kind every version of Syami knows."""
    return next(kind for name, kind in (("sort", TaskType.SORT), ("move", TaskType.MOVE), ("copy", TaskType.COPY), ("rename", TaskType.BATCH_RENAME)) if name in actions)


@dataclass(frozen=True)
class TaskSpec:
    """The structured task, from structured syntax or a natural-language request (both go through the
    same parser and the same services)."""
    task_type: TaskType
    selection: Selection | None = None
    destination: str | None = None  # a folder for copy/move; the new name for rename
    text: str = ""  # the user's words
    new_paths: tuple[str, ...] = ()  # CREATE_FOLDER: the folders to create (absolute paths)
    undo_task: int | None = None  # UNDO / FINISH: the task it concerns
    sort_by: str | None = None  # SORT: one of domain.organise.SORT_KEYS
    rename_rule: "RenameRule | None" = None  # BATCH_RENAME
    then_remove: str | None = None  # MOVE: a folder removed after the move, only if it is then empty (D-135)
    without: tuple[str, ...] = ()  # paths left out of the plan by hand: never touched by it
    steps: tuple[Step, ...] = ()  # a plan of one or several actions on the selection (/plan); `task_type` is then `steps_type`


# --- fingerprints ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class Fingerprint:
    """§10.1: identity and state of an item at preview time. For a folder: its file id plus the counts
    and total size of its contents."""
    path: str
    is_dir: bool
    volume: int
    file_id: int
    size: int
    mtime_ns: int
    files: int = 0  # folders: files inside (recursive)
    folders: int = 0

    def same_item(self, other: "Fingerprint | None") -> bool:
        """The same file system object (volume serial + file index), wherever it is now."""
        return other is not None and self.volume == other.volume and self.file_id == other.file_id

    def unchanged(self, other: "Fingerprint | None") -> bool:
        """The same object with the same size, modified time and (folders) contents summary."""
        return (other is not None and self.same_item(other) and self.is_dir == other.is_dir
                and self.size == other.size and self.mtime_ns == other.mtime_ns
                and self.files == other.files and self.folders == other.folders)

    def to_json(self) -> str:
        return json.dumps(self.__dict__, sort_keys=True)

    @classmethod
    def from_json(cls, text: str | None) -> "Fingerprint | None":
        return cls(**json.loads(text)) if text else None


# --- plans ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class PlannedOperation:
    seq: int
    kind: OperationKind
    source: str | None  # None for create folder
    destination: str | None  # None for recycle
    is_dir: bool = False
    size: int = 0  # bytes (recursive for folders)
    fingerprint: Fingerprint | None = None
    digest: str | None = None  # SHA-256 (tree digest for folders), for copies, cross-volume moves and undo
    cross_volume: bool = False
    undo_of: int | None = None  # the journal operation id this one reverses
    bin_item: str | None = None  # RESTORE: the Recycle Bin item to move back
    document_id: int | None = None
    reference: str | None = None
    outside_workspaces: bool = False  # an explicitly named path outside every workspace (allowed, stated)

    @property
    def undoable(self) -> bool:
        return self.kind in (OperationKind.CREATE_FOLDER, OperationKind.COPY, OperationKind.MOVE,
                             OperationKind.RECYCLE)


class Severity(str, Enum):
    BLOCKING = "blocking"  # the plan cannot be approved while this stands
    WARNING = "warning"  # stated in the preview; approval still possible


@dataclass(frozen=True)
class Issue:
    """A validation finding. `code` is stable (tests, rendering); `message` is plain and factual."""
    code: str
    message: str
    path: str | None = None
    severity: Severity = Severity.BLOCKING
    item: str | None = None  # the selected item it is about: leaving that one out settles it


@dataclass(frozen=True)
class TaskPlan:
    task_type: TaskType
    operations: tuple[PlannedOperation, ...]
    selection: Selection | None
    destination: str | None = None
    description: str = ""
    undo_of_task: int | None = None

    @property
    def total_bytes(self) -> int:
        return sum(op.size for op in self.operations if op.kind is not OperationKind.CREATE_FOLDER)

    def digest(self) -> str:
        """A hash of exactly what was previewed; execution refuses a plan whose hash differs."""
        payload = [(op.seq, op.kind.value, op.source, op.destination, op.is_dir, op.size, op.cross_volume,
                    op.fingerprint.to_json() if op.fingerprint else None, op.digest, op.undo_of, op.bin_item)
                   for op in self.operations]
        return hashlib.sha256(json.dumps([self.task_type.value, self.undo_of_task, payload]).encode()).hexdigest()


@dataclass(frozen=True)
class RecycleCheck:
    """§10.4 pre-check result for one drive."""
    drive: str
    ok: bool
    reason: str | None = None  # why refused
    capacity: int | None = None
    current: int | None = None
    batch: int = 0
    margin: int = 0


@dataclass(frozen=True)
class Preview:
    """What the user approves. `token` identifies this exact preview: approval applies to it alone."""
    token: str
    plan: TaskPlan
    issues: tuple[Issue, ...] = ()
    recycle_checks: tuple[RecycleCheck, ...] = ()
    undo_note: str = ""  # whether and how this can be undone
    availability: UndoAvailability | None = None  # for undo previews (D-085)

    @property
    def blocking(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.BLOCKING)

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(i for i in self.issues if i.severity is Severity.WARNING)

    @property
    def approvable(self) -> bool:
        return bool(self.plan.operations) and not self.blocking


# --- outcomes -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class OperationResult:
    seq: int
    kind: OperationKind
    source: str | None
    destination: str | None
    state: OpState
    detail: str | None = None
    bin_item: str | None = None


@dataclass(frozen=True)
class TaskReport:
    task_id: int
    task_type: TaskType
    state: TaskState
    results: tuple[OperationResult, ...]
    undo_note: str = ""
    stale: bool = False  # the plan had changed since the preview: nothing ran, a fresh preview follows

    def count(self, state: OpState) -> int:
        return sum(1 for r in self.results if r.state is state)


@dataclass(frozen=True)
class RecoveredOperation:
    task_id: int
    seq: int
    kind: OperationKind
    source: str | None
    destination: str | None
    previous: OpState
    resolved: OpState
    detail: str


@dataclass(frozen=True)
class RecoveryReport:
    operations: tuple[RecoveredOperation, ...] = ()
    removed_partials: tuple[str, ...] = ()

    @property
    def needs_user(self) -> tuple[RecoveredOperation, ...]:
        return tuple(o for o in self.operations if o.resolved in NEEDS_USER)


@dataclass(frozen=True)
class HistoryEntry:
    task_id: int
    task_type: TaskType
    state: TaskState
    description: str
    created_at: float
    finished_at: float | None
    operations: int
    done: int
    undo_of: int | None = None


# --- pure validation helpers (§9) ------------------------------------------------------------------

_RESERVED = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\..*)?$", re.I)
_FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
USUAL_PATH_LENGTH = 259  # without that prefix
MAX_PATH_LENGTH = 32_000  # with the \\?\ prefix Windows allows ~32,767; Syami stays below


def name_problem(name: str) -> str | None:
    """Why `name` is not a valid Windows file or folder name, or None (§9)."""
    if not name or not name.strip():
        return "the name is empty"
    if name in (".", ".."):
        return "'.' and '..' are not names"
    if _FORBIDDEN.search(name):
        return 'names cannot contain < > : " / \\ | ? * or control characters'
    if name != name.rstrip(" ."):
        return "names cannot end with a space or a dot"
    if _RESERVED.match(name.split(".")[0] if "." in name else name) or _RESERVED.match(name):
        return f"'{name}' is a name Windows reserves"
    if len(name) > 255:
        return "the name is longer than 255 characters"
    return None


def same_name(a: str, b: str) -> bool:
    """Windows names compare case-insensitively (§9)."""
    return a.casefold() == b.casefold()
