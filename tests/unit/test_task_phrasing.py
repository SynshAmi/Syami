"""One operation, many ways to say it: equivalent instructions give the same task, names end where they should, and
what is unclear is asked. The parser alone, on a small real folder; nothing here is changed on disk."""
from __future__ import annotations

import os
import time

import pytest

from syami.application.session.router import route
from syami.application.tasks.clarify import TaskQuestion, accepts, answer, clarify, folder_with, unsettled
from syami.application.tasks.syntax import ParsedTask, Places, ScopedTask, TaskParseError, describes_several, parse_scoped, parse_task, two_steps
from syami.domain.request import RequestKind
from syami.domain.tasks import TaskType

pytestmark = pytest.mark.unit


@pytest.fixture
def places(tmp_path):
    for folder in ("Projects", "Archive", "Inbox"):
        (tmp_path / folder).mkdir()
    for name in ("Inbox/old plan.txt", "Inbox/notes.txt", "Projects/notes.txt", "Archive/Fees and Hostel.pdf"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    return Places((str(tmp_path),))


def read(text, places):
    scoped = parse_scoped(text, places)
    return scoped if scoped is not None else parse_task(text, places)


def inside(places, *parts):
    return os.path.join(places.roots[0], *parts)


@pytest.mark.parametrize("text, name", [
    ("Create a folder called Unit 2 Notes and move these files into it.", "Unit 2 Notes"),
    ("make a new folder named Lab Reports, then put them in there", "Lab Reports"),
    ("create a Tax Papers folder and move these there", "Tax Papers"),
    ("could you make a folder titled Trip to Goa and move them into that folder please", "Trip to Goa"),
    ("create a folder called Copy and Move Notes and put these inside it", "Copy and Move Notes"),
    ("new folder Unit 3, move these there", "Unit 3"),
    ("move these to a new folder Unit 2", "Unit 2"),
    ("move these into a new Unit 2 folder please", "Unit 2"),
    ("I want these in a folder called Notes to Self", "Notes to Self"),
    ("put all of them together in a folder named Read and Keep", "Read and Keep"),
    ("shift these to a folder called Please Sign, please", "Please Sign"),
    ('move these to a new folder called "Sales or Returns"', "Sales or Returns"),
])
def test_a_named_new_folder_takes_exactly_its_name(text, name, places):
    task = read(text, places)
    assert isinstance(task, ParsedTask), task
    assert (task.task_type, task.destination) == (TaskType.MOVE, inside(places, name))
    assert task.reference is not None and task.reference.all_items
    assert route(text).kind is RequestKind.TASK


def test_a_new_folder_goes_in_the_folder_named_with_it(places):
    task = read("create a folder called Drafts in Projects and copy these into it", places)
    assert (task.task_type, task.destination) == (TaskType.COPY, inside(places, "Projects", "Drafts"))
    task = read("make a directory in Projects called Drafts and put these into it", places)
    assert (task.task_type, task.destination) == (TaskType.MOVE, inside(places, "Projects", "Drafts"))
    # "in" is part of the name when no such folder is there
    assert read("move these to a new folder called Made in India", places).destination == inside(places, "Made in India")


@pytest.mark.parametrize("text", [
    "Find all Java files and move them into the Archive folder.",
    "search for java files, then put them in Archive",
    "get every java file and move those to Archive",
    "take the java files and move them to Archive",
    "move java files to Archive",
    "relocate all java files to Archive",
])
def test_every_file_of_a_kind_is_one_complete_set(text, places):
    task = read(text, places)
    assert isinstance(task, ScopedTask), task
    assert (task.task_type, task.destination, task.folder) == (TaskType.MOVE, inside(places, "Archive"), None)
    assert "java" in task.criteria.lower() and "archive" not in task.criteria.lower()
    assert route(text).kind is RequestKind.TASK


@pytest.mark.parametrize("text", [
    "Organise the java files into a folder named Java Work",
    "Group all java files in a new folder called Java Work",
    "Put all Java-related files together in a new folder called Java Work",
    "make a folder called Java Work and move all java files into it",
])
def test_files_of_a_kind_into_one_new_folder(text, places):
    task = read(text, places)
    assert isinstance(task, ScopedTask) and task.destination == inside(places, "Java Work"), task


def test_files_found_by_topic_are_searched_and_never_picked_for_the_user(places):
    request = route("Find the PDFs related to my research and move them into the Archive folder.")
    assert request.kind is RequestKind.SEARCH and not request.free_form
    assert (request.search_text, request.task) == ("the PDFs related to my research", "move 1-3 into the Archive folder")


@pytest.mark.parametrize("text", ["delete these and move them to Archive", "move and copy these to Archive",
                                  "copy these to Archive and then delete them", "rename 1 to plan and move it to Archive",
                                  "delete or move these",
                                  "create a folder called Reports and copy 1 and move 2 into it"])
def test_two_operations_at_once_are_never_half_done(text, places):
    for found in (parse_task(text, places), parse_scoped(text, places)):
        assert isinstance(found, TaskParseError) and found.settled, found  # settled: the language model is not asked
    assert clarify(text, places) is None


@pytest.mark.parametrize("text", ["move all files out of Inbox and delete it", 'rename 1 to "cut and copy it"',
                                  "move these to a new folder called Sort and Copy", "delete these files"])
def test_one_operation_is_not_mistaken_for_two(text):
    assert two_steps(text) is None


def test_two_places_are_asked_about(places):
    text = "move these to Archive or Projects"
    error = parse_task(text, places)
    assert isinstance(error, TaskParseError) and error.settled
    question = unsettled(text, error, places.roots)
    assert isinstance(question, TaskQuestion) and [label for _, label, _ in question.slot.options] == ["Archive", "Projects"]
    assert parse_task(answer(question, "projects"), places).destination == inside(places, "Projects")


@pytest.mark.parametrize("text", ["create a folder and move these into it", "put these in a folder", "move these to a new folder"])
def test_a_new_folder_without_a_name_is_asked_for_it(text, places):
    from syami.application.tasks.syntax import task_body

    question = clarify(text, places) or unsettled(task_body(text), parse_task(text, places), places.roots)
    assert isinstance(question, TaskQuestion)
    if question.slot.name == "name":
        assert parse_task(answer(question, "Goa Trip"), places).destination == inside(places, "Goa Trip")


def test_an_answer_may_say_into(places):
    question = clarify("move these", places)
    assert parse_task(answer(question, "into a folder called AP"), places).destination == inside(places, "AP")


def test_a_quoted_name_is_looked_for_in_the_workspace_only(places, tmp_path, monkeypatch):
    elsewhere = tmp_path.parent / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "mine.txt").write_text("x", encoding="utf-8")
    monkeypatch.chdir(elsewhere)
    assert parse_task('delete "old plan.txt"', places).paths == (inside(places, "Inbox", "old plan.txt"),)
    assert parse_task('rename "Inbox/notes.txt" to first', places).paths == (inside(places, "Inbox", "notes.txt"),)
    assert isinstance(parse_task('delete "mine.txt"', places), TaskParseError)
    assert isinstance(parse_task('delete "..\\elsewhere\\mine.txt"', places), TaskParseError)
    both = parse_task('delete "notes.txt"', places)
    assert isinstance(both, TaskParseError) and len(both.candidates) == 2


