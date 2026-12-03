"""Windows console input that keeps characters outside the Basic Multilingual Plane (emoji).

M1 finding (M1_TECHNICAL_FINDINGS.md §16): the Windows console host delivers a non-BMP character as
an Alt+Numpad composition, and the UTF-16 surrogates arrive on the **key-up** event of the Alt key
(VK_MENU, 0x12). prompt_toolkit 3.0.53 reads key-down events only, so the emoji is dropped. Python's
`input()` keeps it.

This input subclass additionally accepts those composed key-up characters, in both of prompt_toolkit's
Windows readers. prompt_toolkit's own surrogate merge (`_merge_paired_surrogates`) then joins the
pair. Nothing else changes. An ordinary Alt release carries no character and stays ignored.
"""
from __future__ import annotations

from collections.abc import Iterator
import functools
import sys

VK_MENU = 0x12


def composed_char(event) -> str | None:
    """The character a key event carries when it is the key-up of an Alt+Numpad composition."""
    if getattr(event, "KeyDown", True) or getattr(event, "VirtualKeyCode", 0) != VK_MENU:
        return None
    char = event.uChar.UnicodeChar
    return char if char not in ("", "\x00") else None


def merge_surrogates(chars) -> Iterator[str]:
    """Join a UTF-16 high/low surrogate pair into one character; an unpaired surrogate passes as is.
    (The VT reader feeds characters to a parser that does not merge pairs itself.)"""
    high = None
    for char in chars:
        if high is not None:
            if "\udc00" <= char <= "\udfff":
                yield (high + char).encode("utf-16-le", "surrogatepass").decode("utf-16-le")
                high = None
                continue
            yield high
            high = None
        if "\ud800" <= char <= "\udbff":
            high = char
        else:
            yield char
    if high is not None:
        yield high


def make_input():
    """A prompt_toolkit input for this platform: the composed-character fix on Windows, else None
    (prompt_toolkit's default)."""
    if sys.platform != "win32":
        return None
    try:
        return reader_classes()[2]()
    except Exception:  # not a console (redirected input): let prompt_toolkit decide
        return None


@functools.cache
def reader_classes():
    """(console reader, VT reader, Win32 input) with the composed-character fix. Windows only."""
    from prompt_toolkit.input.win32 import ConsoleInputReader, Vt100ConsoleInputReader, Win32Input
    from prompt_toolkit.key_binding.key_processor import KeyPress
    from prompt_toolkit.win32_types import EventTypes, KEY_EVENT_RECORD, MOUSE_EVENT_RECORD

    class ComposedConsoleInputReader(ConsoleInputReader):
        def _get_keys(self, read, input_records) -> Iterator[KeyPress]:
            for i in range(read.value):
                record = input_records[i]
                if record.EventType not in EventTypes:
                    continue
                event = getattr(record.Event, EventTypes[record.EventType])
                if isinstance(event, KEY_EVENT_RECORD):
                    if event.KeyDown:
                        yield from self._event_to_key_presses(event)
                    elif (char := composed_char(event)) is not None:
                        yield KeyPress(char, char)
                elif isinstance(event, MOUSE_EVENT_RECORD):
                    yield from self._handle_mouse(event)

    class ComposedVt100ConsoleInputReader(Vt100ConsoleInputReader):
        def _get_keys(self, read, input_records) -> Iterator[str]:
            return merge_surrogates(self._chars(read, input_records))

        def _chars(self, read, input_records) -> Iterator[str]:
            for i in range(read.value):
                record = input_records[i]
                if record.EventType not in EventTypes:
                    continue
                event = getattr(record.Event, EventTypes[record.EventType])
                if isinstance(event, KEY_EVENT_RECORD):
                    if event.KeyDown:
                        if event.uChar.UnicodeChar != "\x00":
                            yield event.uChar.UnicodeChar
                    elif (char := composed_char(event)) is not None:
                        yield char

    class ComposedWin32Input(Win32Input):
        def __init__(self) -> None:
            super().__init__()
            old = self.console_input_reader
            if isinstance(old, Vt100ConsoleInputReader):
                self.console_input_reader = ComposedVt100ConsoleInputReader()
            else:
                self.console_input_reader = ComposedConsoleInputReader()
            old.close()

    return ComposedConsoleInputReader, ComposedVt100ConsoleInputReader, ComposedWin32Input
