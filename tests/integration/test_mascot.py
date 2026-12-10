"""The mascot redesign (2026-12-05): the art file, Sixel encoding, the terminal's answers, half blocks,
the setting, and the companion: the start-up dragon (Sixel, half blocks, text), the small dragon above
the input (erased on Enter, never in the scrollback), the summary, `/mascot`, and fallbacks."""
import io
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from rich.console import Console

from syami.application.session.events import Activity, ActivityEvent
from syami.interface.mascot import sixel
from syami.interface.mascot.art import ArtError, Picture, load_art, parse_art
from syami.interface.mascot.companion import Companion, summarize
from syami.interface.mascot.draw import LOWER, UPPER, half_blocks, ptk_fragments, rich_line
from syami.interface.mascot.settings import MascotSettings, load_settings, save_settings
from syami.interface.mascot.terminal import Capabilities, parse_answers, probe

TINY = """syami-art 2
image full 3 7
color a #ff0000
color b #00ff00
ab.
.ab
a..
...
..b
b..
.a.
end
image banner 2 2
color a #ff0000
a.
.a
end
image mini 2 3
color a #ff0000
color b #0000ff
ab
.a
b.
end
"""


# --- the art file -----------------------------------------------------------------------------------

def test_the_shipped_art_has_the_three_pictures_in_the_reference_palette():
    art = load_art()
    assert art is not None and set(art) >= {"full", "banner", "mini"}
    assert art["full"].height == 200 and art["mini"].height == 8  # a compact bitmap (10 rows), a 4-row head
    purples = [c for c in art["full"].palette.values() if c[2] > c[1] + 60 and c[0] > c[1]]
    assert len(purples) >= 10  # the purple dragon
    assert (255, 255, 255) in art["mini"].palette.values() and (0xFF, 0xC9, 0x3C) in art["mini"].palette.values()


@pytest.mark.parametrize("broken, message", [
    ("nope\n", "syami-art 2"),
    (TINY.replace("ab.\n.ab", "ab\n.ab"), "pixels"),
    (TINY.replace("ab.\n.ab", "aZ.\n.ab"), "unknown colour"),
    (TINY.replace("color a #ff0000\ncolor b #00ff00", "color a #ff00"), "color"),
    (TINY.split("image mini")[0], "missing"),
])
def test_a_damaged_art_file_is_named_precisely(broken, message):
    with pytest.raises(ArtError, match=message):
        parse_art(broken)


def test_unloadable_art_gives_none(tmp_path):
    (tmp_path / "art.txt").write_text("nope", encoding="utf-8")
    assert load_art(tmp_path / "art.txt") is None and load_art(tmp_path / "missing.txt") is None


# --- Sixel --------------------------------------------------------------------------------------------

def test_sixel_encoding_paints_only_opaque_pixels_in_bands_of_six():
    full = parse_art(TINY)["full"]
    data = sixel.encode(full)
    assert data.startswith('\x1bP0;1;0q"1;1;3;7') and data.endswith("\x1b\\")
    assert "#0;2;100;0;0" in data and "#1;2;0;100;0" in data
    assert data.count("-") == 2  # 7 rows: two bands
    first_band = data.split('"1;1;3;7')[1].split("-")[0]
    assert "#0" in first_band and "#1" in first_band and "$" in first_band  # two colours, one band
    # colour a in the first band: (0,0), (1,1), (0,2), (1,6 is in band 2) -> column 0 bits 0b101 = "D"
    assert "#0D" in first_band
    shipped = load_art()
    assert shipped is not None and sixel.cells(full) == (1, 1) and sixel.cells(shipped["full"]) == (21, 10)


def test_runs_are_compressed():
    picture = Picture("x", 10, 1, {"a": (1, 2, 3)}, ("a" * 10,))
    assert "!10@" in sixel.encode(picture)


# --- the terminal's answers ---------------------------------------------------------------------------

def test_windows_terminal_answers_mean_sixel_and_its_cell_size():
    caps = parse_answers("\x1b[?61;4;6;7;14;21;22;23;24;28;32;42;52c\x1b[6;20;10t")
    assert caps == Capabilities(True, (10, 20))
    assert parse_answers("\x1b[?61;6;7c").sixel is False  # no 4: no Sixel
    assert parse_answers("") == Capabilities()  # no answer: no Sixel, the usual cell


def test_only_an_interactive_console_is_asked():
    assert probe(Console(file=io.StringIO())) == Capabilities()


# --- half blocks --------------------------------------------------------------------------------------

