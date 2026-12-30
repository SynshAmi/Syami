"""The quick search: a small window on top of whatever is open, there with a shortcut key and gone after the file is.

It is drawn with tkinter and not with Edge, because it must be there at once, also while Syami has no window. It has a
thread of its own that sleeps while nobody searches. It only searches and opens, and
hands a search on to Syami's window, where every change to files stays."""
from __future__ import annotations

from collections.abc import Callable
import ctypes
from ctypes import wintypes as wt
from dataclasses import dataclass
import gc
import logging
import queue
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

ROWS = 7
PAUSE = 220  # milliseconds without typing before it searches
_LOOKS = {
    "dark": {"bg": "#1E1D21", "line": "#3B3942", "text": "#F3F2F6", "soft": "#A6A3AF", "sel": "#3A2160", "chip": "#36343C", "bad": "#FF8E9E", "caret": "#A968FF", "link": "#CDA6FF",
             "pdf": "#E57A7B", "word": "#74A5EE", "slides": "#E08A5E", "spreadsheet": "#62B988", "image": "#DDA04C", "code": "#A58CEB", "markdown": "#9BA1AF",
             "text_file": "#B7B2C2", "media": "#5FB7BD", "other": "#85828E"},
    "light": {"bg": "#FFFFFF", "line": "#D9D6E1", "text": "#1E1B26", "soft": "#645F70", "sel": "#EEE2FE", "chip": "#E9E6F0", "bad": "#B0203E", "caret": "#7A2BE2", "link": "#6519C7",
              "pdf": "#CB4A50", "word": "#2F74D0", "slides": "#C2602F", "spreadsheet": "#2A8F58", "image": "#BF7A17", "code": "#7852D6", "markdown": "#727888",
              "text_file": "#8A8499", "media": "#1F868D", "other": "#8E8A99"}}


@dataclass(frozen=True)
class Found:
    document_id: int
    name: str
    folder: str
    group: str  # what kind of file, for its colour


@dataclass(frozen=True)
class Finder:
    """What the window needs from Syami. `search` and `open` may take a while: they never run on the window's thread."""
    places: Callable[[], tuple[list[tuple[int | None, str]], int]]  # workspaces (None: all of them) and which one is chosen
    search: Callable[[str, int | None], list[Found]]
    open: Callable[[int, bool], str]  # a file, or its place in File Explorer; what went wrong, else ""
    look: Callable[[], str]  # "dark" or "light"
    show_all: Callable[[str, int | None], None]  # the search in Syami's own window; this one runs on the window's thread, and returns at once


class Quick:
    """The thread of the window. Whatever other threads want of it is a job in one queue: tkinter's objects must be made, used
    and freed on one thread, and a call into them from another can wait for ever or end the whole program."""

    def __init__(self, finder: Finder):
        self._finder = finder
        self._jobs: queue.Queue[Callable[[], None]] = queue.Queue()
        self._window: _Window | None = None
        self._ends = False
        self._user = ctypes.WinDLL("user32")
        self._begun = threading.Event()
        self._thread = threading.Thread(target=self._run, name="desktop-quick", daemon=True)
        self._thread.start()
        self._begun.wait(5)

    @property
    def shown(self) -> bool:
        return self._window is not None and self._window.shown

    def do(self, job: Callable[[], None]) -> None:
        """Run on the window's thread, from any thread."""
        self._jobs.put(job)
        self._user.PostThreadMessageW(self._thread.native_id, 0x8000, 0, 0)  # WM_APP, to wake it

    def press(self) -> None:
        """The shortcut key: the window, or away with it when it is there."""
        self.do(self._toggle)

    def close(self) -> None:
        self.do(self._end)
        self._thread.join(3)

    def _toggle(self) -> None:
        if self._window is None:
            self._window = _Window(self._finder, self.do)
        if self._window.shown:
            self._window.hide()
        else:
            self._window.show()

    def _end(self) -> None:
        self._ends = True
        if self._window is not None:
            self._window.hide()

    def _run_jobs(self) -> None:
        while not self._ends and not self._jobs.empty():
            try:
                self._jobs.get_nowait()()
            except Exception as error:  # Syami goes on without it
                logger.error("The quick search failed (%s).", type(error).__name__)

    def _run(self) -> None:
        user, message = self._user, wt.MSG()
        user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # sharp on every screen; only this thread's windows
        user.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # from here on it can be woken
        self._begun.set()
        while not self._ends:
            self._run_jobs()
            if self.shown:
                self._window.stay(self._run_jobs)
            elif not self._ends and self._jobs.empty() and user.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                user.DispatchMessageW(ctypes.byref(message))  # asleep until a job, or Windows, has something for it
        if self._window is not None:
            self._window.free()
            self._window = None
        gc.collect()


