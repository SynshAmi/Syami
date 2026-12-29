"""File themes over a real index: found, opened as ordinary lists, hidden, and never holding a file left out since."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from syami.application.session.coordinator import SessionCoordinator
from syami.application.tasks.service import TaskService
from syami.interface.desktop import settings
from syami.interface.desktop.service import DesktopError, DesktopSession
from tests.search_env import SearchEnv
from tests.task_env import make_env

SUBJECTS = {"Drone": "quadcopter gyroscope waypoint altitude propeller hover autopilot telemetry rotor battery",
            "Rent": "landlord tenancy deposit monthly lease apartment utilities invoice eviction clause",
            "Biology": "chlorophyll photosynthesis membrane mitochondria enzyme osmosis nucleus protein ribosome cell",
            "Cooking": "simmer garlic saucepan oregano knead dough oven tomato basil parmesan"}


class NoModel:
    asked: list = []

    def usable(self) -> bool:
        return False

    def low_memory_machine(self) -> bool:
        return False

    def shutdown(self):
        pass


class Namer(NoModel):
    def usable(self) -> bool:
        return True

    def chat(self, messages, **options):
        self.asked.append(messages)
        return SimpleNamespace(content="A shared subject")


@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    for subject, words in SUBJECTS.items():
        for i in range(5):
            env.write(f"{subject}/{subject.lower()}_{i}.txt", f"{words} {words} part{i} SECRETBODY{i}")
    env.write("Misc/empty.txt", "x")
    env.index()
    return env


@pytest.fixture
def make(env, tmp_path):
    made = []

    def build(llm):
        c = SessionCoordinator(env.db, embedder=env.embedder, background=False, llm=llm,
                               tasks=TaskService(env.db, make_env(tmp_path)))
        made.append(c)
        desktop = DesktopSession(c)
        desktop.start()
        return desktop

    yield build
    for c in made:
        c.shutdown()


def test_themes_are_found_and_open_as_lists_that_say_they_are_guesses(make):
    desktop = make(NoModel())
    found = desktop.themes()["themes"]
    assert sorted(t["files"] for t in found) == [5, 5, 5, 5]
    view = desktop.theme(found[0]["key"])
    assert view["kind"] == "list" and view["theme"] and len(view["rows"]) == 5
    assert len({r["folder"] for r in view["rows"]}) == 1  # each subject was written to its own folder
    fixed = desktop.attach(view["id"], [r["id"] for r in view["rows"]], True)
    assert fixed["count"] == 5


def test_the_model_sees_file_names_only(make):
    model = Namer()
    model.asked = []
    desktop = make(model)
    assert desktop.themes()["themes"][0]["name"] != "A shared subject" and not model.asked  # shown without waiting
    found = desktop.themes(named=True)["themes"]
    assert found[0]["name"] == "A shared subject"
    sent = str(model.asked)
    assert "_0.txt" in sent and "SECRETBODY" not in sent and "gyroscope" not in sent and "\\" not in sent.replace("\\n", "")


def test_a_file_left_out_leaves_its_theme_at_once(make, env):
    desktop = make(NoModel())
    desktop.themes()
    desktop.exclude(str(env.root / "Rent"))
    after = desktop.themes()["themes"]
    assert len(after) == 3 and not any("rent" in s for t in after for s in t["samples"])


def test_hidden_themes_stay_hidden_and_can_come_back(make):
    desktop = make(NoModel())
    first = desktop.themes()["themes"][0]
    desktop.hide_theme(first["key"])
    again = make(NoModel()).themes()
    assert first["key"] not in [t["key"] for t in again["themes"]] and [t["key"] for t in again["hidden"]] == [first["key"]]
    desktop.restore_theme(first["key"])
    assert len(desktop.themes()["themes"]) == 4
    settings.save({"themes": False})
    assert desktop.themes() == {"themes": [], "hidden": [], "why": "", "more": False}  # turned off: nothing to explain


def test_too_few_themes_show_none(make, env):
    desktop = make(NoModel())
    for subject in ("Rent", "Biology"):
        desktop.exclude(str(env.root / subject))
    found = desktop.themes()
    assert not found["themes"] and "found no groups that stand out clearly" in found["why"]
    with pytest.raises(DesktopError):
        desktop.theme("nothing")


def test_a_workspace_with_too_few_readable_files_says_so(tmp_path, syami_home):
    few = SearchEnv(tmp_path / "few", syami_home / "syami.db")
    for i in range(4):
        few.write(f"note_{i}.txt", f"{SUBJECTS[list(SUBJECTS)[i]]} part{i}")
    few.index()
    c = SessionCoordinator(few.db, embedder=few.embedder, background=False, tasks=TaskService(few.db, make_env(tmp_path)))
    desktop = DesktopSession(c)
    desktop.start()
    try:
        found = desktop.themes()
        assert not found["themes"] and "at least 9 files" in found["why"] and "has 4" in found["why"]
    finally:
        c.shutdown()


def test_kept_themes_are_there_at_once_and_new_files_join_them(make, env, monkeypatch):
    model = Namer()
    model.asked = []
    desktop = make(model)
    while desktop.themes(named=True)["more"]:
        pass
    first, here = desktop.themes(), desktop.overview()["active"]["id"]
    assert len(model.asked) == 4 and not first["more"]
    env.write("Elsewhere/mydrone.txt", f"{SUBJECTS['Drone']} {SUBJECTS['Drone']} partnew")
    env.write("Elsewhere/opera.txt", "aria soprano libretto orchestra overture conductor baritone chorus stage curtain " * 2)
    (env.root / "Rent" / "rent_0.txt").unlink()
    env.index()

    def never(*_):
        raise AssertionError("grouped anew")
    monkeypatch.setattr("syami.application.themes.find_themes", never)
    again = make(model)  # the next start
    assert again.themes_kept(here)["themes"] and len(again.themes_kept(here)["themes"]) == 4
    now = {t["key"]: t["files"] for t in again.themes()["themes"]}
    assert set(now) == {t["key"] for t in first["themes"]}  # still the same themes
    assert sorted(now.values()) == [4, 5, 5, 6] and len(model.asked) == 4  # and none is named again
    drone = next(k for k, n in now.items() if n == 6)
    assert any(r["name"] == "mydrone.txt" for r in again.theme(drone)["rows"])


def test_many_changes_group_the_files_anew_and_keep_the_names(make, env):
    model = Namer()
    model.asked = []
    desktop = make(model)
    while desktop.themes(named=True)["more"]:
        pass
    before = desktop.themes()["themes"]
    for i in range(12):
        env.write(f"Opera/opera_{i}.txt", f"{'aria soprano libretto orchestra overture conductor baritone chorus ' * 2} part{i}")
        env.write(f"Space/moon_{i}.txt", f"{'crater lunar astronaut regolith telescope orbit eclipse gravity ' * 2} part{i}")
    env.index()
    shown = desktop.themes()
    assert shown["more"] and len(shown["themes"]) == 4  # the kept ones meanwhile
    after = desktop.themes(named=True)["themes"]
    assert {t["key"] for t in before} < {t["key"] for t in after} and sum(t["files"] == 12 for t in after) == 2
    while desktop.themes(named=True)["more"]:
        pass
    assert len(model.asked) == 6  # only the new ones are named


def test_a_damaged_file_of_themes_only_means_finding_them_again(make, syami_home):
    make(NoModel()).themes()
    (syami_home / "desktop-themes-found.json").write_text('{"workspaces": {"1": {"state": 3}}}', encoding="utf-8")
    assert len(make(NoModel()).themes()["themes"]) == 4
