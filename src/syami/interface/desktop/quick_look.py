"""How the quick search looks: the glass of Syami's window, drawn with Pillow, because tkinter knows no gradients, no smooth
edges and no transparency. Pictures only: nothing here knows what is searched.

The glass is drawn once for a size. Around it lies a `Shell`: a window of its own behind the one with the text, whose picture may
be half transparent. It has the shadow and the round corners."""
from __future__ import annotations

import ctypes
from ctypes import wintypes as wt
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ASSETS = Path(__file__).with_name("web") / "assets"
WIDTH, HEAD, ROW, LAST = 690, 64, 54, 57  # of the glass, the line one types in, a file, and the row that shows all in Syami
EDGE = 6  # the text's window ends this far inside the glass: beyond it are the round corners, which belong to the shell
RADIUS = 18
MARGIN = 34  # around the glass, for its shadow

LOOKS: dict[str, dict[str, Any]] = {
    "dark": {"under": "#1B1A1F", "dusk": "#3A1E66", "lit": (.09, .031, .02, .07), "rim": .19, "edge": .12, "shadow": .5,
             "text": "#F3F2F6", "t2": "#D0CDD8", "soft": "#A6A3AF", "link": "#CDA6FF", "sel": "#3A2160", "caret": "#A968FF", "purple": "#8B3DF0", "bad": "#FF8E9E",
             "chip": ("#FFFFFF", .09), "patch": ("#FFFFFF", .12), "menu": "#36343C", "line": "#4A4751", "ink": "#00000077",
             "pdf": "#E57A7B", "word": "#74A5EE", "slides": "#E08A5E", "spreadsheet": "#62B988", "image": "#DDA04C", "code": "#A58CEB", "markdown": "#9BA1AF",
             "text_file": "#B7B2C2", "media": "#5FB7BD", "other": "#85828E"},
    "light": {"under": "#F6F4FA", "dusk": "#E3D0FB", "lit": (.72, .44, .58, .77), "rim": 1, "edge": .69, "shadow": .3,
              "text": "#1E1B26", "t2": "#3E3A49", "soft": "#645F70", "link": "#6519C7", "sel": "#EEE2FE", "caret": "#7A2BE2", "purple": "#7A2BE2", "bad": "#B0203E",
              "chip": ("#5A4C7A", .08), "patch": ("#7A2BE2", .11), "menu": "#FFFFFF", "line": "#D9D6E1", "ink": "#FFFFFFAA",
              "pdf": "#CB4A50", "word": "#2F74D0", "slides": "#C2602F", "spreadsheet": "#2A8F58", "image": "#BF7A17", "code": "#7852D6", "markdown": "#727888",
              "text_file": "#8A8499", "media": "#1F868D", "other": "#8E8A99"}}


def _rgb(colour: str) -> np.ndarray:
    return np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)


@lru_cache(maxsize=12)
def glass(look: str, wide: int, high: int, scale: float) -> Image.Image:
    """The sheet without its round corners: a little purple in one corner, and light across it."""
    colours = LOOKS[look]
    y, x = np.ogrid[0:high, 0:wide]
    x, y = x.astype(np.float32), y.astype(np.float32)
    sheet = np.broadcast_to(_rgb(colours["under"]), (high, wide, 3)).copy()

    def over(colour: str, much: np.ndarray) -> None:
        sheet[:] += (_rgb(colour) - sheet) * much[..., None]

    over(colours["dusk"], np.clip(1 - np.hypot(x / (520 * scale), y / (300 * scale)) / .78, 0, 1))
    across, down = .927, .375  # the light falls at 112 degrees, as in the window
    along = (x * across + y * down) / (wide * across + high * down)
    over("#FFFFFF", np.interp(along, (0, .34, .62, 1), colours["lit"]).astype(np.float32))
    return Image.fromarray(np.clip(sheet + .5, 0, 255).astype(np.uint8))


@lru_cache(maxsize=64)
def _round(wide: int, high: int, radius: int) -> Image.Image:
    big = Image.new("L", (wide * 4, high * 4))
    ImageDraw.Draw(big).rounded_rectangle((0, 0, wide * 4 - 1, high * 4 - 1), radius * 4, fill=255)
    return big.resize((wide, high), Image.Resampling.LANCZOS)


