"""Installing a model from the window: the first start's question and Settings use one installation, which never holds
up the chat. The real installer, store and checks, on tiny files; nothing is downloaded and no model is started."""
import threading
import time
import zipfile

import pytest

from syami.application.models import installer
from syami.application.models.installer import PACKS
from syami.application.models.manager import ModelManager
from syami.application.session.coordinator import SessionCoordinator
from syami.infrastructure.models.download import DownloadCancelled, DownloadError
from syami.infrastructure.models.store import ModelStore
from syami.interface.desktop import settings
from syami.interface.desktop.service import DesktopError, DesktopSession
from tests.integration.test_interpreter import ScriptedLLM
from tests.unit.test_model_install import tiny_catalog


class LLM(ScriptedLLM):
    low = broken = False
    tested = 0

    def low_memory_machine(self):
        return self.low

    def enabled(self):
        return not self.low

    def unload(self):
        return False

    def self_test(self):
        self.tested += 1
        if self.broken:
            raise RuntimeError("the engine did not start")


@pytest.fixture
def world(tmp_path, syami_home, monkeypatch):
    """A Desktop session whose model catalog has tiny files, served by `fetch` (a stand-in for the network)."""
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hf"))
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "ollama"))
    catalog, contents = tiny_catalog(tmp_path)

    class World:
        problem: Exception | None = None
        go = threading.Event()  # cleared: the download waits here, until it is stopped or let go
        asked: list[str] = []
    w = World()
    w.go.set()
    w.asked = []
    w.contents, w.llm = contents, LLM()
    w.manager = ModelManager(ModelStore(syami_home / "models"), catalog)
    runtime, model = (w.manager.entry(e) for e in PACKS["language"])

    def fetch(url, destination, sha256, size, progress, cancel):
        name = url.rsplit("/", 1)[1]
        w.asked.append(name)
        progress(1, size or 100, destination.name)
        while not w.go.wait(0.02):
            progress(1, size or 100, destination.name)
            if cancel.is_set():
                raise DownloadCancelled("Stopped.")
        if w.problem:
            raise w.problem
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.suffix == ".zip":
            with zipfile.ZipFile(destination, "w") as bundle:
                for f in runtime.files:
                    bundle.writestr(f.path, contents[(runtime.id, f.path)])
        else:
            destination.write_bytes(contents[(model.id, name)])
        progress(size or 100, size or 100, destination.name)
        return destination
    monkeypatch.setattr(installer.run_install, "__kwdefaults__", {**installer.run_install.__kwdefaults__, "fetch": fetch})
    coordinator = SessionCoordinator(syami_home / "syami.db", background=False, store=None, embedder=object(), llm=w.llm)
    coordinator._models = w.manager
    w.desktop = DesktopSession(coordinator)

    def ended(seconds=10):
        until = time.monotonic() + seconds
        while (now := w.desktop.status()["model"])["state"] == "working":
            assert time.monotonic() < until
            time.sleep(0.02)
        return now
    w.ended = ended
    w.line = lambda pack="Everyday language": next(x for x in w.desktop.about()["search"] if x["name"] == pack)
    yield w
    w.go.set()
    w.desktop.close(5)


def test_the_first_start_offers_the_missing_model_until_it_was_answered(world):
    offer = world.desktop.start()["offer"]
    assert offer["pack"] == "language" and offer["size"] and not offer["low"]
    assert world.desktop.start()["offer"]  # not answered yet
    world.desktop.settings({"model_asked": True})
    assert world.desktop.start()["offer"] is None and world.asked == []  # nothing was downloaded unasked
    assert settings.load()["model_asked"]


def test_the_offer_says_when_the_computer_has_little_memory(world):
    world.llm.low = True
    assert world.desktop.start()["offer"]["low"]


def test_a_model_that_ollama_already_has_is_not_counted_as_a_download(world, tmp_path):
    runtime, model = (world.manager.entry(e) for e in PACKS["language"])
    whole = installer.missing_bytes(world.manager.models(), "language")
    blob = tmp_path / "ollama" / "blobs" / f"sha256-{model.files[0].sha256}"
    blob.parent.mkdir(parents=True)
    blob.write_bytes(world.contents[(model.id, model.files[0].path)])
    left = installer.missing_bytes(world.manager.models(), "language")
    assert left == installer.plan_install(world.manager, "language").download_bytes < whole
    world.desktop.start()
    world.desktop.install_model()
    assert world.ended()["state"] == "done" and len(world.asked) == 1  # only the program that runs it


