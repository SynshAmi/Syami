"""Drawing Syami: the compact strip and the start-up banner, as terminal-neutral lines (D-089).

Every layout is a list of lines; a line is a list of spans `(text, Look)`. Two adapters turn them into
Rich `Text` (the banner, and the strip while a turn runs) and prompt_toolkit fragments (the strip
under the input line). Layouts never exceed the width they are given, and shrink in steps as the
terminal narrows: sprite and two lines, then plain text, then nothing.

Two styles:
- **blocks:** the sprite sheet drawn with half blocks in true colour (Rich and prompt_toolkit reduce
  the colours on terminals with fewer);
- **ascii:** a two-line plain-text face, for terminals without colour or block characters, and when
  the sprite sheet is missing.
"""
from __future__ import annotations

from dataclasses import dataclass

from rich.cells import cell_len
from rich.style import Style
from rich.text import Text

from syami.interface.copy import GREETING, TAGLINE
from syami.interface.mascot.sprites import Animation, SpriteSheet, cells
from syami.interface.mascot.state import Expression, View

BRAND, SOFT, DEEP, FLAME, MUTED = "#A855F7", "#D8B4FE", "#6B46C1", "#FFB143", "#9E9E9E"
GAP = 2  # columns between the face and its text


@dataclass(frozen=True)
class Look:
    fg: str | None = None
    bg: str | None = None
    bold: bool = False


Span = tuple[str, Look]
Line = list[Span]

LABELS = {
    Expression.STARTUP: "waking up",
    Expression.IDLE: "ready",
    Expression.SEARCHING: "searching",
    Expression.PROCESSING: "working",
    Expression.READING: "reading new files",
    Expression.FILE_OPERATION: "handling files",
    Expression.SUCCESS: "done",
    Expression.ERROR: "something went wrong",
    Expression.OFF_TOPIC: "off-topic",
    Expression.SLEEPING: "asleep",
}
# (Unicode, ASCII) marks beside the label, after the reference's accents (sparkle, ?, zZ, ...).
ACCENTS = {
    Expression.PROCESSING: ("…", "..."),
    Expression.READING: ("≡", "="),
    Expression.FILE_OPERATION: ("»", ">>"),
    Expression.SUCCESS: ("✦", "*"),
    Expression.ERROR: ("×", "x"),
    Expression.OFF_TOPIC: ("?", "?"),
    Expression.SLEEPING: ("zZ", "zZ"),
}

# --- the plain-text faces ---------------------------------------------------------------------------

ASCII_HORNS = " ^    ^ "
ASCII_EYES = {  # by frame name; a frame without an entry shows the idle face
    "idle": " o  o ", "breathe": " o  o ", "blink": " -  - ", "look_l": "o  o  ", "look_r": "  o  o",
    "read_l": "o  o  ", "read_r": " o  o ", "happy": " ^  ^ ", "oops": " >  < ", "think": " o  O ",
    "sleep": " -  - ", "half": " -  o ",
}
ASCII_WIDTH = 8
# Used when the sprite sheet is missing: still a face per expression, with a blink when idle.
BUILTIN_ASCII = {
    Expression.STARTUP: Animation((("mini.sleep", 0.3), ("mini.blink", 0.2), ("mini.idle", 0.3))),
    Expression.IDLE: Animation((("mini.idle", 5.0), ("mini.blink", 0.15))),
    Expression.SEARCHING: Animation((("mini.look_l", 0.35), ("mini.look_r", 0.35))),
    Expression.PROCESSING: Animation((("mini.idle", 1.0),)),
    Expression.READING: Animation((("mini.read_l", 0.6), ("mini.read_r", 0.6))),
    Expression.FILE_OPERATION: Animation((("mini.look_r", 0.45), ("mini.idle", 0.45))),
    Expression.SUCCESS: Animation((("mini.happy", 1.0),)),
    Expression.ERROR: Animation((("mini.oops", 1.0),)),
    Expression.OFF_TOPIC: Animation((("mini.think", 1.0),)),
    Expression.SLEEPING: Animation((("mini.sleep", 1.0),)),
}


