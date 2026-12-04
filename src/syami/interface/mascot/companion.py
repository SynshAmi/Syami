"""Syami beside the conversation: the terminal side of the mascot (D-089; ASSISTANT_TASKS_MODELS §17.1).

**Presentation only.** It subscribes to the session's activity events and reads the user's key
presses; it never calls a service, never changes a decision and never delays work. Every entry point
is guarded: if drawing fails, the failure is logged once and the conversation carries on unchanged.
Turning it off (`/mascot off`) changes no behaviour.

Where Syami appears, and why it stays compact:
- **While you type:** two rows in prompt_toolkit's bottom toolbar, under the input line. The toolbar
  is drawn only while the prompt is active and erased when it finishes, so nothing animated reaches
  the scrollback. Short or narrow terminals get one plain line, very narrow ones nothing.
- **While a turn runs:** the same two rows replace the spinner (transient), with the progress text as
  the label.
- **At start-up:** the greeting with Syami beside it, after a wake animation of about 0.75 s that any
  key skips (the key is left for the input line). The final, still frame stays like the old banner.

Redraws happen only when the picture changes: the animator sleeps until the next frame, the end of
an outcome, or dozing off, and while asleep it waits for an event or a key.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
import logging
import sys
import threading
import time
from typing import Any

from rich.console import Console, ConsoleOptions, Group, RenderResult
from rich.live import Live

from syami.application.session.events import ActivityBus, ActivityEvent
from syami.interface.mascot.settings import MODES, STYLES, MascotSettings, load_settings, save_settings
from syami.interface.mascot.sprites import SpriteSheet, load_sheet
from syami.interface.mascot.state import Expression, MascotState
from syami.interface.mascot.view import Artist, banner, fit, strip, to_ptk, to_rich

logger = logging.getLogger(__name__)

MIN_ROWS_FOR_STRIP = 12  # shorter terminals get a one-line companion
_LOAD = object()


def supports_blocks(console: Console) -> bool:
    """Half-block sprites need colour (256 or true colour), Unicode output and a modern console."""
    if not console.is_terminal or console.legacy_windows or console.no_color:
        return False
    if console.color_system not in ("256", "truecolor"):
        return False
    return (console.encoding or "").lower().replace("-", "").startswith("utf")


def key_waiting() -> bool:
    """True when a key is waiting to be read; the key is not consumed."""
    try:
        if sys.platform == "win32":
            import msvcrt

            return bool(msvcrt.kbhit())
        import select

        return bool(select.select([sys.stdin], [], [], 0)[0])
    except Exception:
        return False


class Companion:
    def __init__(self, console: Console, settings: MascotSettings | None = None, *, sheet: Any = _LOAD,
                 clock: Callable[[], float] = time.monotonic, settings_file=None,
                 keys: Callable[[], bool] = key_waiting, sleep: Callable[[float], None] = time.sleep):
        self.console = console
        self._settings_file = settings_file
        self.settings = settings if settings is not None else load_settings(settings_file)
        self._sheet: SpriteSheet | None = load_sheet() if sheet is _LOAD else sheet
        self._clock = clock
        self._keys = keys
        self._sleep = sleep
        self._lock = threading.Lock()
        self.state = MascotState(clock())
        self.artist = Artist(self._style(), self._sheet)
        self._loop: Any = None  # the input line's event loop while a prompt runs
        self._tick: Any = None  # an asyncio.Event that wakes the animator
        self._base_style: Any = _LOAD
        self._failed = False

    # --- configuration ------------------------------------------------------------------------

    @property
    def interactive(self) -> bool:
        return self.console.is_terminal

    @property
    def enabled(self) -> bool:
        return self.interactive and self.settings.mode != "off" and not self._failed

    def _style(self) -> str:
        if self.settings.style in ("blocks", "ascii"):
            return self.settings.style
        return "blocks" if supports_blocks(self.console) else "ascii"

    def _failure(self, where: str, error: Exception) -> None:
        """Drawing failed: turn the mascot off for this session (logged once). The session goes on."""
        if not self._failed:
            logger.warning("The mascot stopped drawing (%s in %s); it is off for this session.",
                           type(error).__name__, where)
        self._failed = True

    # --- events -------------------------------------------------------------------------------

    def attach(self, bus: ActivityBus) -> Callable[[], None]:
        return bus.subscribe(self.on_event)

    def on_event(self, event: ActivityEvent) -> None:
        with self._lock:
            self.state.on_event(event, self._clock())
        self._poke()

    def _poke(self) -> None:
        """Wake the animator (thread-safe): the picture may have changed."""
        loop, tick = self._loop, self._tick
        if loop is not None and tick is not None:
            try:
                loop.call_soon_threadsafe(tick.set)
            except RuntimeError:  # the prompt's loop has just closed
                pass

    def _on_key(self, _sender: Any = None) -> None:
        with self._lock:
            now = self._clock()
            dozing = self.state.view(now).dozing
            self.state.key(now)
        if dozing:
            self._poke()

    # --- the input line ---------------------------------------------------------------------------

    def prepare(self, session: Any) -> Callable[[], None] | None:
        """Set up the prompt session for the next input line. Returns its `pre_run` hook, or None."""
        from prompt_toolkit.styles import Style, merge_styles

        if self._base_style is _LOAD:
            self._base_style = session.style
        if not self.enabled:
            session.bottom_toolbar = None
            session.style = self._base_style
            return None
        # The toolbar is drawn on the terminal's own background (prompt_toolkit's default is reversed).
        toolbar_style = Style.from_dict({"bottom-toolbar": "noreverse", "bottom-toolbar.text": ""})
        session.style = merge_styles([s for s in (self._base_style, toolbar_style) if s is not None])
        session.bottom_toolbar = self.toolbar
        return self._pre_run

    def toolbar(self) -> Any:
        from prompt_toolkit.formatted_text import FormattedText

        try:  # the terminal's size now, so a resize is followed at the next redraw
            from prompt_toolkit.application.current import get_app_or_none, get_app_session

            app = get_app_or_none()
            size = (app.output if app is not None else get_app_session().output).get_size()
            width, rows = size.columns, size.rows
        except Exception:
            width, rows = 80, 24
        try:
            return FormattedText(to_ptk(self.strip_lines(width - 1, 2 if rows >= MIN_ROWS_FOR_STRIP else 1)))
        except Exception as error:
            self._failure("toolbar", error)
            return FormattedText([])

    def strip_lines(self, width: int, height: int = 2, label: str | None = None):
        with self._lock:
            now = self._clock()
            view = self.state.view(now)
        return strip(self.artist, view, now, width, height, label)

    def _pre_run(self) -> None:
        try:
            from prompt_toolkit.application.current import get_app

            app = get_app()
            app.key_processor.before_key_press += self._on_key
            app.create_background_task(self._animate(app))
        except Exception as error:
            self._failure("pre_run", error)

    def next_change(self) -> float | None:
        with self._lock:
            now = self._clock()
            view = self.state.view(now)
            _, remaining = self.artist.frame("mini", view, now)
            return self.state.next_change(now, remaining)

    async def _animate(self, app: Any) -> None:
        import asyncio

        self._loop, self._tick = asyncio.get_running_loop(), asyncio.Event()
        try:
            while self.enabled:
                wait = self.next_change()
                try:
                    if wait is None:
                        await self._tick.wait()
                    else:
                        await asyncio.wait_for(self._tick.wait(), wait + 0.01)
                except TimeoutError:
                    pass
                self._tick.clear()
                app.invalidate()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._failure("animator", error)
        finally:
            self._loop = self._tick = None
            try:
                app.key_processor.before_key_press -= self._on_key
            except Exception:
                pass

    # --- while a turn runs ----------------------------------------------------------------------------

    @contextmanager
    def working(self, text: str, extra: Any = None) -> Iterator[None]:
        """Show progress while a turn runs: Syami's strip (with `extra` below it, e.g. a progress bar) or,
        when the mascot is off, the plain spinner (or just `extra`)."""
        if not self.enabled:
            if extra is not None:
                with Live(extra, console=self.console, refresh_per_second=8, transient=True):
                    yield
            else:
                with self.console.status(text, spinner="dots", spinner_style="brand"):
                    yield
            return
        live_strip = _LiveStrip(self, text)
        with Live(Group(live_strip, extra) if extra is not None else live_strip, console=self.console,
                  refresh_per_second=8, transient=True):
            yield

    # --- start-up ------------------------------------------------------------------------------------

    def banner(self, animate: bool = True) -> None:
        """The greeting with Syami beside it; the wake animation first when `animate`."""
        from syami.interface.render import render_banner

        if not self.enabled:
            render_banner(self.console)
            return
        try:
            width, height = self.console.size
            mode = self.settings.mode
            final = banner(self.artist, mode, None, width, height)
            set_name = "full" if mode == "full" and len(final) > 6 else "mini"
            frames = list(self.artist.animation(set_name, Expression.STARTUP).frames) if animate else []
            if not frames:
                self.console.print(to_rich(final))
                return
            with Live(to_rich(banner(self.artist, mode, frames[0][0], width, height)), console=self.console,
                      auto_refresh=False, transient=False) as live:
                for name, seconds in frames:
                    live.update(to_rich(banner(self.artist, mode, name, width, height)), refresh=True)
                    if self._wait_or_key(seconds):
                        break
                live.update(to_rich(final), refresh=True)
        except Exception as error:
            self._failure("banner", error)
            render_banner(self.console)

    def _wait_or_key(self, seconds: float) -> bool:
        """Wait up to `seconds`; True (skip the rest) as soon as a key is waiting or Ctrl+C is pressed."""
        deadline = self._clock() + seconds
        try:
            while self._clock() < deadline:
                if self._keys():
                    return True
                self._sleep(min(0.02, max(0.0, deadline - self._clock())))
        except KeyboardInterrupt:
            return True
        return False

    # --- /sleep, /wake, /mascot -----------------------------------------------------------------------

    def command(self, text: str) -> str | None:
        """The reply to a mascot command, or None when `text` is not one (it goes to the session)."""
        stripped = text.strip()
        if not stripped.startswith("/"):
            return None
        name, _, rest = stripped[1:].partition(" ")
        name, args = name.lower(), rest.lower().split()
        if name == "sleep" and not args:
            if not self.enabled:
                return "The mascot is off; /mascot compact turns it on."
            with self._lock:
                self.state.sleep()
            self._poke()
            return "Going to sleep. /wake wakes me; everything else works as usual."
        if name == "wake" and not args:
            if not self.enabled:
                return "The mascot is off; /mascot compact turns it on."
            with self._lock:
                self.state.wake(self._clock())
            self._poke()
            return "I'm up."
        if name == "mascot":
            return self._mascot(args)
        return None

    def _mascot(self, args: list[str]) -> str:
        usage = "Use /mascot full, compact or off; and /mascot blocks, ascii or auto for how Syami is drawn."
        if not args:
            if not self.interactive:
                return f"Mascot: {self.settings.mode} (not shown: this is not an interactive terminal)."
            drawn = "" if self.settings.mode == "off" else f", drawn with {self.artist.style}"
            note = " (the artwork is unavailable; see the log)" if self._sheet is None else ""
            return f"Mascot: {self.settings.mode}{drawn}{note}. {usage}"
        if len(args) != 1 or args[0] not in MODES + STYLES:
            return usage
        choice = args[0]
        settings = replace(self.settings, mode=choice) if choice in MODES else replace(self.settings, style=choice)
        saved = save_settings(settings, self._settings_file)
        self.settings = settings
        self._failed = False
        self.artist = Artist(self._style(), self._sheet)
        done = f"Mascot set to {choice}."
        if choice == "full":
            done += " The large Syami appears beside the greeting at start-up."
        if choice in ("blocks", "auto") and self._sheet is None:
            done += " The artwork is unavailable (see the log), so Syami is drawn as text."
        return done + (" Saved for next time." if saved else " Not saved (see the log); it applies to this session.")


class _LiveStrip:
    """The strip as a Rich renderable that redraws from the current state each refresh."""

    def __init__(self, companion: Companion, label: str):
        self.companion = companion
        self.label = label

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        try:
            height = 2 if console.size.height >= MIN_ROWS_FOR_STRIP else 1
            lines = self.companion.strip_lines(options.max_width - 1, height, self.label)
            yield to_rich(lines) if lines else fit(self.label, options.max_width - 1)
        except Exception as error:
            self.companion._failure("progress", error)
            yield self.label
