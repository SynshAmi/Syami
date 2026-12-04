"""Half-block drawing: two picture pixels per terminal cell, in 24-bit colour.

The upper pixel is the foreground of "▀" and the lower one its background; a cell with only the lower
pixel uses "▄", an empty cell a space. Transparent pixels show the terminal's background. The same
cells are produced for Rich (the banner, the progress strip) and for prompt_toolkit (the line above the
input), so Syami looks the same in both.
"""
from __future__ import annotations

from dataclasses import dataclass

from rich.style import Style
from rich.text import Text

from syami.interface.mascot.art import RGB, Picture

UPPER, LOWER = "▀", "▄"


@dataclass(frozen=True)
class Cell:
    char: str
    fg: RGB | None = None
    bg: RGB | None = None


def half_blocks(picture: Picture) -> list[list[Cell]]:
    """The picture as rows of cells (ceil(height / 2) rows of `width` cells)."""
    rows = []
    for top in range(0, picture.height, 2):
        row = []
        for x in range(picture.width):
            upper, lower = picture.pixel(x, top), picture.pixel(x, top + 1)
            if upper is not None:
                row.append(Cell(UPPER, upper, lower))
            elif lower is not None:
                row.append(Cell(LOWER, lower, None))
            else:
                row.append(Cell(" "))
        rows.append(row)
    return rows


def _hex(color: RGB) -> str:
    return "#{:02x}{:02x}{:02x}".format(*color)


def rich_line(row: list[Cell]) -> Text:
    text = Text()
    for cell in row:
        style = Style(color=_hex(cell.fg) if cell.fg else None, bgcolor=_hex(cell.bg) if cell.bg else None)
        text.append(cell.char, style)
    return text


def ptk_fragments(row: list[Cell]) -> list[tuple[str, str]]:
    fragments = []
    for cell in row:
        parts = []
        if cell.fg:
            parts.append(_hex(cell.fg))
        if cell.bg:
            parts.append("bg:" + _hex(cell.bg))
        fragments.append((" ".join(parts), cell.char))
    return fragments
