"""Syami's sprite sheet: a replaceable, hand-authored text-grid format (D-089).

The artwork lives in `sprites.txt` next to this module, derived by hand from the owner's approved
reference (the purple voxel baby drake). Replacing that file changes the artwork without touching
code. The format:

    syami-sprites 1                      first line: format name and version
    # comment                            ignored, as are blank lines
    palette                              one colour per line: <char> #RRGGBB
      K #0B0814
    end
    frame mini.idle                      <set>.<name>; one row per line; '.' is transparent
      ..D......D..
    end
    animation mini.idle = idle:1.4 blink:0.15
                                         frames of that set with seconds each; one frame = static

Frames are drawn with half blocks, so two pixel rows make one terminal row; an odd height gets a
transparent row at the bottom. A sheet that is missing or invalid is reported once in the log and
Syami falls back to its built-in ASCII faces: the artwork can never stop a session.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import re

logger = logging.getLogger(__name__)

FORMAT = "syami-sprites"
VERSION = 1
SHEET_PATH = Path(__file__).with_name("sprites.txt")
TRANSPARENT = "."
MAX_WIDTH, MAX_HEIGHT = 64, 48
MIN_SECONDS, MAX_SECONDS = 0.05, 60.0
REQUIRED_ANIMATIONS = ("mini.idle", "full.idle")

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_NAME = re.compile(r"^[a-z]+\.[a-z0-9_]+$")


class SpriteSheetError(ValueError):
    """The sheet does not follow the format; the message names the line."""


@dataclass(frozen=True)
class Sprite:
    name: str
    pixels: tuple[tuple[str | None, ...], ...]  # rows of '#RRGGBB' or None (transparent)

    @property
    def width(self) -> int:
        return len(self.pixels[0]) if self.pixels else 0

    @property
    def height(self) -> int:
        return len(self.pixels)

    @property
    def rows(self) -> int:
        """Terminal rows needed (two pixel rows per row)."""
        return (self.height + 1) // 2


@dataclass(frozen=True)
class Animation:
    frames: tuple[tuple[str, float], ...]  # (full sprite name, seconds)

    @property
    def length(self) -> float:
        return sum(seconds for _, seconds in self.frames)

    @property
    def static(self) -> bool:
        return len(self.frames) == 1

    def frame_at(self, elapsed: float) -> tuple[str, float]:
        """The frame shown `elapsed` seconds into the animation (it loops), and the seconds until it changes.
        A static animation never changes (infinity)."""
        if self.static:
            return self.frames[0][0], float("inf")
        position = elapsed % self.length
        for name, seconds in self.frames:
            if position < seconds:
                return name, seconds - position
            position -= seconds
        return self.frames[-1][0], max(0.01, self.frames[-1][1])  # float rounding at the very end


@dataclass(frozen=True)
class SpriteSheet:
    palette: dict[str, str]
    sprites: dict[str, Sprite]
    animations: dict[str, Animation]

    def animation(self, set_name: str, expression: str) -> Animation:
        """The animation for an expression, or the set's idle animation when the sheet has none."""
        return self.animations.get(f"{set_name}.{expression}") or self.animations[f"{set_name}.idle"]

    def sprite(self, name: str) -> Sprite:
        return self.sprites[name]

    def max_rows(self, set_name: str) -> int:
        return max((s.rows for n, s in self.sprites.items() if n.startswith(set_name + ".")), default=0)

    def max_width(self, set_name: str) -> int:
        return max((s.width for n, s in self.sprites.items() if n.startswith(set_name + ".")), default=0)