def test_two_pixels_per_cell_with_transparency():
    rows = half_blocks(parse_art(TINY)["mini"])
    assert len(rows) == 2
    top = rows[0]
    assert (top[0].char, top[0].fg, top[0].bg) == (UPPER, (255, 0, 0), None)  # a over transparent
    assert (top[1].char, top[1].fg, top[1].bg) == (UPPER, (0, 0, 255), (255, 0, 0))  # b over a
    assert (rows[1][0].char, rows[1][0].fg) == (UPPER, (0, 0, 255)) and rows[1][1].char == " "
    lower_only = half_blocks(Picture("x", 1, 2, {"a": (9, 9, 9)}, (".", "a")))[0][0]
    assert (lower_only.char, lower_only.fg) == (LOWER, (9, 9, 9))
    assert rich_line(top).plain == UPPER * 2
    assert ptk_fragments(top) == [("#ff0000", UPPER), ("#0000ff bg:#ff0000", UPPER)]


# --- the setting -------------------------------------------------------------------------------------

def test_the_setting_round_trips_and_reads_the_earlier_design(tmp_path):
    path = tmp_path / "settings.json"
    assert load_settings(path) == MascotSettings()
    path.write_text(json.dumps({"mascot": {"mode": "off", "style": "ascii"}, "llm": {"enabled": True}}))
    assert load_settings(path) == MascotSettings(False, "text")  # earlier keys understood
    assert save_settings(MascotSettings(True, "blocks"), path)
    data = json.loads(path.read_text())
    assert data["mascot"] == {"shown": True, "style": "blocks"} and data["llm"] == {"enabled": True}


# --- the companion -----------------------------------------------------------------------------------

def terminal(width=120, height=40, colours: Any = "truecolor"):
    buffer = io.StringIO()
    console = Console(file=buffer, force_terminal=True, width=width, height=height, color_system=colours,
                      legacy_windows=False)
    return console, buffer


def companion(console, tmp_path, sixel_ok=False, **settings):
    return Companion(console, MascotSettings(**settings), settings_file=tmp_path / "settings.json",
                     capabilities=lambda c: Capabilities(sixel_ok, (10, 20)))


def test_the_style_follows_what_the_terminal_can_draw(tmp_path):
    console, _ = terminal()
    assert companion(console, tmp_path, sixel_ok=True).banner_style() == "sixel"
    assert companion(console, tmp_path, sixel_ok=False).banner_style() == "blocks"
    assert companion(console, tmp_path, sixel_ok=True, style="blocks").banner_style() == "blocks"
    assert companion(console, tmp_path, style="text").banner_style() == "text"
    sixteen, _ = terminal(colours="standard")
    assert companion(sixteen, tmp_path, sixel_ok=True).banner_style() == "text"
    no_art = Companion(console, MascotSettings(), art=None, capabilities=lambda c: Capabilities(True))
    assert no_art.banner_style() == "text" and no_art.mini_style() == "text"


def test_the_sixel_banner_writes_text_first_then_the_image_once(tmp_path):
    console, buffer = terminal()
    companion(console, tmp_path, sixel_ok=True).banner(greeting="Good evening! Welcome back. Ready when you are.")
    out = buffer.getvalue()
    assert out.count("\x1bP0;1;0q") == 1 and "\x1b[10A" in out  # 10 rows reserved, then the image drawn last
    assert out.index("Local File Intelligence") < out.index("\x1bP0;1;0q")  # nothing written over the image
    assert out.index("Welcome back") > out.index("\x1b\\")  # the greeting below the image
    assert "Find files" not in out  # no feature list


def test_the_dragon_scales_down_for_a_short_window_keeping_its_aspect(tmp_path):
    console, buffer = terminal(height=12)
    companion(console, tmp_path, sixel_ok=True).banner()
    out = buffer.getvalue()
    assert "\x1bP0;1;0q" in out and "\x1b[6A" in out  # 12 rows: a 6-row dragon
    width, height = (int(n) for n in out.split('"1;1;')[1].split("#")[0].split(";"))
    assert height == 120 and abs(width / height - 203 / 200) < 0.02


def test_a_very_short_or_narrow_terminal_falls_back_from_sixel(tmp_path):
    short, buffer = terminal(height=10)
    companion(short, tmp_path, sixel_ok=True).banner()
    assert "\x1bP" not in buffer.getvalue()
    narrow, buffer = terminal(width=30)
    companion(narrow, tmp_path, sixel_ok=True).banner()
    assert "Welcome back" in buffer.getvalue() and "\x1bP" not in buffer.getvalue()


def test_the_blocks_banner_and_the_text_banner(tmp_path):
    console, buffer = terminal()
    companion(console, tmp_path).banner()
    out = buffer.getvalue()
    assert "▀" in out and "Local File Intelligence" in out and "Welcome back" in out
    plain, buffer = terminal(colours="standard")
    companion(plain, tmp_path).banner(greeting="Good morning! Welcome to Syami. Let's set up your first workspace.")
    assert "▀" not in buffer.getvalue() and "set up your first workspace" in buffer.getvalue()


def test_greetings_follow_the_local_time_and_the_first_visit():
    from syami.interface import copy

    assert copy.greeting(True, 9) == "Good morning! Welcome to Syami. Let's set up your first workspace."
    assert copy.greeting(False, 14) == "Good afternoon! Welcome back. Ready when you are."
    assert copy.greeting(False, 21).startswith("Good evening!") and copy.greeting(False, 2).startswith("Good evening!")


