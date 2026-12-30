"""The quick search: a small window on top of whatever is open, there with a shortcut key until it is closed.

It is made with tkinter and not with Edge, because it must be there at once, also while Syami has no window; quick_look.py
draws its glass. It has a thread of its own that sleeps while nobody searches. It only searches and opens, and hands a
search on to Syami's window, where every change to files stays."""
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

from syami.interface.desktop.quick_look import EDGE, HEAD, LAST, LOOKS, MARGIN, ROW, WIDTH

logger = logging.getLogger(__name__)

ROWS = 6
PAUSE = 220  # milliseconds without typing before it searches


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
        """The shortcut key: the window, in front again if others cover it, or away with it."""
        self.do(self._toggle)

    def close(self) -> None:
        self.do(self._end)
        self._thread.join(3)

    def _toggle(self) -> None:
        if self._window is None:
            self._window = _Window(self._finder, self.do)
        if not self._window.shown:
            self._window.show()
        elif self._window.front:
            self._window.hide()
        else:
            self._window.to_front()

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
    """One canvas shows everything. The words are typed into an ordinary entry that lies hidden behind it, so that every way of
    typing Windows knows works; what it holds is drawn on the glass."""

    def __init__(self, finder: Finder, do: Callable[[Callable[[], None]], None]):
        import tkinter

        from syami.interface.desktop import quick_look

        self._tk, self._art, self._finder, self._do = tkinter, quick_look, finder, do
        self._jobs: queue.Queue[Callable[[], None] | None] = queue.Queue()
        self._made_for: tuple[Any, ...] | None = None
        self._around: tuple[Any, ...] | None = None  # what the shell shows, and where
        self._number = 0
        self._later: str | None = None
        self._blink: str | None = None
        self._menu: _Menu | None = None
        self._zones: list[tuple[tuple[int, int, int, int], Callable[[], None]]] = []
        self._drag: tuple[int, int] | None = None
        self._over: Callable[[], None] | None = None  # the small button the pointer is on
        self.shown = self.front = self._on_top = False
        self._user = user = ctypes.WinDLL("user32")
        user.GetAncestor.argtypes, user.GetAncestor.restype = [wt.HWND, wt.UINT], wt.HWND
        user.SetForegroundWindow.argtypes = [wt.HWND]
        user.SetWindowPos.argtypes = [wt.HWND, wt.HWND, *[ctypes.c_int] * 4, wt.UINT]
        self._letters = quick_look.fonts()
        self._shell = quick_look.Shell()
        self.root = root = tkinter.Tk(className="Syami")
        root.withdraw()
        root.title("Syami search")
        root.overrideredirect(True)
        root.report_callback_exception = lambda kind, *_: logger.error("The quick search failed (%s).", kind.__name__)
        root.bind("<FocusOut>", lambda _: root.after(80, self._look_away))
        root.bind("<FocusIn>", lambda _: self._is_front())
        for keys, job in {"<Escape>": self.hide, "<Down>": lambda: self._choose(self._chosen + 1), "<Up>": lambda: self._choose(self._chosen - 1),
                          "<Tab>": lambda: self._other_place(1), "<Shift-Tab>": lambda: self._other_place(-1), "<Return>": self._open,
                          "<Control-Return>": lambda: self._open(explorer=True), "<App>": self._file_menu, "<Shift-F10>": self._file_menu}.items():
            root.bind(keys, lambda _, keys=keys, job=job: (self._menu.key(keys) if self._menu is not None else job(), "break")[1])
        threading.Thread(target=self._work, name="desktop-quick-search", daemon=True).start()

    def stay(self, jobs: Callable[[], None]) -> None:
        """On screen until it is hidden; what other threads want is done meanwhile."""
        def look() -> None:
            jobs()
            if self.shown:
                self._look = self.root.after(25 if self.front else 100, look)

        look()
        if self.shown:
            self.root.mainloop()

    def free(self) -> None:
        self._jobs.put(None)
        self._shell.free()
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
        made_for = (self._finder.look(), scale, wide)
        if made_for != self._made_for:
            self._build(*made_for)
            self._made_for = made_for
        px = self._px
        most = px(HEAD + ROWS * ROW + LAST + 12)
        self._x, self._y = left + (wide - self._width) // 2, top + max(px(12), min(high // 5, high - most))
        self.words.delete(0, "end")
        self.shown = True
        self._draw()
        self.root.deiconify()
        self.root.update_idletasks()
        self._since = time.monotonic()
        self.to_front()

    def _build(self, look_: str, scale: float, wide: int) -> None:
        from tkinter import font

        tk, root = self._tk, self.root
        self._look_name, self._scale = look_, scale
        look = self._colours = LOOKS[look_]
        self._px = px = lambda n: round(n * scale)
        self._width = min(px(WIDTH), wide - px(24))
        for old in root.winfo_children():
            old.destroy()
        made = lambda size, family: font.Font(root=root, family=family, size=-px(size))  # in pixels: this screen's scale is counted once
        plain, strong = self._letters
        self._names, self._small, self._strong, self._typing = made(14.5, strong), made(12.5, plain), made(13.5, strong), made(20, plain)
        root.configure(bg=look["under"])
        self.words = tk.Entry(root, relief="flat", bd=0, highlightthickness=0, font=self._typing)
        self.words.bind("<Key>", lambda _: root.after_idle(self._mirror))
        self.words.bind("<KeyRelease>", lambda _: self._typed())
        self.board = board = tk.Canvas(root, bg=look["under"], highlightthickness=0, bd=0)
        board.place(x=0, y=0, relwidth=1, relheight=1)
        board.bind("<Motion>", self._pointed)
        board.bind("<Leave>", lambda _: self._over is not None and (setattr(self, "_over", None), self._draw()))
        board.bind("<Button-1>", self._pressed)
        board.bind("<B1-Motion>", self._dragged)
        board.bind("<Double-Button-1>", lambda e: self._in_words(e.x, e.y) and (self.words.select_range(0, "end"), self._mirror()))
        board.bind("<ButtonRelease-1>", lambda _: setattr(self, "_drag", None))
        board.bind("<Button-3>", self._right)

    def _hwnd(self) -> int:
        return self._user.GetAncestor(self.root.winfo_id(), 2)

    def _stack(self, after: int | None = None) -> None:
        """The text's window where it is, or `after` another (-1: over everything, -2: over the ordinary windows, else behind that one); the shell right behind it."""
        only_order = 0x13  # not moved, not resized, not made active
        if after is not None:
            self._user.SetWindowPos(self._hwnd(), after, 0, 0, 0, 0, only_order)
            self._on_top = after == -1
        self._user.SetWindowPos(self._shell.hwnd, self._hwnd(), 0, 0, 0, 0, only_order)

    def to_front(self) -> None:
        self._stack(-1)
        self._user.SetForegroundWindow(self._hwnd())
        self.root.focus_force()
        self.words.focus_set()
        self.words.select_range(0, "end")
        self._is_front()

    def _is_front(self) -> None:
        if not self.shown:
            return
        self.front = True
        self._stack()
        self._mirror()

    def _look_away(self) -> None:
        """Another window has the keyboard now: this one stays, behind it. In its first moments it may not have the keyboard yet."""
        if self.shown and time.monotonic() - self._since > 0.4 and self.root.focus_get() is None:
            self.front = False
            self._no_menu()
            if self._on_top:
                self._stack(self._behind())
            self._mirror()

    def _behind(self) -> int:
        """The window in front now, to go behind. Not the desktop, which is behind everything, nor one that is over everything
        for a moment, such as the picture one cuts a screenshot from: this one is still there after it."""
        user, name = self._user, ctypes.create_unicode_buffer(64)
        user.GetForegroundWindow.restype = wt.HWND
        user.GetClassNameW.argtypes, user.GetWindowLongW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int], [wt.HWND, ctypes.c_int]
        other = user.GetForegroundWindow()
        if not other or user.GetWindowLongW(other, -20) & 8:
            return -2
        user.GetClassNameW(other, name, 64)
        return -2 if name.value in ("Progman", "WorkerW") else other

    def hide(self) -> None:
        self.shown = self.front = False
        self._over = None
        self._number += 1  # an answer still on its way is for nobody
        for waiting in (self._later, self._blink):
            if waiting is not None:
                self.root.after_cancel(waiting)
        self._later = self._blink = None
        self._no_menu()
        self._shell.hide()
        self._around = None
        self.root.withdraw()
        self.root.update_idletasks()
        self.root.quit()

    def _answer(self, number: int, asked: tuple[str, int | None], found: list[Found], note: str) -> None:
        if number == self._number:
            self._no_menu()
            self._said_for, self._found, self._note, self._chosen = asked, found, note, 0
            self._draw()

    def _opened(self, number: int, wrong: str) -> None:
        if number == self._number and wrong != self._note:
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
        self._mirror()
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
                note = "" if found else "Nothing found. Try other words" + (", or another workspace." if len(self._places) > 1 else ".")
            except Exception as error:
                logger.error("The quick search failed (%s).", type(error).__name__)
                found, note = [], "The search didn’t work. Open Syami to see more."
            self._do(lambda: self._answer(number, asked, found, note))
        self._jobs.put(job)

    def _other_place(self, step: int) -> None:
        if len(self._places) > 1:
            self._go_to((self._at + step) % len(self._places))

    def _go_to(self, at: int) -> None:
        self._at = at
        self._draw()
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
            self._stack(-2)  # what opens now may cover it

            def job() -> None:
                wrong = self._finder.open(one, explorer)
                self._do(lambda: self._opened(number, wrong))
            self._jobs.put(job)

    # --- the mouse and the menus -----------------------------------------------------------------------------------------

    def _row(self, y: int) -> int | None:
        """The row at this height: a file, the last one, or none."""
        px, y = self._px, y + self._px(EDGE)
        if not self._found or y < px(HEAD):
            return None
        row = (y - px(HEAD)) // px(ROW)
        return row if row < len(self._found) else len(self._found) if y < px(HEAD) + len(self._found) * px(ROW) + px(LAST) else None

    def _zone(self, x: int, y: int) -> Callable[[], None] | None:
        return next((job for (left, top, right, bottom), job in self._zones if left <= x < right and top <= y < bottom), None)

    def _in_words(self, x: int, y: int) -> bool:
        return y < self._px(HEAD - EDGE) and self._words_at <= x < self._words_at + self._words_room and self._zone(x, y) is None

    def _letter(self, x: int) -> int:
        """Between which letters of the words this is."""
        first, text = self.words.index("@0"), self.words.get()
        return min(range(first, len(text) + 1), key=lambda i: abs(self._typing.measure(text[first:i]) - (x - self._words_at)))

    def _pointed(self, e: Any) -> None:
        if self._menu is not None:
            return
        row, job = self._row(e.y), self._zone(e.x, e.y)
        over = job if job in (self._in_explorer, self.hide) else None
        self.board.configure(cursor="hand2" if job is not None or row is not None else "xterm" if self._in_words(e.x, e.y) else "")
        if over != self._over:
            self._over = over
            self._draw()
        if row is not None:
            self._choose(row)

    def _pressed(self, e: Any) -> None:
        if self._menu is not None:
            return self._no_menu()
        self.words.focus_set()
        row, job = self._row(e.y), self._zone(e.x, e.y)
        if job is not None:
            job()
        elif row is not None:
            self._choose(row)
            self._open(explorer=bool(e.state & 4))
        elif self._in_words(e.x, e.y):
            at = self._letter(e.x)
            self.words.selection_clear()
            self.words.icursor(at)
            self.words.selection_from(at)
            self._mirror()
            if e.x > self._words_at + self._typing.measure(self.words.get()) + self._px(12):
                self._drag = (e.x_root - self._x, e.y_root - self._y)
        elif e.y < self._px(HEAD):
            self._drag = (e.x_root - self._x, e.y_root - self._y)

    def _dragged(self, e: Any) -> None:
        """The free part of the first line moves the window; in the words it selects."""
        if self._drag is not None:
            self._x, self._y = e.x_root - self._drag[0], e.y_root - self._drag[1]
            self._put()
        elif self._in_words(e.x, e.y):
            self.words.selection_to(self._letter(e.x))
            self._mirror()

    def _right(self, e: Any) -> None:
        self._no_menu()
        row = self._row(e.y)
        if row is not None and row < len(self._found):
            self._choose(row)
            self._file_menu((e.x_root, e.y_root))

    def _file_menu(self, at: tuple[int, int] | None = None) -> None:
        if self._chosen < len(self._found):
            px, origin = self._px, (self._x + self._px(60), self._y + self._px(HEAD + self._chosen * ROW + 44))
            self._menu = _Menu(self, at or origin, [("Open", self._open, False), ("Show in Explorer", self._in_explorer, False)], px(190))

    def _place_menu(self) -> None:
        wide = max(self._px(200), max(self._strong.measure(_short(name, 34)) for _, name in self._places) + self._px(64))
        self._menu = _Menu(self, (self._x + self._width - self._px(52) - wide, self._y + self._px(HEAD - 12)),
                           [(_short(name, 34), lambda i=i: self._go_to(i), i == self._at) for i, (_, name) in enumerate(self._places)], wide)

    def _no_menu(self) -> None:
        if self._menu is not None:
            menu, self._menu = self._menu, None
            menu.close()

    def _in_explorer(self) -> None:
        self._open(explorer=True)

    # --- drawing ----------------------------------------------------------------------------------------------------

    def _choose(self, row: int) -> None:
        if self._found and 0 <= row <= len(self._found) and row != self._chosen:
            self._chosen = row
            self._draw()

    def _put(self) -> None:
        """Both windows to their place."""
        px, edge = self._px, self._px(EDGE)
        self.root.geometry(f"{self._width - 2 * edge}x{self._high - 2 * edge}+{self._x + edge}+{self._y + edge}")
        around = (self._look_name, self._width, self._high, self._scale), self._x, self._y
        if around != self._around:  # not for every row the pointer passes
            self._around = around
            self._shell.show(self._art.surround(*around[0]), self._x - px(MARGIN), self._y - px(MARGIN))

    def _draw(self) -> None:
        art, board, look, px, wide = self._art, self.board, self._colours, self._px, self._width
        files, edge = self._found, px(EDGE)
        listed = px(HEAD) + len(files) * px(ROW)
        note = px(44) if self._note else 0
        self._high = high = listed + (px(LAST) if files else 0) + note
        glass = art.glass(self._look_name, wide, high, self._scale).copy()
        texts: list[tuple[int, int, str, Any, str, str]] = []  # where, what, letters, colour, anchor
        self._zones = []

        def icon(name: str, x: int, middle: int, size: float, colour: str) -> None:
            one = art.icon(name, px(size), colour)
            glass.paste(one, (x, middle - one.height // 2), one)

        def button(x: int, middle: int, width: int, job: Callable[[], None], colour: str | None, much: float = 1) -> None:
            box = (x, middle - px(16), x + width, middle + px(16))
            if colour is not None:
                art.patch(glass, box, px(16), colour, much)
            self._zones.append(((box[0] - edge, box[1] - edge, box[2] - edge, box[3] - edge), job))

        middle = px(HEAD) // 2
        icon("find", px(20), middle, 19, look["soft"])
        end = wide - px(12) - px(32)
        closing = self._over == self.hide
        button(end, middle, px(32), self.hide, *(look["patch"] if closing else (None,)))
        icon("close", end + px(8), middle, 16, look["text" if closing else "soft"])
        if len(self._places) > 1:
            name = _short(self._places[self._at][1], 24)
            width = self._strong.measure(name) + px(45)
            end -= width + px(10)
            button(end, middle, width, self._place_menu, *look["chip"])
            icon("down", end + width - px(26), middle, 13, look["t2"])
            texts.append((end + px(15), middle, name, self._strong, look["t2"], "w"))
        self._words_at, self._words_room = px(53) - edge, end - px(12) - px(53)

        for row, one in enumerate(files):
            top, middle, room = px(HEAD) + row * px(ROW), px(HEAD) + row * px(ROW) + px(ROW) // 2, wide - px(76)
            on = row == self._chosen
            if on:
                art.patch(glass, (px(8), top, wide - px(8), top + px(ROW)), px(12), look["sel"])
                width = self._strong.measure("Open") + px(48)
                at = wide - px(18) - px(32)
                button(at, middle, px(32), self._in_explorer, *look["patch"])
                icon("folder", at + px(8), middle, 16, look["text"])
                at -= width + px(6)
                button(at, middle, width, self._open, look["purple"])
                icon("open", at + px(13), middle, 15, "#FFFFFF")
                texts.append((at + px(34), middle, "Open", self._strong, "#FFFFFF", "w"))
                room = at - px(66)
            page = art.sheet(look["text_file" if one.group == "text" else one.group if one.group in look else "other"], look["ink"], self._scale)
            glass.paste(page, (px(22), middle - page.height // 2), page)
            texts.append((px(52), middle - px(9), _cut(one.name, self._names, room), self._names, look["text"], "w"))
            below = "Show in Explorer" if on and self._over == self._in_explorer else one.folder
            texts.append((px(52), middle + px(11), _cut(below, self._small, room, front=True), self._small, look["t2"] if on else look["soft"], "w"))
        if files:  # the last row: the same search as a tab in Syami
            top = listed + px(8)
            art.patch(glass, (0, top, wide, top + max(1, px(1))), 0, "#FFFFFF" if self._look_name == "dark" else "#5A4C7A", .12)
            middle = top + px(25)
            if self._chosen == len(files):
                art.patch(glass, (px(8), middle - px(19), wide - px(8), middle + px(19)), px(12), look["sel"])
            texts.append((px(22), middle, "See all results in Syami", self._strong, look["link"], "w"))
            icon("go", wide - px(38), middle, 16, look["link"])
        if note:
            texts.append((px(22), high - note // 2 - px(4), _cut(self._note, self._small, wide - px(44)), self._small, look["bad"] if files else look["soft"], "w"))

        raw = glass.crop((edge, edge, wide - edge, high - edge))
        self._picture = self._tk.PhotoImage(master=self.root, data=b"P6 %d %d 255 " % raw.size + raw.tobytes(), format="ppm")
        board.delete("all")
        board.create_image(0, 0, image=self._picture, anchor="nw")
        for x, y, text, letters, colour, anchor in texts:
            board.create_text(x - edge, y - edge, text=text, font=letters, fill=colour, anchor=anchor)
        self.words.place(x=self._words_at, y=px(HEAD) // 2 - edge - px(15), width=self._words_room, height=px(30))
        self.root.tk.call("raise", str(board))  # over the entry
        self._put()
        self._mirror()

    def _mirror(self) -> None:
        """What the hidden entry holds, on the glass: the words, what is selected, and where one types."""
        if not self.shown:
            return
        board, look, px, words = self.board, self._colours, self._px, self.words
        if self._blink is not None:
            self.root.after_cancel(self._blink)
            self._blink = None
        board.delete("words")
        words.update_idletasks()
        text, first, middle = words.get(), words.index("@0"), px(HEAD) // 2 - px(EDGE)
        x = lambda i: self._words_at + self._typing.measure(text[first:max(i, first)])
        last = len(text)
        while last > first and x(last) - self._words_at > self._words_room:
            last -= 1
        if not text:
            board.create_text(self._words_at + px(3), middle, text="Search your files", font=self._typing, fill=look["soft"], anchor="w", tags="words")
        elif words.selection_present():
            board.create_rectangle(x(words.index("sel.first")), middle - px(14), min(x(words.index("sel.last")), self._words_at + self._words_room), middle + px(14),
                                   fill=look["sel"], width=0, tags="words")
        board.create_text(self._words_at, middle, text=text[first:last], font=self._typing, fill=look["text"], anchor="w", tags="words")
        if self.front:
            at = x(words.index("insert")) + px(1)
            caret = board.create_rectangle(at, middle - px(12), at + max(2, px(2)), middle + px(12), fill=look["caret"], width=0, tags="words")

            def blink(on: bool = True) -> None:
                board.itemconfigure(caret, state="normal" if on else "hidden")
                self._blink = self.root.after(530, blink, not on)
            blink()


class _Menu:
    """A short list to choose from, over the quick search. It never takes the keyboard: the keys come from there."""

    def __init__(self, owner: _Window, at: tuple[int, int], ways: list[tuple[str, Callable[[], None], bool]], wide: int):
        self._owner, self._ways, self._wide, self._chosen = owner, ways, wide, next((i for i, w in enumerate(ways) if w[2]), 0)
        px, tk, look = owner._px, owner._tk, owner._colours
        self._row, high = px(36), len(ways) * px(36) + px(12)
        self.top = top = tk.Toplevel(owner.root, bg=look["menu"])
        top.withdraw()
        top.overrideredirect(True)
        self._board = board = tk.Canvas(top, width=wide, height=high, bg=look["menu"], highlightthickness=0, bd=0)
        board.pack()
        left, up, free_wide, free_high, _ = _screen()
        x, y = min(at[0], left + free_wide - wide - 4), min(at[1], up + free_high - high - 4)
        top.geometry(f"{wide}x{high}+{x}+{y}")
        board.bind("<Motion>", lambda e: self._choose((e.y - px(6)) // self._row))
        board.bind("<ButtonRelease-1>", lambda e: self._take())
        self._draw()
        top.update_idletasks()
        user, hwnd = owner._user, owner._user.GetAncestor(top.winfo_id(), 2)
        user.GetWindowLongPtrW.argtypes, user.GetWindowLongPtrW.restype = [wt.HWND, ctypes.c_int], ctypes.c_ssize_t
        user.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user.SetWindowLongPtrW(hwnd, -20, user.GetWindowLongPtrW(hwnd, -20) | 0x8000000)  # a click does not make it the active window
        line = int(look["line"][5:7] + look["line"][3:5] + look["line"][1:3], 16)
        for what, value in ((33, 2), (34, line)):  # round corners and their edge on Windows 11; Windows 10 has neither
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wt.HWND(hwnd), what, ctypes.byref(ctypes.c_int(value)), 4)
        user.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x53)  # over everything, shown, not active

    def _choose(self, row: int) -> None:
        if 0 <= row < len(self._ways) and row != self._chosen:
            self._chosen = row
            self._draw()

    def _take(self) -> None:
        job = self._ways[self._chosen][1]
        self._owner._no_menu()
        job()

    def key(self, keys: str) -> None:
        if keys in ("<Down>", "<Tab>", "<Up>", "<Shift-Tab>"):
            self._choose((self._chosen + (1 if keys in ("<Down>", "<Tab>") else -1)) % len(self._ways))
        elif keys == "<Return>":
            self._take()
        else:
            self._owner._no_menu()

    def _draw(self) -> None:
        owner, board, px, look = self._owner, self._board, self._owner._px, self._owner._colours
        from PIL import Image

        paper = Image.new("RGB", (self._wide, len(self._ways) * self._row + px(12)), look["menu"])
        top = px(6) + self._chosen * self._row
        owner._art.patch(paper, (px(6), top, self._wide - px(6), top + self._row), px(8), look["sel"])
        self._picture = owner._tk.PhotoImage(master=board, data=b"P6 %d %d 255 " % paper.size + paper.tobytes(), format="ppm")
        board.delete("all")
        board.create_image(0, 0, image=self._picture, anchor="nw")
        for row, (name, _, chosen) in enumerate(self._ways):
            middle = px(6) + row * self._row + self._row // 2
            board.create_text(px(18), middle, text=name, font=owner._strong, fill=look["text"], anchor="w")
            if chosen:
                r = px(3)
                board.create_oval(self._wide - px(22) - r, middle - r, self._wide - px(22) + r, middle + r, fill=look["link"], width=0)

    def close(self) -> None:
        self.top.destroy()
        self.__dict__.clear()


def _short(name: str, most: int) -> str:
    return name if len(name) <= most else name[:most - 1] + "…"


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
