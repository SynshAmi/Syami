"""Syami's settings.json: one file, one section per owner ("llm", "mascot", "preferences").

Every writer updates only its own section through `update_section`: the other sections are kept, the file is
replaced atomically, and a file that exists but cannot be read (damaged JSON, not a JSON object, unreadable) is
never overwritten, so a write can never silently lose the other settings (D-111).

Several Syami windows share the file. Whoever changes it holds `settings.lock` from reading to writing (`changing`),
so two changes at the same moment are both kept.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
import os
from pathlib import Path
import threading
import time
from typing import Any

from syami.infrastructure.runtime.owner_lock import FileLock

LOCK_FILENAME = "settings.lock"
WAIT_SECONDS = 5.0  # a change takes milliseconds; longer means something is wrong
_THREADS = threading.RLock()
_HELD: dict[str, FileLock] = {}  # this process's locks now held (guarded by _THREADS)


class SettingsBusy(OSError):
    """Another Syami window kept the settings file for too long. Nothing was written."""

    def __init__(self) -> None:
        super().__init__(0, "another Syami window is changing it")


@contextmanager
def changing(path: Path) -> Iterator[None]:
    """Around reading, changing and writing the settings: no other window or thread changes them meanwhile. May be
    nested. Raises SettingsBusy after WAIT_SECONDS."""
    key = os.path.normcase(os.path.abspath(path))
    with _THREADS:
        if key in _HELD:
            yield
            return
        lock, deadline = FileLock(Path(path).with_name(LOCK_FILENAME)), time.monotonic() + WAIT_SECONDS
        while not lock.acquire():
            if time.monotonic() >= deadline:
                raise SettingsBusy
            time.sleep(0.01)
        _HELD[key] = lock
        try:
            yield
        finally:
            del _HELD[key]
            lock.release()


def _patiently(action: Any) -> Any:
    """Windows refuses to open or replace a file for the instant another process replaces or reads it."""
    for _ in range(50):
        try:
            return action()
        except PermissionError:
            time.sleep(0.01)
    return action()


def read(path: Path) -> dict | None:
    """The settings: {} when there is no file; None when it exists but cannot be read as a JSON object."""
    if not path.exists():
        return {}
    try:
        data = json.loads(_patiently(lambda: path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def update_section(path: Path, key: str, value: Any) -> str | None:
    """Write one section, keeping all others. None on success, else why nothing was written."""
    try:
        with changing(path):
            data = read(path)
            if data is None:
                return "the settings file exists but can't be read, so it was left as it is"
            data[key] = value
            temporary = path.with_name(path.name + ".tmp")
            temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            _patiently(lambda: os.replace(temporary, path))
    except OSError as error:
        return f"the settings file couldn't be written ({error.strerror or error})"
    return None
