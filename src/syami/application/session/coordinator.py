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

from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from enum import Enum
import logging
import os
import threading
from typing import Any

from syami.application.exclusion import policy as exclusions
from syami.application import workspaces as ws
from syami.application.folders import Folder, FolderError, FolderRemoval, list_folders
from syami.application.session.events import Activity, ActivityBus
from syami.application.session.lane import BackgroundLane, LaneSnapshot
from syami.application.session.router import route
from syami.application.status import IndexStatus, index_status
from syami.domain.request import Request, RequestKind
from syami.domain.search import ResponseState, SearchResponse, SearchResult
from syami.infrastructure.database.db import init_db

logger = logging.getLogger(__name__)

MAX_RESULT_SETS = 20  # kept in memory for this session; older ones are dropped
PAGE_SIZE = 10  # results shown at a time; `more` shows the next page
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

    @property
    def items(self) -> tuple[SearchResult, ...]:
        return self.response.results


@dataclass(frozen=True)
class SearchOutcome:
    result_set: ResultSet
    refined_from: str | None = None  # the handle it re-ran (answers, broader search)
    start: int = 0  # the first item shown (0-based); `more` shows the next page
    roots: tuple[str, ...] = ()  # the indexed folders, so results can be shown relative to them
    offer_all: bool = False  # nothing in this workspace, and others exist: offer `/search all` (never run it)
    shown_search: str | None = None  # a refinement's new search text, shown before the results (§5.4)


@dataclass(frozen=True)
class DetailsOutcome:
    handle: str
    number: int
    result: SearchResult
    exists: bool  # the file is still at its indexed path


@dataclass(frozen=True)
class StatusOutcome:
    index: IndexStatus
    lane: LaneSnapshot | None
    embedding: ModelState
    embedding_source: str | None = None  # "store", "cache", "path" once loaded
    llm: Any = None  # application.llm.runtime.LLMStatus


@dataclass(frozen=True)
class LLMOutcome:
    """The language model's status, after a change if one was asked for (D-072, D-074)."""
    status: Any  # LLMStatus
    changed: str | None = None  # "on" | "off" | "unloaded"
    reason: str | None = None  # why a request could not be done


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


@dataclass(frozen=True)
class RemoveWorkspacePreview:
    workspace: Any
    documents: int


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


@dataclass(frozen=True)
class ImportPreview:
    """The consent details of a local import; nothing happens until the user confirms (D-065)."""
    plan: Any  # ImportPlan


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


Outcome = (SearchOutcome | DetailsOutcome | StatusOutcome | FoldersOutcome | FolderAdded | FolderRemoved
           | ExclusionsOutcome | Message | Quit | ModelsOutcome | ImportPreview | RemovePreview | ModelImported
           | ModelVerified | ModelRemoved | WorkspacesOutcome | WorkspaceInfo | RemoveWorkspacePreview | LLMOutcome
           | LLMTestOutcome | LLMEnablePreview)

WRITE_COMMANDS = frozenset({"folders", "exclude", "models", "workspaces"})


