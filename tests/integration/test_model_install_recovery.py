"""Installing the language model when something is already here, missing, damaged or failing. The real installer,
store and downloader against a local web server; the real catalog's entries with small files in place of the real ones."""
import hashlib
import http.server
import io
import json
import logging
import os
from pathlib import Path
import shutil
import socket
import ssl
import threading
from urllib.error import URLError
import zipfile

import pytest

from syami.application.llm.runtime import missing_pieces, store_installation
from syami.application.models import installer
from syami.application.models.catalog import CATALOG_PATH
from syami.application.models.installer import InstallIncomplete, PACKS, plan_install, run_install
from syami.application.models.manager import ModelManager
from syami.domain.model_catalog import parse_catalog
from syami.infrastructure.models import store as store_module
from syami.infrastructure.models.download import DownloadError, download, failure_reason
from syami.infrastructure.models.store import ModelStore

RUNTIME, WEIGHTS = PACKS["language"]


class Files:
    """A web server for the two downloads. `down` names answer 503; `asked` lists what was requested."""

    def __init__(self):
        self.bodies: dict[str, bytes] = {}
        self.down: set[str] = set()
        self.asked: list[str] = []
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                pass

            def do_GET(self):
                name = self.path.strip("/")
                owner.asked.append(name)
                if name in owner.down:
                    self.send_error(503)
                    return
                body, ranged = owner.bodies[name], self.headers.get("Range")
                start = int(ranged.split("=")[1].split("-")[0]) if ranged else 0
                if start >= len(body):
                    self.send_error(416)
                    return
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body) - start))
                self.end_headers()
                self.wfile.write(body[start:])

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()


class World:
    def __init__(self, tmp_path, monkeypatch):
        self.home, self.ollama, self.hf = tmp_path / "data", tmp_path / "ollama", tmp_path / "hf"
        monkeypatch.setenv("OLLAMA_MODELS", str(self.ollama))
        monkeypatch.setenv("HF_HUB_CACHE", str(self.hf))
        self.server = Files()
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        self.contents: dict[tuple[str, str], bytes] = {}
        for model in data["models"]:
            if model["id"] == RUNTIME:
                model["files"] = [f for f in model["files"] if f["path"] in ("llama-server.exe", "llama.dll")]
                assert len(model["files"]) == 2
            for f in model["files"]:
                body = f"{model['id']} {f['path']} ".encode() * 2000
                self.contents[(model["id"], f["path"])] = body
                f["size"], f["sha256"] = len(body), hashlib.sha256(body).hexdigest()
            if model["id"] == RUNTIME:
                packed = io.BytesIO()
                with zipfile.ZipFile(packed, "w") as bundle:
                    for f in model["files"]:
                        bundle.writestr(f["path"], self.contents[(RUNTIME, f["path"])])
                self.server.bodies["runtime"] = packed.getvalue()
                model["source"]["archive_sha256"] = hashlib.sha256(packed.getvalue()).hexdigest()
                model["source"]["archive_size"] = len(packed.getvalue())
            if model["id"] == WEIGHTS:  # one file, published in two parts
                body = self.contents[(WEIGHTS, model["files"][0]["path"])]
                for part, piece in zip(model["source"]["parts"], (body[:30_000], body[30_000:]), strict=True):
                    part["size"], part["sha256"] = len(piece), hashlib.sha256(piece).hexdigest()
                    self.server.bodies[part["name"]] = piece
        self.catalog = parse_catalog(data)
        self.manager = ModelManager(ModelStore(self.home / "models"), self.catalog)
        self.runtime, self.weights = self.manager.entry(RUNTIME), self.manager.entry(WEIGHTS)
        self.model_bytes = self.contents[(WEIGHTS, self.weights.files[0].path)]
        self.server.bodies["weights"] = self.model_bytes
        real = installer.source_url
        monkeypatch.setattr(installer, "source_url", lambda entry: (self.server.url + "runtime", *real(entry)[1:]))
        monkeypatch.setattr(installer, "part_url", lambda entry, name: self.server.url + name)

    def blob(self, body=None) -> Path:
        path = self.ollama / "blobs" / f"sha256-{self.weights.files[0].sha256}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.model_bytes if body is None else body)
        return path

    def install(self, cancel=None, progress=None):
        """What was asked of the network, and the InstallIncomplete if there was one."""
        self.server.asked.clear()
        failure = None
        try:
            run_install(self.manager, plan_install(self.manager, "language"), progress, cancel,
                        fetch=lambda *a, **k: download(*a, **k, sleep=lambda _s: None))
        except InstallIncomplete as error:
            failure = error
        asked, parts = list(self.server.asked), [part["name"] for part in self.weights.source["parts"]]
        if parts[0] in asked:  # both parts, in order, once each: the weights were downloaded
            assert [name for name in asked if name in parts] == parts
            asked = ["weights" if name == parts[0] else name for name in asked if name != parts[1]]
        return asked, failure

    def ready(self) -> bool:
        return store_installation(self.manager.store, self.catalog) is not None

    def weights_path(self) -> Path:
        return self.manager.store.model_dir(self.weights) / self.weights.files[0].path


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = World(tmp_path, monkeypatch)
    yield w
    w.server.httpd.shutdown()


