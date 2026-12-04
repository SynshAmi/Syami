"""Syami in the terminal (D-089; ASSISTANT_TASKS_MODELS §17.1): capability fallbacks, the persistent
setting, /sleep /wake /mascot, the skippable wake animation, expressions driven by a real session's
events, the input line's hooks, resizing, and failure isolation (the mascot can never break a session)."""
import io
import json
import threading
from typing import Any

import pytest
from rich.console import Console
from rich.progress import Progress

from syami.application.session.coordinator import Message, SessionCoordinator
from syami.application.session.events import Activity, ActivityBus, ActivityEvent
from syami.domain.request import Request, RequestKind, Source
from syami.interface.console import THEME, make_console
from syami.interface.mascot import companion as companion_module
from syami.interface.mascot.companion import Companion, supports_blocks
from syami.interface.mascot.settings import MascotSettings, load_settings, save_settings, settings_path
from syami.interface.mascot.sprites import SHEET_PATH, parse_sheet
from syami.interface.mascot.state import AUTO_SLEEP_SECONDS, Expression
from syami.interface.render import render_banner
from tests.search_env import SearchEnv

SHEET = parse_sheet(SHEET_PATH.read_text(encoding="utf-8"))


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def terminal(width=100, height=40, color_system: Any = "truecolor", legacy_windows=False, encoding=None,
             **kwargs) -> Console:
    """A Rich console that behaves as an interactive terminal, writing to a buffer."""
    buffer: Any = io.StringIO()
    if encoding:
        buffer = io.TextIOWrapper(io.BytesIO(), encoding=encoding, write_through=True)
    console = Console(file=buffer, width=width, height=height, force_terminal=True, color_system=color_system,
                      legacy_windows=legacy_windows, theme=THEME, markup=False, highlight=False, emoji=False,
                      **kwargs)
    return console


def output(console) -> str:
    file: Any = console.file
    if isinstance(file, io.TextIOWrapper):
        raw: Any = file.buffer
        return raw.getvalue().decode(file.encoding)
    return file.getvalue()


def reply(companion, text) -> str:
    """The companion's reply to a mascot command (it must be one)."""
    answer = companion.command(text)
    assert answer is not None, text
    return answer


def make(console=None, settings=MascotSettings(), clock=None, **kwargs):
    clock = clock or Clock()
    kwargs.setdefault("sheet", SHEET)
    return Companion(console or terminal(), settings, clock=clock, sleep=clock.sleep, **kwargs)


# --- capabilities and fallbacks ------------------------------------------------------------------------------

def test_a_modern_terminal_gets_half_block_sprites():
    companion = make()
    assert companion.enabled and companion.artist.style == "blocks"


@pytest.mark.parametrize("console", [
    pytest.param(lambda: terminal(color_system=None), id="no colour"),
    pytest.param(lambda: terminal(color_system="standard"), id="16 colours"),
    pytest.param(lambda: terminal(legacy_windows=True), id="legacy console"),
    pytest.param(lambda: terminal(no_color=True), id="NO_COLOR"),
    pytest.param(lambda: terminal(encoding="cp1252"), id="cp1252 output"),
])
def test_limited_terminals_get_the_plain_text_face(console):
    companion = make(console())
    assert companion.enabled and companion.artist.style == "ascii"
    companion.banner(animate=False)
    text = output(companion.console)
    assert "Syami locked in." in text and "( o  o )" in text
    assert "▀" not in text and "▄" not in text


def test_non_interactive_output_has_no_mascot_and_the_plain_banner():
    plain = make_console(file=io.StringIO(), width=80, color_system=None)
    companion = make(plain)
    assert not companion.interactive and not companion.enabled
    companion.banner()
    expected = make_console(file=io.StringIO(), width=80, color_system=None)
    render_banner(expected)
    assert output(plain) == output(expected)


def test_missing_artwork_degrades_to_text_and_is_said_so():
    companion = make(sheet=None)
    assert companion.enabled and companion.artist.style == "ascii"
    assert "artwork is unavailable" in reply(companion, "/mascot")
    assert companion.strip_lines(80)  # still a face


def test_style_setting_overrides_detection():
    assert make(settings=MascotSettings("compact", "ascii")).artist.style == "ascii"
    assert make(terminal(color_system="standard"), MascotSettings("compact", "blocks")).artist.style == "blocks"
    assert supports_blocks(terminal()) and not supports_blocks(make_console(file=io.StringIO()))


