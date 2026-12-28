"""How much of the computer reading files may use (runtime/pace.py)."""
import pytest

from syami.infrastructure.runtime import pace, settings_file
from syami.infrastructure.runtime.pace import Computer, Governor, decide

GIB = 1024 ** 3
AWAY = Computer(idle_seconds=600, free_memory=8 * GIB, busy_elsewhere=0.05)


@pytest.mark.parametrize("computer, level, reason", [
    (Computer(idle_seconds=5, free_memory=8 * GIB), "gentle", "in_use"),
    (AWAY, "full", "away"),
    (Computer(idle_seconds=600, free_memory=8 * GIB, busy_elsewhere=0.6), "gentle", "in_use"),  # a video is being made
    (Computer(idle_seconds=600, free_memory=8 * GIB, full_screen=True), "gentle", "in_use"),  # a film is being watched
    (Computer(idle_seconds=600, free_memory=8 * GIB, on_battery=True), "least", "battery"),
    (Computer(idle_seconds=600, free_memory=GIB // 2), "least", "memory"),
    (Computer(), "gentle", "in_use"),  # nothing could be read about the computer
])
def test_gentle_steps_back_unless_nobody_is_there(computer, level, reason):
    found = decide("gentle", computer)
    assert (found.level, found.reason) == (level, reason)
    assert found.threads >= 1 and 0 < found.readers <= 1


def test_fast_gives_way_only_when_memory_is_short():
    assert decide("fast", Computer(on_battery=True, free_memory=8 * GIB)).full
    assert decide("fast", Computer(free_memory=GIB // 2)).reason == "memory"


def test_speed_up_now_lasts_until_it_is_taken_back():
    governor = Governor(look=lambda: Computer(free_memory=8 * GIB), speed=lambda: "gentle")
    assert not governor.now().full
    governor.boost(True)
    assert governor.now().full
    governor.boost(False)
    assert not governor.now().full


def test_the_choice_is_kept_beside_the_other_settings(syami_home):
    path = syami_home / "settings.json"
    syami_home.mkdir(parents=True, exist_ok=True)
    assert pace.chosen_speed() == "gentle"
    settings_file.update_section(path, "llm", {"enabled": True})
    assert pace.choose_speed("fast") is None and pace.chosen_speed() == "fast"
    assert settings_file.read(path)["llm"] == {"enabled": True}
    with pytest.raises(ValueError):
        pace.choose_speed("warp")
    settings_file.update_section(path, "indexing", {"speed": 7})  # damaged by hand
    assert pace.chosen_speed() == "gentle"
