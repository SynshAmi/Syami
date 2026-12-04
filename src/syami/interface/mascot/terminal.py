"""What the terminal can draw, asked once at start-up (before the input line takes the keyboard).

- Sixel: the terminal's primary device attributes (DA1, `CSI c`) include 4.
- Cell size: `CSI 16 t` reports it in pixels (Windows Terminal: 20 x 10).
Both answers arrive as input, read here with a short timeout; a terminal that does not answer is
treated as "no Sixel". Only interactive, modern Windows consoles are asked.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import sys
import time
from typing import Callable

from rich.console import Console

_DA1 = re.compile(r"\x1b\[\?([\d;]*)c")
_CELL = re.compile(r"\x1b\[6;(\d+);(\d+)t")
TIMEOUT = 0.35


@dataclass(frozen=True)
class Capabilities:
    sixel: bool = False
    cell: tuple[int, int] = (10, 20)  # width, height in pixels


def parse_answers(text: str) -> Capabilities:
    da1 = _DA1.search(text)
    cell = _CELL.search(text)
    sixel = bool(da1) and "4" in (da1[1] if da1 else "").split(";")
    size = (int(cell[2]), int(cell[1])) if cell and int(cell[1]) > 0 and int(cell[2]) > 0 else (10, 20)
    return Capabilities(sixel, size)


def _read_windows(until: Callable[[str], bool], timeout: float) -> str:
    import msvcrt

    got, deadline = "", time.monotonic() + timeout
    while time.monotonic() < deadline:
        while msvcrt.kbhit():
            got += msvcrt.getwch()
            if until(got):
                return got
        time.sleep(0.005)
    return got


def probe(console: Console, timeout: float = TIMEOUT) -> Capabilities:
    """Ask the terminal. Never raises; an unanswered question means no Sixel."""
    if sys.platform != "win32" or not console.is_terminal or console.legacy_windows:
        return Capabilities()
    try:
        console.file.write("\x1b[c\x1b[16t")
        console.file.flush()
        answer = _read_windows(lambda text: bool(_DA1.search(text)) and bool(_CELL.search(text)), timeout)
    except Exception:
        return Capabilities()
    return parse_answers(answer)