def test_the_small_dragon_sits_above_the_input_with_the_latest_summary(tmp_path):
    console, _ = terminal()
    mascot = companion(console, tmp_path)
    mascot._size = lambda: (120, 40)
    fragments = mascot.region_fragments()
    lines = "".join(text for _, text in fragments).split("\n")
    assert len(lines) == 5 and lines[-1] == ""  # four rows of the small head, then the input line
    assert "Syami · listening" in lines[1] and "/help" in lines[2]  # beside the head's middle rows
    mascot.on_event(ActivityEvent(Activity.INDEXING, background=True))
    mascot.after(SimpleNamespace())
    text = "".join(t for _, t in mascot.region_fragments())
    assert "Syami · listening" in text and "indexing in the background" in text  # both, independently
    mascot._size = lambda: (30, 40)  # narrow: the words alone, the indexing note kept (D-121)
    assert "".join(t for _, t in mascot.region_fragments()) == "Syami · listening · indexing in the background\n"
    mascot.on_event(ActivityEvent(Activity.IDLE, background=True))  # the lane finished or was paused
    assert "".join(t for _, t in mascot.region_fragments()) == "Syami · listening\n"
    assert "ready" not in "".join(t for _, t in mascot.region_fragments(label=None))


def test_the_input_line_area_is_erased_and_the_input_echoed(tmp_path):
    console, buffer = terminal()
    mascot = companion(console, tmp_path)
    session = SimpleNamespace(bottom_toolbar="old", app=SimpleNamespace(erase_when_done=False), color_depth=None)
    mascot.prepare(session)
    assert session.bottom_toolbar is None and session.app.erase_when_done is True
    assert session.color_depth is not None
    mascot.echo("DBMS notes")
    assert buffer.getvalue().count("DBMS notes") == 1
    mascot.command("/mascot off")
    mascot.prepare(session)
    assert session.app.erase_when_done is False and mascot.message("base") == "base"
    buffer.truncate(0)
    mascot.echo("x")
    assert buffer.getvalue() == ""  # the input line stayed: no echo


def test_summaries_describe_the_latest_response():
    from syami.application.session.coordinator import Message

    def search(count, workspace="College", everywhere=False):
        result_set = SimpleNamespace(items=[object()] * count, everywhere=everywhere, workspace=workspace,
                                     response=SimpleNamespace(clarification=None))
        from syami.application.session.coordinator import SearchOutcome

        return SearchOutcome(result_set)  # type: ignore[arg-type]
    assert summarize(search(3)) == "found 3 files in College"
    assert summarize(search(1, everywhere=True)) == "found 1 file in every workspace"
    assert summarize(search(0)) == "nothing found in College"
    assert summarize(Message("x", error=True)) == "that didn't work; see above"
    assert summarize(Message("help")) == "listening"  # available for a request; says nothing about indexing


def test_mascot_commands_hide_restore_and_choose_the_style(tmp_path):
    console, _ = terminal()
    mascot = companion(console, tmp_path)

    def say(text: str) -> str:
        reply = mascot.command(text)
        assert reply is not None
        return reply
    assert mascot.command("/help") is None and mascot.command("hello") is None
    assert "hidden" in say("/mascot sleep") and not mascot.enabled
    assert "back" in say("/mascot wake") and mascot.enabled
    assert "text" in say("/mascot ascii") and mascot.settings.style == "text"
    assert load_settings(tmp_path / "settings.json") == MascotSettings(True, "text")
    assert say("/mascot full").startswith("Use /mascot")  # the old modes are gone
    assert "shown" in say("/mascot")


def test_nothing_is_drawn_outside_an_interactive_terminal(tmp_path):
    buffer = io.StringIO()
    console = Console(file=buffer, width=100)
    mascot = companion(console, tmp_path)
    assert not mascot.enabled
    mascot.banner()
    assert "▀" not in buffer.getvalue() and "Welcome back" in buffer.getvalue()
    with mascot.working("Searching..."):
        pass


def test_a_drawing_failure_turns_the_mascot_off_and_the_session_goes_on(tmp_path):
    console, buffer = terminal()
    mascot = companion(console, tmp_path, sixel_ok=True)
    mascot._banner_sixel = lambda: (_ for _ in ()).throw(RuntimeError("boom"))  # type: ignore[method-assign]
    mascot.banner()
    assert not mascot.enabled and "Welcome back" in buffer.getvalue()


def test_the_working_strip_shows_the_small_dragon(tmp_path):
    console, buffer = terminal()
    mascot = companion(console, tmp_path)
    strip = mascot._working_strip("Searching...")
    console.print(strip)
    assert "▀" in buffer.getvalue() and "Searching..." in buffer.getvalue()
