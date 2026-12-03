"""M1 round 2 (spike 4): the Rich mock-up (rich_repl_demo.py) with a prompt_toolkit input line.
Disposable; not product code. prompt_toolkit 3.0.53 + wcwidth 0.9.5 are NOT in the project
environment: they live in %LOCALAPPDATA%\\Syami-M1-spike\\pt (hash-verified wheels) and are put on
PYTHONPATH for this script only.

Adds to the Rich-only mock-up: persistent history (Up/Down, Ctrl+R search), slash-command
completion, Ctrl+C clears the line (twice on an empty line exits), Ctrl+D exits, multi-line paste
kept as one input, Rich output printed between prompts.

Interactive (Windows Terminal, then the legacy console: conhost.exe):
    set PYTHONPATH=%LOCALAPPDATA%\\Syami-M1-spike\\pt
    .venv\\Scripts\\python spikes\\m1\\cli\\ptk_repl_demo.py
Self-test without a console (pipe input, no screen):
    .venv\\Scripts\\python spikes\\m1\\cli\\ptk_repl_demo.py --selftest
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(Path(os.environ["LOCALAPPDATA"]) / "Syami-M1-spike" / "pt"))
sys.path.insert(0, str(HERE.parents[2]))

import prompt_toolkit  # noqa: E402  # pyrefly: ignore[missing-import]
from prompt_toolkit import PromptSession  # noqa: E402  # pyrefly: ignore[missing-import]
from prompt_toolkit.completion import WordCompleter  # noqa: E402  # pyrefly: ignore[missing-import]
from prompt_toolkit.history import FileHistory  # noqa: E402  # pyrefly: ignore[missing-import]
from prompt_toolkit.key_binding import KeyBindings  # noqa: E402  # pyrefly: ignore[missing-import]
from rich.console import Console  # noqa: E402

from spikes.m1.cli.rich_repl_demo import Session  # noqa: E402

COMMANDS = ["/help", "/status", "/folders", "/models", "/undo", "/history", "/exit"]
HISTORY = Path(os.environ["LOCALAPPDATA"]) / "Syami-M1-spike" / "history" / "repl_history.txt"
RESULTS = HERE.parents[0] / "results" / "ptk_selftest.json"


def make_session(history: Path, **kwargs) -> PromptSession:
    history.parent.mkdir(parents=True, exist_ok=True)
    kb = KeyBindings()

    @kb.add("c-c")
    def _(event) -> None:
        buf = event.app.current_buffer
        if buf.text:
            buf.reset()  # Ctrl+C clears a half-typed line instead of killing the session
        else:
            event.app.exit(exception=KeyboardInterrupt())

    return PromptSession(history=FileHistory(str(history)), completer=WordCompleter(COMMANDS, sentence=True),
                         complete_while_typing=True, key_bindings=kb, enable_history_search=False, **kwargs)


class PtkSession(Session):
    def __init__(self, console: Console):
        super().__init__(console, scripted=False)
        self.prompt = make_session(HISTORY)
        self.interrupts = 0

    def ask(self, prompt: str) -> str:
        while True:
            try:
                line = self.prompt.prompt([("class:prompt bold", prompt)])
                self.interrupts = 0
                return line
            except KeyboardInterrupt:
                self.interrupts += 1
                if self.interrupts >= 2:
                    return "/exit"
                self.c.print("[dim](Ctrl+C again to leave; nothing is running)[/]")
            except EOFError:
                return "/exit"


def selftest() -> dict:
    """Drive prompt_toolkit with pipe input and no screen; checks behaviour, not rendering."""
    from prompt_toolkit.input import create_pipe_input  # pyrefly: ignore[missing-import]
    from prompt_toolkit.output import DummyOutput  # pyrefly: ignore[missing-import]

    out: dict = {"prompt_toolkit": prompt_toolkit.__version__}
    history = Path(tempfile.mkdtemp(prefix="syami_m1_ptk_")) / "h.txt"
    long_path = "D:\\" + "\\".join(["Very long folder name with spaces"] * 9) + "\\[draft] notes (v2).txt"

    import threading
    import time

    def run(keys: str | list[str]) -> object:
        """Keys as one string, or as chunks sent 0.3 s apart (history loading and completion are
        asynchronous in prompt_toolkit, so a person's typing speed matters)."""
        chunks = [keys] if isinstance(keys, str) else keys
        with create_pipe_input() as pipe:
            session = make_session(history, input=pipe, output=DummyOutput())

            def feed() -> None:
                for chunk in chunks:
                    time.sleep(0.3)
                    pipe.send_text(chunk)
            threading.Thread(target=feed, daemon=True).start()
            try:
                return session.prompt("you › ")
            except KeyboardInterrupt:
                return "KeyboardInterrupt"
            except EOFError:
                return "EOFError"

    out["plain"] = run("find my notes about transformers\r")
    out["history_up_recalls_previous"] = run(["\x1b[A", "\r"]) == "find my notes about transformers"  # Up arrow
    out["history_persisted_to_file"] = "find my notes about transformers" in history.read_text(encoding="utf-8")
    out["tab_completes_slash_command"] = run(["/he", "\t", "\r"])
    out["ctrl_c_on_text_clears_line"] = run("half typed\x03find x\r")
    out["ctrl_c_on_empty_line"] = run("\x03")
    out["ctrl_d_on_empty_line"] = run("\x04")
    out["unicode_input"] = run("find Résumé 東京 notes 📄\r")
    out["markup_like_input_is_literal"] = run("rename [red]x[/] to y\r")
    out["long_path_input_exact"] = run(long_path + "\r") == long_path
    out["bracketed_paste_multiline_kept_as_one_input"] = run("\x1b[200~line one\r\nline two\x1b[201~\r")
    try:
        from prompt_toolkit.output.defaults import create_output  # pyrefly: ignore[missing-import]
        out["default_output_here"] = type(create_output()).__name__
    except Exception as exc:  # noqa: BLE001  (expected when there is no console)
        out["default_output_here"] = f"{type(exc).__name__}: {exc}"
    import shutil
    shutil.rmtree(history.parent)  # the self-test's own temporary history folder
    return out


def main() -> None:
    if "--selftest" in sys.argv:
        result = selftest()
        RESULTS.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        # Redirected stdout is cp1252 on Windows (not UTF-8): non-Latin names would raise here.
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return
    console = Console()
    PtkSession(console).run()
    console.print(f"[dim]terminal: legacy_windows={console.legacy_windows} color={console.color_system} "
                  f"encoding={console.encoding}; prompt_toolkit {prompt_toolkit.__version__}; history: {HISTORY.name}[/]")


if __name__ == "__main__":
    main()
