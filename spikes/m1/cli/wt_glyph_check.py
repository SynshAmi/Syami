"""M1 round 3: what Windows Terminal actually draws for CJK and emoji (a window capture).

Opens ONE new Windows Terminal window (PowerShell 5.1 inside, as in the owner's check) titled
"SyamiGlyphCheck" that shows the test text three ways (print, Rich, a prompt_toolkit line
pre-filled with the text), captures only that window with PrintWindow, then lets it close itself.
No settings are changed; nothing is typed into any window.

    .venv\\Scripts\\python spikes\\m1\\cli\\wt_glyph_check.py <output.png>
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TITLE = "SyamiGlyphCheck"
CHILD = r"""
import sys, threading, time
sys.path.insert(0, sys.argv[1])
TEXT = "A東京B📄CΩ"
print("print: " + TEXT, flush=True)
from rich.console import Console
Console().print("rich:  " + TEXT, highlight=False)
from prompt_toolkit import PromptSession
from prompt_toolkit.application.current import get_app
def pre():
    app = get_app()
    loop = app.loop
    threading.Timer(7, lambda: loop.call_soon_threadsafe(lambda: app.exit(result=""))).start()
PromptSession().prompt("ptk:   ", default=TEXT, pre_run=pre)
time.sleep(1)
"""

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32")
user32.FindWindowW.restype = wt.HWND
user32.GetWindowDC.restype = wt.HDC
user32.GetWindowDC.argtypes = [wt.HWND]
user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.c_void_p, wt.UINT]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


def capture(hwnd: int, out: Path) -> None:
    from PIL import Image
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    wdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(wdc)
    bmp = gdi32.CreateCompatibleBitmap(wdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)  # PW_RENDERFULLCONTENT (needed for DirectX-rendered windows)
    bih = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bih), 0)
    Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB").save(out)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, wdc)


def main() -> None:
    out = Path(sys.argv[1])
    script = Path(tempfile.mkdtemp(prefix="syami_m1_wt_")) / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    pt = str(Path(os.environ["LOCALAPPDATA"]) / "Syami-M1-spike" / "pt")
    cmd = f"& '{sys.executable}' '{script}' '{pt}'"
    subprocess.Popen(["wt.exe", "-w", "new", "--title", TITLE, "--suppressApplicationTitle",
                      "powershell.exe", "-NoProfile", "-NoLogo", "-Command", cmd])
    hwnd = None
    for _ in range(60):
        time.sleep(0.25)
        hwnd = user32.FindWindowW(None, TITLE)
        if hwnd:
            break
    if not hwnd:
        raise SystemExit("window not found")
    time.sleep(4.5)  # let the text render
    capture(hwnd, out)
    print("captured", out)
    for _ in range(80):  # the window closes itself about 8 s after it opened
        if not user32.FindWindowW(None, TITLE):
            break
        time.sleep(0.25)
    import shutil
    shutil.rmtree(script.parent, ignore_errors=True)


if __name__ == "__main__":
    main()
