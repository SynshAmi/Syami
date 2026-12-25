"""D-129: one-step installs of the optional models. No real download: a local HTTP server serves small files, and
the catalog's real entries are used with tiny files in place of the real ones."""
import hashlib
import http.server
import io
import json
from pathlib import Path
import threading
import zipfile

import pytest

from syami.application.models.catalog import CATALOG_PATH
from syami.application.models.installer import (
    InstallPlan, InstallStep, PACKS, pack_name, part_url, plan_install, run_install, source_url)
from syami.application.models.manager import ModelManager, ModelManagerError
from syami.domain.model_catalog import parse_catalog
from syami.infrastructure.models.download import DownloadCancelled, DownloadError, download
from syami.infrastructure.models.store import ModelStore

PAYLOAD = bytes(range(256)) * 4096 * 3  # 3 MiB: more than one download chunk
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


class Server:
    """Serves PAYLOAD at /file with Range support; can drop the first response early, ignore Range, or 404."""

    def __init__(self):
        self.drop_first_after: int | None = None
        self.ignore_range = False
        self.missing = False
        self.redirect_to: str | None = None
        self.requests: list[str | None] = []
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002 (the parent's name)
                pass

            def do_GET(self):
                owner.requests.append(self.headers.get("Range"))
                if owner.missing:
                    self.send_error(404)
                    return
                if owner.redirect_to:  # as huggingface.co sends the weights to its CDN
                    self.send_response(302)
                    self.send_header("Location", owner.redirect_to)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                start = 0
                ranged = self.headers.get("Range")
                if ranged and not owner.ignore_range:
                    start = int(ranged.split("=")[1].split("-")[0])
                body = PAYLOAD[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if owner.drop_first_after is not None and len(owner.requests) == 1:
                    self.wfile.write(body[:owner.drop_first_after])
                    self.wfile.flush()
                    self.connection.close()  # a dropped connection mid-file
                    return
                self.wfile.write(body)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/file"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def server():
    s = Server()
    yield s
    s.close()


def no_sleep(_seconds):
    pass


# --- the downloader ------------------------------------------------------------------------------------------------

def test_a_download_is_verified_before_it_counts(server, tmp_path):
    target = download(server.url, tmp_path / "model.bin", sha256=DIGEST, size=len(PAYLOAD), sleep=no_sleep)
    assert target.read_bytes() == PAYLOAD and not (tmp_path / "model.bin.part").exists()


def test_a_dropped_connection_resumes_with_a_range_request(server, tmp_path):
    server.drop_first_after = 300_000
    seen = []
    download(server.url, tmp_path / "model.bin", sha256=DIGEST, size=len(PAYLOAD), sleep=no_sleep,
             progress=lambda done, total, name: seen.append(done))
    assert (tmp_path / "model.bin").read_bytes() == PAYLOAD
    assert server.requests[0] is None and server.requests[1].startswith("bytes=")  # continued, not restarted
    assert seen[-1] == len(PAYLOAD)


def test_a_server_that_ignores_the_range_is_started_over_cleanly(server, tmp_path):
    (tmp_path / "model.bin.part").write_bytes(PAYLOAD[:1000])
    server.ignore_range = True
    download(server.url, tmp_path / "model.bin", sha256=DIGEST, size=len(PAYLOAD), sleep=no_sleep)
    assert (tmp_path / "model.bin").read_bytes() == PAYLOAD


def test_a_checksum_mismatch_deletes_the_partial_file(server, tmp_path):
    with pytest.raises(DownloadError, match="checksum"):
        download(server.url, tmp_path / "model.bin", sha256="0" * 64, size=len(PAYLOAD), sleep=no_sleep)
    assert not (tmp_path / "model.bin").exists() and not (tmp_path / "model.bin.part").exists()


def test_cancelling_keeps_the_partial_file_for_the_next_run(server, tmp_path):
    cancel = threading.Event()

    def stop_after_first(done, total, name):
        cancel.set()
    with pytest.raises(DownloadCancelled):
        download(server.url, tmp_path / "model.bin", sha256=DIGEST, size=len(PAYLOAD), sleep=no_sleep, cancel=cancel,
                 progress=stop_after_first)
    assert (tmp_path / "model.bin.part").exists()
    download(server.url, tmp_path / "model.bin", sha256=DIGEST, size=len(PAYLOAD), sleep=no_sleep)
    assert (tmp_path / "model.bin").read_bytes() == PAYLOAD and server.requests[-1].startswith("bytes=")


def test_only_https_is_used_and_a_missing_file_fails_at_once(server, tmp_path):
    with pytest.raises(DownloadError, match="HTTPS"):
        download("http://example.com/model.bin", tmp_path / "m", sha256=DIGEST, sleep=no_sleep)
    server.missing = True
    with pytest.raises(DownloadError, match="404"):
        download(server.url, tmp_path / "m", sha256=DIGEST, sleep=no_sleep)
    assert len(server.requests) == 1  # not retried


# --- the installer -------------------------------------------------------------------------------------------------

def tiny_catalog(tmp_path):
    """The real catalog's entries, each with two tiny files instead of the real ones (contents known here)."""
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    contents = {}
    for model in data["models"]:
        files = []
        for number, original in enumerate(model["files"][:2]):
            body = f"{model['id']} file {number}".encode()
            contents[(model["id"], original["path"])] = body
            files.append({"path": original["path"], "size": len(body), "sha256": hashlib.sha256(body).hexdigest()})
        model["files"] = files
        if parts := model["source"].get("parts"):  # the language model's file, cut in two like the real one
            body = contents[(model["id"], files[0]["path"])]
            for part, piece in zip(parts, (body[:9], body[9:]), strict=True):
                part.update(size=len(piece), sha256=hashlib.sha256(piece).hexdigest())
                contents[(model["id"], part["name"])] = piece
    return parse_catalog(data), contents


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hf"))  # no real cache
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "ollama"))
    catalog, contents = tiny_catalog(tmp_path)
    return ModelManager(ModelStore(tmp_path / "data" / "models"), catalog), contents


