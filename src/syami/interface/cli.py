"""The `syami` command (D-089).

    syami lockin                         start a conversational session
    syami search <query> [--json]        search once (the active workspace) and print the results
             [--all] [--broader] [--answer SPAN=READING ...]
    syami models [list]                  what Syami can do with its models, and what is installed
    syami models details                 every model and engine: size, licence, state
    syami models import <model> [path] [--yes]   copy a model in from a local file or folder, verified
    syami models verify [<model>]        re-check installed models against their pinned SHA-256
    syami models remove <model> [--yes]  delete Syami's copy of a model

`syami` on its own prints this usage. Data lives under %LOCALAPPDATA%\\Syami unless SYAMI_HOME is
set (D-022). Nothing here contacts the network (invariant 11).
"""
from __future__ import annotations

import argparse
import json
import os
import sys

USAGE_HINT = "Start a session with:  syami lockin"


def _quiet_libraries() -> None:
    """Keep third-party progress bars and warnings out of the conversation (they go nowhere useful)."""
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="syami", description="Syami: a local-first assistant for your files.",
                                     epilog=USAGE_HINT)
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("lockin", help="start a conversational session")
    search = commands.add_parser("search", help="search once and print the results")
    search.add_argument("query", nargs="+", help="what you remember about the file")
    search.add_argument("--json", action="store_true", help="print the full response as JSON")
    search.add_argument("--broader", action="store_true", help="relax preferences (the opted-in broader search)")
    search.add_argument("--all", dest="everywhere", action="store_true",
                        help="search every workspace (default: the active workspace)")
    search.add_argument("--answer", action="append", default=[], metavar="SPAN=READING",
                        help="answer a clarification, as given in the JSON options (e.g. 11=modified)")
    models = commands.add_parser("models", help="optional models: list, install (language or visual), or advanced "
                                                "import, verify, remove")
    models.add_argument("action", nargs="?", default="list", choices=["list", "details", "install", "import", "verify", "remove"])
    models.add_argument("model", nargs="?", help="install: language or visual; otherwise a catalog id, e.g. "
                                                 "all-minilm-l6-v2")
    models.add_argument("path", nargs="?", help="import: the file or folder to copy from (default: a copy found locally)")
    models.add_argument("--yes", action="store_true", help="confirm without asking (install, import, remove)")
    return parser


def run_models(args: argparse.Namespace) -> int:
    """Model management for scripts and set-up: the same coordinator path as `/models` in a session."""
    from syami.application.session.coordinator import (
        ImportPreview, InstallPreview, Message, ModelsInstalled, RemovePreview, SessionCoordinator)
    from syami.domain.request import Request, RequestKind, Source
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.interface.console import make_console
    from syami.interface.render import render

    configure_logging()  # why a download failed is kept there
    console = make_console()
    coordinator = SessionCoordinator(background=False)
    coordinator.start()
    words = [w for w in (args.action, args.model, args.path) if w]
    outcome = coordinator.handle(Request(RequestKind.COMMAND, Source.COMMAND, " ".join(words), command="models",
                                         args=tuple(words)))
    if isinstance(outcome, InstallPreview) and args.yes:  # already confirmed: no "Type yes" line (D-134)
        from syami.interface.render import render_install_preview

        render_install_preview(console, outcome.plan, ask=False)
    elif not (args.yes and isinstance(outcome, (ImportPreview, RemovePreview))):  # their question is answered
        render(console, outcome)
    if isinstance(outcome, (ImportPreview, RemovePreview, InstallPreview)):
        if not args.yes:
            console.print("Not done: add --yes to confirm (or use /models in a session).")
            return 1
        from syami.interface.repl import execute

        outcome = execute(console, coordinator, Request(RequestKind.APPROVE, Source.COMMAND, "--yes"))
        render(console, outcome)
    if isinstance(outcome, ModelsInstalled) and outcome.healthy is False:
        return 3  # installed, but the health check failed (setup reports it)
    if isinstance(outcome, ModelsInstalled) and outcome.failed:
        return 1
    return 1 if isinstance(outcome, Message) and outcome.error else 0


def _answers(pairs: list[str]) -> dict[int, str]:
    answers: dict[int, str] = {}
    for pair in pairs:
        span, _, reading = pair.partition("=")
        if not span.strip().isdigit() or not reading.strip():
            raise ValueError(f"--answer expects SPAN=READING, e.g. 11=modified (got {pair!r})")
        answers[int(span)] = reading.strip()
    return answers


def run_search(args: argparse.Namespace) -> int:
    from syami.application.session.coordinator import SessionCoordinator
    from syami.interface.console import make_console
    from syami.interface.json_output import response_to_dict
    from syami.interface.render import render_search

    try:
        answers = _answers(args.answer)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    coordinator = SessionCoordinator(background=False)
    coordinator.start()
    outcome = coordinator.search(" ".join(args.query), answers, args.broader, everywhere=args.everywhere)
    if args.json:
        sys.stdout.write(json.dumps(response_to_dict(outcome.result_set.response), ensure_ascii=False, indent=2) + "\n")
    else:
        render_search(make_console(), outcome, paged=False)
    return 0


def run_lockin() -> int:
    from syami.application.session.coordinator import SessionCoordinator
    from syami.infrastructure.runtime.logging_setup import configure_logging
    from syami.interface.console import make_console
    from syami.interface.repl import run_repl

    console = make_console()
    if not console.is_terminal:
        print("syami lockin needs an interactive terminal. For scripts, use: syami search <query> --json",
              file=sys.stderr)
        return 2
    configure_logging()
    from syami.interface.onboarding import terminal_prompts

    return run_repl(console, SessionCoordinator(), prompts=terminal_prompts())


def main(argv: list[str] | None = None) -> int:
    from syami.interface.console import ensure_utf8_output

    ensure_utf8_output()
    _quiet_libraries()
    args = _parser().parse_args(argv)
    from syami.infrastructure.runtime.owner_lock import SchemaUpgradeBlocked

    try:
        if args.command == "lockin":
            return run_lockin()
        if args.command == "search":
            return run_search(args)
        if args.command == "models":
            return run_models(args)
        _parser().print_help()
        return 0
    except SchemaUpgradeBlocked as error:
        print(str(error), file=sys.stderr)
        return 1
    except (BrokenPipeError, OSError) as error:
        # The reader of a pipe went away (`syami search ... | head`). Nothing to report on a closed pipe.
        if isinstance(error, BrokenPipeError) or getattr(error, "errno", None) == 22:
            try:
                sys.stdout = open(os.devnull, "w")  # noqa: SIM115 - let interpreter shutdown flush nowhere
            except OSError:
                pass
            return 0
        raise


if __name__ == "__main__":
    sys.exit(main())