def parse_sheet(text: str) -> SpriteSheet:
    lines = text.splitlines()
    if not lines or lines[0].strip() != f"{FORMAT} {VERSION}":
        raise SpriteSheetError(f"line 1: expected '{FORMAT} {VERSION}'")
    palette: dict[str, str] = {}
    sprites: dict[str, Sprite] = {}
    animation_lines: list[tuple[int, str, str]] = []
    block: str | None = None  # "palette" or a frame name
    rows: list[str] = []
    start = 0
    for number, raw in enumerate(lines[1:], start=2):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if block is None:
            if line == "palette":
                block = "palette"
            elif line.startswith("frame "):
                block, rows, start = line[6:].strip(), [], number
                if not _NAME.match(block):
                    raise SpriteSheetError(f"line {number}: frame names are <set>.<name> in lower case")
                if block in sprites:
                    raise SpriteSheetError(f"line {number}: frame {block} is defined twice")
            elif line.startswith("animation "):
                name, equals, body = line[10:].partition("=")
                if not equals or not _NAME.match(name.strip()):
                    raise SpriteSheetError(f"line {number}: expected 'animation <set>.<expression> = frame:seconds ...'")
                animation_lines.append((number, name.strip(), body.strip()))
            else:
                raise SpriteSheetError(f"line {number}: unexpected {line[:20]!r}")
            continue
        if line == "end":
            if block != "palette":
                sprites[block] = _sprite(block, rows, palette, start)
            block = None
            continue
        if block == "palette":
            parts = line.split()
            if len(parts) != 2 or len(parts[0]) != 1 or parts[0] == TRANSPARENT or not _HEX.match(parts[1]):
                raise SpriteSheetError(f"line {number}: a palette entry is '<char> #RRGGBB'")
            palette[parts[0]] = parts[1].upper()
        else:
            rows.append(line)
    if block is not None:
        raise SpriteSheetError(f"end of file: '{block}' is not closed with 'end'")
    animations = {name: _animation(name, body, sprites, number) for number, name, body in animation_lines}
    for required in REQUIRED_ANIMATIONS:
        if required not in animations:
            raise SpriteSheetError(f"the sheet has no 'animation {required}'")
    return SpriteSheet(palette, sprites, animations)


def _sprite(name: str, rows: list[str], palette: dict[str, str], line: int) -> Sprite:
    if not rows:
        raise SpriteSheetError(f"line {line}: frame {name} has no rows")
    width = len(rows[0])
    if len(rows) > MAX_HEIGHT or width > MAX_WIDTH:
        raise SpriteSheetError(f"line {line}: frame {name} is larger than {MAX_WIDTH}x{MAX_HEIGHT}")
    pixels = []
    for offset, row in enumerate(rows, start=1):
        if len(row) != width:
            raise SpriteSheetError(f"line {line + offset}: every row of {name} must be {width} wide")
        unknown = {c for c in row if c != TRANSPARENT and c not in palette}
        if unknown:
            raise SpriteSheetError(f"line {line + offset}: {''.join(sorted(unknown))!r} is not in the palette")
        pixels.append(tuple(None if c == TRANSPARENT else palette[c] for c in row))
    return Sprite(name, tuple(pixels))


def _animation(name: str, body: str, sprites: dict[str, Sprite], line: int) -> Animation:
    set_name = name.split(".")[0]
    frames = []
    for item in body.split():
        frame, colon, seconds_text = item.partition(":")
        full = f"{set_name}.{frame}"
        if full not in sprites:
            raise SpriteSheetError(f"line {line}: animation {name} uses an unknown frame {full}")
        try:
            seconds = float(seconds_text) if colon else 1.0
        except ValueError:
            raise SpriteSheetError(f"line {line}: {item!r} is not frame:seconds") from None
        if not MIN_SECONDS <= seconds <= MAX_SECONDS:
            raise SpriteSheetError(f"line {line}: frame times are {MIN_SECONDS} to {MAX_SECONDS} seconds")
        frames.append((full, seconds))
    if not frames:
        raise SpriteSheetError(f"line {line}: animation {name} has no frames")
    return Animation(tuple(frames))


_cache: dict[Path, SpriteSheet | None] = {}


def load_sheet(path: Path | None = None) -> SpriteSheet | None:
    """The sprite sheet, or None (logged once) when it is missing or invalid."""
    path = path or SHEET_PATH
    if path not in _cache:
        try:
            _cache[path] = parse_sheet(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, SpriteSheetError) as error:
            logger.warning("Mascot artwork unavailable (%s); using the plain-text faces.", error)
            _cache[path] = None
    return _cache[path]


# --- cells: what one terminal cell shows ------------------------------------------------------------

UPPER, LOWER, FULL = "▀", "▄", "█"  # ▀ ▄ █


@dataclass(frozen=True)
class Cell:
    char: str
    fg: str | None = None
    bg: str | None = None


def cells(sprite: Sprite) -> list[list[Cell]]:
    """The sprite as terminal cells: each cell shows two pixels, top as the foreground of '▀' and bottom
    as its background. A transparent pixel uses the terminal's own background."""
    pixels = list(sprite.pixels)
    if len(pixels) % 2:
        pixels.append(tuple(None for _ in range(sprite.width)))
    out: list[list[Cell]] = []
    for top_row, bottom_row in zip(pixels[0::2], pixels[1::2]):
        row = []
        for top, bottom in zip(top_row, bottom_row):
            if top is None and bottom is None:
                row.append(Cell(" "))
            elif top is None:
                row.append(Cell(LOWER, bottom))
            elif bottom is None or bottom == top:
                row.append(Cell(UPPER if bottom is None else FULL, top))
            else:
                row.append(Cell(UPPER, top, bottom))
        out.append(row)
    return out
