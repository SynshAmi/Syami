"""One desktop session over one `SessionCoordinator`: its tabs, attachments and previews, as plain data.

The coordinator searches, reads instructions, plans, checks, runs and undoes; nothing of that is repeated here. This
module only decides **which files the user is pointing at**, because a window shows several lists at once and a
terminal shows one:

1. files attached to the message (fixed lists: they never follow the tab they came from);
2. else the files selected in the open tab;
3. else, for a question, the list in the open tab;
4. else, for a change, the open tab only when it is the one list open and a complete one. Otherwise Syami asks.

A change never acts on a list the user did not point at: `_checked` refuses every preview whose files came from a
result set other than the one bound to this message or named in it ("R2"), however the words were read.

A preview is approved by its own token, so a yes can only ever approve the plan on screen.

After the conversation is cleared, the lists already open stay to look at but are **apart** from it: none is what "these"
means until the user attaches it, selects files in it, or searches or opens it again.

Calls that take a turn must not overlap (`bridge.py` runs them on one thread). `status`, `overview` and the settings
only read and may be called meanwhile.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
import hashlib
from contextlib import nullcontext
import logging
import os
import re
import threading
from typing import Any, Literal

from syami.application import overview as files
from syami.application import saved_themes
from syami.application import themes as grouping
from syami.application import updates
from syami.application.documents import activity
from syami.application.models.installer import components, missing_bytes
from syami.application.exclusion.policy import exclusion_rules
from syami.application.overview import FileRef
from syami.application.programs import Programs
from syami.application.session.coordinator import (
    CleanupOutcome, DetailsOutcome, DuplicatesOutcome, ExclusionsOutcome, HistoryOutcome, InstallPreview, Message, ModelsInstalled, OpenOutcome, Quit,
    RemoveWorkspacePreview, ResultSet, SearchOutcome, SessionCoordinator, TaskPreviewOutcome, TaskQuestionOutcome,
    TaskReportOutcome, match_count, moved_file)
from syami.application.session.pointing import points_here, whole_workspace
from syami.application.session.router import not_a_search, refers_back, route
from syami.application.tasks.planning import files_changed
from syami.application.tasks.syntax import OtherCount, about_files, one_step, usable_name
from syami.application.workspaces import with_left_out
from syami.domain.request import Request, RequestKind, Source
from syami.domain.tasks import ItemRef, OperationKind, OpState, Step, TaskType, name_problem, steps_fit
from syami.infrastructure.runtime import pace
from syami.interface import copy, render
from syami.interface.console import safe_text
from syami.interface.render import folder_label, human_size
from syami.interface.background import continue_in_background
from syami.interface.desktop import present, settings
from syami.application.commands import spoken
from syami.interface.desktop.condition import condition, indexing
from syami.interface.desktop.hotkey import everyday
from syami.interface.desktop.quick import Found
from syami.interface.progress import describe

logger = logging.getLogger(__name__)

_HANDLE = re.compile(r"\br\d+\b", re.I)
# What the command line adds under duplicates and a clean-up: typed forms, which the window has buttons for.
_COMMANDS_SAID = re.compile(r"\bR\d+ is a complete list of the extra copies\.|\bNothing changes unless you ask: e\.g\.")
_NUMBERED = re.compile(r"\b(?:\d+|first|second|third|fourth|fifth|last|top)\b", re.I)
_DESTINATION = re.compile(r"\"[^\"]*\"|\s(?:to|into|in|as|with)\s.*$", re.I)  # digits there number no files
HELP = """Ask me about your files, or tell me what to do with them:

"which of these mention GPS?"
"move these to Research"
"rename these with prefix old_"
"find duplicates"
"undo"

Attach a list or select files to say which ones. You see the plan before anything changes."""
# Offered as buttons under the help and after "I can't do that"; each is tested to work in any workspace
TRIES = ("Largest files", "Files modified this week", "Find duplicates", "Clean up")
# Said on the page itself, where they are about the files and not about which Syami process does the work
_QUIET = frozenset({"no_folders", "indexing_elsewhere", "indexing_taken_over"})
UNREAD = "unread"  # the list of files Syami could not read, opened like a group
# Example searches: each lists every file it describes. Only ones that find something here are offered.
_EXAMPLES = (("files modified this week", "files modified this month", "files modified this year"),
             ("PDFs in {folder}", "Word documents in {folder}", "presentations in {folder}"),
             ("images in {folder}", "spreadsheets in {folder}", "markdown files in {folder}"),
             ("files larger than 10 MB",))
# How fast files are being read and why; said beside the progress, so a slower scan is never a riddle
_PACE = {"in_use": "Slower while you use the computer", "away": "Faster while the computer is idle", "fast": "Full speed",
         "battery": "Slower to save battery", "memory": "Slower because free memory is low"}
# What a plan's page or card keeps when the plan is worked out again (other ticks, or the disk changed)
_KEPT = ("group", "parts", "same", "read_as", "default_note", "programs", "with_programs", "left_in", "using")
_YES_NO = (RequestKind.APPROVE, RequestKind.REJECT)
_MODELS = {"language": "language model", "visual": "picture model", "search": "search model"}


@dataclass
class _Plan:
    """What the page of one /plan is about: the files found for it last, so the page only says which are ticked."""
    workspace: int
    roots: tuple[str, ...]
    sure: tuple[int, ...] = ()
    less: tuple[int, ...] = ()


_PLAN_ROWS = 2000  # files listed on a plan's page; more are still part of it


class DesktopError(Exception):
    """Something the user should read; its text is shown as it is."""


@dataclass
class View:
    """One tab. `result_set` for a list, `pending` for a preview that waits for an answer."""
    id: str
    kind: str  # search | list | preview | report
    key: str  # what reopening looks for
    title: str
    workspace_id: int | None
    result_set: ResultSet | None = None
    data: dict[str, Any] = field(default_factory=dict)
    pending: Any = None  # tasks.service.PendingTask
    plan: Any = None  # the preview shown, approvable or not: what leaving files out starts from
    source: tuple[str, ...] = ()  # the tabs this plan's files were picked in
    before: dict[str, Any] | None = None  # the finished change an undo waits in the place of: shown again after a "no"
    about: str | None = None  # where the one file a finished change moved is: "now rename it" is that file

    @property
    def is_list(self) -> bool:
        return self.result_set is not None


@dataclass(frozen=True)
class FileSet:
    """Files fixed at the moment the user pointed at them."""
    id: str
    label: str
    files: tuple[FileRef, ...]
    view: str | None = None  # the tab it came from
    whole: bool = False  # the tab's list, not files picked from it


@dataclass(frozen=True)
class _Bound:
    """The files one message is about."""
    sets: tuple[FileSet, ...]
    result_set: ResultSet
    how: str  # attached | selected | open
    parts: tuple[dict[str, Any], ...] = ()  # a search's files to tick, by how sure they are: {label, paths, ticked, more}


@dataclass(frozen=True)
class _Which:
    """A change whose files are not settled: the instruction waits for the user's choice of list."""
    id: str
    text: str
    options: tuple[FileSet, ...]


@dataclass
class _Talk:
    """The conversation of a workspace that is not open now: what the session and the engine remember of it."""
    which: _Which | None = None
    asking: bool = False
    question: _Bound | None = None
    alone: bool = False
    sets: dict[str, FileSet] = field(default_factory=dict)
    engine: dict[str, Any] | None = None


