"""The conversational REPL (`syami lockin`; D-068, D-075, D-077, D-089).

prompt_toolkit owns only the input line (history, editing, keys); Rich prints everything else.

- **Start-up is non-blocking:** the banner and the prompt appear at once; the session coordinator
  loads models and starts background indexing on its own threads.
- **Ctrl+C:** on a typed line it clears the line; on an empty line the first press shows a hint and
  the second leaves. During a search it stops the search. A command that changes Syami's own data
  (adding or removing a folder or an exclusion) is finished first, since it is short and must not
  stop half-way.
- **History** is kept in memory for the session only: requests are not written to disk (D-064).
- **Workspaces** (D-094): with `prompts` (the real terminal), a first session without a workspace starts
  with onboarding, and `/workspaces`, `/folders add` (no path) and `/exclusions add` offer arrow-key
  choices and the Windows folder window (`interface/onboarding.py`). The start-up lines (D-121) say whether the
  active workspace was restored, name its folders, count its files and say what Syami is doing with them. Without
  `prompts` (tests, scripts) the typed commands work as usual.
- **Closing** (`_leave`, `_close`): while this window is preparing files, leaving asks first: Enter keeps it open
  until they are ready, STOP stops at a safe point. Nothing is prepared after Syami closes, and it says so.
- **The mascot** (`interface/mascot`) is presentation only: the start-up dragon, a one-line marker
  ("✦ Syami · summary") between each request and its answer, the small dragon while a turn runs, and
  `/mascot` answered by it (D-129).
- **The line under the input** shows indexing progress while files are prepared (`interface/progress.py`).
  Off, or in a terminal it cannot draw in, everything above works exactly the same.
"""
from __future__ import annotations

import logging
import threading
import time

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style
from rich.console import Console
from rich.text import Text

from syami.application.session.coordinator import Message, ModelState, Quit, SessionCoordinator
from syami.domain.request import Request, RequestKind
from syami.interface.mascot import Companion
from syami.interface.onboarding import Prompts, create_flow, exclusion_scope, folder_flow, workspace_menu
from syami.interface.progress import IndexProgress, describe
from syami.interface.render import render, render_message, render_workspace_start
from syami.interface.win_input import make_input

logger = logging.getLogger(__name__)

PROMPT = FormattedText([("#A855F7 bold", "› "), ("", "")])
# D-131: the empty input line says what it takes; the progress line is plain text, not a reverse-video bar.
PLACEHOLDER = FormattedText([("#6b6b6b", "search your files, ask about results, or give a task · /help")])
PROMPT_STYLE = Style.from_dict({"bottom-toolbar": "noreverse", "bottom-toolbar.text": "", "syami.progress": "#8a8a8a"})


def _key_bindings() -> KeyBindings:
    bindings = KeyBindings()

    @bindings.add("c-c")
    def _(event) -> None:
        buffer = event.app.current_buffer
        if buffer.text:
            buffer.reset()
        else:
            event.app.exit(exception=KeyboardInterrupt())

    return bindings


def _spinner_text(coordinator: SessionCoordinator, request: Request) -> str:
    if coordinator.interpreter_will_run(request):
        from syami.application.llm.runtime import LLMState

        loaded = coordinator.llm.status().state is LLMState.READY
        return "Thinking..." if loaded else "Thinking (getting ready, a few seconds)..."
    if request.kind in (RequestKind.SEARCH, RequestKind.ANSWER) or request.command == "broader":
        if coordinator.embedding_state is ModelState.LOADING:
            return "Searching (getting ready: the first search takes a few seconds longer)..."
        return "Searching..."
    if request.command == "llm" and request.args[:1] == ("test",):
        return "Starting the language model (a few seconds; longer the first time on a GPU)..."
    return "Working..."


def _run_with_progress(console: Console, coordinator: SessionCoordinator, request: Request,
                       companion: Companion | None = None):
    """A long, cancellable operation (a model import or verification): a progress bar; Ctrl+C asks
    it to stop at its next chunk, and it removes anything half-done."""
    from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn

    box: dict = {}

    def run() -> None:
        try:
            box["outcome"] = coordinator.handle(request)
        except Exception as error:  # reported below
            box["error"] = error

    bar = Progress(TextColumn("{task.description}"), BarColumn(), DownloadColumn(), TimeRemainingColumn(),
                   console=console, transient=True)
    shown = companion.working("Copying and checking", extra=bar) if companion is not None else bar
    with shown:
        task = bar.add_task("Copying and checking", total=None)
        # the file being worked on, or a retry notice from the downloader (D-134); 0 is an unknown total
        coordinator.progress = lambda done, total, name: bar.update(task, completed=done, total=total or None,
                                                                    description=name or "Copying and checking")
        worker = threading.Thread(target=run, name="SyamiLongCommand", daemon=True)
        worker.start()
        try:
            while worker.is_alive():
                try:
                    worker.join(0.1)
                except KeyboardInterrupt:
                    coordinator.cancel_current()
                    bar.update(task, description="Stopping")
        finally:
            coordinator.progress = None
    if "error" in box:
        raise box["error"]
    return box.get("outcome")