def test_an_unreachable_redirect_names_that_host_and_each_retry_is_shown(server, tmp_path):
    """D-134: the failing host is the CDN the redirect went to, not the one asked; retries are visible."""
    server.redirect_to = "http://localhost:9/file"  # nothing listens on the discard port
    seen = []
    with pytest.raises(DownloadError) as failed:
        download(server.url, tmp_path / "m", sha256=DIGEST, size=len(PAYLOAD), sleep=no_sleep, attempts=3,
                 progress=lambda done, total, name: seen.append(name))
    assert "from localhost failed 3 times" in str(failed.value)
    assert [n for n in seen if "trouble reaching localhost" in n] == ["m: trouble reaching localhost, trying again (2 of 3)",
                                                                     "m: trouble reaching localhost, trying again (3 of 3)"]


def test_the_packs_and_their_words():
    assert PACKS["language"] == ("llama-cpp-b12774-cpu", "qwen3.5-4b-q4km") and PACKS["visual"] == ("clip-vit-b-32-laion2b",)
    assert PACKS["search"] == ("all-minilm-l6-v2",) and pack_name("search model") is None and pack_name("meaning") == "search"
    assert pack_name("LLM") == "language" and pack_name("vision") == "visual" and pack_name("music") is None


def test_the_download_sources_are_the_pinned_ones():
    from syami.application.models.catalog import load_catalog

    catalog = load_catalog()
    qwen, runtime = catalog.get("qwen3.5-4b-q4km"), catalog.get("llama-cpp-b12774-cpu")
    assert qwen is not None and runtime is not None
    parts, model = qwen.source["parts"], qwen.files[0]
    assert model.sha256 == "a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50" and model.size == 2648593216
    assert sum(part["size"] for part in parts) == model.size and all(part["size"] < 2**31 for part in parts)  # GitHub's limit
    assert [part_url(qwen, part["name"]) for part in parts] == [
        f"https://github.com/SynshAmi/Syami/releases/download/v1.0.0/Qwen3.5-4B-Q4_K_M.gguf.00{n}" for n in (1, 2)]
    notice = (Path(__file__).parents[2] / "docs/licences/Qwen3.5-4B-NOTICE.txt").read_text(encoding="utf-8")
    assert all(digest in notice for digest in (model.sha256, *(part["sha256"] for part in parts)))
    url, digest, size = source_url(runtime)
    assert url == "https://github.com/ggml-org/llama.cpp/releases/download/b12774/llama-b12774-bin-win-cpu-x64.zip"
    assert digest == "44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836" and size == 25_288_075  # GitHub's length for it, 2026-12-24


def test_the_plan_says_what_is_downloaded_and_the_space_needed(manager):
    mgr, _ = manager
    plan = plan_install(mgr, "language")
    assert [step.how for step in plan.steps] == ["download", "download"]
    assert plan.download_bytes > 0 and plan.needed_bytes > plan.download_bytes and plan.free_bytes > 0
    with pytest.raises(ModelManagerError):
        plan_install(mgr, "music")


