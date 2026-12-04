"""What Syami shows is decided by genuine activity events and the user's keys only (D-089), with a fixed
priority, and the picture changes on its own only when a timer says so (no busy redraws)."""
import pytest

from syami.application.session.events import Activity, ActivityEvent
from syami.interface.mascot.state import AUTO_SLEEP_SECONDS, FLASH_SECONDS, Expression, MascotState


def event(activity, background=False):
    return ActivityEvent(activity, background)


@pytest.fixture
def state():
    s = MascotState(0.0)
    s.on_event(event(Activity.STARTING), 0.0)
    return s


def show(state, now):
    return state.view(now).expression


def test_start_up_then_idle(state):
    assert show(state, 0.1) is Expression.STARTUP
    state.on_event(event(Activity.IDLE), 0.2)
    assert show(state, 0.3) is Expression.IDLE


@pytest.mark.parametrize("activity, expression", [
    (Activity.SEARCHING, Expression.SEARCHING),
    (Activity.WORKING, Expression.PROCESSING),
    (Activity.FILE_OPERATION, Expression.FILE_OPERATION),
])
def test_a_running_turn_shows_what_it_genuinely_does(state, activity, expression):
    state.on_event(event(activity), 1.0)
    assert show(state, 1.5) is expression
    assert show(state, 500.0) is expression  # a long turn never dozes off


@pytest.mark.parametrize("activity, expression", [
    (Activity.SUCCESS, Expression.SUCCESS),
    (Activity.ERROR, Expression.ERROR),
    (Activity.OFF_TOPIC, Expression.OFF_TOPIC),
])
def test_an_outcome_shows_briefly_then_idle(state, activity, expression):
    state.on_event(event(Activity.SEARCHING), 1.0)
    state.on_event(event(activity), 2.0)
    state.on_event(event(Activity.IDLE), 2.0)  # the coordinator publishes idle right after the outcome
    assert show(state, 2.1) is expression
    assert state.next_change(2.1) == pytest.approx(FLASH_SECONDS - 0.1)
    assert show(state, 2.0 + FLASH_SECONDS) is Expression.IDLE


def test_a_new_turn_replaces_an_outcome_at_once(state):
    state.on_event(event(Activity.ERROR), 1.0)
    state.on_event(event(Activity.SEARCHING), 1.2)
    assert show(state, 1.3) is Expression.SEARCHING


def test_background_indexing_reads_while_idle_but_never_hides_the_users_turn(state):
    state.on_event(event(Activity.IDLE), 0.1)
    state.on_event(event(Activity.INDEXING, background=True), 1.0)
    assert show(state, 1.1) is Expression.READING
    assert state.view(1.1).background
    state.on_event(event(Activity.SEARCHING), 2.0)
    assert show(state, 2.1) is Expression.SEARCHING
    state.on_event(event(Activity.SUCCESS), 3.0)
    state.on_event(event(Activity.IDLE), 3.0)
    assert show(state, 3.0 + FLASH_SECONDS + 0.1) is Expression.READING
    state.on_event(event(Activity.IDLE, background=True), 9.0)
    assert show(state, 9.1) is Expression.IDLE


def test_background_events_do_not_count_as_the_user_being_here(state):
    state.on_event(event(Activity.IDLE), 0.0)
    state.on_event(event(Activity.INDEXING, background=True), AUTO_SLEEP_SECONDS - 1)
    view = state.view(AUTO_SLEEP_SECONDS + 1)
    assert view.expression is Expression.SLEEPING and view.dozing and view.background


def test_it_dozes_after_two_quiet_minutes_and_any_key_or_turn_wakes_it(state):
    state.on_event(event(Activity.IDLE), 0.0)
    assert state.next_change(10.0) == pytest.approx(AUTO_SLEEP_SECONDS - 10.0)
    assert show(state, AUTO_SLEEP_SECONDS - 0.1) is Expression.IDLE
    assert state.view(AUTO_SLEEP_SECONDS).dozing
    assert state.next_change(AUTO_SLEEP_SECONDS + 5) is None  # asleep: nothing changes on its own
    state.key(200.0)
    assert show(state, 200.1) is Expression.IDLE
    assert state.view(400.0).dozing
    state.on_event(event(Activity.SEARCHING), 401.0)
    assert show(state, 401.0) is Expression.SEARCHING


def test_sleep_on_request_beats_everything_until_wake(state):
    state.sleep()
    for activity in (Activity.SEARCHING, Activity.ERROR, Activity.IDLE):
        state.on_event(event(activity), 1.0)
        assert show(state, 1.0) is Expression.SLEEPING
    state.key(2.0)
    assert show(state, 2.0) is Expression.SLEEPING and not state.view(2.0).dozing
    assert state.next_change(2.0, frame_seconds=0.5) == pytest.approx(0.5)
    assert state.next_change(2.0) is None
    state.wake(3.0)
    assert show(state, 3.0) is Expression.IDLE


def test_the_view_remembers_when_an_expression_began(state):
    state.on_event(event(Activity.IDLE), 1.0)
    first = state.view(1.0)
    assert state.view(5.0).since == first.since == 1.0
    state.on_event(event(Activity.SEARCHING), 6.0)
    assert state.view(6.5).since == 6.5


def test_every_activity_is_handled(state):
    for activity in Activity:
        for background in (False, True):
            state.on_event(event(activity, background), 1.0)
            assert isinstance(show(state, 1.0), Expression)