class DesktopSession:
    def __init__(self, coordinator: SessionCoordinator, *, pick_folder: Callable[[str], str | Sequence[str] | None] | None = None,
                 pick_left_out: Callable[[str, str], str | Sequence[str] | None] | None = None):
        self.coordinator = coordinator
        self._pick = pick_folder
        self._pick_left_out = pick_left_out  # "folder" or "file", and the folder its window opens in
        self._views: dict[str, View] = {}
        self._plans: dict[str, _Plan] = {}
        self._sets: dict[str, FileSet] = {}
        self._count = 0
        self._started = False
        self._lock = threading.RLock()  # views and sets are also read by `status` and `overview`
        self._which: _Which | None = None
        self._asking = False  # Syami asked for one missing part of a change ("where to?")
        self._question: _Bound | None = None  # and the files that change is about
        self._alone = False  # it named its files itself: no earlier result is meant, by the answer either
        self._saved = saved_themes.SavedThemes(settings.settings_path().with_name("desktop-themes-found.json"))
        self._risky: tuple[str, str] | None = None  # (token, what the coordinator waits for) of the warning on screen
        self._examples: dict[int, tuple[Any, list[str]]] = {}  # by workspace: what they were counted in, and them
        self.on_leave: Callable[[], None] | None = None  # closes the window
        self.left = False  # the user was asked, or nothing had to be asked: the window may close
        self._update: dict[str, Any] = {}  # the newer version found and how far its installation is; shown by the page
        self._release: updates.Release | None = None
        self._here = updates.installation()  # None in a development checkout: no updates there
        self._stop = threading.Event()
        self._pack = ""  # the model "/models install" just asked about in the chat
        self._model: dict[str, Any] = {}  # the model being installed and how far it is, or how that ended
        self._model_stop = threading.Event()
        self._model_thread: threading.Thread | None = None
        self._asked_for: dict[str, Any] | None = None
        self.shortcut: Callable[[dict[str, Any]], bool] | None = None  # puts the quick search's settings to work; whether the key is ours
        self.updating = False  # prepared: the update is finished once this process has ended
        self._cleared: dict[int | None, int] = {}  # by workspace: lists up to this handle number are from before its chat was last cleared
        self._talking: int | None | Literal["unknown"] = "unknown"  # the workspace whose conversation this is
        self._talks: dict[int | None, _Talk] = {}  # the others'
        self._removing: int | None = None  # the workspace the question on screen is about

    # --- lifecycle ------------------------------------------------------------------------------------------------

    def begin(self) -> None:
        """Take the index and start the work behind the window, once."""
        if not self._started:
            self._started = True
            self.coordinator.start()
            self._after_update()
            updates.watch(self._found, self._stop, self._here)

    def start(self) -> dict[str, Any]:
        """The first view of everything. Called again when the page loads (again): its tabs start empty then."""
        self.begin()
        self._talking, self._talks = self._active_id(), {}
        self.clear()  # a page that loads again shows no conversation, so none is remembered
        with self._lock:
            self._views.clear()
        saved, overview = settings.load(), self.overview()
        if (rooms := min(len(overview["workspaces"]), 99)) != saved["rooms"]:
            settings.save({"rooms": rooms})
        return {"settings": saved, "overview": overview, "status": self.status(),
                "offer": None if saved["model_asked"] else self._offer()}

    def close(self, timeout: float = 30.0) -> bool:
        self._stop.set()
        if self._model_thread is not None and self._model_thread.is_alive():
            self.install_model(do="stop")  # what is downloaded is kept
            self._model_thread.join(5)
        return self.coordinator.shutdown(timeout)

    def stays(self) -> bool:
        """Whether Syami stays ready without its window, and so goes on indexing too."""
        return self.shortcut is not None and not self.updating and settings.load()["quick"] == "always"

    def leave(self, keep_indexing: bool = False) -> None:
        """The user closes the window. With `keep_indexing`, only once a hidden process waits to go on with it."""
        if keep_indexing and not continue_in_background():
            raise DesktopError("Indexing could not be started in the background, so Syami stays open and goes on here. "
                               "Details are in Syami's log.")
        self.left = True
        if self.on_leave is not None:
            self.on_leave()

    # --- a newer version --------------------------------------------------------------------------------------------

    def _after_update(self) -> None:
        ended = updates.last_result() if self._here else None
        if ended and self._here:
            self._update = ({"state": "done", "version": self._here.version} if ended.get("ok") else
                            {"state": "failed", "version": str(ended.get("to", "")), "text": safe_text(str(ended.get("why") or ""))})

    def _found(self, release: updates.Release) -> None:
        with self._lock:
            if self._update.get("state") != "working":
                self._release = release
                self._update = {"state": "available", "version": release.version, "now": self._here.version if self._here else "",
                                "notes": [safe_text(note) for note in release.notes]}

    def update(self, do: str) -> dict[str, Any]:
        """`look` for a newer version now, `install` it, or `on`/`off`: whether Syami looks by itself. What the page shows."""
        if self._here is None:
            return {"can": False}
        if do == "install":
            with self._lock:
                if self._release is not None and self._update.get("state") != "working":
                    self._update = {"state": "working", "version": self._release.version, "text": "Starting…"}
                    threading.Thread(target=self._install, args=(self._release, self._here), name="update", daemon=True).start()
        elif do == "look":
            try:
                release = updates.check(self._here)
            except updates.UpdateError as error:
                raise DesktopError(str(error)) from error
            if release is not None:
                self._found(release)
        elif do in ("on", "off"):
            try:
                updates.checking(do == "on")
            except updates.UpdateError as error:
                raise DesktopError(str(error)) from error
        return {"can": True, "now": self._here.version, "checking": updates.checking(), "update": self._update}

    def _install(self, release: updates.Release, here: updates.Installation) -> None:
        def progress(what: str, done: int, total: int) -> None:
            count = f": {done / 2**20:.0f} of {total / 2**20:.0f} MB" if total else "…"
            self._update = {"state": "working", "version": release.version, "text": what + count}
        try:
            updates.prepare(release, here, progress)
        except updates.UpdateError as error:
            self._update = {"state": "failed", "version": release.version, "text": str(error)}
            return
        except Exception as error:
            logger.error("The update could not be prepared (%s).", type(error).__name__)
            self._update = {"state": "failed", "version": release.version, "text": "The update couldn't be prepared. Your Syami was not changed."}
            return
        self.updating = True
        self._update = {"state": "ready", "version": release.version}  # the page closes its window now

    # --- models -----------------------------------------------------------------------------------------------------

    def _offer(self) -> dict[str, Any] | None:
        """What the first start asks: the language model, when it is not installed."""
        runtime = self.coordinator.llm
        models = self._command("models").models
        part = next((c for c in components(models) if c.pack == "language"), None)
        if runtime is None or part is None or part.state not in ("missing", "found", "incomplete"):
            return None
        return {"pack": "language", "size": render._size(missing_bytes(models, "language")), "low": runtime.low_memory_machine()}

    def install_model(self, pack: str = "language", do: str = "install") -> dict[str, Any]:
        """`install` a model, or `stop` installing it. Returns at once: the work has its own thread, and `status` says
        how far it is. The first start's question and Settings both come here."""
        with self._lock:
            working = self._model.get("state") == "working"
            if do == "stop":
                if working:
                    self._model_stop.set()
                    self.coordinator.cancel_current()
            elif pack not in _MODELS:
                raise DesktopError("Syami doesn't know that model.")
            elif not working:
                self._model_stop.clear()
                self._model = {"state": "working", "pack": pack, "name": _MODELS[pack], "text": "Getting ready…", "share": None}
                self._model_thread = threading.Thread(target=self._install_model, args=(pack,), name="desktop-model", daemon=True)
                self._model_thread.start()
            return self._model

    def _install_model(self, pack: str) -> None:
        got: set[str | int] = set()  # names and sizes of files that arrived: seen again, they are being checked

        def say(state: str, text: str, share: float | None = None) -> None:
            self._model = {"state": state, "pack": pack, "name": _MODELS[pack], "text": safe_text(text), "share": share}

        def progress(done: int, total: int, name: str) -> None:
            if self._model_stop.is_set():
                self.coordinator.cancel_current()
            if not name:
                return say("working", "Checking that it works. This can take a minute.")
            if ": trouble reaching" in name:
                return say("working", "T" + name.split(": t", 1)[1])
            what = "Checking the files" if name in got or total in got else "Getting the files"
            if total and done >= total:
                got.update((name, total))
            say("working", f"{what}: {done / 1e6:,.0f} of {total / 1e6:,.0f} MB" if total else f"{what}…",
                min(1.0, done / total) if total else None)
        try:
            say(*self._installed(pack, self.coordinator.install_pack(pack, progress)))
        except Exception as error:  # whatever happens, it ends: nothing goes on saying "working"
            logger.error("A model could not be installed (%s).", type(error).__name__)
            say("failed", "Something went wrong. Details are in Syami's log. Search works as before.")

    def _installed(self, pack: str, outcome: Any) -> tuple[str, str]:
        """How an installation ended, and what the user is told."""
        if not isinstance(outcome, ModelsInstalled):  # nothing was started
            return "failed", str(outcome.data["reason"])
        if outcome.cancelled:
            return "stopped", "What was downloaded is kept, so it goes on from there next time."
        if outcome.failed:
            return "failed", " ".join(reason for _, reason in outcome.failed if reason != "Not started.")
        if outcome.healthy is False:
            return "failed", f"Its files are installed, but it could not start: {outcome.note}."
        runtime = self.coordinator.llm if pack == "language" else None
        if runtime is not None and not runtime.enabled():
            return "done", "It is turned off on this computer. Type /llm on in the chat to turn it on."
        return "done", "It is ready to use."

    def clear(self) -> dict[str, Any]:
        """A new conversation in the open workspace. Everything still waiting there for an answer is withdrawn, never answered;
        tabs that held only that are closed. Other workspaces' chats, files, settings and history are untouched."""
        self._follow()
        here = self._active_id()
        self.coordinator.forget_conversation()
        self._which = self._question = self._risky = None
        self._asking = False
        self._cleared[here] = self.coordinator.last_handle_number
        with self._lock:
            self._sets.clear()
            mine = [v for v in self._views.values() if v.workspace_id == here]
            waiting = [v.id for v in mine if v.pending is not None or v.data.get("questions")]
            for view_id in waiting:
                del self._views[view_id]
            for view in mine:
                view.about = None  # "it" was part of the conversation
        return {"closed": waiting}

    def _follow(self) -> None:
        """Each workspace has its own conversation: go on with that of the one open now, and keep the other as it is."""
        here = self._active_id()
        with self._lock:
            if self._talking == "unknown":
                self._talking = here
            if here == self._talking:
                return
            mine = self._talks.pop(here, None) or _Talk()
            self._talks[self._talking] = _Talk(self._which, self._asking, self._question, self._alone, self._sets,
                                               self.coordinator.change_conversation(mine.engine))
            self._talking, self._risky = here, None
            self._which, self._asking, self._question, self._alone, self._sets = mine.which, mine.asking, mine.question, mine.alone, mine.sets

    def _apart(self, view: View) -> bool:
        return view.result_set is not None and int(view.result_set.handle[1:]) <= self._cleared.get(view.workspace_id, 0)

    # --- reading: safe during a turn --------------------------------------------------------------------------------

    @property
    def _db(self):
        return self.coordinator.db_path

    def overview(self) -> dict[str, Any]:
        summaries = self.coordinator.workspace_summaries()
        data: dict[str, Any] = {"workspaces": [{"id": s.workspace.id, "name": safe_text(s.workspace.name),
                                                "files": s.documents, "active": s.active,
                                                "folders": [safe_text(r.path) for r in s.workspace.roots]} for s in summaries],
                                "ready": files.ready_files(self._db, [s.workspace for s in summaries]), "active": None}
        start = self.coordinator.workspace_start(True)
        return data if start is None else {**data, "active": self._glance(start)}

    def glance(self, workspace_id: int) -> dict[str, Any] | None:
        """What the overview of a workspace that is not open shows, so that opening it doesn't wait. None: it is gone."""
        found = self.coordinator.workspace_with(workspace_id)
        return self._glance(self.coordinator.workspace_start(True, found)) if found is not None else None

    def _glance(self, start: Any) -> dict[str, Any]:
        coverage = start.progress.coverage
        return {
            "id": start.workspace.id, "name": safe_text(start.workspace.name), "files": start.progress.files,
            "searchable": coverage.get("content", 0), "waiting": coverage.get("waiting", 0),
            "unread": coverage.get("failed", 0), "skipped": len(files.skipped_files(self._db, start.workspace)), **self._known_examples(start),
            "folders": [{"path": safe_text(f.path), "name": safe_text(os.path.basename(f.path.rstrip("\\/")) or f.path)}
                        for f in start.progress.folders],
            "groups": [{"key": g.key, "title": g.title, "files": g.files}
                       for g in files.type_groups(self._db, start.workspace)]}

    @staticmethod
    def _example_state(start: Any) -> Any:
        return start.progress.files, tuple((f.path, f.last_full_check_at) for f in start.progress.folders)

    def _known_examples(self, start: Any) -> dict[str, Any]:
        """The example searches counted last. `counted`: still right; if not, the page asks for `examples` afterwards,
        because counting them took most of the time a change of workspace needed (2026-12-29)."""
        state, made = self._examples.get(start.workspace.id, (None, None))
        if made is None:  # not counted since Syami started: what found files last time, so that the line is there at once
            kept, folder = settings.kept_examples().get(str(start.workspace.id), []), self._example_folder(start)
            made = [safe_text(_EXAMPLES[a][b].format(folder=folder)) for a, b in kept
                    if 0 <= a < len(_EXAMPLES) and 0 <= b < len(_EXAMPLES[a]) and (folder or "{" not in _EXAMPLES[a][b])]
        return {"examples": made, "counted": state == self._example_state(start)}

    @staticmethod
    def _example_folder(start: Any) -> str:
        folders = start.progress.folders
        return os.path.basename(folders[0].path.rstrip("\\/")) if folders else ""

    def examples(self) -> dict[str, Any]:
        """Up to three searches that find files in the open workspace now."""
        start = self.coordinator.workspace_start(True)
        if start is None:
            return {"workspace": None, "examples": []}
        folder, state = self._example_folder(start), self._example_state(start)
        if self._examples.get(start.workspace.id, (None,))[0] != state:
            made: list[tuple[list[int], str]] = []
            for a, choices in enumerate(_EXAMPLES):
                texts = (([a, b], c.format(folder=folder)) for b, c in enumerate(choices) if folder or "{" not in c)
                if len(made) < 3 and (first := next((t for t in texts if self.coordinator.count_listed(t[1])), None)):
                    made.append(first)
            now = self.coordinator.active_workspace()
            if now is None or now.id != start.workspace.id:  # another was opened meanwhile: these counts are of both
                return {"workspace": None, "examples": []}
            self._examples[start.workspace.id] = (state, [safe_text(text) for _, text in made])
            kept, places = settings.kept_examples(), [place for place, _ in made]
            if kept.get(str(start.workspace.id)) != places:
                try:
                    settings.kept_examples({**kept, str(start.workspace.id): places})
                except OSError as error:  # they are only counted again next time
                    logger.warning("The example searches could not be kept (%s).", type(error).__name__)
        return {"workspace": start.workspace.id, "examples": self._examples[start.workspace.id][1]}

    def status(self) -> dict[str, Any]:
        """What Syami is doing with the files now; read every few seconds."""
        start = self.coordinator.workspace_start(True)
        stage, line = describe(start)
        progress = start.progress if start is not None else None
        waiting = progress.coverage.get("waiting", 0) if progress is not None else 0
        total = progress.files if progress is not None else 0
        if stage == "ready":
            line = None  # the bar's own count says it
        elif stage == "first_look" and not total and start is not None and activity.current() is not None:
            line = f"Waiting to look through {start.workspace.name}. Finishing one file first"
        return {"stage": stage, "mark": files.shared_mark(self._db), "workspace": start.workspace.id if start else None,
                "text": _without_bar(line or ""), "checked": _checked(progress), "files": total, "ready": max(0, total - waiting),
                "all_ready": files.ready_files(self._db, [s.workspace for s in self.coordinator.workspace_summaries()]),
                "indexing": self.coordinator.closing_state() == "indexing" and not self.stays(), "update": self._update, "model": self._model,
                "reading": self._reading(stage),
                "notices": [present.words(n) for n in self.coordinator.notices() if n.code not in _QUIET]}

    def _reading(self, stage: str) -> dict[str, Any] | None:
        """How fast this window reads files, why, and the long files it keeps for last. None: it isn't reading."""
        if stage not in ("first_look", "looking", "reading") or self.coordinator.observing or not self.coordinator.indexing:
            return None
        later = activity.kept_for_last()
        later = [safe_text(later[i]) for i in files.still_listed(self._db, later)] if later else []
        return {"text": _PACE[pace.now().reason], "speed": pace.chosen_speed(), "boosted": pace.boosted(),
                "later": {"count": len(later), "names": later[:3]}}

    def speed(self, do: str = "") -> dict[str, Any]:
        """`now`: full speed until this reading is done; `gently`: no longer; `gentle` or `fast`: the choice in Settings."""
        if do in ("now", "gently"):
            pace.boost(do == "now")
        elif do:
            pace.boost(False)
            if pace.choose_speed(do) is not None:
                raise DesktopError("That couldn't be saved. Details are in Syami's log.")
        return {"speed": pace.chosen_speed(), "boosted": pace.boosted()}

    def read_skipped(self) -> int:
        """Read the files of this workspace after all that were skipped in 1.0.0, which asked about slow ones."""
        workspace = self.coordinator.active_workspace()
        skipped = files.skipped_files(self._db, workspace) if workspace is not None else ()
        files.read_again(self._db, skipped)
        if skipped and self.coordinator.lane is not None:
            self.coordinator.lane.trigger()
        return len(skipped)

    def keep_folder(self, path: str) -> None:
        """This large folder is fine: it isn't pointed out again."""
        settings.save({"large_kept": [*settings.load()["large_kept"], _short(path)][-500:]})

    def large_folders(self) -> list[dict[str, Any]]:
        """Folders that hold unusually many of the workspace's files."""
        workspace = self.coordinator.active_workspace()
        if workspace is None:
            return []
        kept = settings.load()["large_kept"]
        return [{"path": f.path, "name": safe_text(os.path.basename(f.path)), "files": f.files, "mostly": f.mostly, "program": f.program}
                for f in files.large_folders(self._db, workspace) if _short(f.path) not in kept]

    def settings(self, changes: dict[str, Any] | None = None) -> dict[str, Any]:
        return settings.save(changes) if changes else settings.load()

    # --- tabs -------------------------------------------------------------------------------------------------------

    def _new_id(self, prefix: str) -> str:
        with self._lock:
            self._count += 1
            return f"{prefix}{self._count}"

    def _active_id(self) -> int | None:
        active = self.coordinator.active_workspace()
        return active.id if active is not None else None

    def _open_as(self, kind: str, key: str) -> View | None:
        workspace = self._active_id()
        with self._lock:
            return next((v for v in self._views.values() if v.kind == kind and v.key == key
                         and v.workspace_id == workspace), None)

    def _add(self, view: View) -> View:
        with self._lock:
            self._views[view.id] = view
        return view

    def _view(self, view_id: str) -> View:
        with self._lock:
            view = self._views.get(view_id)
        if view is None:
            raise DesktopError("That tab is closed.")
        return view

    def _left_out(self, result_set: ResultSet) -> list[int]:
        """The numbers an exclusion leaves out now, whenever the list was made."""
        return self.coordinator.left_out_numbers(result_set)

    def show(self, view_id: str) -> dict[str, Any]:
        """A tab's contents as they may be shown now."""
        view = self._view(view_id)
        out: dict[str, Any] = {"id": view.id, "kind": view.kind, "title": safe_text(view.title), **view.data, "space": view.workspace_id}
        if view.result_set is not None and not view.data.get("same"):
            own = self.coordinator.workspace_with(view.workspace_id)  # its own, whichever is open
            roots = tuple(r.path for r in own.roots) if own is not None else ()
            left_out = self._left_out(view.result_set)
            apart = self._apart(view)  # its number means nothing in the conversation any more
            out |= {"handle": "" if apart else view.result_set.handle, "apart": apart,
                    "rows": present.rows(view.result_set, roots, left_out,
                                         files.reading_states(self._db, [r.document_id for r in view.result_set.items]))}
            if view.kind == "search":
                hidden = sum(1 for number in left_out if number <= out["matches"])
                out["matches"] -= hidden  # the matches come first
                if 1 in left_out:
                    out["passage"] = ""  # the best match's own words
        return out

    def close_view(self, view_id: str) -> None:
        with self._lock:
            self._views.pop(view_id, None)

    def _list_view(self, outcome: SearchOutcome, title: str | None = None, key: str | None = None) -> View:
        result_set = outcome.result_set
        kind = "search" if result_set.kind != "complete" else "list"
        title = title or self.coordinator.name_of(result_set)
        existing = self._open_as(kind, key) if key else None
        view = existing or View(self._new_id("v"), kind, key or result_set.handle, title, self._active_id())
        view.title, view.result_set, view.data = title, result_set, present.search(outcome)
        return self._add(view)

    # --- turns -------------------------------------------------------------------------------------------------------

    def _handle(self, request: Request) -> Any:
        self._risky = None  # a warning is answered at once or not at all
        return self.coordinator.handle(request)

    def _command(self, name: str, *args: str) -> Any:
        """A button's command. It is not part of the conversation, so a question asked there still waits."""
        with self.coordinator.beside(said=False):
            return self._handle(Request(RequestKind.COMMAND, Source.COMMAND, " ".join((name, *args)), command=name,
                                        args=args))

    def search(self, text: str, everywhere: bool = False) -> dict[str, Any]:
        """The search field: always a search, never an instruction. The same words return to their open tab, searched
        again: files may have been read, added or moved since."""
        text = " ".join(text.split())
        if not text:
            raise DesktopError("Type what you remember about the file.")
        key = f"{'all:' if everywhere else ''}{text.casefold()}"
        open_already = self._open_as("search", key) or self._open_as("list", key)
        with self.coordinator.beside():  # the search field is not a reply to what the assistant asked
            outcome = self._handle(Request(RequestKind.SEARCH, Source.COMMAND, text, search_text=text,
                                           everywhere=everywhere))
        if not isinstance(outcome, SearchOutcome):
            raise DesktopError(present.words(outcome))
        if open_already is not None and (outcome.result_set.kind == "complete") != (open_already.kind == "list"):
            self.close_view(open_already.id)
        return self.show(self._list_view(outcome, text, key).id)

    def drop(self, view_id: str, chip: int) -> dict[str, Any]:
        """The same search without one of the limits read from its words ("PDFs", "last week"), in its own tab."""
        view = self._view(view_id)
        chips = view.data.get("chips") or []
        if view.result_set is None or not 0 <= chip < len(chips) or not chips[chip]["rest"]:
            raise DesktopError("That can’t be taken out of this search. Search again with other words.")
        text, old = chips[chip]["rest"], view.result_set
        with self.coordinator.beside():
            outcome = self.coordinator.again(old, text)
        shown = self._replace_list(view, outcome)
        view.key, view.title = f"{'all:' if old.everywhere else ''}{text.casefold()}", text
        return {**shown, "title": safe_text(text)}

    def answer(self, view_id: str, numbers: Sequence[int]) -> dict[str, Any]:
        """The choices for the question a search asked, in its own tab."""
        view = self._view(view_id)
        if view.result_set is None or not self.coordinator.is_waiting(view.result_set):
            raise DesktopError("That question is no longer open. Search again.")
        with self.coordinator.beside():
            outcome = self._handle(Request(RequestKind.ANSWER, Source.COMMAND, " ".join(map(str, numbers)),
                                           answers=tuple(int(n) for n in numbers)))
        return self._replace_list(view, outcome)

    def broader(self, view_id: str) -> dict[str, Any]:
        view = self._view(view_id)
        if view.result_set is None:
            raise DesktopError("Only a search can be widened.")
        old = view.result_set
        apart = self._apart(view)
        self.coordinator.focus(old)
        outcome = self._command("broader")
        if apart:
            self.coordinator.release(old)
        return self._replace_list(view, outcome)

    def _replace_list(self, view: View, outcome: Any) -> dict[str, Any]:
        if not isinstance(outcome, SearchOutcome):
            raise DesktopError(present.words(outcome))
        view.result_set, view.data = outcome.result_set, present.search(outcome)
        view.kind = "search" if outcome.result_set.kind != "complete" else "list"
        return self.show(view.id)

    def group(self, key: str) -> dict[str, Any]:
        """Every file of one kind in the workspace, or every one Syami couldn't read, made anew each time it is opened."""
        if key == UNREAD and (here := self.coordinator.active_workspace()) is not None:
            return self._complete("Files Syami couldn’t read", f"group:{key}", files.files_unread(self._db, here))
        title, workspace = files.group_title(key), self.coordinator.active_workspace()
        if title is None or workspace is None:
            raise DesktopError("There is no such group.")
        return self._complete(title, f"group:{key}", files.files_in_group(self._db, workspace, key))

    def folder(self, path: str) -> dict[str, Any]:
        """Every file in one of the workspace's folders, or in a folder inside one."""
        workspace = self.coordinator.active_workspace()
        if workspace is None or not any(os.path.normcase(os.path.normpath(path) + os.sep).startswith(os.path.normcase(r.path.rstrip("\\/") + os.sep)) for r in workspace.roots):
            raise DesktopError("That folder is not in this workspace.")
        title = os.path.basename(path.rstrip("\\/")) or path
        return self._complete(title, f"folder:{path}", files.files_in_folder(self._db, workspace, path),
                              tree=safe_text(path))  # shown as folders in folders, as on the disk

    def _complete(self, title: str, key: str, document_ids: Sequence[int], **data: Any) -> dict[str, Any]:
        made = self.coordinator.fixed_set(title, document_ids)
        if isinstance(made, Message):
            raise DesktopError(present.words(made))
        view = self._list_view(SearchOutcome(made, checked=self.coordinator.last_checked()), title, key)
        view.data |= data
        return self.show(view.id)

    # --- themes: a guess to look around with; nothing else reads them ----------------------------------------------------

    def themes(self, named: bool = False, refresh: bool = False) -> dict[str, Any]:
        """The active workspace's themes. Kept ones are answered at once, with new files joined and gone ones left out; the
        first time they are found. `more`: there is more to do, by asking again with `named`: the files are grouped anew after a
        considerable change, then one theme is named by the language model at a time, so another workspace never waits long.
        `refresh`: grouped anew now."""
        workspace = self.coordinator.active_workspace()
        if workspace is None or not settings.load()["themes"]:
            return {"themes": [], "hidden": [], "why": "", "more": False}
        ids = [w.id for w in self.coordinator.workspaces()]
        kept, state, readable = self._saved.get(workspace.id), files.content_state(self._db, workspace), files.readable_files(self._db, workspace)
        old = kept is not None and kept.outdated(readable, state)
        if kept is None or refresh or old and named:
            found = grouping.find_themes(self._db, workspace, self.coordinator.vector_store())
            kept, old = self._saved.put(workspace.id, saved_themes.grouped(found, readable, state, kept), ids), False
        elif kept.state != state and not old:
            kept = self._saved.put(workspace.id, saved_themes.followed(kept, readable, state, lambda new: self._vectors_of(readable, new)), ids)
        shown, away = self._theme_cards(workspace, kept)
        unnamed = [t for t in (*shown, *away) if t["name"] is None]
        if named and unnamed and self._can_name():
            card = unnamed[0]
            try:
                name = grouping.name_from_filenames(self.coordinator.llm.chat, card["named_by"]) or ""
                self._saved.name(workspace.id, card["key"], name, ids)
                card["name"] = name
                unnamed = unnamed[1:]
            except Exception as error:  # the words stand in; asked again next time
                logger.warning("A theme could not be named (%s).", type(error).__name__)
                unnamed = []
        return self._themes_said(kept, shown, away, old or bool(unnamed) and self._can_name())

    def themes_kept(self, workspace_id: int) -> dict[str, Any] | None:
        """The themes known of a workspace, open or not, as they were last seen. Nothing is grouped or named here."""
        workspace, kept = self.coordinator.workspace_with(workspace_id), self._saved.get(workspace_id)
        if workspace is None or kept is None or not settings.load()["themes"]:
            return None
        return self._themes_said(kept, *self._theme_cards(workspace, kept), False)

    def _can_name(self) -> bool:
        return self.coordinator.llm.usable() and not self.coordinator.llm.low_memory_machine()  # never worth loading a model on a small machine

    def _vectors_of(self, readable: dict[int, int], new: Sequence[int]) -> dict[int, Any]:
        store = self.coordinator.vector_store()
        if store is None:
            return {}
        vectors, openings = store.file_vectors({i: readable[i] for i in new})
        return {i: v for i, v in vectors.items() if sum(map(str.isalpha, openings.get(i, ""))) >= grouping.MIN_LETTERS}

    def _theme_cards(self, workspace: Any, kept: saved_themes.Kept) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        """(the themes shown, the ones the user hid). Files left out or gone since are in none, whenever it was found."""
        now = files.file_refs(self._db, [i for t in kept.themes for i in t.documents], workspace)
        hidden, shown, away = settings.hidden_themes(), [], []
        for theme in kept.themes:
            live = [i for i in theme.documents if i in now]
            if len(live) < grouping.MIN_ITEMS:
                continue
            made = away if any(saved_themes.alike(live, group) for group in hidden) else shown
            made.append({"key": theme.key, "name": theme.name, "words": ", ".join(theme.words), "files": len(live),
                         "named_by": [os.path.basename(now[i].path) for i in live[:6]]})
        return shown, away

    def _themes_said(self, kept: saved_themes.Kept, shown: list[dict[str, Any]], away: list[dict[str, Any]], more: bool) -> dict[str, Any]:
        if len(shown) + len(away) < grouping.MIN_THEMES:
            return {"themes": [], "hidden": [], "why": _no_themes(kept.found()), "more": more}

        def card(t: dict[str, Any]) -> dict[str, Any]:
            return {"key": t["key"], "name": safe_text(t["name"] or theme_title(t["words"], t["named_by"])), "words": safe_text(t["words"]),
                    "files": t["files"], "samples": [safe_text(s) for s in t["named_by"][:3]]}
        return {"themes": [card(t) for t in shown], "hidden": [card(t) for t in away], "why": "", "more": more}

    def _theme(self, key: str) -> saved_themes.KeptTheme:
        theme = self._saved.theme(key, self._active_id())
        if theme is None:
            raise DesktopError("That theme has changed. Look at the overview again.")
        return theme

    def theme(self, key: str) -> dict[str, Any]:
        """A theme's files as an ordinary list."""
        theme, workspace = self._theme(key), self.coordinator.active_workspace()
        assert workspace is not None
        now = files.file_refs(self._db, theme.documents, workspace)
        live = [i for i in theme.documents if i in now]
        return self._complete(theme.name or theme_title(", ".join(theme.words), [os.path.basename(now[i].path) for i in live]), f"theme:{key}", live, theme=True)

    def hide_theme(self, key: str) -> None:
        """Hidden until restored, also after its files change a little."""
        settings.hidden_themes([*settings.hidden_themes(), list(self._theme(key).documents)][-50:])

    def restore_theme(self, key: str) -> None:
        now = self._theme(key).documents
        settings.hidden_themes([group for group in settings.hidden_themes() if not saved_themes.alike(now, group)])

    # --- pointing at files --------------------------------------------------------------------------------------------

    def attach(self, view_id: str, document_ids: Sequence[int], whole: bool = False) -> dict[str, Any]:
        """Fix these files of a tab as a set. Only files the tab lists, and none that are left out, can be attached."""
        self._follow()  # the workspace may be newer than the last message: made in a terminal just now
        return self._set_data(self._fix(self._view(view_id), document_ids, whole))

    def _fix(self, view: View, document_ids: Sequence[int], whole: bool) -> FileSet:
        if view.result_set is None:
            raise DesktopError("This tab has no list of files to attach.")
        hidden = set(self._left_out(view.result_set))
        listed = {r.document_id for n, r in enumerate(view.result_set.items, 1) if n not in hidden}
        wanted = tuple(dict.fromkeys(int(i) for i in document_ids))
        if not wanted:
            raise DesktopError("Pick at least one file.")
        now = files.file_refs(self._db, wanted)
        if any(i not in listed or i not in now for i in wanted):
            raise DesktopError("Some of those files are no longer in this list. Search again, then attach them.")
        label = view.title if whole else os.path.basename(now[wanted[0]].path) if len(wanted) == 1 \
            else f"{len(wanted)} picked from {view.title}"
        made = FileSet(self._new_id("s"), label, tuple(now[i] for i in wanted), view.id, whole)
        with self._lock:
            self._sets[made.id] = made
        return made

    @staticmethod
    def _set_data(made: FileSet) -> dict[str, Any]:
        return {"id": made.id, "label": safe_text(made.label), "count": len(made.files), "view": made.view,
                "whole": made.whole, "ids": [f.document_id for f in made.files]}

    def files_of(self, set_id: str) -> list[dict[str, str]]:
        """The names behind an attachment, as they were when it was made."""
        return [{"name": safe_text(os.path.basename(f.path)), "path": safe_text(f.path)} for f in self._set(set_id).files]

    def _set(self, set_id: str) -> FileSet:
        with self._lock:
            made = self._sets.get(set_id)
        if made is None:
            raise DesktopError("That attachment is no longer available. Attach the files again.")
        return made

    def _still_there(self, sets: Sequence[FileSet]) -> dict[int, FileRef]:
        """The files of these sets, each once. A file that is not the one the user pointed at any more stops the
        message: it is never dropped or swapped silently."""
        wanted = {f.document_id: f for made in sets for f in made.files}
        now = files.file_refs(self._db, wanted)
        changed = [f for i, f in wanted.items() if i not in now or now[i].file_id != f.file_id]
        if changed:
            names = ", ".join(os.path.basename(f.path) for f in changed[:3]) + (" and others" if len(changed) > 3 else "")
            raise DesktopError(f"{names} changed or went away since you picked {'it' if len(changed) == 1 else 'them'}. "
                               "Nothing was done. Attach the files again.")
        return wanted

    def _bind(self, sets: Sequence[FileSet], how: str) -> _Bound:
        """The union of these sets as what "these" means."""
        wanted = self._still_there(sets)
        label = sets[0].label if len(sets) == 1 else f"{len(wanted)} attached files"
        made = self.coordinator.fixed_set(label, tuple(wanted))
        if isinstance(made, Message):
            raise DesktopError(present.words(made))
        return _Bound(tuple(sets), made, how)

    # --- the assistant ------------------------------------------------------------------------------------------------

    def ask(self, text: str, attached: Sequence[str] = (), selected: Sequence[int] = (), active: str | None = None,
            lists: Sequence[str] = (), showing: Sequence[int] = (), card: str | None = None) -> dict[str, Any]:
        """One message. `card`: the change the chat's last answer shows; a yes or a correction is about it. `attached`: set ids; `selected`: files picked in the open tab; `active`: the open tab;
        `lists`: the list tabs open, in order; `showing`: the files a filter leaves in the open tab, in the order shown."""
        text = spoken(text.strip())
        if not text:
            raise DesktopError("Type a question or an instruction.")
        self._follow()
        self._which = None
        if self._risky is not None:  # the warning's own buttons answer it; a "yes" typed later is about something else
            self._drop_confirmation()
        with self._lock:
            tab = self._views.get(active) if active else None
            last = (self._views.get(card) if card else None) or tab
        reply = self._yes_or_no(text, last)
        if reply is not None:
            return reply
        if self._asking and not attached:
            answer = self.coordinator.route(text)
            if answer is not None and answer.kind is RequestKind.ANSWER:
                return self._continue(text)
        self._asking, self._question = False, None
        if attached:  # they are what the message is about, however it is worded
            return self._send(text, self._bind([self._set(i) for i in attached], "attached"))
        if selected and tab is not None and tab.is_list:
            return self._send(text, self._bind([self._fix(tab, selected, False)], "selected"))
        request = self.coordinator.route(text)
        if request is None:
            raise DesktopError("Type a question or an instruction.")
        if request.kind is RequestKind.SEARCH and request.task and not attached and not selected \
                and (one := one_step(text)) and self.coordinator.route(one).kind is RequestKind.TASK:
            text, request = one, self.coordinator.route(one)  # "find the notes on raft and move them to X": move the notes on raft to X
        named = _HANDLE.search(text) is not None
        if showing and tab is not None and tab.is_list and not named and not self._apart(tab) \
                and not re.search(r"\d", re.sub(r"\b(?:first|last|top)\s+\d+\b", "", _DESTINATION.sub("", text), flags=re.I)) \
                and (refers_back(text) or request.kind is RequestKind.SEARCH and not request.everywhere and points_here(text)
                     or request.kind is RequestKind.TASK and self.coordinator.needs_files(text)):
            return self._send(text, self._bind([self._fix(tab, showing, False)], "selected"))  # "these" are the ones on screen, not the hidden ones
        if last is not None and last.pending is not None and last.pending.spec.task_type in (TaskType.MOVE, TaskType.COPY) \
                and self.coordinator.corrects_preview(text):
            return self._send(text, None, last, lists, over=last)
        if last is not None and last.about and self.coordinator.about_one_file(text) and os.path.lexists(last.about):
            return self._send(self.coordinator.about_path(text, last.about), None, last, lists)
        if tab is not None and tab.pending is not None and tab.data.get("same") and request.kind is RequestKind.TASK and not named \
                and refers_back(text):  # "delete them", said beside the identical files
            return {**_reply("Tick the copies that can go, then press the button."), "open": self.show(tab.id)}
        if request.kind is RequestKind.TASK and not named:
            showing_files = any(self._shown_ids(v) for v in self._lists(lists))  # a search that found nothing is no list to mean
            with nullcontext() if showing_files else self.coordinator.without_results():  # "everything", with no list open
                pointing = self.coordinator.needs_files(text)
            if pointing:
                return self._unattached_change(text, tab, lists)
        if request.kind is RequestKind.SEARCH and not_a_search(text) == "unsupported":
            return self._send(text, None, tab, lists)  # "compress these": which files makes no difference
        if request.kind is RequestKind.SEARCH and not request.everywhere and points_here(text):  # "largest file here"
            if tab is not None and tab.is_list and not self._apart(tab) and (shown := self._shown_ids(tab)):
                self.coordinator.focus(tab.result_set)
                return self._send(text, None, tab, lists, limit=(tab.result_set, shown, tab.title))
            if refers_back(re.sub(r"\bhere\b", "", text, flags=re.I)):
                return self._ask_which(text, tab, self._lists(lists))
            with self.coordinator.without_results():  # the Overview: "here" is the workspace
                return self._send(text, None, tab, lists)
        if tab is not None and self._apart(tab):
            if not named and (request.kind is RequestKind.REFERENCE_ACTION or refers_back(text)):
                return self._ask_which(text, tab, self._lists(lists))
        elif tab is not None and tab.result_set is not None and not named:
            self.coordinator.focus(tab.result_set)  # a question follows the open tab; `_checked` guards changes
        if request.kind is RequestKind.TASK and not named:  # it says which files itself: "move all PDFs to ..."
            if tab is None or tab.result_set is None or tab.result_set.kind != "complete" or self._apart(tab):
                return self._send_alone(text, tab, lists)
            if self._lists(lists) == [tab]:
                return self._send(text, _Bound((), tab.result_set, "open"), tab, lists)
        return self._send(text, None, tab, lists)

    def _unattached_change(self, text: str, tab: View | None, lists: Sequence[str]) -> dict[str, Any]:
        """A change to "these" with nothing attached or selected: settled only by the one open list, when its
        members are defined (a complete list) or picked by number."""
        open_lists = self._lists(lists)
        if len(open_lists) == 1 and tab is open_lists[0] and tab.result_set is not None and not self._apart(tab):
            if tab.result_set.kind == "complete" or _NUMBERED.search(_DESTINATION.sub("", text)):
                self.coordinator.focus(tab.result_set)
                return self._send(text, _Bound((), tab.result_set, "open"))
        return self._ask_which(text, tab, open_lists)

    def _lists(self, ids: Sequence[str]) -> list[View]:
        with self._lock:
            return [v for i in ids if (v := self._views.get(i)) is not None and v.is_list]

    def _ask_which(self, text: str, tab: View | None, open_lists: Sequence[View]) -> dict[str, Any]:
        options = []
        for view in sorted(open_lists, key=lambda v: v is not tab):  # the open one first
            shown = self._shown_ids(view)
            if shown:
                options.append(self._fix(view, shown, True))
        if not options:
            return _reply("Which files do you mean? Open a search or a file type, then attach them.")
        self._which = _Which(self._new_id("q"), text, tuple(options))
        return {**_reply("Which files do you mean?"),
                "which": {"id": self._which.id, "options": [self._set_data(o) for o in options]}}

    def _shown_ids(self, view: View) -> list[int]:
        """The files a tab stands for: a search's matches (not the weaker files after them), or the whole list."""
        assert view.result_set is not None
        hidden = set(self._left_out(view.result_set))
        end = match_count(view.result_set.response) if view.kind == "search" else len(view.result_set.items)
        return [r.document_id for n, r in enumerate(view.result_set.items[:end], 1) if n not in hidden]

    def choose(self, which_id: str, set_id: str) -> dict[str, Any]:
        """The list the user meant: the instruction that waited runs on it, as if it had been attached."""
        waiting = self._which
        if waiting is None or waiting.id != which_id or set_id not in [o.id for o in waiting.options]:
            raise DesktopError("That question is no longer open. Give the instruction again.")
        self._which = None
        return self._send(waiting.text, self._bind([self._set(set_id)], "attached"))

    def _continue(self, text: str) -> dict[str, Any]:
        """A reply to a question about a change: about the same files as the change, whatever was opened since."""
        bound, self._question, self._asking = self._question, None, False
        if bound is not None:
            self._still_there(bound.sets)
            self.coordinator.focus(bound.result_set)  # "these" once more, under the handle the question names
        return self._send(text, bound, answering=True) if bound is not None or not self._alone else self._send_alone(text)

    def _send_alone(self, text: str, tab: View | None = None, lists: Sequence[str] = ()) -> dict[str, Any]:
        """A change that names its files itself. When Syami asks for a missing part, the answer is read the same way."""
        with self.coordinator.without_results():
            reply = self._send(text, None, tab, lists)
        self._alone = True
        return reply

    def _send(self, text: str, bound: _Bound | None, tab: View | None = None, lists: Sequence[str] = (),
              answering: bool = False, limit: tuple[ResultSet, list[int], str] | None = None, over: View | None = None) -> dict[str, Any]:
        """`limit`: the files (their list, their ids, what it is called) a search or question stays inside. `over`: the
        plan these words correct."""
        on_screen = tab is not None and tab.pending is not None
        if self.coordinator.pending_confirmation() == "task" and not on_screen:
            self._drop_confirmation()  # "copy them instead" is about the preview on screen, never one behind it
        before = self.coordinator.last_handle_number
        if bound is not None and bound.sets and not answering:
            names = tuple(os.path.basename(r.document.path) if r.document is not None else "" for r in bound.result_set.items)
            try:
                text = about_files(text, bound.result_set.handle, names)
            except OtherCount as other:
                return {**_reply(f"You {bound.how} {len(names)} file{'' if len(names) == 1 else 's'}, not {other}. Say which "
                                 "ones by name, or point only at those. Nothing has changed.", True), "keep": True}
        request = self.coordinator.route(text, limit is not None or bound is not None and bool(bound.sets))
        if request is None:
            raise DesktopError("Type a question or an instruction.")
        if request.kind is RequestKind.APPROVE and self.coordinator.pending_confirmation() == "install":
            self._drop_confirmation()
            self.install_model(self._pack)  # as its button does: the chat stays free meanwhile
            return _reply("I'm installing it now. You can go on using me; Settings shows how far it is.")
        if limit is None and bound is not None and bound.sets and not request.everywhere and not whole_workspace(text) \
                and not (request.kind is RequestKind.TASK and self.coordinator.says_where(text)):
            made = bound.result_set
            limit = made, [r.document_id for r in made.items], made.derivation or made.search_text
        with self.coordinator.only(*limit) if limit is not None else nullcontext():
            outcome = self._handle(request)
        if limit is not None and request.kind is RequestKind.TASK and isinstance(outcome, Message):
            outcome = self._handle(request)  # not among them: the words may name another file, which `_checked` judges
        if isinstance(outcome, TaskQuestionOutcome) and outcome.question.slot.makes:  # the plan shows the new folder, and waits for its yes
            outcome = self._handle(self.coordinator.route(outcome.question.slot.options[0][1]))
            if isinstance(outcome, TaskPreviewOutcome):
                outcome = replace(outcome, read_as=None)
        if not self._checked(outcome, text, bound, tab, before):
            self._drop_confirmation()
            if bound is not None and bound.sets:
                return {**_reply("Those words describe other files than the ones you "
                                 f"{'attached' if bound.how == 'attached' else 'selected'}. Say \"these\" to use them, or "
                                 "remove them and ask again. Nothing has changed.", True), "keep": True}
            return self._ask_which(text, tab, self._lists(lists))
        used = bound if bound is None or self._about(outcome, bound) else None
        reply = self._reply_to(outcome, used, over)
        if bound is not None and used is None:  # the user's own words win, and the reply says so
            reply["text"] = f"You named other files, so this is not about the ones you {bound.how}. {reply['text']}"
        if used is not None and used.sets:
            bound = used
            reply["used"] = {"how": bound.how, "sets": [self._set_data(s) for s in bound.sets],
                             "count": len(bound.result_set.items)}
        return reply

    @staticmethod
    def _inside(selection: Any, bound: _Bound) -> bool:
        pointed = {os.path.normcase(r.document.path) for r in bound.result_set.items if r.document is not None}
        return bool(selection.items) and all(os.path.normcase(item.path) in pointed for item in selection.items)

    @staticmethod
    def _about(outcome: Any, bound: _Bound) -> bool:
        """Whether a preview acts on files the user pointed at; anything but a preview counts as about them."""
        selection = outcome.pending.spec.selection if isinstance(outcome, TaskPreviewOutcome) else None
        if selection is None or not bound.sets:
            return True
        pointed = {os.path.normcase(r.document.path) for r in bound.result_set.items if r.document is not None}
        return any(os.path.normcase(item.path) in pointed for item in selection.items)

    def _drop_confirmation(self) -> None:
        self._handle(Request(RequestKind.REJECT, Source.COMMAND, "no"))

    def _checked(self, outcome: Any, text: str, bound: _Bound | None, tab: View | None, before: int) -> bool:
        """Whether a preview's files are the ones the user pointed at. Paths named in the words are the user's own; a
        result set must be this message's, named in it ("R2"), the one of the preview on screen (a correction to it),
        or, with nothing attached or selected, a complete list just made from the words themselves."""
        if not isinstance(outcome, TaskPreviewOutcome):
            return True
        selection = outcome.pending.spec.selection
        if selection is None or selection.source != "handle" or selection.handle is None:
            return True
        handle = selection.handle
        if re.search(rf"\b{re.escape(handle)}\b", text, re.I):
            return True
        if bound is not None and handle == bound.result_set.handle:
            return True
        if bound is not None and bound.sets and self._inside(selection, bound):
            return True  # "move the pdfs to X": those of the files pointed at
        if bound is not None and bound.sets:  # "all PDFs in Inbox" names its files and their place itself
            return selection.handle_kind == "complete" and int(handle[1:]) > before and self.coordinator.says_where(text)
        if tab is not None and tab.pending is not None:
            shown = tab.pending.spec.selection
            if shown is not None and shown.handle == handle:
                return True
        return selection.handle_kind == "complete" and int(handle[1:]) > before

    def _reply_to(self, outcome: Any, bound: _Bound | None = None, over: View | None = None) -> dict[str, Any]:
        if isinstance(outcome, SearchOutcome):
            view = self._list_view(outcome)
            if view.data["questions"]:
                return {**_reply("I need one more detail before I search."), "open": self.show(view.id)}
            made = outcome.result_set
            count = view.data["matches"] if view.kind == "search" else view.data["total"]
            if outcome.then:
                self.close_view(view.id)
                return self._choose_from(outcome, count)
            reply = _reply(present.found(made, count, view.data["total"] - count if view.kind == "search" else 0))
            if made.within is not None:
                if not count:  # nothing to show: the list asked about stays in front
                    self.close_view(view.id)
                    return {**reply, "whole": safe_text(made.search_text)}
                reply["whole"] = safe_text(made.search_text)
            return {**reply, "open": self.show(view.id)}
        if isinstance(outcome, TaskPreviewOutcome):
            return self._preview_reply(outcome, bound, over=over)
        if isinstance(outcome, TaskReportOutcome):
            return self._report_reply(outcome)
        if isinstance(outcome, TaskQuestionOutcome):
            self._asking, self._question, self._alone = True, bound, False
            slot = outcome.question.slot
            text = present.plainly("\n".join(p for p in (outcome.question.problem, slot.prompt) if p))
            if slot.name == "dest":  # where to: folders used lately, a new one, or any other
                return {**_reply("Which folder should they go to?" if not outcome.question.problem else text), "choices": self._used_folders(), "where": True, "cancel": True}
            return {**_reply(text), "choices": [safe_text(label) for _, label, _ in slot.options], "other": slot.name in ("key", "rule"), "cancel": True}
        if isinstance(outcome, DuplicatesOutcome):
            return self._duplicates_reply(outcome)
        if isinstance(outcome, CleanupOutcome):
            return self._with_lists(outcome, [(s.title, s.result_set) for s in outcome.sections])
        if isinstance(outcome, DetailsOutcome):
            start = self.coordinator.workspace_start(True)
            return _reply(present.details(outcome, tuple(f.path for f in start.progress.folders) if start is not None else ()))
        if isinstance(outcome, HistoryOutcome):
            return {**_reply("Here is what Syami changed."), "history": present.history(outcome.entries)}
        if isinstance(outcome, OpenOutcome):
            opened = self._opened(outcome)
            return {**_reply("" if outcome.confirm else f"{'Opened' if outcome.action == 'open' else 'Showing in File Explorer:'} {opened['opened']}"), **opened}
        if isinstance(outcome, Quit):
            return _reply("Close the window to leave Syami.")
        if isinstance(outcome, RemoveWorkspacePreview):
            return {**_reply(present.words(outcome)), "choices": ["yes", "no"]}
        if isinstance(outcome, Message) and outcome.code == "help":
            return {**_reply(HELP), "tries": list(TRIES)}
        if isinstance(outcome, Message) and outcome.code == "cant_do":
            return {**_reply(f"{present.words(outcome)} These work here:"), "tries": list(TRIES)}
        if isinstance(outcome, Message) and outcome.code == "clear":
            return {**_reply(""), "cleared": self.clear()}
        if isinstance(outcome, InstallPreview):
            self._pack = outcome.plan.pack
        reply = _reply(present.words(outcome), bool(getattr(outcome, "error", False)))
        if self.coordinator.pending_confirmation() is not None:
            reply["choices"] = ["yes", "no"]
        reply["changed"] = isinstance(outcome, ExclusionsOutcome) or type(outcome).__name__ in (
            "WorkspacesOutcome", "FolderAdded", "FolderRemoved")
        return reply

    def _choose_from(self, outcome: SearchOutcome, count: int) -> dict[str, Any]:
        """"Move all java related files": their plan, with a tick beside each file. The strong matches are ticked, the others
        are listed below; the search alone never decides what "all" is (D-131)."""
        made, subject = outcome.result_set, safe_text(outcome.subject)
        programs, target = Programs(self.coordinator.places().roots), outcome.then.partition(" these")[2].removeprefix(" to ").strip('"')
        parts: list[dict[str, Any]] = [{"label": f"Clearly about {subject}", "ticked": True, "paths": []},
                                       {"label": f"Perhaps about {subject}", "ticked": False, "paths": []},
                                       {"label": "Weaker matches", "ticked": False, "paths": [], "more": True}]
        ids = []
        for n, r in enumerate(made.items):
            if r.document is None or target and _within(r.document.path, target) or not os.path.lexists(r.document.path):
                continue  # already there, or gone
            sure = n < count and render.relevance(r) in ("high", "exact") and programs.folder_of(r.document.path) is None
            parts[0 if sure else 1 if n < count else 2]["paths"].append(r.document.path)
            ids.append(r.document_id)
        self.coordinator.release(made)
        now = files.file_refs(self._db, ids)
        chosen = FileSet(self._new_id("s"), f"files about {outcome.subject}", tuple(now[i] for i in ids if i in now))
        if not chosen.files:
            return _reply(f"The files about {subject} are already there.")
        bound = replace(self._bind([chosen], "selected"), parts=tuple(p for p in parts if p["paths"]))
        reply = self._send(outcome.then, bound)
        if "open" in reply:
            none = f"There are no {safe_text(outcome.none_of)} here. " if outcome.none_of else ""
            sure = "The clear matches are ticked." if parts[0]["paths"] else "None is ticked, because no match is strong."
            reply["text"] = f"{none}These files look related to {subject}. {sure} Nothing has changed yet."
        reply.pop("used", None)
        if outcome.exact:
            reply["again"] = {"label": f"Only files of the type {subject}", "text": outcome.exact}
        return reply

    def _used_folders(self) -> list[str]:
        """Up to three folders that files were moved or copied to lately: by name where that is clear, else the path."""
        places, found = self.coordinator.places(), []
        for path in self.coordinator.tasks.recent_folders():
            name = os.path.basename(path)
            found.append(safe_text(name if places.folders_named(name) == [path] else path))
        return found[:3]

    def _duplicates_reply(self, outcome: DuplicatesOutcome) -> dict[str, Any]:
        """Identical files side by side, all of them: which stay, and which go to the Recycle Bin after a yes."""
        left = present.programs_left_out(outcome.in_programs)
        if outcome.result_set is None:
            reply = _reply(" ".join(p for p in (f"No two files in {safe_text(outcome.where)} are the same.", left) if p))
        else:
            own = self.coordinator.workspace_with(self._active_id())
            roots = tuple(r.path for r in own.roots) if own is not None else ()
            same = [present.same_files(group) for group in outcome.report.groups]
            for group in same:
                group["files"] = [{**f, "folder": safe_text(folder_label(f["path"], roots))} for f in group["files"]]
            everything = self.coordinator.fixed_set("Identical files", tuple(f["id"] for g in same for f in g["files"]))
            if isinstance(everything, Message):
                raise DesktopError(present.words(everything))
            plan = self.coordinator.recycle_plan(everything, [g["files"][0]["path"] for g in same])
            here = self._active_id()
            with self._lock:
                view = next((v for v in self._views.values() if v.data.get("same") and v.kind == "preview" and not v.data.get("ended")
                             and v.workspace_id == here), None)
            view = view or self._add(View(self._new_id("v"), "preview", "", "", here))
            view.result_set = outcome.result_set
            view.data = {"group": True, "same": same, "programs": left, "left_in": present.left_in_programs(outcome.left_in_programs),
                         "with_programs": outcome.with_programs}
            reply = {**self._preview_reply(plan, view=view), **_reply(present.duplicates_line(outcome.report, left))}
        return {**reply, "again": {"label": "Include program folders", "text": outcome.with_programs}} if outcome.with_programs else reply

    def _one_stays(self, view: View, without: Sequence[str]) -> None:
        """One file of every set stays, whatever the page sends, and each file must still be as it was when it was compared."""
        stay = {os.path.normcase(p) for p in without}
        for group in view.data["same"]:
            going = [f for f in group["files"] if os.path.normcase(f["path"]) not in stay]
            if not going:
                continue
            if not any(_unchanged(f, group["bytes"]) for f in group["files"] if f not in going):
                raise DesktopError(f"Nothing would be left of {going[0]['name']}: keep at least one. Nothing has changed.")
            if changed := next((f for f in going if not _unchanged(f, group["bytes"])), None):
                raise DesktopError(f"{changed['name']} changed or went away since it was compared. Find duplicates again. Nothing has changed.")
        if len(files.file_refs(self._db, wanted := {f["id"] for g in view.data["same"] for f in g["files"]
                                                    if os.path.normcase(f["path"]) not in stay})) != len(wanted):
            raise DesktopError("Some of those files are left out or gone by now. Find duplicates again. Nothing has changed.")

    def _with_lists(self, outcome: Any, lists: Sequence[tuple[str, ResultSet | None]]) -> dict[str, Any]:
        opened = [self._list_view(SearchOutcome(s), title) for title, s in lists if s is not None and s.items]
        words = present.cleanup(outcome) if isinstance(outcome, CleanupOutcome) else _COMMANDS_SAID.split(present.words(outcome))[0].strip()
        if opened:
            words += "\n\nTo change some of them, open " + ("a list" if len(opened) > 1 else "the list") + ", select files and tell me what to do."
        return {**_reply(words),
                "tabs": [{"id": v.id, "title": safe_text(v.title), "count": v.data["total"]} for v in opened]}

    # --- changes: preview, approval, undo -------------------------------------------------------------------------------

    def _instead_of(self, plan: Any, source: Sequence[str], able: bool) -> tuple[list[View], View | None]:
        """One choice has one open plan. (The plans this one takes the place of: the same kind
        of change to the same files; the plan that has it already: "make a folder X" while a move into the new X waits.)"""
        def touched(of: Any) -> set[str]:
            copying = of.spec.task_type is TaskType.COPY  # to another place it is another copy
            return {os.path.normcase(path) for op in of.preview.plan.operations if op.kind is not OperationKind.CREATE_FOLDER
                    and (path := op.destination if copying else op.source)}

        def created(of: Any) -> set[str]:
            return {os.path.normcase(op.destination) for op in of.preview.plan.operations if op.kind is OperationKind.CREATE_FOLDER and op.destination}

        def asked(of: Any) -> set[str]:
            return {os.path.normcase(item.path) for item in of.spec.selection.items} if of.spec.selection is not None else set()

        mine, new, here = touched(plan), created(plan), self._active_id()
        with self._lock:
            waiting = [v for v in self._views.values() if v.kind == "preview" and v.plan is not None and v.workspace_id == here
                       and not v.data.get("ended") and not v.data.get("failed") and not v.data.get("plan")]  # one from /plan is changed on its own page
        if new and not mine and (holds := next((v for v in waiting if v.pending is not None and touched(v.plan) and new <= created(v.plan)), None)):
            return [], holds
        old = [v for v in waiting if v.plan.spec.task_type is plan.spec.task_type and touched(v.plan) & mine
               or (theirs := created(v.plan)) and not touched(v.plan) and theirs <= new
               # one that can't be done waits for nothing: the same kind of change to the same files takes its tab
               or v.pending is None and v.plan.spec.task_type is plan.spec.task_type and asked(v.plan) & asked(plan)]
        return [v for v in old if able or v.pending is None], None  # what can't be done never takes a good plan away

    @staticmethod
    def _is_group(outcome: TaskPreviewOutcome, bound: _Bound | None) -> bool:
        """What was asked decides where a change is answered, never how many files it has: a set of files has a tab with
        ticks, one named thing stays in the chat."""
        spec = outcome.pending.spec
        if spec.task_type is TaskType.SORT:
            return True
        if spec.selection is None or spec.selection.source != "handle":
            return False
        return len(bound.result_set.items) > 1 if bound is not None and bound.sets else outcome.every or len(spec.selection.items) > 1

    def _with_others(self, outcome: TaskPreviewOutcome) -> tuple[TaskPreviewOutcome, list[dict[str, Any]]]:
        """"All Java files": the .java files are ticked, and other files about Java are listed below them, not ticked."""
        spec, programs = outcome.pending.spec, Programs(self.coordinator.places().roots)
        mine = [item.path for item in spec.selection.items]
        have = {os.path.normcase(p) for p in mine}
        others = [p for p in self.coordinator.also_about(outcome.about) if os.path.normcase(p) not in have and programs.folder_of(p) is None
                  and not (spec.destination and _within(p, spec.destination))]
        if not others:
            return outcome, []
        whole = replace(spec, selection=replace(spec.selection, items=(*spec.selection.items, *(ItemRef(p) for p in others))))
        name = safe_text(outcome.about.capitalize() if len(outcome.about) > 3 else outcome.about.upper())
        made = self.coordinator.leave_out(replace(outcome.pending, spec=whole), (*spec.without, *others))
        return replace(outcome, pending=made.pending), [{"label": f"{name} files", "paths": mine}, {"label": f"Other files about {name}", "paths": others}]

    def _preview_reply(self, outcome: TaskPreviewOutcome, bound: _Bound | None = None, view: View | None = None,
                       over: View | None = None) -> dict[str, Any]:
        kept: dict[str, Any] = {}
        if view is not None or over is not None:
            kept = {k: v for k, v in (view or over).data.items() if k in (_KEPT if view is not None else ("group", "parts"))}
            if over is not None and over.plan is not None and over.plan.spec.without:  # "copy them instead": of the ticked ones
                outcome = replace(outcome, pending=self.coordinator.leave_out(outcome.pending, over.plan.spec.without).pending)
        elif bound is not None and bound.parts:
            kept["parts"] = [{k: p[k] for k in ("label", "paths", "more") if k in p} for p in bound.parts]
            if out := [path for p in bound.parts if not p["ticked"] for path in p["paths"]]:
                outcome = replace(outcome, pending=self.coordinator.leave_out(outcome.pending, out).pending)
        elif outcome.about and outcome.pending.spec.task_type in (TaskType.MOVE, TaskType.COPY, TaskType.RECYCLE):
            outcome, kept["parts"] = self._with_others(outcome)
        undoes = outcome.preview.plan.undo_of_task or outcome.pending.spec.undo_task
        if undoes is not None and view is None and outcome.preview.approvable:  # in the place of the change it undoes
            with self._lock:
                done = next((v for v in self._views.values() if (v.before["data"] if v.before is not None else v.data if v.kind == "report" else {}).get("task") == undoes and v.workspace_id == self._active_id()), None)
            if done is not None:
                done.before = done.before or {"title": done.title, "data": done.data, "about": done.about}
                kept, view = {k: v for k, v in done.before["data"].items() if k in ("group", "same")}, done
        data, gone, same = present.preview(outcome), [], False
        data["group"] = self._is_group(outcome, bound)
        if bound is not None and bound.sets and not bound.parts:
            data["using"] = [{"label": safe_text(s.label), "count": len(s.files)} for s in bound.sets]
        source = tuple(s.view for s in bound.sets if s.view) if bound is not None else view.source if view is not None else ()
        data |= {k: v for k, v in kept.items() if v or k == "group"}
        if view is None:
            old, holds = self._instead_of(outcome.pending, source, data["approvable"])
            if holds is not None:
                return {**_reply("That folder is already part of this plan. It waits for your yes."), "open": self.show(holds.id)}
            if over is not None and data["approvable"] and over not in old:
                old.insert(0, over)
            view = old[0] if old else self._add(View(self._new_id("v"), "preview", data["token"], "", self._active_id()))
            for other in old[1:]:
                self.close_view(other.id)
                gone.append(other.id)
            same = bool(old) and view.pending is not None and view.data["operations"] == data["operations"]
            replaced = bool(old) and view.pending is not None and not same
        else:
            replaced = False
        view.kind, view.key, view.title = "preview", data["token"], data["title"]
        if undoes is not None and view.before is not None:
            view.title = f"Undo: {_plain_title(view.before['title'])}"
        elif data.get("same"):
            view.title = "Identical files"
        else:
            named = [o["from"] for o in data["operations"] if o["from"]]
            if len(named) == 1 and not data["group"]:  # one named thing goes by its name
                view.title = re.sub(r"\b1 (?:file|folder|item)\b", lambda _: os.path.basename(named[0]), view.title, count=1)
            view.title = re.sub(r"^Recycle (.+)$", r"Move \1 to the Recycle Bin", view.title)  # the same words as its button
        if undoes is None and view.data.get("plan"):  # no longer as it was approved: the same page, as things are now
            data["plan"] = self._plan_data(outcome.pending)
        data |= {"source": list(source), "title": safe_text(view.title)}
        view.data, view.pending = data, outcome.pending if data["approvable"] else None
        view.plan, view.source = outcome.pending, source
        text = "This plan already waits for your yes." if same else \
            "Here's the new plan. It replaces the old one. Nothing has changed yet." if replaced else \
            "Here's the plan. Nothing has changed yet." if data["approvable"] or data["none"] else \
            "This can't be done as it stands. The plan says why. Nothing has changed."
        if data["stale"]:
            text = f"Not done: {data['stale']}. Check the new plan."
        return {**_reply(text), "open": self.show(view.id), **({"gone": gone} if gone else {})}

    def _report_reply(self, outcome: TaskReportOutcome, view: View | None = None) -> dict[str, Any]:
        data = present.report(outcome.report)
        view = view or self._add(View(self._new_id("v"), "report", "", "", self._active_id()))
        answered = self._answered(view, outcome.report)
        data |= {"using": view.data.get("using", []), **{k: view.data[k] for k in ("group", "same", "plan") if k in view.data}}
        back = view.before is not None and data["ok"]
        view.title = f"Undone: {_plain_title(view.title)}" if back else f"{data['heading']}: {view.title}" if view.title else data["heading"]
        view.before = None
        view.kind, view.data, view.pending = "report", data, None
        done, total = data["done"], len(data["operations"])
        text = f"{data['heading']}: {done:,} of {total:,} steps." if done != total else \
            "Done. Everything is back where it was." if back else f"{data['heading']}."
        return {**_reply(text, not data["ok"]), "open": self.show(view.id), "changed": True, "updated": answered + self._reports_now(view)}

    def _answered(self, view: View, report: Any) -> list[dict[str, Any]]:
        """The other plans this finished change answers too: one about the same files, still waiting, can't be run any more
        and says why."""
        moved = {os.path.normcase(path) for r in report.results if r.state is OpState.DONE and r.kind is not OperationKind.CREATE_FOLDER
                 for path in (r.destination, r.source if r.kind is not OperationKind.COPY else None) if path}
        if not moved:
            return []
        with self._lock:
            waiting = [v for v in self._views.values() if v is not view and v.kind == "preview" and v.pending is not None and v.plan is not None
                       and any(path and os.path.normcase(path) in moved for op in v.plan.preview.plan.operations for path in (op.source, op.destination))]
            for v in waiting:
                v.pending = None
                v.data = {**v.data, "approvable": False, "ended": "Another change to these files was made since. Nothing was done from here."}
        return [self.show(v.id) for v in waiting]

    def _reports_now(self, latest: View) -> list[dict[str, Any]]:
        """The tabs of earlier changes that this one, an undo, altered: each says how its change stands now."""
        with self._lock:
            earlier = [v for v in self._views.values() if v.kind == "report" and v is not latest]
        updated = []
        for view in earlier:
            now = self.coordinator.tasks.report(view.data["task"])
            if now is None:
                continue
            data = {**present.report(now), **{k: view.data[k] for k in ("using", "undo_note", "group", "same", "plan") if k in view.data}}
            if (data["state"], data["done"]) != (view.data["state"], view.data["done"]):
                was = view.data["heading"]
                view.title, view.data = data["heading"] + view.title.removeprefix(was), data
                updated.append(self.show(view.id))
        return updated

    def _yes_or_no(self, text: str, tab: View | None) -> dict[str, Any] | None:
        """A typed yes or no is about the preview on screen, and only that one."""
        with self._lock:
            waiting = [v for v in self._views.values() if v.kind == "preview" and v.pending is not None
                       and v.workspace_id == self._active_id()]
        if not waiting or self._asking:
            return None
        if self.coordinator.pending_confirmation() not in (None, "task"):
            return None  # the assistant's own question (removing a workspace, installing a model)
        read = route(text, pending_confirmation=True)
        if read is None or read.kind not in _YES_NO:
            return None
        if tab in waiting and tab is not None:
            token = tab.data["token"]
            return self.approve(tab.id, token) if read.kind is RequestKind.APPROVE else self.reject(tab.id, token)
        return {**_reply("Check this plan first, then say yes or no."), "open": self.show(waiting[-1].id)}

    def _waiting(self, view_id: str, token: str) -> View:
        view = self._view(view_id)
        if view.pending is None or view.data.get("token") != token:
            raise DesktopError("That preview is no longer waiting for an answer. Nothing was done.")
        if view.workspace_id != self._active_id():  # the page opens it first: a yes never comes from another workspace
            raise DesktopError("That plan belongs to another workspace. Open it first. Nothing was done.")
        return view

    def approve(self, view_id: str, token: str) -> dict[str, Any]:
        """Run exactly the plan with this token. If the disk no longer matches it, nothing runs and the tab shows the
        new plan, which needs its own yes."""
        view = self._waiting(view_id, token)
        if view.data.get("same") and view.before is None:
            self._one_stays(view, view.plan.spec.without)
        pending, view.pending = view.pending, None  # one yes, one run
        self._risky = None
        try:
            outcome = self.coordinator.approve_task(pending)
        except Exception:
            view.data = {**view.data, "approvable": False, "failed": True}
            raise
        if isinstance(outcome, TaskPreviewOutcome):
            return self._preview_reply(outcome, view=view)
        if isinstance(outcome, TaskReportOutcome):
            view.about = moved_file(outcome.report)
            return self._report_reply(outcome, view)
        if isinstance(outcome, Message) and outcome.code == "tasks_locked":
            view.pending = pending  # nothing ran: another Syami window is changing files
        else:  # undone or cleared in another window since: this preview can't run any more
            view.data = {**view.data, "approvable": False}
        return {**_reply(present.words(outcome), True), "open": self.show(view.id)}

    def changing(self) -> list[int] | None:
        """How far the change running now is: [steps done, all steps]. None: none runs, or it has not begun."""
        return list(now) if (now := self.coordinator.tasks.progress) else None

    def leave_out(self, view_id: str, token: str, paths: Sequence[str]) -> dict[str, Any]:
        """The plan without these files (all of those left out by hand, [] for none), in the same tab. Nothing runs here."""
        view = self._view(view_id)
        if view.kind != "preview" or view.plan is None or view.data.get("token") != token or view.data.get("failed"):
            raise DesktopError("This plan is no longer current. Give the instruction again.")
        known = {os.path.normcase(p) for p in (*view.plan.spec.without, *(op.source for op in view.plan.preview.plan.operations if op.source),
                                               *(i.item for i in view.plan.preview.issues if i.item))}
        if {os.path.normcase(p) for p in paths} - known:
            raise DesktopError("Those files are not part of this plan.")
        if view.data.get("same"):
            self._one_stays(view, paths)
        self._risky = None
        self._preview_reply(self.coordinator.leave_out(view.plan, list(paths)), view=view)
        return self.show(view.id)

    def send_to(self, view_id: str, token: str, folder: str) -> dict[str, Any]:
        """The same plan into another folder, in the same place. It waits for its own yes."""
        view = self._going_somewhere(view_id, token)
        path, reason = self.coordinator.check_folder(folder)
        if path is None:
            raise DesktopError(reason or "Syami can’t use that folder.")
        return self._send_there(view, path)

    def name_folder(self, view_id: str, token: str, name: str) -> dict[str, Any]:
        """Another name for the folder this plan makes. A folder that is already there by that name is used, and shown so."""
        view, name = self._going_somewhere(view_id, token), name.strip().rstrip(". ")
        there = view.plan.spec.destination
        if os.path.isdir(there):
            raise DesktopError("That folder is already there, so the plan can’t give it another name.")
        if not usable_name(name):
            raise DesktopError(f"“{safe_text(name)}” can’t be a folder name. Leave out \\ / : * ? \" < > |" if name else "The folder needs a name.")
        return self._send_there(view, os.path.join(os.path.dirname(there), name))

    def _going_somewhere(self, view_id: str, token: str) -> View:
        view = self._view(view_id)
        if view.kind != "preview" or view.plan is None or view.data.get("token") != token or view.plan.spec.task_type not in (TaskType.MOVE, TaskType.COPY):
            raise DesktopError("This plan is no longer current. Give the instruction again.")
        return view

    def _send_there(self, view: View, path: str) -> dict[str, Any]:
        spec = replace(view.plan.spec, destination=path)
        self._preview_reply(self.coordinator.leave_out(replace(view.plan, spec=spec), spec.without), view=view)
        return self.show(view.id)

    def reject(self, view_id: str, token: str) -> dict[str, Any]:
        view = self._waiting(view_id, token)
        if view.before is not None:  # the undo is not wanted: the change is shown as it was
            view.kind, view.title, view.data, view.about = "report", view.before["title"], view.before["data"], view.before["about"]
            view.pending = view.plan = view.before = None
        else:
            self.close_view(view_id)
        if self.coordinator.pending_confirmation() == "task":
            self._handle(Request(RequestKind.REJECT, Source.COMMAND, "no"))
        return {**_reply("Okay. Nothing changed."), **({"open": self.show(view_id)} if view.kind == "report" else {"closed": view_id})}

    # --- /plan: files, filters and actions, chosen on a page of their own --------------------------------------------------

    def plan_start(self, plan: str, workspace: int) -> dict[str, Any]:
        """What the page offers to choose from: the folders and the kinds of files that are there."""
        own = self.coordinator.workspace_with(workspace)
        if own is None or workspace != self._active_id():
            raise DesktopError("Open the workspace first.")
        roots = [r.path for r in own.roots]
        with self._lock:
            self._plans[plan] = _Plan(workspace, tuple(roots))
        folders = [{"name": present.plan_place(path, roots), "path": path} for _, path in self.coordinator.plan_folders()]
        folders.sort(key=lambda f: f["name"].casefold())
        known = {f["path"] for f in folders}
        used = [path for path in self.coordinator.tasks.recent_folders() if path not in roots][:3]
        likely = set(files.places_for_files(self._db, own, [path for _, path in self.coordinator.plan_folders()]))
        return {"folders": [*({"name": present.plan_place(r, roots), "path": r} for r in roots), *folders,
                            *({"name": present.plan_place(p, roots), "path": p} for p in used if p not in known)],
                "used": used, "likely": [*roots, *(f["path"] for f in folders if f["path"] in likely and f["path"] not in used)], "types": self._plan_types(own)}

    def _plan_types(self, own: Any) -> list[dict[str, str]]:
        endings = files.extensions(self._db, own)
        groups: dict[str, list[str]] = {}
        for ending in endings:
            groups.setdefault(files.group_of(ending), []).append(ending or ".")
        named = [{"name": files.group_title(key) or key, "value": " ".join(found)} for key, found in groups.items() if key != "other"]
        single = [{"name": f"{ending[1:].upper()} files", "value": ending} for ending in sorted(e for e in endings if e and len(e) <= 8)
                  if groups[files.group_of(ending)] != [ending] or files.group_of(ending) == "other"]
        return sorted(named, key=lambda t: t["name"]) + single

    def plan_files(self, plan: str, clue: str, filters: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        kept = self._plan(plan)
        found = self.coordinator.plan_files(clue[:500], list(filters)[:20], kept.workspace)
        kept.sure, kept.less = tuple(f.id for f in found.sure), tuple(f.id for f in found.less)
        roots = kept.roots

        def rows(part: Sequence[Any]) -> list[dict[str, Any]]:
            return [{"id": f.id, "name": safe_text(f.name), "folder": present.plan_place(os.path.dirname(f.path), roots), "size": human_size(f.size)} for f in part[:_PLAN_ROWS]]
        return {"asked": found.asked, "count": len(found.sure), "sure": rows(found.sure), "less": rows(found.less), "read_as": safe_text(found.read_as),
                "in_programs": found.in_programs, "relax": list(found.relax) if found.relax else None}

    def plan_check(self, plan: str, ticks: Mapping[str, Any], steps: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """What the actions chosen so far would do to the ticked files. Only worked out: nothing waits for a yes."""
        made = self._plan_made(self._plan(plan), ticks, steps)
        return {**self._plan_data(made), "able": made.preview.approvable,
                "problem": next(({"code": i.code, "text": safe_text(i.message)} for i in made.preview.blocking), None)}

    def plan_review(self, plan: str, ticks: Mapping[str, Any], steps: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """The whole plan on one page, waiting for its yes. The same approval, revalidation and undo as any other change."""
        kept = self._plan(plan)
        if kept.workspace != self._active_id():
            raise DesktopError("That plan belongs to another workspace. Open it first. Nothing was done.")
        made = self._plan_made(kept, ticks, steps)
        if not made.preview.approvable:
            raise DesktopError(next((safe_text(i.message) for i in made.preview.blocking), "There is nothing to do.") + " Nothing has changed.")
        view = self._add(View(self._new_id("v"), "preview", "", "", self._active_id()))
        view.data = {"plan": True, "group": True}
        return self._preview_reply(TaskPreviewOutcome(made), view=view)["open"]

    def plan_close(self, plan: str) -> None:
        with self._lock:
            self._plans.pop(plan, None)

    def _plan(self, plan: str) -> _Plan:
        with self._lock:
            kept = self._plans.get(plan)
        if kept is None:
            raise DesktopError("That plan is closed. Type /plan to start a new one.")
        return kept

    def _plan_made(self, kept: _Plan, ticks: Mapping[str, Any], steps: Sequence[Mapping[str, Any]]) -> Any:
        """`ticks`: whether all of the certain files are ticked, those that differ from that, and the less certain ones ticked."""
        but, more = set(ticks.get("but") or ()), set(ticks.get("more") or ())
        ids = [i for i in kept.sure if (i in but) != bool(ticks.get("all"))] + [i for i in kept.less if i in more]
        if not ids:
            raise DesktopError("Tick the files first.")
        if [s.get("act") for s in steps] == ["delete"]:
            return self.coordinator.plan_steps(ids, "delete")
        made = []
        for step in steps:
            act, value = str(step.get("act") or ""), str(step.get("val") or "")
            if act in ("move", "copy") and step.get("fresh"):
                if not usable_name(value := value.strip()) or name_problem(value):
                    raise DesktopError(f"“{safe_text(value)}” can’t be a folder name.")
                value = os.path.join(self._plan_root(kept, ids), value)
            made.append(Step(act, value, str(step.get("by") or "")))
        if not steps_fit(tuple(s.action for s in made)):
            raise DesktopError("These actions don’t go together.")
        return self.coordinator.plan_steps(ids, made)

    def _plan_root(self, kept: _Plan, ids: Sequence[int]) -> str:
        """Where a new folder is made: in the workspace's folder, or, with several, in the one that most of the files are in."""
        if len(kept.roots) == 1:
            return kept.roots[0]
        paths = [ref.path for ref in files.file_refs(self._db, ids).values()]
        return max(kept.roots, key=lambda root: sum(_within(path, root) for path in paths))

    def _plan_data(self, made: Any) -> dict[str, Any]:
        own = self.coordinator.active_workspace()
        roots = tuple(r.path for r in own.roots) if own is not None else ()
        plan = made.preview.plan
        return {"ends": present.plan_ends(plan, roots, _PLAN_ROWS), "count": files_changed(plan.operations), "of": len(plan.selection.items) if plan.selection else 0,
                "made": [present.plan_place(op.destination, roots) for op in plan.operations if op.kind is OperationKind.CREATE_FOLDER and op.destination][:_PLAN_ROWS],
                "left": [{"name": safe_text(os.path.basename(i.item or "")), "text": safe_text(i.message)} for i in made.preview.warnings if i.item][:50]}

    def undo(self, task: int, finish: bool = False) -> dict[str, Any]:
        """An undo is a change like any other: a preview first."""
        text = f"/{'finish' if finish else 'undo'} {int(task)}"
        return self._send(text, None)

    def history(self) -> list[dict[str, Any]]:
        return present.history(self.coordinator.tasks.history(100))

    def clear_history(self) -> list[dict[str, Any]]:
        """What is left: a change that still needs the user's choice is kept."""
        self.coordinator.tasks.clear_history()
        return self.history()

    def show_change(self, view_id: str) -> dict[str, Any]:
        """The first thing a finished change moved or made, in File Explorer."""
        view = self._view(view_id)
        there = next((o["to"] for o in view.data.get("operations", ()) if o["from"] and o.get("ok") and o["to"] and os.path.lexists(o["to"])), None)
        if view.kind != "report" or there is None:
            raise DesktopError("Those files are not there any more.")
        if failed := self.coordinator.show_place(there):
            raise DesktopError(present.words(failed))
        return {"opened": safe_text(os.path.basename(os.path.dirname(there)))}

    # --- the quick search -----------------------------------------------------------------------------------------------

    def suggest(self, text: str) -> dict[str, Any] | None:
        """The "/" list over the chat box, asked with every letter."""
        return self.coordinator.suggest(text)

    def places(self) -> tuple[list[tuple[int | None, str]], int]:
        """The workspaces the quick search can look in, the open one chosen; with several, all of them together too."""
        listed: list[tuple[int | None, str]] = [(s.workspace.id, safe_text(s.workspace.name)) for s in self.coordinator.workspace_summaries()]
        at = next((i for i, (one, _) in enumerate(listed) if one == self._active_id()), 0)
        return ([*listed, (None, "All workspaces")] if len(listed) > 1 else listed), at

    def look_up(self, text: str, workspace_id: int | None) -> list[Found]:
        roots = tuple(r.path for s in self.coordinator.workspace_summaries() for r in s.workspace.roots if workspace_id in (None, s.workspace.id))
        return [Found(r.document_id, safe_text(r.document.filename), folder_label(r.document.path, roots), files.group_of(r.document.extension))
                for r in self.coordinator.look_up(text, workspace_id) if r.document is not None]

    def ask_for(self, text: str, workspace_id: int | None) -> None:
        """A search from the quick search, for the page to show in a tab: now, or as soon as there is a window."""
        self._asked_for = {"text": text, "workspace": workspace_id}

    def asked_for(self) -> dict[str, Any] | None:
        """That search, once."""
        asked, self._asked_for = self._asked_for, None
        return asked

    def open_found(self, document_id: int, explorer: bool = False) -> str:
        """What went wrong, or nothing."""
        outcome = self.coordinator.open_document(document_id, explorer)
        if outcome.done:
            return ""
        if outcome.confirm:
            return f"A {outcome.extension or 'risky'} file can change things on your computer, so it isn’t opened from here. Ctrl Enter shows it in its folder."
        return f"Not opened: {outcome.reason}."

    def quick(self, mode: str | None = None, keys: str | None = None, waiting: bool = False) -> dict[str, Any]:
        """When the shortcut key works (`off`, `open`: while Syami is open, `always`) and which it is. `works`: Windows gave it to us.
        `waiting`: new keys are about to be pressed, so the old ones rest until the next call; else Windows would keep them."""
        if self.shortcut is None:
            return {"can": False}
        if waiting:
            now = settings.load()
            self.shortcut({**now, "quick_keys": None})
            return {"can": True, "mode": now["quick"], "keys": now["quick_keys"], "works": True}
        if mode is not None or keys is not None:
            changes = {**({"quick": mode} if mode is not None else {}), **({"quick_keys": keys} if keys is not None else {})}
            if keys is not None and everyday(keys):
                self.shortcut(settings.load())
                raise DesktopError(f"Other programs use {keys} themselves. Add Shift or Alt, or choose other keys.")
            before = settings.load()
            try:
                after = settings.save(changes)
            except ValueError as error:
                self.shortcut(before)
                raise DesktopError("Use Ctrl, Alt or the Windows key together with a letter, a digit, Space or F1 to F12.") from error
            if not self.shortcut(after) and keys is not None and after["quick"] != "off":
                settings.save({"quick_keys": before["quick_keys"]})
                self.shortcut(before)
                raise DesktopError(f"Another program already uses {keys}. Choose other keys.")
        now = settings.load()
        return {"can": True, "mode": now["quick"], "keys": now["quick_keys"], "works": now["quick"] == "off" or self.shortcut(now)}

    # --- opening files ---------------------------------------------------------------------------------------------------

    def open_file(self, view_id: str, number: int, explorer: bool = False) -> dict[str, Any]:
        view = self._view(view_id)
        if view.result_set is None:
            raise DesktopError("This tab has no files to open.")
        reference = f"{view.result_set.handle}.{int(number)}"
        if view.data.get("same"):  # `number` is the file itself: the one kept has no number in the list of copies
            if int(number) not in {f["id"] for g in view.data["same"] for f in g["files"]}:
                raise DesktopError("That file is no longer in this list. Find duplicates again.")
            one = self.coordinator.fixed_set("one file", [int(number)])
            if isinstance(one, Message):
                raise DesktopError(present.words(one))
            reference = f"{one.handle}.1"
        self.coordinator.focus(view.result_set)
        with self.coordinator.beside():
            outcome = self._handle(Request(RequestKind.REFERENCE_ACTION, Source.COMMAND, reference,
                                           args=("explorer" if explorer else "open", reference)))
        if self._apart(view):
            self.coordinator.release(view.result_set)
        if not isinstance(outcome, OpenOutcome):
            raise DesktopError(present.words(outcome))
        return self._opened(outcome)

    def _opened(self, outcome: OpenOutcome) -> dict[str, Any]:
        name = safe_text(os.path.basename(outcome.path))
        if outcome.confirm:
            self._risky = (self._new_id("o"), "open_risky")
            return {"warning": {"token": self._risky[0], "name": name, "reason": safe_text(outcome.reason or ""),
                                "extension": outcome.extension}}
        if not outcome.done:
            raise DesktopError(f"{name} wasn't opened: {safe_text(outcome.reason or 'Windows could not open it')}.")
        return {"opened": name}

    def open_anyway(self, token: str) -> dict[str, Any]:
        """The yes to the warning just shown, and to no other."""
        outcome = self._go_ahead(token, "open_risky", "That warning is no longer current. Open the file again.")
        if not isinstance(outcome, OpenOutcome):
            raise DesktopError(present.words(outcome))
        return self._opened(outcome)

    def _go_ahead(self, token: str, action: str, otherwise: str) -> Any:
        """The yes to the warning with this token, about this action, while nothing else waits for one."""
        if self._risky != (token, action) or self.coordinator.pending_confirmation() != action:
            raise DesktopError(otherwise)
        with self.coordinator.beside():
            return self._handle(Request(RequestKind.APPROVE, Source.COMMAND, "yes"))

    # --- workspaces and settings ----------------------------------------------------------------------------------------------

    def _changed(self, outcome: Any) -> dict[str, Any]:
        if isinstance(outcome, Message):
            raise DesktopError(present.words(outcome))
        return self.overview()

    def pick_folders(self, title: str = "Choose one or more folders for Syami") -> dict[str, Any] | None:
        """The Windows folder window, for one or several folders; they are only checked, nothing is added."""
        if self._pick is None:
            raise DesktopError("The folder window isn't available here.")
        chosen = self._pick(title)
        if not chosen:
            return None
        good, not_done = [], []
        for one in [chosen] if isinstance(chosen, str) else chosen:
            path, reason = self.coordinator.check_folder(one)
            if path is None:
                not_done.append(f"{safe_text(one)}: {reason or 'Syami can’t use that folder.'}")
            else:
                good.append({"path": path, "name": os.path.basename(path.rstrip("\\/")) or path})
        if not good:
            raise DesktopError("\n".join(not_done))
        return {"folders": good, "not_done": not_done}

    def pick_folder(self) -> dict[str, Any] | None:
        """One folder: where files should go."""
        found = self.pick_folders("Choose where the files should go")
        return found["folders"][0] if found else None

    def pick_left_out(self, kind: str, paths: Sequence[str], left_out: Sequence[str] = ()) -> list[str] | None:
        """The Windows window for a folder or file inside `paths` that the new workspace leaves out; everything left out
        with it. Only checked: it is saved together with the workspace."""
        if self._pick_left_out is None or kind not in ("folder", "file") or not paths:
            raise DesktopError("That window isn't available here.")
        chosen = self._pick_left_out(kind, paths[0])
        if not chosen:
            return None
        out = list(left_out)
        for one in [chosen] if isinstance(chosen, str) else chosen:
            path, reason = self.coordinator.check_left_out(one, list(paths))
            if path is None:
                raise DesktopError(reason or "Syami can't leave that out.")
            out = with_left_out(out, path)
        return out

    def create_workspace(self, name: str, paths: Sequence[str], left_out: Sequence[str] = ()) -> dict[str, Any]:
        if not paths:
            raise DesktopError("Choose at least one folder.")
        return self._moved(self.coordinator.create_workspace(name.strip(), list(paths), list(left_out)))

    def use_workspace(self, workspace_id: int) -> dict[str, Any]:
        """Open this workspace: its conversation goes on where it was, and so do the previews waiting there."""
        if self.coordinator.open_workspace(workspace_id) is None:
            raise DesktopError("That workspace no longer exists.")
        self._follow()
        return self.overview()

    def _numbered(self, workspace_id: int) -> tuple[str, Any]:
        """A workspace by its place in the list: a name can be a number itself ("2")."""
        for number, summary in enumerate(self.coordinator.workspace_summaries(), 1):
            if summary.workspace.id == workspace_id:
                return str(number), summary.workspace
        raise DesktopError("That workspace no longer exists.")

    def rename_workspace(self, name: str, workspace_id: int | None = None) -> dict[str, Any]:
        """A new name for this workspace, or for the open one."""
        if not name.strip():
            raise DesktopError("Type a name for the workspace.")
        with self._meaning(workspace_id):
            return self._changed(self._command("workspaces", "rename", name.strip()))

    def remove_workspace(self, workspace_id: int | None = None) -> dict[str, Any]:
        """What removing this workspace (or the open one) means, and the token its yes needs: that yes is about this
        workspace only. Nothing is removed here."""
        active = self._numbered(workspace_id)[1] if workspace_id is not None else self.coordinator.active_workspace()
        if active is None:
            raise DesktopError("There is no workspace to remove.")
        outcome = self._command("workspaces", "remove", self._numbered(active.id)[0])
        if not isinstance(outcome, RemoveWorkspacePreview) or outcome.workspace.key != active.key:
            raise DesktopError(present.words(outcome))
        self._risky, self._removing = (self._new_id("o"), "remove_workspace"), active.id
        return {"token": self._risky[0], "name": safe_text(active.name), "files": outcome.documents,
                "rules": copy.gone_rules(outcome.rules).strip()}

    def remove_workspace_now(self, token: str) -> dict[str, Any]:
        outcome = self._go_ahead(token, "remove_workspace", "That question is no longer current. Nothing was removed.")
        self._follow()
        if self.coordinator.workspace_with(self._removing) is None:  # with its tabs and its conversation
            with self._lock:
                self._talks.pop(self._removing, None)
                self._views = {i: v for i, v in self._views.items() if v.workspace_id != self._removing}
        return self._changed(outcome)

    def _moved(self, outcome: Any) -> dict[str, Any]:
        """Nothing said or asked in one workspace is meant or answered in another: each has its own conversation."""
        self._follow()
        return self._changed(outcome)

    def workspace(self, workspace_id: int) -> dict[str, Any]:
        """One workspace's own settings page, whichever is open: its folders and what only it leaves out."""
        found = self._numbered(workspace_id)[1]
        return {"id": found.id, "name": safe_text(found.name),
                "folders": [{"path": safe_text(r.path), "name": safe_text(os.path.basename(r.path.rstrip("\\/")) or r.path)} for r in found.roots],
                "rules": [r for r in self._rules() if r["workspace"] == found.id],
                "status": indexing(self._command("status"), self.coordinator.workspace_start(True, found))}

    def add_folders(self, paths: Sequence[str], workspace_id: int | None = None) -> dict[str, Any]:
        """Add these folders to a workspace. One that can't be added is said, with the reason, and doesn't stop the rest."""
        return self._each_folder("add", paths, workspace_id)

    def remove_folders(self, paths: Sequence[str], workspace_id: int | None = None) -> dict[str, Any]:
        return self._each_folder("remove", paths, workspace_id)

    def _each_folder(self, do: str, paths: Sequence[str], workspace_id: int | None) -> dict[str, Any]:
        done, not_done = 0, []
        for path in paths:
            with self._meaning(workspace_id):  # read anew each time: the one before changed its folders
                outcome = self._command("folders", do, path)
            if isinstance(outcome, Message):
                not_done.append(f"{safe_text(path)}: {present.words(outcome)}")
            else:
                done += 1
        if not done:
            raise DesktopError("\n".join(not_done) or "Choose at least one folder.")
        return {**self.overview(), "done": done, "not_done": not_done}

    def _meaning(self, workspace_id: int | None) -> Any:
        return nullcontext() if workspace_id is None else self.coordinator.meaning(self._numbered(workspace_id)[1])

    def exclusions(self) -> dict[str, Any]:
        return {"rules": self._rules()}

    def _rules(self) -> list[dict[str, Any]]:
        active = self._active_id()
        return [{"id": r["id"], "text": safe_text(", ".join(r["patterns"])),
                 "own": r["source"] == "user", "on": r["enabled"], "note": safe_text(r["description"]),
                 "everywhere": r.get("workspace_id") is None, "workspace": r.get("workspace_id"),
                 "here": r.get("workspace_id") is not None and r.get("workspace_id") == active}
                for r in exclusion_rules(self._db)]

    def exclude(self, pattern: str = "", here: bool = True, workspace_id: int | None = None, patterns: Sequence[str] = ()) -> dict[str, Any]:
        """Leave files out; open tabs stop showing them at once (`show`)."""
        for one in patterns or (pattern,):
            with self._meaning(workspace_id):
                self._changed(self._command("exclude", "add", *(["-w"] if here else []), one))
        return self.exclusions()

    def include_again(self, rule_id: str) -> dict[str, Any]:
        self._changed(self._command("exclude", "remove", rule_id))
        return self.exclusions()

    def language(self, do: str = "") -> dict[str, Any]:
        """The language model's switch, and whether it could run now: installed, on and able to load are three things."""
        if do in ("on", "off"):
            self._command("llm", do)
            if self.coordinator.pending_confirmation() == "llm_on":  # little memory: the page has said so beside the switch
                self._handle(Request(RequestKind.APPROVE, Source.COMMAND, "yes"))
        now = self.coordinator.llm.status()
        room = getattr(self.coordinator.llm, "room", lambda: None)()
        return {"installed": now.state.value != "not_installed", "on": bool(now.enabled), "words": present.language_words(now, room)}

    def about(self) -> dict[str, Any]:
        """What Settings says about all workspaces, the models and the storage."""
        spaces = [s.workspace for s in self.coordinator.workspace_summaries()]
        each = [{"id": w.id, **files.totals(self._db, [w])} for w in spaces]
        for one in each:
            one["size"] = render._size(one["bytes"])
        together = files.totals(self._db, spaces)
        return {**condition(self._command("status"), self._command("models")), "workspaces": each,
                "together": {**together, "size": render._size(together["bytes"])}}


def _checked(progress: Any) -> float | None:
    """When all folders of the workspace were last looked through to the end. None: one of them never was."""
    ends = [folder.last_full_check_at for folder in progress.folders] if progress is not None else []
    return min(ends) if ends and None not in ends else None


def theme_title(words: str, samples: Sequence[str]) -> str:
    """A theme's name without the language model, the same on the overview and on its own page: the words its files share, or
    one file it is like. Never that file's name alone, as if it were the subject."""
    return words or (f"Files like {os.path.splitext(samples[0])[0]}" if samples else "Theme")


def _no_themes(found: grouping.Found) -> str:
    least = grouping.MIN_THEMES * grouping.MIN_ITEMS
    if found.reason == "few":
        return f"Themes need at least {least} files with different text. This workspace has {found.compared or 'none'}."
    return "No clear groups in these files."


def _short(path: str) -> str:
    return hashlib.sha256(os.path.normcase(path).encode()).hexdigest()[:16]


def _unchanged(file: dict[str, Any], size: int) -> bool:
    try:
        now = os.stat(file["path"])
    except OSError:
        return False
    return now.st_size == size and abs(now.st_mtime - file["modified"]) < 0.01


def _plain_title(title: str) -> str:
    """A change's title without how it went."""
    return re.sub(r"^(?:Done|Partly done|Undo|Undone|Partly undone|Interrupted|Needs your choice): ", "", title)


def _within(path: str, folder: str) -> bool:
    return os.path.normcase(path).startswith(os.path.normcase(folder.rstrip("\\/")) + os.sep)


def _reply(text: str, error: bool = False) -> dict[str, Any]:
    return {"text": safe_text(text), "error": error}


def _without_bar(line: str) -> str:
    return " ".join(re.sub(r" ▕[█░]*▏", "", re.sub(r" ▕[█░]*▏(?= \S)", ",", line)).replace("✓ ", "").replace("(/status)", "").split())
