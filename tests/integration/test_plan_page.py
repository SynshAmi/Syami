"""/plan as the window and the command line use it: the files behind the Files box, the filters, what an action would do, the review,
its approval and undo. The planning itself is in test_plan_steps.py."""
from __future__ import annotations

import io
import os

from rich.console import Console
import pytest

from syami.application.commands import rest_of
from syami.interface.desktop.service import DesktopError
from syami.interface.onboarding import Prompts
from syami.interface.plan_form import _numbers, plan_form
from tests.integration.test_desktop_service import coordinator, desktop, env  # noqa: F401  fixtures


@pytest.fixture
def work(env, desktop):  # noqa: F811
    for name in ("Code/Server.java", "Code/Main.java", "Code/Old/Main.java", "Inbox/Threads.java"):
        env.write(name, f"class {name.replace('/', ' ')}")
    env.write("Study/Java cheat sheet.md", "java classes and interfaces")
    env.write("Study/wifi password.txt", "sunflower")
    env.write("Study/big.txt", "x " * 90_000)
    env.index()
    space = desktop._active_id()
    desktop.plan_start("p", space)

    class Work:
        root, reindex = env.root, staticmethod(env.index)

        def find(self, clue, *filters):
            return desktop.plan_files("p", clue, list(filters))

        def check(self, *steps, **ticks):
            return desktop.plan_check("p", {"all": True, **ticks}, list(steps))

        def review(self, *steps, **ticks):
            return desktop.plan_review("p", {"all": True, **ticks}, list(steps))

        def there(self):
            return {str(p.relative_to(env.root)).replace(os.sep, "/") for p in env.root.rglob("*") if p.is_file()}
    return Work()


def names(rows):
    return sorted(r["name"] for r in rows)


JAVA = ["Main.java", "Main.java", "Server.java", "Threads.java"]


@pytest.mark.parametrize("clue", ["java files", "jva files", "Java fiels", "java fils", "  JAVA   files "])
def test_a_kind_of_file_is_found_whole_whatever_the_spelling(work, clue):
    assert names(work.find(clue)["sure"]) == JAVA, clue


def test_what_was_read_differently_is_said(work):
    assert work.find("jva files")["read_as"] == "java files"
    assert work.find("java files")["read_as"] == ""


@pytest.mark.parametrize("clue", ["wifi password", "wfi pasword", "wifi password.txt"])
def test_a_file_is_found_by_its_name(work, clue):
    assert "wifi password.txt" in names(work.find(clue)["sure"]), clue


def test_nothing_told_is_nothing_found(work):
    assert not work.find("")["asked"] and not work.find("   ")["asked"]


@pytest.mark.parametrize("clue", ["?", "\"", "a/b\\c", "*.java", "😀", "x" * 5000, "%_%", "'; DROP TABLE documents;--"])
def test_odd_words_break_nothing(work, clue):
    assert work.find(clue)["asked"]


def test_filters_narrow_and_are_named_when_they_leave_nothing(work):
    size = {"t": "size", "op": "over", "k": "100", "u": "KB"}
    assert names(work.find("", size)["sure"]) == ["big.txt"]
    found = work.find("java files", size)
    assert not found["sure"] and not found["less"] and found["relax"] == [0, 4]
    assert names(work.find("java files", {"t": "name", "v": "main"})["sure"]) == ["Server.java", "Threads.java"]
    assert names(work.find("java files", {"t": "folder", "v": str(work.root / "Code")})["sure"]) == ["Main.java", "Main.java", "Server.java"]
    assert names(work.find("java files", {"t": "date", "op": "last", "k": 1, "u": "week"})["sure"]) == JAVA
    assert not work.find("java files", {"t": "date", "op": "older", "k": 1, "u": "week"})["sure"]