def fingerprint(path: Path):
    stat = path.stat()
    return path.read_bytes(), stat.st_mtime_ns, stat.st_size, stat.st_ino


def test_the_reported_case_ollama_has_the_weights_and_the_engine_download_fails(world):
    """v1.0.0's log: the weights were on the computer, the engine's download failed, and nothing was installed."""
    blob = world.blob()
    before = fingerprint(blob)
    world.server.down = {"runtime"}
    asked, failure = world.install()
    assert set(asked) == {"runtime"} and failure is not None
    assert [e.id for e in failure.installed] == [WEIGHTS] and [e.id for e, _ in failure.failed] == [RUNTIME]
    assert "503" in failure.failed[0][1] and "127.0.0.1" in failure.failed[0][1]
    assert not world.ready() and missing_pieces(world.manager.store, world.catalog) == (world.runtime.name,)
    world.server.down = set()  # later, with the network back: only the engine
    asked, failure = world.install()
    assert asked == ["runtime"] and failure is None and world.ready()
    assert missing_pieces(world.manager.store, world.catalog) == ()
    assert fingerprint(blob) == before


def test_ollamas_file_is_shared_not_copied_and_removing_syamis_leaves_it(world):
    blob = world.blob()
    before = fingerprint(blob)
    plan = plan_install(world.manager, "language")
    step = next(s for s in plan.steps if s.entry.id == WEIGHTS)
    assert step.shared and step.store_bytes == 0 and step.download_bytes == 0
    world.install()
    assert os.path.samefile(blob, world.weights_path())  # one file on disk, two names
    installed = world.manager.store.installed(world.weights)
    assert installed is not None and installed.source_kind == "shared"
    assert world.manager.store.verify(world.weights).ok
    world.manager.remove(WEIGHTS)
    assert not world.weights_path().exists() and fingerprint(blob) == before
    world.install()
    blob.unlink()  # Ollama removes the model: Syami's stays
    assert world.manager.store.verify(world.weights).ok and world.ready()