def _status(console: Console, companion: Companion | None, text: str):
    """Progress while a turn runs: Syami's strip, or the plain spinner without a mascot."""
    if companion is not None:
        return companion.working(text)
    return console.status(text, spinner="dots", spinner_style="brand")


def execute(console: Console, coordinator: SessionCoordinator, request: Request, companion: Companion | None = None):
    """Run one request with progress feedback and the Ctrl+C rules above. None when stopped."""
    if coordinator.is_cancellable(request):
        return _run_with_progress(console, coordinator, request, companion)
    if coordinator.is_write(request):
        box: dict = {}

        def run() -> None:
            try:
                box["outcome"] = coordinator.handle(request)
            except Exception as error:  # reported below
                box["error"] = error

        lane = coordinator.lane
        waiting = lane is not None and lane.busy
        text = "Finishing what Syami is doing in the background first..." if waiting else "Working..."
        worker = threading.Thread(target=run, name="SyamiCommand", daemon=True)
        worker.start()
        with _status(console, companion, text):
            while worker.is_alive():
                try:
                    worker.join(0.1)
                except KeyboardInterrupt:
                    console.print(Text("Finishing this safely first...", "muted"))
        if "error" in box:
            raise box["error"]
        return box.get("outcome")
    try:
        with _status(console, companion, _spinner_text(coordinator, request)):
            return coordinator.handle(request)
    except KeyboardInterrupt:
        console.print(Text("Stopped.", "muted"))
        return None


def _start(coordinator: SessionCoordinator, companion: Companion, animate: bool) -> None:
    """Start the session (it returns at once: models and indexing start on their own threads), then greet:
    a first-time user is welcomed into setting up a workspace, a returning one welcomed back."""
    from datetime import datetime

    from syami.interface import copy

    coordinator.start()
    first_time = not coordinator.workspace_summaries()
    companion.banner(animate=animate, greeting=copy.greeting(first_time, datetime.now().hour, coordinator.style()))


_EXCLUSION_SCOPE_FLAGS = ("-w", "--workspace", "--here")


def _interactive(text: str, console: Console, coordinator: SessionCoordinator, prompts: Prompts, run) -> bool:
    """Commands with an interactive form in the real terminal (D-094). True if handled here."""
    stripped = text.strip()
    words = stripped.lower().split()
    if words in (["/workspaces"], ["/workspace"], ["/ws"]):
        workspace_menu(console, coordinator, prompts, run)
        return True
    if words in (["/folders", "add"], ["/folder", "add"], ["/folders", "pick"], ["/folder", "pick"]):
        folder_flow(console, coordinator, prompts, run)
        return True
    if (len(words) > 2 and words[0] in ("/exclusions", "/exclude") and words[1] == "add"
            and words[2] not in _EXCLUSION_SCOPE_FLAGS):
        command = exclusion_scope(coordinator, prompts, stripped.split(None, 2)[2])
        if command is not None:
            run(command)
        return True
    return False


def _leave(console: Console, coordinator: SessionCoordinator, session: PromptSession) -> None:
    """The user wants to leave. Returns when Syami should close."""
    state = _closing_state(coordinator)
    if state == "elsewhere":
        render_message(console, Message("closing_elsewhere"))
    if state != "indexing":
        return
    question = "closing_question"
    while True:
        render_message(console, Message(question))
        question = "closing_again"
        try:
            answer = session.prompt("Enter or STOP: ", refresh_interval=1.0, style=PROMPT_STYLE, placeholder="").strip()
        except (KeyboardInterrupt, EOFError):  # pressed again to get out: the safe way out
            return
        if answer.upper() == "STOP" or not answer and _wait_until_ready(console, coordinator):
            return


def _closing_state(coordinator: SessionCoordinator) -> str:
    try:
        return coordinator.closing_state()
    except Exception as error:  # a question about progress must never keep Syami from closing
        logger.warning("Could not tell what closing would interrupt (%s).", type(error).__name__)
        return "none"