@pytest.mark.parametrize("broken", [{"t": "size", "op": "over", "k": "", "u": "KB"}, {"t": "date", "op": "last", "k": "abc", "u": "week"}, {"t": "name", "v": ""},
                                    {"t": "folder", "v": ""}, {"t": "date", "op": "older", "k": "1e99", "u": "year"}, {"t": "size", "op": "under", "k": "-5", "u": "KB"}, {}, {"t": "?"}])
def test_a_filter_half_filled_in_breaks_nothing(work, broken):
    work.find("java files", broken)


def test_what_an_action_would_do_is_only_worked_out(work):
    before = work.there()
    work.find("java files")
    got = work.check({"act": "rename", "val": "Homework"}, {"act": "move", "val": "Set", "fresh": True})
    assert got["able"] and got["count"] == 4 and got["made"] == ["Set"]
    assert sorted(e["end"] for e in got["ends"]) == [f"→ Set / Homework ({n}).java" for n in range(1, 5)]
    assert work.there() == before


def test_files_that_are_there_already_are_not_counted(work):
    work.find("java files")
    got = work.check({"act": "move", "val": str(work.root / "Code")})
    assert got["count"] == 2 and names(got["ends"]) == ["Main.java", "Threads.java"]
    assert {e["end"] for e in got["ends"]} == {"→ Code", "→ Code / Main (2).java"}


def test_ticks_decide_which_files(work):
    found = work.find("java files")
    server = next(r["id"] for r in found["sure"] if r["name"] == "Server.java")
    folder = {"act": "move", "val": "Set", "fresh": True}
    assert work.check(folder, but=[server])["count"] == 3
    assert names(work.check(folder, all=False, but=[server])["ends"]) == ["Server.java"]
    with pytest.raises(DesktopError, match="Tick"):
        work.check(folder, all=False)
    with pytest.raises(DesktopError, match="Tick"):
        work.check(folder, all=False, but=[999999])  # an id that was never in the list


@pytest.mark.parametrize("name", ["..", ".", "NUL", "a/b", "C:\\Windows", "end.", ""])
def test_a_new_folder_stays_where_it_belongs(work, name):
    work.find("java files")
    with pytest.raises(DesktopError):
        work.check({"act": "move", "val": name, "fresh": True})


def test_actions_that_do_not_go_together_are_refused(work, desktop):  # noqa: F811
    work.find("java files")
    for steps in (({"act": "copy", "val": str(work.root / "Study")}, {"act": "move", "val": str(work.root / "Study")}), ({"act": "burn"},), ()):
        with pytest.raises(DesktopError):
            work.review(*steps)


def test_reviewed_approved_and_taken_back(work, desktop):  # noqa: F811
    before = work.there()
    work.find("java files")
    view = work.review({"act": "rename", "val": "Homework"}, {"act": "move", "val": "Set", "fresh": True})
    assert view["title"] == "Rename and move 4 files" and view["plan"]["count"] == 4 and view["approvable"]
    assert work.there() == before
    done = desktop.approve(view["id"], view["token"])["open"]
    assert done["kind"] == "report" and done["plan"]["count"] == 4
    assert {f"Set/Homework ({n}).java" for n in range(1, 5)} <= work.there()
    undo = desktop.undo(done["task"])["open"]
    assert "plan" not in undo  # shown like any other undo
    desktop.approve(undo["id"], undo["token"])
    assert work.there() == before


def test_a_file_that_changed_after_the_review_stops_it(work, desktop):  # noqa: F811
    work.find("java files")
    view = work.review({"act": "move", "val": str(work.root / "Study")})
    (work.root / "Code/Server.java").unlink()
    before = work.there()
    again = desktop.approve(view["id"], view["token"])["open"]
    assert again["kind"] == "preview" and again["plan"]["count"] == 3 and work.there() == before
    desktop.approve(again["id"], again["token"])
    assert "Study/Threads.java" in work.there()


def test_a_closed_plan_says_so(work, desktop):  # noqa: F811
    desktop.plan_close("p")
    with pytest.raises(DesktopError, match="closed"):
        work.find("java files")
    desktop.plan_close("p")


