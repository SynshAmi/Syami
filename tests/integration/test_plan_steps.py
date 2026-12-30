"""A plan of several actions on the same files (/plan): one operation per file, one approval, one undo."""
from __future__ import annotations

from pathlib import Path
import tempfile

import pytest

from syami.application.tasks.planning import _key, build_preview, files_changed
from syami.application.tasks.service import TaskService
from syami.domain.tasks import ItemRef, OperationKind, OpState, Selection, Step, TaskSpec, TaskState, TaskType, steps_fit, steps_type
from tests.task_env import make_env, snapshot, write


@pytest.fixture
def world(tmp_path):
    root = tmp_path / "Work"
    for name in ("Projects/Server.java", "Projects/Main.java", "Projects/Old/Main.java", "Downloads/Threads.java", "Study/notes.md"):
        write(root / name, name)
    return root


def spec(*paths, steps):
    chosen = tuple(Step(*s) for s in steps)
    return TaskSpec(steps_type(tuple(s.action for s in chosen)), Selection(tuple(ItemRef(str(p)) for p in paths), "handle"), steps=chosen)


def ends(preview):
    return [(op.kind.value, Path(op.source).name, "/".join(Path(op.destination).parts[-2:])) for op in preview.plan.operations if op.source]


def service(tmp_path, **env):
    db = tmp_path / "home" / "syami.db"
    db.parent.mkdir(exist_ok=True)
    return TaskService(db, make_env(Path(tempfile.mkdtemp(dir=tmp_path)), **env))  # a bin of its own


def run_and_undo(tmp_path, root, wanted, **env):
    """The files after the plan; and undo brings back exactly what was there."""
    before, tasks = snapshot(root), service(tmp_path, **env)
    done = tasks.execute(tasks.preview(wanted))
    assert done.state is TaskState.DONE, [r.detail for r in done.results]
    after = sorted(k.replace("\\", "/") for k, v in snapshot(root).items() if v != "D")
    back = tasks.execute(tasks.preview(TaskSpec(TaskType.UNDO, undo_task=done.task_id)))
    assert back.state is TaskState.DONE, [r.detail for r in back.results]
    assert snapshot(root) == before
    return after


JAVA = ("Projects/Server.java", "Projects/Main.java", "Projects/Old/Main.java", "Downloads/Threads.java")


def test_what_goes_together():
    for good in (["move"], ["rename", "move"], ["move", "rename", "sort"], ["move", "copy", "rename"], ["rename", "copy"], ["copy", "rename", "sort"]):
        assert steps_fit(tuple(good)), good
    for bad in ([], ["move", "move"], ["copy", "move"], ["sort", "move"], ["delete"], ["move", "delete"]):
        assert not steps_fit(tuple(bad)), bad


def test_rename_then_move_is_one_step_for_each_file(tmp_path, world):
    preview = build_preview(spec(*(world / p for p in JAVA), steps=[("rename", "Homework"), ("move", str(world / "Study"))]), make_env(tmp_path))
    assert preview.approvable and preview.plan.description == "Rename and move 4 files"
    assert ends(preview) == [("move", Path(p).name, f"Study/Homework ({i}).java") for i, p in enumerate(JAVA, 1)]
    assert files_changed(preview.plan.operations) == 4


@pytest.mark.parametrize("steps,expected", [
    ([("move", "New"), ("rename", "Homework")], ["Homework (1).java", "Homework (2).java", "Homework (3).java", "Homework (4).java"]),
    ([("move", "New")], ["Main (2).java", "Main.java", "Server.java", "Threads.java"])])
def test_into_a_new_folder_and_back(tmp_path, world, steps, expected):
    steps = [(a, str(world / t) if a in ("move", "copy") else t) for a, t in steps]
    after = run_and_undo(tmp_path, world, spec(*(world / p for p in JAVA), steps=steps))
    assert [a.removeprefix("New/") for a in after if a.startswith("New/")] == expected and "Projects/Main.java" not in after


