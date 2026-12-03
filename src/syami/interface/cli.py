"""The `syami` command (D-089).

    syami lockin                         start a conversational session
    syami search <query> [--json]        search once and print the results
             [--broader] [--answer SPAN=READING ...]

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
    search.add_argument("--answer", action="append", default=[], metavar="SPAN=READING",
                        help="answer a clarification, as given in the JSON options (e.g. 11=modified)")
    return parser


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
    outcome = coordinator.search(" ".join(args.query), answers, args.broader)
    if args.json:
        sys.stdout.write(json.dumps(response_to_dict(outcome.result_set.response), ensure_ascii=False, indent=2) + "\n")
    else:
        render_search(make_console(), outcome)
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
    return run_repl(console, SessionCoordinator())


def main(argv: list[str] | None = None) -> int:
    from syami.interface.console import ensure_utf8_output

    ensure_utf8_output()
    _quiet_libraries()
    args = _parser().parse_args(argv)
    try:
        if args.command == "lockin":
            return run_lockin()
        if args.command == "search":
            return run_search(args)
        _parser().print_help()
        return 0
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