def patch(on: Image.Image, box: tuple[int, int, int, int], radius: int, colour: str, much: float = 1) -> None:
    """A rectangle with round corners, `much` of it opaque."""
    left, top, right, bottom = box
    mask = _round(right - left, bottom - top, radius)
    on.paste(colour, (left, top), mask if much == 1 else mask.point(lambda v: round(v * much)))


_LINES: dict[str, tuple[tuple[tuple[float, float], ...], ...]] = {  # on a field of 16 by 16, as the icons in the window
    "find": (((10.5, 10.5), (14, 14)),), "close": (((4, 4), (12, 12)), ((12, 4), (4, 12))), "down": (((4, 6.5), (8, 10.5), (12, 6.5)),),
    "go": (((3, 8), (13, 8)), ((9, 4), (13, 8), (9, 12))), "folder": (((2, 4.2), (6, 4.2), (7.4, 5.8), (14, 5.8), (14, 12.5), (2, 12.5), (2, 4.2)),),
    "open": (((9, 3), (13, 3), (13, 7)), ((13, 3), (7.5, 8.5)), ((7, 4), (3.5, 4), (3.5, 12.5), (12, 12.5), (12, 9)))}


@lru_cache(maxsize=64)
def icon(name: str, size: int, colour: str) -> Image.Image:
    fine = 6
    unit, mask = size * fine / 16, Image.new("L", (size * fine, size * fine))
    draw, thick = ImageDraw.Draw(mask), round(1.5 * size * fine / 16)
    for line in _LINES[name]:
        points = [(px * unit, py * unit) for px, py in line]
        draw.line(points, fill=255, width=thick, joint="curve")
        for px, py in (points[0], points[-1]):
            draw.ellipse((px - thick / 2, py - thick / 2, px + thick / 2, py + thick / 2), fill=255)
    if name == "find":
        draw.ellipse((2.5 * unit - thick / 2, 2.5 * unit - thick / 2, 11.5 * unit + thick / 2, 11.5 * unit + thick / 2), outline=255, width=thick)
    out = Image.new("RGBA", (size, size), colour)
    out.putalpha(mask.resize((size, size), Image.Resampling.LANCZOS))
    return out


@lru_cache(maxsize=48)
def sheet(colour: str, ink: str, scale: float) -> Image.Image:
    """A page with a folded corner, in the colour of its kind of file."""
    unit = scale * 6
    big = Image.new("RGBA", (round(16 * unit), round(19 * unit)), colour[:7] + "00")
    draw = ImageDraw.Draw(big)
    draw.polygon([(px * unit, py * unit) for px, py in ((1, 1), (10, 1), (15, 6), (15, 18), (1, 18))], fill=colour)
    for line in (10, 13.5):
        draw.line((4.5 * unit, line * unit, 11.5 * unit, line * unit), fill=ink, width=round(1.4 * unit))
    return big.resize((round(16 * scale), round(19 * scale)), Image.Resampling.LANCZOS)


