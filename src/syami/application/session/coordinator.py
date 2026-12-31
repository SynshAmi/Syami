"""The session coordinator (D-084, D-089): owns one Syami session's lifecycle and every turn.

- **Lifecycle:** `start()` returns immediately. The embedding model loads and the background lane
  starts on their own threads, so the greeting and the prompt never wait for a model (D-089).
  `shutdown()` stops the lane at its next checkpoint.
- **Turns:** `route()` turns a line into a structured request (the deterministic router);
  `handle()` validates and executes it through the application services and returns a typed
  outcome for the interface to render. Commands and natural language reach the same services.
- **Session state** lives in memory only and ends with the session (D-064): the result sets shown
  (`R1`, `R2`, ...), a pending clarification, and the answers given.
- **Activity events** report what genuinely happens (`events`); nothing reacts to them.

Nothing here renders text or touches the terminal.
"""
from __future__ import annotations

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from enum import Enum
import logging
import os
import re
import threading
import time
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from syami.application.exclusion import policy as exclusions
from syami.application import workspaces as ws
from syami.application.programs import INCLUDING
from syami.application.search.planning.vocabulary import spelled_out
from syami.application.folders import Folder, FolderError, FolderRemoval, list_folders
from syami.application.session.events import Activity, ActivityBus
from syami.application.session.lane import BackgroundLane, LaneSnapshot
from syami.application.session.router import has_task_structure, refers_back, route
from syami.application.status import IndexStatus, index_status
from syami.domain.request import Request, RequestKind, Source
from syami.domain.search import ResponseState, SearchResponse, SearchResult
from syami.infrastructure.database.db import init_db

logger = logging.getLogger(__name__)

MAX_RESULT_SETS = 20  # kept in memory for this session; older ones are dropped
PAGE_SIZE = 10  # a page of a list that isn't ranked by evidence (by file details, visual search)
MATCHES_PER_PAGE = 5  # a page of a search's results (D-133)
_REGISTRY = object()  # look the active index up per search (as SearchCoordinator does)


class ModelState(str, Enum):
    NOT_LOADED = "not_loaded"
    LOADING = "loading"
    READY = "ready"
    MISSING = "missing"  # not installed (D-057): search runs without the semantic channels
    FAILED = "failed"


# --- outcomes: typed results the interface renders -------------------------------------------------

@dataclass(frozen=True)
class ResultSet:
    handle: str  # "R1", "R2", ...
    search_text: str
    response: SearchResponse
    answers: dict[int, str] = field(default_factory=dict)
    broader: bool = False
    workspace_id: int | None = None  # the workspace searched; None with `everywhere` or before any exists
    workspace: str | None = None  # its name, for the results header
    everywhere: bool = False  # every workspace, asked for explicitly (D-094)
    # M3 (§5.1): `ranked` (a search: best matches first, never "every matching file") or `complete` (a
    # metadata list whose membership is fully defined, resolved without a cap). A derived set (filter,
    # exclude) keeps its parent's kind and records where it came from; sets are never edited in place.
    kind: str = "ranked"
    parent: str | None = None
    derivation: str | None = None
    stale: bool = False  # a complete list whose folders could not be looked through again before it was made
    other_workspaces: bool = False  # possible matches from other workspaces, shown at the user's choice
    # Made from these files only (attached, selected or the list on screen): their ids, and what they are called
    within: tuple[int, ...] | None = None
    within_label: str = ""

    @property
    def items(self) -> tuple[SearchResult, ...]:
        return self.response.results


@dataclass(frozen=True)
class Checked:
    """What a list was made from when its folders were not looked through just before: the last look instead."""
    at: float | None  # when the last look that reached its end began; None: a first look has not ended yet
    looking: bool = False  # folders are being looked through now, so files may still turn up
    gaps: bool = False  # some paths could not be opened at that look, so files in them may be missing
    problem: str | None = None  # "elsewhere" (another Syami process does the looking), or the error that stopped it


@dataclass(frozen=True)
class SearchOutcome:
    result_set: ResultSet
    refined_from: str | None = None  # the handle it re-ran (answers, broader search)
    start: int = 0  # the first item shown (0-based); the page ends at `page_end`
    roots: tuple[str, ...] = ()  # the indexed folders, so results can be shown relative to them
    offer_all: bool = False  # nothing in this workspace, and others exist: offer `/search all` (never run it)
    shown_search: str | None = None  # a refinement's new search text, shown before the results (§5.4)
    # Nothing in the active workspace, but possible matches elsewhere: (workspace name, count) pairs. They are
    # shown only if the user says yes; workspace membership never changes.
    elsewhere: tuple[tuple[str, int], ...] = ()
    # Nothing matched while the search's files are not all prepared or found yet (S7): (files waiting to be read
    # there, whether folders there are still being looked through). A no-hit must not read as "it isn't there".
    incomplete: tuple[int, bool] | None = None
    # A folder's contents (D-135): the folder, and its subfolders' names (shown above its files, which are the list).
    folder: str | None = None
    folders: tuple[str, ...] = ()
    folders_left_out: frozenset[str] = frozenset()  # of `folders`: on disk, but left out by an exclusion
    checked: Checked | None = None  # a complete list whose folders could not be looked through again first
    # A change described by a subject ("move all java related files to X"): the instruction for the files chosen from these
    then: str = ""
    subject: str = ""
    exact: str = ""  # the same change for the file type of that name only (".java files")
    none_of: str = ""  # there are no files of the type asked for ("java files"): these are about it


@dataclass(frozen=True)
class TaskPreviewOutcome:
    """A file task's preview (§7.1). With `approvable`, a yes runs exactly this plan and nothing else."""
    pending: Any  # application.tasks.service.PendingTask
    stale_reason: str | None = None  # the earlier approval was voided because something changed
    read_as: str | None = None  # M5: the command the language model's reading was checked as
    default_note: str | None = None  # M4 (D-110): a saved default filled a missing part (said in the preview)
    in_programs: int = 0  # files that fit the words but lie inside a program's folder, and were left out
    with_programs: str = ""  # the same request with them
    left_in_programs: tuple[tuple[str, str], ...] = ()  # those files: (path, the program's folder)
    every: bool = False  # the words described a set ("all PDFs"), however many files it has now
    about: str = ""  # that set's type is a subject too ("java"): other files may be about it (`also_about`)

    @property
    def preview(self):
        return self.pending.preview


@dataclass(frozen=True)
class MemoryOutcome:
    """`/memory`: what Syami remembers (application/preferences.py), this session's one-time style, and what
    just changed."""
    memory: Any  # preferences.Memory
    session: dict
    note: str | None = None
    personality: Any = None  # this session's custom personality, if any (D-111)
    personality_off: bool = False


@dataclass(frozen=True)
class PersonalityOutcome:
    """A personality request (D-111): what is in force now, and whether saving it as the default is being asked."""
    action: str  # set | reset | restore | save | failed | needs_model | nothing_to_save
    profile: Any = None  # personality.Profile now in force (None: Syami's normal personality)
    note: str | None = None
    asking_to_save: bool = False


@dataclass(frozen=True)
class PreferenceOutcome:
    """An explicit style instruction: what was saved, and what applies to this session only."""
    saved: tuple  # preferences.Instruction
    session_only: tuple
    style: dict  # the style now in force (the acknowledgement uses it)


@dataclass(frozen=True)
class TaskQuestionOutcome:
    """An incomplete task: the one thing still missing is asked (application/tasks/clarify.py). The answer
    completes the command, which then gets the ordinary preview; nothing runs without the explicit yes."""
    question: Any  # application.tasks.clarify.TaskQuestion


@dataclass(frozen=True)
class DuplicatesOutcome:
    """M6: exact duplicate groups; `result_set` is a complete handle over the extra copies (oldest kept)."""
    report: Any  # application.tasks.duplicates.DuplicateReport
    result_set: "ResultSet | None"
    where: str
    in_programs: int = 0  # files inside programs, not compared
    with_programs: str = ""
    left_in_programs: tuple[tuple[str, str], ...] = ()  # those files: (path, the program's folder)


@dataclass(frozen=True)
class CleanupSection:
    title: str
    result_set: "ResultSet | None"
    total: int
    count: int


@dataclass(frozen=True)
class CleanupOutcome:
    """M6 guided cleanup: explicit lists (large, old, extra copies), each a complete handle. Nothing proposed
    runs without an ordinary, previewed task."""
    sections: tuple[CleanupSection, ...]
    where: str
    duplicates: Any


@dataclass(frozen=True)
class TaskReportOutcome:
    report: Any  # domain.tasks.TaskReport


@dataclass(frozen=True)
class HistoryOutcome:
    entries: tuple
    cleared: int | None = None


@dataclass(frozen=True)
class OpenOutcome:
    """Open or Show in File Explorer (D-077, D-083). `done` False with a `reason` when it did not happen;
    `confirm` when a risky file waits for the user's explicit yes."""
    action: str  # open | explorer
    reference: str  # "R2.3"
    path: str
    category: str = "normal"  # normal | risky | blocked
    done: bool = False
    reason: str | None = None
    confirm: bool = False
    extension: str = ""


@dataclass(frozen=True)
class DetailsOutcome:
    handle: str
    number: int
    result: SearchResult
    exists: bool  # the file is still at its indexed path


@dataclass(frozen=True)
class PassageOutcome:
    """Where one result says something (D-129): "where is drones mentioned in file one?". `excerpts` are (where in
    the file, e.g. "page 3", or "", the passage around the words), best first; empty when the words are not in the
    file's readable text. `readable` is False when Syami has no text of this file to look in."""
    handle: str
    number: int
    result: SearchResult
    terms: str
    excerpts: tuple[tuple[str, str], ...]
    readable: bool = True


@dataclass(frozen=True)
class EvidenceItem:
    """Why one result matched, from its stored text only (D-131). `how`: "words" (the search's words are in it),
    "meaning" (no word matched; its closest passage in meaning is shown, said as such), "name" (its name or details
    only: no stored text matched), "filter" (a complete list's file details), "unreadable" (its text isn't stored)."""
    number: int
    result: SearchResult
    how: str
    excerpts: tuple[tuple[str, str], ...] = ()  # (where, text)


@dataclass(frozen=True)
class EvidenceOutcome:
    """"What matches?" / "why these?": the latest results' own evidence, never a model's words (D-131)."""
    handle: str
    search_text: str
    words: str  # the words looked for in the text
    items: tuple[EvidenceItem, ...]
    total: int  # results in the set
    filters: tuple[str, ...] = ()  # a complete list's file details


@dataclass(frozen=True)
class FolderEntry:
    path: str
    depth: int  # 0 for the folder listed
    files: int  # files directly inside it
    folders: int  # folders directly inside it
    left_out: bool = False  # on disk, but left out of the workspace by an exclusion; not looked into
    files_left_out: int = 0  # of `files`, those left out one by one


@dataclass(frozen=True)
class FolderTreeOutcome:
    """The real folders on disk under the workspace (or one of its folders) (D-131): the filesystem decides what
    exists, not the index. Links and junctions are listed, never followed."""
    folders: tuple[FolderEntry, ...]
    asked: str  # "" for the workspace, else the folder name asked for
    truncated: bool = False
    links: int = 0  # junctions and symbolic links seen and not followed


@dataclass(frozen=True)
class StatusOutcome:
    index: IndexStatus
    lane: LaneSnapshot | None
    embedding: ModelState
    embedding_source: str | None = None  # "store", "cache", "path" once loaded
    llm: Any = None  # application.llm.runtime.LLMStatus
    storage: Any = None  # application.status.StorageStatus (Group 0); None if it could not be read
    indexing_elsewhere: bool = False  # another Syami window owns the index (G1.1); this one only observes
    reading: Any = None  # documents.activity.Reading: a file this window's lane has been preparing for a while


@dataclass(frozen=True)
class LLMOutcome:
    """The language model's status, after a change if one was asked for (D-072, D-074)."""
    status: Any  # LLMStatus
    changed: str | None = None  # "on" | "off" | "unloaded"
    reason: str | None = None  # why a request could not be done
    usage: tuple[tuple[str, int, float], ...] = ()  # this session's model requests by purpose (D-131)


@dataclass(frozen=True)
class LLMTestOutcome:
    result: Any  # SelfTest


@dataclass(frozen=True)
class LLMEnablePreview:
    """On a machine with 8 GB of RAM or less the model is off by default; turning it on shows this first (D-074)."""
    memory_mb: int  # the catalog's estimate
    total_gb: float


@dataclass(frozen=True)
class FoldersOutcome:
    folders: tuple[Folder, ...]


@dataclass(frozen=True)
class FolderAdded:
    folder: Folder
    scanning: bool
    workspace: str | None = None
    replaced: tuple[str, ...] = ()  # the workspace's folders inside the new one, now covered by it


@dataclass(frozen=True)
class WorkspaceSummary:
    workspace: Any  # application.workspaces.Workspace
    documents: int
    active: bool


@dataclass(frozen=True)
class WorkspaceStart:
    """The active workspace when a session starts (D-121): restored from an earlier session or just created, its
    folders, files and stage (application.status.WorkspaceProgress), and whether another Syami window indexes."""
    workspace: Any  # application.workspaces.Workspace
    restored: bool
    progress: Any  # application.status.WorkspaceProgress
    indexing_elsewhere: bool = False


@dataclass(frozen=True)
class WorkspacesOutcome:
    workspaces: tuple[WorkspaceSummary, ...]
    changed: str | None = None  # created | switched | renamed | removed
    name: str | None = None  # the workspace it concerns


@dataclass(frozen=True)
class WorkspaceInfo:
    summary: WorkspaceSummary
    folders: tuple[Folder, ...]
    exclusions: tuple[dict, ...]  # its own
    indexing: bool  # the background lane is working
    extensions: tuple[tuple[str, int], ...] = ()  # (extension, count) in this workspace
    subfolders: tuple[str, ...] = ()  # immediate subfolder names under the workspace roots
    subfolders_left_out: frozenset[str] = frozenset()  # of those, the ones an exclusion leaves out


@dataclass(frozen=True)
class RemoveWorkspacePreview:
    workspace: Any
    documents: int
    rules: int = 0  # its own exclusions, which go with it


@dataclass(frozen=True)
class FolderRemoved:
    removal: FolderRemoval


@dataclass(frozen=True)
class ExclusionsOutcome:
    rules: tuple[dict, ...]
    changed: dict | None = None  # the rule just added or switched
    removed: str | None = None


@dataclass(frozen=True)
class Message:
    """A deterministic reply. `code` selects the interface's wording; `data` fills it in."""
    code: str
    data: dict[str, Any] = field(default_factory=dict)
    error: bool = False


@dataclass(frozen=True)
class Quit:
    pass


@dataclass(frozen=True)
class ModelsOutcome:
    models: tuple  # ModelInfo, application.models.manager
    details: bool = False  # every piece, with its id, size and licence


@dataclass(frozen=True)
class ImportPreview:
    """The consent details of a local import; nothing happens until the user confirms (D-065)."""
    plan: Any  # ImportPlan


@dataclass(frozen=True)
class InstallPreview:
    """A one-step install of the language model or visual search, before the user's yes (D-129)."""
    plan: Any  # application.models.installer.InstallPlan


@dataclass(frozen=True)
class ModelsInstalled:
    """What an install did, and its health check: True (it works), False (installed, but the check failed: `note`
    says why) or None (not checked)."""
    pack: str
    installed: tuple  # CatalogEntry
    healthy: bool | None = None
    note: str = ""
    kept: tuple = ()  # CatalogEntry: pieces that were already installed (when `failed` lists others)
    failed: tuple = ()  # (CatalogEntry, reason): pieces that could not be installed; the pack is not ready
    cancelled: bool = False


@dataclass(frozen=True)
class RemovePreview:
    entry: Any  # CatalogEntry


@dataclass(frozen=True)
class ModelImported:
    entry: Any
    installed: Any  # InstalledModel


@dataclass(frozen=True)
class ModelVerified:
    entry: Any
    result: Any  # VerifyResult


@dataclass(frozen=True)
class ModelRemoved:
    entry: Any


WEAK_SHOWN = 3  # the closest files listed when nothing is a confident match; `more` shows the rest


def confident_first(response: SearchResponse) -> SearchResponse:
    """D-132: the confident results of every section before any weaker one, so the first page can be exactly the
    matches, numbered without gaps. The search's own ranking (and its evaluation) is not changed."""
    if response.confident_count is None:
        return response
    results = tuple(sorted(response.results, key=lambda r: r.strength == "weak"))  # stable
    return replace(response, results=results,
                   confident_count=sum(r.strength not in (None, "weak") for r in results))


def match_count(response: SearchResponse) -> int:
    """The results that aren't weaker files; they come first (`confident_first`). All of an unranked list."""
    return sum(r.strength != "weak" for r in response.results)


def page_end(response: SearchResponse, start: int = 0) -> int:
    """Where the page that begins at `start` ends. A page of matches never runs on into weaker files (D-132, D-133);
    with no match at all, the first page is the few closest files."""
    count, matches = len(response.results), match_count(response)
    if response.confident_count is None:
        return min(start + PAGE_SIZE, count)
    if start < matches:
        return min(start + MATCHES_PER_PAGE, matches)
    return min(start + (MATCHES_PER_PAGE if start else WEAK_SHOWN), count)


def _stems(terms: str) -> list[str]:
    from syami.domain.phrases import fold

    words = [word for word in fold(terms).split() if word not in ("the", "a", "an", "of", "and", "or")]
    return [word[:-1] if len(word) > 3 and word.endswith("s") else word for word in words]  # "drones" finds "drone"


def _where(unit_type: str | None, locator: str | None) -> str:
    """"page 3", "slide 2", "line 40", "sheet 1" from a chunk's locator ("page_index=3"); "" when unknown."""
    parts = dict(part.split("=", 1) for part in (locator or "").split(";") if "=" in part)
    for key, words in (("page_index", "page"), ("slide_index", "slide"), ("line_index", "around line"),
                       ("sheet_index", "sheet"), ("paragraph_index", "paragraph")):
        if key in parts:
            return f"{words} {parts[key]}"
    return ""


