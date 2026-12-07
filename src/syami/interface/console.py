"""Terminal output set-up (D-075, D-077).

- Rich renders everything; markup in strings is never interpreted, so a filename like
  `[report].pdf` is shown as written (file-derived text is data).
- Output is UTF-8 when redirected or piped: Windows would otherwise write cp1252 and fail on
  non-Latin names (M1 finding).
"""
from __future__ import annotations

import re
import sys
from typing import TextIO

from rich.console import Console
from rich.segment import Segment
from rich.theme import Theme

THEME = Theme({
    "brand": "bold #A855F7",
    "brand.soft": "#D8B4FE",
    "brand.deep": "#6B46C1",
    "flame": "#FFB143",
    "muted": "grey62",
    "handle": "bold #D8B4FE",
    "warn": "#FFB143",
    "error": "bold #F87171",
    "ok": "#86EFAC",
})


def ensure_utf8_output(*streams: TextIO) -> None:
    """Reconfigure redirected streams to UTF-8. Interactive consoles already use Unicode APIs."""
    for stream in streams or (sys.stdout, sys.stderr):
        try:
            if not stream.isatty() and (getattr(stream, "encoding", "") or "").lower() not in ("utf-8", "utf8"):
                stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError, OSError):
            continue


# Characters that could take over or disguise the terminal when they come from file names or document text (D-112):
# C0/C1 controls (escape sequences, bells, carriage returns) and bidirectional overrides ("invoice‮fdp.exe" would
# show as "invoiceexe.pdf"). They are shown as a visible replacement; the real names are untouched for every operation.
_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f؜‎‏‪-‮⁦-⁩]")


def safe_text(text: str) -> str:
    return _UNSAFE.sub("�", text)


class SafeConsole(Console):
    """Rich renders everything (tables, previews, details) into text segments before it adds its own styling, so
    cleaning the segments here covers every piece of user data in one place without touching Rich's formatting."""

    def render(self, renderable, options=None):  # type: ignore[override]
        for segment in super().render(renderable, options):
            if segment.control or not segment.text or not _UNSAFE.search(segment.text):
                yield segment
            else:
                yield Segment(safe_text(segment.text), segment.style, segment.control)


def make_console(file: TextIO | None = None, width: int | None = None, force_terminal: bool | None = None,
                 color_system: str | None = "auto") -> Console:
    return SafeConsole(file=file, width=width, force_terminal=force_terminal, color_system=color_system,  # type: ignore[arg-type]
                       theme=THEME, markup=False, highlight=False, emoji=False, soft_wrap=False)
