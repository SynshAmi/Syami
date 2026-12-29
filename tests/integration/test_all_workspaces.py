"""Settings for every workspace, not only the open one; several folders at once; tabs that wait for their workspace (1.0.1, items 3 to 7,
16, 23 and 25 of the 1.0.0 feedback)."""
import pytest

from syami.interface.desktop import present
from syami.interface.desktop.service import DesktopError, DesktopSession, theme_title
from tests.integration.test_desktop_service import coordinator, desktop, env, names  # noqa: F401  fixtures


@pytest.fixture
def two(desktop, env, tmp_path):  # noqa: F811
    """A second workspace, "Second", beside the open one."""
    first = desktop.overview()["active"]["id"]
    for name in ("Alpha", "Beta", "Gamma"):
        (tmp_path / name).mkdir()
        (tmp_path / name / f"{name}.txt").write_text(f"what is in {name}", encoding="utf-8")
    made = desktop.create_workspace("Second", [str(tmp_path / "Alpha")])
    second = made["active"]["id"]
    env.index()
    desktop.use_workspace(first)
    return first, second


def test_a_workspace_that_is_not_open_is_changed_and_the_open_one_stays(desktop, two, tmp_path):  # noqa: F811
    first, second = two
    done = desktop.add_folders([str(tmp_path / "Beta"), str(tmp_path / "Gamma"), str(tmp_path / "nowhere")], second)
    assert done["done"] == 2 and len(done["not_done"]) == 1 and "nowhere" in done["not_done"][0]
    assert done["active"]["id"] == first
    assert [f["name"] for f in desktop.workspace(second)["folders"]] == ["Alpha", "Beta", "Gamma"]
    renamed = desktop.rename_workspace("Papers", second)
    assert {w["name"] for w in renamed["workspaces"]} >= {"Papers"} and renamed["active"]["id"] == first
    desktop.remove_folders([str(tmp_path / "Alpha"), str(tmp_path / "Beta")], second)
    assert [f["name"] for f in desktop.workspace(second)["folders"]] == ["Gamma"]
    assert len(desktop.workspace(first)["folders"]) == 1, "the open workspace was never touched"


def test_leaving_out_belongs_to_the_workspace_it_was_said_for(desktop, two, tmp_path):  # noqa: F811
    first, second = two
    desktop.exclude(patterns=[str(tmp_path / "Alpha" / "Alpha.txt"), "*.tmp"], workspace_id=second)
    assert len(desktop.workspace(second)["rules"]) == 2 and not desktop.workspace(first)["rules"]


def test_removing_another_workspace_keeps_the_open_one_and_its_conversation(desktop, two):  # noqa: F811
    first, second = two
    view = desktop.search("kalman")
    asked = desktop.remove_workspace(second)
    assert asked["name"] == "Second"
    after = desktop.remove_workspace_now(asked["token"])
    assert [w["id"] for w in after["workspaces"]] == [first] and after["active"]["id"] == first and "closed" not in after
    assert desktop.show(view["id"])["handle"], "the open workspace's results still count in its conversation"


def test_the_yes_is_about_that_workspace_only(desktop, two):  # noqa: F811
    first, second = two
    old = desktop.remove_workspace(second)
    new = desktop.remove_workspace(first)
    with pytest.raises(DesktopError):
        desktop.remove_workspace_now(old["token"])
    assert new["name"] != old["name"] and len(desktop.overview()["workspaces"]) == 2


def test_the_lists_of_a_workspace_wait_for_it(desktop, two):  # noqa: F811
    first, second = two
    view = desktop.search("kalman")
    plan = desktop.ask('move "tool.py" to Archive')["open"]
    desktop.use_workspace(second)
    with pytest.raises(DesktopError, match="belongs to another workspace"):
        desktop.approve(plan["id"], plan["token"])  # a yes counts only where the plan can be seen
    desktop.use_workspace(first)
    waiting, again = desktop.show(plan["id"]), desktop.show(view["id"])
    assert waiting["approvable"] and not waiting.get("ended"), "a plan waits in its own workspace"
    assert names(again) == names(view), "and so does a list"
    whole = desktop.attach(view["id"], [r["id"] for r in again["rows"]][:2])
    assert "open" in desktop.ask("move these to Archive", attached=[whole["id"]])


def test_several_folders_are_picked_at_once(coordinator, tmp_path):  # noqa: F811
    for name in ("One", "Two"):
        (tmp_path / name).mkdir()
    d = DesktopSession(coordinator, pick_folder=lambda _: [str(tmp_path / "One"), str(tmp_path / "Two"), str(tmp_path / "gone")],
                       pick_left_out=lambda kind, _: [str(tmp_path / "files" / "Notes"), str(tmp_path / "files" / "Tools")])
    got = d.pick_folders()
    assert [f["name"] for f in got["folders"]] == ["One", "Two"] and len(got["not_done"]) == 1
    assert len(d.pick_left_out("folder", [str(tmp_path / "files")])) == 2
    d = DesktopSession(coordinator, pick_folder=lambda _: [])
    assert d.pick_folders() is None and d.pick_folder() is None


def test_windows_own_window_for_several_folders_can_be_prepared():
    from syami.interface.folder_window import choose_folders

    assert choose_folders("Choose", "C:\\", show=False) == []


@pytest.mark.parametrize("words, samples, title", [("budget, rent", ["a.pdf"], "budget, rent"), ("", ["Stackfall Visual Samples parent.html"], "Files like Stackfall Visual Samples parent"),
                                                   ("", [], "Theme")])
def test_a_theme_has_one_name_and_never_a_single_files(words, samples, title):
    assert theme_title(words, samples) == title


class _Now:
    def __init__(self, state, enabled=True, reason=None, low=False):
        self.state, self.enabled, self.reason, self.idle_minutes, self.low_memory_machine = type("V", (), {"value": state}), enabled, reason, 10, low


def test_the_language_model_says_if_it_could_run_now():
    assert "isn’t enough free memory" in present.language_words(_Now("idle"), (2.9, 1.7)) and "2.9 GB" in present.language_words(_Now("idle"), (2.9, 1.7))
    assert present.language_words(_Now("idle"), (2.9, 6.0)).startswith("On. It loads")
    assert present.language_words(_Now("off", enabled=False), None).startswith("Off.")
    assert present.language_words(_Now("not_installed"), None).startswith("Not installed")


def test_the_switch_turns_it_off_and_on(desktop, monkeypatch):  # noqa: F811
    said = []
    llm = desktop.coordinator.llm
    monkeypatch.setattr(llm, "set_enabled", lambda on: said.append(on) or True)
    monkeypatch.setattr(llm, "low_memory_machine", lambda: False)
    assert set(desktop.language("off")) == {"installed", "on", "words"}
    desktop.language("on")
    assert said == [False, True]


def test_files_attached_after_the_workspace_changed_elsewhere_are_kept(desktop, two):  # noqa: F811
    """A workspace opened outside the window (a terminal, a typed command) before anything was asked here."""
    _, second = two
    desktop.use_workspace(second)
    desktop.coordinator.open_workspace(two[0])
    view = desktop.search("kalman")
    made = desktop.attach(view["id"], [view["rows"][0]["id"]])
    assert desktop.ask("move this to Archive", attached=[made["id"]], active=view["id"])["open"]["kind"] == "preview"