def find_passages(chunks: list[dict], terms: str, limit: int = 3, width: int = 160) -> tuple[tuple[str, str], ...]:
    """The passages of one file that mention `terms`, best first: the exact phrase, then every word, then some of
    them (a word's plural or singular counts). Each is (where, the text around the first match)."""
    import re as _re

    from syami.domain.phrases import contains_phrase, fold

    stems = _stems(terms)
    if not stems:
        return ()
    patterns = [_re.compile(r"\b" + _re.escape(stem), _re.I) for stem in stems]
    scored = []
    for chunk in chunks:
        text = chunk.get("text") or ""
        found = [p for p in patterns if p.search(fold(text))]
        if not found:
            continue
        exact = bool(fold(terms)) and contains_phrase(text, terms)
        scored.append((not exact, -len(found), chunk.get("chunk_index", 0), chunk, found))
    scored.sort(key=lambda item: item[:3])
    excerpts = []
    for _, _, _, chunk, found in scored[:limit]:
        text = " ".join((chunk.get("text") or "").split())
        hit = min((m.start() for p in found if (m := _re.search(p.pattern, text, _re.I))), default=0)
        start, end = max(0, hit - width // 2), min(len(text), hit + width)
        excerpt = ("…" if start else "") + text[start:end].strip() + ("…" if end < len(text) else "")
        excerpts.append((_where(chunk.get("unit_type"), chunk.get("locator")), excerpt))
    return tuple(excerpts)


Outcome = (SearchOutcome | DetailsOutcome | PassageOutcome | EvidenceOutcome | FolderTreeOutcome | StatusOutcome | FoldersOutcome | FolderAdded | FolderRemoved
           | ExclusionsOutcome | Message | Quit | ModelsOutcome | ImportPreview | RemovePreview | ModelImported
           | ModelVerified | ModelRemoved | InstallPreview | ModelsInstalled | WorkspacesOutcome | WorkspaceInfo | RemoveWorkspacePreview | LLMOutcome
           | LLMTestOutcome | LLMEnablePreview | TaskPreviewOutcome | TaskReportOutcome | HistoryOutcome
           | OpenOutcome | DuplicatesOutcome | CleanupOutcome | TaskQuestionOutcome | MemoryOutcome
           | PreferenceOutcome | PersonalityOutcome)

WRITE_COMMANDS = frozenset({"folders", "exclude", "models", "workspaces"})


class SessionCoordinator:
    def __init__(self, db_path=None, *, embedder: Any = None, store: Any = _REGISTRY, planner_factory=None,
                 lane: BackgroundLane | None = None, background: bool = True, events: ActivityBus | None = None,
                 interval_seconds: float = 1800.0, llm: Any = None, tasks: Any = None, launcher: Any = None,
                 vision: Any = _REGISTRY, owner_retry_seconds: float = 30.0):
        """`background=False` (one-shot commands, tests) starts no lane and loads models on first use.
        `lane`, `embedder`, `tasks` (TaskService) and `launcher` may be injected (tests); by default they are
        built lazily."""
        self.db_path = db_path
        self.events = events or ActivityBus()
        self._store_option = store
        self._planner_factory = planner_factory
        self._embedder = embedder
        self._background = background
        self._interval = interval_seconds
        self._lane = lane
        self._lock = threading.RLock()
        self._result_sets: list[ResultSet] = []
        self._next_handle = 1
        self._pending: ResultSet | None = None  # a result set waiting for clarification answers
        self._folders_seen: Any = None  # for the "/" list
        self._task_question: Any = None  # an incomplete task waiting for its missing part (clarify.TaskQuestion)
        self._session_style: dict[str, str] = {}  # one-time style instructions: this session only, never saved
        self._personality: Any = None  # this session's custom personality (personality.Profile), never saved by itself
        self._personality_off = False  # "go back to your normal personality": no custom personality this session
        self._session_id = uuid.uuid4().hex[:12]  # M5: habits count distinct sessions (D-113)
        self._off_topic = 0  # M6: off-topic turns in a row, this session only (reset by any file request)
        self._turn_had_pending = False
        self._shown: dict[str, int] = {}  # handle -> where its page begins, once turned
        self._embedding_state = ModelState.NOT_LOADED
        self._notices: list[Message] = []
        self._started = False
        self._workspace: Any = None  # the workspace this session's user has open (active_workspace)
        self._confirm: tuple[str, Any] | None = None  # an action waiting for the user's yes or no
        self._paused_confirm: tuple[str, Any] | None = None  # a task preview paused by a side query
        self._paused_question: Any = None  # a task question paused by a side query
        self._turn_log: list[str] = []  # compact recent turn summaries (no file contents)
        self._meant: Any = None
        self._with_programs = False  # "... including program folders": described files may lie inside programs
        self._left_in: tuple[tuple[str, str], ...] = ()
        self._only: tuple[tuple[int, ...], str] | None = None  # the files this message is about, and nothing else (`only`)
        self._last_item: tuple[str, int] | None = None  # the one result last looked at ("it", "this file"; D-129)
        # the one file a change just moved or renamed, by its new path (the index learns it a little later), and the
        # latest handle then: "move 1 to X", then "rename it"
        self._last_moved: tuple[str, str] | None = None
        self._last_folder: tuple[str, str] | None = None  # (folder, its listing's handle) last shown by contents (D-136)
        self._models: Any = None  # ModelManager, built on first use
        self._llm: Any = llm  # LLMRuntime, built on first use; nothing loads until a request needs it
        self._tasks: Any = tasks  # TaskService (M4), built on first use
        self._launcher: Any = launcher  # opens files and File Explorer (D-077), built on first use
        self._vision_option: Any = vision  # M7 image encoder: injected (tests), or the installed CLIP model
        self._vision: Any = None
        self._helper: Any = None  # the background lane's models (embedding/background.py)
        self.progress: Any = None  # a callable(done, total, name) the interface sets for long operations
        # One indexing owner per data folder (G1.1, owner_lock): an interactive session that cannot take the
        # index lock at start is an observer, and retries every `owner_retry_seconds`.
        self._owner_retry = owner_retry_seconds
        self._ownership: Any = None  # owner_lock.IndexOwnership, set by start() in a background session
        self._stopping = threading.Event()
        self._owner_watch: threading.Thread | None = None
        self._llm_warmed_started = False
        self._installing = threading.Lock()  # one model install at a time: two would write the same files
        self.recovery_report: Any = None  # application.recovery.RecoveryReport of the last owner start (G1.4)

    # --- lifecycle ----------------------------------------------------------------------------

    def start(self) -> None:
        """Prepare the database and start background work. Returns at once."""
        if self._started:
            return
        self._started = True
        self.events.publish(Activity.STARTING)
        owner = False
        owner_since = time.time()  # scan sessions started before this are not this process's (G1.4)
        if self._background:
            # The index lock comes first, before any migration (G1.1). One-shot commands never take it: they
            # read, and init_db takes the lock only for the moment of a needed migration.
            from syami.infrastructure.runtime.owner_lock import ownership_for
            from syami.infrastructure.runtime.paths import default_sqlite_path

            self._ownership = ownership_for(self.db_path if self.db_path is not None else default_sqlite_path())
            owner = self._ownership.try_acquire(self)
        init_db(self.db_path)
        from syami.infrastructure.database.db import sqlite_runtime

        version, affected = sqlite_runtime()
        logger.info("SQLite %s%s.", version, " (in the range affected by the WAL-reset bug fixed in 3.51.3)"
                    if affected else "")
        self._clean_interrupted_imports()
        if self._background:  # an interactive session: resolve interrupted file tasks before any request (§11.3)
            self.recover_tasks()
        if owner:  # then what a killed owner left behind, before the lane's first claim (G1.4)
            self.recover_index(owner_since)
        ws.adopt_unowned_folders(self.db_path)
        active = self.active_workspace()
        if active is None or not active.roots:
            self.notice(Message("no_folders"))
        if self._embedder is None:
            self._embedder = _default_embedder()  # cheap: the model itself loads on first use
        if self._background:
            threading.Thread(target=self._warm_up, name="SyamiModelWarmUp", daemon=True).start()
            if self._lane is None:
                self._lane = BackgroundLane(self._make_cycle, interval_seconds=self._interval,
                                            after_cycle=self._after_cycle, events=self.events)
            if owner:
                self._lane.start(run_now=True)
            else:
                logger.info("Another Syami process owns the index; this session observes (retrying every %.0f s).",
                            self._owner_retry)
                self.notice(Message("indexing_elsewhere"))
            self._owner_watch = threading.Thread(target=self._watch_ownership, name="SyamiIndexOwner", daemon=True)
            self._owner_watch.start()
        else:
            self._embedding_state = ModelState.NOT_LOADED
        self.events.publish(Activity.IDLE)

    def closing_state(self) -> str:
        """What closing this window would interrupt: "indexing" (this session is preparing files now), "elsewhere"
        (files are waiting, and another window prepares them) or "none" (nothing waits, or nothing is running:
        paused, or stopped for free space)."""
        if self._lane is None:
            return "none"
        if self.observing:
            return "elsewhere" if self.pending_work() != 0 else "none"
        snapshot = self._lane.snapshot()
        if snapshot.paused or not self._lane.busy:
            return "none"
        if self.pending_work() != 0:
            return "indexing"
        from syami.application import images
        from syami.application.index_registry import index_in_state

        if index_in_state(self.db_path, "building") is not None:
            return "indexing"
        encoder = self._vision  # not loaded: no picture is being prepared
        return "indexing" if encoder and images.pending(self.db_path, encoder.model_id, limit=1) else "none"

    def finish_indexing(self, wait: float) -> bool:
        """With no window open (interface/background.py): own the index within `wait` seconds, index until nothing is
        left to do now, and stop. False when another Syami process has the index and so does the work."""
        from syami.infrastructure.runtime.owner_lock import ownership_for
        from syami.infrastructure.runtime.paths import default_sqlite_path

        ownership = ownership_for(self.db_path if self.db_path is not None else default_sqlite_path())
        deadline = time.monotonic() + wait
        while not ownership.try_acquire(self):  # the closing window frees it once its last step is done
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.2)
        self._llm_warmed_started = True  # nobody is here to ask the language model anything
        try:
            self.start()
            assert self._lane is not None
            while self._lane.busy or self._lane.snapshot().cycles == 0 and self._lane.snapshot().last_error is None:
                time.sleep(0.5)
        finally:
            self.shutdown(60.0)
            ownership.release(self)  # also when `start` failed
        return True

    def shutdown(self, timeout: float = 10.0) -> bool:
        """Stop background work at its next safe point. True if it stopped within `timeout`."""
        self.events.publish(Activity.STOPPING)
        self._stopping.set()
        stopped = True
        if self._lane is not None:
            stopped = self._lane.stop(timeout)
        if self._ownership is not None and stopped:
            self._ownership.release(self)  # only once the lane has stopped writing
        if self._llm is not None:
            self._llm.shutdown()  # the server would end with Syami anyway (its Job Object); stop it cleanly
        if self._tasks is not None:
            self._tasks.release()
        return stopped

    # --- file tasks (M4) -------------------------------------------------------------------------------

    @property
    def tasks(self):
        """The task service (§7). Creating it changes nothing on disk."""
        if self._tasks is None:
            from syami.application.tasks.service import TaskService
            from syami.infrastructure.runtime.paths import default_sqlite_path

            self._tasks = TaskService(self.db_path or default_sqlite_path())
        return self._tasks

    def recover_tasks(self) -> None:
        """Start-up recovery (§11.3): interrupted operations are resolved from the disk, never resumed. The
        outcome is a notice; anything needing a choice names the task to finish or undo."""
        try:
            report = self.tasks.recover()
        except Exception as error:  # recovery must never stop Syami from starting; it is retried next start
            logger.warning("File-task recovery failed (%s).", type(error).__name__)
            self.notice(Message("recovery_failed", error=True))
            return
        self._say_recovered(report)

    def _say_recovered(self, report: Any) -> None:
        if report is None or not report.operations:
            return
        tasks = sorted({o.task_id for o in report.operations})
        attention = sorted({o.task_id for o in report.needs_user})
        self.notice(Message("recovery_report", {"tasks": ", ".join(str(t) for t in tasks),
                                                 "count": len(report.operations),
                                                 "attention": ", ".join(str(t) for t in attention),
                                                 "lines": [f"task {o.task_id}: {o.detail}" for o in report.operations]},
                             error=bool(attention)))

    def recover_index(self, owner_since: float) -> None:
        """The indexing owner's start-up recovery (G1.4, application/recovery.py): claims, scan sessions and index
        folders a killed owner left behind. Runs before the lane's first claim; never stops Syami from starting."""
        from syami.application.recovery import recover_index_state

        try:
            self.recovery_report = recover_index_state(self.db_path, owner_since=owner_since,
                                                       repair_fulltext=self._store_option is _REGISTRY)
        except Exception as error:  # the lease and the reconciler remain the fallback
            logger.warning("Index recovery failed (%s).", type(error).__name__)

    def show_place(self, path: str) -> Message | None:
        """`path` selected in File Explorer, or why that did not work."""
        try:
            self._launch().show_in_explorer(path)
        except OSError as error:
            return Message("task_help", {"message": f"File Explorer could not show it ({error.strerror or error})."}, error=True)
        return None

    def _launch(self):
        if self._launcher is None:
            from syami.infrastructure.filesystem.launch import WindowsLauncher

            self._launcher = WindowsLauncher()
        return self._launcher

    @property
    def llm(self):
        """The language model runtime (D-072). Creating it loads nothing."""
        if self._llm is None:
            from syami.application.llm.runtime import LLMRuntime

            self._llm = LLMRuntime(indexing=lambda: self.indexing)
        return self._llm

    def notices(self) -> list[Message]:
        """Genuine notices produced in the background since the last call (a missing model)."""
        with self._lock:
            notices, self._notices = self._notices, []
        return notices

    @property
    def embedding_state(self) -> ModelState:
        return self._embedding_state

    @property
    def lane(self) -> BackgroundLane | None:
        return self._lane

    def pending_confirmation(self) -> str | None:
        """What a yes would do ("import", "remove_model"), or None."""
        with self._lock:
            return self._confirm[0] if self._confirm else None

    @property
    def embedding_source(self) -> str | None:
        return getattr(self._embedder, "source", None)

    def pending_questions(self) -> int:
        with self._lock:
            if self._pending is None or self._pending.response.clarification is None:
                return 0
            return len(self._pending.response.clarification.questions)

    # --- turns ----------------------------------------------------------------------------------

    def route(self, text: str, among: bool = False) -> Request | None:
        """`among`: the words come with files they are about."""
        from syami.application.commands import spoken
        from syami.application.programs import without_including

        text, self._with_programs = without_including(spoken(text))
        text = self.plain(text, among)
        with self._lock:
            question = self._task_question
        routed = route(text, pending_questions=max(self.pending_questions(), int(question is not None)),
                       pending_confirmation=self.pending_confirmation() is not None)
        if question is not None:
            from syami.application.tasks.clarify import accepts

            if accepts(question, text):  # the answer to the task question just asked
                return Request(RequestKind.ANSWER, Source.FAST_PATH, text.strip())
            if routed is not None and routed.kind in (
                    RequestKind.COMMAND, RequestKind.REFERENCE_ACTION, RequestKind.TASK,
                    RequestKind.CANCEL, RequestKind.APPROVE, RequestKind.REJECT):
                return routed  # deterministic commands/tasks must not be consumed as informal answers
            if self._llm_usable() and _maybe_answer(text):  # an informal answer: the model reads it (or says "other")
                return Request(RequestKind.ANSWER, Source.LLM, text.strip())
        return routed

    def suggest(self, text: str, chat: bool = True) -> dict[str, Any] | None:
        """What the "/" list shows for this line (commands.py). Quick, and changes nothing: it is asked with every letter."""
        from syami.application import commands
        from syami.application.exclusion.policy import ExclusionPolicy

        if not text.startswith("/"):
            return {"rest": rest} if (rest := commands.rest_of(text)) else None
        if self._folders_seen is None:
            self._folders_seen = commands.Folders()
        places = self._places() if " " in text else None
        return commands.suggest(text, self._folders_seen.of(places, lambda: ExclusionPolicy(self.db_path)) if places is not None else (), chat)

    def is_cancellable(self, request: Request) -> bool:
        """True for long operations that stop cleanly on request (an import or a verification):
        the interface shows progress and turns Ctrl+C into `cancel_current()`."""
        if request.kind is RequestKind.APPROVE:
            return self.pending_confirmation() in ("import", "install")
        return (request.kind is RequestKind.COMMAND and request.command == "models"
                and bool(request.args) and request.args[0].lower() == "verify")

    def cancel_current(self) -> None:
        if self._models is not None:
            self._models.cancel()

    def is_write(self, request: Request) -> bool:
        """True for requests that change Syami's own data: the interface runs them to completion even
        if the user presses Ctrl+C (they are short and must not stop half-way)."""
        if request.kind is RequestKind.APPROVE:
            return True
        if request.kind is not RequestKind.COMMAND:
            return False
        return request.command in WRITE_COMMANDS and bool(request.args) and request.args[0].lower() in (
            "add", "remove", "rm", "delete", "on", "off", "rule", "verify")

    def handle(self, request: Request) -> Outcome:
        """Execute one request. Interactive work comes first: the background lane yields meanwhile."""
        context = self._lane.interactive() if self._lane is not None else nullcontext()
        with context:
            request = self._about_a_named_file(request) or request
            self.events.publish(self._activity(request))
            with self._lock:  # M6: whether this turn began with something waiting (no tease then)
                self._turn_had_pending = self._confirm is not None or self._task_question is not None
            try:
                outcome = self._interpret_and_dispatch(request)
            except Exception:
                self.events.publish(Activity.ERROR)
                raise
            if isinstance(outcome, Message) and outcome.error:
                self.events.publish(Activity.ERROR)
            elif isinstance(outcome, Message) and outcome.code == "out_of_scope":
                self.events.publish(Activity.OFF_TOPIC)
            else:
                self.events.publish(Activity.SUCCESS)
            if request.kind in _FILE_REQUESTS and not (isinstance(outcome, Message) and outcome.code == "out_of_scope"):
                with self._lock:
                    self._off_topic = 0  # back to files: the off-topic run is over (M6)
            self._record_turn(request.text, outcome)
            self.events.publish(Activity.IDLE)
            return outcome

    _BY_NAME = re.compile(r"^(?:show\s+(?:me\s+)?)?(?:the\s+)?(?P<details>details?|info(?:rmation)?)\s+(?:of|for|about|on)\s+(?P<a>.+?)[\s?.!]*$"
                          r"|^(?:show|reveal|open|locate)\s+(?P<explorer>.+?)\s+in\s+(?:the\s+)?(?:file\s+)?explorer[\s?.!]*$"
                          r"|^(?:please\s+)?(?:open|launch)\s+(?:up\s+)?(?P<open>.+?)[\s?!]*$", re.I)

    def _about_a_named_file(self, request: Request) -> Request | None:
        """"open resume.md", "details of my resume": the one file of that name in the workspace, as if it had been picked from a
        list. None when no file, or more than one, is called that: then the words are searched for."""
        if request.kind is not RequestKind.SEARCH or request.everywhere or self._only is not None \
                or (match := self._BY_NAME.match(request.text.strip())) is None:
            return None
        name = (match.group("a") or match.group("explorer") or match.group("open")).strip("\"'“”‘’ ")
        names = {name.casefold(), re.sub(r"^(?:my|the)\s+(?:file\s+)?", "", name, flags=re.I).casefold()}
        scope = self._scope(False)
        if scope is None:
            return None
        ids = [c.document_id for c in self._candidates(scope, None)
               if names & {os.path.basename(c.path).casefold(), os.path.splitext(os.path.basename(c.path))[0].casefold()}]
        made = self.fixed_set(name, ids) if len(ids) == 1 else None
        if not isinstance(made, ResultSet):
            return None
        action = "details" if match.group("details") else "explorer" if match.group("explorer") else "open"
        return Request(RequestKind.REFERENCE_ACTION, Source.FAST_PATH, request.text, args=(action, f"{made.handle}.1"))

    def _record_turn(self, text: str, outcome: Outcome) -> None:
        summary = type(outcome).__name__
        if isinstance(outcome, SearchOutcome):
            summary = f"{outcome.result_set.handle}({len(outcome.result_set.items)})"
        elif isinstance(outcome, TaskPreviewOutcome):
            summary = f"preview({outcome.pending.spec.task_type.value})"
        elif isinstance(outcome, TaskQuestionOutcome):
            summary = f"ask({outcome.question.slot.name})"
        elif isinstance(outcome, TaskReportOutcome):
            summary = f"done({outcome.report.state.value})"
        elif isinstance(outcome, Message):
            summary = f"msg:{outcome.code}"
        entry = f"{' '.join(text.split())[:60]} -> {summary}"
        with self._lock:
            self._turn_log.append(entry)
            del self._turn_log[:-6]

    def _activity(self, request: Request) -> Activity:
        """What this turn genuinely does, for the activity events."""
        if request.kind is RequestKind.SEARCH and request.free_form and self._llm_usable():
            return Activity.INTERPRETING
        if request.kind is RequestKind.ANSWER and self._task_question is not None:
            return Activity.WORKING
        if request.kind in (RequestKind.SEARCH, RequestKind.ANSWER) or request.command == "broader":
            return Activity.SEARCHING
        if request.kind is RequestKind.APPROVE and self.pending_confirmation() in ("import", "remove_model", "task"):
            return Activity.FILE_OPERATION  # a file task, or copying a model into Syami's store / deleting its copy
        return Activity.WORKING

    # --- the interpreter (M2 item 10; §2, §4) ---------------------------------------------------------

    def _llm_usable(self) -> bool:
        """Installed and turned on (it may still need loading). Never loads anything itself."""
        try:
            return self.llm.usable()
        except Exception:
            return False

    def interpreter_will_run(self, request: Request) -> bool:
        """A free-form line, or a file operation the parser cannot read and whose one missing part cannot be asked
        deterministically (M5 D-101; organising and renaming M3 D-109): the model may name its parts, which are
        checked and re-read by the parser."""
        from syami.application.interpreter.interpreter import consults_model

        places = self._places() if request.kind is RequestKind.TASK else None  # only a task is parsed with them
        return consults_model(request, places) and self._llm_usable()

    def _context(self):
        from syami.application.interpreter.interpreter import SessionContext
        from syami.application.preferences import describe_style

        latest = self.latest()
        active = self.active_workspace()
        with self._lock:
            earlier = tuple((s.handle, s.search_text, len(s.items), s.kind == "complete")
                            for s in self._result_sets[-6:-1])
            last_item_ref = self._last_item
            last_folder_ref = self._last_folder
            confirm = self._confirm or self._paused_confirm
            question = self._task_question or self._paused_question
            paused = (self._confirm is None and self._paused_confirm is not None) or (
                self._task_question is None and self._paused_question is not None)
            turns = tuple(self._turn_log[-4:])
        last_item = None
        if last_item_ref is not None:
            rs = next((s for s in self._sets() if s.handle == last_item_ref[0]), None)
            if rs is not None and 1 <= last_item_ref[1] <= len(rs.items):
                doc = rs.items[last_item_ref[1] - 1].document
                name = doc.filename if doc else ""
                last_item = f"{last_item_ref[0]}.{last_item_ref[1]}" + (f" ({name})" if name else "")
        last_folder = None
        if last_folder_ref is not None:
            last_folder = f"{os.path.basename(last_folder_ref[0].rstrip(chr(92) + '/'))} ({last_folder_ref[1]})"
        pending_task = None
        if confirm is not None and confirm[0] == "task":
            spec = confirm[1].spec
            dest = f" to {os.path.basename(spec.destination)}" if spec.destination else ""
            prefix = "paused: " if paused else ""
            pending_task = f"{prefix}{spec.task_type.value}{dest} (awaiting yes/no)"
        elif question is not None:
            prefix = "paused: " if paused else ""
            pending_task = f"{prefix}{question.text[:50]} (asking {question.slot.name})"
        folders = tuple(sorted(_folder_names(self._places().roots).values()))
        return SessionContext(latest.handle if latest else None, latest.search_text if latest else None,
                              len(latest.items) if latest else 0, active.name if active else None,
                              latest_complete=bool(latest and latest.kind == "complete"),
                              style=describe_style(self.style()),
                              recent_sets=earlier, last_item=last_item, last_folder=last_folder,
                              pending_task=pending_task, folders=folders, recent_turns=turns)

    def _interpret_and_dispatch(self, request: Request) -> Outcome:
        """A free-form turn goes through the interpreter when the language model can run; its validated
        request is dispatched like any other. Anything that goes wrong falls back to the deterministic
        path: the user's words are searched (§2 rule 4)."""
        if request.kind not in (RequestKind.COMMAND, RequestKind.APPROVE, RequestKind.REJECT) \
                and (renamed := self._renamed_destination(request.text)) is not None:
            return renamed  # "no wait, name it Selected_Files": the pending plan with that name, a new preview
        if request.kind is RequestKind.SEARCH and not request.everywhere:
            if self._only is not None and self._settled(request.text):  # "only the pdfs from these"
                return self._dispatch(request)
            read = self._workspace_reading(request.text)
            if read is not None:  # the workspace's own folders and the latest results settle it: no model needed
                return read
            if self._only is None and (latest := self._pointed_list(request.text)) is not None:
                with self.only(latest):
                    return self._interpret_and_dispatch(request)
            if self._settled(request.text):
                return self._dispatch(request)
        if not self.interpreter_will_run(request):
            if request.kind is RequestKind.SEARCH and request.source is Source.FAST_PATH:
                honest = self._not_a_search(request)
                if honest is not None:
                    return honest
            return self._dispatch(request)
        from syami.application.interpreter.interpreter import InterpretationError, Interpreter
        from syami.application.llm.runtime import LLMUnavailable

        try:
            from syami.application.preferences import reply_budget

            context = replace(self._context(), budget=reply_budget(self.style(), request.text))
            interpretation = Interpreter(self.llm.chat).interpret(request.text, context)
        except LLMUnavailable as error:
            honest = self._not_a_search(request) if request.kind is RequestKind.SEARCH else None
            searched = honest is None and request.kind is RequestKind.SEARCH
            self.notice(Message("llm_fallback" if searched else "llm_missing", {"reason": error.reason}))
            if honest is not None:
                return honest
            return self._dispatch(request)
        except InterpretationError as error:
            logger.info("Interpreter output not usable (%s); searched the words instead.", error)
            if request.kind is RequestKind.SEARCH and (honest := self._not_a_search(request)) is not None:
                return honest
            return self._dispatch(request)
        except Exception as error:
            logger.warning("Interpreter failed (%s); searched the words instead.", type(error).__name__)
            if request.kind is RequestKind.SEARCH and (honest := self._not_a_search(request)) is not None:
                return honest
            return self._dispatch(request)
        interpreted = interpretation.request
        if request.kind is RequestKind.TASK and interpreted.kind is not RequestKind.TASK:
            return self._dispatch(request)  # a task verb stays a task: the parser explains what it needs
        if request.kind is RequestKind.SEARCH and interpreted.kind is RequestKind.TASK \
                and not has_task_structure(request.text):
            # The structural guard (D-109): a line not shaped like an instruction ("which ones are larger than
            # 10 mb", "the same report but older") stays what the user typed, whatever the model read.
            logger.info("A task reading of a line without task structure was not used; searched instead.")
            return self._dispatch(request)
        if request.kind is RequestKind.SEARCH and interpreted.kind in (RequestKind.CHAT, RequestKind.OUT_OF_SCOPE) \
                and self._search_kept(request):
            # The search guard (D-123): a line read as a search whose topic the user's files are genuinely about stays
            # a search, whatever the model read; only the results are shown.
            logger.info("A chat or off-topic reading of a search line the user's files are about: searched instead.")
            return self._dispatch(request)
        if request.kind is RequestKind.SEARCH and interpreted.kind is RequestKind.SEARCH \
                and not interpretation.shown_search \
                and (honest := self._not_a_search(request)) is not None:
            return honest  # a new search (not a refinement) of an open question about something else: honest, as model off
        if interpreted.kind is RequestKind.COMMAND and interpreted.command == "refine_unclear":
            return Message("refine_unclear", {"previous": interpreted.args[0] if interpreted.args else ""})
        if interpreted.kind is RequestKind.COMMAND and interpreted.command == "undo_unavailable":
            return self._task_from_text("undo")  # an undo *preview*; only an explicit yes runs it
        if interpreted.kind is RequestKind.CHAT and interpretation.reply:
            with self._lock:
                self._confirm = None
            return Message("chat_llm", {"text": interpretation.reply})
        if interpreted.kind is RequestKind.OUT_OF_SCOPE:
            return self._off_topic_reply(interpreted.text, interpretation.reply)
        outcome = self._dispatch(interpreted)
        if interpretation.shown_search and isinstance(outcome, SearchOutcome):
            outcome = replace(outcome, shown_search=interpretation.shown_search)
        return outcome

    def _settled(self, text: str) -> bool:
        """An order or details of given files ("largest file", "show only pdfs"): exact, so no model is asked."""
        from syami.domain.query_plan import QueryMode

        plan = self._searcher(self._scope(False)).details(self._within_words(text))
        return (plan.mode is QueryMode.METADATA_ONLY and not any(c.vague for c in plan.constraints)
                and (plan.sort is not None or self._only is not None))

    def _within_words(self, text: str) -> str:
        from syami.application.session.pointing import without_pointing

        return without_pointing(text) if self._only is not None else text

    def _pointed_list(self, text: str) -> ResultSet | None:
        """The latest list, when a line points at it ("which of these mention bayes"). "Here" alone may mean the workspace."""
        from syami.application.session.pointing import points_here

        latest = self.latest()
        return latest if latest is not None and latest.items and points_here(re.sub(r"\bhere\b", "", text, flags=re.I)) else None

    @contextmanager
    def only(self, result_set: ResultSet, document_ids: Sequence[int] | None = None, label: str = ""):
        """Everything searched or listed meanwhile stays inside these files, however it is asked: nothing widens it."""
        before = self._only
        ids = tuple(document_ids) if document_ids is not None else tuple(r.document_id for r in result_set.items)
        self._only = (ids, label or result_set.derivation or result_set.search_text)
        try:
            yield
        finally:
            self._only = before

    def _not_a_search(self, request: Request) -> Message | None:
        """Without the model (D-135): a line that is not a search is said so plainly instead of searched, unless the
        files are genuinely about it (the D-123 evidence). An action on files Syami cannot do names what it can do."""
        from syami.application.session.router import not_a_search

        reason = not_a_search(request.text)
        if reason is None or self._only is not None and reason != "unsupported":
            return None
        if reason == "unsupported":
            with self._lock:
                self._confirm = self._task_question = None
            return Message("cant_do", {"text": request.text})
        if reason == "unclear_delete" and (rest := self._exact_files(request.text)) is not None:
            return self._task_from_text(f"delete all {rest}")  # "delete files older than a year": which ones is no guess
        if reason == "unclear_delete" and (rest := self._about_a_subject(request.text)) is not None:
            return self._task_from_text(f"delete all {rest}")  # "delete java related files": shown to tick, never taken as "all"
        if self._search_kept(request):
            return None
        return Message("unclear_delete") if reason == "unclear_delete" else self._off_topic_reply(request.text, None)

    def _exact_files(self, text: str) -> str | None:
        """What a deletion names after its verb, when that is details only (type, date, size): nothing in it is a subject."""
        from syami.domain.query_plan import QueryMode

        words = re.match(r"\W*(?:please\s+)?(?:delete|remove|erase|trash|get\s+rid\s+of)\s+(?:(?:the|my|any)\s+)?(?P<rest>.+?)[\s.!]*$", text, re.I)
        if words is None:
            return None
        plan = self._searcher(self._scope(False)).details(words.group("rest"))
        exact = plan.mode is QueryMode.METADATA_ONLY and plan.constraints and plan.sort is None and not any(c.vague for c in plan.constraints)
        return words.group("rest") if exact else None

    @staticmethod
    def _about_a_subject(text: str) -> str | None:
        """The files a deletion describes by a subject, said as one: "java related files", "files about java"."""
        words = re.match(r"\W*(?:please\s+)?(?:delete|remove|erase|trash|get\s+rid\s+of)\s+(?:(?:the|my)\s+)?(?P<rest>(?:\S.*?[\s-]related\s+(?:files|documents|stuff|things)|"
                         r"(?:files|documents|stuff|things)\s+(?:about|related\s+to|regarding)\s+\S.*?))[\s.!]*$", text, re.I)
        return words.group("rest") if words is not None else None

    def _search_kept(self, request: Request) -> bool:
        """The D-123 guard's evidence for a search line the model read as chat or off-topic: never for a line that
        speaks to Syami; otherwise the line is searched (nothing is recorded in the session) and kept when the top
        results' content is genuinely about it (search/topic_evidence.py). Any failure keeps the model's reading."""
        from syami.application.session.router import addresses_syami

        if addresses_syami(request.text):
            return False
        text = request.search_text or request.text
        try:
            searcher = self._searcher(self._scope(request.everywhere))
            response = searcher.search(text)
            evidence = searcher.topic_evidence(text, response)
        except Exception as error:
            logger.warning("The search guard could not check the files (%s); the model's reading stands.",
                           type(error).__name__)
            return False
        logger.debug("Search guard evidence: topic %.3f, line %.3f.", evidence.topic_similarity,
                     evidence.line_similarity)
        return evidence.matches

    def _dispatch(self, request: Request) -> Outcome:
        kind = request.kind
        with self._lock:
            question = self._task_question
        if kind in (RequestKind.APPROVE, RequestKind.REJECT):
            if question is not None:  # a yes is not an answer to a question; a no drops it
                if kind is RequestKind.REJECT:
                    with self._lock:
                        self._task_question = None
                    return Message("cancelled")
                return TaskQuestionOutcome(replace(question, problem="Answer the question first, or say cancel."))
            return self._confirmation(kind is RequestKind.APPROVE)
        side_query = (kind in (RequestKind.SEARCH, RequestKind.REFERENCE_ACTION, RequestKind.CHAT,
                               RequestKind.OUT_OF_SCOPE)
                      or (kind is RequestKind.COMMAND and request.command not in ("resume_task", "quit")))
        with self._lock:
            prev_confirm = self._confirm
            if side_query:
                if self._confirm is not None and self._confirm[0] == "task":
                    self._paused_confirm = self._confirm
                if self._task_question is not None:
                    self._paused_question = self._task_question
            elif kind is RequestKind.TASK:
                self._paused_confirm = self._paused_question = None
            self._confirm = None  # any other request drops an unanswered confirmation: a later yes never approves it
        if kind is RequestKind.ANSWER and question is not None:
            return self._answer_task(request.text)
        with self._lock:
            self._task_question = None  # any other request (a cancel included) drops an unanswered task question
        if kind is RequestKind.SEARCH:
            with self._lock:
                self._pending = None
            text = request.search_text or request.text
            refined_from = request.args[0] if request.args else None
            if request.task is not None:  # "find X and move them to Y": which of the matches is the user's to say
                self.notice(Message("find_then", {"example": request.task}))
            from syami.application.images import visual_query
            from syami.application.session.pointing import without_place

            if not request.everywhere:
                text = without_place(text)
            if self._only is not None and not request.everywhere:
                text = self._within_words(text)
                plan = self._searcher(self._scope(False)).details(text)
                if not (plan.topic.lexical_text or plan.quoted_phrases or plan.identity_probes or plan.constraints or plan.sort):
                    text = "all files"  # "show these": the same files again
            if not request.everywhere and (description := visual_query(text)) and self.vision() is not None:
                return self._visual_search(description)  # "photos of a beach": image content (M7)
            if self._only is not None and text == "all files":
                made = self.fixed_set(self._only[1], self._only[0])
                return made if isinstance(made, Message) else SearchOutcome(made, None, 0, self._roots())
            if not request.everywhere and text.strip().lower() == "all files":
                roots = self._places().roots
                if len(roots) == 1:
                    text = f'files in:"{os.path.basename(roots[0].rstrip(chr(92) + "/"))}"'
                elif len(roots) > 1:
                    return self._list_all_roots(roots, refined_from=refined_from)
            if not request.everywhere:
                text = self._folder_filter(text)  # "Word documents in Archive": a folder of the workspace (D-136)
            if not request.everywhere and self._searcher(self._scope(False)).asks_for_complete_set(spelled_out(text)):
                # "all images in Downloads", "txt files in Notes": a complete set, so "move them" acts on all (D-100, D-136)
                listed = self._list(text, refined_from=refined_from)
                if isinstance(listed, SearchOutcome) and (about := self._subject_instead(text, listed, refined_from)) is not None:
                    return about
                if isinstance(listed, SearchOutcome) and (listed.result_set.items or self._only is not None or listed.result_set.response.clarification
                                                          or re.search(r"\b(?:all|every)\b", text, re.I)):
                    return listed  # an empty list for plain details: the ranked search shows the closest files
                if isinstance(listed, Message) and listed.code != "list_not_complete":
                    return listed  # e.g. the rescan failed: stated, never silently downgraded
            return self._run_search(text, {}, False, refined_from, everywhere=request.everywhere)
        if kind is RequestKind.ANSWER:
            return self._answer(request.answers)
        if kind is RequestKind.CANCEL:
            with self._lock:
                self._pending = None
            return Message("cancelled")
        if kind is RequestKind.REFERENCE_ACTION:
            if request.args[:1] == ("filter",) and self._only is None and (refined := self._refine(request.text)) is not None:
                return refined  # "exclude Archive": the workspace's Archive folder, not archive files (D-136)
            if request.args[:1] != ("narrow",):
                return self._reference(request.args)
            outcome = self._refine(request.text) or self._narrow(*(request.args[1:] + ("", ""))[:2])
            if outcome is None:  # "only the recent ones" names no file: read as typed (the model, or a search)
                return self._interpret_and_dispatch(Request(RequestKind.SEARCH, request.source, request.text,
                                                            search_text=request.text, free_form=True))
            return outcome
        if kind is RequestKind.TASK:
            return self._task_from_text(request.text, request.task, request.args[0] if request.args else None,
                                        prev_confirm=prev_confirm)
        if kind is RequestKind.CHAT:
            return Message("chat", {"text": request.text, "style": self.style()})
        if kind is RequestKind.OUT_OF_SCOPE:  # produced by the interpreter (chunk 7); answered plainly
            return Message("out_of_scope", {"text": request.text, "style": self.style()})
        if kind is RequestKind.COMMAND:
            return self._command(request.command or "", request.args, request.text,
                                 allow_fallback=(request.source is not Source.LLM))
        return Message("not_supported", {"kind": kind.value}, error=True)

    # --- search ---------------------------------------------------------------------------------

    def look_up(self, text: str, workspace_id: int | None) -> tuple[SearchResult, ...]:
        """The files a search finds, beside the conversation: it makes no list there and changes nothing, so it may run while
        something else does. In one workspace, or (None) in all of them."""
        scope = self._scope(workspace_id is None, workspace_id)
        searcher = self._searcher(scope, alone=True)
        response = searcher.search(text)
        if response.state is ResponseState.CLARIFICATION_REQUIRED:
            response = searcher.search(text, broader=True)  # nobody is asked here
        response = confident_first(response)
        return tuple(response.results[:match_count(response) or PAGE_SIZE])

    def open_document(self, document_id: int, explorer: bool = False) -> OpenOutcome:
        """A file found by `look_up`, by the same rules as any other. A risky one is not opened, and nothing is asked."""
        return self._opening("explorer" if explorer else "open", "", self._current_document(document_id), "")

    def plan_files(self, clue: str, filters: Sequence[Mapping[str, Any]], workspace_id: int):
        """The files a plan is about (choosing.py). Beside the conversation, like `look_up`: asked with every pause in typing."""
        from syami.application.exclusion.policy import ExclusionPolicy
        from syami.application.session import choosing

        scope = self._scope(False, workspace_id)
        if scope is None or scope.id != workspace_id:
            return choosing.Chosen(asked=False)
        policy = ExclusionPolicy(self.db_path)
        found = choosing.choose(
            clue, filters, [choosing.Known(c.document_id, c.path, c.size, c.modified_at) for c in self._candidates(scope, None)], [r.path for r in scope.roots],
            lambda ids: self._searcher(scope, alone=True, within=ids), self._folder_filter)
        if found.asked:  # what is left out but not yet out of the index
            found = replace(found, **{part: tuple(f for f in getattr(found, part) if not policy.should_exclude(f.path)) for part in ("sure", "less")})
        return found

    def plan_steps(self, document_ids: Sequence[int], steps: Sequence[Any], ask: bool = False) -> Any:
        """The plan of these actions on these files, as things are now. Nothing is asked and nothing runs: `approve_task` does that,
        or with `ask` (the command line) the next yes. `steps`: domain.tasks.Step, or the one word "delete"."""
        from syami.domain.tasks import ItemRef, Selection, TaskSpec, TaskType, steps_type

        self.tasks.set_workspace_roots(tuple(root.path for w in ws.list_workspaces(self.db_path) for root in w.roots))
        found = self._documents(document_ids)
        selection = Selection(tuple(ItemRef(found[i].path, i) for i in dict.fromkeys(document_ids) if i in found), "handle", None, "complete")
        spec = TaskSpec(TaskType.RECYCLE, selection) if steps == "delete" else TaskSpec(steps_type(tuple(s.action for s in steps)), selection, steps=tuple(steps))
        pending = self.tasks.preview(spec)
        if not ask:
            return pending
        if pending.preview.approvable:
            with self._lock:
                self._confirm = ("task", pending)
        return TaskPreviewOutcome(pending)

    def plan_folders(self) -> list[tuple[str, str]]:
        """(name, full path) of the folders of the open workspace, those nearest to the top first."""
        from syami.application import commands
        from syami.application.exclusion.policy import ExclusionPolicy

        if self._folders_seen is None:
            self._folders_seen = commands.Folders()
        return self._folders_seen.of(self._places(), lambda: ExclusionPolicy(self.db_path))

    def _searcher(self, workspace: Any = None, alone: bool = False, within: Any = None):
        from syami.application.search.execution import SearchCoordinator
        from syami.application.search.planning import QueryPlanner

        planner = self._planner_factory() if self._planner_factory else QueryPlanner()
        if self._embedder is None:
            self._embedder = _default_embedder()
        kwargs: dict[str, Any] = {"embedder": self._embedder, "workspace": workspace}
        if self._only is not None and not alone:  # the files picked for one question
            kwargs["within"] = self._only[0]
        if within is not None:
            kwargs["within"] = within
        if self._store_option is not _REGISTRY:
            kwargs["store"] = self._store_option
        return SearchCoordinator(self.db_path, planner, **kwargs)

    def _scope(self, everywhere: bool, workspace_id: int | None = None) -> Any:
        """The workspace a search runs in: the given one (a re-run keeps its scope), else the active one;
        None for every workspace, which is only ever asked for explicitly (D-094)."""
        if everywhere:
            return None
        listed = ws.list_workspaces(self.db_path)
        if workspace_id is not None:
            for workspace in listed:
                if workspace.id == workspace_id:
                    return workspace
        return self.active_workspace()

    def _clamp_above_folder(self, text: str, response: SearchResponse) -> SearchResponse:
        """When in:"<name>" names a workspace subfolder whose name also appears in an ancestor directory above the
        workspace root (e.g. C:\\Users\\...\\Temp\\...\\temp), SQLite's segment match hits every file; clamp results
        to the workspace subfolder(s) actually named <name>."""
        match = re.search(r'\bin:"([^"]+)"', text, re.I)
        if match is None or not response.results:
            return response
        name = match.group(1)
        places = self._places()
        above = {part.casefold() for root in places.roots for part in re.split(r"[\\/]", root)}
        if name.casefold() not in above:
            return response
        folders = [_key(f) for f in places.folders_named(name)]
        if not folders:
            return response
        kept = tuple(r for r in response.results if r.document is not None
                     and any(ws.inside(_key(r.document.path), f) for f in folders))
        return confident_first(replace(
            response, results=kept,
            state=ResponseState.RESULTS if kept else ResponseState.NO_RESULTS,
        ))

    def _run_search(self, text: str, answers: dict[int, str], broader: bool, refined_from: str | None,
                    *, everywhere: bool = False, workspace_id: int | None = None) -> SearchOutcome:
        scope = self._scope(everywhere, workspace_id)
        response = confident_first(self._searcher(scope).search(text, answers=answers, broader=broader))
        if not everywhere:
            response = self._clamp_above_folder(text, response)
        offer_all = (scope is not None and not response.results and self._only is None
                     and response.state is not ResponseState.CLARIFICATION_REQUIRED
                     and len(ws.list_workspaces(self.db_path)) > 1)
        logger.info("Search: %d matches, %d weaker.", match_count(response), len(response.results) - match_count(response))
        elsewhere: tuple[tuple[str, int], ...] = ()
        external = self._discover_elsewhere(text, answers, broader, scope) if offer_all else None
        if external is not None:
            elsewhere = self._count_by_workspace(external.results)
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", text, response, dict(answers), broader,
                                   scope.id if scope is not None else None, scope.name if scope is not None else None,
                                   everywhere, **self._made_within(text, response))
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
            asking = response.state is ResponseState.CLARIFICATION_REQUIRED and response.clarification is not None
            self._pending = result_set if asking else None
        if self._embedding_state in (ModelState.NOT_LOADED, ModelState.LOADING) and getattr(self._embedder, "loaded", False):
            self._embedding_state = ModelState.READY
        with self._lock:
            if external is not None and elsewhere:
                self._confirm = ("show_external", (text, dict(answers), broader, external))
        incomplete = (self._coverage_gap(scope) if not response.results
                      and response.state is not ResponseState.CLARIFICATION_REQUIRED else None)
        return SearchOutcome(result_set, refined_from, 0, self._roots(), offer_all, elsewhere=elsewhere,
                             incomplete=incomplete)

    def _coverage_gap(self, scope) -> tuple[int, bool] | None:
        """(files still waiting to be read in the search's workspace, folders there still being looked through),
        or None when everything there is prepared and found (S7)."""
        from syami.infrastructure.database.db import get_connection

        try:
            connection = get_connection(self.db_path)
            try:
                predicate = ws.workspace_predicate(connection, scope) if scope is not None else None
                where = f" AND ({predicate.sql})" if predicate is not None else ""
                waiting = connection.execute(
                    "SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL "
                    f"AND processing_status IN ('pending', 'processing'){where}",
                    predicate.params if predicate is not None else ()).fetchone()[0]
            finally:
                connection.close()
            folders = ws.root_folders(self.db_path, scope) if scope is not None else list_folders(self.db_path)
            looking = any(folder.folders_to_list for folder in folders)
        except Exception:  # a status detail must never fail a search
            logger.debug("Coverage for an empty search could not be read.", exc_info=True)
            return None
        return (waiting, looking) if waiting or looking else None

    # --- workspace-aware discovery (D-094; agreed 2026-12-05) ---------------------------------------------

    def _discover_elsewhere(self, text: str, answers: dict[int, str], broader: bool, scope: Any) -> SearchResponse | None:
        """Nothing in the active workspace: look for possible matches in the other indexed workspaces. They are
        counted, not shown, until the user says yes; no workspace changes."""
        try:
            response = self._searcher(None).search(text, answers=answers, broader=broader)
        except Exception as error:  # discovery is a courtesy: it never breaks the search that ran
            logger.info("Searching other workspaces failed (%s).", type(error).__name__)
            return None
        if response.state is not ResponseState.RESULTS or not response.results:
            return None
        active_roots = [root.key for root in (scope.roots if scope is not None else ())]
        outside = tuple(r for r in response.results if r.document is not None
                        and not any(ws.inside(_key(r.document.path), key) for key in active_roots))
        return confident_first(replace(response, results=outside)) if outside else None

    def _workspace_of(self, path: str) -> str | None:
        key = _key(path)
        for workspace in ws.list_workspaces(self.db_path):
            if any(ws.inside(key, root.key) for root in workspace.roots):
                return workspace.name
        return None

    def _count_by_workspace(self, results) -> tuple[tuple[str, int], ...]:
        """How many matches each other workspace has. Weaker files aren't matches: with nothing better, there is
        nothing to offer."""
        counts: dict[str, int] = {}
        for result in results:
            if result.document is not None and result.strength != "weak":
                name = self._workspace_of(result.document.path) or "no workspace"
                counts[name] = counts.get(name, 0) + 1
        return tuple(sorted(counts.items(), key=lambda item: (-item[1], item[0])))

    def _show_external(self, payload) -> Outcome:
        text, answers, broader, response = payload
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", text, response, answers, broader, None,
                                   "other workspaces", True, other_workspaces=True)
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
        return SearchOutcome(result_set, None, 0, self._roots())

    # --- complete selections (§5.1, §8.1) ------------------------------------------------------------------

    def _made_within(self, text: str, response: SearchResponse) -> dict[str, Any]:
        """What a set made from given files only records about them."""
        if self._only is None:
            return {}
        from syami.application.session.titles import list_title

        return {"within": self._only[0], "within_label": self._only[1],
                "derivation": f"{list_title(response.plan, text)} in {self._only[1]}"}

    def _again(self, result_set: ResultSet):
        """Running a set's search once more keeps it inside the files it was made from."""
        return nullcontext() if result_set.within is None else \
            self.only(ResultSet(result_set.handle, result_set.within_label, result_set.response), result_set.within)

    def _list(self, text: str, answers: dict[int, str] | None = None, refined_from: str | None = None, *,
              for_change: bool = False) -> Outcome:
        """`/list <file details>`: every matching file in the active workspace, uncapped, after a rescan of its
        folders so the list matches the disk (§8.2). Only deterministic criteria qualify.

        When the folders can't be looked through now, the list is what the last look found, and says so (`checked`);
        `for_change` (files to act on, chosen by these words alone) refuses instead: nothing may be missed silently."""
        if not text.strip():
            return Message("usage", {"command": "list"}, error=True)
        text = self._folder_filter(text)
        scope = self._scope(False)
        problem = self._rescan_scope(scope) if self._only is None or for_change else None
        if problem is not None and for_change:
            return self._not_rescanned(problem)
        outcome = self._searcher(scope).complete(spelled_out(text), answers)
        if isinstance(outcome, str):
            return Message("list_not_complete", {"text": text, "reason": outcome})
        outcome = self._clamp_above_folder(text, outcome)
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", text, outcome, dict(answers or {}), False,
                                   scope.id if scope is not None else None, scope.name if scope is not None else None,
                                   False, kind="complete", stale=problem is not None, **self._made_within(text, outcome))
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
            asking = outcome.state is ResponseState.CLARIFICATION_REQUIRED and outcome.clarification is not None
            self._pending = result_set if asking else None
        checked = self.last_checked(problem)
        return SearchOutcome(result_set, refined_from, 0, self._roots(),
                             checked=checked if problem is not None or checked.gaps else None)

    def _subject_instead(self, text: str, listed: SearchOutcome, refined_from: str | None) -> SearchOutcome | None:
        """No .java file here, and yet files about Java: the word is a subject too, so that is searched, and said."""
        from syami.application.search.planning.vocabulary import SUBJECT_TOO
        from syami.domain.query_plan import Field

        made = listed.result_set
        plan = made.response.plan
        words = [w for w in re.findall(r"\w+", text.lower()) if w in SUBJECT_TOO]
        if made.items or made.response.clarification is not None or len(words) != 1 or any(c.field is not Field.TYPE for c in plan.constraints):
            return None
        found = self._run_search(words[0], {}, False, refined_from)
        if not isinstance(found, SearchOutcome) or not match_count(found.result_set.response):
            return None
        kinds = " or ".join(e for c in plan.constraints for e in c.value)
        response = replace(found.result_set.response, warnings=(f"There are no {kinds} files here. These have to do with {words[0]}.",
                                                                *found.result_set.response.warnings))
        changed = replace(found.result_set, response=response)
        with self._lock:
            self._result_sets[self._result_sets.index(found.result_set)] = changed
        return replace(found, result_set=changed)

    def last_checked(self, problem: str | None = None) -> Checked:
        """How current the index is for the active workspace, from what the last looks recorded."""
        scope = self._scope(False)
        folders = ws.root_folders(self.db_path, scope) if scope is not None else []
        ends = [folder.last_full_check_at for folder in folders]
        known = [end for end in ends if end is not None]
        return Checked(min(known) if known and len(known) == len(ends) else None,
                       len(known) < len(ends) or any(folder.folders_to_list for folder in folders),
                       any(folder.last_scan_outcome == "unreadable" for folder in folders), problem)

    def count_listed(self, text: str) -> int:
        """How many files `text` lists now, by the index alone; 0 when it is not a list by file details."""
        searcher, text = self._searcher(self._scope(False)), self._folder_filter(text)
        text = spelled_out(text)
        found = searcher.complete(text, None) if searcher.asks_for_complete_set(text) else None
        return len(found.results) if isinstance(found, SearchResponse) and found.clarification is None else 0

    _PLACE_WORD = re.compile(r"\"[^\"]+\"|'[^']+'|[\w.&+-]+")
    _LEADS = ("in", "inside", "from", "under", "within")

    def _folder_filter(self, text: str, bare: bool = False) -> str:
        """"pdf files in Inbox" -> "pdf files in:"Inbox"" when a folder of that name exists in the workspace (D-131;
        any position and in searches too, D-136). The planner alone reads a bare "in Inbox" as topic words (only "in
        the Inbox folder" is a folder to it). With `bare` (a refinement: "exclude Archive") no "in" is needed. A year
        stays a date ("from 2024", D-011) unless "folder" follows it; a name that is also part of the workspace's own
        path would match every file, so it is left as words. One folder per line."""
        if re.search(r"\b(?:in|folder):", text, re.I):
            return text
        places = self._places()
        names = _folder_names(places.roots)
        if not names:
            return text
        above = {part.casefold() for root in places.roots for part in re.split(r"[\\/]", root)}
        words = list(self._PLACE_WORD.finditer(text))
        for i in range(len(words)):
            lead = next((j for j in (i - 1, i - 2) if j >= 0 and words[j].group(0).lower() in self._LEADS
                         and all(w.group(0).lower() in ("the", "my") for w in words[j + 1:i])), None)
            if lead is None and not bare:
                continue
            for k in (3, 2, 1):
                group = words[i:i + k]
                if len(group) < k:
                    continue
                name = text[group[0].start():group[-1].end()].strip("\"'")
                folder_said = i + k < len(words) and words[i + k].group(0).lower() == "folder"
                if (re.fullmatch(r"(?:19|20)\d\d", name) and not folder_said) or name.casefold() not in names:
                    continue
                begin = words[lead].start() if lead is not None else group[0].start()
                finish = words[i + k].end() if folder_said else group[-1].end()
                return f"{text[:begin]}in:\"{names[name.casefold()]}\"{text[finish:]}"
        return text

    @staticmethod
    def _not_rescanned(problem: str) -> Message:
        if problem == "elsewhere":
            return Message("list_rescan_elsewhere", error=True)
        return Message("list_rescan_failed", {"reason": problem}, error=True)

    def _rescan_scope(self, scope: Any) -> str | None:
        """Rescan the scanned folders (scan scopes) that cover the workspace, as the background lane does, so a
        complete list matches the disk (§8.2); scanning a workspace root directly would create a second,
        overlapping scope. What prevented it is returned (a stale index is stated, not hidden)."""
        if scope is None:
            return None
        if self.observing:  # never scan as an observer (G1.1): ask the owner, and say so
            self._request_rescan()
            return "elsewhere"
        from syami.application.indexing import index_directory

        covering = [folder for folder in list_folders(self.db_path)
                    if any(ws.inside(root.key, folder.key) or ws.inside(folder.key, root.key) for root in scope.roots)]
        with self._exclusive():
            for folder in covering:
                try:
                    index_directory(folder.key, self.db_path, self._active_store_if_loaded())
                except Exception as error:
                    logger.warning("Rescan before a complete list failed (%s).", type(error).__name__)
                    return type(error).__name__
        return None

    # --- visual search (M7, D-104) ---------------------------------------------------------------------------

    def vision(self) -> Any:
        """The image encoder, if the vision model is installed (never downloaded); None otherwise."""
        if self._vision is None:
            if self._vision_option is not _REGISTRY:
                self._vision = self._vision_option
            else:
                from syami.infrastructure.vision.encoder import ClipEncoder, installed

                self._vision = ClipEncoder() if installed() else None
        return self._vision

    def _encode_images(self, proceed) -> int:
        from syami.application.images import encode_pending

        from syami.infrastructure.runtime.disk_space import SMALL_WRITE_PEAK_BYTES, guard_for_database

        encoder = self.vision()
        if encoder is None:
            return 0
        if not guard_for_database(self.db_path).check("images", SMALL_WRITE_PEAK_BYTES).ok:
            return 0  # paused for free space (Group 0); /status says why
        try:
            helper = self._helper
            real = helper is not None and self._vision_option is _REGISTRY
            return encode_pending(self.db_path, helper.images(encoder) if real else encoder, proceed)
        except Exception as error:  # visual search is an addition: it never breaks indexing
            logger.warning("Encoding images failed (%s); retried next cycle.", type(error).__name__)
            return 0

    def _visual_set(self, label: str, matches, scope: Any) -> ResultSet:
        """A ranked set of visual matches (never "every matching image")."""
        from syami.application.search.planning import QueryPlanner
        from syami.domain.search import SearchResult

        current = self._documents([match.document_id for match in matches])
        results = [SearchResult(m.document_id, current[m.document_id], final_score=m.score, strength=None if m.clear else "weak",
                                strength_why=() if m.clear else ("probably not what you mean",))
                   for m in matches if m.document_id in current]
        response = SearchResponse(QueryPlanner().plan(label), ResponseState.RESULTS if results else ResponseState.NO_RESULTS,
                                  tuple(results), sort_basis="relevance")
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", label, response, {}, False,
                                   scope.id if scope is not None else None, scope.name if scope is not None else None,
                                   False, kind="ranked", derivation=label,
                                   **({"within": self._only[0], "within_label": self._only[1]} if self._only is not None else {}))
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
        return result_set

    def _visual_search(self, description: str) -> Outcome:
        from syami.application.images import counts, search_text

        encoder = self.vision()
        if encoder is None:
            return Message("vision_missing")
        scope = self._scope(False)
        self._encode_images(lambda: True)  # images added since the last cycle (bounded by what is pending)
        within = ws.workspace_document_ids(self.db_path, scope) if scope is not None else None
        if self._only is not None:
            within = set(self._only[0]) if within is None else within & set(self._only[0])
        matches = search_text(self.db_path, encoder, description, within)
        result_set = self._visual_set(f"pictures of {description}", matches, scope)
        outcome = SearchOutcome(result_set, None, 0, self._roots())
        total, done = counts(self.db_path, encoder.model_id, within)
        if done < total:
            self.notice(Message("vision_partial", {"done": done, "total": total}))
        return outcome

    def _similar(self, phrase: str) -> Outcome:
        from syami.application.images import IMAGE_EXTENSIONS, search_similar

        encoder = self.vision()
        if encoder is None:
            return Message("vision_missing")
        single = self._single(phrase)
        if isinstance(single, Message):
            return single
        target, number, result = single
        extension = (result.document.extension or "").lower() if result.document else ""
        if extension not in IMAGE_EXTENSIONS:
            return Message("vision_not_image", {"reference": f"{target.handle}.{number}"})
        self._encode_images(lambda: True)
        scope = self._scope(False)
        within = ws.workspace_document_ids(self.db_path, scope) if scope is not None else None
        matches = search_similar(self.db_path, encoder.model_id, result.document_id, within)
        if matches is None:
            return Message("vision_not_encoded", {"reference": f"{target.handle}.{number}"})
        name = result.document.filename if result.document else f"{target.handle}.{number}"
        return SearchOutcome(self._visual_set(f"images similar to {name}", matches, scope), target.handle, 0, self._roots())

    # --- organising: duplicates and cleanup (M6, D-079) -----------------------------------------------------

    def _organise_scope(self, text: str) -> tuple[Any, str | None, str] | Message:
        """(workspace, folder or None, label) for "find duplicates in Downloads" / "clean up D:\\Stuff". The
        folder must be inside the active workspace: only indexed files are candidates."""
        from syami.application.tasks.syntax import _TAIL, TaskParseError, _place, resolve_known

        scope = self._scope(False)
        if scope is None:
            return Message("no_folders")
        tail = re.sub(r"^\s*(?:(?:please\s+|can you\s+|could you\s+)*(?:find|show|list)\s+(?:me\s+|all\s+|my\s+|the\s+)*"
                      r"duplicates?(?:\s+files)?|(?:please\s+)?(?:delete|remove|clear|clean\s+up|get\s+rid\s+of)\s+(?:all\s+|my\s+|the\s+)*"
                      r"(?:duplicates?(?:\s+files)?|extra\s+copies)|duplicate\s+files|(?:please\s+|can\s+you\s+|could\s+you\s+)*(?:clean|tidy)\s*(?:up|out)?|declutter)\b",
                      "", _TAIL.sub("", text), flags=re.I).strip()
        tail = re.sub(r"^(?:in|from|inside|under|of)\s+", "", tail, flags=re.I).strip().rstrip(".?!")
        if not tail or re.fullmatch(r"(?:my\s+)?(?:files|everything|all|workspace|this\s+(?:workspace|mess|place)|(?:the|my)\s+mess|here)(?:\s+for\s+me)?", tail, re.I):
            return scope, None, scope.name
        placed = _place(tail, self._places())
        if isinstance(placed, TaskParseError) and placed.candidates:
            return Message("task_help", {"message": placed.message})
        folder = placed if isinstance(placed, str) else resolve_known(tail)
        if folder is None:
            return Message("task_help", {"message": f"I couldn't find the folder \"{tail}\". Use a full path or a known "
                                                    "folder (Downloads, Documents, ...)."})
        if not any(ws.inside(_key(folder), root.key) or ws.inside(root.key, _key(folder)) for root in scope.roots):
            return Message("task_help", {"message": f"{folder} is not in the workspace {scope.name}, so its files are "
                                                    "not indexed. Add it with /folders add first."})
        return scope, folder, folder

    def _candidates(self, scope: Any, folder: str | None):
        from syami.application.tasks.duplicates import Candidate
        from syami.infrastructure.database.db import get_connection

        connection = get_connection(self.db_path)
        try:
            predicate = ws.workspace_predicate(connection, scope)
            rows = connection.execute("SELECT id, path, display_path, size, modified_at FROM documents "
                                      f"WHERE deleted_at IS NULL AND ({predicate.sql})", predicate.params).fetchall()
        finally:
            connection.close()
        out = []
        for row in rows:
            path = row["display_path"] or row["path"]
            if folder and not ws.inside(_key(path), _key(folder)):
                continue
            out.append(Candidate(row["id"], path, row["size"] or 0, row["modified_at"] or 0.0))
        return out

    def _outside_programs(self, items: list, path_of, folder: str | None) -> tuple[list, tuple[tuple[str, str], ...]]:
        """(`items` that lie in no program's folder, the paths of the others, each with its program's folder). What files are described by never reaches into a
        program: taking files out can break it. A program's folder the user names is meant, and so is "including …"."""
        from syami.application.programs import Programs

        if self._with_programs:
            return items, ()
        programs = Programs(self._places().roots)
        kept, left = [], []
        for item in items:
            top = programs.folder_of(path_of(item))
            if top is None or folder is not None and ws.inside(_key(folder), _key(top)):
                kept.append(item)
            else:
                left.append((path_of(item), top))
        return kept, tuple(left)

    def _documents(self, document_ids: Sequence[int]) -> dict[int, Any]:
        """These files' records as they are in the index now (dates and reading state included), without the ones gone."""
        from syami.application.search.execution import document_metadata
        from syami.infrastructure.database.db import get_connection

        ids, found = list(dict.fromkeys(document_ids)), {}
        connection = get_connection(self.db_path)
        try:
            for start in range(0, len(ids), 500):
                part = ids[start:start + 500]
                found.update({row["id"]: document_metadata(row) for row in connection.execute(
                    f"SELECT * FROM documents WHERE deleted_at IS NULL AND id IN ({','.join('?' * len(part))})", part)})
        finally:
            connection.close()
        return found

    def _complete_set(self, label: str, candidates, scope: Any) -> ResultSet:
        """A complete handle over files a finder chose (duplicates, cleanup lists): acted on like /list."""
        from syami.application.search.planning import QueryPlanner
        from syami.domain.search import DocumentMetadata, SearchResult

        current = self._documents([c.document_id for c in candidates])
        results = tuple(SearchResult(c.document_id, current.get(c.document_id) or
                                     DocumentMetadata(c.document_id, c.path, os.path.basename(c.path),
                                                                     os.path.splitext(c.path)[1].lower() or None,
                                                                     c.size, 0.0, c.modified_at))
                        for c in candidates)
        response = SearchResponse(QueryPlanner().plan(label), ResponseState.RESULTS if results else ResponseState.NO_RESULTS,
                                  results, sort_basis="relevance")
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", label, response, {}, False, scope.id, scope.name, False,
                                   kind="complete", derivation=label)
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
        return result_set

    def _find_duplicates(self, scope: Any, folder: str | None):
        """(the files looked at, the duplicates among them). Reading them can take minutes, and another window may
        save an exclusion meanwhile: from then on no file it leaves out is opened, and none is in what is returned."""
        from syami.application.tasks.duplicates import find_duplicates
        from syami.infrastructure.database.db import get_connection

        policy = exclusions.ExclusionPolicy(self.db_path, workspace_id=scope.id)  # before the list is read
        listed_under = policy.generation
        candidates, left = self._outside_programs(self._candidates(scope, folder), lambda c: c.path, folder)
        self._left_in = left
        connection = get_connection(self.db_path)
        try:
            def current() -> bool:
                """False if the rules changed since `policy` was read, which is then read again."""
                nonlocal policy
                if exclusions.exclusion_generation(connection) == policy.generation:
                    return True
                policy = exclusions.ExclusionPolicy(self.db_path, workspace_id=scope.id)
                return False

            def wanted(candidate) -> bool:
                current()
                return policy.generation == listed_under or policy.left_out(candidate.path) is None

            report = find_duplicates(candidates, wanted=wanted)
            current()
            while policy.generation != listed_under:
                candidates = [c for c in candidates if policy.left_out(c.path) is None]
                report.keep_only(candidates)
                if current():  # no other rule was saved while these were judged
                    break
        finally:
            connection.close()
        return candidates, report

    def _duplicates(self, text: str) -> Outcome:
        where = self._organise_scope(text)
        if isinstance(where, Message):
            return where
        scope, folder, label = where
        if (problem := self._rescan_scope(scope)) is not None:
            return self._not_rescanned(problem)
        candidates, report = self._find_duplicates(scope, folder)
        left_out = len(self._left_in)
        result_set = self._complete_set(f"duplicates in {label}: the extra copies", report.copies, scope) if report.groups else None
        return DuplicatesOutcome(report, result_set, label, left_out, f"{text} {INCLUDING}" if left_out else "", self._left_in)

    def _cleanup(self, text: str) -> Outcome:
        import time

        from syami.application.tasks.duplicates import LARGE_BYTES, OLD_DAYS, large_files, old_files

        where = self._organise_scope(text)
        if isinstance(where, Message):
            return where
        scope, folder, label = where
        if (problem := self._rescan_scope(scope)) is not None:
            return self._not_rescanned(problem)
        candidates, report = self._find_duplicates(scope, folder)
        sections = []
        for title, chosen in ((f"files of {LARGE_BYTES // (1024 * 1024)} MB or more", large_files(candidates)),
                              (f"files not modified for {OLD_DAYS // 365} years", old_files(candidates, time.time())),
                              ("extra copies of duplicate files", report.copies)):
            result_set = self._complete_set(f"{title} in {label}", chosen, scope) if chosen else None
            sections.append(CleanupSection(title, result_set, sum(c.size for c in chosen), len(chosen)))
        return CleanupOutcome(tuple(sections), label, report)

    # --- derived handles (§5.1): filter, exclude ----------------------------------------------------------

    def _derive(self, parent: ResultSet, keep: list[int], derivation: str) -> Outcome:
        """A new handle from a subset of `parent` (1-based positions to keep). Never edits `parent`."""
        results = tuple(parent.items[n - 1] for n in keep)
        response = confident_first(replace(
            parent.response, results=results, clarification=None, broader_search_available=None,
            state=ResponseState.RESULTS if results else ResponseState.NO_RESULTS))
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", parent.search_text, response, dict(parent.answers),
                                   parent.broader, parent.workspace_id, parent.workspace, parent.everywhere,
                                   kind=parent.kind, stale=parent.stale, parent=parent.handle, derivation=derivation,
                                   other_workspaces=parent.other_workspaces,
                                   **({"within": self._only[0], "within_label": self._only[1]} if self._only is not None else {}))
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
        return SearchOutcome(result_set, parent.handle, 0, self._roots())

    def _filter(self, reference: str, what: str, leave_out: bool = False) -> Outcome:
        from syami.application.search.planning.vocabulary import type_family

        extensions = type_family(what)
        if extensions is None:
            return Message("filter_unknown_type", {"what": what}, error=True)
        target = self._result_set_for(reference)
        if isinstance(target, Message):
            return target
        keep = [n for n, r in enumerate(target.items, 1)
                if r.document is not None and ((r.document.extension or "").lower() in extensions) != leave_out]
        if self._only is not None and not leave_out:
            from syami.application.session.titles import kind_words

            return self._derive(target, keep, f"{kind_words(extensions)} in {self._only[1]}")
        return self._derive(target, keep, f"{target.handle} {'without' if leave_out else '·'} {what.lower()}")

    def _narrow(self, how: str, words: str) -> Outcome | None:
        """The latest results narrowed to one folder ("only the ones in notes") or to names with a word ("just the
        java ones"), as a new handle (D-135). Never a new search: the files come only from the latest results."""
        target = self._result_set_for("")
        if isinstance(target, Message):
            return target
        word = words.strip().casefold()
        if how == "folder":
            folders = {_key(f) for f in self._places().folders_named(_unquote_name(words))}
            if not folders:
                return Message("task_help", {"message": f'There\'s no folder called "{words}" in your workspace.'})
            keep = [n for n, r in enumerate(target.items, 1)
                    if r.document is not None and any(ws.inside(_key(r.document.path), f) for f in folders)]
            return self._derive(target, keep, f"{target.handle} in {words}")
        from syami.application.search.planning.vocabulary import type_family

        extensions = type_family(words)
        if extensions and any(r.document is not None and (r.document.extension or "").lower() in extensions
                              for r in target.items):
            return self._filter("", words)  # "only the pdf ones"; "the java ones" in a list of PDFs means names
        # shortcut: names only (not content); a file about Java whose name doesn't say so is left out of the subset
        keep = [n for n, r in enumerate(target.items, 1)
                if r.document is not None and word in os.path.basename(r.document.path).casefold()]
        return self._derive(target, keep, f"{target.handle} · names with \"{words}\"") if keep else None

    _CONTAINS = re.compile(r"^what(?:'s|\s+is|\s+are)?\s+(?:in|inside)\s+(?:the\s+|my\s+)?(?P<name>.+?)[\s?.!]*$", re.I)
    _FILLER = frozenset("the a an ones one files file items those these them it that this of from in inside under within "
                        "anything everything stuff what whats is are s please me show all any folder there here".split())

    def _workspace_reading(self, text: str) -> Outcome | None:
        """A line the workspace itself settles (D-136), before any model: "what's in PH120_Physics" names one of its
        folders (its contents), or the line refines the latest results. None: read as typed."""
        match = self._CONTAINS.match(text.strip())
        if match is not None and _unquote_name(match.group("name")).casefold() in _folder_names(self._places().roots):
            return self._contents(match.group("name"))
        return self._refine(text)

    def _refine(self, text: str, target_handle: str | None = None) -> Outcome | None:
        """A follow-up refining the latest (or named) results (D-136): "just those from Finance", "narrow to 2025",
        "exclude Archive", "what about Word documents?", "drop the folder filter"."""
        from syami.application.session.router import refinement
        from syami.domain.query_plan import Field

        sets = self._sets()
        found = refinement(text) if sets else None
        if found is None:
            return None
        how, rest = found
        latest = sets[-1]
        if target_handle is not None:
            latest = next((s for s in sets if s.handle.upper() == target_handle.upper()), latest)
        elif handle_match := re.search(r"\b(r\d+)\b", rest, re.I):
            picked = next((s for s in sets if s.handle.upper() == handle_match.group(1).upper()), None)
            if picked is not None:
                latest = picked
                rest = (rest[:handle_match.start()] + " " + rest[handle_match.end():]).strip()
                rest = re.sub(r"^(?:in|from|of)\s+", "", rest, flags=re.I).strip()
        searcher = self._searcher(self._scope(False))
        if how == "widen":  # "everywhere, not just Reports": the same details without the folder
            folder = re.search(r'\bin:"([^"]*)"', latest.search_text, re.I)
            said = (set(re.findall(r"[\w']+", rest.lower())) - self._FILLER
                    - {"just", "only", "not", "filter", "search", "remove", "drop", "clear", "lose", "folders", "folder"})
            if folder is None or said - set(re.findall(r"[\w']+", folder.group(1).lower())):
                return None
            wider = re.sub(r'\s*\bin:"[^"]*"', "", latest.search_text).strip()
            return self._dispatch(Request(RequestKind.SEARCH, Source.FAST_PATH, wider, search_text=wider))
        details = self._folder_filter(rest, bare=True)
        if not re.search(r"\b(?:modified|edited|changed|updated|saved|created|made)\b", details, re.I):
            details = re.sub(r"\b(?:in\s+|from\s+)?((?:19|20)\d\d)\b", r"created in \1", details, count=1)
        plan = searcher.details(details)
        leftover = set(re.findall(r"[\w']+", plan.topic.lexical_text.lower())) - self._FILLER
        if leftover or not plan.constraints or any(c.vague for c in plan.constraints) or plan.quoted_phrases:
            return None
        if how == "keep" and not refers_back(rest) and any(c.field is Field.TYPE for c in plan.constraints):
            return None  # "only pdfs" alone may be a new request ("Only MD files", D-135): read as typed
        if how == "switch":
            fields = {c.field for c in plan.constraints}
            earlier = searcher.details(latest.search_text)
            kept = [c.evidence.span for c in earlier.constraints if c.field not in fields]
            carried = " ".join(earlier.normalised[span.start:span.end] for span in kept)
            topic = earlier.topic.lexical_text.strip()
            new = " ".join(part for part in (details, carried, topic) if part)
            return self._dispatch(Request(RequestKind.SEARCH, Source.FAST_PATH, new, search_text=new))
        if how == "keep" and latest.kind != "complete":  # a ranked set is not every match: search with the detail added
            new = f"{latest.search_text} {details}".strip()
            return self._dispatch(Request(RequestKind.SEARCH, Source.FAST_PATH, new, search_text=new))
        meets = searcher.meeting(plan, latest.items)
        keep = [n for n, r in enumerate(latest.items, 1)
                if r.document is not None and (r.document.id in meets) == (how == "keep")]
        outcome = self._derive(latest, keep, f"{latest.handle} {'·' if how == 'keep' else 'without'} {rest.strip()}")
        if how == "keep" and isinstance(outcome, SearchOutcome):  # its text carries the details to a later switch
            base_text = latest.search_text
            if re.search(r'\bin:"[^"]*"', details, re.I):
                base_text = re.sub(r'\s*\bin:"[^"]*"', "", base_text).strip()
            if re.search(r"\b(?:created|modified)\s+in\s+(?:19|20)\d\d\b", details, re.I):
                base_text = re.sub(r"\s*\b(?:created|modified)\s+in\s+(?:19|20)\d\d\b", "", base_text, flags=re.I).strip()
            narrowed = replace(outcome.result_set, search_text=f"{base_text} {details}".strip())
            with self._lock:
                self._result_sets = [narrowed if s.handle == narrowed.handle else s for s in self._result_sets]
            outcome = replace(outcome, result_set=narrowed)
        return outcome

    def _exclude_items(self, phrase_text: str) -> Outcome:
        from syami.application.session.references import ReferenceProblem, parse_selection, resolve

        phrase = parse_selection(phrase_text)
        if phrase is None or phrase.all_items:
            return Message("reference_unclear", {"text": phrase_text}, error=True)
        resolved = resolve(phrase, self._sets(), self._next_handle - 1)
        if isinstance(resolved, ReferenceProblem):
            return Message("reference_problem", {"message": resolved.message}, error=True)
        target, numbers = resolved
        keep = [n for n in range(1, len(target.items) + 1) if n not in numbers]
        return self._derive(target, keep, f"{target.handle} without {_numbers_text(numbers)}")

    def _result_set_for(self, reference: str) -> "ResultSet | Message":
        sets = self._sets()
        if not sets:
            return Message("no_results_yet", error=True)
        text = reference.strip().lower()
        if not text or text in ("latest", "last", "these", "those", "them", "the results", "the last results",
                                "the last search", "the latest results", "this", "that"):
            return sets[-1]
        handle = re.fullmatch(r"r(\d+)", text.replace("the ", "").strip())
        if handle is None:
            if re.search(r"\b(?:previous|earlier|prior)\b", text):
                if len(sets) == 1:
                    return sets[-1]
                return Message("reference_problem", {"message": f"Which results do you mean: {sets[-1].handle} or "
                                                                f"{sets[-2].handle}? Name it, e.g. R{sets[-1].handle[1:]}."},
                               error=True)
            return Message("reference_unclear", {"text": reference}, error=True)
        found = next((s for s in sets if s.handle.lower() == f"r{handle.group(1)}"), None)
        if found is None:
            stale = 1 <= int(handle.group(1)) < self._next_handle
            return Message("reference_problem", {"message": f"R{handle.group(1)} is no longer kept (the last 20 result "
                                                            "sets are)." if stale else f"There is no R{handle.group(1)}."},
                           error=True)
        return found

    def _sets(self) -> list[ResultSet]:
        with self._lock:
            return [s for s in self._result_sets]

    # --- references to result items (§5.1–§5.5; D-064, D-077, D-083) ------------------------------------------

    def _resolve_items(self, phrase_text: str) -> tuple[ResultSet, tuple[int, ...]] | Message:
        from syami.application.session.references import ReferenceProblem, parse_selection, resolve

        phrase = parse_selection(phrase_text)
        if phrase is None:
            return Message("reference_unclear", {"text": phrase_text}, error=True)
        resolved = resolve(phrase, self._sets(), self._next_handle - 1)
        if isinstance(resolved, ReferenceProblem):
            return Message("reference_problem", {"message": resolved.message, "code": resolved.code}, error=True)
        target, numbers = resolved
        return self._still_included(target, numbers)  # type: ignore[arg-type]

    def _left_out_of(self, target: ResultSet, numbers) -> list[int]:
        """The numbers of these results that an exclusion added since the search leaves out of the workspace searched
        (or of every workspace, for a search of all of them)."""
        policy = exclusions.ExclusionPolicy(self.db_path, workspace_id=target.workspace_id)
        return [n for n in numbers if (document := target.items[n - 1].document) is not None
                and policy.left_out(document.path) is not None]

    def _still_included(self, target: ResultSet, numbers: tuple[int, ...]) -> tuple[ResultSet, tuple[int, ...]] | Message:
        """An earlier result set still lists files left out since: Syami no longer shows or acts on them."""
        gone = self._left_out_of(target, numbers)
        if gone:
            return Message("results_left_out", {"items": _numbers_text(tuple(gone)), "handle": target.handle}, error=True)
        return target, numbers

    def _passage(self, phrase_text: str, terms: str) -> Outcome:
        """Where one result mentions `terms`: its own stored passages, read in place (no search, no model)."""
        from syami.infrastructure.database.db import get_connection

        single = self._single(phrase_text)
        if isinstance(single, Message):
            return single
        target, number, result = single
        self._last_item, self._last_folder, self._last_moved = (target.handle, number), None, None
        connection = get_connection(self.db_path)
        try:
            row = connection.execute("SELECT indexed_chunk_version FROM documents WHERE id = ? AND deleted_at IS NULL",
                                     (result.document_id,)).fetchone()
        finally:
            connection.close()
        version = row["indexed_chunk_version"] if row is not None else None
        store = self._active_store() if version is not None else None
        if store is None or version is None:
            return PassageOutcome(target.handle, number, result, terms, (), readable=False)
        chunks = store.chunk_rows(result.document_id, int(version))
        return PassageOutcome(target.handle, number, result, terms, find_passages(chunks, terms))

    def _evidence(self, shown: int = 5) -> Outcome:
        """The latest results' evidence (D-131): for the first `shown` of the page on screen, the stored passages that contain the
        search's words, with page or line where known; else its closest passage in meaning, labelled as such; else
        that only its name or details matched. Read from the index in place: no search, no model."""
        from syami.infrastructure.database.db import get_connection

        latest = self.latest()
        if latest is None:
            return Message("no_results_yet", error=True)
        plan = latest.response.plan
        words = " ".join(part for part in (plan.topic.lexical_text, *(q.text for q in plan.quoted_phrases)) if part)
        with self._lock:
            start = self._shown.get(latest.handle, 0)
        if latest.kind == "complete":
            from syami.application.search.labels import describe_value

            filters = tuple(f"{label.field} {describe_value(label.field, label.value)}"
                            for label in latest.response.interpretation)
            items = tuple(EvidenceItem(n, r, "filter") for n, r in enumerate(latest.items[start:start + shown], start + 1))
            return EvidenceOutcome(latest.handle, latest.search_text, words, items, len(latest.items), filters)
        store = self._active_store()
        connection = get_connection(self.db_path)
        items = []
        # The results backed by evidence, when there are any; otherwise the first few, said to be weaker.
        backed = [(n, r) for n, r in enumerate(latest.items, 1) if r.strength != "weak"]
        numbered = backed[start:] or backed or list(enumerate(latest.items, 1))[:WEAK_SHOWN]
        gone = set(self._left_out_of(latest, [n for n, _ in numbered[:shown]]))
        numbered = [(n, r) for n, r in numbered[:shown] if n not in gone]
        try:
            for number, result in numbered:
                row = connection.execute("SELECT indexed_chunk_version FROM documents WHERE id = ? AND deleted_at IS NULL",
                                         (result.document_id,)).fetchone()
                version = row["indexed_chunk_version"] if row is not None else None
                chunks = store.chunk_rows(result.document_id, int(version)) if store is not None and version is not None else []
                if not chunks:
                    items.append(EvidenceItem(number, result, "unreadable" if version is None else "name"))
                    continue
                found = find_passages(chunks, words, limit=2) if words else ()
                if found:
                    items.append(EvidenceItem(number, result, "words", found))
                    continue
                semantic = next((p for p in result.passages if p.text), None)
                if semantic is not None:
                    chunk = next((c for c in chunks if int(c.get("chunk_index") or 0) == semantic.chunk_index), None)
                    text = " ".join(semantic.text.split())
                    excerpt = text[:200] + ("…" if len(text) > 200 else "")
                    where = _where(chunk.get("unit_type"), chunk.get("locator")) if chunk else ""
                    items.append(EvidenceItem(number, result, "meaning", ((where, excerpt),)))
                else:
                    items.append(EvidenceItem(number, result, "name"))
        finally:
            connection.close()
        return EvidenceOutcome(latest.handle, latest.search_text, words, tuple(items), len(latest.items))

    def _list_all_roots(self, roots: Sequence[str], *, direct_only: bool = False,
                        refined_from: str | None = None) -> Outcome:
        """Complete list of files across multiple workspace roots, merged into one SearchOutcome."""
        merged: list[SearchResult] = []
        seen_ids: set[int] = set()
        first_outcome: SearchOutcome | None = None
        root_keys = {_key(r) for r in roots}
        for root in roots:
            listed = self._list(f'files in:"{os.path.basename(root.rstrip(chr(92) + "/"))}"', refined_from=refined_from)
            if not isinstance(listed, SearchOutcome):
                return listed
            if first_outcome is None:
                first_outcome = listed
            for item in listed.result_set.items:
                if direct_only and (item.document is None or _key(os.path.dirname(item.document.path)) not in root_keys):
                    continue
                doc_id = item.document.id if item.document is not None else item.document_id
                if doc_id not in seen_ids:
                    seen_ids.add(doc_id)
                    merged.append(item)
        assert first_outcome is not None
        rs = first_outcome.result_set
        new_rs = replace(rs, search_text="all files", response=replace(rs.response, results=tuple(merged)))
        with self._lock:
            self._result_sets = [new_rs if s.handle == new_rs.handle else s for s in self._result_sets]
        return replace(first_outcome, result_set=new_rs)

    def _contents(self, name: str, raw_text: str = "") -> Outcome:
        """A folder's contents now (D-135): its subfolders, read from disk, and its files as a complete list (after the
        rescan /list does), numbered so later turns can refer to them ("the 4 one", "move 1-3 to Archive"). `name` is
        empty for the workspace, the workspace's own name, or a folder in it."""
        places = self._places()
        if not places.roots:
            return Message("no_folders")
        wanted = _unquote_name(name).casefold()
        active = self.active_workspace()
        is_workspace = not wanted or (active is not None and wanted == active.name.casefold())
        if is_workspace:
            bases = list(places.roots)
        else:
            bases = [r for r in places.roots if os.path.basename(r.rstrip("\\/")).casefold() == wanted] \
                or places.folders_named(_unquote_name(name))
        if not bases:
            if raw_text and re.match(r"^what(?:'s|\s+is|\s+are)?\s+(?:in|inside)\b", raw_text.strip(), re.I) \
                    and not re.search(r"\bfolder\b", raw_text, re.I):
                return self._interpret_and_dispatch(
                    Request(RequestKind.SEARCH, Source.FAST_PATH, raw_text, search_text=raw_text, free_form=True)
                )
            return Message("task_help", {"message": f"There's no folder called \"{name}\" in your workspace. \"list "
                                                    "folders\" shows the ones there are."})
        if len(bases) > 1:
            if is_workspace:
                folders = tuple(sorted((os.path.basename(b.rstrip("\\/")) or b for b in bases), key=str.casefold))
                listed = self._list_all_roots(bases, direct_only=True)
                if not isinstance(listed, SearchOutcome):
                    return listed
                return replace(listed, folder=active.name if active is not None else "Workspace", folders=folders)
            return Message("task_help", {"message": f"Which one? {'; '.join(bases[:4])}. Give its full path."})
        folder = bases[0]
        policy = self._active_policy()
        if policy.left_out(folder, True) is not None:  # on disk, but none of its files are in the index to list
            return Message("folder_left_out", {"folder": folder})
        try:
            folders = tuple(sorted((e.name for e in os.scandir(folder) if e.is_dir(follow_symlinks=False)
                                    and not e.name.startswith(".")), key=str.casefold))
        except OSError as error:
            return Message("task_help", {"message": f"Couldn't read {folder} ({error.strerror or error})."})
        listed = self._list(f'files in:"{os.path.basename(folder.rstrip(chr(92) + "/"))}"')
        if not isinstance(listed, SearchOutcome):
            return listed
        result_set = listed.result_set
        # in: matches the name anywhere in a path; only the files directly in this folder are its contents
        direct = tuple(r for r in result_set.items if r.document is not None
                       and _key(os.path.dirname(r.document.path)) == _key(folder))
        result_set = replace(result_set, response=replace(result_set.response, results=direct))
        with self._lock:
            self._result_sets = [result_set if s.handle == result_set.handle else s for s in self._result_sets]
            self._last_folder = (folder, result_set.handle)  # "rename that folder", "move it to ..." next
        return replace(listed, result_set=result_set, folder=folder, folders=folders,
                       folders_left_out=frozenset(f for f in folders if policy.left_out(os.path.join(folder, f), True)))

    def _active_policy(self) -> Any:
        """What the active workspace leaves out: for the views that read folders from disk."""
        active = self.active_workspace()
        return exclusions.ExclusionPolicy(self.db_path, workspace_id=active.id if active is not None else None)

    def _folder_tree(self, name: str, depth: int = 4, limit: int = 300) -> Outcome:
        """`/folders tree [name]`, "list folders", "show me the temp folder": the folders that exist now, read from
        disk under the active workspace (D-131). A name is looked up inside the workspace (Places, as tasks do)."""
        places = self._places()
        if not places.roots:
            return Message("no_folders")
        if name:
            bases = places.folders_named(_unquote_name(name))
            if not bases:
                return Message("task_help", {"message": f"There's no folder called \"{name}\" in your workspace. "
                                                        "\"list folders\" shows the ones there are."})
        else:
            bases = list(places.roots)
        policy = self._active_policy()
        entries: list[FolderEntry] = []
        links = 0
        truncated = False
        for base in bases:
            frontier = [(base, 0)]
            while frontier:
                folder, level = frontier.pop()
                try:
                    with os.scandir(folder) as listing:
                        children = sorted(listing, key=lambda e: e.name.casefold())
                except OSError:
                    continue
                subfolders = []
                files = files_left_out = 0
                left_out = policy.left_out(folder, True) is not None
                for entry in children:
                    try:
                        if entry.is_junction() or entry.is_symlink():
                            links += 1
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            subfolders.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            files += 1
                            files_left_out += not left_out and policy.left_out(entry.path) is not None
                    except OSError:
                        continue
                if len(entries) >= limit:
                    truncated = True
                    break
                entries.append(FolderEntry(folder, level, files, len(subfolders), left_out, files_left_out))
                if left_out and level:
                    continue  # shown, since it is on disk, but not looked into
                if level + 1 <= depth:
                    frontier.extend((path, level + 1) for path in reversed(subfolders))
                elif subfolders:
                    truncated = True
        return FolderTreeOutcome(tuple(entries), name, truncated, links)

    def _places(self) -> Any:
        """The active workspace's folders, for "here", "my workspace" and folder names in tasks (D-129)."""
        from syami.application.tasks.syntax import Places

        active = self.active_workspace()  # its roots only: no file counts (D-131)
        return Places(tuple(root.path for root in active.roots) if active is not None else (), shown=self.latest() is not None)

    def places(self) -> Any:
        return self._places()

    def plain(self, text: str, among: bool = False) -> str:
        """`text` with "this workspace" and the like written out (tasks/everyday.py)."""
        from syami.application.tasks.everyday import plain

        return self._written_with_a_dot(plain(text, self._places(), among))

    def _written_with_a_dot(self, text: str) -> str:
        """"All log files" as "all .log files", when files here end in .log and the word is no type Syami knows already: any
        ending can be said in plain words, and it is that type, not a subject."""
        from syami.application.search.planning.vocabulary import type_family
        from syami.infrastructure.database.db import get_connection

        said = [m for m in re.finditer(r"(?<![\w.:\"'-])(?P<ending>[a-z][a-z0-9]{1,9})(?=\s+files?\b)", text, re.I) if type_family(m["ending"]) is None]
        scope = self._scope(False) if said else None
        if scope is None:
            return text
        connection = get_connection(self.db_path)
        try:
            predicate = ws.workspace_predicate(connection, scope)
            for match in reversed(said):
                if connection.execute("SELECT 1 FROM documents WHERE deleted_at IS NULL AND extension = ? "
                                      f"AND ({predicate.sql}) LIMIT 1", ("." + match["ending"].lower(), *predicate.params)).fetchone():
                    text = f"{text[:match.start()]}.{text[match.start():]}"
        finally:
            connection.close()
        return text

    _PRONOUN = re.compile(r"^(?P<verb>(?:please\s+)?(?:move|copy|rename|delete|remove|recycle|trash))\s+"
                          r"(?P<it>it|this\s+file|that\s+file|this\s+one|that\s+one|"
                          # "the file" alone is the last item; "the file trip_plan.xlsx" names one (D-136)
                          r"the\s+file(?=\s+(?:to|as|into|in|inside|from|out|back)\b|[\s.!?]*$)|"
                          r"(?P<folder>(?:this|that|the\s+same)\s+folder|"
                          r"the\s+folder(?=\s+(?:to|as|into|in|inside|from|out|back)\b|[\s.!?]*$)))\b", re.I)

    def _with_last_item(self, text: str) -> str | None:
        """"move it to …", "copy this file into …": the one file last looked at (details, open, a follow-up
        question) or the only result of the latest search, written as its reference so the preview names it
        (D-129). None when there is no such file: Syami asks which one instead of guessing."""
        from syami.application.tasks.syntax import task_body

        body = task_body(text)  # "call this folder X" is "rename this folder to X" (D-136)
        shown = self._last_folder
        if shown is not None:
            dest_ref = re.search(
                r"\s+(?P<prep>to|into|in|inside)\s+(?:that\s+folder|the\s+new\s+folder|"
                r"the\s+folder\s+(?:i|we)\s+(?:just\s+)?(?:created|made)|it)\s*$",
                body, re.I,
            )
            if dest_ref is not None:
                body = f'{body[:dest_ref.start()]} {dest_ref.group("prep")} "{shown[0]}"'
        match = self._PRONOUN.match(body)
        if match is None:
            return body
        text = body
        latest = self.latest()
        it = match.group("it").lower() == "it"
        if shown is not None and (match.group("folder") or (it and latest is not None and latest.handle == shown[1])):
            # the folder whose contents were just listed (D-136): written as its path, which the preview checks
            return f'{match.group("verb")} "{shown[0]}"' + text.strip()[match.end():]
        if match.group("folder"):
            return None
        moved = self._last_moved
        if moved is not None and moved[1] == (latest.handle if latest is not None else "") and os.path.lexists(moved[0]):
            return self.about_path(body, moved[0])
        last = self._last_item
        if last is None and latest is not None and len(latest.items) == 1:
            last = (latest.handle, 1)
        if last is None or not any(rs.handle == last[0] for rs in self._sets()):
            return None
        return f"{match.group('verb')} {last[0]}.{last[1]}" + text.strip()[match.end():]

    def _current_document(self, document_id: int) -> dict | None:
        """The document's current row (SQLite is authoritative, D-016): its path now, and whether it is still
        indexed. None if it is gone from the index."""
        from syami.infrastructure.database.db import get_connection

        connection = get_connection(self.db_path)
        try:
            row = connection.execute("SELECT id, path, display_path, file_id, deleted_at FROM documents WHERE id = ?",
                                     (document_id,)).fetchone()
        finally:
            connection.close()
        if row is None or row["deleted_at"] is not None:
            return None
        return {"path": row["display_path"] or row["path"], "file_id": row["file_id"]}

    def _identity(self, path: str, file_id: str | None) -> str:
        """"same" (the file at `path` has the indexed volume serial and file index), "changed" (gone, or another
        file), or "unknown" (it exists, but the index recorded no identity to compare with: never a match)."""
        from syami.infrastructure.filesystem.scanner import file_identity

        try:
            info = os.stat(path)
        except OSError:
            return "changed"
        if file_id is None:
            return "unknown"
        return "same" if file_identity(info) == file_id else "changed"

    def _same_document(self, path: str, file_id: str | None) -> bool:
        return self._identity(path, file_id) == "same"

    def _single(self, phrase_text: str) -> tuple[ResultSet, int, SearchResult] | Message:
        resolved = self._resolve_items(phrase_text)
        if isinstance(resolved, Message):
            return resolved
        target, numbers = resolved
        if len(numbers) != 1:
            return Message("reference_one", {"count": len(numbers)}, error=True)
        return target, numbers[0], target.items[numbers[0] - 1]

    def _reference(self, args: tuple[str, ...]) -> Outcome:
        action, phrase = (args + ("", ""))[:2]
        if action == "exclude":
            return self._exclude_items(phrase)
        if action == "filter":
            return self._filter(args[2] if len(args) > 2 else "", phrase, leave_out=args[3:] == ("out",))
        if action == "similar":
            return self._similar(phrase)
        if action == "passage":
            return self._passage(phrase, args[2] if len(args) > 2 else "")
        if action == "evidence":
            return self._evidence()
        single = self._single(phrase)
        if isinstance(single, Message):
            return single
        target, number, result = single
        self._last_item, self._last_folder, self._last_moved = (target.handle, number), None, None  # "it", "this file" next (D-129)
        reference = f"{target.handle}.{number}"
        current = self._current_document(result.document_id)
        indexed_path = result.document.path if result.document is not None else None
        if action == "details":
            path = current["path"] if current else indexed_path
            if (now := self._documents([result.document_id]).get(result.document_id)) is not None:
                result = replace(result, document=now)  # read, renamed or changed since the list was made
            return DetailsOutcome(target.handle, number, result, bool(path) and os.path.exists(path or ""))
        outcome = self._opening(action, reference, current, indexed_path or "")
        if outcome.confirm and current is not None:
            with self._lock:
                self._confirm = ("open_risky", (reference, outcome.path, current["file_id"]))
        return outcome

    def _opening(self, action: str, reference: str, current: dict | None, indexed_path: str) -> OpenOutcome:
        """Open one file or show it in its folder. `confirm`: it is of a risky kind, and not opened yet."""
        identity = self._identity(current["path"], current["file_id"]) if current else "changed"
        if current is None or identity == "changed":
            return OpenOutcome(action, reference, current["path"] if current else indexed_path, "blocked",
                               reason="it is no longer at that path (moved or deleted since it was found)")
        path = current["path"]
        if identity == "unknown" and action == "open":  # D-099: no recorded identity, no launch
            return OpenOutcome("open", reference, path, "blocked",
                               reason="Syami has no record of this file's identity, so it can't confirm it is the "
                                      "file that was found")
        if action == "explorer":  # read-only: allowed for a file whose identity was never recorded
            try:
                self._launch().show_in_explorer(path)
            except OSError as error:
                return OpenOutcome(action, reference, path, reason=f"File Explorer could not show it ({error.strerror or error})")
            return OpenOutcome(action, reference, path, done=True)
        from syami.application.open_policy import classify

        decision = classify(path)
        if decision.category == "blocked":
            return OpenOutcome("open", reference, path, "blocked", reason=decision.reason, extension=decision.extension)
        if decision.category == "risky":
            return OpenOutcome("open", reference, path, "risky", reason=decision.reason, confirm=True,
                               extension=decision.extension)
        return self._open_now(reference, path, "normal", decision.extension)

    def _open_now(self, reference: str, path: str, category: str, extension: str = "") -> OpenOutcome:
        try:
            self._launch().open(path)
        except OSError as error:
            return OpenOutcome("open", reference, path, category, reason=f"Windows could not open it ({error.strerror or error})",
                               extension=extension)
        return OpenOutcome("open", reference, path, category, done=True, extension=extension)

    # --- file tasks: request → task → selection → preview (§7.1) --------------------------------------------

    _SWAP = re.compile(r"(?P<verb>move|copy)\s+(?:it|them|these|those|this|that)\s*", re.I)  # "copy them instead"

    def corrects_preview(self, text: str) -> bool:
        """"actually copy them instead": the plan on screen as the other operation."""
        from syami.application.tasks.syntax import task_body

        return self._SWAP.fullmatch(task_body(text)) is not None

    def _task_from_text(self, text: str, word: str | None = None, canonical: str | None = None,
                        prev_confirm: Any = None) -> Outcome:
        """The user's words through the deterministic parser; if they cannot be read and the interpreter gave a
        checked canonical form (M5, D-101), that form, shown as what Syami read. Approval is unchanged."""
        from syami.application.tasks.syntax import ParsedTask, TaskParseError, parse_task

        if word in ("find duplicates", "clean up"):
            return self._duplicates(text) if word == "find duplicates" else self._cleanup(text)
        from syami.application.tasks.clarify import TaskQuestion, clarify, folder_with, which_folder
        from syami.application.tasks.everyday import without_exception
        from syami.application.tasks.syntax import parse_scoped, task_body
        from syami.domain.tasks import TaskType

        pending_task = prev_confirm[1] if (prev_confirm and prev_confirm[0] == "task") else None
        if pending_task is not None and pending_task.spec.task_type in (TaskType.MOVE, TaskType.COPY) \
                and (swap := self._SWAP.fullmatch(task_body(text))):
            new_type = TaskType.MOVE if swap.group("verb").lower() == "move" else TaskType.COPY
            preview = self.tasks.preview(replace(pending_task.spec, task_type=new_type))
            with self._lock:
                self._confirm = ("task", preview) if preview.preview.approvable else None
                self._pending = None
            return TaskPreviewOutcome(preview)

        if (which := which_folder(text, self._places())) is not None:  # "sort this workspace", which has several folders
            with self._lock:
                self._task_question, self._pending = which, None
            return TaskQuestionOutcome(which)
        made = folder_with(text, self._places())  # "create a folder containing all Markdown files" (D-135)
        if isinstance(made, TaskQuestion):
            # "all Markdown files" are files described, not results shown: checked as a complete list once named
            probe = parse_scoped(made.template.format(name="New"), self._places())
            if isinstance(probe, TaskParseError):
                return Message("task_help", {"message": probe.message})
            if probe is None:
                return self._ask_or_preview(made, text) or Message("task_help", {"message": "Name the folder's files."})
            with self._lock:
                self._task_question, self._pending = replace(made, text=text), None
            return TaskQuestionOutcome(self._task_question)
        from syami.application.tasks.syntax import renames_a_set

        if made is None and (kind := renames_a_set(text)) is not None and (renamed := self._rename_set(*kind)) is not None:
            return renamed
        if made is not None:
            text = made
        else:
            resolved_text = self._with_last_item(text)
            if resolved_text is None:
                return Message("which_file", {}, error=True)
            text = resolved_text
        if isinstance(stays := self._stays(without_exception(text)[1]), Message):
            return stays  # before anything is asked about the rest
        scoped = parse_scoped(text, self._places())  # "move all PDFs in Inbox to temp" (D-131)
        if isinstance(scoped, TaskParseError):
            return self._files_first(text, scoped) or self._unsettled(text, scoped, own_files=True) or Message("task_help", {"message": scoped.message})
        if scoped is not None and scoped.described:
            missing = TaskParseError(f'I couldn\'t find files for "{scoped.words}". Say it by type, folder or name.', scoped.words, described=True)
            return self._subject_task(scoped) or self._unsettled(text, missing) or Message("task_help", {"message": missing.message})  # one fits, or none
        elif scoped is not None:
            return self._scoped_task(scoped, text)
        parsed = parse_task(text, self._places())
        if not isinstance(parsed, ParsedTask) and canonical:
            alternative = parse_task(canonical, self._places())
            if isinstance(alternative, ParsedTask):
                return self._preview_read_as(alternative, text, canonical)
            # The model's reading with one part still missing ("sort Downloads", "add prefix to R2"): only that
            # part is asked; the question keeps the user's own words (M3, D-109).
            asked = self._ask_or_preview(clarify(canonical, self._places()), text)
            if asked is not None:
                return asked
        if parsed is None:
            return Message("task_unavailable", {"task": word or "change", "text": text})
        if isinstance(parsed, TaskParseError):
            # one missing part (a sort key, rename rule, name or destination) is asked
            asked = self._ask_or_preview(clarify(text, self._places()), text) or self._unsettled(text, parsed)
            if asked is not None:
                return asked
            return Message("task_help", {"message": parsed.message})
        return self._task_preview(parsed, text)

    def _rename_set(self, what: str, before: str, after: str) -> Outcome | None:
        """"Add prefix old- to all java files": every such file from a complete list, as a move or a deletion of them gets it.
        None when the words are no file details."""
        from syami.application.tasks.syntax import ParsedTask, parse_task

        listed = self._list(what, for_change=True)
        if not isinstance(listed, SearchOutcome):
            return None if isinstance(listed, Message) and listed.code == "list_not_complete" else listed
        made = listed.result_set
        if made.response.clarification is not None:
            return listed
        inside, left_in = self._outside_programs(list(range(1, len(made.items) + 1)), lambda n: made.items[n - 1].document.path, None)
        if not inside:
            return Message("task_help", {"message": f'No files match "{what}" in your workspace, so there is nothing to rename.'})
        these = "these" if len(inside) == len(made.items) else f"{', '.join(map(str, inside))} from {made.handle}"
        parsed = parse_task(f"{before}{these}{after}", self._places())
        outcome = self._task_preview(parsed, f"{before}{what}{after}") if isinstance(parsed, ParsedTask) else None
        return replace(outcome, every=True, in_programs=len(left_in), left_in_programs=left_in) if isinstance(outcome, TaskPreviewOutcome) else outcome

    def _files_first(self, text: str, error) -> Outcome | None:
        """Before Syami asks about a place that isn't there: whether there are files for it at all (2026-12-29). What
        says there are none, or the files to tick, comes instead of the question; None: there are some, so ask."""
        from syami.application.tasks.clarify import answer, unsettled
        from syami.application.tasks.syntax import ScopedTask, parse_scoped

        question = unsettled(text, error, self._places().roots)
        if question is None or not question.slot.options or error.candidates:
            return None
        settled = answer(question, "1")
        scoped = parse_scoped(settled, self._places()) if isinstance(settled, str) else None
        if not isinstance(scoped, ScopedTask) or scoped.folder is not None and error.whose:
            return None
        outcome = self._subject_task(scoped) if scoped.described else self._scoped_task(scoped, settled)
        if isinstance(outcome, Message) or isinstance(outcome, SearchOutcome) and outcome.then and not error.either:
            return outcome
        with self._lock:
            self._confirm = None  # that preview was only a look: nothing waits for a yes
        return None

    def _scoped_task(self, scoped, text: str) -> Outcome:
        """Every file matching the request's file details in the workspace (or the folder it names), from a complete
        list after a rescan, exactly as /list makes it; then the ordinary preview of all of them. Ranked results are
        never the authority for "all" (D-131); nothing runs without the explicit yes."""
        from syami.application.session.references import SelectionPhrase
        from syami.application.tasks.syntax import ParsedTask, parse_task
        from syami.domain.tasks import TaskType

        verb = {"move": "move", "copy": "copy", "recycle": "send to the Recycle Bin"}.get(scoped.task_type.value,
                                                                                          scoped.task_type.value)
        latest = self.latest()
        if not scoped.stated and latest is not None and latest.kind == "complete" and not latest.stale:
            # "/list pdf files in Inbox", then "move all the PDFs to temp": no place is stated and the complete list
            # just shown is exactly such files, so it is that list, never a wider one.
            shown = parse_task(text, self._places())
            if isinstance(shown, ParsedTask) and shown.reference is not None \
                    and not isinstance(self._resolve_items_phrase(shown.reference), Message):
                outcome = self._task_preview(shown, text)
                return replace(outcome, every=not scoped.one, about=self._subject_too(scoped)) if isinstance(outcome, TaskPreviewOutcome) else outcome
        stays = self._stays(scoped.but)
        if isinstance(stays, Message):
            return stays
        roots = self._places().roots
        if scoped.criteria:
            listed = self._list(scoped.criteria, for_change=True)
        elif len(roots) == 1:  # "everything except the PDFs"
            listed = self._list(f'files in:"{os.path.basename(roots[0].rstrip(chr(92) + "/"))}"', for_change=True)
        else:
            listed = self._list_all_roots(roots)
        if isinstance(listed, Message):
            if listed.code == "list_not_complete":
                subject = self._subject_task(scoped)
                if subject is not None:
                    return subject
                return Message("task_help", {"message": (
                    f"I can't tell exactly which files \"{scoped.words}\" are, so nothing was planned to {verb}. Name a type, a folder, "
                    "a size or a date, or search for them first and pick the ones you mean.")})
            return listed
        result_set = listed.result_set  # type: ignore[attr-defined]
        if result_set.response.clarification is not None:
            return listed  # a question about the list (e.g. created or modified) comes first
        # The list query matches a folder by name, anywhere in a path (a root called like its own subfolder would
        # match every file): only files really inside the folder the user named are taken. Files already in the
        # destination have nowhere to move.
        inside: list[int] = []
        there = kept = 0
        into = scoped.destination if scoped.destination is not None and not any(
            ws.inside(_key(root), _key(scoped.destination)) for root in ([scoped.folder] if scoped.folder is not None else roots)) else None
        for number, result in enumerate(result_set.items, 1):
            path = result.document.path if result.document is not None else ""
            if scoped.folder is not None and not ws.inside(_key(path), _key(scoped.folder)):
                continue
            if scoped.destination is not None and (_key(os.path.dirname(path)) == _key(scoped.destination)
                                                   or into is not None and ws.inside(_key(path), _key(into))):
                there += 1  # in a folder inside the destination, too: "everything" never empties Archive into itself
                continue
            if stays is not None and stays(path):
                kept += 1
                continue
            inside.append(number)
        inside, left_in = self._outside_programs(inside, lambda n: result_set.items[n - 1].document.path, scoped.folder)
        in_programs = len(left_in)
        if not inside and in_programs:
            return Message("task_help", {"message": f"The {in_programs} matching files are all inside program folders, and a program may stop "
                                                    f"working without them. To {verb} them anyway, say: {text.rstrip(' .!')} {INCLUDING}"})
        if not inside:
            if not there and not kept and (subject := self._about_it_instead(scoped)) is not None:
                return subject
            reason = (f"All {there} of them are already there" if there else
                      f"No files match \"{scoped.words}\" in your workspace")
            return Message("task_help", {"message": f"{reason}, so there is nothing to {verb}."})
        if scoped.one and len(inside) > 1:
            names = [f'"{os.path.basename(result_set.items[n - 1].document.path)}"' for n in inside[:6]]
            more = f" and {len(inside) - 6} more" if len(inside) > 6 else ""
            return Message("task_help", {"message": f"{len(inside)} files match \"{scoped.words}\": {', '.join(names)}{more}. "
                                                    "Say which one by its name, or say \"all\" for every one."})
        whole = len(inside) == len(result_set.items)
        phrase = SelectionPhrase(result_set.handle, all_items=True) if whole else \
            SelectionPhrase(result_set.handle, numbers=tuple(inside))
        outcome = self._task_preview(ParsedTask(scoped.task_type, phrase, destination=scoped.destination,
                                                then_remove=scoped.folder if scoped.then_remove else None), text)
        if isinstance(outcome, TaskPreviewOutcome):
            count = len(inside)
            left = f"; {there} already there left out" if there else ""
            left += f"; {kept} stay{'s' if kept == 1 else ''}: {scoped.but}" if scoped.but else ""
            if not scoped.criteria and scoped.task_type is not TaskType.RECYCLE and any(
                    _key(os.path.dirname(result_set.items[n - 1].document.path)) not in {_key(root) for root in roots} for n in inside):
                left += "; files in subfolders come too, without their folders"
            outcome = replace(outcome, in_programs=in_programs, with_programs=f"{text.rstrip(' .!')} {INCLUDING}" if in_programs else "",
                              left_in_programs=left_in, every=not scoped.one, about=self._subject_too(scoped))
            return replace(outcome, read_as=f"{verb} {count} file{'s' if count != 1 else ''}: every match for "
                                            f"{scoped.criteria or 'everything'} (complete list {result_set.handle}{left})")
        return outcome

    def _stays(self, but: str) -> Any:
        """The test for files an instruction leaves alone ("except the PDFs"), None without one, or why it isn't clear."""
        from syami.application.tasks.everyday import stays

        if not but:
            return None
        return stays(but, self._places()) or Message("task_help", {"message": (
            f"I couldn't tell which files \"{but}\" means, so nothing is planned. Name what should stay by its type (PDFs), its folder or "
            "its file name.")})

    def _about_it_instead(self, scoped) -> SearchOutcome | None:
        """"move all java files to X" with no .java file here: a search for the same words finds the notes and books
        about Java, so these are offered to tick (2026-12-29)."""
        about = self._subject_too(scoped)
        found = self._subject_task(replace(scoped, criteria=about)) if about else None
        return None if found is None else replace(found, exact="", none_of=re.sub(r"^(?:all|every)\s+(?:of\s+)?(?:(?:the|my)\s+)?", "", scoped.words, flags=re.I))

    @staticmethod
    def _subject_too(scoped) -> str:
        """"java files": .java is a type and Java a subject. The subject, or "" when the words are only a type."""
        from syami.application.search.planning.vocabulary import SUBJECT_TOO

        words = [w for w in re.findall(r"[^\s,]+", scoped.criteria.lower()) if w not in ("files", "file", "documents", "the", "my", "and")]
        return " ".join(words) if words and set(words) <= SUBJECT_TOO and scoped.folder is None and not scoped.but else ""

    def also_about(self, subject: str) -> list[str]:
        """The paths of the files a search finds about `subject`: to offer beside a set, never part of it by themselves."""
        found = self._run_search(subject, {}, False, None)
        if not isinstance(found, SearchOutcome):
            return []
        self.release(found.result_set)  # nobody saw it: "these" never means it
        made = found.result_set
        return [r.document.path for r in made.items[:match_count(made.response)] if r.document is not None]

    def recycle_plan(self, made: ResultSet, without: Sequence[str]) -> Outcome:
        """The plan to move these files to the Recycle Bin except `without`: identical files, of which one of each stays."""
        from syami.domain.tasks import ItemRef, Selection, TaskSpec, TaskType

        items = tuple(ItemRef(r.document.path) for r in made.items if r.document is not None)
        self.tasks.set_workspace_roots(tuple(root.path for w in ws.list_workspaces(self.db_path) for root in w.roots))
        preview = self.tasks.preview(TaskSpec(TaskType.RECYCLE, Selection(items, "handle", made.handle, "complete"), without=tuple(without)))
        with self._lock:
            self._task_question = None
            self._confirm = ("task", preview) if preview.preview.approvable else None
        return TaskPreviewOutcome(preview)

    def _subject_task(self, scoped) -> SearchOutcome | None:
        """"move all java related files to X": what belongs to a subject is a guess, so the search's matches are shown to
        choose from and the ones chosen are then previewed. Never acted on as "all" (D-131)."""
        subject = re.sub(r"[\s-]+(?:related|based|themed)(?:\s+(?:files?|documents?|stuff|things))?$|\s+(?:files?|documents?|stuff|things)$|"
                         r"^(?:files?|documents?|stuff|things|everything|anything)\s+(?:about|on|related\s+to|regarding)\s+", "", scoped.criteria.strip(), flags=re.I)
        if scoped.folder is not None or scoped.but:
            return None  # with a folder or an exception, the details of the search would say something else than the words
        if subject:
            self._rescan_scope(self._scope(False))  # as before a complete list: a file that has left is never offered for a change
        found = self._run_search(subject, {}, False, None) if subject else None
        if not isinstance(found, SearchOutcome) or match_count(found.result_set.response) < (2 if scoped.described else 1):
            if isinstance(found, SearchOutcome):
                self.release(found.result_set)  # nobody saw it: "these" never means it
            return None
        target = f' to "{scoped.destination}"' if scoped.destination else ""
        with self._lock:
            self._confirm = self._task_question = None
        from syami.application.search.planning.vocabulary import type_family

        exact = f"{scoped.task_type.value if scoped.task_type.value != 'recycle' else 'delete'} all {subject} files{target}" if type_family(subject) else ""
        return replace(found, exact=exact, then=f"{'delete' if scoped.task_type.value == 'recycle' else scoped.task_type.value} these{target}", subject=subject)

    def _preview_read_as(self, parsed, text: str, command: str) -> Outcome:
        outcome = self._task_preview(parsed, text)
        return replace(outcome, read_as=command) if isinstance(outcome, TaskPreviewOutcome) else outcome

    def _unsettled(self, text: str, error, own_files: bool = False) -> Outcome | None:
        """A place the parser could not settle, asked as a question (D-136): make a missing folder, or which of
        several same-named items. None when the error is of another kind."""
        from syami.application.tasks.clarify import unsettled

        if not own_files and self.latest() is None and self._last_item is None and refers_back(text):
            return None  # "move these to Nowhere" with nothing shown: the files are the problem, not the place
        from syami.application.tasks.syntax import points_at_shown

        if error.described and points_at_shown(error.phrase):
            return None  # a search for "the first one or so" would act on whatever file says that
        if error.described:  # "copy the budget spreadsheet to temp": search for it, never guess (D-136)
            try:
                found = confident_first(self._searcher(self._scope(False)).search(error.phrase))
            except Exception as failure:
                logger.warning("Could not search for the files a task described (%s).", type(failure).__name__)
                return None
            from syami.application.tasks.syntax import ParsedTask, TaskType, parse_task

            at = text.lower().rfind(error.phrase.lower())
            readings = {}  # path -> the task on it; a file already in the destination folder has nowhere to go
            for result in found.results:
                if result.strength == "weak" or result.document is None:
                    continue
                path = result.document.path
                parsed = parse_task(f'{text[:at]}"{path}"{text[at + len(error.phrase):]}', self._places())
                if isinstance(parsed, ParsedTask) and not (
                        parsed.task_type in (TaskType.MOVE, TaskType.COPY) and parsed.destination
                        and os.path.normcase(os.path.dirname(path)) == os.path.normcase(parsed.destination)):
                    readings[path] = parsed
            if len(readings) == 1:  # one confident match: its ordinary preview, which still needs the yes
                return self._task_preview(next(iter(readings.values())), text)
            error = replace(error, candidates=tuple(readings)[:6])
        question = unsettled(text, error, self._places().roots)
        if question is None:
            return None
        with self._lock:
            self._task_question, self._pending = question, None
        return TaskQuestionOutcome(question)

    def _ask_or_preview(self, clarified, text: str) -> Outcome | None:
        """A follow-up question (kept pending) or, for a complete command, its preview; None if neither."""
        from syami.application.tasks.clarify import TaskQuestion
        from syami.application.tasks.syntax import ParsedTask, parse_task

        if isinstance(clarified, str):
            parsed = parse_task(clarified, self._places())
            return self._preview_read_as(parsed, text, clarified) if isinstance(parsed, ParsedTask) else None
        if not isinstance(clarified, TaskQuestion):
            return None
        problem = self._items_problem(dict(clarified.values).get("items", ""))
        if problem is not None:  # the files themselves can't be acted on: say so before asking anything
            return problem
        question = replace(clarified, text=text)
        if question.slot.name == "key":  # a saved organise_by default answers only this question (M4, D-110)
            from syami.application import preferences
            from syami.application.tasks.clarify import answer

            saved = preferences.load().values.get("organise_by")
            if saved is not None:
                command = answer(question, saved.value)
                parsed = parse_task(command, self._places()) if isinstance(command, str) else None
                if isinstance(command, str) and isinstance(parsed, ParsedTask):
                    outcome = self._preview_read_as(parsed, text, command)
                    if isinstance(outcome, TaskPreviewOutcome):
                        return replace(outcome, default_note=(
                            f"By {saved.value}: your {'learned' if saved.source == 'inferred' else 'saved'} default (organise_by). Say \"by type\", \"by month\" or "
                            "another key to choose differently, or /memory forget organise_by to be asked."))
                    return outcome
        with self._lock:
            self._task_question, self._pending = question, None
        return TaskQuestionOutcome(question)

    def _items_problem(self, items: str) -> Message | None:
        """Why result references in `items` can't be acted on (stale handle, "all" of a ranked search, ...)."""
        from syami.application.session.references import parse_selection
        from syami.application.tasks.syntax import _whole

        phrase = parse_selection(_whole(items))
        if phrase is None:
            return None  # paths or a folder: checked by the preview
        resolved = self._resolve_items_phrase(phrase)
        return resolved if isinstance(resolved, Message) else None

    def _answer_task(self, reply: str) -> Outcome:
        """The answer to the pending task question: the next question, or the completed command read by the
        parser and previewed like a typed one (the preview says how it was read). Approval is unchanged."""
        from syami.application.tasks.clarify import TaskQuestion, answer, clarify
        from syami.application.tasks.syntax import ParsedTask, parse_task

        with self._lock:
            question = self._task_question
        result = answer(question, reply)
        if self._llm_usable() and not _plain_answer(question, reply, result):
            # An informal answer ("hmm, maybe by date I guess", "call them Goa trip I think"): the model reads it,
            # with the user's words as evidence; it may also say the reply is not an answer (M3, D-109).
            value = self._model_answer(question, reply)
            if value is _NOT_AN_ANSWER:
                request = route(reply, pending_questions=self.pending_questions(),
                                pending_confirmation=self.pending_confirmation() is not None)
                with self._lock:
                    if request is not None and (
                        request.kind in (RequestKind.SEARCH, RequestKind.REFERENCE_ACTION,
                                         RequestKind.CHAT, RequestKind.OUT_OF_SCOPE)
                        or (request.kind is RequestKind.COMMAND and request.command not in ("resume_task", "quit"))
                    ):
                        self._paused_question = question
                    self._task_question = None
                return self._interpret_and_dispatch(request) if request is not None else Message("cancelled")
            from syami.application.interpreter.interpreter import UNCLEAR

            if value == UNCLEAR:  # "whatever looks neat": Syami does not choose for the user
                result = replace(question, problem=("I'd rather not guess: pick one, or say cancel." if
                                                    question.slot.options else "I'd rather not guess: type it, or "
                                                                              "say cancel."))
            elif isinstance(value, str):
                result = answer(question, value)
            elif not question.slot.options:  # never turn a chatty reply into a name, text or folder
                result = replace(question, problem="I couldn't pick out the answer; type just that part, or say cancel.")
        if isinstance(result, TaskQuestion):
            with self._lock:
                self._task_question = result
            return TaskQuestionOutcome(result)
        from syami.application.tasks.syntax import TaskParseError, parse_scoped

        scoped = parse_scoped(result, self._places())  # "move all Markdown files to a new folder called X" (D-135)
        if scoped is not None and not isinstance(scoped, TaskParseError):
            with self._lock:
                self._task_question = None
            return self._scoped_task(scoped, result)
        parsed = parse_task(result, self._places())
        if not isinstance(parsed, ParsedTask):  # e.g. a folder that does not exist: asked again, nothing guessed
            problem = parsed.message if parsed is not None else "That doesn't complete a task I can do."
            if question.slot.options or isinstance(parsed, TaskParseError) and parsed.described or question.problem == problem:
                with self._lock:  # the answer was fine and something else isn't: said once, never the same question again
                    self._task_question = None
                return self._ask_or_preview(clarify(result, self._places()), question.text) or self._unsettled(result, parsed) \
                    or Message("task_help", {"message": problem})
            with self._lock:
                self._task_question = replace(question, problem=problem)
            return TaskQuestionOutcome(self._task_question)
        with self._lock:
            self._task_question = None
        return self._preview_read_as(parsed, question.text, result)

    def _model_answer(self, question, reply: str):
        """The model's checked reading of an informal answer: the value, _NOT_AN_ANSWER, or None (unusable: the
        deterministic reading stands)."""
        from syami.application.interpreter.interpreter import InterpretationError, interpret_answer
        from syami.application.llm.runtime import LLMUnavailable

        try:
            value = interpret_answer(self.llm.chat, question, reply)
        except LLMUnavailable as error:
            self.notice(Message("llm_fallback", {"reason": error.reason}))
            return None
        except InterpretationError as error:
            logger.info("The answer reading was not usable (%s).", error)
            return None
        except Exception as error:
            logger.warning("The answer reading failed (%s).", type(error).__name__)
            return None
        return _NOT_AN_ANSWER if value is None else value

    def _task_preview(self, parsed, text: str) -> Outcome:
        from syami.application.tasks.planning import explicit_selection, folder_files
        from syami.application.tasks.undo import UndoUnavailable
        from syami.domain.tasks import ItemRef, Selection, TaskSpec, TaskType

        selection = None
        if parsed.task_type in (TaskType.UNDO, TaskType.FINISH):
            if parsed.task_type is TaskType.FINISH and parsed.task_number is None:
                return Message("task_help", {"message": "Name the task to finish, e.g. /finish 12 (see /history)."})
            task = parsed.task_number
            workspace = self.active_workspace()
            if task is None and workspace is not None:  # the last change of the workspace whose conversation this is
                task = self.tasks.journal.latest_task_of([r.path for r in workspace.roots],
                                                         [r.path for w in ws.list_workspaces(self.db_path) if w.id != workspace.id for r in w.roots])
                if task is None and self.tasks.journal.latest_task_id() is not None:
                    return Message("undo_nothing_here", {"name": workspace.name})
            spec = TaskSpec(parsed.task_type, text=text, undo_task=task)
        elif parsed.task_type is TaskType.CREATE_FOLDER:
            spec = TaskSpec(parsed.task_type, text=text, new_paths=parsed.new_paths)
        else:
            but = getattr(parsed, "but", "")
            stays = self._stays(but)
            if isinstance(stays, Message):
                return stays
            if stays is not None and parsed.paths:  # "sort Downloads except the PDFs": the files directly in it
                if parsed.task_type is not TaskType.SORT or len(parsed.paths) != 1 or parsed.destination:
                    return Message("task_help", {"message": f"I can't leave out \"{but}\" there: a folder is moved, copied or deleted whole. "
                                                            "Search for the files in it first, then pick the ones you mean."})
                folder = parsed.paths[0]
                parsed = replace(parsed, paths=tuple(p for p in folder_files(folder) if not stays(p)), destination=folder)
                if not parsed.paths:
                    return Message("task_help", {"message": "There is nothing left to sort in that folder."})
            if parsed.paths:
                selection = explicit_selection(parsed.paths)
            else:
                resolved = self._resolve_items_phrase(parsed.reference)
                if isinstance(resolved, Message):
                    return resolved
                target, numbers = resolved
                if stays is not None:
                    numbers = tuple(n for n in numbers if target.items[n - 1].document is None or not stays(target.items[n - 1].document.path))
                    if not numbers:
                        return Message("task_help", {"message": f"All of these files are {but}, so there is nothing left to change."})
                items = []
                for number in numbers:
                    result = target.items[number - 1]
                    current = self._current_document(result.document_id)
                    # A handle acts only on the file it named (D-112): one that left the index, or whose path now
                    # holds another file, is refused instead of acting on whatever is there now.
                    if current is None or self._identity(current["path"], current["file_id"]) == "changed":
                        return Message("reference_problem", {
                            "message": f"{target.handle}.{number} is no longer the file that was listed (it was moved, "
                                       "deleted or replaced since). Search again to pick it.",
                            "code": "stale_item"}, error=True)
                    path = current["path"]
                    items.append(ItemRef(path, result.document_id, f"{target.handle}.{number}",
                                         self._workspace_of(path)))
                selection = Selection(tuple(items), "handle", target.handle, target.kind,
                                      f"{target.handle} {_numbers_text(numbers)}")
            spec = TaskSpec(parsed.task_type, selection, parsed.destination, text,
                            sort_by=getattr(parsed, "sort_by", None), rename_rule=getattr(parsed, "rename_rule", None),
                            then_remove=getattr(parsed, "then_remove", None))
        try:
            self.tasks.set_workspace_roots(tuple(root.path for w in ws.list_workspaces(self.db_path) for root in w.roots))
            pending = self.tasks.preview(spec)
        except UndoUnavailable as error:
            return Message("undo_not_possible", {"reason": error.reason, "availability": error.availability.value})
        if pending.preview.approvable:
            with self._lock:
                self._confirm = ("task", pending)
        return TaskPreviewOutcome(pending)

    def _resolve_items_phrase(self, phrase) -> tuple[ResultSet, tuple[int, ...]] | Message:
        from syami.application.session.references import ReferenceProblem, resolve

        resolved = resolve(phrase, self._sets(), self._next_handle - 1)
        if isinstance(resolved, ReferenceProblem):
            return Message("reference_problem", {"message": resolved.message, "code": resolved.code}, error=True)
        return self._still_included(*resolved)

    _NEW_NAME = re.compile(
        r"^(?:(?:no|nope|wait|actually|sorry|oh|hmm|rather|ok|okay)[,!.]?\s+)*"
        r"(?:(?:please\s+)?(?:name|call)\s+(?:it|that|the\s+(?:new\s+)?folder|that\s+folder|the\s+new\s+one)"
        r"|(?:change|make)\s+the\s+(?:folder\s+)?name|make\s+(?:it|that\s+folder|the\s+(?:new\s+)?folder)|the\s+(?:folder\s+)?name\s+(?:should\s+be|is))\s+"
        r"(?:to\s+)?(?P<name>\"[^\"]+\"|[^\s\"]+)(?:\s+instead)?[.!]?$", re.I)

    def _renamed_destination(self, text: str) -> Outcome | None:
        """A correction of the name in the preview waiting for a yes (D-136): the new folder it would create
        ("no wait, name it Selected_Files") or a rename's new name ("actually call it notes.md")."""
        from syami.application.tasks.syntax import usable_name, _unquote
        from syami.domain.tasks import TaskType

        with self._lock:
            pending = self._confirm or self._paused_confirm
        match = self._NEW_NAME.match(text.strip())
        if pending is None or pending[0] != "task" or match is None:
            return None
        task = pending[1]
        spec, name = task.spec, _unquote(match.group("name"))
        if spec.task_type is TaskType.RENAME:
            destination = name
        else:
            created = {_key(o.destination) for o in task.preview.plan.operations
                       if o.kind.value == "create_folder" and o.destination}
            if spec.destination is None or _key(spec.destination) not in created:
                return None  # only a folder this plan would make can be renamed here
            destination = os.path.join(os.path.dirname(spec.destination), name)
        if not usable_name(name):
            return Message("task_help", {"message": f'"{name}" isn\'t a name Syami can use. Use letters, numbers and '
                                                    "spaces."})
        fresh = self.tasks.preview(replace(spec, destination=destination, text=text))
        with self._lock:
            self._confirm = ("task", fresh) if fresh.preview.approvable else None
            self._paused_confirm = None
        return TaskPreviewOutcome(fresh, read_as=f"the same {spec.task_type.value}, with the name {name}")

    def _run_task(self, pending) -> Outcome:
        """Approved: revalidate, then execute under the journal. Indexing pauses meanwhile (D-084)."""
        from syami.application.tasks.journal import DuplicateExecution
        from syami.application.tasks.service import StalePreview, TaskLockHeld
        from syami.application.tasks.undo import UndoUnavailable

        try:
            with self._exclusive():
                outcome = self.tasks.execute(pending)
        except TaskLockHeld:
            with self._lock:
                self._confirm = ("task", pending)  # nothing ran: the same yes works when the other window is done
            return Message("tasks_locked", error=True)
        except UndoUnavailable as error:  # undone, or cleared from the history, in another window since the preview
            return Message("undo_not_possible", {"reason": error.reason, "availability": error.availability.value},
                           error=True)
        except DuplicateExecution:
            return Message("task_already_ran", error=True)
        finally:
            self._say_recovered(getattr(self.tasks, "recovered", None))
        if isinstance(outcome, StalePreview):
            fresh, reason = outcome.fresh, outcome.reason
            gone = {_key(i.path) for i in fresh.preview.blocking if i.code == "missing" and i.path}
            selection = fresh.spec.selection
            if gone and selection is not None and len(gone) == len(fresh.preview.blocking):
                # only picked files that no longer exist block it: the plan without them, said, and a new yes (D-136)
                kept = tuple(i for i in selection.items if _key(i.path) not in gone)
                if kept:
                    fresh = self.tasks.preview(replace(fresh.spec, selection=replace(selection, items=kept)))
                    reason += f"; {len(gone)} of the files {'is' if len(gone) == 1 else 'are'} gone and left out"
            if fresh.preview.approvable:
                with self._lock:
                    self._confirm = ("task", fresh)
            return TaskPreviewOutcome(fresh, reason)
        self._rescan()  # targeted rescan of what changed (§10.5): the lane's next cycle
        from syami.domain.tasks import OperationKind, OpState, TaskType
        created = next((r.destination for r in outcome.results
                        if r.kind is OperationKind.CREATE_FOLDER and r.state is OpState.DONE and r.destination), None)
        latest = self.latest()
        with self._lock:
            if created is not None:  # "it" is the folder only when making it was the task; "that folder" is it always
                made = pending.spec.task_type is TaskType.CREATE_FOLDER
                self._last_folder = (created, latest.handle if latest and made else "")
            moved = moved_file(outcome)
            self._last_moved = (moved, latest.handle if latest else "") if moved else None
        report = TaskReportOutcome(outcome)
        self._notice_sort_habit(pending, outcome)  # after the task, never part of it (M5)
        return report

    def _notice_sort_habit(self, pending, report) -> None:
        """M5 (D-113): a completed sort is counted; a clear habit becomes a one-time suggestion. Learning never
        affects the task, and a failure here never reaches the user's turn."""
        from syami.domain.tasks import TaskState, TaskType

        spec = getattr(pending, "spec", None)
        if spec is None:
            return
        try:
            from syami.application import preferences

            if spec.task_type is TaskType.SORT and spec.sort_by and report.state is TaskState.DONE:
                self._offer(preferences.record_sort(spec.sort_by, report.task_id, self._session_id))
            elif spec.task_type is TaskType.UNDO:
                # A sort undone in full is no longer evidence of a habit (D-114); a failed or partial undo, or the
                # undo of another task, leaves the evidence as it is.
                target = pending.preview.plan.undo_of_task
                original = self.tasks.journal.task(target) if target is not None else None
                if original is not None and original.state is TaskState.UNDONE:
                    preferences.sort_undone(target)
        except Exception as error:
            logger.warning("Learning skipped a completed task (%s).", type(error).__name__)

    def _offer(self, suggestion) -> None:
        if suggestion is not None:
            self.notice(Message("habit_learned" if suggestion.saved else "habit_offer", {
                "key": suggestion.key, "value": suggestion.value, "reason": suggestion.reason,
                "count": suggestion.count, "sessions": suggestion.sessions, "command": suggestion.command}))

    # --- preferences and /memory (M4, D-110) -------------------------------------------------------------------

    def style(self) -> dict[str, str]:
        """The conversational style in force: this session's one-time instructions over saved preferences over the
        defaults. Used for conversational replies only, never for previews, reports, safety messages or errors."""
        from syami.application import preferences

        with self._lock:
            session = dict(self._session_style)
        memory = preferences.load()
        return preferences.effective(memory, session, self._active_personality(memory))

    def _active_personality(self, memory):
        """This session's personality, else the saved default (unless the user went back to normal)."""
        with self._lock:
            if self._personality is not None:
                return self._personality
            return None if self._personality_off else memory.personality

    def _memory(self, args: tuple[str, ...]) -> Outcome:
        from syami.application import preferences

        action = args[0].lower() if args else "show"
        with self._lock:
            session = dict(self._session_style)
        try:
            if action in ("show", "list"):
                return MemoryOutcome(preferences.load(), session, None, self._session_personality())
            if action == "set":
                if len(args) < 3:
                    return Message("memory_usage", error=True)
                key = preferences.normal_key(args[1])
                value = preferences.normal_value(key, " ".join(args[2:]))
                evidence = preferences.suggested(preferences.load(), key, value)  # accepting a suggestion (M5)
                memory, changed = preferences.remember(key, value, "stated" if evidence is None else "confirmed",
                                                       evidence=evidence)
                with self._lock:
                    self._session_style.pop(key, None)
                    session = dict(self._session_style)
                return MemoryOutcome(memory, session, "Memory updated." if changed else "Already set; nothing changed.")
            if action in ("forget", "remove", "delete") and len(args) > 1 and args[1].lower() == "personality":
                memory, changed = preferences.forget_personality()
                return MemoryOutcome(memory, session, "Memory updated." if changed else
                                     "No personality was saved.", self._session_personality())
            if action in ("forget", "remove", "delete"):
                if len(args) < 2:
                    return Message("memory_usage", error=True)
                key = preferences.normal_key(args[1])
                memory, changed = preferences.forget(key)
                with self._lock:
                    self._session_style.pop(key, None)
                    session = dict(self._session_style)
                return MemoryOutcome(memory, session, "Memory updated." if changed else f"Nothing was saved for {key}.")
            if action == "clear":
                with self._lock:
                    self._confirm = ("memory_clear", None)
                return Message("memory_clear_confirm")
            if action == "dismiss":  # turn down what was noticed for a preference (D-114)
                if len(args) < 2:
                    return Message("memory_usage", error=True)
                memory, added = preferences.dismiss(args[1])
                note = (f"Dismissed: Syami won't suggest or learn {', '.join(a.replace('=', ' ') for a in added)} until "
                        "you run /memory reconsider." if added else "Nothing was noticed for that preference.")
                return MemoryOutcome(memory, session, note, self._session_personality())
            if action == "reconsider":  # dismissed or already-shown habits become eligible again (D-114)
                memory, found = preferences.reconsider(args[1] if len(args) > 1 else None)
                note = ("Habits can be suggested again. " + ("Suggested now: " + "  ·  ".join(s.command for s in found)
                        + "  (nothing is saved unless you run one)" if found else "None qualifies at the moment."))
                return MemoryOutcome(memory, session, note, self._session_personality())
            if action in ("pause", "resume"):
                memory = preferences.set_paused(action == "pause")
                note = ("Learning paused: nothing new is learned; saved preferences still apply." if action == "pause"
                        else "Learning resumed.")
                return MemoryOutcome(memory, session, note)
        except preferences.PreferenceError as error:
            return Message("memory_error", {"message": str(error)}, error=True)
        return Message("memory_usage", error=True)

    def _session_personality(self):
        with self._lock:
            return self._personality

    def _personality_request(self, text: str) -> Outcome:
        """A custom personality (D-111): read once by the model into checked traits for this session; going back to
        normal, restoring the saved default, or asking (yes/no) before saving it as the default. Communication only:
        nothing here touches search, tasks, selection, previews, approval or execution."""
        from syami.application import personality, preferences

        request = personality.read_request(text)
        if request is None:
            return Message("chat", {"text": text, "style": self.style()})
        action, description = request
        memory = preferences.load()
        if action == "reset":
            with self._lock:
                self._personality, self._personality_off = None, True
            return PersonalityOutcome("reset", None, "Back to my normal personality for this chat."
                                      + (" Your saved preferences still apply (/memory)." if memory.values else ""))
        if action == "restore":
            with self._lock:
                self._personality, self._personality_off = None, False
            if memory.personality is None:
                return PersonalityOutcome("restore", None, "You haven't saved a personality, so I'm using my normal one.")
            return PersonalityOutcome("restore", memory.personality, "Using your saved personality.")
        if action == "save":
            current = self._session_personality()
            if current is None:
                return PersonalityOutcome("nothing_to_save", None, "There's no custom personality in this chat to save. "
                                          "Describe one first, e.g. \"for this chat, be a patient teacher\".")
            with self._lock:
                self._confirm = ("personality_save", current)
            return PersonalityOutcome("save", current, None, asking_to_save=True)
        if not self._llm_usable():
            return PersonalityOutcome("needs_model", self._active_personality(memory),
                                      "A custom personality needs the language model (/llm on); nothing changed. Single "
                                      "preferences work without it: /memory set humour off.")
        try:
            profile = personality.interpret(self.llm.chat, description)  # the only model call for this personality
        except Exception as error:  # the previous personality stays, whatever went wrong
            reason = str(error) if isinstance(error, personality.PersonalityError) else "the language model couldn't read it"
            return PersonalityOutcome("failed", self._active_personality(memory),
                                      f"I kept my current personality: {reason}. Try describing the style differently.")
        with self._lock:
            self._personality, self._personality_off = profile, False
            for key in personality.SHARED:  # a new personality replaces older one-time instructions it covers
                if key in profile.values():
                    self._session_style.pop(key, None)
            if action == "set_and_offer_save":
                self._confirm = ("personality_save", profile)
        return PersonalityOutcome("set", profile, None, asking_to_save=action == "set_and_offer_save")

    def _off_topic_reply(self, text: str, answer: str | None) -> Message:
        """M6 (D-116): an off-topic turn. Suspends any active task preview or question so `resume` can restore it."""
        with self._lock:
            pending = self._turn_had_pending or self._confirm is not None or self._task_question is not None
            if self._confirm is not None and self._confirm[0] == "task":
                self._paused_confirm = self._confirm
            if self._task_question is not None:
                self._paused_question = self._task_question
            self._confirm = self._task_question = None
            self._off_topic += 1
            streak = self._off_topic
        return Message("out_of_scope", {"text": text, "style": self.style(), "answer": answer, "streak": streak,
                                        "tease": streak >= OFF_TOPIC_TEASE and not pending})

    def _prefer(self, text: str) -> Outcome:
        """An explicit instruction about Syami's style. Saved when the user says it is permanent ("from now on"), or
        when it corrects a value already saved ("actually, ..."); otherwise it applies to this session only."""
        from syami.application import preferences

        return self._apply_instructions(preferences.read_instructions(text))

    def _apply_instructions(self, instructions) -> Outcome:
        """Saved when permanent or a correction of a saved value; otherwise this session only (counted for M5)."""
        from syami.application import preferences

        memory = preferences.load()
        saved, session_only = [], []
        try:
            for instruction in instructions:
                if instruction.persistent or (instruction.correction and instruction.key in memory.values):
                    memory, _ = preferences.remember(instruction.key, instruction.value, "stated")
                    with self._lock:
                        self._session_style.pop(instruction.key, None)
                    saved.append(instruction)
                else:
                    with self._lock:
                        self._session_style[instruction.key] = instruction.value
                    session_only.append(instruction)
                    try:  # M5: a one-time instruction is counted; a clear habit becomes a suggestion (D-113)
                        self._offer(preferences.record_instruction(instruction.key, instruction.value, self._session_id))
                    except Exception as error:
                        logger.warning("Learning skipped an instruction (%s).", type(error).__name__)
        except preferences.PreferenceError as error:
            return Message("memory_error", {"message": str(error)}, error=True)
        return PreferenceOutcome(tuple(saved), tuple(session_only), self.style())

    def _history(self, args: tuple[str, ...]) -> Outcome:
        if args and args[0].lower() == "clear":
            cleared = self.tasks.clear_history()
            return HistoryOutcome(tuple(self.tasks.history()), cleared)
        return HistoryOutcome(tuple(self.tasks.history()))

    def _roots(self) -> tuple[str, ...]:
        return tuple(folder.path for folder in list_folders(self.db_path))

    def _turn_page(self, name: str) -> Outcome:
        """`next` and `previous` stay among the matches; only `more` goes on to the weaker files (D-133)."""
        latest = self.latest()
        if latest is None:
            return Message("no_results_yet", error=True)
        response, count, matches = latest.response, len(latest.items), match_count(latest.response)
        with self._lock:
            start = self._shown.get(latest.handle, 0)
            end = page_end(response, start)
            if name == "previous":
                if not start:
                    return Message("first_page", {"handle": latest.handle})
                before = 0
                while page_end(response, before) < start:
                    before = page_end(response, before)
                start = before
            elif end >= count:
                return Message("no_more", {"handle": latest.handle, "count": count})
            elif name == "next" and end == matches:
                return Message("no_more_matches", {"handle": latest.handle, "matches": matches})
            else:
                start = end
        page = range(start + 1, page_end(response, start) + 1)
        if self._left_out_of(latest, page):
            return Message("page_left_out", {"handle": latest.handle}, error=True)
        with self._lock:
            self._shown[latest.handle] = start
        return SearchOutcome(latest, None, start, self._roots())

    def search(self, text: str, answers: dict[int, str] | None = None, broader: bool = False,
               everywhere: bool = False) -> SearchOutcome:
        """One search outside a conversation (`syami search`): the same path as a typed search."""
        self.events.publish(Activity.SEARCHING)
        try:
            return self._run_search(text, dict(answers or {}), broader, None, everywhere=everywhere)
        finally:
            self.events.publish(Activity.IDLE)

    def _answer(self, numbers: tuple[int, ...]) -> Outcome:
        with self._lock:
            pending = self._pending
        if pending is None or pending.response.clarification is None:
            return Message("nothing_to_answer", error=True)
        questions = pending.response.clarification.questions
        if len(numbers) != len(questions):
            return Message("answer_count", {"expected": len(questions)}, error=True)
        answers = dict(pending.answers)
        for question, number in zip(questions, numbers):
            if not question.options:
                return Message("answer_no_options", {"question": question.text}, error=True)
            if not 1 <= number <= len(question.options):
                return Message("answer_range", {"number": number, "count": len(question.options)}, error=True)
            answers.update(question.options[number - 1].answer)
        with self._again(pending):
            if pending.kind == "complete":
                return self._list(pending.search_text, answers, pending.handle)
            return self._run_search(pending.search_text, answers, pending.broader, pending.handle,
                                    everywhere=pending.everywhere, workspace_id=pending.workspace_id)

    def latest(self) -> ResultSet | None:
        with self._lock:
            return self._result_sets[-1] if self._result_sets else None

    def _broader(self) -> Outcome:
        latest = self.latest()
        if latest is None:
            return Message("no_results_yet", error=True)
        if not latest.response.broader_search_available:
            return Message("broader_unavailable", {"handle": latest.handle})
        with self._again(latest):
            return self._run_search(latest.search_text, latest.answers, True, latest.handle,
                                    everywhere=latest.everywhere, workspace_id=latest.workspace_id)

    # --- explicit file sets and previews, for interfaces that show several lists at once ------------------------

    def fixed_set(self, label: str, document_ids: Sequence[int]) -> ResultSet | Message:
        """A complete handle over exactly these files, in this order: what "these" means next. For files the user
        picked by hand or attached; nothing is added to them or left out silently. A Message when one of them is no
        longer in the index, or no workspace is active."""
        from syami.application.tasks.duplicates import Candidate

        scope = self._scope(False)
        if scope is None:
            return Message("no_folders")
        wanted = tuple(dict.fromkeys(document_ids))
        rows = self._documents(wanted)
        gone = len(wanted) - len(rows)
        if gone:
            return Message("reference_problem", {
                "message": f"{gone} of these {len(wanted)} files {'is' if gone == 1 else 'are'} no longer where Syami "
                           "found them. Pick the files again.", "code": "stale_item"}, error=True)
        return self._complete_set(label, [Candidate(i, rows[i].path, rows[i].size or 0, rows[i].modified_at or 0.0)
                                          for i in wanted], scope)

    def focus(self, result_set: ResultSet) -> None:
        """Make a result set shown earlier the one "these" and plain numbers refer to, under its own handle, also
        when it is older than the sets kept."""
        with self._lock:
            self._result_sets = [s for s in self._result_sets if s.handle != result_set.handle] + [result_set]
            del self._result_sets[:-MAX_RESULT_SETS]

    def release(self, result_set: ResultSet) -> None:
        """The opposite of `focus`: nothing said later refers to this set."""
        with self._lock:
            self._result_sets = [s for s in self._result_sets if s.handle != result_set.handle]

    @contextmanager
    def beside(self, *, said: bool = True):
        """For something done in the window next to the conversation (opening a file, reading the settings): a question
        or preview waiting for its answer still waits afterwards. `said` False: it is no turn of the conversation."""
        with self._lock:
            question, self._task_question = self._task_question, None
            confirm, turns = self._confirm, list(self._turn_log)
            paused = self._paused_confirm, self._paused_question
        try:
            yield
        finally:
            with self._lock:
                self._paused_confirm, self._paused_question = paused
                if self._task_question is None:
                    self._task_question = question
                if self._confirm is None and confirm is not None and confirm[0] == "task":
                    self._confirm = confirm
                if not said:
                    self._turn_log = turns

    @contextmanager
    def without_results(self):
        """For a request that describes its own files while other lists are open: none of the earlier sets is taken
        for them. They are back afterwards, older than anything made meanwhile."""
        with self._lock:
            earlier, self._result_sets = self._result_sets, []
        try:
            yield
        finally:
            with self._lock:
                self._result_sets = [*earlier, *self._result_sets][-MAX_RESULT_SETS:]

    def forget_conversation(self) -> None:
        """Start again as if nothing had been said: no earlier result, file or folder can be meant by "these" or "it",
        and nothing that waited for an answer can get one, so no later yes approves it. What the conversation did not
        make stays: workspaces, the index, exclusions, history, saved preferences and the reply style chosen for this
        session. Handles are not used again."""
        with self._lock:
            self._result_sets, self._pending, self._shown = [], None, {}
            self._task_question = self._paused_question = None
            self._confirm = self._paused_confirm = None
            self._last_item = self._last_folder = self._last_moved = None
            self._turn_log, self._off_topic = [], 0

    _CONVERSATION = {"_result_sets": list, "_pending": lambda: None, "_shown": dict, "_task_question": lambda: None, "_paused_question": lambda: None,
                     "_confirm": lambda: None, "_paused_confirm": lambda: None, "_last_item": lambda: None, "_last_folder": lambda: None,
                     "_last_moved": lambda: None, "_turn_log": list, "_off_topic": int}

    def change_conversation(self, other: dict[str, Any] | None) -> dict[str, Any]:
        """Go on with another conversation (None: a new one) and return the one so far. Each workspace of the desktop has
        its own, so "these" never means the files of another."""
        with self._lock:
            now = {name: getattr(self, name) for name in self._CONVERSATION}
            for name, fresh in self._CONVERSATION.items():
                setattr(self, name, other[name] if other is not None else fresh())
        return now

    def open_workspace(self, workspace_id: int) -> Any:
        """Open this workspace in this session, or None when there is none with this id. Indexing goes on untouched."""
        found = self.workspace_with(workspace_id)
        if found is not None:
            self._open_workspace(found)
        return found

    def workspaces(self) -> list[Any]:
        return list(ws.list_workspaces(self.db_path))

    def workspace_with(self, workspace_id: int | None) -> Any:
        return next((w for w in ws.list_workspaces(self.db_path) if w.id == workspace_id), None)

    @property
    def last_handle_number(self) -> int:
        """The number of the newest handle ("R7" -> 7), 0 before the first."""
        with self._lock:
            return self._next_handle - 1

    def left_out_numbers(self, result_set: ResultSet) -> list[int]:
        """The numbers of a set shown earlier that an exclusion leaves out now."""
        return self._left_out_of(result_set, range(1, len(result_set.items) + 1))

    def vector_store(self) -> Any:
        """The active index's vectors, for reading; None before there are any."""
        return self._active_store()

    def name_of(self, result_set: ResultSet) -> str:
        """What a list is called where its number is not shown: "R2 without pdfs" -> "bayes notes without pdfs"."""
        with self._lock:
            sets = {s.handle: s for s in self._result_sets}

        def named(made: ResultSet, depth: int = 0) -> str:
            text = made.derivation or made.search_text
            if made.parent is None or depth > 5:
                return text
            return re.sub(rf"\b{made.parent}\b", lambda _: named(sets[made.parent], depth + 1) if made.parent in sets else "earlier results", text)
        return named(result_set)

    def is_waiting(self, result_set: ResultSet) -> bool:
        """Whether this search's question is the one an answer would go to."""
        with self._lock:
            return self._pending is not None and self._pending.handle == result_set.handle

    def needs_files(self, text: str) -> bool:
        """Whether an instruction names its files only by pointing ("these", "it", "1-3"), so what it acts on depends
        on the lists on screen. False when it gives paths or describes the files itself."""
        from syami.application.session.router import refers_back
        from syami.application.tasks.syntax import ParsedTask, ScopedTask, parse_scoped, parse_task, task_body

        from syami.application.tasks.syntax import renames_a_set

        text = self.plain(text)
        if self._PRONOUN.match(task_body(text)):
            return True
        if renames_a_set(text) is not None:
            return False
        places = self._places()
        if parse_scoped(text, places) is not None or places.roots and isinstance(parse_scoped(f'{task_body(text)} to "{places.roots[0]}"', places), ScopedTask):
            return False  # it says which files, or what is wrong with it does not depend on them
        parsed = parse_task(text, self._places())
        if isinstance(parsed, ParsedTask):
            return parsed.reference is not None and not parsed.paths
        return refers_back(task_body(text))  # incomplete ("move these"): what is missing is asked after the files are known

    def about_one_file(self, text: str) -> bool:
        """"rename it to ...", "move this file to ...": the file just looked at or changed, not a list."""
        from syami.application.tasks.syntax import task_body

        match = self._PRONOUN.match(task_body(text))
        return match is not None and match.group("folder") is None

    def about_path(self, text: str, path: str) -> str:
        """`text` with its "it" or "this file" written as `path`."""
        from syami.application.tasks.syntax import task_body

        body = task_body(text)
        match = self._PRONOUN.match(body)
        return text if match is None else f'{match.group("verb")} "{path}"{body[match.end():]}'

    def says_where(self, text: str) -> bool:
        """Whether an instruction describes its files and the place they are in ("move all PDFs in Inbox to ...")."""
        from syami.application.tasks.syntax import ScopedTask, parse_scoped

        scoped = parse_scoped(text, self._places())
        return isinstance(scoped, ScopedTask) and scoped.stated

    def again(self, result_set: ResultSet, text: str) -> Outcome:
        """The search or list `result_set` came from, in the same place, with other words."""
        with self._again(result_set):
            return self.handle(Request(RequestKind.SEARCH, Source.COMMAND, text, search_text=text, everywhere=result_set.everywhere))

    def leave_out(self, pending, paths: Sequence[str]) -> Outcome:
        """The same plan without these files: a new preview, which needs its own yes. An empty list puts all back."""
        preview = self.tasks.preview(replace(pending.spec, without=tuple(paths)))
        with self._lock:
            self._confirm = ("task", preview) if preview.preview.approvable else None
        return TaskPreviewOutcome(preview)

    def approve_task(self, pending) -> Outcome:
        """The user's yes to this one preview, wherever the conversation went since. It is revalidated like any
        approval: a plan that no longer matches the disk runs nothing and comes back as a new preview."""
        with self._lock:
            self._task_question = self._paused_question = self._paused_confirm = None
            self._confirm = ("task", pending)
        return self.handle(Request(RequestKind.APPROVE, Source.COMMAND, "yes"))

    # --- commands --------------------------------------------------------------------------------

    def _command(self, name: str, args: tuple[str, ...], raw: str = "", *, allow_fallback: bool = True) -> Outcome:
        if name == "help":
            return Message("help")
        if name == "resume_task":
            with self._lock:
                paused_confirm, self._paused_confirm = self._paused_confirm, None
                paused_question, self._paused_question = self._paused_question, None
            if paused_question is not None:
                with self._lock:
                    self._task_question = paused_question
                return TaskQuestionOutcome(paused_question)
            if paused_confirm is not None and paused_confirm[0] == "task":
                fresh = self.tasks.preview(paused_confirm[1].spec)
                with self._lock:
                    self._confirm = ("task", fresh) if fresh.preview.approvable else None
                return TaskPreviewOutcome(fresh, read_as="resumed pending task")
            return Message("task_help", {"message": "There's no paused task to resume."})
        if name == "memory":
            return self._memory(args)
        if name == "personality":
            return self._personality_request(raw)
        if name == "prefer_llm" and len(args) == 2:  # M6: the model read a style instruction (checked values)
            from syami.application.preferences import _CORRECTION, _PERSIST, Instruction

            return self._apply_instructions([Instruction(args[0], args[1], _PERSIST.search(raw) is not None,
                                                         _CORRECTION.match(raw) is not None)])
        if name == "prefer":
            return self._prefer(raw)
        if name == "quit":
            return Quit()
        if name == "clear":
            return Message("clear")
        if name == "status":
            from syami.application.documents.activity import long_reading

            return StatusOutcome(index_status(self.db_path), self._lane.snapshot() if self._lane else None,
                                 self._embedding_state, self.embedding_source, self._llm_status(),
                                 self._storage_status(), indexing_elsewhere=self.observing,
                                 reading=long_reading() if self._lane and not self.observing else None)
        if name == "broader":
            return self._broader()
        if name in ("more", "next", "previous"):
            return self._turn_page(name)
        if name in ("details", "open", "explorer"):
            if not args:
                return Message("usage", {"command": name}, error=True)
            return self._reference((name, " ".join(args)))
        if name == "list":
            return self._list(" ".join(args))
        if name == "filter":
            if not args:
                return Message("usage", {"command": "filter"}, error=True)
            handle = args[0] if re.fullmatch(r"[Rr]\d+", args[0]) else ""
            what = " ".join(args[1:] if handle else args)
            return self._reference(("filter", what, handle))
        if name == "history":
            return self._history(args)
        if name == "visual":
            if not args:
                return Message("usage", {"command": "visual"}, error=True)
            return self._visual_search(" ".join(args))
        if name in ("duplicates", "cleanup"):
            text = " ".join(args)
            return self._duplicates(text) if name == "duplicates" else self._cleanup(text)
        if name in ("mkdir", "copy", "move", "rename", "recycle", "delete", "undo", "finish", "sort", "gather"):
            from syami.application.tasks.syntax import TaskParseError, from_slash

            parsed = from_slash(name, args, raw, self._places())
            if parsed is None or isinstance(parsed, TaskParseError):
                message = parsed.message if isinstance(parsed, TaskParseError) else "Not a task."
                return Message("task_help", {"message": message})
            return self._task_preview(parsed, raw)
        if name == "folders":
            return self._folders(args)
        if name == "contents":
            return self._contents(" ".join(args), raw_text=raw if allow_fallback else "")
        if name == "workspaces":
            return self._workspaces(args)
        if name == "search":
            everywhere = bool(args) and args[0].lower() == "all"
            text = " ".join(args[1:] if everywhere else args).strip()
            if not text:
                return Message("usage", {"command": "search"}, error=True)
            with self._lock:
                self._pending = None
            return self._run_search(text, {}, False, None, everywhere=everywhere)
        if name == "exclude":
            return self._exclude(args)
        if name == "models":
            return self._models_command(args)
        if name == "llm":
            return self._llm_command(args)
        if name == "scan":
            if not list_folders(self.db_path):
                return Message("no_folders")
            if self._lane is None:
                return Message("background_off", error=True)
            if self.observing:
                self._request_rescan()
                return Message("indexing_elsewhere")
            self._lane.resume()
            self._lane.trigger()
            return Message("scan_started")
        if name in ("pause", "resume"):
            if self._lane is None:
                return Message("background_off", error=True)
            if self.observing:
                return Message("indexing_elsewhere")
            (self._lane.pause if name == "pause" else self._lane.resume)()
            return Message(f"background_{name}d")
        if name == "plan":  # a page in the window, questions in the command line; here neither can be shown
            return Message("plan_not_here", error=True)
        return Message("unknown_command", {"command": name}, error=True)

    def _folders(self, args: tuple[str, ...]) -> Outcome:
        """The active workspace's folders (D-094). The first folder added without any workspace creates
        one, "My folders"."""
        if args and args[0].lower() == "tree":
            return self._folder_tree(" ".join(args[1:]).strip())
        active = self._about()
        if not args or args[0].lower() == "list":
            return FoldersOutcome(tuple(ws.root_folders(self.db_path, active)) if active is not None else ())
        action, target = args[0].lower(), " ".join(args[1:])
        try:
            if action == "add":
                if active is None:
                    active = ws.create_workspace(self.db_path, ws.MIGRATED_NAME)
                    self._open_workspace(active)
                with self._exclusive():
                    root, replaced = ws.add_root(self.db_path, active, target)
                    ws.sync_scan_scopes(self.db_path, self._active_store_if_loaded())
                self._rescan()
                active = ws.find_workspace(self.db_path, active.name)
                folder = next(f for f in ws.root_folders(self.db_path, active) if f.key == root.key)
                return FolderAdded(folder, self._lane is not None, active.name, tuple(r.path for r in replaced))
            if action in ("remove", "rm", "delete"):
                if active is None:
                    return Message("no_folders")
                folder = next(f for f in ws.root_folders(self.db_path, active)
                              if f.key == ws.find_root(active, target).key)
                with self._exclusive():
                    ws.remove_root(self.db_path, active, target)
                    store, defer = self._removal_store()
                    changes = ws.sync_scan_scopes(self.db_path, store, defer_vectors=defer)
                self._rescan()  # deletes the index data of files only this folder's workspace included
                return FolderRemoved(FolderRemoval(folder, changes.documents_removed, changes.pending_vector_cleanup))
        except (FolderError, ws.WorkspaceError) as error:
            return Message("folder_error", {"reason": str(error)}, error=True)
        return Message("usage", {"command": "folders"}, error=True)

    # --- workspaces for the interface: onboarding and the picker (D-094) ----------------------------

    @contextmanager
    def meaning(self, workspace: Any):
        """For one command: `workspace` is the one it is about, without opening it (Settings shows them all)."""
        self._meant = workspace
        try:
            yield
        finally:
            self._meant = None

    def _about(self) -> Any:
        return self._meant if self._meant is not None else self.active_workspace()

    def active_workspace(self) -> Any:
        """The workspace open in this session: the one its user chose, whatever another window opens meanwhile. The
        remembered one (the last chosen anywhere) when the session starts, when it had none, or when another window
        removed the one open here, which is said."""
        with self._lock:
            chosen = self._workspace
        if chosen is not None:
            for workspace in ws.list_workspaces(self.db_path):
                if workspace.key == chosen.key:
                    return workspace
        found = ws.active_workspace(self.db_path)
        with self._lock:
            if self._workspace is not chosen:
                return self._workspace  # chosen on another thread meanwhile
            self._workspace = found
            if chosen is not None:
                self._notices.append(Message("workspace_gone", {"name": chosen.name, "now": found.name}) if found
                                     else Message("no_folders"))
        return found

    def _open_workspace(self, workspace: Any) -> None:
        with self._lock:
            self._workspace = workspace
        ws.set_active(self.db_path, workspace)  # remembered: the next session starts there

    def workspace_summaries(self) -> tuple[WorkspaceSummary, ...]:
        return self._summaries()

    def active_summary(self) -> WorkspaceSummary | None:
        return next((s for s in self._summaries() if s.active), None)

    def pending_work(self) -> int | None:
        """Files waiting to be read (0: nothing pending). None: a folder's first look through has not reached its end
        yet (or a look resumed after a break is unfinished), so nobody knows yet how many files there are (D-121: a
        scan that had started but found nothing yet used to count as "nothing pending")."""
        status = index_status(self.db_path)
        if any(folder.last_full_check_at is None or folder.folders_to_list for folder in status.folders):
            return None
        return status.queued

    def workspace_start(self, restored: bool, workspace: Any = None) -> WorkspaceStart | None:
        """What the session's start-up lines say about the active workspace (D-121) or this one, or None without one."""
        from syami.application.status import workspace_progress

        found = workspace or self.active_workspace()
        return WorkspaceStart(found, restored, workspace_progress(self.db_path, found), self.observing) if found is not None else None

    @property
    def indexing(self) -> bool:
        return bool(self._lane is not None and self._lane.busy)

    def check_folder(self, path: str) -> tuple[str | None, str | None]:
        """(the folder as spelled on disk, None) if it can be indexed, else (None, the reason)."""
        try:
            root = ws.validate_root(self.db_path, path)
        except ws.WorkspaceError as error:
            return None, str(error)
        return root.path, None

    def check_left_out(self, path: str, roots: list[str]) -> tuple[str | None, str | None]:
        """(the file or folder as spelled on disk, None) if it can be left out of a workspace covering `roots`, else
        (None, the reason)."""
        try:
            return ws.validate_left_out(path, roots)[1], None
        except ws.WorkspaceError as error:
            return None, str(error)

    def create_workspace(self, name: str, paths: tuple[str, ...] | list[str],
                         left_out: tuple[str, ...] | list[str] = ()) -> Outcome:
        """Create a workspace with its folders and what is left out of them, make it active and start indexing it."""
        try:
            created = ws.create_workspace(self.db_path, name, paths, left_out)
        except ws.WorkspaceError as error:
            return Message("workspace_error", {"reason": str(error)}, error=True)
        self._open_workspace(created)
        with self._exclusive():
            ws.sync_scan_scopes(self.db_path, self._active_store_if_loaded())
        self._rescan()
        return WorkspacesOutcome(self._summaries(), "created", created.name)

    def _summaries(self) -> tuple[WorkspaceSummary, ...]:
        active = self.active_workspace()
        return tuple(WorkspaceSummary(w, ws.workspace_document_count(self.db_path, w),
                                      active is not None and w.id == active.id)
                     for w in ws.list_workspaces(self.db_path))

    def _workspace_breakdown(self, workspace: Any) -> tuple[tuple[tuple[str, int], ...], tuple[str, ...], frozenset[str]]:
        """Grounded extension counts from SQLite, immediate subfolder names on disk, and which of those are left
        out of the workspace."""
        from syami.infrastructure.database.db import get_connection

        exts: tuple[tuple[str, int], ...] = ()
        conn = get_connection(self.db_path)
        try:
            predicate = ws.workspace_predicate(conn, workspace)
            rows = conn.execute(
                f"""SELECT LOWER(COALESCE(NULLIF(extension, ''), '(no ext)')) AS ext, COUNT(*) AS cnt
                    FROM documents
                    WHERE deleted_at IS NULL AND ({predicate.sql})
                    GROUP BY ext ORDER BY cnt DESC, ext ASC LIMIT 12""",
                predicate.params,
            ).fetchall()
            exts = tuple((str(r["ext"]), int(r["cnt"])) for r in rows)
        finally:
            conn.close()
        subs: list[str] = []
        seen: set[str] = set()
        policy = exclusions.ExclusionPolicy(self.db_path, workspace_id=workspace.id)
        included: set[str] = set()  # a name can stand for folders under several roots: marked only if all are left out
        for root in workspace.roots:
            try:
                for entry in sorted(os.scandir(root.path), key=lambda e: e.name.casefold()):
                    if entry.is_dir(follow_symlinks=False) and not entry.is_junction() and not entry.name.startswith("."):
                        key = entry.name.casefold()
                        if policy.left_out(entry.path, True) is None:
                            included.add(key)
                        if key not in seen:
                            seen.add(key)
                            subs.append(entry.name)
            except OSError:
                continue
        return exts, tuple(subs), frozenset(name for name in subs if name.casefold() not in included)

    def _workspaces(self, args: tuple[str, ...]) -> Outcome:
        """`/workspaces [list | use <name> | new <name> | info [<name>] | rename <new name> | remove <name>]`."""
        action = args[0].lower() if args else "list"
        rest = " ".join(args[1:]).strip()
        try:
            if action == "list":
                return WorkspacesOutcome(self._summaries())
            if action in ("use", "switch", "open"):
                target = ws.find_workspace(self.db_path, rest)
                self._open_workspace(target)  # background indexing carries on untouched
                return WorkspacesOutcome(self._summaries(), "switched", target.name)
            if action in ("new", "create", "add"):
                created = ws.create_workspace(self.db_path, rest)
                self._open_workspace(created)
                return WorkspacesOutcome(self._summaries(), "created", created.name)
            if action == "rename":
                active = self._about()
                if active is None:
                    return Message("no_workspaces")
                renamed = ws.rename_workspace(self.db_path, active, rest)
                return WorkspacesOutcome(self._summaries(), "renamed", renamed.name)
            if action in ("info", "show"):
                target = ws.find_workspace(self.db_path, rest) if rest else self.active_workspace()
                if target is None:
                    return Message("no_workspaces")
                summary = next(s for s in self._summaries() if s.workspace.id == target.id)
                own = tuple(r for r in exclusions.exclusion_rules(self.db_path) if r.get("workspace_id") == target.id)
                exts, subs, left_out = self._workspace_breakdown(target)
                return WorkspaceInfo(summary, tuple(ws.root_folders(self.db_path, target)), own,
                                     bool(self._lane is not None and self._lane.busy), exts, subs, left_out)
            if action in ("remove", "delete", "rm") and rest:
                target = ws.find_workspace(self.db_path, rest)
                with self._lock:
                    self._confirm = ("remove_workspace", target)
                rules = sum(r.get("workspace_id") == target.id for r in exclusions.exclusion_rules(self.db_path))
                return RemoveWorkspacePreview(target, ws.workspace_document_count(self.db_path, target), rules)
        except ws.WorkspaceError as error:
            return Message("workspace_error", {"reason": str(error)}, error=True)
        return Message("usage", {"command": "workspaces"}, error=True)

    def _exclude(self, args: tuple[str, ...]) -> Outcome:
        if not args or args[0].lower() == "list":
            return ExclusionsOutcome(tuple(exclusions.exclusion_rules(self.db_path)))
        action, rest = args[0].lower(), args[1:]
        try:
            if action == "add" and rest:
                # `-w` (or --workspace): only the active workspace; otherwise every workspace (D-094).
                here = rest[0].lower() in ("-w", "--workspace", "--here")
                workspace_id = None
                if here:
                    active = self._about()
                    if active is None:
                        return Message("no_workspaces")
                    workspace_id, rest = active.id, rest[1:]
                with self._exclusive():
                    rule = exclusions.add_user_exclusion(self.db_path, " ".join(rest), workspace_id)
                self._rescan()
                return ExclusionsOutcome(tuple(exclusions.exclusion_rules(self.db_path)), changed=rule)
            if action in ("remove", "rm", "delete") and len(rest) == 1:
                with self._exclusive():
                    exclusions.remove_user_exclusion(self.db_path, rest[0])
                self._rescan()
                return ExclusionsOutcome(tuple(exclusions.exclusion_rules(self.db_path)), removed=rest[0])
            if action in ("on", "off") and len(rest) == 1:
                with self._exclusive():
                    exclusions.set_default_rule_enabled(self.db_path, rest[0], action == "on")
                self._rescan()
                rules = tuple(exclusions.exclusion_rules(self.db_path))
                return ExclusionsOutcome(rules, changed=next(r for r in rules if r["id"] == rest[0]))
            if action == "why" and rest:
                return self._why(" ".join(rest))
        except exclusions.ExclusionError as error:
            return Message("exclusion_error", {"reason": str(error)}, error=True)
        except KeyError:
            return Message("exclusion_error", {"reason": f"There is no default rule '{rest[0]}'. /exclude lists them."},
                           error=True)
        return Message("usage", {"command": "exclude"}, error=True)

    def _why(self, text: str) -> Outcome:
        """Whether a path is left out, by which rule and why (D-094)."""
        path = os.path.abspath(os.path.expanduser(text.strip().strip('"')))
        # Every workspace's view, then the active workspace's: an exclusion of its own may leave out a file that
        # another workspace still needs.
        policies = (exclusions.ExclusionPolicy(self.db_path), self._active_policy())
        is_directory = os.path.isdir(path)
        rule = policies[0].mandatory_rule(path) if is_directory else None
        current = path
        while rule is None:
            rule = next(filter(None, (p.matching_rule(current, is_directory if current == path else True)
                                      for p in policies)), None)
            parent = os.path.dirname(current)
            if rule is not None or parent == current:
                break
            current = parent
        if rule is None:
            return Message("exclusion_why_none", {"path": path})
        described = next((r for r in exclusions.exclusion_rules(self.db_path) if r["id"] == rule), None)
        return Message("exclusion_why", {"path": path, "rule": rule, "tier": (described or {}).get("tier", ""),
                                         "reason": (described or {}).get("description", ""),
                                         "pattern": ", ".join((described or {}).get("patterns", [])),
                                         "via": current if current != path else None})

    # --- the language model (D-072, D-074) ----------------------------------------------------------

    def _storage_status(self):
        from syami.application.status import storage_status

        try:
            return storage_status(self.db_path)
        except Exception as error:  # status must never break /status
            logger.warning("Storage status unavailable (%s).", type(error).__name__)
            return None

    def _llm_status(self):
        try:
            return self.llm.status()
        except Exception as error:  # status must never break /status
            logger.warning("LLM status unavailable (%s).", type(error).__name__)
            return None

    def _llm_command(self, args: tuple[str, ...]) -> Outcome:
        """`/llm [status | on | off | test | unload]`."""
        from syami.application.llm.runtime import LLMUnavailable

        action = args[0].lower() if args else "status"
        runtime = self.llm
        if action == "status":
            usage = getattr(runtime, "usage", lambda: {})()
            return LLMOutcome(runtime.status(), usage=tuple(sorted((k, n, t) for k, (n, t) in usage.items())))
        if action == "on":
            if runtime.low_memory_machine() and not runtime.enabled():
                with self._lock:
                    self._confirm = ("llm_on", None)
                installation = None
                try:
                    from syami.application.llm.runtime import store_installation

                    installation = store_installation()
                except Exception:
                    pass
                memory = runtime.machine_memory()
                return LLMEnablePreview(installation.memory_mb if installation else 3000,
                                        (memory.total_bytes / 2**30) if memory else 0.0)
            runtime.set_enabled(True)
            return LLMOutcome(runtime.status(), "on")
        if action == "off":
            runtime.set_enabled(False)
            return LLMOutcome(runtime.status(), "off")
        if action == "unload":
            runtime.unload()
            return LLMOutcome(runtime.status(), "unloaded")
        if action == "test":
            try:
                return LLMTestOutcome(runtime.self_test())
            except LLMUnavailable as error:
                return LLMOutcome(runtime.status(), None, error.reason)
        return Message("usage", {"command": "llm"}, error=True)

    # --- models (D-065, D-089) ---------------------------------------------------------------------

    def _manager(self):
        if self._models is None:
            from syami.application.models.manager import ModelManager

            self._models = ModelManager()
        return self._models

    def _models_command(self, args: tuple[str, ...]) -> Outcome:
        from syami.application.models.manager import ModelManagerError

        action = args[0].lower() if args else "list"
        rest = args[1:]
        try:
            manager = self._manager()
            if action in ("list", "details"):
                return ModelsOutcome(tuple(manager.models()), action == "details")
            if action == "install":
                from syami.application.models.installer import pack_name, plan_install

                pack = pack_name(rest[0]) if rest else None
                if pack is None:
                    return Message("model_error", {"reason": "Say what to install: /models install language (the local "
                                                             "language model) or /models install visual (visual "
                                                             "search)."}, error=True)
                install = plan_install(manager, pack)
                if install.nothing_to_do:
                    return ModelsInstalled(pack, ())
                with self._lock:
                    self._confirm = ("install", install)
                return InstallPreview(install)
            if action == "import" and rest:
                plan = manager.plan_import(rest[0], " ".join(rest[1:]) or None)
                with self._lock:
                    self._confirm = ("import", plan)
                return ImportPreview(plan)
            if action == "verify":
                targets = [rest[0]] if rest else [i.entry.id for i in manager.models() if i.installed]
                if not targets:
                    return Message("models_none_installed")
                results = [manager.verify(t, self.progress) for t in targets]
                return ModelVerified(results[0][0], results[0][1]) if len(results) == 1 else ModelsOutcome(
                    tuple(manager.models()), True)
            if action in ("remove", "rm", "delete") and rest:
                entry = manager.entry(rest[0])
                if manager.store.installed(entry) is None:
                    return Message("model_error", {"reason": f"{entry.name} is not installed in Syami's store."},
                                   error=True)
                with self._lock:
                    self._confirm = ("remove_model", entry)
                return RemovePreview(entry)
        except ModelManagerError as error:
            return Message("model_error", {"reason": str(error)}, error=True)
        return Message("usage", {"command": "models"}, error=True)

    def install_pack(self, pack: str, progress: Any) -> Outcome:
        """Install a pack beside the conversation (the Desktop's button): the plan, download and checks of
        `/models install`. `progress` is also called with (0, 0, "") when the check that it works begins."""
        from syami.application.models.installer import plan_install
        from syami.application.models.manager import ModelManagerError

        try:
            plan = plan_install(self._manager(), pack)
        except ModelManagerError as error:
            return Message("model_error", {"reason": str(error)}, error=True)
        return self._install(plan, progress)

    def _install(self, plan, progress: Any = None) -> Outcome:
        if not self._installing.acquire(blocking=False):
            return Message("model_error", {"reason": "A model is already being installed. Wait until it is done."}, error=True)
        try:
            return self._install_now(plan, progress)
        finally:
            self._installing.release()

    def _install_now(self, plan, progress: Any) -> Outcome:
        """Download, verify and import a pack (D-129), then check that it works."""
        from syami.application.models.installer import InstallIncomplete, run_install
        from syami.application.models.manager import ModelManagerError

        manager = self._manager()
        manager._cancel.clear()
        try:
            if plan.pack == "language" and self.llm is not None:
                self.llm.unload()  # a damaged engine can't be replaced while it runs
            installed = run_install(manager, plan, progress or self.progress, manager._cancel)
        except InstallIncomplete as error:
            return ModelsInstalled(plan.pack, tuple(error.installed), None, "",
                                   tuple(s.entry for s in plan.steps if s.how == "installed"),
                                   tuple(error.failed), error.cancelled)
        except ModelManagerError as error:
            return Message("model_error", {"reason": str(error)}, error=True)
        if progress is not None:
            progress(0, 0, "")
        healthy, note = self._health(plan.pack)
        return ModelsInstalled(plan.pack, tuple(installed), healthy, note)

    def _health(self, pack: str) -> tuple[bool | None, str]:
        """A real check that an installed pack works: the language model answers its self-test; the visual model
        loads and encodes a phrase; the search model loads from Syami's store, offline, and embeds a phrase."""
        try:
            if pack == "search":
                from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

                SentenceTransformerEmbedder().embed_text("check")
                return True, ""
            if pack == "language":
                runtime = self.llm
                if runtime is None:
                    return None, "the language model is not part of this session"
                runtime.self_test()
                return True, ""
            from syami.infrastructure.vision.encoder import ClipEncoder, model_folder

            folder = model_folder()
            if folder is None:
                return False, "the visual model is not where Syami expects it"
            ClipEncoder(folder).encode_text(["a photo of a beach"])
            return True, ""
        except Exception as error:  # reported, never raised: the install itself succeeded
            reason = getattr(error, "reason", None) or str(error) or type(error).__name__
            return False, str(reason)

    def _confirmation(self, approved: bool) -> Outcome:
        with self._lock:
            pending, self._confirm = self._confirm, None
        if pending is None:
            return Message("nothing_to_confirm" if approved else "not_done", error=approved)
        action, payload = pending
        if not approved:
            return Message("not_done")
        if action == "task":
            return self._run_task(payload)
        if action == "personality_save":
            from syami.application import preferences

            try:
                preferences.save_personality(payload)
            except preferences.PreferenceError as error:
                return Message("memory_error", {"message": str(error)}, error=True)
            return PersonalityOutcome("saved", payload, "Memory updated: this is now your default personality. "
                                      "\"Use my usual personality\" brings it back; /memory forget personality "
                                      "removes it.")
        if action == "memory_clear":
            from syami.application import preferences

            try:
                memory = preferences.clear()
            except preferences.PreferenceError as error:
                return Message("memory_error", {"message": str(error)}, error=True)
            with self._lock:
                self._session_style.clear()
                session = dict(self._session_style)
            return MemoryOutcome(memory, session, "Memory cleared: every preference was removed.")
        if action == "show_external":
            return self._show_external(payload)
        if action == "install":
            return self._install(payload)
        if action == "open_risky":
            reference, path, file_id = payload
            if not self._same_document(path, file_id):  # rechecked: never open a file swapped in meanwhile
                return OpenOutcome("open", reference, path, "blocked",
                                   reason="it changed since the warning (moved or replaced)")
            from syami.application.open_policy import classify

            decision = classify(path)  # rechecked too: a download mark may have appeared or become unreadable
            if decision.category != "risky":
                return OpenOutcome("open", reference, path, "blocked", extension=decision.extension,
                                   reason=decision.reason or "it changed since the warning")
            return self._open_now(reference, path, "risky", decision.extension)
        from syami.application.models.manager import ModelManagerError

        try:
            if action == "import":
                installed = self._manager().run_import(payload, self.progress)
                return ModelImported(payload.entry, installed)
            if action == "remove_model":
                return ModelRemoved(self._manager().remove(payload.id))
            if action == "llm_on":
                self.llm.set_enabled(True)
                return LLMOutcome(self.llm.status(), "on")
            if action == "remove_workspace":
                with self._lock:
                    if self._workspace is not None and self._workspace.key == payload.key:
                        self._workspace = None  # by this session's own user: nothing to announce
                with self._exclusive():
                    ws.remove_workspace(self.db_path, payload)
                    store, defer = self._removal_store()
                    changes = ws.sync_scan_scopes(self.db_path, store, defer_vectors=defer)
                self._rescan()  # deletes the index data of files only this workspace included
                logger.info("Workspace removed; %d files no other workspace covers were removed from the index.",
                            changes.documents_removed)
                return WorkspacesOutcome(self._summaries(), "removed", payload.name)
        except ws.WorkspaceError as error:
            return Message("workspace_error", {"reason": str(error)}, error=True)
        except ModelManagerError as error:
            if "cancelled" in str(error).lower():
                return Message("model_cancelled")
            return Message("model_error", {"reason": str(error)}, error=True)
        return Message("not_supported", {"kind": action}, error=True)

    def _clean_interrupted_imports(self) -> None:
        try:
            from syami.infrastructure.models.store import ModelStore

            ModelStore().clean_staging()
        except Exception as error:
            logger.warning("Could not clean interrupted model imports (%s).", type(error).__name__)

    # --- background --------------------------------------------------------------------------------

    @property
    def is_index_owner(self) -> bool:
        """True if this session owns the data folder's index (G1.1)."""
        return self._ownership is not None and self._ownership.owned_by(self)

    @property
    def observing(self) -> bool:
        """An interactive session while another Syami process owns the index: it searches and records changes in
        SQLite, and leaves every LanceDB write and every scan to the owner."""
        return self._background and self._started and not self.is_index_owner

    def _watch_ownership(self) -> None:
        """Observer: try the index lock every `owner_retry_seconds` and take over when it frees (the other
        window closed or ended). Owner: pick up observers' rescan requests."""
        while not self._stopping.wait(self._owner_retry):
            try:
                if not self.is_index_owner:
                    owner_since = time.time()
                    if self._ownership is not None and self._ownership.try_acquire(self):
                        logger.info("The index lock is free; this session is now the indexing owner.")
                        self.notice(Message("indexing_taken_over"))
                        self.recover_tasks()  # the previous owner may have been killed, also during a file task
                        self.recover_index(owner_since)  # (G1.4)
                        if self._lane is not None:
                            self._lane.start(run_now=True)
                elif self._take_rescan_request() and self._lane is not None:
                    self._lane.trigger()
            except Exception as error:  # the watch must outlive a transient database error
                logger.warning("Index ownership check failed (%s).", type(error).__name__)

    def _request_rescan(self) -> None:
        """Ask the owning process for a cycle (it checks every `owner_retry_seconds`)."""
        import time

        from syami.infrastructure.database.db import get_connection

        connection = get_connection(self.db_path)
        try:
            connection.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('rescan_requested', ?)",
                               (str(time.time()),))
            connection.commit()
        finally:
            connection.close()

    def _take_rescan_request(self) -> bool:
        from syami.infrastructure.database.db import get_connection

        connection = get_connection(self.db_path)
        try:
            taken = connection.execute("DELETE FROM meta WHERE key = 'rescan_requested'").rowcount
            connection.commit()
            return bool(taken)
        finally:
            connection.close()

    def _exclusive(self):
        return self._lane.exclusive() if self._lane is not None else nullcontext()

    def _rescan(self) -> None:
        if self.observing:
            self._request_rescan()
        elif self._lane is not None:
            self._lane.trigger()

    def _removal_store(self) -> tuple[Any, bool]:
        """The store for removing a folder's or workspace's rows, and whether to defer the vectors to the owner."""
        if self.observing:
            return None, True
        return self._active_store(), False

    def _active_store_if_loaded(self):
        """The vector store, for a change that can delete nothing (adding a folder): no LanceDB load."""
        return self._store_option if self._store_option is not _REGISTRY else None

    def _active_store(self):
        if self._store_option is not _REGISTRY:
            return self._store_option
        from syami.application.index_registry import active_store

        return active_store(self.db_path)

    def _make_cycle(self):
        from syami.application.documents.scheduler import DocumentProcessingScheduler

        if self._embedder is None:
            self._embedder = _default_embedder()
        # The cycle is the scheduler's fair loop (S6): reading what is already found and sweeping the folders
        # take turns in short slices, and an interrupted sweep resumes where it stopped, so a short session
        # still makes progress on both.
        from syami.infrastructure.embedding.background import BackgroundEmbedder
        from syami.infrastructure.runtime import pace

        # Reading computes in a process of its own, so it holds up neither the window nor a search.
        helper = BackgroundEmbedder(self._embedder) if getattr(self._embedder, "is_installed_model", False) else None
        self._helper = helper
        kwargs: dict[str, Any] = {"db_path": self.db_path, "embedder": helper or self._embedder,
                                  # visual search grows while documents are read, not after all of them
                                  "interim_work": self._encode_images, "stopping": self._put_file_down}
        if self._store_option is not _REGISTRY:
            kwargs["vector_store"] = self._store_option
        scheduler = DocumentProcessingScheduler(**kwargs)

        def cycle(checkpoint):
            if not self.is_index_owner:  # never index without the lock (G1.1)
                return {"observer": True}
            # Heal any workspace change interrupted before its scanned folders were updated (D-094).
            try:
                ws.sync_scan_scopes(self.db_path, None, remove=False)
            except Exception as error:
                logger.warning("Updating the scanned folders failed (%s); retried next cycle.", type(error).__name__)
            exclusions.apply_recorded_rules(self.db_path)  # rules an earlier version saved, before any reading
            lane = self._lane
            try:
                result = scheduler.run_cycle(checkpoint, will_yield=getattr(lane, "will_yield", None))
                if not result.get("stopped"):
                    self._encode_images(lambda: checkpoint("images"))
            finally:
                if helper is not None:
                    helper.close()  # its memory is free again until there is something to read
            if result.get("stopped") == "maintain" and lane is not None and not self._stopping.is_set():
                lane.trigger()  # an index build put a file down for a change: it goes on right after
            elif self.pending_work() == 0:
                pace.boost(False)  # "Speed up now" was for this reading
            return result

        return cycle

    def _put_file_down(self) -> bool:
        """Whether the file being read in the background is put down (it stays due): Syami is closing, or a change
        the user approved is waiting for it."""
        wanted = getattr(self._lane, "wanted", None)
        return self._stopping.is_set() or (wanted is not None and wanted())

    def _after_cycle(self) -> None:
        from syami.application.folders import purge_removed_folders

        purge_removed_folders(self.db_path)
        if self._background and not self._stopping.is_set() and not self._llm_warmed_started:
            if self.pending_work() == 0 and self.llm.usable() and not self.llm.low_memory_machine():
                self._llm_warmed_started = True
                threading.Thread(target=self.llm.warm_up_background, name="SyamiLLMWarmUp", daemon=True).start()

    def _warm_up(self) -> None:
        """Load the search stack and the embedding model in the background (D-089)."""
        from syami.infrastructure.embedding.embedder import EmbeddingModelUnavailable

        self._embedding_state = ModelState.LOADING
        try:
            from syami.application.index_registry import ensure_registry

            if not self.observing:  # registering the index folder is the owner's (G1.1)
                ensure_registry(self.db_path)
            self._embedder.embed_query("warm up")
            self._embedding_state = ModelState.READY
        except EmbeddingModelUnavailable:
            self._embedding_state = ModelState.MISSING
            self.notice(Message("embedding_missing"))
        except Exception as error:
            self._embedding_state = ModelState.FAILED
            logger.warning("Model warm-up failed (%s).", type(error).__name__)
            self.notice(Message("embedding_failed"))

    def notice(self, message: Message) -> None:
        """Said before the next prompt, or in the window's chat."""
        with self._lock:
            self._notices.append(message)