@pytest.mark.parametrize("text, made", [
    ("create a new folder in this workspace called Thesis", ["Thesis"]),
    ("create an empty folder named Thesis please", ["Thesis"]),
    ("add a folder called Thesis", ["Thesis"]),
    ("I need a folder called Thesis Work", ["Thesis Work"]),
    ("inside Projects create a folder called Thesis", ["Projects/Thesis"]),
    ("create folder Projects\\Thesis", ["Projects/Thesis"]),
    ("create two folders called Thesis and Papers", ["Thesis", "Papers"]),
    ("create a folder called Research and Development", ["Research and Development"]),
])
def test_creating_folders(text, made, places):
    task = parse_task(text, places)
    assert isinstance(task, ParsedTask) and task.task_type is TaskType.CREATE_FOLDER, task
    assert list(task.new_paths) == [inside(places, *name.split("/")) for name in made]


@pytest.mark.parametrize("text", ["get rid of these", "throw these away", "bin these"])
def test_other_words_for_delete(text, places):
    assert parse_task(text, places).task_type is TaskType.RECYCLE
    assert route(text).kind is RequestKind.TASK


@pytest.mark.parametrize("text, rule", [
    ("replace Demo with Example in the names", ("replace", "Demo", "Example")),
    ("remove Demo from the file names", ("replace", "Demo", "")),
    ("put old_ at the start of their names", ("prefix", "old_", "")),
])
def test_edits_to_the_names_are_never_deletions(text, rule, places):
    task = parse_task(text, places)
    assert task.task_type is TaskType.BATCH_RENAME and task.rename_rule.kind == rule[0], task
    assert (task.rename_rule.text, getattr(task.rename_rule, "replacement", rule[2]) or "") == rule[1:]