# --- the persistent setting -------------------------------------------------------------------------------------

def test_the_setting_round_trips_keeps_other_keys_and_survives_corruption(syami_home):
    path = settings_path()
    assert load_settings() == MascotSettings("compact", "auto")  # no file: defaults
    syami_home.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"other": 1, "mascot": {"mode": "off"}}), encoding="utf-8")
    assert load_settings() == MascotSettings("off", "auto")
    assert save_settings(MascotSettings("full", "ascii"))
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored == {"other": 1, "mascot": {"mode": "full", "style": "ascii"}}
    path.write_text("{not json", encoding="utf-8")
    assert load_settings() == MascotSettings()
    path.write_text(json.dumps({"mascot": {"mode": "huge", "style": 3}}), encoding="utf-8")
    assert load_settings() == MascotSettings()
    with pytest.raises(ValueError):
        save_settings(MascotSettings("huge", "auto"))


def test_a_setting_that_cannot_be_saved_still_applies_for_the_session(tmp_path):
    blocked = tmp_path / "is_a_folder"
    (blocked / "settings.json").mkdir(parents=True)
    companion = make(settings_file=blocked / "settings.json")
    answer = reply(companion, "/mascot off")
    assert "Not saved" in answer and not companion.enabled


# --- /sleep, /wake, /mascot -------------------------------------------------------------------------------------

def test_sleep_and_wake_are_presentation_commands():
    clock = Clock()
    companion = make(clock=clock)
    assert "Going to sleep" in reply(companion, "/sleep")
    clock.now += 1
    companion.on_event(ActivityEvent(Activity.SEARCHING))
    assert companion.state.view(clock.now).expression is Expression.SLEEPING
    assert reply(companion, "/wake") == "I'm up."
    assert companion.state.view(clock.now).expression is Expression.SEARCHING
    for not_ours in ("/status", "sleep", "/sleep now", "hello", "/mascots"):
        assert companion.command(not_ours) is None  # these go to the session as before


def test_mascot_modes_and_styles_are_saved_for_next_time():
    companion = make()
    assert reply(companion, "/mascot").startswith("Mascot: compact, drawn with blocks.")
    assert "Saved for next time" in reply(companion, "/mascot ascii")
    assert companion.artist.style == "ascii"
    assert "Saved" in reply(companion, "/mascot off") and not companion.enabled
    assert "mascot is off" in reply(companion, "/sleep")
    assert load_settings() == MascotSettings("off", "ascii")
    assert not make(settings=None).enabled  # the next session starts with it off
    assert "full" in reply(companion, "/mascot wobble")  # usage
    assert "large Syami" in reply(companion, "/mascot FULL")
    assert companion.enabled and companion.settings.mode == "full"


# --- the wake animation ------------------------------------------------------------------------------------

def test_the_wake_animation_plays_under_a_second_and_ends_on_the_still_greeting():
    clock = Clock()
    companion = make(clock=clock, keys=lambda: False)
    start = clock.now
    companion.banner()
    assert 0.6 <= clock.now - start <= 0.9
    text = output(companion.console)
    assert text.count("Syami locked in.") >= 2  # redrawn in place, frame by frame
    assert "Local File Intelligence" in text


def test_any_key_skips_the_wake_animation_without_consuming_it():
    clock = Clock()
    presses = iter([False, False, True])
    companion = make(clock=clock, keys=lambda: next(presses, True))
    start = clock.now
    companion.banner()
    assert clock.now - start < 0.1
    assert "Syami locked in." in output(companion.console)


def test_ctrl_c_during_the_wake_animation_only_skips_it():
    clock = Clock()

    def keys():
        raise KeyboardInterrupt

    companion = make(clock=clock, keys=keys)
    companion.banner()
    assert "Syami locked in." in output(companion.console)


def test_the_full_mode_shows_the_large_sprite_where_it_fits():
    wide = make(terminal(width=100, height=40), MascotSettings("full"), keys=lambda: True)
    wide.banner()
    narrow = make(terminal(width=50, height=40), MascotSettings("full"), keys=lambda: True)
    narrow.banner()
    assert output(wide.console).count("\n") > output(narrow.console).count("\n") + 4


# --- failure isolation -----------------------------------------------------------------------------------------

