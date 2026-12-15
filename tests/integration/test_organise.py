# pyrefly: ignore-errors
"""M6 organising workflows (D-079): sort into folders, batch rename, exact duplicates and guided cleanup.
Golden tests for the pure rules; planning invariants (no overwrite, no swaps, extensions kept, invalid names
refused); and end-to-end through the session: preview → yes → report → undo. Temporary roots only."""
from __future__ import annotations

from datetime import datetime
import io
import os
from pathlib import Path
import time

import pytest

from syami.application.session.coordinator import (
    CleanupOutcome,
    DuplicatesOutcome,
    Message,
    SearchOutcome,
    SessionCoordinator,
    TaskPreviewOutcome,
    TaskReportOutcome,
)
from syami.application.tasks.duplicates import Candidate, find_duplicates
from syami.application.tasks.planning import build_preview, explicit_selection
from syami.application.tasks.service import TaskService
from syami.application.tasks.syntax import ParsedTask, TaskParseError, parse_task
from syami.domain.organise import RenameRule, new_name, sort_folder
from syami.domain.tasks import OperationKind, TaskSpec, TaskState, TaskType
from syami.interface.console import make_console
from syami.interface.render import render
from tests.search_env import SearchEnv
from tests.task_env import make_env

MB = 1024 * 1024
JAN_2023 = datetime(2023, 1, 15, 12).timestamp()


# --- the pure rules (golden) ----------------------------------------------------------------------------------

def test_sort_folder_names():
    assert sort_folder("type", "a.PDF", 1, JAN_2023) == "Documents"
    assert sort_folder("type", "b.jpeg", 1, JAN_2023) == "Images"
    assert sort_folder("type", "c.xyz", 1, JAN_2023) == "Other"
    assert sort_folder("extension", "d.tar.gz", 1, JAN_2023) == "GZ"
    assert sort_folder("extension", "Makefile", 1, JAN_2023) == "No extension"
    assert sort_folder("year", "e.txt", 1, JAN_2023) == "2023"
    assert sort_folder("month", "e.txt", 1, JAN_2023) == "2023-01"
    assert [sort_folder("size", "f", s, 0) for s in (10, 5 * MB, 200 * MB)] == \
        ["Small (under 1 MB)", "Medium (1-100 MB)", "Large (over 100 MB)"]


def test_rename_rules_keep_the_extension():
    assert new_name(RenameRule("prefix", "2024-"), "trip.jpg", 1, 3, 0) == "2024-trip.jpg"
    assert new_name(RenameRule("suffix", "_final"), "report.docx", 1, 1, 0) == "report_final.docx"
    assert new_name(RenameRule("replace", "IMG", "Photo"), "IMG_001.IMG.png", 1, 1, 0) == "Photo_001.Photo.png"
    assert new_name(RenameRule("number", "Goa"), "DSC9.jpg", 3, 12, 0) == "Goa 03.jpg"
    assert new_name(RenameRule("number", "Goa"), "x.jpg", 7, 120, 0) == "Goa 007.jpg"
    assert new_name(RenameRule("date"), "notes.txt", 1, 1, JAN_2023) == "2023-01-15 notes.txt"
    assert new_name(RenameRule("suffix", " v2"), "Folder.d", 1, 1, 0, is_dir=True) == "Folder.d v2"


def test_parser_forms():
    sort = parse_task('sort "D:\\Stuff" by month into "D:\\Sorted"')
    assert isinstance(sort, ParsedTask) and sort.task_type is TaskType.SORT
    assert sort.sort_by == "month" and sort.paths == ("D:\\Stuff",) and sort.destination == "D:\\Sorted"
    assert parse_task("organise R2 by date").sort_by == "year"  # type: ignore[union-attr]
    assert isinstance(parse_task("sort my downloads"), TaskParseError)  # by what? asked, never guessed
    assert parse_task("replace IMG with Photo in R1").rename_rule == RenameRule("replace", "IMG", "Photo")  # type: ignore[union-attr]
    assert parse_task('add prefix "2024 " to 1-3').rename_rule == RenameRule("prefix", "2024 ")  # type: ignore[union-attr]
    assert parse_task("number of pages in my thesis") is None  # not a rename: a search
    gather = parse_task("gather all of R2 into D:\\PDFs")
    assert isinstance(gather, ParsedTask) and gather.task_type is TaskType.MOVE


# --- planning invariants ----------------------------------------------------------------------------------------

@pytest.fixture
def tenv(tmp_path):
    return make_env(tmp_path)


def _files(root: Path, names: list[str]) -> list[Path]:
    root.mkdir(parents=True, exist_ok=True)
    out = []
    for name in names:
        path = root / name
        path.write_bytes(name.encode())
        out.append(path)
    return out