@pytest.mark.parametrize("text", [
    "transfer certificate pdf", "new folder icon design", "move out checklist for the flat", 
    "copy and paste shortcuts", "store manager contract", "throw away culture essay", "find and replace guide",
    "search and rescue report", "put call ratio notes", "move and copy semantics", "delete and restore policy",
    "java files about threads", "binary tree notes", "new folder structure", "transfer my credits to university form",
    "remove background from photo.png", "bin it collection schedule", "bin all numpy histogram", "shift schedule for october", "get the notes on raft",
])
def test_searches_stay_searches(text):
    assert route(text).kind is RequestKind.SEARCH, route(text)


def test_a_file_named_in_a_delete_is_a_task():
    assert route("delete old plan.txt").task == "delete"


def test_pointing_words_for_what_is_shown(places):
    for text in ("copy the results to Archive", "move the selection into Archive", "copy everything here to Archive"):
        task = parse_task(text, places)
        assert isinstance(task, ParsedTask) and task.reference.all_items, text


def test_only_and_just_do_not_hide_a_pick(places):
    for text in ("copy only the first one to Archive", "copy just the first one to Archive"):
        assert parse_task(text, places).reference.first == 1


def test_asking_to_see_files_in_a_folder_is_no_move(places):
    assert route("I want all text files in Archive").kind is RequestKind.SEARCH
    assert parse_task("I want these in Archive", places).destination == inside(places, "Archive")


def test_one_or_another_number_is_asked_about(places):
    for text in ("move 1 or 2 to Archive", "delete 1 or 2"):
        error = parse_task(text, places)
        assert isinstance(error, TaskParseError) and error.settled, text


def test_a_file_named_with_its_folder_is_that_file(places):
    for folder in ("Archive", "Projects"):
        with open(inside(places, folder, "plan.txt"), "w") as file:
            file.write("x")
    wanted = (inside(places, "Archive", "plan.txt"),)
    for text in ("delete plan.txt in Archive", "move plan.txt from the Archive folder to Projects"):
        assert parse_scoped(text, places) is None and parse_task(text, places).paths == wanted, text
    assert not isinstance(parse_task("delete plan.txt", places), ParsedTask)  # two of them: asked
    assert not isinstance(parse_task("delete other.txt in Archive", places), ParsedTask)


def test_one_file_of_a_kind_is_never_every_one(places):
    for text in ("move the text file to Archive", "move my photo to Archive", "move the pdf to Archive"):
        assert parse_scoped(text, places) is None and isinstance(parse_task(text, places), TaskParseError), text
    for text in ("move the text files to Archive", "copy the spreadsheets to Archive", "move my photos to Archive",
                 "move the pdfs to Archive", "move videos to Archive", "move my music to Archive"):
        assert isinstance(parse_scoped(text, places), ScopedTask), text


def test_a_folder_inside_one_that_is_not_there_is_asked_about(places):
    error = parse_task("move these to a new folder called Notes inside University", places)
    assert isinstance(error, TaskParseError) and "University" in str(error)
    assert parse_task("move these to a new folder called Work in Progress", places).destination.endswith("Work in Progress")


@pytest.mark.parametrize("text", ["delete plan.txt in Projects and Archive", "copy plan.txt in Projects and Archive to Inbox",
                                  "delete plan.txt in Projects, Archive", "delete notes.txt and plan.txt in Archive"])
def test_a_place_shared_by_names_or_shared_out_is_never_a_whole_folder(text, places):
    for folder in ("Archive", "Projects"):
        with open(inside(places, folder, "plan.txt"), "w") as file:
            file.write("x")
    with open(inside(places, "Inbox", "notes.txt"), "w") as file:
        file.write("x")
    assert not isinstance(parse_task(text, places), ParsedTask)
    scoped = parse_scoped(text, places)
    assert not isinstance(scoped, ScopedTask) or scoped.criteria.startswith("notes.txt and plan.txt in:")  # then refused: no list
    each = parse_task("delete notes.txt in Inbox and plan.txt in Archive", places)
    assert each.paths == (inside(places, "Inbox", "notes.txt"), inside(places, "Archive", "plan.txt"))


@pytest.mark.parametrize("text", [
    "i want that pdf in which raft is explained", "i need that document I sent to my teacher", "i need this document in English",
    "i need that letter I wrote to the bank", "I'd like that photo of us in Goa", "i want it in pdf format", "i need it to be a pdf",
    "i want this year's results in physics", "transfer all funds to savings account letter", "shift 2 roster in march",
    "transfer this semester credits to university form", "shift all day in hospital roster", "relocate all staff to new office memo"])