class SessionCoordinator:
    def __init__(self, db_path=None, *, embedder: Any = None, store: Any = _REGISTRY, planner_factory=None,
                 lane: BackgroundLane | None = None, background: bool = True, events: ActivityBus | None = None,
                 interval_seconds: float = 1800.0, llm: Any = None):
        """`background=False` (one-shot commands, tests) starts no lane and loads models on first use.
        `lane` and `embedder` may be injected (tests); by default they are built lazily."""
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
        self._shown: dict[str, int] = {}  # handle -> items shown so far
        self._embedding_state = ModelState.NOT_LOADED
        self._notices: list[Message] = []
        self._started = False
        self._confirm: tuple[str, Any] | None = None  # an action waiting for the user's yes or no
        self._models: Any = None  # ModelManager, built on first use
        self._llm: Any = llm  # LLMRuntime, built on first use; nothing loads until a request needs it
        self.progress: Any = None  # a callable(done, total, name) the interface sets for long operations

    # --- lifecycle ----------------------------------------------------------------------------

    def start(self) -> None:
        """Prepare the database and start background work. Returns at once."""
        if self._started:
            return
        self._started = True
        self.events.publish(Activity.STARTING)
        init_db(self.db_path)
        self._clean_interrupted_imports()
        ws.adopt_unowned_folders(self.db_path)
        active = ws.active_workspace(self.db_path)
        if active is None or not active.roots:
            self._notice(Message("no_folders"))
        if self._embedder is None:
            self._embedder = _default_embedder()  # cheap: the model itself loads on first use
        if self._background:
            threading.Thread(target=self._warm_up, name="SyamiModelWarmUp", daemon=True).start()
            if self._lane is None:
                self._lane = BackgroundLane(self._make_cycle, interval_seconds=self._interval,
                                            after_cycle=self._after_cycle, events=self.events)
            self._lane.start(run_now=True)
        else:
            self._embedding_state = ModelState.NOT_LOADED
        self.events.publish(Activity.IDLE)

    def shutdown(self, timeout: float = 10.0) -> bool:
        """Stop background work at its next safe point. True if it stopped within `timeout`."""
        self.events.publish(Activity.STOPPING)
        stopped = True
        if self._lane is not None:
            stopped = self._lane.stop(timeout)
        if self._llm is not None:
            self._llm.shutdown()  # the server would end with Syami anyway (its Job Object); stop it cleanly
        return stopped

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

    def route(self, text: str) -> Request | None:
        return route(text, pending_questions=self.pending_questions(),
                     pending_confirmation=self.pending_confirmation() is not None)

    def is_cancellable(self, request: Request) -> bool:
        """True for long operations that stop cleanly on request (an import or a verification):
        the interface shows progress and turns Ctrl+C into `cancel_current()`."""
        if request.kind is RequestKind.APPROVE:
            return self.pending_confirmation() == "import"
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
            self.events.publish(self._activity(request))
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
            self.events.publish(Activity.IDLE)
            return outcome

    def _activity(self, request: Request) -> Activity:
        """What this turn genuinely does, for the activity events."""
        if request.kind is RequestKind.SEARCH and request.free_form and self._llm_usable():
            return Activity.INTERPRETING
        if request.kind in (RequestKind.SEARCH, RequestKind.ANSWER) or request.command == "broader":
            return Activity.SEARCHING
        if request.kind is RequestKind.APPROVE and self.pending_confirmation() in ("import", "remove_model"):
            return Activity.FILE_OPERATION  # copying a model into Syami's store, or deleting its copy
        return Activity.WORKING

    # --- the interpreter (M2 item 10; §2, §4) ---------------------------------------------------------

    def _llm_usable(self) -> bool:
        """Installed and turned on (it may still need loading). Never loads anything itself."""
        try:
            return self.llm.usable()
        except Exception:
            return False

    def interpreter_will_run(self, request: Request) -> bool:
        return request.kind is RequestKind.SEARCH and request.free_form and self._llm_usable()

    def _context(self):
        from syami.application.interpreter.interpreter import SessionContext

        latest = self.latest()
        active = ws.active_workspace(self.db_path)
        return SessionContext(latest.handle if latest else None, latest.search_text if latest else None,
                              len(latest.items) if latest else 0, active.name if active else None)

    def _interpret_and_dispatch(self, request: Request) -> Outcome:
        """A free-form turn goes through the interpreter when the language model can run; its validated
        request is dispatched like any other. Anything that goes wrong falls back to the deterministic
        path: the user's words are searched (§2 rule 4)."""
        if not self.interpreter_will_run(request):
            return self._dispatch(request)
        from syami.application.interpreter.interpreter import InterpretationError, Interpreter
        from syami.application.llm.runtime import LLMUnavailable

        try:
            interpretation = Interpreter(self.llm.chat).interpret(request.text, self._context())
        except LLMUnavailable as error:
            self._notice(Message("llm_fallback", {"reason": error.reason}))
            return self._dispatch(request)
        except InterpretationError as error:
            logger.info("Interpreter output not usable (%s); searched the words instead.", error)
            return self._dispatch(request)
        except Exception as error:
            logger.warning("Interpreter failed (%s); searched the words instead.", type(error).__name__)
            return self._dispatch(request)
        interpreted = interpretation.request
        if interpreted.kind is RequestKind.COMMAND and interpreted.command == "refine_unclear":
            return Message("refine_unclear", {"previous": interpreted.args[0] if interpreted.args else ""})
        if interpreted.kind is RequestKind.COMMAND and interpreted.command == "undo_unavailable":
            return Message("undo_unavailable")
        if interpreted.kind is RequestKind.CHAT and interpretation.reply:
            with self._lock:
                self._confirm = None
            return Message("chat_llm", {"text": interpretation.reply})
        outcome = self._dispatch(interpreted)
        if interpretation.shown_search and isinstance(outcome, SearchOutcome):
            outcome = replace(outcome, shown_search=interpretation.shown_search)
        return outcome

    def _dispatch(self, request: Request) -> Outcome:
        kind = request.kind
        if kind in (RequestKind.APPROVE, RequestKind.REJECT):
            return self._confirmation(kind is RequestKind.APPROVE)
        with self._lock:
            self._confirm = None  # any other request drops an unanswered confirmation: a later yes never approves it
        if kind is RequestKind.SEARCH:
            with self._lock:
                self._pending = None
            return self._run_search(request.search_text or request.text, {}, False, None,
                                    everywhere=request.everywhere)
        if kind is RequestKind.ANSWER:
            return self._answer(request.answers)
        if kind is RequestKind.CANCEL:
            with self._lock:
                self._pending = None
            return Message("cancelled")
        if kind is RequestKind.REFERENCE_ACTION:
            return self._reference(request.args)
        if kind is RequestKind.TASK:
            return Message("task_unavailable", {"task": request.task or "change", "text": request.text})
        if kind is RequestKind.CHAT:
            return Message("chat", {"text": request.text})
        if kind is RequestKind.OUT_OF_SCOPE:  # produced by the interpreter (chunk 7); answered plainly
            return Message("out_of_scope", {"text": request.text})
        if kind is RequestKind.COMMAND:
            return self._command(request.command or "", request.args)
        return Message("not_supported", {"kind": kind.value}, error=True)

    # --- search ---------------------------------------------------------------------------------

    def _searcher(self, workspace: Any = None):
        from syami.application.search.execution import SearchCoordinator
        from syami.application.search.planning import QueryPlanner

        planner = self._planner_factory() if self._planner_factory else QueryPlanner()
        if self._embedder is None:
            self._embedder = _default_embedder()
        kwargs: dict[str, Any] = {"embedder": self._embedder, "workspace": workspace}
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
        return ws.active_workspace(self.db_path)

    def _run_search(self, text: str, answers: dict[int, str], broader: bool, refined_from: str | None,
                    *, everywhere: bool = False, workspace_id: int | None = None) -> SearchOutcome:
        scope = self._scope(everywhere, workspace_id)
        response = self._searcher(scope).search(text, answers=answers, broader=broader)
        offer_all = (scope is not None and not response.results
                     and response.state is not ResponseState.CLARIFICATION_REQUIRED
                     and len(ws.list_workspaces(self.db_path)) > 1)
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", text, response, dict(answers), broader,
                                   scope.id if scope is not None else None, scope.name if scope is not None else None,
                                   everywhere)
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
            asking = response.state is ResponseState.CLARIFICATION_REQUIRED and response.clarification is not None
            self._pending = result_set if asking else None
        if self._embedding_state in (ModelState.NOT_LOADED, ModelState.LOADING) and getattr(self._embedder, "loaded", False):
            self._embedding_state = ModelState.READY
        with self._lock:
            self._shown[result_set.handle] = min(PAGE_SIZE, len(response.results))
        return SearchOutcome(result_set, refined_from, 0, self._roots(), offer_all)

    def _roots(self) -> tuple[str, ...]:
        return tuple(folder.path for folder in list_folders(self.db_path))

    def _more(self) -> Outcome:
        latest = self.latest()
        if latest is None:
            return Message("no_results_yet", error=True)
        with self._lock:
            start = self._shown.get(latest.handle, 0)
            if start >= len(latest.items):
                return Message("no_more", {"handle": latest.handle, "count": len(latest.items)})
            self._shown[latest.handle] = min(start + PAGE_SIZE, len(latest.items))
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
        return self._run_search(latest.search_text, latest.answers, True, latest.handle,
                                everywhere=latest.everywhere, workspace_id=latest.workspace_id)

    # --- references to the latest results (minimal session references, D-089) --------------------

    def _reference(self, args: tuple[str, ...]) -> Outcome:
        action, number_text = (args + ("", ""))[:2]
        latest = self.latest()
        if latest is None or not latest.items:
            return Message("no_results_yet", error=True)
        if not number_text.isdigit() or not 1 <= int(number_text) <= len(latest.items):
            return Message("item_range", {"handle": latest.handle, "count": len(latest.items)}, error=True)
        number = int(number_text)
        if action in ("open", "explorer"):
            return Message("action_unavailable", {"action": action, "handle": latest.handle, "number": number})
        result = latest.items[number - 1]
        path = result.document.path if result.document is not None else None
        return DetailsOutcome(latest.handle, number, result, bool(path) and os.path.exists(path or ""))

    # --- commands --------------------------------------------------------------------------------

    def _command(self, name: str, args: tuple[str, ...]) -> Outcome:
        if name == "help":
            return Message("help")
        if name == "quit":
            return Quit()
        if name == "clear":
            return Message("clear")
        if name == "status":
            return StatusOutcome(index_status(self.db_path), self._lane.snapshot() if self._lane else None,
                                 self._embedding_state, self.embedding_source, self._llm_status())
        if name == "broader":
            return self._broader()
        if name == "more":
            return self._more()
        if name == "details":
            return self._reference(("details",) + args)
        if name == "folders":
            return self._folders(args)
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
            self._lane.resume()
            self._lane.trigger()
            return Message("scan_started")
        if name in ("pause", "resume"):
            if self._lane is None:
                return Message("background_off", error=True)
            (self._lane.pause if name == "pause" else self._lane.resume)()
            return Message(f"background_{name}d")
        return Message("unknown_command", {"command": name}, error=True)

    def _folders(self, args: tuple[str, ...]) -> Outcome:
        """The active workspace's folders (D-094). The first folder added without any workspace creates
        one, "My folders"."""
        active = ws.active_workspace(self.db_path)
        if not args or args[0].lower() == "list":
            return FoldersOutcome(tuple(ws.root_folders(self.db_path, active)) if active is not None else ())
        action, target = args[0].lower(), " ".join(args[1:])
        try:
            if action == "add":
                if active is None:
                    active = ws.create_workspace(self.db_path, ws.MIGRATED_NAME)
                    ws.set_active(self.db_path, active)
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
                    changes = ws.sync_scan_scopes(self.db_path, self._active_store())
                return FolderRemoved(FolderRemoval(folder, changes.documents_removed, changes.pending_vector_cleanup))
        except (FolderError, ws.WorkspaceError) as error:
            return Message("folder_error", {"reason": str(error)}, error=True)
        return Message("usage", {"command": "folders"}, error=True)

    # --- workspaces for the interface: onboarding and the picker (D-094) ----------------------------

    def workspace_summaries(self) -> tuple[WorkspaceSummary, ...]:
        return self._summaries()

    def active_summary(self) -> WorkspaceSummary | None:
        return next((s for s in self._summaries() if s.active), None)

    def pending_work(self) -> int | None:
        """Files waiting to be read (0: nothing pending). None: a folder has never been scanned yet."""
        status = index_status(self.db_path)
        if any(folder.last_scan_at is None for folder in status.folders):
            return None
        return status.queued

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

    def create_workspace(self, name: str, paths: tuple[str, ...] | list[str]) -> Outcome:
        """Create a workspace with its folders, make it active and start indexing it."""
        try:
            created = ws.create_workspace(self.db_path, name, paths)
        except ws.WorkspaceError as error:
            return Message("workspace_error", {"reason": str(error)}, error=True)
        ws.set_active(self.db_path, created)
        with self._exclusive():
            ws.sync_scan_scopes(self.db_path, self._active_store_if_loaded())
        self._rescan()
        return WorkspacesOutcome(self._summaries(), "created", created.name)

    def _summaries(self) -> tuple[WorkspaceSummary, ...]:
        active = ws.active_workspace(self.db_path)
        return tuple(WorkspaceSummary(w, ws.workspace_document_count(self.db_path, w),
                                      active is not None and w.id == active.id)
                     for w in ws.list_workspaces(self.db_path))

    def _workspaces(self, args: tuple[str, ...]) -> Outcome:
        """`/workspaces [list | use <name> | new <name> | info [<name>] | rename <new name> | remove <name>]`."""
        action = args[0].lower() if args else "list"
        rest = " ".join(args[1:]).strip()
        try:
            if action == "list":
                return WorkspacesOutcome(self._summaries())
            if action in ("use", "switch", "open"):
                target = ws.find_workspace(self.db_path, rest)
                ws.set_active(self.db_path, target)  # background indexing carries on untouched
                return WorkspacesOutcome(self._summaries(), "switched", target.name)
            if action in ("new", "create", "add"):
                created = ws.create_workspace(self.db_path, rest)
                ws.set_active(self.db_path, created)
                return WorkspacesOutcome(self._summaries(), "created", created.name)
            if action == "rename":
                active = ws.active_workspace(self.db_path)
                if active is None:
                    return Message("no_workspaces")
                renamed = ws.rename_workspace(self.db_path, active, rest)
                return WorkspacesOutcome(self._summaries(), "renamed", renamed.name)
            if action in ("info", "show"):
                target = ws.find_workspace(self.db_path, rest) if rest else ws.active_workspace(self.db_path)
                if target is None:
                    return Message("no_workspaces")
                summary = next(s for s in self._summaries() if s.workspace.id == target.id)
                own = tuple(r for r in exclusions.exclusion_rules(self.db_path) if r.get("workspace_id") == target.id)
                return WorkspaceInfo(summary, tuple(ws.root_folders(self.db_path, target)), own,
                                     bool(self._lane is not None and self._lane.busy))
            if action in ("remove", "delete", "rm") and rest:
                target = ws.find_workspace(self.db_path, rest)
                with self._lock:
                    self._confirm = ("remove_workspace", target)
                return RemoveWorkspacePreview(target, ws.workspace_document_count(self.db_path, target))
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
                    active = ws.active_workspace(self.db_path)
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
        policy = exclusions.ExclusionPolicy(self.db_path)
        is_directory = os.path.isdir(path)
        rule = policy.mandatory_rule(path) if is_directory else None
        current = path
        while rule is None:
            rule = policy.matching_rule(current, is_directory if current == path else True)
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
            return LLMOutcome(runtime.status())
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
            if action == "list":
                return ModelsOutcome(tuple(manager.models()))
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
                    tuple(manager.models()))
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

    def _confirmation(self, approved: bool) -> Outcome:
        with self._lock:
            pending, self._confirm = self._confirm, None
        if pending is None:
            return Message("nothing_to_confirm", error=True)
        action, payload = pending
        if not approved:
            return Message("not_done")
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
                with self._exclusive():
                    ws.remove_workspace(self.db_path, payload)
                    changes = ws.sync_scan_scopes(self.db_path, self._active_store())
                logger.info("Workspace removed; %d files no other workspace covers were removed from the index.",
                            changes.documents_removed)
                return WorkspacesOutcome(self._summaries(), "removed", payload.name)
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

    def _exclusive(self):
        return self._lane.exclusive() if self._lane is not None else nullcontext()

    def _rescan(self) -> None:
        if self._lane is not None:
            self._lane.trigger()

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
        kwargs: dict[str, Any] = {"db_path": self.db_path, "embedder": self._embedder}
        if self._store_option is not _REGISTRY:
            kwargs["vector_store"] = self._store_option
        scheduler = DocumentProcessingScheduler(**kwargs)

        def cycle(checkpoint):
            # Heal any workspace change interrupted before its scanned folders were updated (D-094).
            try:
                ws.sync_scan_scopes(self.db_path, None, remove=False)
            except Exception as error:
                logger.warning("Updating the scanned folders failed (%s); retried next cycle.", type(error).__name__)
            return scheduler.run_cycle(checkpoint)

        return cycle

    def _after_cycle(self) -> None:
        from syami.application.folders import purge_removed_folders

        purge_removed_folders(self.db_path)

    def _warm_up(self) -> None:
        """Load the search stack and the embedding model in the background (D-089)."""
        from syami.infrastructure.embedding.embedder import EmbeddingModelUnavailable

        self._embedding_state = ModelState.LOADING
        try:
            from syami.application.index_registry import ensure_registry

            ensure_registry(self.db_path)
            self._embedder.embed_query("warm up")
            self._embedding_state = ModelState.READY
        except EmbeddingModelUnavailable:
            self._embedding_state = ModelState.MISSING
            self._notice(Message("embedding_missing"))
        except Exception as error:
            self._embedding_state = ModelState.FAILED
            logger.warning("Model warm-up failed (%s).", type(error).__name__)
            self._notice(Message("embedding_failed"))

    def _notice(self, message: Message) -> None:
        with self._lock:
            self._notices.append(message)


def _default_embedder():
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

    return SentenceTransformerEmbedder()