def moved_file(report) -> str | None:
    """Where the one file a finished move or rename was about is now; None for any other change."""
    from syami.domain.tasks import OperationKind, OpState, TaskType

    moves = [r for r in report.results if r.kind is OperationKind.MOVE]
    one = len(moves) == 1 and moves[0].state is OpState.DONE and report.task_type in (TaskType.MOVE, TaskType.RENAME)
    return moves[0].destination if one else None


def _key(path: str) -> str:
    from syami.application.folders import folder_key

    return folder_key(path)


_NOT_AN_ANSWER = object()
OFF_TOPIC_TEASE = 3  # M6: off-topic turns in a row before the redirect teases lightly (the approved plan)
_FILE_REQUESTS = (RequestKind.SEARCH, RequestKind.TASK, RequestKind.REFERENCE_ACTION, RequestKind.ANSWER,
                  RequestKind.APPROVE)
_FILLER_WORDS = re.compile(r"\b(?:maybe|perhaps|guess|think|let'?s|lets|say|call|how about|um+|hm+|uh|probably|"
                           r"i'?d|like|please|just|name them|wala|wali|karo|kar do|do it)\b", re.I)


def _plain_answer(question, reply: str, result) -> bool:
    """The deterministic reading is enough: a choice it could pick, or a short free-text answer with no filler
    words (which would otherwise become part of a name, prefix or folder)."""
    from syami.application.tasks.clarify import TaskQuestion

    if question.slot.options:
        return not (isinstance(result, TaskQuestion) and result.problem)
    if question.slot.name == "dest" and re.search(r"\bfolder\s+(?:called|named)\s+\S", reply, re.I):
        return True  # "a new folder called AP" says it all
    return len(reply.split()) <= 3 and _FILLER_WORDS.search(reply) is None