def test_install_downloads_extracts_only_the_pinned_files_imports_and_cleans_up(manager, tmp_path):
    mgr, contents = manager
    runtime, model = (mgr.entry(e) for e in PACKS["language"])
    fetched = []

    def fake_fetch(url, destination, sha256, size, progress, cancel):
        fetched.append(url)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.suffix == ".zip":
            with zipfile.ZipFile(destination, "w") as bundle:
                for f in runtime.files:
                    bundle.writestr(f.path, contents[(runtime.id, f.path)])
                bundle.writestr("../outside.txt", "never written")
                bundle.writestr("extra.dll", "not in the catalog")
        else:
            destination.write_bytes(contents[(model.id, url.rsplit("/", 1)[1])])
        return destination
    plan = plan_install(mgr, "language")
    installed = run_install(mgr, plan, fetch=fake_fetch)
    assert [e.id for e in installed] == list(PACKS["language"]) and len(fetched) == 3  # the engine, two parts
    assert all(mgr.store.installed(e) is not None for e in (runtime, model))
    assert not (tmp_path / "data" / "outside.txt").exists() and not (tmp_path / "outside.txt").exists()
    downloads = tmp_path / "data" / "downloads"
    assert not downloads.exists() or not any(downloads.iterdir())  # staged copies removed
    assert plan_install(mgr, "language").nothing_to_do


def parts_of(manager):
    """The language model alone, its plan, and a fetch that serves its parts and records what was asked for."""
    mgr, contents = manager
    model = mgr.entry("qwen3.5-4b-q4km")
    plan = plan_install(mgr, "language")
    fetched = []

    def fetch(url, destination, sha256, size, progress, cancel):
        name = url.rsplit("/", 1)[1]
        fetched.append(name)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(contents[(model.id, name)])
        progress(size, size, name)
        return destination
    names = [part["name"] for part in model.source["parts"]]
    return mgr, model, InstallPlan("language", tuple(s for s in plan.steps if s.entry is model), plan.free_bytes), fetch, fetched, names


def test_the_language_models_parts_are_joined_with_one_progress_for_the_whole(manager, tmp_path):
    mgr, model, plan, fetch, fetched, names = parts_of(manager)
    seen = []
    run_install(mgr, plan, fetch=fetch, progress=lambda done, total, name: seen.append((done, total, name)))
    total = model.files[0].size
    assert fetched == names and seen[:2] == [(9, total, names[0]), (total, total, names[1])]
    assert mgr.store.quick_check(model) and not any((tmp_path / "data" / "downloads").iterdir())


@pytest.mark.parametrize("left", [b"", b"half of an earlier copy, longer than the first part"[:12]])
def test_an_interrupted_language_model_goes_on_after_the_last_complete_part(manager, tmp_path, left):
    mgr, model, plan, fetch, fetched, names = parts_of(manager)

    def cut_off(url, *args, **kwargs):
        if url.endswith(names[1]):
            raise DownloadError("interrupted")
        return fetch(url, *args, **kwargs)
    with pytest.raises(ModelManagerError, match="interrupted"):
        run_install(mgr, plan, fetch=cut_off)
    whole = tmp_path / "data" / "downloads" / f"{model.id}.gguf"
    assert whole.stat().st_size == 9
    if left:  # closed while the second part was being added
        with open(whole, "ab") as handle:
            handle.write(left[9:])
    fetched.clear()
    run_install(mgr, plan, fetch=fetch)
    assert fetched == names[1:] and mgr.store.quick_check(model)


def test_a_joined_language_model_that_is_wrong_is_deleted_and_the_next_run_starts_again(manager, tmp_path):
    mgr, model, plan, fetch, fetched, names = parts_of(manager)
    whole = tmp_path / "data" / "downloads" / f"{model.id}.gguf"
    whole.parent.mkdir(parents=True)
    whole.write_bytes(b"x" * model.files[0].size)  # the right size, the wrong bytes
    with pytest.raises(ModelManagerError, match="checksum"):
        run_install(mgr, plan, fetch=fetch)
    assert not whole.exists() and mgr.store.installed(model) is None and fetched == []
    run_install(mgr, plan, fetch=fetch)
    assert fetched == names and mgr.store.quick_check(model)