def test_a_copy_gets_what_comes_after_it_and_the_original_what_came_before(tmp_path, world):
    home = str(world / "Backup")
    after = run_and_undo(tmp_path, world, spec(world / JAVA[0], world / JAVA[3], steps=[("copy", home), ("rename", "Homework"), ("sort", "", "type")]))
    assert {"Backup/Code/Homework (1).java", "Backup/Code/Homework (2).java", "Projects/Server.java", "Downloads/Threads.java"} <= set(after)
    after = run_and_undo(tmp_path, world, spec(world / JAVA[0], world / JAVA[3], steps=[("rename", "Homework"), ("copy", home)]))
    assert {"Backup/Homework (1).java", "Backup/Homework (2).java", "Projects/Homework (1).java", "Downloads/Homework (2).java"} <= set(after)
    after = run_and_undo(tmp_path, world, spec(world / JAVA[0], steps=[("move", str(world / "Study")), ("copy", home), ("rename", "Copy")]))
    assert {"Study/Server.java", "Backup/Copy.java"} <= set(after) and "Projects/Server.java" not in after


def test_the_file_and_its_copy_in_one_folder_never_share_a_name(tmp_path, world):
    study = str(world / "Study")
    after = run_and_undo(tmp_path, world, spec(*(world / p for p in JAVA), steps=[("move", study), ("copy", study)]))
    assert len([a for a in after if a.startswith("Study/") and a.endswith(".java")]) == 8


def test_to_another_drive(tmp_path, world):
    after = run_and_undo(tmp_path, world, spec(world / JAVA[0], world / JAVA[1], steps=[("rename", "Far"), ("move", str(world / "Study")), ("copy", str(world / "Backup"))]), cross=True)
    assert {"Study/Far (1).java", "Study/Far (2).java", "Backup/Far (1).java", "Backup/Far (2).java"} <= set(after)


def test_the_same_plan_again_changes_nothing(tmp_path, world):
    for n in (1, 2, 4):
        write(world / f"Study/Homework ({n}).java", str(n))
    names = [world / f"Study/Homework ({n}).java" for n in (4, 2, 1)]  # in another order, and with a gap
    preview = build_preview(spec(*names, steps=[("rename", "homework"[0].upper() + "omework")]), make_env(tmp_path))
    assert ends(preview) == [("move", "Homework (4).java", "Study/Homework (3).java")]
    write(world / "Study/Homework (3).java", "someone else's")
    preview = build_preview(spec(*names, steps=[("rename", "Homework")]), make_env(tmp_path))
    assert not preview.approvable and [i.code for i in preview.blocking] == ["nothing_changes"]


def test_numbers_that_are_taken_are_passed_over(tmp_path, world):
    write(world / "Study/Homework (1).java", "mine")
    preview = build_preview(spec(*(world / p for p in JAVA[:2]), steps=[("move", str(world / "Study")), ("rename", "Homework")]), make_env(tmp_path))
    assert [e[2] for e in ends(preview)] == ["Study/Homework (2).java", "Study/Homework (3).java"]


def test_one_file_keeps_its_ending_and_only_the_capitals_can_change(tmp_path, world):
    one = world / JAVA[1]
    for typed, name in (("Homework", "Homework.java"), ("Homework.JAVA", "Homework.java"), ("notes.txt", "notes.txt.java"), ("MAIN", "MAIN.java"), ("v1.2", "v1.2.java")):
        preview = build_preview(spec(one, steps=[("rename", typed)]), make_env(tmp_path))
        assert preview.approvable and Path(preview.plan.operations[-1].destination).name == name
    assert run_and_undo(tmp_path, world, spec(one, steps=[("rename", "MAIN")])).count("Projects/MAIN.java") == 1


@pytest.mark.parametrize("name", ["", "  ", "a/b", "what?", "CON", "x" * 260, "a\\b", "..", "tab\there"])
def test_a_name_windows_does_not_take_stops_the_plan(tmp_path, world, name):
    preview = build_preview(spec(world / JAVA[0], steps=[("rename", name)]), make_env(tmp_path))
    assert not preview.approvable and preview.blocking[0].code == "bad_name"


def test_a_file_that_is_gone_or_already_there_does_not_stop_the_others(tmp_path, world):
    preview = build_preview(spec(world / JAVA[0], world / "Projects/gone.java", world / "Study/notes.md", world / JAVA[0], steps=[("move", str(world / "Study"))]), make_env(tmp_path))
    assert preview.approvable and [e[1] for e in ends(preview)] == ["Server.java"]
    assert [i.code for i in preview.warnings] == ["missing"] and preview.warnings[0].item.endswith("gone.java")
    assert preview.plan.description.startswith("Move 1 file to ")


