"""The desktop's message bridge: only named calls, turns in order, reading during a turn, and a clean end."""
import json
import threading

import pytest

from syami.application.session.events import ActivityBus
from syami.interface.desktop.bridge import FAILED, Bridge
from syami.interface.desktop.service import DesktopError


class FakeSession:
    def __init__(self):
        self.coordinator = type("C", (), {"events": ActivityBus()})()
        self.ran: list[str] = []
        self.hold = threading.Event()
        self.started = threading.Event()

    def search(self, text):
        self.ran.append(text)
        if text == "slow":
            self.started.set()
            assert self.hold.wait(10)
        return text.upper()

    def approve(self, view_id, token):
        self.started.set()
        assert self.hold.wait(10)
        self.ran.append("approved")

    def status(self):
        return "ready"

    def themes(self):
        self.started.set()
        assert self.hold.wait(10)
        return "named"

    def update(self, do):
        return do

    def undo(self, task):
        raise DesktopError("Nothing to undo.")

    def history(self):
        raise RuntimeError(r"C:\private\name.txt")


@pytest.fixture
def linked():
    session, got, arrived = FakeSession(), {}, threading.Condition()

    def send(message):
        with arrived:
            got[message.get("id", "activity")] = message
            arrived.notify_all()

    bridge = Bridge(session, send)  # type: ignore[arg-type]

    def ask(number, method, **args):
        bridge.receive(json.dumps({"id": number, "method": method, "args": args}))

    def reply(number):
        with arrived:
            assert arrived.wait_for(lambda: number in got, 10)
            return got[number]

    yield session, bridge, ask, reply
    session.hold.set()
    bridge.close()


def test_only_named_methods_can_be_called(linked):
    session, bridge, ask, reply = linked
    for number, name in enumerate(("coordinator", "close", "_handle", "__init__", "nothing")):
        ask(number, name)
        assert reply(number)["error"] == FAILED
    bridge.receive("{not json")
    bridge.receive(json.dumps(["search"]))
    ask(99, "search", text="ok")
    assert reply(99)["result"] == "OK"


def test_turns_keep_their_order_and_reading_goes_on_meanwhile(linked):
    session, _, ask, reply = linked
    ask(1, "search", text="slow")
    ask(2, "search", text="next")
    assert session.started.wait(5)
    ask(3, "status")
    assert reply(3)["result"] == "ready" and session.ran == ["slow"]
    session.hold.set()
    assert reply(2)["result"] == "NEXT" and session.ran == ["slow", "next"]


def test_messages_for_the_user_pass_and_internal_errors_do_not(linked):
    _, _, ask, reply = linked
    ask(1, "undo", task=1)
    ask(2, "history")
    ask(3, "search", wrong="argument")
    assert reply(1)["error"] == "Nothing to undo."
    assert reply(2)["error"] == reply(3)["error"] == FAILED


def test_closing_finishes_a_running_change_and_starts_nothing_new(linked):
    session, bridge, ask, _ = linked
    ask(1, "approve", view_id="v1", token="t")
    ask(2, "search", text="never")
    assert session.started.wait(5)
    closing = threading.Thread(target=bridge.close, args=(0.1,))
    closing.start()
    closing.join(0.5)
    assert closing.is_alive()  # still waiting for the change
    session.hold.set()
    closing.join(5)
    assert session.ran == ["approved"]


def test_the_page_hears_what_the_users_own_turn_is_doing_and_nothing_of_the_background():
    from syami.application.session.events import Activity

    session, sent = FakeSession(), []
    bridge = Bridge(session, sent.append)  # type: ignore[arg-type]
    session.coordinator.events.publish(Activity.FILE_OPERATION)
    session.coordinator.events.publish(Activity.INDEXING, background=True)
    session.coordinator.events.publish(Activity.IDLE)
    bridge.close()
    assert sent == [{"activity": "file_operation"}, {"activity": "idle"}]


def test_an_update_does_not_wait_for_the_naming_of_themes(linked):
    """It did, for as long as the language model took, and the offer came back as if "Update now" had done nothing."""
    session, _bridge, ask, reply = linked
    ask(1, "themes")
    assert session.started.wait(10)
    ask(2, "update", do="install")
    assert reply(2)["result"] == "install"
    session.hold.set()
    assert reply(1)["result"] == "named"