def _wait_until_ready(console: Console, coordinator: SessionCoordinator) -> bool:
    """Stay open until the files are prepared, or can't be for now. False when Ctrl+C asks for the choice again."""
    def line() -> str:
        busy = describe(coordinator.workspace_start(True))
        words = busy[1] if busy[0] in ("first_look", "looking", "reading") and busy[1] else "Preparing the last files"
        return f"{words}  (Ctrl+C to choose again)"

    try:
        with console.status(line(), spinner="dots", spinner_style="brand") as status:
            while _closing_state(coordinator) == "indexing":
                time.sleep(1.0)
                status.update(line())
    except KeyboardInterrupt:
        return False
    if coordinator.pending_work() == 0:
        render_message(console, Message("closing_ready"))
        return True
    snapshot = coordinator.lane.snapshot() if coordinator.lane is not None else None
    stopped = ((snapshot.last_result if snapshot else None) or {}).get("stopped")
    reason = ("there isn't enough free space" if stopped == "storage" else
              "a folder or some files can't be read at the moment")
    render_message(console, Message("closing_unfinished", {"reason": reason}))
    return True


def _close(console: Console, coordinator: SessionCoordinator, timeout: float = 30.0) -> None:
    """Stop background work at a safe point. Ctrl+C meanwhile closes at once: the next start recovers."""
    interrupted = _closing_state(coordinator) == "indexing"
    try:
        if coordinator.lane is not None and coordinator.lane.busy:
            with console.status(f"Stopping at a safe point. If the current step takes longer than {timeout:.0f} seconds, "
                                "Syami closes anyway and does that step again next time.", spinner="dots", spinner_style="brand"):
                stopped = coordinator.shutdown(timeout=timeout)
        else:
            stopped = coordinator.shutdown(timeout=timeout)
    except KeyboardInterrupt:
        stopped = False
        try:
            coordinator.shutdown(timeout=0.0)
        except KeyboardInterrupt:
            pass
    if not stopped:
        render_message(console, Message("closing_cut"))
    elif interrupted:
        render_message(console, Message("closing_stopped"))


def run_repl(console: Console, coordinator: SessionCoordinator, *, session: PromptSession | None = None,
             companion: Companion | None = None, animate: bool = True, prompts: Prompts | None = None) -> int:
    if companion is None:
        companion = Companion(console)
    unsubscribe = companion.attach(coordinator.events)
    try:
        _start(coordinator, companion, animate)
    except BaseException:
        unsubscribe()
        raise
    if session is None:
        session = PromptSession(input=make_input(), history=InMemoryHistory(), key_bindings=_key_bindings())

    def run_line(text: str) -> object | None:
        """Route, execute and render one line, as if typed. Returns the outcome."""
        request = coordinator.route(text)
        if request is None:
            return None
        try:
            outcome = execute(console, coordinator, request, companion)
        except Exception as error:
            logger.exception("A request failed (%s).", type(error).__name__)
            console.print(Text("Something went wrong with that request. Details are in Syami's log "
                               "(the logs folder of Syami's data folder).", "error"))
            return None
        if outcome is not None:
            companion.respond(outcome)  # the marker between the request and the answer (D-129)
            render(console, outcome)
            companion.after(outcome)
        return outcome

    restored = bool(coordinator.workspace_summaries())  # a workspace kept from an earlier session (D-121)
    created = False
    if prompts is not None and not restored:
        coordinator.notices()  # "no folders yet": onboarding answers it
        created = create_flow(console, coordinator, prompts, first_run=True)
    if not created:  # onboarding has just said what it created (D-129): not said twice
        render_workspace_start(console, coordinator.workspace_start(restored))
    progress = IndexProgress(coordinator).start()  # the line under the input while files are prepared (D-129)
    interrupted = False
    try:
        while True:
            for notice in coordinator.notices():
                render_message(console, notice)
            try:
                companion.prepare(session)
                progress.attach(session)  # a bottom line only while there is progress to show (D-131)
                text = session.prompt(companion.message(PROMPT), refresh_interval=1.0, style=PROMPT_STYLE,
                                      placeholder=PLACEHOLDER)
            except KeyboardInterrupt:
                if interrupted:
                    break
                interrupted = True
                console.print(Text("Press Ctrl+C again to leave, or type /quit.", "muted"))
                continue
            except EOFError:
                break
            interrupted = False
            if text.strip():
                companion.echo(text)
            reply = companion.command(text)
            if reply is not None:
                console.print(Text(reply))
                continue
            if prompts is not None and _interactive(text, console, coordinator, prompts, run_line):
                continue
            if isinstance(run_line(text), Quit):
                break
        _leave(console, coordinator, session)
    finally:
        progress.stop()
        unsubscribe()
        _close(console, coordinator)
    return 0
