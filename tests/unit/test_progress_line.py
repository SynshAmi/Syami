"""D-129: the indexing progress line under the input (interface/progress.py)."""
from types import SimpleNamespace

from syami.interface.progress import IndexProgress, bar, describe, time_left


def start(stage, files=120, waiting=0, remaining=None, failed=0, elsewhere=False):
    progress = SimpleNamespace(stage=stage, files=files, remaining_seconds=remaining,
                               coverage={"waiting": waiting, "failed": failed})
    return SimpleNamespace(progress=progress, indexing_elsewhere=elsewhere)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def rig(states):
    clock = Clock()
    queue = list(states)
    coordinator = SimpleNamespace(workspace_start=lambda restored=True: queue.pop(0) if len(queue) > 1 else queue[0])
    return IndexProgress(coordinator, show_after=2.0, done_for=10.0, clock=clock), clock, queue


def test_time_left_is_rounded_loosely_and_says_nothing_without_a_pace():
    assert time_left(None) == ""
    assert time_left(20) == "less than a minute left"
    assert time_left(80) == "about a minute left"
    assert time_left(4 * 60) == "about 4 minutes left"
    assert time_left(13 * 60) == "about 15 minutes left"
    assert time_left(5 * 3600) == "about 5 hours left"
    assert time_left(3 * 86400) == "about 3 days left"


def test_each_stage_says_what_is_happening():
    assert describe(None) == ("none", None)
    assert describe(start("first_look", files=1234))[1] == "Looking through your folders… 1,234 files found so far"
    line = describe(start("reading", files=120, waiting=75, remaining=130))[1]
    assert line is not None
    assert line.startswith("Preparing files for search: 45 of 120 ready ") and line.endswith("about 2 minutes left")
    estimating = describe(start("reading", files=120, waiting=75))[1]
    assert estimating is not None and estimating.endswith("ready ▕████░░░░░░▏")
    assert describe(start("ready", files=120))[1] == "✓ All 120 files are ready to search"
    assert describe(start("ready", files=120, failed=3))[1] == ("117 of 120 files are ready to search · 3 couldn't "
                                                                 "be read (/status)")
    for stage in ("reading", "ready"):  # the counts are shared, so it doesn't matter which Syami process does the work
        assert describe(start(stage, waiting=1, elsewhere=True)) == describe(start(stage, waiting=1))
    assert bar(5, 10) == "▕█████░░░░░▏" and bar(0, 0) == "▕░░░░░░░░░░▏"


def test_a_small_folder_that_finishes_at_once_shows_nothing():
    progress, clock, _ = rig([start("reading", waiting=3), start("ready")])
    progress.poll()  # busy, but only just
    assert progress.text is None and progress.toolbar() is None
    clock.now = 1.0
    progress.poll()  # ready within show_after: no progress line, no completion line
    assert progress.text is None


def test_longer_work_shows_progress_then_says_once_that_it_finished():
    progress, clock, _ = rig([start("first_look", files=40), start("reading", waiting=30, remaining=600),
                              start("reading", waiting=5, remaining=60), start("ready")])
    progress.poll()
    clock.now = 2.5
    progress.poll()
    assert progress.text and progress.text.startswith("Preparing files for search: 90 of 120 ready")
    clock.now = 5
    progress.poll()
    assert "115 of 120" in progress.text
    clock.now = 8
    progress.poll()
    assert progress.text == "✓ All 120 files are ready to search"  # finishing said once
    clock.now = 17
    progress.poll()
    assert progress.text is not None  # still within done_for
    clock.now = 19
    progress.poll()
    assert progress.text is None and progress.toolbar() is None  # then the line goes away


def test_a_failure_to_read_progress_never_breaks_the_prompt():
    def broken(restored=True):
        raise OSError("database busy")
    progress = IndexProgress(SimpleNamespace(workspace_start=broken))
    progress.poll()
    assert progress.text is None and progress.toolbar() is None


def test_the_prompt_has_a_bottom_line_only_while_there_is_progress_to_show():
    """D-131: prompt_toolkit draws its toolbar whenever one is set (a white bar even when the toolbar returns
    nothing), so the toolbar itself is set and removed with the line."""
    progress, clock, queue = rig([start("ready")])
    invalidated = []
    session = SimpleNamespace(bottom_toolbar="left over", app=SimpleNamespace(is_running=True,
                                                                               invalidate=lambda: invalidated.append(1)))
    progress.attach(session)
    assert session.bottom_toolbar is None  # nothing to show: no toolbar at all
    queue[:] = [start("reading", waiting=50, remaining=60)]
    progress.poll()
    clock.now = 3.0
    progress.poll()
    progress._sync()
    assert session.bottom_toolbar is not None and "Preparing files" in str(session.bottom_toolbar())
    queue[:] = [start("ready")]
    progress.poll()
    progress._sync()
    assert session.bottom_toolbar is not None  # "all ready" is said for a while
    clock.now = 20.0
    progress.poll()
    progress._sync()
    assert session.bottom_toolbar is None and invalidated  # then the line and its toolbar are gone