@lru_cache(maxsize=12)
def surround(look: str, wide: int, high: int, scale: float) -> Image.Image:
    """What the shell shows: the glass with round corners and a fine edge, and its shadow."""
    colours, px = LOOKS[look], lambda n: round(n * scale)
    margin, radius = px(MARGIN), px(RADIUS)
    size, at = (wide + 2 * margin, high + 2 * margin), (margin, margin)
    mask = _round(wide, high, radius)
    small = Image.new("L", (size[0] // 4, size[1] // 4))  # a soft shadow needs no detail
    small.paste(mask.resize((wide // 4, high // 4)), (at[0] // 4, at[1] // 4 + px(9) // 4))
    shade = small.filter(ImageFilter.GaussianBlur(px(11) / 4)).resize(size, Image.Resampling.BILINEAR).point(lambda v: round(v * colours["shadow"]))
    out = Image.new("RGBA", size, "#000000")
    out.putalpha(shade)
    face = glass(look, wide, high, scale).copy()
    line = max(1, px(1))
    rim = Image.new("L", (wide, high), 255)
    rim.paste(0, (line, line), _round(wide - 2 * line, high - 2 * line, radius - line))
    face.paste("#FFFFFF", (0, 0), rim.point(lambda v: round(v * colours["edge"])))
    top = rim.crop((0, 0, wide, line)).point(lambda v: round(v * (colours["rim"] - colours["edge"])))
    face.paste("#FFFFFF", (0, 0), top)
    sheet_ = face.convert("RGBA")
    sheet_.putalpha(mask)
    out.alpha_composite(sheet_, at)
    return out


class Shell:
    """A window that is only a picture, each point as transparent as it says. It takes no click and never the keyboard. Made,
    moved and freed on the thread of the quick search."""

    def __init__(self) -> None:
        self._user, self._gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        user, gdi = self._user, self._gdi
        user.CreateWindowExW.restype, user.GetDC.restype = wt.HWND, wt.HDC
        user.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, *[ctypes.c_int] * 4, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        user.GetDC.argtypes, user.ReleaseDC.argtypes = [wt.HWND], [wt.HWND, wt.HDC]
        user.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, wt.LPVOID, wt.LPVOID, wt.HDC, wt.LPVOID, wt.DWORD, wt.LPVOID, wt.DWORD]
        user.ShowWindow.argtypes, user.DestroyWindow.argtypes = [wt.HWND, ctypes.c_int], [wt.HWND]
        gdi.CreateCompatibleDC.restype, gdi.CreateCompatibleDC.argtypes = wt.HDC, [wt.HDC]
        gdi.CreateDIBSection.restype = wt.HBITMAP
        gdi.CreateDIBSection.argtypes = [wt.HDC, wt.LPVOID, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
        gdi.SelectObject.restype, gdi.SelectObject.argtypes = wt.HGDIOBJ, [wt.HDC, wt.HGDIOBJ]
        gdi.DeleteObject.argtypes, gdi.DeleteDC.argtypes = [wt.HGDIOBJ], [wt.HDC]
        # layered, clicks go through, no button in the taskbar, never active
        self.hwnd = user.CreateWindowExW(0x80000 | 0x20 | 0x80 | 0x8000000, "Static", None, 0x80000000, 0, 0, 1, 1, None, None, None, None)

    def show(self, picture: Image.Image, x: int, y: int) -> None:
        user, gdi = self._user, self._gdi
        wide, high = picture.size
        dots = np.asarray(picture).astype(np.uint16)
        dots[..., :3] = (dots[..., :3] * dots[..., 3:] + 127) // 255  # Windows wants the colours already dimmed
        raw = dots[..., [2, 1, 0, 3]].astype(np.uint8).tobytes()
        head = np.zeros(10, dtype=np.int32)
        head[:4] = (40, wide, -high, 1 | 32 << 16)
        info, bits = head.tobytes(), ctypes.c_void_p()
        screen = user.GetDC(None)
        paper = gdi.CreateCompatibleDC(screen)
        bitmap = gdi.CreateDIBSection(screen, info, 0, ctypes.byref(bits), None, 0)
        try:
            if bitmap and bits.value:
                ctypes.memmove(bits.value, raw, len(raw))
                before = gdi.SelectObject(paper, bitmap)
                user.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(wide, high)), paper,
                                         ctypes.byref(wt.POINT(0, 0)), 0, bytes((0, 0, 255, 1)), 2)
                gdi.SelectObject(paper, before)
        finally:
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(paper)
            user.ReleaseDC(None, screen)
        user.ShowWindow(self.hwnd, 4)  # without making it the active one

    def hide(self) -> None:
        self._user.ShowWindow(self.hwnd, 0)

    def free(self) -> None:
        self._user.DestroyWindow(self.hwnd)


def fonts() -> tuple[str, str]:
    """The names of the window's own letters for this program only; Windows' own when they can't be used."""
    add = ctypes.WinDLL("gdi32").AddFontResourceExW
    add.argtypes = [wt.LPCWSTR, wt.DWORD, wt.LPVOID]
    if all(add(str(ASSETS / f"figtree-{weight}.ttf"), 0x10, None) for weight in (400, 600)):
        return "Syami Text", "Syami Text Strong"
    return "Segoe UI", "Segoe UI Semibold"
