"""Terminal output set-up (D-075, D-077).

- Rich renders everything; markup in strings is never interpreted, so a filename like
  `[report].pdf` is shown as written (file-derived text is data).
- Output is UTF-8 when redirected or piped: Windows would otherwise write cp1252 and fail on
  non-Latin names (M1 finding).
"""
from __future__ import annotations

import sys
from typing import TextIO

from rich.console import Console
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


def make_console(file: TextIO | None = None, width: int | None = None, force_terminal: bool | None = None,
                 color_system: str | None = "auto") -> Console:
    return Console(file=file, width=width, force_terminal=force_terminal, color_system=color_system,  # type: ignore[arg-type]
                   theme=THEME, markup=False, highlight=False, emoji=False, soft_wrap=False)
