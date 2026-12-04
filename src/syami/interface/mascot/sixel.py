"""Sixel encoding of a picture (pure Python): a real bitmap in terminals that support it (Windows
Terminal 1.22 and later; DA1 reports attribute 4). Transparent pixels are left unpainted, so the
terminal's own background shows through.

The picture is drawn at one Sixel pixel per picture pixel with a 1:1 aspect ratio; Windows Terminal maps
Sixel pixels onto a 10x20 virtual cell, so a picture of w x h pixels covers ceil(w/10) columns and
ceil(h/20) rows (`cells`).
"""
from __future__ import annotations

from syami.interface.mascot.art import Picture

START = "\x1bP0;1;0q"  # P2=1: pixels not drawn keep the background
END = "\x1b\\"


def cells(picture: Picture, cell: tuple[int, int] = (10, 20)) -> tuple[int, int]:
    """(columns, rows) the picture covers for a cell of `cell` pixels."""
    return -(-picture.width // cell[0]), -(-picture.height // cell[1])


def _run(char: str, count: int) -> str:
    return f"!{count}{char}" if count > 3 else char * count


def encode(picture: Picture) -> str:
    symbols = list(picture.palette)
    index = {symbol: number for number, symbol in enumerate(symbols)}
    parts = [START, f'"1;1;{picture.width};{picture.height}']
    for number, symbol in enumerate(symbols):
        r, g, b = picture.palette[symbol]
        parts.append(f"#{number};2;{round(r * 100 / 255)};{round(g * 100 / 255)};{round(b * 100 / 255)}")
    for top in range(0, picture.height, 6):
        bands: dict[int, list[int]] = {}
        for offset in range(6):
            y = top + offset
            if y >= picture.height:
                break
            for x, symbol in enumerate(picture.rows[y]):
                if symbol in index:
                    bands.setdefault(index[symbol], [0] * picture.width)[x] |= 1 << offset
        for position, (number, bits) in enumerate(sorted(bands.items())):
            if position:
                parts.append("$")  # back to the start of this band for the next colour
            parts.append(f"#{number}")
            x, row = 0, []
            while x < picture.width:
                value, count = bits[x], 1
                while x + count < picture.width and bits[x + count] == value:
                    count += 1
                row.append(_run(chr(63 + value), count))
                x += count
            parts.append("".join(row).rstrip("?"))
        parts.append("-")
    parts.append(END)
    return "".join(parts)