def test_wanting_a_described_file_is_a_search(text):
    assert route(text).kind is RequestKind.SEARCH


def test_shifting_and_wanting_what_is_on_the_screen_moves_it(places):
    for text in ("shift 2 and 5 to Archive", "transfer these files to Archive", "I want them in Archive", "I need these files into Archive", "shift all the pdfs to Archive"):
        task = parse_scoped(text, places) or parse_task(text, places)
        assert task.task_type is TaskType.MOVE and task.destination == inside(places, "Archive"), text
    for text in ("relocate it to Archive", "I want this in the Archive folder"):  # the session says which file "it" is
        assert route(text).kind is RequestKind.TASK, text


def test_one_file_of_a_kind_in_a_folder_is_not_all_of_them(places):
    for text in ("delete the photo in Inbox", "move the pdf in Inbox to Archive", "delete the pdf everywhere"):
        assert parse_scoped(text, places).one, text
    for text in ("delete the photos in Inbox", "delete all pdf in Inbox", "delete the empty files in Inbox"):
        assert not parse_scoped(text, places).one, text


def test_a_file_is_never_the_folder_of_that_name(places):
    os.mkdir(inside(places, "Java"))
    assert not isinstance(parse_task("move the java file to Archive", places), ParsedTask)
    assert parse_task("move the java folder to Archive", places).paths == (inside(places, "Java"),)


def test_a_path_that_holds_the_word_to_is_renamed_whole(places):
    path = inside(places, "Trip to Goa", "a.txt")
    task = parse_task(f'rename "{path}" to B', places)
    assert task.paths == (path,) and task.destination == "B"


def test_a_slash_in_a_new_name_is_no_path(places):
    assert not isinstance(parse_task("create a folder called AC/DC", places), ParsedTask)
    assert parse_task("create folder Projects/Notes", places).new_paths == (inside(places, "Projects", "Notes"),)


def test_please_in_a_name_stays(places):
    assert parse_task("rename 3 to Say Please", places).destination == "Say Please"
    assert parse_task("rename 3 to Report, please", places).destination == "Report"
    assert parse_task("move 3 to Archive please", places).destination == inside(places, "Archive")


@pytest.mark.parametrize("name", [".", "Inbox/..", "\\Windows", "/Users", ""])
def test_a_quoted_name_is_never_the_workspace_itself_or_outside_it(name, places):
    assert not isinstance(parse_task(f'delete "{name}"', places), ParsedTask)


def test_a_path_in_a_named_place_keeps_both(places):
    task = parse_task("create folder Thesis in Projects", places)
    assert task.new_paths == (inside(places, "Projects", "Thesis"),)
    wrong = parse_task("create folder Thesis in Projects/2024", places)
    assert not isinstance(wrong, ParsedTask)


@pytest.mark.parametrize("reply, answers", [("Archive", True), ("to the archive folder", True), ("2", True),
                                            ("put them in Projects", True), ("delete old.txt in Archive", False),
                                            ("no, copy them to Archive", False), ("no, the Archive one", True),
                                            ("delete the one in Archive", False), ("find raft in Archive", False)])
def test_a_new_instruction_is_no_answer_because_it_names_the_folder(reply, answers, places):
    text = "move these to Archive or Projects"
    question = unsettled(text, parse_task(text, places), places.roots)
    assert accepts(question, reply) is answers


def test_a_very_long_line_is_read_at_once(places):
    for text in ("move" + " " * 990 + "x", "delete " + "a and copy " * 85 + "them", "find " + "a, then " * 110 + "move it"):
        began = time.perf_counter()
        route(text)
        parse_task(text, places)
        assert time.perf_counter() - began < 1.0


def test_a_folder_for_these_is_a_move(places):
    made = folder_with("create a new folder for these called Lab", places)
    assert isinstance(made, str) and parse_task(made, places).destination == inside(places, "Lab")


@pytest.mark.parametrize("words, several", [
    ("java related files", True), ("the physics documents", True), ("files about tax", True), ("my kalman notes", True),
    ("python stuff", True), ("notes on thermodynamics", True), ("the old budget spreadsheets", True),
    ("the java guide", False), ("my resume", False), ("the budget spreadsheet", False), ("java notes 1", False), ("notes.txt", False),
    ("these files", False), ("the first three", False), ("the physics syllabus", False), ("a photo", False), ("files", False),
])
def test_when_words_describe_several_files(words, several):
    assert describes_several(words) is several