def ascii_face(frame: str) -> list[str]:
    eyes = ASCII_EYES.get(frame.split(".", 1)[-1], ASCII_EYES["idle"])
    return [ASCII_HORNS, f"({eyes})"]


# --- frames ---------------------------------------------------------------------------------------------

class Artist:
    """Picks frames and draws them in one style. `sheet` is None when the artwork is unavailable."""

    def __init__(self, style: str, sheet: SpriteSheet | None):
        self.style = "blocks" if style == "blocks" and sheet is not None else "ascii"
        self.sheet = sheet

    @property
    def unicode(self) -> bool:
        return self.style == "blocks"

    def animation(self, set_name: str, expression: Expression) -> Animation:
        if self.sheet is None:
            return BUILTIN_ASCII.get(expression, BUILTIN_ASCII[Expression.IDLE])
        return self.sheet.animation(set_name, expression.value)

    def frame(self, set_name: str, view: View, now: float) -> tuple[str, float]:
        """The frame to show now and the seconds until the next one (inf when static)."""
        return self.animation(set_name, view.expression).frame_at(max(0.0, now - view.since))

    def face(self, frame: str) -> list[Line]:
        """A frame as lines. ASCII faces are two lines; sprites as tall as they are drawn."""
        if self.style == "ascii" or self.sheet is None or frame not in self.sheet.sprites:
            return [[(row, Look(BRAND))] for row in ascii_face(frame)]
        return [[(cell.char, Look(cell.fg, cell.bg)) for cell in row] for row in cells(self.sheet.sprite(frame))]

    def face_width(self, set_name: str) -> int:
        if self.style == "ascii" or self.sheet is None:
            return ASCII_WIDTH
        return self.sheet.max_width(set_name)

    def accent(self, expression: Expression) -> str:
        pair = ACCENTS.get(expression)
        return "" if pair is None else pair[0 if self.unicode else 1]


# --- layouts ------------------------------------------------------------------------------------------

def fit(text: str, cells_available: int) -> str:
    """`text` cut to the cells available (labels are Syami's own short strings)."""
    if cells_available <= 0:
        return ""
    out = ""
    for char in text:
        if cell_len(out + char) > cells_available:
            break
        out += char
    return out


def _pad(line: Line, width: int) -> Line:
    used = sum(cell_len(text) for text, _ in line)
    return line + [(" " * (width - used), Look())] if used < width else line


def strip(artist: Artist, view: View, now: float, width: int, height: int = 2, label: str | None = None,
          detail: str | None = None) -> list[Line]:
    """The compact companion: the face beside its label and a detail line.

    `label` replaces the expression's label (the progress text while a turn runs); `detail` the second
    line. Narrow or short terminals get one plain line, and a very narrow one nothing."""
    expression = view.expression
    title: Line = [("Syami", Look(BRAND, bold=True)), (" · " if artist.unicode else " - ", Look(MUTED))]
    words = label if label is not None else LABELS[expression]
    accent = artist.accent(expression)
    second = detail if detail is not None else default_detail(view, artist.unicode)
    face_width = artist.face_width("mini")
    text_width = width - face_width - GAP
    if height >= 2 and text_width >= 16:
        frame, _ = artist.frame("mini", view, now)
        face = artist.face(frame)
        first = _fit_line(title + [(words, Look(SOFT))] + ([(" " + accent, Look(FLAME))] if accent else []), text_width)
        lines = [_pad(face[0], face_width) + [(" " * GAP, Look())] + first,
                 _pad(face[1], face_width) + [(" " * GAP, Look())] + _fit_line([(second, Look(MUTED))], text_width)]
        return lines
    if width >= 12:
        return [_fit_line(title + [(words, Look(SOFT))] + ([(" " + accent, Look(FLAME))] if accent else []), width)]
    return []


