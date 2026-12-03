"""The composed-character input fix (M1 findings §16): an emoji typed in Windows Terminal arrives as
surrogates on the Alt key-up events; prompt_toolkit alone drops them."""
import sys
from types import SimpleNamespace

import pytest

from syami.interface.win_input import VK_MENU, composed_char

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows console input")


def _key(char: str, down: bool, vk: int):
    from prompt_toolkit.win32_types import INPUT_RECORD

    record = INPUT_RECORD()
    record.EventType = 1  # KEY_EVENT
    event = record.Event.KeyEvent
    event.KeyDown = down
    event.RepeatCount = 1
    event.VirtualKeyCode = vk
    event.uChar.UnicodeChar = char
    return record


def _records(*records):
    from ctypes import wintypes

    from prompt_toolkit.win32_types import INPUT_RECORD

    array = (INPUT_RECORD * len(records))(*records)
    return wintypes.DWORD(len(records)), array


HIGH, LOW, EMOJI = chr(0xD83D), chr(0xDCC4), chr(0x1F4C4)
EXPECTED = "B" + EMOJI + "C"

# What the console delivered in M1 for EXPECTED: B and C on key-down, the emoji's surrogates on Alt key-ups.
SEQUENCE = (_key("B", True, 0x42), _key("B", False, 0x42),
            _key("\x00", True, VK_MENU), _key("\ud83d", False, VK_MENU),
            _key("\x00", True, VK_MENU), _key("\udcc4", False, VK_MENU),
            _key("C", True, 0x43), _key("C", False, 0x43))


def test_only_alt_key_up_events_with_a_character_are_composed():
    assert composed_char(SimpleNamespace(KeyDown=False, VirtualKeyCode=VK_MENU,
                                         uChar=SimpleNamespace(UnicodeChar="\ud83d"))) == "\ud83d"
    assert composed_char(SimpleNamespace(KeyDown=False, VirtualKeyCode=VK_MENU,
                                         uChar=SimpleNamespace(UnicodeChar="\x00"))) is None  # an ordinary Alt release
    assert composed_char(SimpleNamespace(KeyDown=True, VirtualKeyCode=VK_MENU,
                                         uChar=SimpleNamespace(UnicodeChar="x"))) is None
    assert composed_char(SimpleNamespace(KeyDown=False, VirtualKeyCode=0x41,
                                         uChar=SimpleNamespace(UnicodeChar="a"))) is None


def test_the_vt_reader_keeps_the_emoji():
    from syami.interface.win_input import reader_classes

    vt_reader = object.__new__(reader_classes()[1])
    read, records = _records(*SEQUENCE)
    assert "".join(vt_reader._get_keys(read, records)) == EXPECTED


def test_the_console_reader_keeps_the_emoji_after_surrogate_merging():
    from syami.interface.win_input import reader_classes

    reader_class = reader_classes()[0]
    reader = object.__new__(reader_class)
    read, records = _records(*SEQUENCE)
    keys = [reader._insert_key_data(k) for k in reader._get_keys(read, records)]
    merged = list(reader_class._merge_paired_surrogates(keys))
    assert "".join(k.data for k in merged) == "B\U0001F4C4C"
