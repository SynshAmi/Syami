"""Syami's artwork (`art.txt`, format "syami-art 2"): pixel images with their own palettes.

    image <name> <width> <height>
    color <symbol> #rrggbb        (one per palette entry; "." is transparent)
    <height rows of <width> symbols>
    end

`full` is the start-up dragon (drawn as Sixel), `banner` the same dragon small enough for half-block
terminals, `mini` the head shown beside the latest response. A missing or damaged file gives None
(logged once): Syami then appears as text, and nothing else changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import logging
from pathlib import Path
import re

logger = logging.getLogger(__name__)

ART_PATH = Path(__file__).with_name("art.txt")
REQUIRED = ("full", "banner", "mini")
TRANSPARENT = "."
_COLOR = re.compile(r"^color (\S) #([0-9a-fA-F]{6})$")
_IMAGE = re.compile(r"^image (\w+) (\d+) (\d+)$")

RGB = tuple[int, int, int]


class ArtError(ValueError):
    """The art file is malformed; the message names the line."""


@dataclass(frozen=True)
class Picture:
    name: str
    width: int
    height: int
    palette: dict[str, RGB]
    rows: tuple[str, ...]

    def pixel(self, x: int, y: int) -> RGB | None:
        """The colour at (x, y), or None where transparent (or outside the picture)."""
        if not (0 <= x < self.width and 0 <= y < self.height):
            return None
        symbol = self.rows[y][x]
        return None if symbol == TRANSPARENT else self.palette[symbol]


def scaled(picture: Picture, height: int) -> Picture:
    """The picture at `height` pixels, nearest neighbour, aspect ratio kept (only ever smaller)."""
    if height >= picture.height:
        return picture
    width = max(1, round(picture.width * height / picture.height))
    rows = tuple("".join(picture.rows[y * picture.height // height][x * picture.width // width] for x in range(width))
                 for y in range(height))
    return Picture(picture.name, width, height, picture.palette, rows)


def parse_art(text: str) -> dict[str, Picture]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "syami-art 2":
        raise ArtError("line 1: expected 'syami-art 2'")
    pictures: dict[str, Picture] = {}
    index = 1
    while index < len(lines):
        line = lines[index].strip()
        index += 1
        if not line or line.startswith("#"):
            continue
        match = _IMAGE.match(line)
        if not match:
            raise ArtError(f"line {index}: expected 'image <name> <width> <height>'")
        name, width, height = match[1], int(match[2]), int(match[3])
        palette: dict[str, RGB] = {}
        while index < len(lines) and lines[index].startswith("color "):
            color = _COLOR.match(lines[index].strip())
            if not color or color[1] == TRANSPARENT:
                raise ArtError(f"line {index + 1}: expected 'color <symbol> #rrggbb'")
            value = color[2]
            palette[color[1]] = (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
            index += 1
        rows = lines[index:index + height]
        if len(rows) != height or index + height >= len(lines) or lines[index + height].strip() != "end":
            raise ArtError(f"image {name}: expected {height} rows, then 'end'")
        for number, row in enumerate(rows):
            if len(row) != width:
                raise ArtError(f"line {index + number + 1}: {len(row)} pixels, expected {width}")
            unknown = set(row) - set(palette) - {TRANSPARENT}
            if unknown:
                raise ArtError(f"line {index + number + 1}: unknown colour symbol {sorted(unknown)[0]!r}")
        pictures[name] = Picture(name, width, height, palette, tuple(rows))
        index += height + 1
    missing = [name for name in REQUIRED if name not in pictures]
    if missing:
        raise ArtError(f"missing image(s): {', '.join(missing)}")
    return pictures


@lru_cache(maxsize=4)
def load_art(path: Path | None = None) -> dict[str, Picture] | None:
    target = path or ART_PATH
    try:
        return parse_art(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ArtError) as error:
        logger.warning("Syami's artwork could not be loaded (%s: %s); Syami appears as text.",
                       type(error).__name__, error)
        return None
