"""D-128: the demo rehearsal's approval guard in a real session. Every folder here is disposable: "Downloads" is
redirected to a fake profile folder under tmp_path, so the user's real folders are never resolved or touched.

The rehearsal (tools/demo.py) routes each scripted line; a line the session would take as a yes (yes, ok, do it,
y ...) is replaced by a no unless the pending confirmation is a file task whose every path is inside the demo
folder and which uses no Recycle Bin."""
import importlib.util
import io
from pathlib import Path
import time

import pytest

from syami.application.session.coordinator import SessionCoordinator, TaskPreviewOutcome, TaskReportOutcome
from syami.domain.request import RequestKind
from syami.infrastructure.filesystem import known_folders, recycle_bin
from syami.interface.console import make_console
from syami.interface.repl import execute
from tests.search_env import BagOfWordsEmbedder

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("syami_demo_tool", ROOT / "tools" / "demo.py")
assert _spec is not None and _spec.loader is not None
demo_tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(demo_tool)


def snapshot(folder: Path) -> list[tuple[str, int]]:
    return sorted((str(p.relative_to(folder)), p.stat().st_size if p.is_file() else -1) for p in folder.rglob("*"))


@pytest.fixture
def rig(tmp_path, syami_home, monkeypatch):
    demo = tmp_path / "Syami Demo"
    (demo / "Notes").mkdir(parents=True)
    (demo / "Notes" / "alpha_notes.txt").write_text("alpha pangolin notes about the river survey", encoding="utf-8")
    (demo / "Notes" / "beta_plan.txt").write_text("beta budget plan for the river survey", encoding="utf-8")
    fake_downloads = tmp_path / "fake_profile" / "Downloads"
    fake_downloads.mkdir(parents=True)
    for name in ("setup.exe", "photo.png", "report.pdf", "notes.txt"):
        (fake_downloads / name).write_bytes(b"x" * 100)
    # Even if the guard ever regressed, these tests must never reach the host's Recycle Bin (a comparison run
    # against the old guard recycled a test file there, D-128): any use of it fails the test instead.
    def never(*_args, **_kwargs):
        raise AssertionError("a demo-guard test reached the real Recycle Bin")
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "recycle", never)
    monkeypatch.setattr(recycle_bin.WindowsRecycleBin, "restore", never)
    # "Downloads" (and "my Downloads folder") now means the fake folder, never the real one.
    monkeypatch.setattr(known_folders, "common_locations",
                        lambda: [known_folders.Location("Downloads", str(fake_downloads))])
    session = SessionCoordinator(syami_home / "syami.db", embedder=BagOfWordsEmbedder(), vision=None,
                                 interval_seconds=3600)
    session.start()
    session.create_workspace("Demo", [str(demo)])
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline and session.pending_work() != 0:
        time.sleep(0.05)
    console = make_console(file=io.StringIO(), width=130, color_system=None)

    def say(text):
        request, refusal = demo_tool.run_line(session, text, demo)
        return request, refusal, execute(console, session, request)

    try:
        yield session, demo, fake_downloads, say, syami_home
    finally:
        session.shutdown(timeout=30)


def test_the_rehearsal_environment_is_verified_as_disposable(rig):
    session, demo, _, _, home = rig
    demo_tool.verify_disposable(session, home, demo)  # confined: no error


@pytest.mark.parametrize("approval", ["yes", "ok", "do it", "y", "okay"])
def test_any_approval_of_a_task_on_a_real_user_folder_is_refused(rig, approval):
    session, demo, fake_downloads, say, _ = rig
    before = snapshot(fake_downloads)
    _, refusal, preview = say("sort my Downloads folder by type")
    assert refusal is None and isinstance(preview, TaskPreviewOutcome)  # a preview alone changes nothing
    paths = [p for op in preview.preview.plan.operations for p in (op.source, op.destination) if p]
    assert paths and all(Path(p).resolve().is_relative_to(fake_downloads.resolve()) for p in paths)  # the fake one
    request, refusal, outcome = say(approval)
    assert refusal and "outside the demo folder" in refusal
    assert request.kind is RequestKind.REJECT and not isinstance(outcome, TaskReportOutcome)
    assert snapshot(fake_downloads) == before
    assert session.pending_confirmation() is None  # the preview was declined, not left waiting


def test_a_move_to_an_absolute_path_outside_the_demo_is_refused(rig):
    session, demo, fake_downloads, say, _ = rig
    say("alpha pangolin notes")
    _, _, preview = say(f"move 1 to {fake_downloads}")
    assert isinstance(preview, TaskPreviewOutcome)
    _, refusal, outcome = say("yes")
    assert refusal and not isinstance(outcome, TaskReportOutcome)
    assert (demo / "Notes" / "alpha_notes.txt").exists() and not (fake_downloads / "alpha_notes.txt").exists()


def test_a_delete_inside_the_demo_is_refused_because_it_uses_the_recycle_bin(rig):
    session, demo, _, say, _ = rig
    say("alpha pangolin notes")
    _, _, preview = say("delete 1")
    assert isinstance(preview, TaskPreviewOutcome)
    _, refusal, outcome = say("yes")
    assert refusal and "Recycle Bin" in refusal and not isinstance(outcome, TaskReportOutcome)
    assert (demo / "Notes" / "alpha_notes.txt").exists()


def test_a_confirmation_that_is_not_a_file_task_is_refused(rig):
    session, demo, _, say, _ = rig
    say("/workspaces remove Demo")
    assert session.pending_confirmation() == "remove_workspace"
    _, refusal, _ = say("yes")
    assert refusal and "remove_workspace" in refusal
    assert len(session.workspace_summaries()) == 1


def test_a_task_entirely_inside_the_demo_folder_is_approved_at_any_depth(rig):
    session, demo, fake_downloads, say, _ = rig
    before = snapshot(fake_downloads)
    _, _, preview = say(f"create folder {demo}\\Notes\\2024\\Physics")
    assert isinstance(preview, TaskPreviewOutcome)
    _, refusal, outcome = say("yes")
    assert refusal is None and isinstance(outcome, TaskReportOutcome)
    assert (demo / "Notes" / "2024" / "Physics").is_dir()
    say("alpha pangolin notes")
    say(f"move 1 to {demo}\\Notes\\2024")
    _, refusal, outcome = say("ok")
    assert refusal is None and isinstance(outcome, TaskReportOutcome)
    assert (demo / "Notes" / "2024" / "alpha_notes.txt").exists()
    assert snapshot(fake_downloads) == before
