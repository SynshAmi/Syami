"""settings.json when several Syami windows change it: nothing one of them saves is lost."""
import json
import threading
import time

import pytest

from syami.application import preferences
from syami.infrastructure.runtime import settings_file
from syami.infrastructure.runtime.owner_lock import FileLock


def test_a_change_waits_for_another_windows_change(tmp_path):
    path = tmp_path / "settings.json"
    preferences.remember("humour", "off", path=path)
    other = FileLock(tmp_path / settings_file.LOCK_FILENAME)  # its own handle: like another process
    assert other.acquire()
    late = threading.Thread(target=preferences.remember, args=("reply_length", "short"), kwargs={"path": path})
    late.start()
    time.sleep(0.2)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "reply_length" not in data["preferences"]["values"]
    data["preferences"]["values"]["humour"]["value"] = "playful"  # what the other window saves meanwhile
    data["mascot"] = {"mode": "off"}
    path.write_text(json.dumps(data), encoding="utf-8")
    other.release()
    late.join(10)
    saved = preferences.load(path).values
    assert saved["humour"].value == "playful" and saved["reply_length"].value == "short"
    assert json.loads(path.read_text(encoding="utf-8"))["mascot"] == {"mode": "off"}


def test_a_lock_that_never_frees_is_said_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_file, "WAIT_SECONDS", 0.05)
    path = tmp_path / "settings.json"
    other = FileLock(tmp_path / settings_file.LOCK_FILENAME)
    assert other.acquire()
    try:
        with pytest.raises(preferences.PreferenceError, match="another Syami window"):
            preferences.remember("humour", "off", path=path)
        assert "another Syami window" in (settings_file.update_section(path, "llm", {}) or "")
        assert not path.exists()
    finally:
        other.release()
    assert settings_file.update_section(path, "llm", {}) is None


def test_threads_changing_different_sections_keep_every_one(tmp_path):
    path = tmp_path / "settings.json"
    problems = []

    def write(name):
        for n in range(20):
            problems.append(settings_file.update_section(path, name, n))
            settings_file.read(path)

    threads = [threading.Thread(target=write, args=(f"s{i}",)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert set(problems) == {None}
    assert settings_file.read(path) == {f"s{i}": 19 for i in range(4)}