class _Window:
    def __init__(self, finder: Finder, do: Callable[[Callable[[], None]], None]):
        import tkinter

        self._tk, self._finder, self._do = tkinter, finder, do
        self._jobs: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._made_for: tuple[Any, ...] | None = None
        self._number = 0
        self._later: str | None = None
        self.shown = False
        self.root = root = tkinter.Tk(className="Syami")
        root.withdraw()
        root.title("Syami search")
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        root.report_callback_exception = lambda kind, *_: logger.error("The quick search failed (%s).", kind.__name__)
        root.bind("<FocusOut>", lambda _: root.after(80, self._look_away))
        for keys, job in {"<Escape>": self.hide, "<Down>": lambda: self._choose(self._chosen + 1), "<Up>": lambda: self._choose(self._chosen - 1),
                          "<Tab>": lambda: self._other_place(1), "<Shift-Tab>": lambda: self._other_place(-1), "<Return>": self._open,
                          "<Control-Return>": lambda: self._open(explorer=True)}.items():
            root.bind(keys, lambda _, job=job: (job(), "break")[1])
        threading.Thread(target=self._work, name="desktop-quick-search", daemon=True).start()

    def stay(self, jobs: Callable[[], None]) -> None:
        """On screen until it is hidden; what other threads want is done meanwhile."""
        def look() -> None:
            jobs()
            if self.shown:
                self._look = self.root.after(25, look)

        look()
        if self.shown:
            self.root.mainloop()

    def free(self) -> None:
        self._jobs.put(None)
        try:
            self.root.destroy()
        except self._tk.TclError:
            pass
        self.__dict__.clear()

    # --- the window -------------------------------------------------------------------------------------------------

    def show(self) -> None:
        self._places, self._at = self._finder.places()
        self._found: list[Found] = []
        self._chosen, self._note = 0, ""
        self._said_for: tuple[str, int | None] | None = None  # what the list on screen is the answer to
        left, top, wide, high, scale = _screen()
        made_for = (self._finder.look(), scale, wide, len(self._places) > 1)
        if made_for != self._made_for:
            self._build(*made_for)
            self._made_for = made_for
        self._x, self._y = left + (wide - self._width) // 2, top + high // 5
        self.words.delete(0, "end")
        self._name_place()
        self._draw()
        self.root.deiconify()
        self.root.update_idletasks()
        self.shown, self._since = True, time.monotonic()
        self._to_front()

    def _build(self, look_: str, scale: float, wide: int, places: bool) -> None:
        from tkinter import font

        tk, root = self._tk, self.root
        look = self._colours = _LOOKS[look_]
        self._px = px = lambda n: round(n * scale)
        self._width = min(px(680), wide - px(24))
        for old in root.winfo_children():
            old.destroy()
        plain = lambda size, family="Segoe UI": font.Font(root=root, family=family, size=-px(size))  # in pixels: this screen's scale is counted once
        self._names, self._small = plain(15), plain(12)
        self._kept = [plain(13, "Segoe UI Semibold"), plain(19)]
        root.configure(bg=look["line"])
        box = tk.Frame(root, bg=look["bg"], padx=px(10), pady=px(8))
        box.pack(fill="both", expand=True, padx=1, pady=1)
        top_row = tk.Frame(box, bg=look["bg"], height=px(48))
        top_row.pack(fill="x")
        top_row.pack_propagate(False)
        glass = tk.Canvas(top_row, width=px(34), height=px(48), bg=look["bg"], highlightthickness=0)
        glass.create_oval(px(11), px(16), px(22), px(27), outline=look["soft"], width=px(2))
        glass.create_line(px(21), px(26), px(26), px(31), fill=look["soft"], width=px(2), capstyle="round")
        glass.pack(side="left")
        self.place = tk.Label(top_row, bg=look["chip"], fg=look["text"], font=self._kept[0], padx=px(12), pady=px(5), cursor="hand2")
        self.place.bind("<Button-1>", lambda _: self._other_place(1))
        if places:
            self.place.pack(side="right", padx=px(6))
        self.words = tk.Entry(top_row, bg=look["bg"], fg=look["text"], insertbackground=look["caret"], insertwidth=px(2), relief="flat", bd=0, highlightthickness=0,
                              font=self._kept[1], selectbackground=look["sel"], selectforeground=look["text"])
        self.words.pack(side="left", fill="both", expand=True, padx=(px(6), px(8)))
        self.words.bind("<KeyRelease>", lambda _: self._typed())
        self.list = tk.Canvas(box, bg=look["bg"], highlightthickness=0, height=0, width=self._width - px(22))
        self.list.pack(fill="x")
        self.list.bind("<Motion>", lambda e: self._choose(e.y // px(44)))
        self.list.bind("<Button-1>", lambda e: self._open(explorer=bool(e.state & 4)))
        gap = " " * 8
        tk.Label(box, bg=look["bg"], fg=look["soft"], font=self._small, anchor="w", padx=px(12), pady=px(5),
                 text=gap.join(["Enter  open", "Ctrl Enter  show in Explorer", *(["Tab  other workspace"] if places else []), "Esc  close"])).pack(fill="x")

    def _to_front(self) -> None:
        user32 = ctypes.WinDLL("user32")
        user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wt.HWND, wt.UINT], wt.HWND
        user32.SetForegroundWindow.argtypes = [wt.HWND]
        hwnd = user32.GetAncestor(self.root.winfo_id(), 2)
        corners = ctypes.c_int(2)  # rounded, as Windows 11 rounds its own; Windows 10 has none
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wt.HWND(hwnd), 33, ctypes.byref(corners), 4)
        user32.SetForegroundWindow(hwnd)
        self.root.focus_force()
        self.words.focus_set()

    def _look_away(self) -> None:
        """Another window was clicked. In its first moments it may not have the keyboard yet."""
        if self.shown and time.monotonic() - self._since > 0.4 and self.root.focus_get() is None:
            self.hide()

    def hide(self) -> None:
        self.shown = False
        self._number += 1  # an answer still on its way is for nobody
        if self._later is not None:
            self.root.after_cancel(self._later)
            self._later = None
        self.root.withdraw()
        self.root.update_idletasks()
        self.root.quit()

    def _answer(self, number: int, asked: tuple[str, int | None], found: list[Found], note: str) -> None:
        if number == self._number:
            self._said_for, self._found, self._note, self._chosen = asked, found, note, 0
            self._draw()

    def _opened(self, number: int, wrong: str) -> None:
        if number != self._number:
            return
        if not wrong:
            return self.hide()
        self._note = wrong
        self._draw()

    def _work(self) -> None:
        jobs = self._jobs
        while (job := jobs.get()) is not None:
            job()

    # --- searching ----------------------------------------------------------------------------------------------------

    def _now(self) -> tuple[str, int | None]:
        return " ".join(self.words.get().split()), self._places[self._at][0] if self._places else None

    def _typed(self) -> None:
        if self._now() == self._said_for:
            return
        if self._later is not None:
            self.root.after_cancel(self._later)
        self._later = self.root.after(PAUSE, self._search)

    def _search(self) -> None:
        self._later, asked = None, self._now()
        self._number += 1
        number = self._number
        if not asked[0]:
            self._said_for, self._found, self._note = asked, [], ""
            return self._draw()

        def job() -> None:
            if number != self._number:
                return  # typed on meanwhile
            try:
                found = self._finder.search(*asked)[:ROWS]
                note = "" if found else "Nothing found. Try other words" + (", or Tab for another workspace." if len(self._places) > 1 else ".")
            except Exception as error:
                logger.error("The quick search failed (%s).", type(error).__name__)
                found, note = [], "The search didn’t work. Open Syami to see more."
            self._do(lambda: self._answer(number, asked, found, note))
        self._jobs.put(job)

    def _other_place(self, step: int) -> None:
        if len(self._places) > 1:
            self._at = (self._at + step) % len(self._places)
            self._name_place()
            self._search()

    def _open(self, explorer: bool = False) -> None:
        if self._now() != self._said_for:  # still being searched: only what is seen is opened with a second Enter
            if self._later is not None:
                self.root.after_cancel(self._later)
            return self._search()
        if self._found and self._chosen == len(self._found):
            self._finder.show_all(*self._said_for)  # before it hides: the program in front may bring another there
            self.hide()
        elif self._found:
            one, number = self._found[self._chosen].document_id, self._number

            def job() -> None:
                wrong = self._finder.open(one, explorer)
                self._do(lambda: self._opened(number, wrong))
            self._jobs.put(job)

    # --- drawing ----------------------------------------------------------------------------------------------------

    def _name_place(self) -> None:
        if self._places:
            name = self._places[self._at][1]
            self.place.configure(text="in " + (name if len(name) <= 24 else name[:23] + "…") + "  ▾")

    def _choose(self, row: int) -> None:
        if self._found and 0 <= row <= len(self._found) and row != self._chosen:
            self._chosen = row
            self._draw()

    def _draw(self) -> None:
        board, look, px, wide = self.list, self._colours, self._px, self._width - self._px(22)
        board.delete("all")
        names, small = self._names, self._small
        for row, one in enumerate(self._found):
            top, middle = row * px(44), row * px(44) + px(22)
            if row == self._chosen:
                _rounded(board, 0, top, wide, top + px(44), px(8), look["sel"])
            colour = look["text_file" if one.group == "text" else one.group if one.group in look else "other"]
            board.create_polygon(px(14), middle - px(9), px(23), middle - px(9), px(28), middle - px(4), px(28), middle + px(9), px(14), middle + px(9), fill=colour)
            for line in (0, 4):
                board.create_line(px(17), middle + px(line), px(25), middle + px(line), fill=look["bg"], width=max(1, px(1)))
            folder = _cut(one.folder, small, wide * 2 // 5, front=True)
            room = wide - px(40) - px(26) - small.measure(folder) - px(14)
            board.create_text(px(40), middle, text=_cut(one.name, names, room), anchor="w", font=names, fill=look["text"])
            board.create_text(wide - px(14), middle, text=folder, anchor="e", font=small, fill=look["soft"])
        high = len(self._found) * px(44)
        if self._found:  # the last row: the same search as a tab in Syami
            board.create_line(px(14), high + px(4), wide - px(14), high + px(4), fill=look["line"])
            if self._chosen == len(self._found):
                _rounded(board, 0, high + px(8), wide, high + px(46), px(8), look["sel"])
            board.create_text(px(14), high + px(27), text="See all results in Syami", anchor="w", font=self._kept[0], fill=look["link"])
            high += px(50)
        if self._note:
            board.create_text(px(14), high + px(20), text=self._note, anchor="w", font=small, fill=look["bad"] if self._found else look["soft"], width=wide - px(28))
            high += px(40)
        board.configure(height=high)
        self.root.update_idletasks()
        self.root.geometry(f"{self._width}x{self.root.winfo_reqheight()}+{self._x}+{self._y}")


def _rounded(board: Any, x: int, y: int, right: int, bottom: int, r: int, colour: str) -> None:
    points = [x + r, y, right - r, y, right, y, right, y + r, right, bottom - r, right, bottom, right - r, bottom, x + r, bottom, x, bottom, x, bottom - r, x, y + r, x, y]
    board.create_polygon([p for i in range(0, len(points), 2) for p in points[i:i + 2]], smooth=True, fill=colour)


def _cut(text: str, font: Any, room: int, front: bool = False) -> str:
    if font.measure(text) <= room:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        low, high = (middle, high) if font.measure("…" + text[:middle]) <= room else (low, middle - 1)
    return ("…" + text[len(text) - low:] if front else text[:low] + "…") if low else "…"


def _screen() -> tuple[int, int, int, int, float]:
    """The free area and the scale of the screen the pointer is on."""
    class Info(ctypes.Structure):
        _fields_ = [("size", wt.DWORD), ("all", wt.RECT), ("free", wt.RECT), ("flags", wt.DWORD)]

    user32 = ctypes.WinDLL("user32")
    user32.MonitorFromPoint.argtypes, user32.MonitorFromPoint.restype = [wt.POINT, wt.DWORD], wt.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(Info)]
    at, info, dpi, _ = wt.POINT(), Info(size=ctypes.sizeof(Info)), wt.UINT(96), wt.UINT()
    user32.GetCursorPos(ctypes.byref(at))
    screen = user32.MonitorFromPoint(at, 2)
    user32.GetMonitorInfoW(screen, ctypes.byref(info))
    ctypes.windll.shcore.GetDpiForMonitor(wt.HMONITOR(screen), 0, ctypes.byref(dpi), ctypes.byref(_))
    free = info.free
    return free.left, free.top, free.right - free.left, free.bottom - free.top, dpi.value / 96
