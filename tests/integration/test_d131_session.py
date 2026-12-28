"""D-131: workspace-wide tasks from complete lists, folders read from disk, match evidence, abstention,
acknowledgements, and no model request for what the parser reads. Everything runs in tmp_path; the Recycle Bin is
replaced by a failure."""
import io
import os
import re
import subprocess
from types import SimpleNamespace

import pytest

from syami.application.session.coordinator import (
    EvidenceOutcome, FolderTreeOutcome, Message, SearchOutcome, TaskPreviewOutcome, TaskQuestionOutcome, TaskReportOutcome)
from syami.domain.request import RequestKind
from syami.infrastructure.filesystem import recycle_bin
from syami.interface.console import make_console
from syami.interface.render import render, render_search
from tests.integration.test_conversation_context import make_session, say


@pytest.fixture
def work(tmp_path, syami_home, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("a test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "restore", never)
    root = tmp_path / "Work"
    for folder in ("Inbox/Scans", "temp", "Notes"):
        (root / folder).mkdir(parents=True)
    for name, text in {"Inbox/a.md": "river survey of the north bank", "Inbox/b.md": "kalman filter notes",
                       "Inbox/Scans/c.md": "scanned page", "Notes/d.md": "budget figures", "Notes/e.txt": "river birds",
                       "Inbox/empty.txt": "", "Notes/empty2.txt": ""}.items():
        (root / name).write_text(text, encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        yield session, root
    finally:
        session.shutdown(timeout=30)


def sources(outcome, root):
    return sorted(os.path.relpath(op.source, root).replace("\\", "/") for op in outcome.preview.plan.operations
                  if op.source)


def shown(outcome) -> str:
    buffer = io.StringIO()
    render(make_console(file=buffer, width=140, color_system=None), outcome)
    return buffer.getvalue()


# --- workspace-wide tasks -----------------------------------------------------------------------------------------

def test_all_files_of_a_type_come_from_the_whole_workspace_not_the_last_search(work):
    session, root = work
    say(session, "river")
    _, outcome = say(session, "move all the md files to temp")
    assert isinstance(outcome, TaskPreviewOutcome) and outcome.preview.approvable
    assert sources(outcome, root) == ["Inbox/Scans/c.md", "Inbox/a.md", "Inbox/b.md", "Notes/d.md"]
    assert "complete list" in (outcome.read_as or "")
    assert (root / "Inbox/a.md").exists()  # nothing moves before the yes


def test_a_named_folder_limits_the_files_and_yes_then_undo_work(work):
    session, root = work
    _, outcome = say(session, "move all md files in Inbox to temp")
    assert sources(outcome, root) == ["Inbox/Scans/c.md", "Inbox/a.md", "Inbox/b.md"]
    _, report = say(session, "yes")
    assert isinstance(report, TaskReportOutcome)
    assert sorted(os.listdir(root / "temp")) == ["a.md", "b.md", "c.md"] and (root / "Notes/d.md").exists()
    say(session, "undo")
    say(session, "yes")
    assert os.listdir(root / "temp") == [] and (root / "Inbox/Scans/c.md").exists()


def test_empty_files_in_the_workspace_are_previewed_for_the_recycle_bin(work):
    session, root = work
    for text in ("remove all empty files", "delete empty files in the workspace"):
        say(session, "kalman")  # unrelated results: never the files acted on
        _, outcome = say(session, text)
        assert isinstance(outcome, TaskPreviewOutcome), text
        assert sources(outcome, root) == ["Inbox/empty.txt", "Notes/empty2.txt"]


def test_words_that_point_at_results_keep_acting_on_results(work):
    session, root = work
    say(session, "/list md files in Notes")
    for text in ("move them to temp", "move all to temp", "move all the md files to temp"):
        _, outcome = say(session, text)  # the last: no place stated, so the complete list just shown, not wider
        assert isinstance(outcome, TaskPreviewOutcome), text
        assert sources(outcome, root) == ["Notes/d.md"], text
    _, everywhere = say(session, "move all the md files in the workspace to temp")
    assert len(sources(everywhere, root)) == 4  # a stated scope overrides the list


def test_all_of_a_ranked_search_is_still_refused(work):
    session, _ = work
    say(session, "river")
    for text in ("move all to temp", "move them all to temp"):
        _, outcome = say(session, text)
        assert isinstance(outcome, Message) and outcome.error, text


def test_topics_unknown_folders_and_finished_moves_are_explained_not_guessed(work):
    session, root = work
    _, chosen_from = say(session, "move all river notes to temp")  # a subject: its matches to choose from, never "all" (D-131)
    assert isinstance(chosen_from, SearchOutcome) and chosen_from.then.startswith("move these to ") and session.pending_confirmation() is None
    for text, words in (("delete all md files in Nowhere", "Nowhere"),
                        ("move all docx files to temp", "nothing to move")):
        _, outcome = say(session, text)
        assert isinstance(outcome, Message) and words in outcome.data["message"], text
    (root / "Other" / "Inbox").mkdir(parents=True)
    _, outcome = say(session, "move all md files in Inbox to temp")
    assert isinstance(outcome, TaskQuestionOutcome) and "2 called" in outcome.question.slot.prompt


def test_files_already_in_the_destination_are_left_out(work):
    session, root = work
    (root / "temp" / "z.md").write_text("already here", encoding="utf-8")
    _, outcome = say(session, "move all md files to temp")
    assert "temp/z.md" not in sources(outcome, root) and "1 already there" in (outcome.read_as or "")


def test_a_subfolder_named_like_the_workspace_never_widens_the_task(tmp_path, syami_home):
    root = tmp_path / "Same"
    (root / "Same").mkdir(parents=True)
    (root / "temp").mkdir()
    (root / "outer.md").write_text("outer", encoding="utf-8")
    (root / "Same" / "inner.md").write_text("inner", encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        _, outcome = say(session, "move all md files in Same to temp")
        assert sources(outcome, root) == ["Same/inner.md"]
    finally:
        session.shutdown(timeout=30)


# --- folders, from disk -------------------------------------------------------------------------------------------

def test_folders_are_read_from_disk_including_new_and_nested_ones(work):
    session, root = work
    (root / "Brand New" / "Deep").mkdir(parents=True)  # after indexing: never scanned
    _, outcome = say(session, "list folders in my workspace")
    assert isinstance(outcome, FolderTreeOutcome)
    names = {os.path.relpath(f.path, root).replace("\\", "/") for f in outcome.folders}
    assert names == {".", "Inbox", "Inbox/Scans", "temp", "Notes", "Brand New", "Brand New/Deep"}
    _, one = say(session, "show me the temp folder")
    assert [os.path.basename(f.path) for f in one.folders] == ["temp"]
    _, missing = say(session, "show me the nowhere folder")
    assert isinstance(missing, Message) and "nowhere" in missing.data["message"]


def test_a_junction_is_counted_but_never_followed(work, tmp_path):
    session, root = work
    outside = tmp_path / "outside" / "secret"
    outside.mkdir(parents=True)
    made = subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "link"), str(outside.parent)], capture_output=True)
    if made.returncode != 0:
        pytest.skip("junctions cannot be made here")
    _, outcome = say(session, "list folders")
    assert outcome.links == 1 and not any("secret" in f.path or f.path.endswith("link") for f in outcome.folders)


# --- evidence, abstention, conversation ---------------------------------------------------------------------------

def test_what_matches_shows_stored_text_and_admits_when_there_is_none(work):
    session, _ = work
    _, before = say(session, "what matches?")
    assert isinstance(before, Message) and before.code == "no_results_yet"
    say(session, "kalman filter")
    request, outcome = say(session, "what matches?")
    assert request.kind is RequestKind.REFERENCE_ACTION and isinstance(outcome, EvidenceOutcome)
    top = outcome.items[0]
    assert top.how == "words" and "kalman filter notes" in top.excerpts[0][1]
    assert all(i.excerpts or i.how in ("name", "unreadable") for i in outcome.items)
    text = shown(outcome)
    assert "kalman filter notes" in text
    say(session, "/list md files")
    _, listed = say(session, "why these results?")
    assert listed.filters and "complete list" in shown(listed)


def test_a_search_without_evidence_says_so(work):
    session, _ = work
    _, outcome = say(session, "passport renewal")
    assert isinstance(outcome, SearchOutcome)
    assert outcome.result_set.response.confident_count == 0
    assert "No confident match" in shown(outcome) and "Best match" not in shown(outcome)
    _, found = say(session, "kalman filter")
    assert found.result_set.response.confident_count >= 1 and "Best match: b.md" in shown(found)


@pytest.mark.parametrize("text", ["good work", "Nice!", "ok", "perfect, thanks", "great job"])
def test_acknowledgements_are_answered_and_search_nothing(work, text):
    session, _ = work
    say(session, "kalman filter")
    handle = session.latest().handle
    request, outcome = say(session, text)
    assert request.kind is RequestKind.CHAT and isinstance(outcome, Message)
    assert session.latest().handle == handle  # no new result set


def test_a_yes_word_still_approves_only_a_waiting_preview(work):
    session, root = work
    say(session, "move all md files in Inbox to temp")
    assert session.route("ok").kind is RequestKind.APPROVE
    say(session, "no")
    assert session.route("ok").kind is RequestKind.CHAT  # nothing waiting: an acknowledgement
    assert (root / "Inbox/a.md").exists()


def test_tasks_the_parser_reads_never_ask_the_model(work, monkeypatch):
    session, _ = work
    monkeypatch.setattr(type(session), "_llm_usable", lambda self: True)
    say(session, "/list md files")
    for text in ("move them to temp", "move all md files in Inbox to temp", "remove all empty files",
                 "list folders", "what matches?", "good work"):
        assert not session.interpreter_will_run(session.route(text)), text
    assert session.interpreter_will_run(session.route("could you put the first two somewhere sensible"))


def test_model_requests_are_counted_by_purpose():
    from syami.application.llm.runtime import LLMRuntime

    runtime = LLMRuntime(resolve=lambda: None)
    runtime._chat = lambda messages, **options: SimpleNamespace(content="{}", options=options)  # type: ignore[assignment]
    sent = getattr(runtime.chat([], purpose="interpret", max_tokens=5), "options")
    assert "purpose" not in sent  # never sent to the server
    runtime.chat([], purpose="interpret")
    runtime.chat([])
    assert {k: n for k, (n, _) in runtime.usage().items()} == {"interpret": 2, "other": 1}


@pytest.mark.parametrize("text, folder", [
    ("list folders", ""), ("what folders are in my workspace?", ""), ("show me the temp folder", "temp"),
    ("what's in the My Notes folder", None),  # D-135: its contents, files too (router.contents_listing)
    ("list folders in Inbox", "Inbox"),
    ("show me all images in the Downloads folder", None), ("show me notes in the Inbox folder", None),
    ("show pdf files from the Work folder", None), ("folders about kalman", None), ("folder structure notes", None)])
def test_only_a_request_for_folders_lists_folders(text, folder):
    """The demo rehearsal caught "show me all images in the Downloads folder" read as a folder's name."""
    from syami.application.session.router import folder_listing

    assert folder_listing(text) == (None if folder is None else (folder,))


def test_the_first_page_has_no_weaker_files_and_more_shows_them(tmp_path, syami_home):
    root = tmp_path / "Many"
    root.mkdir()
    (root / "kalman.md").write_text("kalman filter notes", encoding="utf-8")
    for n in range(14):
        (root / f"other{n}.md").write_text(f"recipe number {n} with flour", encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        _, found = say(session, "kalman filter")
        text = shown(found)
        assert "1 match\n" in text and "14" not in text and text.count("other") == 0  # D-132: never padded
        assert "more also shows files that match less closely." in text
        _, refused = say(session, "next")  # D-133: weaker files only when asked for with `more`
        assert refused.code == "no_more_matches" and refused.data == {"handle": "R1", "matches": 1}
        _, rest = say(session, "more")
        assert rest.start == 1 and shown(rest).count("other") == 5 and "Weaker matches" in shown(rest)
        assert "Showing 2–6. next or previous turns the page." in shown(rest)
        _, _ = say(session, "next")
        _, last = say(session, "more")
        assert last.start == 11 and shown(last).count("other") == 4
        _, why = say(session, "what matches?")
        assert [i.number for i in why.items] == [1]  # only what evidence backs
        _, listed = say(session, "md files")
        assert "Best match" not in shown(listed) and "matches the file details" in shown(listed)
    finally:
        session.shutdown(timeout=30)


def test_matches_come_five_to_a_page_and_paging_changes_nothing_else(tmp_path, syami_home):
    """D-133."""
    root = tmp_path / "Many"
    root.mkdir()
    for n in range(14):
        (root / f"k{n}.md").write_text(f"kalman filter notes part {n}", encoding="utf-8")
    (root / "cake.txt").write_text("recipe with flour", encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        _, found = say(session, "kalman filter")
        items = found.result_set.items
        text = shown(found)
        assert "14 matches\n" in text and "weaker" not in text and "Showing 1–5 of 14 matches. next turns the page." in text
        assert "less closely" not in text and "cake.txt" not in text and len(set(re.findall(r"k\d+\.md", text))) == 5
        assert say(session, "previous")[1].code == "first_page"
        _, second = say(session, "next")
        assert second.start == 5 and second.result_set is found.result_set  # the same set, in the same order
        assert "Showing 6–10 of 14 matches. next or previous turns the page." in shown(second)
        assert os.path.basename(items[6].document.path) in shown(second) and "Best match" not in shown(second)
        _, why = say(session, "what matches?")
        assert [i.number for i in why.items] == [6, 7, 8, 9, 10]  # about the page on screen
        assert say(session, "details 2")[1].result.document_id == items[1].document_id  # any page's numbers work
        assert say(session, "details 12")[1].result.document_id == items[11].document_id
        _, third = say(session, "next")
        text = shown(third)
        assert "Showing 11–14 of 14 matches. previous turns the page." in text and "cake.txt" not in text
        assert "more also shows files that match less closely." in text
        assert say(session, "next")[1].code == "no_more_matches"
        _, weaker = say(session, "more")
        assert weaker.start == 14 and "cake.txt" in shown(weaker)
        assert [say(session, "previous")[1].start for _ in range(3)] == [10, 5, 0]
        say(session, "next")
        _, narrowed = say(session, "exclude 1")  # counted again, from its own first page; the other set is kept
        assert narrowed.start == 0 and "13 matches\n" in shown(narrowed)
        assert [r.document_id for r in narrowed.result_set.items] == [r.document_id for r in items[1:]]
        assert say(session, "details R1.12")[1].result.document_id == items[11].document_id
        assert say(session, "next")[1].result_set.handle == "R2"
        _, listed = say(session, "md files")
        assert "Showing 1–10 of 14. next turns the page." in shown(listed)  # a complete list keeps its longer pages
        assert say(session, "next")[1].start == 10 and say(session, "next")[1].code == "no_more"
    finally:
        session.shutdown(timeout=30)


def test_a_one_shot_search_prints_every_match(tmp_path, syami_home):
    """`syami search` has no `next` to type, so it isn't cut to a page (D-133)."""
    root = tmp_path / "Many"
    root.mkdir()
    for n in range(7):
        (root / f"k{n}.md").write_text(f"kalman filter notes part {n}", encoding="utf-8")
    (root / "cake.txt").write_text("recipe with flour", encoding="utf-8")
    session = make_session(syami_home, [root])
    try:
        buffer = io.StringIO()
        render_search(make_console(file=buffer, width=140, color_system=None), say(session, "kalman filter")[1], paged=False)
        text = buffer.getvalue()
        assert len(set(re.findall(r"k\d\.md", text))) == 7 and "cake.txt" not in text
        assert "7 matches\n" in text and "weaker" not in text and "next" not in text and "more also" not in text
    finally:
        session.shutdown(timeout=30)


def test_only_weak_files_are_not_counted_as_matches_here_or_in_other_workspaces(tmp_path, syami_home, caplog):
    """After v1.0.0: "no matches, 14 weaker" and "14 possible matches in other workspaces" were only nearest files."""
    here, there = tmp_path / "Here", tmp_path / "There"
    here.mkdir(), there.mkdir()
    for n in range(14):
        (there / f"other{n}.md").write_text(f"recipe number {n} with sugar", encoding="utf-8")
    session = make_session(syami_home, [here, there])
    from syami.application import workspaces as ws
    from syami.application.session.coordinator import confident_first

    first = ws.create_workspace(session.db_path, "First", [str(here)])
    session._open_workspace(first)
    try:
        with caplog.at_level("INFO"):
            _, nothing = say(session, "quantum chromodynamics md files")
        text = shown(nothing)
        assert not nothing.result_set.items and nothing.elsewhere == () and "possible match" not in text
        assert "/search all" in text and session.pending_confirmation() is None
        assert "quantum" not in caplog.text and "Search: 0 matches, 0 weaker." in caplog.text
        _, closest = say(session, "/search all quantum chromodynamics")
        text = shown(closest)
        assert "no confident match" in text and "probably unrelated" in text and "Showing 1–3. next turns" in text
        assert "14" not in text and "weaker" not in text
        _, real = say(session, "sugar md files")
        assert real.elsewhere == (("Work", 14),) and "14 possible matches in other workspaces" in shown(real)
        ranked = session._searcher(None).search("quantum chromodynamics", answers={}, broader=False)
        assert [r.document_id for r in confident_first(ranked).results] == [r.document_id for r in closest.result_set.items]
    finally:
        session.shutdown(timeout=30)


def test_confident_results_of_every_section_come_before_weaker_ones():
    from types import SimpleNamespace
    from typing import Any

    from syami.application.session.coordinator import confident_first, page_end
    from syami.application.search.planning import QueryPlanner
    from syami.domain.search import ResponseState, SearchResponse

    def response(*strengths, confident=0):
        rows: Any = tuple(SimpleNamespace(strength=s, n=n) for n, s in enumerate(strengths))
        return SearchResponse(QueryPlanner().plan("x"), ResponseState.RESULTS, rows, confident_count=confident)

    mixed: Any = confident_first(response("good", "weak", "strong", "weak", None, confident=9))
    assert [r.n for r in mixed.results] == [0, 2, 4, 1, 3] and mixed.confident_count == 2
    assert page_end(mixed) == 3  # the matches and an earlier version's row (broader search), nothing weaker
    many = response(*["good"] * 12, *["weak"] * 7, confident=12)
    assert [page_end(many, n) for n in (0, 5, 10, 12, 17)] == [5, 10, 12, 17, 19]
    assert page_end(response(*["weak"] * 9)) == 3 and page_end(response()) == 0
    assert page_end(response(*[None] * 25, confident=None)) == 10
