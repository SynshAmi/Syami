"""One Syami interface in its own process, driven line by line (tests/integration/test_one_shared_state.py). Not a test
module.

Usage: python tests/front_end_child.py cli|desktop <scratch folder> [hold <word>]

It is built as the product builds it (`SessionCoordinator()` for `syami lockin`, `DesktopSession(SessionCoordinator())`
for the window) on the data folder the environment gives. The embedder, the Recycle Bin and the retry interval are the
tests' own. Each line on stdin is a JSON list: `["say", text]` types a line in the CLI; `["call", method, {args}]`
calls the desktop as its page does; `["run", expression]` evaluates one with `c` (the coordinator) and `d` (the
desktop session). One JSON line comes back: `{"ok": value}` or `{"error": text}`. With `hold <word>`, a file task
whose operation names <word> prints `{"holding": true}` after its first durable step and waits for `<scratch>/go`.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
CODE = Path(os.environ.get("SYAMI_TEST_CODE") or ROOT / "src")  # a copy of the code laid out like a release
for entry in (CODE, ROOT, ROOT / "eval"):
    sys.path.insert(0, str(entry))


def _plain(value):
    return json.loads(json.dumps(value, default=lambda o: getattr(o, "__dict__", None) or str(o)))


def _print(value) -> None:
    print(json.dumps(value), flush=True)


def _said(c, text: str) -> dict:
    """A line typed in the terminal, and what the terminal would show for it."""
    import io

    from syami.interface.console import make_console
    from syami.interface.render import render

    outcome = c.handle(c.route(text))
    shown = io.StringIO()
    render(make_console(file=shown, width=300), outcome)
    return {"kind": type(outcome).__name__, "code": getattr(outcome, "code", None), "text": shown.getvalue()}


def main(kind: str, scratch: Path, held: str | None) -> int:
    from syami.application.session.coordinator import SessionCoordinator
    from syami.application.tasks.service import TaskService
    from syami.infrastructure.runtime.paths import default_sqlite_path
    from syami.interface.desktop.service import DesktopError, DesktopSession
    from tests.search_env import BagOfWordsEmbedder
    from tests.task_env import make_env

    def wait(op) -> None:
        if held and held in f"{op.source} {op.destination}":
            _print({"holding": True})
            deadline = time.monotonic() + 60
            while not (scratch / "go").exists() and time.monotonic() < deadline:
                time.sleep(0.02)

    # A child process started while a read of an inherited stdin pipe waits would wait too (Windows): the extraction
    # child must not get this one.
    commands = os.fdopen(os.dup(0), encoding="utf-8")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)

    env = make_env(scratch, hooks={"after_started": wait})
    c = SessionCoordinator(embedder=BagOfWordsEmbedder(), vision=None, interval_seconds=3600, owner_retry_seconds=0.5,
                           tasks=TaskService(default_sqlite_path(), env))
    d = DesktopSession(c) if kind == "desktop" else None
    d.start() if d is not None else c.start()
    _print({"ok": "started"})
    for line in commands:
        action, *args = json.loads(line)
        try:
            if action == "say":
                value = _said(c, *args)
            elif action == "call":
                value = getattr(d, args[0])(**(args[1] if len(args) > 1 else {}))
            elif action == "run":
                value = eval(args[0], {"c": c, "d": d, "os": os})  # noqa: S307 - the test's own expression
            else:
                break
            _print({"ok": _plain(value)})
        except DesktopError as error:
            _print({"error": str(error)})
        except Exception as error:
            _print({"error": f"{type(error).__name__}: {error}", "unexpected": True})
    c.shutdown(30)
    return 0


if __name__ == "__main__":  # the extraction child imports this file again
    sys.exit(main(sys.argv[1], Path(sys.argv[2]), sys.argv[4] if sys.argv[3:4] == ["hold"] else None))