def test_a_new_folder_with_the_name_of_a_file(tmp_path, world):
    write(world / "haha", "a file")
    preview = build_preview(spec(world / JAVA[0], steps=[("move", str(world / "haha"))]), make_env(tmp_path))
    assert not preview.approvable and [i.code for i in preview.blocking] == ["not_a_folder"]


def test_no_empty_folder_is_left_when_nothing_goes_into_it(tmp_path, world):
    preview = build_preview(spec(world / "Projects/gone.java", steps=[("move", str(world / "New"))]), make_env(tmp_path))
    assert not preview.plan.operations and not preview.approvable


def test_sorting(tmp_path, world):
    write(world / "Study/2024 plan.txt", "x")
    write(world / "Study/_x.txt", "x")
    files = [world / "Study/2024 plan.txt", world / "Study/_x.txt", world / "Study/notes.md"]
    preview = build_preview(spec(*files, steps=[("sort", "", "name")]), make_env(tmp_path))
    assert [e[2] for e in ends(preview)] == ["0-9/2024 plan.txt", "Other/_x.txt", "N/notes.md"]
    after = run_and_undo(tmp_path, world, spec(*files, steps=[("sort", "", "type")]))
    assert "Study/Documents/notes.md" in after
    write(world / "Documents/a.md", "x")
    preview = build_preview(spec(world / "Documents/a.md", steps=[("sort", "", "type")]), make_env(tmp_path))
    assert [i.code for i in preview.blocking] == ["nothing_changes"]  # it lies in a folder of that name


def test_a_saved_web_page_keeps_its_folder(tmp_path, world):
    write(world / "Study/Trip.html", "<img src='Trip_files/a.png'>")
    write(world / "Study/Trip_files/a.png", "png")
    picked = [world / "Study/Trip.html", world / "Study/Trip_files/a.png", world / JAVA[0]]
    after = run_and_undo(tmp_path, world, spec(*picked, steps=[("rename", "Homework"), ("move", str(world / "Pages"))]))
    assert {"Pages/Homework (1).html", "Pages/Trip_files/a.png", "Pages/Homework (2).java"} <= set(after)
    write(world / "Pages/Trip_files/b.png", "another")
    preview = build_preview(spec(*picked, steps=[("move", str(world / "Pages"))]), make_env(tmp_path))
    assert [e[1] for e in ends(preview)] == ["Server.java"] and "collision" in [i.code for i in preview.warnings]


def test_what_changes_after_the_preview_runs_nothing(tmp_path, world):
    tasks = service(tmp_path)
    pending = tasks.preview(spec(*(world / p for p in JAVA[:2]), steps=[("rename", "Homework"), ("move", str(world / "Study"))]))
    write(world / "Study/Homework (1).java", "appeared")
    before = snapshot(world)
    stale = tasks.execute(pending)
    assert type(stale).__name__ == "StalePreview" and snapshot(world) == before
    assert [e[2] for e in ends(stale.fresh.preview)] == ["Study/Homework (2).java", "Study/Homework (3).java"]


def test_history_knows_the_kind_that_every_version_knows(tmp_path, world):
    tasks = service(tmp_path)
    done = tasks.execute(tasks.preview(spec(world / JAVA[0], steps=[("rename", "Homework"), ("move", str(world / "Study"))])))
    assert done.task_type is TaskType.MOVE and tasks.history(5)[0].description == "Rename and move 1 file"
    assert all(r.state is OpState.DONE and r.kind is OperationKind.MOVE for r in done.results)


def test_many_files_are_planned_quickly(tmp_path):
    import time

    for i in range(1500):
        write(tmp_path / f"Work/{i % 7}/note {i}.txt", "x")
    files = sorted((tmp_path / "Work").rglob("*.txt"))
    began = time.perf_counter()
    preview = build_preview(spec(*files, steps=[("rename", "Note"), ("move", str(tmp_path / "Work/All")), ("copy", str(tmp_path / "Work/Copies"))]), make_env(tmp_path))
    assert preview.approvable and len(preview.plan.operations) == 3002 and len({_key(o.destination) for o in preview.plan.operations}) == 3002
    assert time.perf_counter() - began < 30
