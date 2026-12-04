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
from dataclasses import dataclass, field
from enum import Enum
import logging
import os
import threading
from typing import Any

from syami.application.exclusion import policy as exclusions
from syami.application.folders import Folder, FolderError, FolderRemoval, add_folder, list_folders, remove_folder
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

    @property
    def items(self) -> tuple[SearchResult, ...]:
        return self.response.results


@dataclass(frozen=True)
class SearchOutcome:
    result_set: ResultSet
    refined_from: str | None = None  # the handle it re-ran (answers, broader search)
    start: int = 0  # the first item shown (0-based); `more` shows the next page
    roots: tuple[str, ...] = ()  # the indexed folders, so results can be shown relative to them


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


@dataclass(frozen=True)
class FoldersOutcome:
    folders: tuple[Folder, ...]


@dataclass(frozen=True)
class FolderAdded:
    folder: Folder
    scanning: bool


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
           | ModelVerified | ModelRemoved)

WRITE_COMMANDS = frozenset({"folders", "exclude", "models"})


class SessionCoordinator:
    def __init__(self, db_path=None, *, embedder: Any = None, store: Any = _REGISTRY, planner_factory=None,
                 lane: BackgroundLane | None = None, background: bool = True, events: ActivityBus | None = None,
                 interval_seconds: float = 1800.0):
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
        if not list_folders(self.db_path):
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
        return stopped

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
                outcome = self._dispatch(request)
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
        if request.kind in (RequestKind.SEARCH, RequestKind.ANSWER) or request.command == "broader":
            return Activity.SEARCHING
        if request.kind is RequestKind.APPROVE and self.pending_confirmation() in ("import", "remove_model"):
            return Activity.FILE_OPERATION  # copying a model into Syami's store, or deleting its copy
        return Activity.WORKING

    def _dispatch(self, request: Request) -> Outcome:
        kind = request.kind
        if kind in (RequestKind.APPROVE, RequestKind.REJECT):
            return self._confirmation(kind is RequestKind.APPROVE)
        with self._lock:
            self._confirm = None  # any other request drops an unanswered confirmation: a later yes never approves it
        if kind is RequestKind.SEARCH:
            with self._lock:
                self._pending = None
            return self._search(request.search_text or request.text)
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

    def _searcher(self):
        from syami.application.search.execution import SearchCoordinator
        from syami.application.search.planning import QueryPlanner

        planner = self._planner_factory() if self._planner_factory else QueryPlanner()
        if self._embedder is None:
            self._embedder = _default_embedder()
        kwargs: dict[str, Any] = {"embedder": self._embedder}
        if self._store_option is not _REGISTRY:
            kwargs["store"] = self._store_option
        return SearchCoordinator(self.db_path, planner, **kwargs)

    def _run_search(self, text: str, answers: dict[int, str], broader: bool, refined_from: str | None) -> SearchOutcome:
        response = self._searcher().search(text, answers=answers, broader=broader)
        with self._lock:
            result_set = ResultSet(f"R{self._next_handle}", text, response, dict(answers), broader)
            self._next_handle += 1
            self._result_sets.append(result_set)
            del self._result_sets[:-MAX_RESULT_SETS]
            asking = response.state is ResponseState.CLARIFICATION_REQUIRED and response.clarification is not None
            self._pending = result_set if asking else None
        if self._embedding_state in (ModelState.NOT_LOADED, ModelState.LOADING) and getattr(self._embedder, "loaded", False):
            self._embedding_state = ModelState.READY
        with self._lock:
            self._shown[result_set.handle] = min(PAGE_SIZE, len(response.results))
        return SearchOutcome(result_set, refined_from, 0, self._roots())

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

    def _search(self, text: str) -> SearchOutcome:
        return self._run_search(text, {}, False, None)

    def search(self, text: str, answers: dict[int, str] | None = None, broader: bool = False) -> SearchOutcome:
        """One search outside a conversation (`syami search`): the same path as a typed search."""
        self.events.publish(Activity.SEARCHING)
        try:
            return self._run_search(text, dict(answers or {}), broader, None)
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
        return self._run_search(pending.search_text, answers, pending.broader, pending.handle)

    def latest(self) -> ResultSet | None:
        with self._lock:
            return self._result_sets[-1] if self._result_sets else None

    def _broader(self) -> Outcome:
        latest = self.latest()
        if latest is None:
            return Message("no_results_yet", error=True)
        if not latest.response.broader_search_available:
            return Message("broader_unavailable", {"handle": latest.handle})
        return self._run_search(latest.search_text, latest.answers, True, latest.handle)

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
                                 self._embedding_state, self.embedding_source)
        if name == "broader":
            return self._broader()
        if name == "more":
            return self._more()
        if name == "details":
            return self._reference(("details",) + args)
        if name == "folders":
            return self._folders(args)
        if name == "exclude":
            return self._exclude(args)
        if name == "models":
            return self._models_command(args)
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
        if not args or args[0].lower() == "list":
            return FoldersOutcome(tuple(list_folders(self.db_path)))
        action, target = args[0].lower(), " ".join(args[1:])
        try:
            if action == "add":
                folder = add_folder(self.db_path, target)
                if self._lane is not None:
                    self._lane.trigger()
                return FolderAdded(folder, self._lane is not None)
            if action in ("remove", "rm", "delete"):
                with self._exclusive():
                    removal = remove_folder(self.db_path, target, self._active_store())
                return FolderRemoved(removal)
        except FolderError as error:
            return Message("folder_error", {"reason": str(error)}, error=True)
        return Message("usage", {"command": "folders"}, error=True)

    def _exclude(self, args: tuple[str, ...]) -> Outcome:
        if not args or args[0].lower() == "list":
            return ExclusionsOutcome(tuple(exclusions.exclusion_rules(self.db_path)))
        action, rest = args[0].lower(), args[1:]
        try:
            if action == "add" and rest:
                with self._exclusive():
                    rule = exclusions.add_user_exclusion(self.db_path, " ".join(rest))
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
        except exclusions.ExclusionError as error:
            return Message("exclusion_error", {"reason": str(error)}, error=True)
        except KeyError:
            return Message("exclusion_error", {"reason": f"There is no default rule '{rest[0]}'. /exclude lists them."},
                           error=True)
        return Message("usage", {"command": "exclude"}, error=True)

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
        return scheduler.run_cycle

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