def _maybe_answer(text: str) -> bool:
    """A reply that could be an informal answer to the pending task question (the model decides): not a command,
    a yes or no, a cancel, or a new file operation."""
    from syami.application.session.router import task_word

    stripped = text.strip()
    if not stripped or stripped.startswith("/"):
        return False
    if stripped.lower().rstrip(".!") in ("yes", "y", "no", "n", "cancel", "never mind", "nevermind", "stop",
                                         "forget it", "haan", "nahi"):
        return False
    from syami.application.preferences import read_instructions

    return task_word(stripped) is None and not read_instructions(stripped)


def _folder_names(roots: tuple[str, ...], depth: int = 3) -> dict[str, str]:
    """Every folder name (case-folded -> as on disk) under `roots`, as deep as Places looks (D-136)."""
    names: dict[str, str] = {}
    frontier = [(root, 0) for root in roots]
    while frontier:
        folder, level = frontier.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            if entry.is_dir(follow_symlinks=False) and not entry.is_junction() and not entry.name.startswith("."):
                names.setdefault(entry.name.casefold(), entry.name)
                if level + 1 < depth:
                    frontier.append((entry.path, level + 1))
    return names


def _unquote_name(text: str) -> str:
    text = re.sub(r"^(?:the|my)\s+", "", text.strip(), flags=re.I)
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'" else text


def _numbers_text(numbers: tuple[int, ...] | list[int]) -> str:
    """"1-3, 7" for (1, 2, 3, 7)."""
    parts: list[str] = []
    ordered = sorted(numbers)
    start = previous = ordered[0] if ordered else 0
    for number in ordered[1:] + [None]:  # type: ignore[operator]
        if number is not None and number == previous + 1:
            previous = number
            continue
        parts.append(str(start) if start == previous else f"{start}-{previous}")
        if number is not None:
            start = previous = number
    return ", ".join(parts)


def _default_embedder():
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

    return SentenceTransformerEmbedder()


