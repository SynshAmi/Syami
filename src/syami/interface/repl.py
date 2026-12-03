"""The conversational REPL (`syami lockin`; D-068, D-075, D-077, D-089).

prompt_toolkit owns only the input line (history, editing, keys); Rich prints everything else.

- **Start-up is non-blocking:** the banner and the prompt appear at once; the session coordinator
  loads models and starts background indexing on its own threads.
- **Ctrl+C:** on a typed line it clears the line; on an empty line the first press shows a hint and
  the second leaves. During a search it stops the search. A command that changes Syami's own data
  (adding or removing a folder or an exclusion) is finished first, since it is short and must not
  stop half-way.
- **History** is kept in memory for the session only: requests are not written to disk (D-064).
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
from syami.interface.render import render, render_banner, render_message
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


def execute(console: Console, coordinator: SessionCoordinator, request: Request):
    """Run one request with progress feedback and the Ctrl+C rules above. None when stopped."""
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
        with console.status(text, spinner="dots", spinner_style="brand"):
            while worker.is_alive():
                try:
                    worker.join(0.1)
                except KeyboardInterrupt:
                    console.print(Text("Finishing this safely first...", "muted"))
        if "error" in box:
            raise box["error"]
        return box.get("outcome")
    try:
        with console.status(_spinner_text(coordinator, request), spinner="dots", spinner_style="brand"):
            return coordinator.handle(request)
    except KeyboardInterrupt:
        console.print(Text("Stopped.", "muted"))
        return None


def run_repl(console: Console, coordinator: SessionCoordinator, *, session: PromptSession | None = None) -> int:
    render_banner(console)
    coordinator.start()
    if session is None:
        session = PromptSession(input=make_input(), history=InMemoryHistory(), key_bindings=_key_bindings())
    interrupted = False
    try:
        while True:
            for notice in coordinator.notices():
                render_message(console, notice)
            try:
                text = session.prompt(PROMPT)
            except KeyboardInterrupt:
                if interrupted:
                    break
                interrupted = True
                console.print(Text("Press Ctrl+C again to leave, or type /quit.", "muted"))
                continue
            except EOFError:
                break
            interrupted = False
            request = coordinator.route(text)
            if request is None:
                continue
            try:
                outcome = execute(console, coordinator, request)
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
        lane = coordinator.lane
        if lane is not None and lane.busy:
            console.print(Text("Stopping background indexing at a safe point...", "muted"))
        coordinator.shutdown(timeout=10.0)
    return 0