def test_a_drawing_failure_falls_back_to_the_plain_banner_and_turns_the_mascot_off(caplog):
    companion = make()

    def broken(frame):
        raise RuntimeError("bad sprite")

    setattr(companion.artist, "face", broken)
    companion.banner(animate=False)
    assert "Syami locked in." in output(companion.console)
    assert not companion.enabled and "mascot stopped drawing" in caplog.text
    assert companion.prepare(type("S", (), {"style": None, "bottom_toolbar": "x"})()) is None


def test_a_failing_toolbar_returns_nothing_instead_of_raising():
    companion = make()
    setattr(companion.artist, "face", lambda frame: 1 / 0)
    assert list(companion.toolbar()) == []
    assert not companion.enabled


def test_events_from_other_threads_never_disturb_drawing():
    companion = Companion(terminal(), MascotSettings(), sheet=SHEET)  # the real clock
    bus = ActivityBus()
    companion.attach(bus)
    stop = threading.Event()

    def publish():
        activities = list(Activity)
        i = 0
        while not stop.is_set():
            bus.publish(activities[i % len(activities)], background=bool(i % 3 == 0))
            i += 1

    thread = threading.Thread(target=publish)
    thread.start()
    try:
        for _ in range(300):
            companion.strip_lines(80)
            companion.next_change()
    finally:
        stop.set()
        thread.join()
    assert companion.enabled


# --- driven by a real session ---------------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    env.write("Notes/kalman.txt", "kalman filter notes prediction update step")
    env.index()
    return env


def test_expressions_follow_a_real_sessions_events(env):
    clock = Clock()
    session = SessionCoordinator(env.db, embedder=env.embedder, background=False)
    companion = make(clock=clock)
    companion.attach(session.events)
    seen = []
    session.events.subscribe(lambda e: seen.append(companion.state.view(clock.now).expression))
    session.start()
    assert seen == [Expression.STARTUP, Expression.IDLE]

    def turn(text):
        seen.clear()
        request = session.route(text)
        assert request is not None
        return session.handle(request)

    turn("kalman")
    assert seen == [Expression.SEARCHING, Expression.SUCCESS, Expression.SUCCESS]
    turn("/frobnicate")
    assert seen == [Expression.PROCESSING, Expression.ERROR, Expression.ERROR]
    clock.now += 5
    assert companion.state.view(clock.now).expression is Expression.IDLE
    outcome = session.handle(Request(RequestKind.OUT_OF_SCOPE, Source.LLM, "write me a poem"))
    assert outcome == Message("out_of_scope", {"text": "write me a poem"})
    assert companion.state.view(clock.now).expression is Expression.OFF_TOPIC


def test_a_model_import_or_removal_is_a_file_operation(env):
    session = SessionCoordinator(env.db, embedder=env.embedder, background=False)
    approve = Request(RequestKind.APPROVE, Source.FAST_PATH, "yes")
    assert session._activity(approve) is Activity.WORKING  # nothing pending: not a file operation
    for action in ("import", "remove_model"):
        session._confirm = (action, None)
        assert session._activity(approve) is Activity.FILE_OPERATION
    assert session._activity(Request(RequestKind.COMMAND, Source.COMMAND, "/broader", command="broader")) \
        is Activity.SEARCHING


# --- the input line --------------------------------------------------------------------------------------------

def SizedOutput(rows, columns) -> Any:  # noqa: N802 - reads like the class it builds
    """prompt_toolkit's DummyOutput with a terminal size that can change (a resize)."""
    from prompt_toolkit.data_structures import Size
    from prompt_toolkit.output import DummyOutput

    class Output(DummyOutput):
        size = Size(rows=rows, columns=columns)

        def get_size(self):
            return self.size

    return Output()


@pytest.mark.parametrize("rows, columns, lines", [(40, 120, 2), (40, 40, 2), (40, 29, 1), (40, 13, 1), (40, 12, 0),
                                                  (40, 10, 0), (8, 80, 1)])
def test_the_toolbar_follows_the_terminal_size(rows, columns, lines):
    from prompt_toolkit.application import create_app_session

    companion = make()
    with create_app_session(output=SizedOutput(rows, columns)):
        fragments = list(companion.toolbar())
    text = "".join(piece for _, piece in fragments)
    assert len(text.splitlines()) == lines
    from rich.cells import cell_len

    assert all(cell_len(line) < columns for line in text.splitlines())