def test_sort_plans_folders_then_moves_and_skips_what_is_already_sorted(tmp_path, tenv):
    root = tmp_path / "Downloads"
    _files(root, ["a.pdf", "b.jpg", "c.png", "desktop.ini"])
    (root / "Images").mkdir()  # an existing folder is used as it is
    (root / "sub").mkdir()  # subfolders are not touched
    preview = build_preview(TaskSpec(TaskType.SORT, explicit_selection([str(root)]), sort_by="type"), tenv)
    assert preview.approvable
    kinds = [(op.kind, os.path.relpath(op.destination, root)) for op in preview.plan.operations]
    assert kinds == [(OperationKind.CREATE_FOLDER, "Documents"), (OperationKind.MOVE, os.path.join("Documents", "a.pdf")),
                     (OperationKind.MOVE, os.path.join("Images", "b.jpg")), (OperationKind.MOVE, os.path.join("Images", "c.png"))]
    assert preview.plan.description == "Sort 3 files by type (1 new folder)"


def test_sort_never_overwrites(tmp_path, tenv):
    root = tmp_path / "D"
    _files(root, ["a.pdf"])
    (root / "Documents").mkdir()
    (root / "Documents" / "a.pdf").write_text("other")
    preview = build_preview(TaskSpec(TaskType.SORT, explicit_selection([str(root)]), sort_by="type"), tenv)
    assert not preview.approvable and preview.blocking[0].code == "collision"


def test_batch_rename_blocks_collisions_swaps_and_bad_names(tmp_path, tenv):
    a, b = _files(tmp_path / "x", ["a.txt", "b.txt"])
    spec = lambda rule, paths: TaskSpec(TaskType.BATCH_RENAME, explicit_selection([str(p) for p in paths]),  # noqa: E731
                                        rename_rule=rule)
    ok = build_preview(spec(RenameRule("prefix", "old-"), [a, b]), tenv)
    assert ok.approvable and [os.path.basename(op.destination) for op in ok.plan.operations] == ["old-a.txt", "old-b.txt"]
    swap = build_preview(spec(RenameRule("replace", "a", "b"), [a]), tenv)  # b.txt exists: never replaced
    assert not swap.approvable and swap.blocking[0].code == "collision"
    same = build_preview(spec(RenameRule("number", "n"), [a, a]), tenv)
    assert any(i.code == "duplicate_item" for i in same.blocking)
    bad = build_preview(spec(RenameRule("suffix", "?"), [a]), tenv)
    assert not bad.approvable and bad.blocking[0].code == "bad_name"
    numbered = build_preview(spec(RenameRule("number", "b"), [b, a]), tenv)  # b → "b 01.txt", a → "b 02.txt"
    assert numbered.approvable


# --- duplicates (finder) -----------------------------------------------------------------------------------------

def test_duplicates_by_content_with_hard_links_and_oldest_kept(tmp_path):
    root = tmp_path / "d"
    root.mkdir()
    paths = {}
    for name, content, mtime in (("old.txt", b"same", 100), ("new.txt", b"same", 200), ("diff.txt", b"diff", 50),
                                 ("third.txt", b"same", 300), ("alone.txt", b"unique!", 1)):
        path = root / name
        path.write_bytes(content)
        paths[name] = Candidate(len(paths) + 1, str(path), len(content), mtime)
    os.link(root / "old.txt", root / "link.txt")
    link = Candidate(99, str(root / "link.txt"), 4, 150)
    report = find_duplicates([*paths.values(), link])
    assert len(report.groups) == 1
    group = report.groups[0]
    assert group.kept.path.endswith("old.txt") and {os.path.basename(c.path) for c in group.copies} == {"new.txt", "third.txt"}
    assert report.hard_links == 1 and group.reclaimable == 8


# --- end to end through the session -----------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, syami_home):
    env = SearchEnv(tmp_path / "files", syami_home / "syami.db")
    env.write("Mixed/report.pdf", b"%PDF-1.4 not really")
    env.write("Mixed/photo.jpg", b"\xff\xd8 jpeg")
    env.write("Mixed/notes.txt", "some notes")
    for i in range(3):
        env.write(f"Trip/IMG_{i}.txt", f"trip photo caption {i}")
    env.write("Dups/a.txt", "duplicate content here")
    env.write("Dups/b.txt", "duplicate content here")
    env.write("Dups/c.txt", "different content")
    env.index()
    return env


@pytest.fixture
def session(env, tmp_path):
    tasks = TaskService(env.db, make_env(tmp_path))
    s = SessionCoordinator(env.db, embedder=env.embedder, background=False, tasks=tasks)
    s.start()
    yield s
    s.shutdown()


def turn(session, text):
    request = session.route(text)
    assert request is not None
    outcome = session.handle(request)
    render(make_console(file=io.StringIO(), width=90), outcome)
    return outcome