def test_the_first_word_is_completed_only_when_there_is_one_way():
    assert [rest_of(w) for w in ("mo", "co", "ren", "MO", "un")] == ["ve ", "py ", "ame ", "ve ", "do"]
    assert not any(map(rest_of, ("", "m", "move", "undo", "mo ", "m2", "notes", "moving", "/mo")))


# --- the command line ---------------------------------------------------------------------------------------------------

def talk(coordinator, answers):  # noqa: F811
    """The form with these answers in turn; what was printed and the outcomes shown."""
    left, out, shown = list(answers), io.StringIO(), []

    def next_one(message, *_):
        answer = left.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    def choose(message, options, default=None):
        answer = next_one(message)
        assert answer in [o[0] for o in options], (message, answer, options)
        return answer
    plan_form(Console(file=out, width=160), coordinator, Prompts(choose, next_one, lambda: next_one("pick")), shown.append)
    assert not left, left
    return out.getvalue(), shown


def test_the_command_line_asks_one_thing_after_the_other(work, coordinator):  # noqa: F811
    before = work.there()
    said, shown = talk(coordinator, ["jva files", "use", "rename", "a:b", "Homework", "more", "move", "Set", "review"])
    assert "Found 4 files" in said and "java files" in said and "Set will be a new folder" in said and work.there() == before
    assert len(shown) == 1
    coordinator.handle(coordinator.route("yes"))
    assert {f"Set/Homework ({n}).java" for n in range(1, 5)} <= work.there()


def test_the_command_line_form_can_be_left_at_any_question(work, coordinator):  # noqa: F811
    whole = ["java files", "filter", "under", "100", "less", "pick", "1-2", "copy", "Study", "review"]
    before = work.there()
    for n in range(len(whole)):
        said, shown = talk(coordinator, [*whole[:n], KeyboardInterrupt()])
        assert "Plan cancelled. Nothing was changed." in said and not shown
    said, shown = talk(coordinator, whole)
    assert shown and work.there() == before


def test_numbers_as_people_write_them():
    assert _numbers("1, 3-5", 6) == [1, 3, 4, 5] and _numbers("2 2 1", 6) == [2, 1]
    assert not any(_numbers(t, 6) for t in ("", "0", "7", "2-9", "a", "1-b", "-3"))


def test_documents_and_recent_files_mean_what_people_mean(work):
    assert "Server.java" not in names(work.find("my documents")["sure"]) and "big.txt" in names(work.find("documents")["sure"])
    old = work.root / "Code/Server.java"
    os.utime(old, (1_600_000_000, 1_600_000_000))
    work.reindex()
    recent = work.find("recent java files")
    assert names(recent["sure"]) == ["Main.java", "Main.java", "Threads.java"] and recent["read_as"] == "java files changed in the last 7 days"
    assert "Server.java" not in names(work.find("recent files")["sure"]) and work.find("recent files")["sure"]


def test_words_that_mean_nothing_find_nothing(work):
    found = work.find("xyzzy qwrtp")
    assert not found["sure"] and not found["less"]


def test_a_file_that_is_gone_is_said_to_be_gone(work):
    work.find("wifi password.txt")
    (work.root / "Study/wifi password.txt").unlink()
    got = work.check({"act": "move", "val": str(work.root / "Code")})
    assert not got["able"] and got["left"] and "Not found" in got["left"][0]["text"]


def test_a_named_type_comes_before_other_files_about_the_same(work):
    for name in ("Trips/goa beach.jpg", "Trips/goa sunset.jpg", "Trips/goa plan.md"):
        (work.root / name).parent.mkdir(exist_ok=True)
        (work.root / name).write_text("goa beach hotel")
    work.reindex()
    found = work.find("goa photos")
    assert names(found["sure"]) == ["goa beach.jpg", "goa sunset.jpg"] and "goa plan.md" in names(found["less"])


