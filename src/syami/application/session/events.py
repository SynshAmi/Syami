"""Activity events: what the session is genuinely doing, published for presentation (D-089).

The interface (and later the mascot) subscribes; nothing in the application reacts to these events,
so a subscriber can never change a decision. Publishing never raises: a failing subscriber is
logged and skipped.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
import logging
import threading
import time

logger = logging.getLogger(__name__)


class Activity(str, Enum):
    STARTING = "starting"
    IDLE = "idle"
    SEARCHING = "searching"
    INTERPRETING = "interpreting"  # the language model is reading a free-form request
    WORKING = "working"  # a command that changes Syami's own state (folders, exclusions)
    FILE_OPERATION = "file_operation"  # copying or deleting files (today: models in Syami's store)
    INDEXING = "indexing"  # the background lane is scanning or processing
    SUCCESS = "success"
    ERROR = "error"
    OFF_TOPIC = "off_topic"  # the turn ended with an out-of-scope request (outside what Syami does)
    STOPPING = "stopping"


@dataclass(frozen=True)
class ActivityEvent:
    activity: Activity
    background: bool = False  # True for the background lane, False for the user's own turn
    at: float = 0.0


Subscriber = Callable[[ActivityEvent], None]


class ActivityBus:
    def __init__(self) -> None:
        self._subscribers: list[Subscriber] = []
        self._lock = threading.Lock()

    def subscribe(self, subscriber: Subscriber) -> Callable[[], None]:
        """Add a subscriber; returns a function that removes it."""
        with self._lock:
            self._subscribers.append(subscriber)

        def unsubscribe() -> None:
            with self._lock:
                if subscriber in self._subscribers:
                    self._subscribers.remove(subscriber)
        return unsubscribe

    def publish(self, activity: Activity, background: bool = False) -> None:
        event = ActivityEvent(activity, background, time.time())
        with self._lock:
            subscribers = list(self._subscribers)
        for subscriber in subscribers:
            try:
                subscriber(event)
            except Exception as error:  # presentation must never break the session
                logger.warning("An activity subscriber failed (%s); ignored.", type(error).__name__)