def test_sort_a_folder_by_type_then_undo(session, env):
    mixed = env.root / "Mixed"
    preview = turn(session, f'sort "{mixed}" by type')
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    report = turn(session, "yes")
    assert isinstance(report, TaskReportOutcome) and report.report.state is TaskState.DONE
    assert sorted(p.name for p in mixed.iterdir()) == ["Documents", "Images"]
    assert (mixed / "Documents" / "report.pdf").exists() and (mixed / "Documents" / "notes.txt").exists()
    turn(session, "undo")
    undone = turn(session, "yes")
    assert undone.report.state is TaskState.DONE  # the undo task itself; the sort is now undone
    assert sorted(p.name for p in mixed.iterdir()) == ["notes.txt", "photo.jpg", "report.pdf"]


def test_batch_rename_from_a_complete_list_then_undo(session, env):
    listed = turn(session, "/list txt files in the Trip folder")
    assert isinstance(listed, SearchOutcome) and listed.result_set.kind == "complete" and len(listed.result_set.items) == 3
    preview = turn(session, f"number {listed.result_set.handle} as Goa")
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable, preview
    assert turn(session, "yes").report.state is TaskState.DONE
    assert sorted(p.name for p in (env.root / "Trip").iterdir()) == ["Goa 01.txt", "Goa 02.txt", "Goa 03.txt"]
    turn(session, "undo")
    turn(session, "yes")
    assert sorted(p.name for p in (env.root / "Trip").iterdir()) == ["IMG_0.txt", "IMG_1.txt", "IMG_2.txt"]


def test_find_duplicates_then_set_the_copies_aside(session, env, tmp_path):
    os.utime(env.root / "Dups" / "a.txt", (JAN_2023, JAN_2023))  # a.txt is the oldest: kept
    found = turn(session, f'find duplicates in "{env.root / "Dups"}"')
    assert isinstance(found, DuplicatesOutcome) and len(found.report.groups) == 1
    assert found.report.groups[0].kept.path.endswith("a.txt") and found.result_set is not None
    aside = tmp_path / "Aside"
    preview = turn(session, f'move all of {found.result_set.handle} to "{aside}"')
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    assert turn(session, "yes").report.state is TaskState.DONE
    assert [p.name for p in aside.iterdir()] == ["b.txt"] and (env.root / "Dups" / "a.txt").exists()


def test_cleanup_lists_old_files_and_duplicates_and_changes_nothing(session, env):
    old = env.root / "Mixed" / "notes.txt"
    os.utime(old, (JAN_2023 - 3 * 365 * 86400,) * 2)
    before = sorted(str(p) for p in env.root.rglob("*"))
    outcome = turn(session, "clean up")
    assert isinstance(outcome, CleanupOutcome)
    by_title = {s.title: s for s in outcome.sections}
    assert by_title["files not modified for 2 years"].count == 1
    assert by_title["extra copies of duplicate files"].count == 1
    assert by_title["files of 100 MB or more"].result_set is None
    assert sorted(str(p) for p in env.root.rglob("*")) == before  # finding changes nothing


