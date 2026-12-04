"""The mascot's sprite sheet (D-089): the shipped artwork is complete and faithful to the approved palette,
the replaceable format is validated line by line, and a missing or broken sheet degrades to text."""
import logging

import pytest

from syami.interface.mascot import sprites
from syami.interface.mascot.sprites import (
    FULL,
    LOWER,
    UPPER,
    Animation,
    Cell,
    SpriteSheetError,
    cells,
    load_sheet,
    parse_sheet,
)
from syami.interface.mascot.state import Expression

# The reference's palette (bg, primary, accent, highlight, flame) plus its eye shine and flame core.
REFERENCE_COLOURS = {"#0B0814", "#6B46C1", "#A855F7", "#D8B4FE", "#FFB143", "#FFE3A3", "#FFFFFF"}

MINIMAL = """syami-sprites 1
palette
  P #A855F7
end
frame mini.idle
  .P.
  PPP
end
frame full.idle
  P
end
animation mini.idle = idle:1
animation full.idle = idle
"""


@pytest.fixture
def shipped():
    sheet = parse_sheet(sprites.SHEET_PATH.read_text(encoding="utf-8"))
    return sheet


def test_the_shipped_sheet_has_every_expression_for_the_companion(shipped):
    for expression in Expression:
        animation = shipped.animations.get(f"mini.{expression.value}")
        assert animation is not None, expression
    assert "full.startup" in shipped.animations and "full.idle" in shipped.animations


def test_the_shipped_sprites_keep_the_reference_identity(shipped):
    used = {colour for sprite in shipped.sprites.values() for row in sprite.pixels for colour in row if colour}
    assert used <= REFERENCE_COLOURS
    assert {"#6B46C1", "#A855F7", "#D8B4FE", "#FFB143"} <= used  # the drake's purples and its flame
    minis = [s for n, s in shipped.sprites.items() if n.startswith("mini.")]
    fulls = [s for n, s in shipped.sprites.items() if n.startswith("full.")]
    assert {(s.width, s.height) for s in minis} == {(12, 4)}  # two terminal rows, one stable width
    assert {(s.width, s.height) for s in fulls} == {(28, 22)}  # eleven rows, only at start-up


def test_the_wake_animation_lasts_under_a_second(shipped):
    for name in ("mini.startup", "full.startup"):
        assert 0.5 <= shipped.animations[name].length <= 0.9


def test_a_minimal_sheet_parses_and_a_missing_expression_falls_back_to_idle():
    sheet = parse_sheet(MINIMAL)
    assert sheet.sprite("mini.idle").pixels == ((None, "#A855F7", None), ("#A855F7",) * 3)
    assert sheet.animation("mini", "searching") is sheet.animations["mini.idle"]
    assert sheet.animations["full.idle"].frames == (("full.idle", 1.0),)


@pytest.mark.parametrize("text, message", [
    ("syami-sprites 2\n", "line 1"),
    (MINIMAL.replace("  PPP", "  PP"), "must be 3 wide"),
    (MINIMAL.replace("  PPP", "  PQP"), "not in the palette"),
    (MINIMAL.replace("P #A855F7", "P purple"), "palette entry"),
    (MINIMAL.replace("idle:1", "idle:0"), "frame times"),
    (MINIMAL.replace("mini.idle = idle:1", "mini.idle = wink:1"), "unknown frame mini.wink"),
    (MINIMAL.replace("animation full.idle = idle\n", ""), "no 'animation full.idle'"),
    (MINIMAL.replace("frame full.idle\n  P\nend\n", "frame full.idle\n  P\n"), "not closed"),
    (MINIMAL.replace("frame full.idle", "frame Full"), "frame names"),
    (MINIMAL + "frame mini.idle\n  P\nend\n", "defined twice"),
    (MINIMAL + "flourish\n", "unexpected"),
])
def test_format_errors_name_the_problem(text, message):
    with pytest.raises(SpriteSheetError, match=message):
        parse_sheet(text)


def test_a_missing_or_broken_sheet_is_logged_and_gives_none(tmp_path, caplog):
    broken = tmp_path / "broken.txt"
    broken.write_text("syami-sprites 1\nframe mini.idle\n", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert load_sheet(tmp_path / "missing.txt") is None
        assert load_sheet(broken) is None
    assert caplog.text.count("Mascot artwork unavailable") == 2
    undecodable = tmp_path / "binary.txt"
    undecodable.write_bytes(b"\xff\xfe\x00")
    assert load_sheet(undecodable) is None


def test_half_blocks_pair_two_pixel_rows_per_cell():
    sheet = parse_sheet(MINIMAL.replace(".P.\n  PPP", "PP.L\n  .DDL\n  P...").replace(
        "P #A855F7", "P #A855F7\n  D #6B46C1\n  L #D8B4FE"))
    rows = cells(sheet.sprite("mini.idle"))
    assert len(rows) == 2  # three pixel rows: the odd one gets a transparent partner
    assert rows[0] == [Cell(UPPER, "#A855F7"), Cell(UPPER, "#A855F7", "#6B46C1"),  # top colour, bottom colour
                       Cell(LOWER, "#6B46C1"), Cell(FULL, "#D8B4FE")]
    assert rows[1] == [Cell(UPPER, "#A855F7"), Cell(" "), Cell(" "), Cell(" ")]


def test_animation_frames_loop_and_report_the_time_to_the_next_change():
    animation = Animation((("a", 1.0), ("b", 0.5)))
    assert animation.frame_at(0.2) == ("a", pytest.approx(0.8))
    assert animation.frame_at(1.2) == ("b", pytest.approx(0.3))
    assert animation.frame_at(1.6)[0] == "a"  # looped
    assert Animation((("still", 1.0),)).frame_at(99.0) == ("still", float("inf"))