def test_a_resize_between_redraws_is_followed():
    from prompt_toolkit.application import create_app_session
    from prompt_toolkit.data_structures import Size

    companion = make()
    output_ = SizedOutput(40, 100)
    with create_app_session(output=output_):
        wide = "".join(p for _, p in companion.toolbar())
        output_.size = Size(rows=40, columns=20)
        narrow = "".join(p for _, p in companion.toolbar())
    assert len(wide.splitlines()) == 2 and len(narrow.splitlines()) == 1


def test_the_input_line_gets_the_toolbar_and_keys_wake_a_dozing_syami():
    from prompt_toolkit import PromptSession
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    clock = Clock()
    companion = make(clock=clock)
    companion.on_event(ActivityEvent(Activity.IDLE))
    clock.now += AUTO_SLEEP_SECONDS + 1
    assert companion.state.view(clock.now).dozing
    with create_pipe_input() as pipe:
        session = PromptSession(input=pipe, output=DummyOutput())
        pre_run = companion.prepare(session)
        assert session.bottom_toolbar == companion.toolbar and pre_run is not None
        pipe.send_text("hello\r")
        assert session.prompt("> ", pre_run=pre_run) == "hello"
    assert not companion.state.view(clock.now).dozing  # the typed keys woke it
    assert companion._loop is None  # the animator ended with the prompt
    companion.command("/mascot off")
    assert companion.prepare(session) is None and session.bottom_toolbar is None


def test_progress_shows_the_strip_while_a_turn_runs_and_leaves_nothing_behind():
    companion = make(terminal(width=80))
    companion.on_event(ActivityEvent(Activity.SEARCHING))
    with companion.working("Searching..."):
        pass
    text = output(companion.console)
    assert "Searching..." in text and "Syami" in text
    bar = Progress(console=companion.console, transient=True)
    with companion.working("Copying and checking", extra=bar):
        bar.add_task("Copying and checking", total=10, completed=5)
    off = make(terminal(width=80), MascotSettings("off"))
    with off.working("Working..."):
        pass
    assert "Syami" not in output(off.console)


# --- the REPL with Syami ------------------------------------------------------------------------------------

def test_the_repl_with_syami_answers_commands_searches_and_leaves(env, syami_home):
    from prompt_toolkit import PromptSession
    from prompt_toolkit.input import create_pipe_input
    from prompt_toolkit.output import DummyOutput

    from syami.interface.repl import _key_bindings, run_repl

    console = terminal(width=100)
    companion = make(console, keys=lambda: False)
    with create_pipe_input() as pipe:
        session = PromptSession(input=pipe, output=DummyOutput(), key_bindings=_key_bindings())
        for line in ("/sleep", "kalman", "/wake", "/mascot ascii", "/mascot", "/help"):
            pipe.send_text(line + "\r")
        pipe.send_text("\x03\x03")
        coordinator = SessionCoordinator(env.db, embedder=env.embedder, background=False)
        assert run_repl(console, coordinator, session=session, companion=companion) == 0
    text = output(console)
    assert "Syami locked in." in text and "Going to sleep" in text and "I'm up." in text
    assert "kalman.txt" in text  # searching works the same while Syami sleeps
    assert "drawn with ascii" in text and "/mascot" in text and "/sleep, /wake" in text
    assert json.loads(settings_path().read_text(encoding="utf-8"))["mascot"]["style"] == "ascii"
    assert len(coordinator.events._subscribers) == 0  # the mascot unsubscribed when the session ended


def test_a_failed_start_is_reported_and_the_mascot_unsubscribes():
    class Failing(SessionCoordinator):
        def start(self):
            raise RuntimeError("no database")

    from syami.interface.repl import run_repl

    coordinator = Failing(background=False)
    with pytest.raises(RuntimeError, match="no database"):
        run_repl(terminal(), coordinator, companion=make(keys=lambda: True))
    assert coordinator.events._subscribers == []


def test_the_default_companion_reads_the_saved_setting(monkeypatch):
    save_settings(MascotSettings("off", "auto"))
    assert not Companion(terminal()).enabled
    monkeypatch.setattr(companion_module, "load_sheet", lambda: None)
    save_settings(MascotSettings("compact", "blocks"))
    assert Companion(terminal()).artist.style == "ascii"
