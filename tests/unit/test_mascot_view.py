"""Drawing Syami (D-089, D-077): layouts never exceed the terminal, shrink in steps as it narrows, keep
ASCII output pure ASCII, use only single-cell glyphs, and the two adapters draw the same thing."""
import pytest
from rich.cells import cell_len
import wcwidth

from syami.interface.mascot.sprites import SHEET_PATH, parse_sheet
from syami.interface.mascot.state import Expression, View
from syami.interface.mascot.view import Artist, banner, line_width, strip, to_ptk, to_rich

SHEET = parse_sheet(SHEET_PATH.read_text(encoding="utf-8"))
ARTISTS = {
    "blocks": Artist("blocks", SHEET),
    "ascii": Artist("ascii", SHEET),
    "no sheet": Artist("blocks", None),  # the artwork is missing: text faces with their own timings
}


def views():
    for expression in Expression:
        yield View(expression, 0.0)
    yield View(Expression.SLEEPING, 0.0, dozing=True)
    yield View(Expression.READING, 0.0, background=True)


@pytest.mark.parametrize("style", ARTISTS)
@pytest.mark.parametrize("width", [0, 5, 11, 12, 20, 29, 30, 31, 40, 60, 80, 120, 200])
def test_the_strip_never_exceeds_the_width(style, width):
    artist = ARTISTS[style]
    for view in views():
        for now in (0.0, 0.4, 3.0, 7.9):
            for height in (1, 2):
                lines = strip(artist, view, now, width, height)
                assert len(lines) <= height
                assert all(line_width(line) <= width for line in lines), (view, width, height)


def test_the_strip_shrinks_in_steps():
    artist = ARTISTS["blocks"]
    idle = View(Expression.IDLE, 0.0)
    assert len(strip(artist, idle, 0.0, 80)) == 2  # face beside two lines
    assert len(strip(artist, idle, 0.0, 80, height=1)) == 1  # a short terminal: one line
    assert len(strip(artist, idle, 0.0, 25)) == 1  # too narrow for the face
    assert to_rich(strip(artist, idle, 0.0, 25)).plain.startswith("Syami")
    assert strip(artist, idle, 0.0, 8) == []  # very narrow: nothing


def test_labels_details_and_accents_follow_the_view():
    artist = ARTISTS["blocks"]
    plain = lambda view, **kw: to_rich(strip(artist, view, 0.0, 100, **kw)).plain  # noqa: E731
    assert "ready" in plain(View(Expression.IDLE, 0.0)) and "/help" in plain(View(Expression.IDLE, 0.0))
    assert "done ✦" in plain(View(Expression.SUCCESS, 0.0))
    assert "indexing in the background" in plain(View(Expression.READING, 0.0, background=True))
    assert "/wake" in plain(View(Expression.SLEEPING, 0.0))
    assert "any key" in plain(View(Expression.SLEEPING, 0.0, dozing=True))
    assert "Searching (loading" in plain(View(Expression.SEARCHING, 0.0), label="Searching (loading the model)")


def test_ascii_output_is_pure_ascii_and_blocks_are_single_cell():
    for view in views():
        for now in (0.0, 0.5, 1.0):
            text = to_rich(strip(ARTISTS["ascii"], view, now, 100)).plain
            text.encode("ascii")
            for char in to_rich(strip(ARTISTS["blocks"], view, now, 100)).plain.replace("\n", ""):
                assert cell_len(char) == 1 and wcwidth.wcwidth(char) == 1, repr(char)
    for mode in ("compact", "full"):
        to_rich(banner(ARTISTS["ascii"], mode, None, 100, 40)).plain.encode("ascii")


def test_each_expression_draws_a_distinct_face_in_both_styles():
    for style in ("blocks", "ascii"):
        artist = ARTISTS[style]
        faces = {}
        for expression in (Expression.IDLE, Expression.SUCCESS, Expression.ERROR, Expression.OFF_TOPIC,
                           Expression.SLEEPING, Expression.READING):
            frame, _ = artist.frame("mini", View(expression, 0.0), 0.0)
            faces[expression] = to_rich(artist.face(frame)).plain + repr(artist.face(frame))
        assert len(set(faces.values())) == len(faces), style


@pytest.mark.parametrize("width", [10, 30, 40, 54, 80, 120])
@pytest.mark.parametrize("height", [10, 20, 40])
def test_the_banner_fits_and_falls_back_from_full_to_compact_to_text(width, height):
    for style in ARTISTS:
        for mode in ("compact", "full"):
            lines = banner(ARTISTS[style], mode, None, width, height)
            assert all(line_width(line) <= width for line in lines)
            plain = to_rich(lines).plain
            assert "Syami locked in." in plain or width < 20
    assert len(banner(ARTISTS["blocks"], "full", None, 80, 40)) == 13  # the large sprite, 11 rows
    assert len(banner(ARTISTS["blocks"], "full", None, 50, 40)) == 6  # too narrow: compact
    assert len(banner(ARTISTS["blocks"], "full", None, 80, 15)) == 6  # too short: compact
    assert len(banner(ARTISTS["ascii"], "full", None, 80, 40)) == 6  # no sprite in plain text
    assert len(banner(ARTISTS["blocks"], "compact", None, 80, 40)) == 6  # as tall as the old banner


def test_the_adapters_draw_the_same_text():
    for view in views():
        lines = strip(ARTISTS["blocks"], view, 0.0, 80)
        assert "".join(text for _, text in to_ptk(lines)) == to_rich(lines).plain
    fragments = to_ptk(strip(ARTISTS["blocks"], View(Expression.IDLE, 0.0), 0.0, 80))
    assert any(style.startswith("fg:#") and " bg:#" in style for style, _ in fragments)  # two-colour cells


def test_animated_expressions_change_frames_and_static_ones_do_not():
    artist = ARTISTS["blocks"]
    searching = View(Expression.SEARCHING, 0.0)
    assert artist.frame("mini", searching, 0.1)[0] != artist.frame("mini", searching, 0.5)[0]
    assert artist.frame("mini", View(Expression.SLEEPING, 0.0), 0.0)[1] == float("inf")
    idle_frames = {artist.frame("mini", View(Expression.IDLE, 0.0), t / 10)[0] for t in range(80)}
    assert {"mini.idle", "mini.blink", "mini.breathe"} <= idle_frames
