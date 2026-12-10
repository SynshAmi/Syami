"""Syami in the terminal (redesign, 2026-12-05; presentation only).

- **Start-up:** one larger dragon beside the wordmark and what Syami does, drawn once. As a Sixel bitmap
  where the terminal supports it (Windows Terminal 1.22+), else in half blocks, else as text.
- **The latest response:** the small dragon with a one-line summary, in the input line's own area
  directly under the response. prompt_toolkit erases that area when the user presses Enter (and the
  input is echoed as plain text), so no mascot ever reaches the scrollback and there is no footer.
- **While a turn runs:** the same small dragon with the progress text, transient.
No animation, no roaming, no automatic sleep. `/mascot off` hides it, `/mascot on` brings it back.

It never calls a service or changes a decision. Every entry point is guarded: if drawing fails, the
failure is logged once, the mascot turns off for the session, and the conversation carries on.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
import logging
from typing import Any

from rich.console import Console, Group
from rich.live import Live
from rich.table import Table
from rich.text import Text

from syami.application.session.events import Activity, ActivityBus, ActivityEvent
from syami.interface import copy
from syami.interface.mascot import sixel
from syami.interface.mascot.art import Picture, load_art, scaled
from syami.interface.mascot.draw import half_blocks, ptk_fragments, rich_line
from syami.interface.mascot.settings import STYLES, MascotSettings, load_settings, save_settings
from syami.interface.mascot.terminal import Capabilities, probe

logger = logging.getLogger(__name__)
_LOAD = object()

BRAND, FLAME, SOFT, MUTED = "#A855F7", "#FFB143", "#D8B4FE", "#8B8B99"
MIN_WIDTH, MIN_ROWS = 44, 12  # below this the line above the input is plain text
SIDE_GAP = 4
BANNER_ROWS, MIN_BANNER_ROWS = 10, 5  # the start-up dragon's height in rows: compact, never dominating


def supports_blocks(console: Console) -> bool:
    """Half blocks need colour (256 or true colour), Unicode output and a modern console."""
    if not console.is_terminal or console.legacy_windows or console.no_color:
        return False
    if console.color_system not in ("256", "truecolor"):
        return False
    return (console.encoding or "").lower().replace("-", "").startswith("utf")


LISTENING = "listening"  # waiting for the next request; says nothing about indexing, shown on its own (D-121)


def summarize(outcome: Any) -> str:
    """One line about the latest response, for beside the small dragon."""
    from syami.application.session.coordinator import (
        DetailsOutcome, LLMTestOutcome, Message, SearchOutcome, WorkspacesOutcome)

    if isinstance(outcome, SearchOutcome):
        result_set = outcome.result_set
        count = len(result_set.items)
        where = "every workspace" if result_set.everywhere else (result_set.workspace or "your folders")
        if result_set.response.clarification is not None and not result_set.items:
            return "one question before I search"
        if not count:
            return f"nothing found in {where}"
        return f"found {count} file{'s' if count != 1 else ''} in {where}"
    if isinstance(outcome, DetailsOutcome):
        return f"details of {outcome.handle}.{outcome.number}"
    if isinstance(outcome, WorkspacesOutcome) and outcome.changed == "switched":
        return f"now in {outcome.name}"
    if isinstance(outcome, LLMTestOutcome):
        return "language model checked"
    if isinstance(outcome, Message) and outcome.error:
        return "that didn't work; see above"
    return LISTENING


class Companion:
    def __init__(self, console: Console, settings: MascotSettings | None = None, *, art: Any = _LOAD,
                 settings_file=None, capabilities: Callable[[Console], Capabilities] = probe):
        self.console = console
        self._settings_file = settings_file
        self.settings = settings if settings is not None else load_settings(settings_file)
        self._art: dict[str, Picture] | None = load_art() if art is _LOAD else art
        self._probe = capabilities
        self._caps: Capabilities | None = None
        self._failed = False
        self._summary = LISTENING
        self._indexing = False
        self._erasing = False  # the input line's area is erased on Enter: echo the input

    # --- configuration ------------------------------------------------------------------------

    @property
    def interactive(self) -> bool:
        return self.console.is_terminal

    @property
    def enabled(self) -> bool:
        return self.interactive and self.settings.shown and not self._failed

    def capabilities(self) -> Capabilities:
        if self._caps is None:
            wants_probe = self.settings.style in ("auto", "sixel") and self.enabled
            self._caps = self._probe(self.console) if wants_probe else Capabilities()
        return self._caps

    def banner_style(self) -> str:
        """"sixel", "blocks" or "text": how the start-up dragon is drawn here."""
        if self._art is None or self.settings.style == "text" or not supports_blocks(self.console):
            return "text"
        if self.settings.style == "blocks":
            return "blocks"
        return "sixel" if self.capabilities().sixel else "blocks"

    def mini_style(self) -> str:
        if self._art is None or self.settings.style == "text" or not supports_blocks(self.console):
            return "text"
        return "blocks"

    def _failure(self, where: str, error: Exception) -> None:
        if not self._failed:
            logger.warning("The mascot stopped drawing (%s in %s); it is off for this session.",
                           type(error).__name__, where)
        self._failed = True

    # --- events and outcomes ------------------------------------------------------------------

    def attach(self, bus: ActivityBus) -> Callable[[], None]:
        return bus.subscribe(self.on_event)

    def on_event(self, event: ActivityEvent) -> None:
        if event.background:
            self._indexing = event.activity is Activity.INDEXING

    def after(self, outcome: Any) -> None:
        """The response just shown: its summary goes beside the small dragon."""
        try:
            self._summary = summarize(outcome)
        except Exception as error:
            self._failure("summary", error)

    # --- start-up ------------------------------------------------------------------------------

    def _branding(self) -> list[Text]:
        return [Text.assemble(("Syami", f"bold {BRAND}"), (" ✦", FLAME)), Text(copy.TAGLINE, MUTED)]

    def banner(self, animate: bool = True, greeting: str | None = None) -> None:
        """The start-up identity, drawn once: the dragon, the wordmark and a short greeting. `animate` is
        kept for callers; nothing animates."""
        from syami.interface.render import render_banner

        greeting = greeting or copy.GREETING
        if not self.enabled:
            render_banner(self.console, greeting)
            return
        try:
            style = self.banner_style()
            if style == "sixel" and self._banner_sixel(greeting):
                return
            if style in ("sixel", "blocks") and self._banner_blocks(greeting):
                return
            render_banner(self.console, greeting)
        except Exception as error:
            self._failure("banner", error)
            render_banner(self.console, greeting)

    def _banner_sixel(self, greeting: str) -> bool:
        """Text first, then the image into the columns the text left free: the image is drawn last and
        nothing is ever written over it (writing over a Sixel's cells erases them). Lines stay short, so
        resizing the window does not re-wrap them through the image."""
        assert self._art is not None
        caps = self.capabilities()
        width, height = self.console.size
        rows_wanted = min(BANNER_ROWS, height - 6)  # keep the dragon compact; room for the prompt
        if rows_wanted < MIN_BANNER_ROWS:
            return False
        full = scaled(self._art["full"], rows_wanted * caps.cell[1])
        columns, rows = sixel.cells(full, caps.cell)
        text_column = columns + SIDE_GAP
        # Only the short wordmark sits beside the image: a long line there would re-wrap through the
        # image when the window is narrowed. The greeting goes below.
        beside = self._branding()
        if text_column + max(line.cell_len for line in beside) > width:
            return False
        top = max(0, (rows - len(beside)) // 2)
        out = self.console.file
        self.console.print()
        for row in range(rows):  # reserve the image's rows (scrolling now, not under the image)
            line = beside[row - top] if 0 <= row - top < len(beside) else None
            if line is not None and line.plain:
                out.write(f"\r\x1b[{text_column}C")
                out.flush()
                self.console.print(line, soft_wrap=True, end="")
            out.write("\n")
        out.write(f"\x1b[{rows}A\r")
        out.write(sixel.encode(full))  # covers columns 0..columns-1 of those rows; the cursor ends below
        out.write("\r")
        out.flush()
        self.console.print(Text(greeting, SOFT))
        return True

    def _banner_blocks(self, greeting: str) -> bool:
        assert self._art is not None
        picture = self._art["banner"]
        if self.console.height < picture.height // 2 + 6:
            picture = scaled(picture, max(8, (self.console.height - 6) * 2))
        art = Text("\n").join(rich_line(row) for row in half_blocks(picture))
        side = Group(*self._branding())
        self.console.print()
        if self.console.width >= picture.width + SIDE_GAP + 24:
            grid = Table.grid(padding=(0, SIDE_GAP))
            grid.add_row(art, side)
            self.console.print(grid)
        elif self.console.width >= picture.width:
            self.console.print(art)
            self.console.print(side)
        else:
            return False
        self.console.print(Text(greeting, SOFT))
        return True

    # --- the input line --------------------------------------------------------------------------

    def prepare(self, session: Any) -> None:
        """Set up the input line: no toolbar; true colour where the terminal has it; the area erased on
        Enter while the small dragon is shown (the REPL then echoes the input)."""
        from prompt_toolkit.output import ColorDepth

        session.bottom_toolbar = None
        self._erasing = self.enabled
        session.app.erase_when_done = self._erasing  # read by the Application, fixed when the session was built
        if self.console.color_system == "truecolor":
            session.color_depth = ColorDepth.TRUE_COLOR
        return None

    def message(self, base: Any) -> Any:
        """The prompt: the small dragon and the latest summary above `base` (the "› " line)."""
        if not self.enabled:
            return base

        def render() -> Any:
            from prompt_toolkit.formatted_text import FormattedText, to_formatted_text

            try:
                return FormattedText(self.region_fragments() + list(to_formatted_text(base)))
            except Exception as error:
                self._failure("prompt", error)
                return base
        return render

    def _size(self) -> tuple[int, int]:
        try:
            from prompt_toolkit.application.current import get_app_or_none, get_app_session

            app = get_app_or_none()
            size = (app.output if app is not None else get_app_session().output).get_size()
            return size.columns, size.rows
        except Exception:
            return self.console.size

    def _text_lines(self, label: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
        first = [(f"bold {BRAND}", "Syami"), (MUTED, " · "), (SOFT, label)]
        hint = "indexing in the background · /status" if self._indexing else (
            "/help for commands" if label == LISTENING else "")
        return first, [(MUTED, hint)]

    def region_fragments(self, label: str | None = None) -> list[tuple[str, str]]:
        """The lines above the input: the small dragon beside "Syami · <summary>" (or the text alone). Background
        indexing is said on its own, never folded into the summary: as the second line beside the dragon, or after
        the summary when only one line is drawn (D-121)."""
        width, rows = self._size()
        first, second = self._text_lines(label or self._summary)
        if self.mini_style() != "blocks" or width < MIN_WIDTH or rows < MIN_ROWS or self._art is None:
            indexing = [(MUTED, " · indexing in the background")] if self._indexing else []
            return first + indexing + [("", "\n")]
        mini = half_blocks(self._art["mini"])
        middle = len(mini) // 2 - 1
        fragments: list[tuple[str, str]] = []
        for number, row in enumerate(mini):
            fragments += ptk_fragments(row)
            if number == middle:
                fragments += [("", "  ")] + first
            elif number == middle + 1:
                fragments += [("", "  ")] + second
            fragments.append(("", "\n"))
        return fragments

    def echo(self, text: str) -> None:
        """The input as plain text, where the input line's area was erased."""
        if self._erasing:
            self.console.print(Text.assemble(("› ", f"bold {BRAND}"), (text, "")))

    # --- while a turn runs ----------------------------------------------------------------------------

    @contextmanager
    def working(self, text: str, extra: Any = None) -> Iterator[None]:
        if not self.enabled:
            if extra is not None:
                with Live(extra, console=self.console, refresh_per_second=8, transient=True):
                    yield
            else:
                with self.console.status(text, spinner="dots", spinner_style="brand"):
                    yield
            return
        strip = self._working_strip(text)
        with Live(Group(strip, extra) if extra is not None else strip, console=self.console,
                  refresh_per_second=4, transient=True):
            yield

    def _working_strip(self, text: str) -> Any:
        label = Text.assemble(("Syami", f"bold {BRAND}"), (" · ", MUTED), (text, SOFT))
        if self.mini_style() != "blocks" or self._art is None or self.console.width < MIN_WIDTH:
            return label
        mini = [rich_line(row) for row in half_blocks(self._art["mini"])]
        middle = len(mini) // 2 - 1
        return Text("\n").join(row + (Text("  ") + label if number == middle else Text(""))
                               for number, row in enumerate(mini))

    # --- /mascot --------------------------------------------------------------------------------------

    def command(self, text: str) -> str | None:
        """The reply to `/mascot ...`, or None when `text` is not one (it goes to the session)."""
        stripped = text.strip()
        name, _, rest = stripped[1:].partition(" ") if stripped.startswith("/") else ("", "", "")
        if name.lower() != "mascot":
            return None
        args = rest.lower().split()
        usage = "Use /mascot on or off (sleep and wake work too), or /mascot auto, sixel, blocks or text."
        if not args:
            state = "shown" if self.settings.shown else "hidden"
            drawn = f", drawn as {self.banner_style()}" if self.enabled else ""
            return f"Mascot: {state}{drawn}. {usage}"
        choice = {"sleep": "off", "wake": "on", "ascii": "text"}.get(args[0], args[0])
        if len(args) != 1 or choice not in ("on", "off") + STYLES:
            return usage
        settings = (replace(self.settings, shown=choice == "on") if choice in ("on", "off")
                    else replace(self.settings, style=choice))
        saved = save_settings(settings, self._settings_file)
        self.settings, self._failed, self._caps = settings, False, None
        done = {"on": "Syami is back.", "off": "Syami is hidden; /mascot on brings it back."}.get(
            choice, f"Mascot drawn as {choice}; the start-up dragon changes at the next start.")
        return done + ("" if saved else " (Not saved; it applies to this session.)")
