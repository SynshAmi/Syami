"""A plan is answered once: afterwards no tab offers it any more, and a running change says how far it is (2026-12-29)."""
import pytest

from syami.domain.tasks import OpState
from tests.integration.test_desktop_service import coordinator, desktop, env, sources  # noqa: F401  fixtures


def plan(desktop, text):  # noqa: F811
    reply = desktop.ask(text)
    assert reply["open"]["kind"] == "preview" and reply["open"]["approvable"], reply["text"]
    return reply["open"]


def test_a_second_plan_for_the_same_files_ends_when_the_first_is_done(desktop, env):  # noqa: F811
    first, second = plan(desktop, f'move all markdown files to "{env.root / "Kept"}"'), plan(desktop, "delete all markdown files")
    other = plan(desktop, f'copy raft.txt to "{env.root / "Elsewhere"}"')
    done = desktop.approve(first["id"], first["token"])
    assert done["open"]["id"] == first["id"] and done["open"]["kind"] == "report"
    ended = next(v for v in done["updated"] if v["id"] == second["id"])
    assert not ended["approvable"] and "Nothing was done from here" in ended["ended"]
    assert desktop.show(other["id"])["approvable"]  # about other files: it still waits


def test_a_change_that_did_nothing_to_them_ends_no_other_plan(desktop, env):  # noqa: F811
    move = plan(desktop, f'move all markdown files to "{env.root / "Moved"}"')
    copy = plan(desktop, f'copy all markdown files to "{env.root / "Copied"}"')
    done = desktop.approve(copy["id"], copy["token"])
    assert move["id"] not in {v["id"] for v in done["updated"]}  # the originals are where they were
    done = desktop.approve(move["id"], move["token"])
    assert done["open"]["ok"]


def test_the_list_the_files_were_ticked_in_asks_no_more(desktop, env):  # noqa: F811
    asked = desktop.ask(f'move all kalman related files to "{env.root / "Kept"}"')["open"]
    assert asked["then"]
    chosen = [r["id"] for r in asked["rows"] if r["id"] in asked["then"]["ticked"]]
    preview = desktop.ask(asked["then"]["text"], selected=chosen, active=asked["id"], lists=[asked["id"]])["open"]
    assert desktop.show(asked["id"])["then"]  # nothing is done yet
    done = desktop.approve(preview["id"], preview["token"])
    now = next(v for v in done["updated"] if v["id"] == asked["id"])
    assert "then" not in now and now["used"]["view"] == preview["id"] and now["used"]["text"].startswith("Move ")


def waiting(desktop):  # noqa: F811
    return [v.id for v in desktop._views.values() if v.kind == "preview" and v.pending is not None]


def test_ticks_changed_update_the_one_plan_made_from_the_list(desktop, env):  # noqa: F811
    asked = desktop.ask(f'move all kalman related files to "{env.root / "Kept"}"')["open"]
    ids = [r["id"] for r in asked["rows"]]

    def press(chosen):
        return desktop.ask(asked["then"]["text"], selected=chosen, active=asked["id"], lists=[asked["id"]])
    first, second = press(ids[:1]), press(ids[1:2])
    assert first["open"]["id"] == second["open"]["id"] and first["open"]["token"] != second["open"]["token"]
    assert "replaces the one" in second["text"] and "already waits" in press(ids[1:2])["text"]
    assert waiting(desktop) == [first["open"]["id"]] and second["open"]["source"] == [asked["id"]]


def test_the_same_change_asked_twice_is_one_plan(desktop, env):  # noqa: F811
    folder = plan(desktop, "make a new folder called Moved")
    move = plan(desktop, f'move all markdown files to "{env.root / "Moved"}"')  # makes the folder too
    again = plan(desktop, "make a new folder called Moved")
    assert folder["id"] == move["id"] == again["id"] and again["task"] == "move" and waiting(desktop) == [move["id"]]
    done = desktop.approve(move["id"], again["token"])["open"]
    assert desktop.undo(done["task"])["open"]["id"] == desktop.undo(done["task"])["open"]["id"] and len(waiting(desktop)) == 1
    for name in ("One", "Two"):
        plan(desktop, f'copy all text files to "{env.root / name}"')  # two copies are two choices
    assert len(waiting(desktop)) == 3


@pytest.mark.parametrize("earlier", [("text files",), ("text files", "delete these"), ("zzqx vvkj",)])
def test_everything_is_the_workspace_whatever_was_asked_before(desktop, env, earlier):  # noqa: F811
    """Once the new folder was agreed to, "everything" was taken for an earlier list and Syami asked which files."""
    for text in earlier:
        said = desktop.ask(text)
    open_ = [said["open"]["id"]] if earlier == ("zzqx vvkj",) else []  # a search that found nothing, still open
    asked = desktop.ask("move everything except md files to Kept Here", lists=open_, active=open_[0] if open_ else None)
    planned = desktop.ask(asked["choices"][0], lists=open_)
    assert "open" in planned and planned["open"]["kind"] == "preview", planned["text"]
    assert sources(planned) and not any(name.endswith(".md") for name in sources(planned))


def test_files_that_were_not_understood_are_asked_for_without_result_numbers(desktop, env):  # noqa: F811
    said = desktop.ask("empty the Notes folder")["text"] + desktop.ask("delete files i don't need")["text"]
    assert "R2" not in said and "result numbers" not in said


def test_a_running_change_says_how_far_it_is(desktop, env):  # noqa: F811
    seen, tasks = [], desktop.coordinator.tasks
    tasks.env.checkpoint = lambda label, op: seen.append(desktop.changing()) if label == "after_started" else None
    view = plan(desktop, f'move all markdown files to "{env.root / "Kept"}"')
    assert desktop.changing() is None
    done = desktop.approve(view["id"], view["token"])
    total = len(done["open"]["operations"])
    assert seen == [[n, total] for n in range(total)] and total > 1
    assert desktop.changing() is None and all(r.state is OpState.DONE for r in tasks.report(done["open"]["task"]).results)


@pytest.mark.parametrize("text, ticks", [
    ("move kotlin related files to Fresh", True), ("move all kotlin files to Fresh", True), ("copy files about kotlin to Archive", True),
    ("delete kotlin related files", True), ("move my kotlin notes to Fresh", True), ("move all presentations to Fresh", False)])
def test_files_are_looked_for_before_the_folder_is_asked_about(desktop, env, text, ticks):  # noqa: F811
    """"java" on 2026-12-29: first "make a new folder?", then "no files match". Any subject and any type behave the same."""
    for i in range(3):
        env.write(f"Study/kotlin notes {i}.txt", f"kotlin lists generators decorators part {i} " * 20)
    env.index()
    said = desktop.ask(text)
    assert not said.get("choices"), said["text"]
    if ticks:
        assert said["open"]["then"] and len(said["open"]["rows"]) >= 3 and not waiting(desktop)
        assert ("There are no kotlin files here" in said["text"]) == ("all kotlin files" in text)
    else:
        assert "open" not in said and "nothing to move" in said["text"]


def test_a_plan_that_cant_be_done_takes_no_second_tab(desktop, env):  # noqa: F811
    folder = next(env.root.rglob("raft.txt")).parent
    text = f'move raft.txt to "{folder}"'  # it is there already
    first = desktop.ask(text)["open"]
    again = desktop.ask(text)["open"]
    assert not first["approvable"] and again["id"] == first["id"]
    assert str(folder) not in first["title"] and "1 file" in first["title"]
    good = desktop.ask(f'move raft.txt to "{env.root / "Kept"}"')["open"]
    assert good["approvable"] and good["id"] == first["id"]  # what works takes its place