def test_without_hard_links_the_file_is_copied(world, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OSError(1, "not supported on this drive")
    monkeypatch.setattr(store_module.os, "link", refuse)
    blob = world.blob()
    asked, failure = world.install()
    assert asked == ["runtime"] and failure is None and world.ready()
    assert not os.path.samefile(blob, world.weights_path()) and world.weights_path().read_bytes() == blob.read_bytes()


def test_copying_instead_of_sharing_still_checks_the_space(world, monkeypatch):
    monkeypatch.setattr(store_module.os, "link", lambda *_a, **_k: (_ for _ in ()).throw(OSError(1, "no")))
    monkeypatch.setattr(store_module.ModelStore, "check_space", lambda self, entry: (_ for _ in ()).throw(
        store_module.ModelStoreError("Not enough disk space")))
    source = world.blob()
    with pytest.raises(store_module.ModelStoreError, match="space"):
        world.manager.store.import_model(world.weights, source, link=True)
    assert not [p for p in world.manager.store.root.iterdir() if p.is_dir()]


@pytest.mark.parametrize("damage", ["same size", "cut short"])
def test_a_damaged_ollama_file_is_left_alone_and_the_model_downloaded(world, damage):
    body = world.model_bytes
    blob = world.blob(b"X" + body[1:] if damage == "same size" else body[:100])
    before = fingerprint(blob)
    asked, failure = world.install()
    assert sorted(asked) == ["runtime", "weights"] and failure is None and world.ready()
    assert fingerprint(blob) == before and world.weights_path().read_bytes() == body


@pytest.mark.parametrize("place", ["blobs", "snapshots"])
def test_the_hugging_face_cache_is_used_after_ollama(world, place):
    name = world.weights.files[0].sha256 if place == "blobs" else "abc/some-model.gguf"
    cached = world.hf / "models--someone--some-model" / place / name
    cached.parent.mkdir(parents=True)
    cached.write_bytes(world.model_bytes)
    before = fingerprint(cached)
    blob = world.blob(b"X" + world.model_bytes[1:])
    assert plan_install(world.manager, "language").steps[1].source == blob
    blob.unlink()
    asked, failure = world.install()
    assert asked == ["runtime"] and failure is None and fingerprint(cached) == before
    assert not os.path.samefile(cached, world.weights_path())


@pytest.mark.parametrize("damage", ["engine file lost", "weights cut short", "weights changed"])
def test_a_damaged_install_is_not_ready_and_only_that_piece_is_repaired(world, damage):
    world.install()
    assert world.ready()
    if damage == "engine file lost":
        (world.manager.store.model_dir(world.runtime) / "llama-server.exe").unlink()
    else:
        body = world.model_bytes
        world.weights_path().write_bytes(body[:50] if damage == "weights cut short" else b"X" + body[1:])
    if damage == "weights changed":  # the same size: only a verification can tell
        assert not world.manager.store.verify(world.weights).ok
    broken = "runtime" if damage == "engine file lost" else "weights"
    assert not world.ready()
    assert [i.entry.id for i in world.manager.models() if i.installed and not i.usable] == [
        RUNTIME if broken == "runtime" else WEIGHTS]
    asked, failure = world.install()
    assert asked == [broken] and failure is None and world.ready()
    assert world.manager.store.verify(world.runtime).ok and world.manager.store.verify(world.weights).ok


@pytest.mark.parametrize("manifest", [None, "{ cut off", '{"schema": 1, "models": {}}'])
def test_files_in_the_store_without_a_record_are_checked_and_kept(world, manifest):
    world.install()
    path = world.manager.store.root / "manifest.json"
    path.unlink() if manifest is None else path.write_text(manifest, encoding="utf-8")
    assert not world.ready()
    asked, failure = world.install()
    assert asked == [] and failure is None and world.ready()


def test_damaged_files_without_a_record_are_replaced(world):
    world.install()
    (world.manager.store.root / "manifest.json").unlink()
    world.weights_path().write_bytes(b"X" + world.model_bytes[1:])
    asked, failure = world.install()
    assert asked == ["weights"] and failure is None and world.manager.store.verify(world.weights).ok


def test_a_finished_download_whose_import_was_stopped_is_not_downloaded_again(world, monkeypatch):
    cancel, real = threading.Event(), store_module.ModelStore.import_model

    def stop_at_the_weights(self, entry, *args, **kwargs):
        if entry.id == WEIGHTS:
            cancel.set()
        return real(self, entry, *args, **kwargs)
    monkeypatch.setattr(store_module.ModelStore, "import_model", stop_at_the_weights)
    asked, failure = world.install(cancel)
    assert sorted(asked) == ["runtime", "weights"] and failure is not None and failure.cancelled
    assert [e.id for e in failure.installed] == [RUNTIME] and not world.ready()
    monkeypatch.setattr(store_module.ModelStore, "import_model", real)
    asked, failure = world.install()
    assert asked == [] and failure is None and world.ready()
    assert not any((world.home / "downloads").iterdir())


def test_stopping_starts_nothing_else(world):
    cancel = threading.Event()
    cancel.set()
    asked, failure = world.install(cancel)
    assert asked == ["runtime"] and failure is not None and failure.cancelled and failure.installed == []
    assert [reason for _, reason in failure.failed][1] == "Not started."


def test_a_partial_download_the_server_cannot_continue_does_not_fail_for_ever(world, tmp_path):
    body, target = world.model_bytes, tmp_path / "d" / "f.bin"
    target.parent.mkdir()
    digest = hashlib.sha256(body).hexdigest()
    part = target.with_name("f.bin.part")
    part.write_bytes(body)  # complete, but of unknown size: the server answers 416
    download(world.server.url + "weights", target, sha256=digest, sleep=lambda _s: None)
    assert target.read_bytes() == body
    target.write_bytes(b"something else")  # a wrong file under the final name is replaced
    download(world.server.url + "weights", target, sha256=digest, size=len(body), sleep=lambda _s: None)
    assert target.read_bytes() == body


# --- saying why -----------------------------------------------------------------------------------------------------

def test_the_real_reason_is_shown_and_logged_without_local_paths(world, tmp_path, caplog):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    with caplog.at_level(logging.WARNING), pytest.raises(DownloadError) as failed:
        download(f"http://localhost:{port}/x", tmp_path / "engine.zip", sha256="0" * 64, size=5, attempts=2,
                 timeout=5, sleep=lambda _s: None)
    text = str(failed.value)
    assert "refused" in text and "ConnectionRefusedError" in text and "URLError" not in text
    assert caplog.text.count("engine.zip from localhost failed") == 2 and "ConnectionRefusedError" in caplog.text
    assert str(tmp_path) not in caplog.text + text


@pytest.mark.parametrize("cause, said", [
    (socket.gaierror(11001, "getaddrinfo failed"), "couldn't be looked up"),
    (TimeoutError("timed out"), "didn't answer in time"),
    (ConnectionResetError(10054, "reset"), "cut off"),
    (PermissionError(13, "blocked"), "blocked the connection"),
    (ssl.SSLCertVerificationError(1, "certificate verify failed"), "certificate couldn't be verified"),
    (ssl.SSLError(1, "handshake"), "secure connection"),
])
def test_each_kind_of_failure_is_told_apart(cause, said):
    reason = failure_reason(URLError(cause))
    assert said in reason and type(cause).__name__ in reason


def test_certificates_are_checked_against_certifi(monkeypatch):
    """D-076: an untrusted certificate is refused, and Python's Windows trust is not consulted."""
    import certifi

    from syami.infrastructure.models import download as module

    loaded = []
    real = ssl.create_default_context
    monkeypatch.setattr(module.ssl, "create_default_context", lambda **k: loaded.append(k) or real(**k))
    module._trust.cache_clear()
    context = module._trust()
    assert loaded == [{"cafile": certifi.where()}]
    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname
    module._trust.cache_clear()


def test_a_full_disk_is_not_called_a_network_problem(world, tmp_path, monkeypatch):
    import builtins

    real = builtins.open

    def full(file, mode="r", *args, **kwargs):
        if str(file).endswith(".part") and "b" in mode and mode != "rb":
            raise OSError(28, "No space left on device", str(file))
        return real(file, mode, *args, **kwargs)
    monkeypatch.setattr(builtins, "open", full)
    with pytest.raises(DownloadError, match="disk is full") as failed:
        download(world.server.url + "weights", tmp_path / "m.gguf", sha256="0" * 64, sleep=lambda _s: None)
    assert world.server.asked == ["weights"] and str(tmp_path) not in str(failed.value)


# --- what the user sees ---------------------------------------------------------------------------------------------

def test_a_partial_install_is_never_called_installed(world, monkeypatch, syami_home):
    from syami.application.session.coordinator import ModelsInstalled, SessionCoordinator
    from syami.interface.console import make_console
    from syami.interface.render import render

    world.blob()
    world.server.down = {"runtime"}
    session = SessionCoordinator(syami_home / "syami.db", background=False, store=None, embedder=object())
    session.start()
    session._models = world.manager
    monkeypatch.setattr(session, "_health", lambda pack: pytest.fail("checked although a piece is missing"))

    def turn(text):
        request = session.route(text)
        assert request is not None
        outcome = session.handle(request)
        buffer = io.StringIO()
        render(make_console(file=buffer, width=200, color_system=None), outcome)
        return outcome, buffer.getvalue()
    _, preview = turn("/models install language")
    assert "will be shared, taking no more space" in preview and "only read" in preview
    original = installer.download
    monkeypatch.setattr(installer.run_install, "__kwdefaults__", {
        **(installer.run_install.__kwdefaults__ or {}), "fetch": lambda *a, **k: original(*a, **k, sleep=lambda _s: None)})
    outcome, text = turn("yes")
    assert isinstance(outcome, ModelsInstalled) and outcome.failed and outcome.healthy is None
    assert "Not ready" in text and f"{world.weights.name}: installed and checked" in text
    assert f"{world.runtime.name}: not installed" in text and "503" in text and "ready to use" not in text
    session.shutdown(timeout=10)


def test_a_window_does_not_remove_an_import_that_is_running(world):
    folder = world.manager.store.root / ".staging-model-1"
    stale = world.manager.store.root / ".staging-model-2"
    for f in (folder, stale):
        f.mkdir(parents=True)
        (f / "model.gguf").write_bytes(b"part")
    with open(folder / "model.gguf", "ab"):
        assert world.manager.store.clean_staging() == 1
        assert (folder / "model.gguf").exists() and not stale.exists()
    assert world.manager.store.clean_staging() == 1 and not folder.exists()
    shutil.rmtree(world.manager.store.root)