def test_scope_outside_the_workspace_is_explained(session, tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    message = turn(session, f'/duplicates "{outside}"')
    assert isinstance(message, Message) and "not in the workspace" in message.data["message"]


# --- follow-up questions for an incomplete task (assistant plan M1, 2026-12-07) ---------------------------------

def test_organise_without_a_key_asks_how_then_previews_and_changes_nothing_until_yes(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    mixed = env.root / "Mixed"
    before = sorted(p.name for p in mixed.iterdir())
    asked = turn(session, f'organise "{mixed}"')
    assert isinstance(asked, TaskQuestionOutcome)
    assert [value for value, _, _ in asked.question.slot.options] == ["type", "year", "month", "extension", "size"]
    preview = turn(session, "by type")
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    assert preview.read_as is not None and preview.read_as.endswith("by type")
    assert sorted(p.name for p in mixed.iterdir()) == before  # nothing happens before yes
    assert turn(session, "yes").report.state is TaskState.DONE
    assert sorted(p.name for p in mixed.iterdir()) == ["Documents", "Images"]
    turn(session, "undo")
    turn(session, "yes")
    assert sorted(p.name for p in mixed.iterdir()) == before


def test_a_numbered_answer_works_and_a_wrong_answer_asks_again(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    turn(session, f'sort "{env.root / "Mixed"}"')
    again = turn(session, "7")
    assert isinstance(again, TaskQuestionOutcome) and "Pick one" in again.question.problem
    preview = turn(session, "2")  # by year
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as.endswith("by year")


def test_a_question_is_dropped_by_cancel_no_or_any_other_request(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    mixed = f'"{env.root / "Mixed"}"'
    assert isinstance(turn(session, f"organise {mixed}"), TaskQuestionOutcome)
    assert turn(session, "cancel").code == "cancelled"
    assert not isinstance(turn(session, "type"), TaskPreviewOutcome)  # no question pending: not an answer
    assert isinstance(turn(session, f"organise {mixed}"), TaskQuestionOutcome)
    assert turn(session, "no").code == "cancelled"
    assert isinstance(turn(session, f"organise {mixed}"), TaskQuestionOutcome)
    assert isinstance(turn(session, "trip photo caption"), SearchOutcome)  # not an option: a new request
    assert not isinstance(turn(session, "by type"), TaskPreviewOutcome)  # the question was dropped
    assert isinstance(turn(session, f"organise {mixed}"), TaskQuestionOutcome)
    still = turn(session, "yes")  # a yes is never an answer, and never approves anything here
    assert isinstance(still, TaskQuestionOutcome) and "Answer the question first" in still.question.problem


def test_rename_without_a_rule_asks_for_the_convention_then_its_text(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    listed = turn(session, "/list txt files in the Trip folder")
    handle = listed.result_set.handle
    asked = turn(session, f"rename {handle} using a consistent naming convention")
    assert isinstance(asked, TaskQuestionOutcome) and asked.question.slot.name == "rule"
    text = turn(session, "number them")
    assert isinstance(text, TaskQuestionOutcome) and text.question.slot.name == "text"
    preview = turn(session, "Goa trip")
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    assert preview.read_as == f'number {handle} as "Goa trip"'
    assert turn(session, "yes").report.state is TaskState.DONE
    assert sorted(p.name for p in (env.root / "Trip").iterdir()) == ["Goa trip 01.txt", "Goa trip 02.txt",
                                                                    "Goa trip 03.txt"]


def test_rename_date_needs_no_more_text_and_replace_asks_twice(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    handle = turn(session, "/list txt files in the Trip folder").result_set.handle
    turn(session, f"rename {handle} consistently")
    assert isinstance(turn(session, "add date"), TaskPreviewOutcome)
    turn(session, "no")
    turn(session, f"rename {handle} consistently")
    assert turn(session, "5").question.slot.name == "old"
    assert turn(session, "IMG").question.slot.name == "new"
    preview = turn(session, "Photo")
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as == f"replace IMG with Photo in {handle}"
    assert isinstance(turn(session, "no"), Message)
    assert sorted(p.name for p in (env.root / "Trip").iterdir()) == ["IMG_0.txt", "IMG_1.txt", "IMG_2.txt"]


def test_rename_of_one_item_asks_for_the_new_name(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    turn(session, "/list txt files in the Trip folder")
    asked = turn(session, "rename 1")
    assert isinstance(asked, TaskQuestionOutcome) and asked.question.slot.name == "name"
    preview = turn(session, "first-photo.txt")
    assert isinstance(preview, TaskPreviewOutcome) and preview.read_as.endswith("to first-photo.txt")


def test_move_without_a_destination_asks_where_and_never_guesses(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    handle = turn(session, "/list txt files in the Trip folder").result_set.handle
    asked = turn(session, f"move all of {handle} into a separate folder")
    assert isinstance(asked, TaskQuestionOutcome) and asked.question.slot.name == "dest"
    again = turn(session, "Somewhere Vague")
    assert isinstance(again, TaskQuestionOutcome) and "no folder called" in again.question.problem  # D-129 wording
    target = env.root / "Sorted" / "Trip"
    preview = turn(session, str(target))
    assert isinstance(preview, TaskPreviewOutcome) and preview.preview.approvable
    assert not target.exists()  # previewed only
    turn(session, "no")


def test_a_wrong_by_answer_keeps_the_question(session, env):
    from syami.application.session.coordinator import TaskQuestionOutcome

    turn(session, f'organise "{env.root / "Mixed"}"')
    again = turn(session, "by colour")
    assert isinstance(again, TaskQuestionOutcome) and "Pick one" in again.question.problem
    assert isinstance(turn(session, "by type"), TaskPreviewOutcome)


def test_items_that_cannot_be_acted_on_are_reported_before_any_question(session, env):
    search = turn(session, "trip photo caption")  # a ranked search: "all" of it is never acted on
    assert isinstance(search, SearchOutcome) and search.result_set.kind != "complete"
    for text in (f"rename {search.result_set.handle} consistently", f"move all of {search.result_set.handle}",
                 "rename R9 consistently"):
        outcome = turn(session, text)
        assert isinstance(outcome, Message) and outcome.code == "reference_problem", text
        from syami.domain.request import RequestKind

        request = session.route("by type")
        assert request is not None and request.kind is not RequestKind.ANSWER  # no question was left pending