def test_a_path_too_long_for_windows_is_said_before_the_review(work, desktop):  # noqa: F811
    work.find("java files")
    got = work.check({"act": "move", "val": "d" * 200, "fresh": True}, {"act": "rename", "val": "n" * 200})
    assert not got["able"] and len(got["left"]) == 4 and "too long" in got["left"][0]["text"]


@pytest.mark.parametrize("kind", ["move", "copy"])
def test_the_longest_path_that_is_planned_can_be_made_and_taken_back(work, desktop, kind):  # noqa: F811
    before = work.there()
    work.find("wifi password.txt")
    fits = [n for n in range(1, 240) if work_able(work, kind, n)]
    view = work.review({"act": "rename", "val": "n" * fits[-1]}, {"act": kind, "val": "Set", "fresh": True})
    done = desktop.approve(view["id"], view["token"])["open"]
    assert done["done"] == len(done["operations"]) and fits == list(range(1, fits[-1] + 1))
    undo = desktop.undo(done["task"])["open"]
    desktop.approve(undo["id"], undo["token"])
    assert work.there() == before


def work_able(work, kind, n):
    return work.check({"act": "rename", "val": "n" * n}, {"act": kind, "val": "Set", "fresh": True})["able"]


def test_ignored_files_are_not_part_of_a_plan(work, desktop):  # noqa: F811
    desktop.exclude(str(work.root / "Code"))
    assert names(work.find("java files")["sure"]) == ["Threads.java"]


def test_another_workspace_and_two_folders(work, desktop, tmp_path):  # noqa: F811
    work.find("java files")
    first = desktop._active_id()
    other = tmp_path / "Other"
    other.mkdir()
    desktop.create_workspace("Two", [str(work.root / "Code"), str(other)])
    assert desktop._active_id() != first
    before = work.there()
    with pytest.raises(DesktopError, match="another workspace"):
        work.review({"act": "move", "val": "Set", "fresh": True})
    assert work.there() == before
    start = desktop.plan_start("q", desktop._active_id())
    assert [f["name"] for f in start["folders"]][:2] == ["Code", "Other"] and "Code / Old" in [f["name"] for f in start["folders"]]
    assert desktop.plan_files("q", "java files", [])["count"] == 3
    made = desktop.plan_check("q", {"all": True}, [{"act": "move", "val": "Set", "fresh": True}])
    assert made["made"] == ["Code / Set"]  # beside the files, not in the empty folder


def test_move_to_offers_folders_people_keep_files_in(work, desktop):  # noqa: F811
    """Every folder was offered, a music program's 68 too (2026-12-30). A filter can still name any of them."""
    for i in range(4):
        (work.root / "Synth" / "Presets" / f"Bank{i}").mkdir(parents=True)
        (work.root / "Synth" / "Presets" / f"Bank{i}" / "warm pad.vital").write_text("x")
    (work.root / "Synth" / "readme.txt").write_text("a synthesizer")
    (work.root / "Tool" / "bin").mkdir(parents=True)
    (work.root / "Tool" / "tool.exe").write_bytes(b"MZ")
    (work.root / "Tool" / "manual.txt").write_text("how to")
    (work.root / "Empty").mkdir()
    work.reindex()
    desktop.coordinator._folders_seen = None  # the list is kept for five seconds
    start = desktop.plan_start("q", desktop._active_id())
    likely = {os.path.relpath(p, work.root).replace(os.sep, "/") for p in start["likely"]}
    assert likely == {".", "Archive", "Notes", "Code", "Code/Old", "Inbox", "Study", "Empty"}
    assert {"Synth", "Synth / Presets", "Tool"} <= {f["name"] for f in start["folders"]}


def test_move_to_offers_the_folders_used_lately_first(work, desktop):  # noqa: F811
    assert desktop.plan_start("q", desktop._active_id())["used"] == []
    work.find("threads")
    made = work.review({"act": "move", "val": str(work.root / "Study")})
    desktop.approve(made["id"], made["token"])
    start = desktop.plan_start("q", desktop._active_id())
    assert start["used"] == [str(work.root / "Study")] and str(work.root / "Study") not in start["likely"]