def default_detail(view: View, unicode: bool = True) -> str:
    dot = " · " if unicode else " - "
    if view.expression is Expression.SLEEPING and not view.dozing:
        return f"/wake wakes me{dot}/help for commands"
    if view.dozing:
        return "dozing: any key wakes me"
    if view.background:
        return f"indexing in the background{dot}/status"
    return "/help for commands"


def _fit_line(line: Line, width: int) -> Line:
    out: Line = []
    left = width
    for text, look in line:
        piece = fit(text, left)
        if piece:
            out.append((piece, look))
            left -= cell_len(piece)
        if cell_len(piece) < cell_len(text):
            break
    return out


def banner(artist: Artist, mode: str, frame: str | None, width: int, height: int) -> list[Line]:
    """The start-up identity (D-089), as in the reference's start-up preview: Syami beside the wordmark,
    tagline and greeting. `full` draws the large sprite where it fits, else the compact face. `frame`
    is the face to draw (the wake animation's current frame); None draws the idle face."""
    wordmark: Line = [("Syami", Look(BRAND, bold=True)), (" ✦" if artist.unicode else " *", Look(FLAME))]
    tagline: Line = [(TAGLINE, Look(MUTED))]
    greeting: Line = [("> ", Look(DEEP)), (GREETING, Look(SOFT))]
    text_width = max(cell_len(TAGLINE), cell_len(GREETING) + 2)
    if mode == "full" and artist.style == "blocks" and artist.sheet is not None:
        sprite_frame = frame if frame and frame.startswith("full.") else "full.idle"
        face_width = artist.face_width("full")
        rows = artist.sheet.max_rows("full")
        if width >= face_width + 3 + text_width and height >= rows + 6:
            face = artist.face(sprite_frame)
            beside: dict[int, Line] = {}
            top = max(0, rows // 2 - 3)
            beside[top] = wordmark
            beside[top + 1] = tagline
            beside[top + 2] = [("──", Look(DEEP))]
            beside[top + 4] = greeting
            lines = [[]]
            for i in range(rows):
                row = _pad(face[i] if i < len(face) else [], face_width)
                lines.append(row + [(" " * 3, Look())] + beside.get(i, []))
            return lines + [[]]
    mini_frame = frame if frame and frame.startswith("mini.") else "mini.idle"
    face = artist.face(mini_frame)
    face_width = artist.face_width("mini")
    if width < face_width + GAP + text_width:
        return [[], _fit_line(wordmark, width), _fit_line(tagline, width), [], _fit_line(greeting, width), []]
    gap: Line = [(" " * GAP, Look())]
    return [[], _pad(face[0], face_width) + gap + wordmark, _pad(face[1], face_width) + gap + tagline, [], greeting, []]


# --- adapters -------------------------------------------------------------------------------------------

def to_rich(lines: list[Line]) -> Text:
    text = Text(no_wrap=True, overflow="crop", end="")
    for number, line in enumerate(lines):
        if number:
            text.append("\n")
        for piece, look in line:
            text.append(piece, Style(color=look.fg, bgcolor=look.bg, bold=look.bold) if look != Look() else None)
    return text


def ptk_style(look: Look) -> str:
    parts = []
    if look.fg:
        parts.append(f"fg:{look.fg}")
    if look.bg:
        parts.append(f"bg:{look.bg}")
    if look.bold:
        parts.append("bold")
    return " ".join(parts)


def to_ptk(lines: list[Line]) -> list[tuple[str, str]]:
    fragments: list[tuple[str, str]] = []
    for number, line in enumerate(lines):
        if number:
            fragments.append(("", "\n"))
        fragments.extend((ptk_style(look), piece) for piece, look in line)
    return fragments


def line_width(line: Line) -> int:
    return sum(cell_len(piece) for piece, _ in line)
