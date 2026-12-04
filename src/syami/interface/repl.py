"""The conversational REPL (`syami lockin`; D-068, D-075, D-077, D-089).

prompt_toolkit owns only the input line (history, editing, keys); Rich prints everything else.

- **Start-up is non-blocking:** the banner and the prompt appear at once; the session coordinator
  loads models and starts background indexing on its own threads.
- **Ctrl+C:** on a typed line it clears the line; on an empty line the first press shows a hint and
  the second leaves. During a search it stops the search. A command that changes Syami's own data
  (adding or removing a folder or an exclusion) is finished first, since it is short and must not
  stop half-way.
- **History** is kept in memory for the session only: requests are not written to disk (D-064).
- **The mascot** (`interface/mascot`) is presentation only: it follows the session's activity events,
  shows beside the input line and the progress, and answers `/sleep`, `/wake` and `/mascot` itself.
  Off, or in a terminal it cannot draw in, everything above works exactly the same.
"""
from __future__ import annotations

import logging
import threading

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.history import InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from rich.console import Console
from rich.text import Text

from syami.application.session.coordinator import ModelState, Quit, SessionCoordinator
from syami.domain.request import Request, RequestKind
from syami.interface.mascot import Companion
from syami.interface.render import render, render_message
from syami.interface.win_input import make_input

logger = logging.getLogger(__name__)

PROMPT = FormattedText([("#A855F7 bold", "› "), ("", "")])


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
    if request.kind in (RequestKind.SEARCH, RequestKind.ANSWER) or request.command == "broader":
        if coordinator.embedding_state is ModelState.LOADING:
            return "Searching (loading the search model, first time this session)..."
        return "Searching..."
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
        coordinator.progress = lambda done, total, name: bar.update(task, completed=done, total=total)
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
        text = "Waiting for background indexing to reach a safe point..." if waiting else "Working..."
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
    """Start the session while the greeting (and Syami's wake animation) is drawn: neither waits for the
    other, and the session's start-up events reach the mascot."""
    box: dict = {}

    def start() -> None:
        try:
            coordinator.start()
        except BaseException as error:  # re-raised on the caller's thread
            box["error"] = error

    starter = threading.Thread(target=start, name="SyamiSessionStart", daemon=True)
    starter.start()
    companion.banner(animate=animate)
    starter.join()
    if "error" in box:
        raise box["error"]


def run_repl(console: Console, coordinator: SessionCoordinator, *, session: PromptSession | None = None,
             companion: Companion | None = None, animate: bool = True) -> int:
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
    interrupted = False
    try:
        while True:
            for notice in coordinator.notices():
                render_message(console, notice)
            try:
                text = session.prompt(PROMPT, pre_run=companion.prepare(session))
            except KeyboardInterrupt:
                if interrupted:
                    break
                interrupted = True
                console.print(Text("Press Ctrl+C again to leave, or type /quit.", "muted"))
                continue
            except EOFError:
                break
            interrupted = False
            reply = companion.command(text)
            if reply is not None:
                console.print(Text(reply))
                continue
            request = coordinator.route(text)
            if request is None:
                continue
            try:
                outcome = execute(console, coordinator, request, companion)
            except Exception as error:
                logger.exception("A request failed (%s).", type(error).__name__)
                console.print(Text(f"Something went wrong ({type(error).__name__}). Details are in Syami's log.", "error"))
                continue
            if outcome is None:
                continue
            render(console, outcome)
            if isinstance(outcome, Quit):
                break
    finally:
        unsubscribe()
        lane = coordinator.lane
        if lane is not None and lane.busy:
            console.print(Text("Stopping background indexing at a safe point...", "muted"))
        coordinator.shutdown(timeout=10.0)
    return 0