def test_the_search_model_is_fetched_file_by_file_from_its_pinned_revision_and_resumes(manager):
    """D-134: each pinned file through Syami's own downloader (timeouts, retries, resume, SHA-256), not the Hugging
    Face client; files already complete in the staging folder are not fetched again."""
    mgr, contents = manager
    entry = mgr.entry("all-minilm-l6-v2")
    fetched = []

    def fake_fetch(url, destination, sha256, size, progress, cancel):
        fetched.append(url)
        if len(fetched) == 2 and not any("again" in u for u in fetched):
            fetched.append("again")
            raise DownloadError("interrupted")
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(contents[(entry.id, url.rsplit(f"/{entry.source['revision']}/", 1)[1])])
        return destination
    with pytest.raises(ModelManagerError, match="interrupted"):
        run_install(mgr, plan_install(mgr, "search"), fetch=fake_fetch)
    first = fetched[0]
    assert first == f"https://huggingface.co/{entry.source['repository']}/resolve/{entry.source['revision']}/{entry.files[0].path}"
    fetched.clear()
    installed = run_install(mgr, plan_install(mgr, "search"), fetch=fake_fetch)
    assert [e.id for e in installed] == ["all-minilm-l6-v2"] and first not in fetched  # the finished file was kept
    assert mgr.store.installed(entry) is not None


def test_a_copy_already_on_this_computer_is_used_instead_of_downloading(manager, tmp_path):
    mgr, contents = manager
    entry = mgr.entry("clip-vit-b-32-laion2b")
    snapshot = (tmp_path / "hf" / ("models--" + entry.source["repository"].replace("/", "--")) / "snapshots"
                / entry.source["revision"])
    snapshot.mkdir(parents=True)
    for f in entry.files:
        (snapshot / f.path).write_bytes(contents[(entry.id, f.path)])
    plan = plan_install(mgr, "visual")
    assert [step.how for step in plan.steps] == ["local"] and plan.download_bytes == 0

    def no_fetch(*_a, **_k):
        raise AssertionError("downloaded although a local copy exists")
    run_install(mgr, plan, fetch=no_fetch, hugging_face=no_fetch)
    assert mgr.store.installed(entry) is not None


def test_too_little_free_space_stops_before_anything_starts(manager):
    mgr, _ = manager
    plan = plan_install(mgr, "language")
    tight = InstallPlan(plan.pack, plan.steps, free_bytes=1)

    def no_fetch(*_a, **_k):
        raise AssertionError("started without space")
    with pytest.raises(ModelManagerError, match="free space"):
        run_install(mgr, tight, fetch=no_fetch)


def test_a_failed_download_is_reported_plainly_and_nothing_is_installed(manager):
    mgr, _ = manager

    def broken(url, destination, **_k):
        raise DownloadError("The download of x was interrupted (URLError). Check the network and run the install "
                            "again: it continues where it stopped.")
    with pytest.raises(ModelManagerError, match="continues where it stopped"):
        run_install(mgr, plan_install(mgr, "language"), fetch=broken)
    assert all(mgr.store.installed(mgr.entry(e)) is None for e in PACKS["language"])


# --- in a session: /models install ---------------------------------------------------------------------------------

def test_models_install_previews_asks_and_reports_the_health_check(tmp_path, monkeypatch, syami_home):
    from syami.application.models import installer
    from syami.application.session.coordinator import (
        InstallPreview, Message, ModelsInstalled, SessionCoordinator)
    from syami.interface.console import make_console
    from syami.interface.render import render

    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hf"))
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "ollama"))
    ran = []
    monkeypatch.setattr(installer, "run_install", lambda manager, plan, progress=None, cancel=None:
                        ran.append(plan.pack) or [manager.entry(e) for e in PACKS[plan.pack]])
    session = SessionCoordinator(syami_home / "syami.db", background=False, store=None, embedder=object())
    session.start()
    monkeypatch.setattr(session, "_health", lambda pack: (True, ""))

    def turn(text):
        request = session.route(text)
        assert request is not None
        return session.handle(request)
    preview = turn("/models install language")
    assert isinstance(preview, InstallPreview) and session.pending_confirmation() == "install"
    approval = session.route("yes")
    assert approval is not None and session.is_cancellable(approval)  # a long operation: progress, Ctrl+C stops it
    buffer = io.StringIO()
    render(make_console(file=buffer, width=120, color_system=None), preview)
    text = buffer.getvalue()
    assert "Install the local language model?" in text and "Download: about" in text and "Type yes" in text
    done = turn("yes")
    assert isinstance(done, ModelsInstalled) and done.healthy and ran == ["language"]
    buffer = io.StringIO()
    render(make_console(file=buffer, width=120, color_system=None), done)
    assert "Installed the local language model." in buffer.getvalue() and "ready to use" in buffer.getvalue()
    wrong = turn("/models install music")
    assert isinstance(wrong, Message) and wrong.error
    session.shutdown(timeout=10)