def test_settings_offers_a_button_first_and_the_command_as_another_way(world):
    world.desktop.start()
    line = world.line()
    assert line["state"] == "Not installed" and "/models" not in line["note"]
    assert line["install"] == {"pack": "language", "label": "Install model", "command": "/models install language",
                               "size": line["install"]["size"]}
    assert world.line("Search in pictures")["install"]["pack"] == "visual"


def test_an_installation_runs_beside_the_chat_says_how_far_it_is_and_ends_ready(world):
    world.desktop.start()
    world.go.clear()
    assert world.desktop.install_model()["state"] == "working"
    began = time.monotonic()
    assert world.desktop.ask("/help")["text"] and time.monotonic() - began < 5  # the chat answers meanwhile
    until = time.monotonic() + 5
    while world.desktop.status()["model"]["share"] is None:
        assert time.monotonic() < until
    now = world.desktop.status()["model"]
    assert now["name"] == "language model" and now["text"].startswith("Getting the files:")
    assert world.desktop.install_model()["state"] == "working" and len(world.asked) == 1  # a second press starts nothing
    world.go.set()
    assert world.ended() == {"state": "done", "pack": "language", "name": "language model", "text": "It is ready to use.", "share": None}
    assert world.llm.tested == 1 and "install" not in world.line() and world.line()["state"] == "Ready"
    assert world.desktop.start()["offer"] is None  # installed: there is nothing to ask, answered or not


def test_a_stopped_installation_goes_on_from_there(world):
    world.desktop.start()
    world.go.clear()
    world.desktop.install_model()
    while not world.asked:
        time.sleep(0.01)
    world.desktop.install_model(do="stop")
    stopped = world.ended()
    assert stopped["state"] == "stopped" and "kept" in stopped["text"] and world.llm.tested == 0
    world.go.set()
    world.desktop.install_model()
    assert world.ended()["state"] == "done"


@pytest.mark.parametrize("problem,said", [
    (DownloadError("The download of part1 from github.com failed 5 times: no connection."), "no connection"),
    (RuntimeError("C:/private"), "Something went wrong (RuntimeError)")])
def test_a_failure_is_said_plainly_and_can_be_tried_again(world, problem, said):
    world.desktop.start()
    world.problem = problem
    world.desktop.install_model()
    failed = world.ended()
    assert failed["state"] == "failed" and said in failed["text"] and "private" not in failed["text"]
    assert world.line()["install"]["pack"] == "language"
    world.problem = None
    world.desktop.install_model()
    assert world.ended()["state"] == "done"


def test_too_little_free_space_is_said_before_anything_is_downloaded(world, monkeypatch):
    world.desktop.start()
    monkeypatch.setattr(installer, "MARGIN", 10**18)
    world.desktop.install_model()
    assert "Not enough free space" in world.ended()["text"] and world.asked == []


def test_a_model_that_does_not_start_is_not_called_ready(world):
    world.desktop.start()
    world.llm.broken = True
    world.desktop.install_model()
    now = world.ended()
    assert now["state"] == "failed" and "the engine did not start" in now["text"]


def test_on_a_computer_with_little_memory_it_says_that_it_is_off(world):
    world.desktop.start()
    world.llm.low = True
    world.desktop.install_model()
    assert "/llm on" in world.ended()["text"]


def test_the_typed_command_is_the_same_installation(world):
    world.desktop.start()
    asked = world.desktop.ask("/models install language")
    assert asked["choices"] == ["yes", "no"] and world.asked == []
    world.go.clear()
    assert "installing it now" in world.desktop.ask("yes")["text"]
    assert world.desktop.status()["model"]["state"] == "working" and world.desktop.coordinator.pending_confirmation() is None
    world.go.set()
    assert world.ended()["state"] == "done"


def test_closing_the_window_ends_an_installation_quickly(world):
    world.desktop.start()
    world.go.clear()
    world.desktop.install_model()
    began = time.monotonic()
    world.desktop.close(5)
    assert time.monotonic() - began < 5 and world.desktop.status()["model"]["state"] == "stopped"


def test_an_unexpected_error_ends_it_too(world, monkeypatch):
    world.desktop.start()

    def broken(*args):
        raise RuntimeError("C:/private")
    monkeypatch.setattr(world.desktop.coordinator, "install_pack", broken)
    world.desktop.install_model()
    now = world.ended()
    assert now["state"] == "failed" and "private" not in now["text"]


def test_only_known_models_are_installed(world):
    with pytest.raises(DesktopError):
        world.desktop.install_model("music")
