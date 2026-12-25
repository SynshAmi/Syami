"""Local model import with SHA-256 verification (M2 chunk 4; D-065, D-089): nothing unverified is ever
installed, nothing half-done is left, the source is never changed, and no network is used."""
import hashlib
import os
import shutil
import socket
import threading

import pytest

from syami.application.models.manager import ModelManager, ModelManagerError, known_local_copy
from syami.application.session.coordinator import (
    ImportPreview,
    Message,
    ModelImported,
    ModelRemoved,
    ModelsOutcome,
    ModelVerified,
    RemovePreview,
    SessionCoordinator,
)
from syami.domain.model_catalog import parse_catalog
from syami.infrastructure.models import store as store_module
from syami.infrastructure.models.store import ImportCancelled, ModelStore, ModelStoreError

FILES = {"weights.bin": os.urandom(3 * 1024 * 1024 + 7), "cfg/config.json": b'{"a": 1}'}


def entry_data(files, entry_id="tiny-embed", capability="embedding", **source):
    return {"id": entry_id, "capability": capability, "name": entry_id.title(), "model_id": f"{entry_id}-id",
            "revision": "rev1", "licence": "MIT", "runtime": "test", "source": source,
            "files": [{"path": p, "size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for p, b in files.items()]}


@pytest.fixture
def catalog():
    single = {"model.gguf": os.urandom(1024 * 1024)}
    return parse_catalog({"schema": 1, "models": [
        entry_data(FILES), entry_data(single, "tiny-chat", "conversation", local_locations=["ollama_store"])]})


@pytest.fixture
def source(tmp_path):
    folder = tmp_path / "source"
    for path, data in FILES.items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_bytes(data)
    return folder


@pytest.fixture
def store(tmp_path):
    return ModelStore(tmp_path / "home" / "models")


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("network used")
    monkeypatch.setattr(socket.socket, "connect", refuse)


def leftovers(store):
    return [p.name for p in store.root.iterdir() if p.name.startswith(".staging-")] if store.root.exists() else []


def test_a_verified_import_installs_records_and_locates_the_model(store, catalog, source, no_network):
    entry = catalog.get("tiny-embed")
    before = {p: (source / p).read_bytes() for p in FILES}
    seen = []
    installed = store.import_model(entry, source, progress=lambda done, total, name: seen.append((done, total)))
    assert installed.path == store.model_dir(entry) and installed.source_kind == "local_import"
    for path, data in FILES.items():
        assert (installed.path / path).read_bytes() == data
        assert (source / path).read_bytes() == before[path]  # the source is untouched
    assert seen[-1] == (entry.total_size, entry.total_size)
    assert store.location_for("tiny-embed-id") == installed.path and store.quick_check(entry)
    assert store.verify(entry).ok and leftovers(store) == []
    assert store.import_model(entry, source).path == installed.path  # already installed and verified: kept


def test_a_hash_mismatch_installs_nothing_and_leaves_nothing(store, catalog, source):
    entry = catalog.get("tiny-embed")
    data = bytearray(FILES["weights.bin"])
    data[1000] ^= 0xFF  # same size, different bytes
    (source / "weights.bin").write_bytes(bytes(data))
    with pytest.raises(ModelStoreError, match="does not match the catalog's SHA-256"):
        store.import_model(entry, source)
    assert store.installed(entry) is None and store.location_for("tiny-embed-id") is None
    assert leftovers(store) == [] and not store.model_dir(entry).exists()


def test_wrong_sizes_and_missing_files_are_refused_before_copying(store, catalog, source):
    entry = catalog.get("tiny-embed")
    (source / "cfg" / "config.json").write_bytes(b"{}")
    with pytest.raises(ModelStoreError, match="catalog expects"):
        store.import_model(entry, source)
    (source / "cfg" / "config.json").unlink()
    with pytest.raises(ModelStoreError, match="Not found in that folder: cfg/config.json"):
        store.import_model(entry, source)
    with pytest.raises(ModelStoreError, match="has 2 files"):
        store.import_model(entry, source / "weights.bin")
    with pytest.raises(ModelStoreError, match="does not exist"):
        store.import_model(entry, source / "nowhere")
    assert not store.root.exists() or leftovers(store) == []


def test_a_single_file_model_is_matched_by_content_under_any_name(store, catalog, tmp_path):
    entry = catalog.get("tiny-chat")
    blob = tmp_path / f"sha256-{entry.files[0].sha256}"  # as Ollama names it
    blob.write_bytes(b"\0" * entry.files[0].size)
    with pytest.raises(ModelStoreError):  # right size, wrong bytes
        store.import_model(entry, blob)


def test_cancelling_removes_the_partial_copy(store, catalog, source, monkeypatch):
    entry = catalog.get("tiny-embed")
    monkeypatch.setattr(store_module, "CHUNK", 1024 * 1024)
    cancel = threading.Event()

    def progress(done, total, name):
        if done >= 1024 * 1024:
            cancel.set()

    with pytest.raises(ImportCancelled):
        store.import_model(entry, source, progress=progress, cancel=cancel)
    assert store.installed(entry) is None and leftovers(store) == []


def test_not_enough_disk_space_is_refused(store, catalog, source, monkeypatch):
    usage = shutil.disk_usage(source)
    monkeypatch.setattr(store_module.shutil, "disk_usage", lambda path: usage._replace(free=1000))
    with pytest.raises(ModelStoreError, match="Not enough disk space"):
        store.import_model(catalog.get("tiny-embed"), source)


def test_verify_catches_corruption_and_remove_deletes_only_syamis_copy(store, catalog, source):
    entry = catalog.get("tiny-embed")
    installed = store.import_model(entry, source)
    target = installed.path / "weights.bin"
    data = bytearray(target.read_bytes())
    data[0] ^= 1
    target.write_bytes(bytes(data))
    assert store.verify(entry).problems == ("weights.bin: hash",)
    (installed.path / "cfg" / "config.json").unlink()
    assert store.location_for("tiny-embed-id") is None  # an incomplete copy is never loaded
    assert store.remove(entry) and store.installed(entry) is None and not (store.root / entry.id).exists()
    assert (source / "weights.bin").exists()
    assert not store.remove(entry)


def test_interrupted_imports_are_cleaned_up(store):
    (store.root / ".staging-x-1234").mkdir(parents=True)
    (store.root / ".staging-x-1234" / "part").write_bytes(b"x")
    assert store.clean_staging() == 1 and leftovers(store) == []


def test_known_local_copies_are_found_in_the_hugging_face_cache_and_ollamas_store(tmp_path, monkeypatch, catalog):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hf"))
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "ollama"))
    hf_entry = parse_catalog({"schema": 1, "models": [entry_data(FILES, "hf-model", local_locations=["huggingface_cache"],
                                                                  repository="org/name", revision="abc")]}).entries[0]
    assert known_local_copy(hf_entry) is None
    snapshot = tmp_path / "hf" / "models--org--name" / "snapshots" / "abc"
    snapshot.mkdir(parents=True)
    (snapshot / "weights.bin").write_bytes(FILES["weights.bin"])
    assert known_local_copy(hf_entry) is None  # D-134: a partial cache (a failed download) is not a copy
    (snapshot / "cfg").mkdir()
    (snapshot / "cfg" / "config.json").write_bytes(FILES["cfg/config.json"])
    assert known_local_copy(hf_entry) == snapshot
    chat = catalog.get("tiny-chat")
    blob = tmp_path / "ollama" / "blobs" / f"sha256-{chat.files[0].sha256}"
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"x")
    assert known_local_copy(chat) is None  # cut short: the size is checked too
    blob.write_bytes(b"x" * chat.files[0].size)
    assert known_local_copy(chat) == blob


# --- the session's /models flow -----------------------------------------------------------------------

def turn(session, text):
    return session.handle(session.route(text))


def test_models_import_asks_first_and_only_an_explicit_yes_imports(tmp_path, syami_home, catalog, source):
    session = SessionCoordinator(syami_home / "syami.db", background=False)
    session.start()
    session._models = ModelManager(ModelStore(syami_home / "models"), catalog)
    listed = turn(session, "/models")
    assert isinstance(listed, ModelsOutcome) and [i.installed for i in listed.models] == [None, None]

    preview = turn(session, f"/models import tiny-embed {source}")
    assert isinstance(preview, ImportPreview) and session.pending_confirmation() == "import"
    assert turn(session, "no") == Message("not_done") and session.pending_confirmation() is None

    turn(session, f"/models import tiny-embed {source}")
    turn(session, "kalman notes")  # any other request drops the pending import
    yes = session.route("yes")
    # A bare yes is never a search (M4); with nothing pending it approves nothing.
    assert session.pending_confirmation() is None and yes is not None and yes.kind.value == "approve"
    assert session.handle(yes) == Message("nothing_to_confirm", error=True)

    turn(session, f"/models import tiny-embed {source}")
    imported = turn(session, "yes")
    assert isinstance(imported, ModelImported) and imported.installed.path.is_dir()
    assert isinstance(turn(session, "/models verify tiny-embed"), ModelVerified)
    assert turn(session, "/models import nothing-like-this").code == "model_error"
    assert turn(session, "/models import tiny-chat").data["reason"].startswith("I didn't find a local copy")

    assert isinstance(turn(session, "/models remove tiny-embed"), RemovePreview)
    assert isinstance(turn(session, "haan"), ModelRemoved)
    after = session.route("yes")
    assert after is not None and after.kind.value == "approve"  # nothing pending: "yes" approves nothing (M4)
    assert session.handle(after) == Message("nothing_to_confirm", error=True)
    assert turn(session, "/models remove tiny-embed").code == "model_error"


def test_the_real_embedding_model_loads_from_syamis_verified_copy(syami_home):
    from syami.infrastructure.embedding.embedder import SentenceTransformerEmbedder

    manager = ModelManager()
    entry = manager.entry("all-minilm-l6-v2")
    if known_local_copy(entry) is None:
        pytest.skip("no local copy of all-MiniLM-L6-v2 to import on this machine")
    cached = SentenceTransformerEmbedder()
    reference = cached.embed_query("kalman filters estimate hidden state")
    assert cached.source == "cache"
    manager.run_import(manager.plan_import("all-minilm-l6-v2"))
    stored = SentenceTransformerEmbedder()
    assert stored.embed_query("kalman filters estimate hidden state") == reference
    assert stored.source == "store" and stored.model_id == "all-MiniLM-L6-v2"


def test_cli_models(syami_home, capsys):
    from syami.interface import cli

    assert cli.main(["models"]) == 0 and "Search by meaning" in capsys.readouterr().out
    assert cli.main(["models", "details"]) == 0 and "all-minilm-l6-v2" in capsys.readouterr().out
    assert cli.main(["models", "import", "no-such-model"]) == 1
    if known_local_copy(ModelManager().entry("all-minilm-l6-v2")) is not None:
        assert cli.main(["models", "import", "all-minilm-l6-v2"]) == 1  # no --yes: not done
        assert "add --yes" in capsys.readouterr().out


# --- one meaning of "installed" for setup, the terminal and the window -------------------------------------------------

def _info(entry_id, capability, installed=False, copy=None, usable=True):
    from types import SimpleNamespace

    from syami.application.models.manager import ModelInfo

    return ModelInfo(SimpleNamespace(id=entry_id, capability=capability), object() if installed else None, copy, usable)


@pytest.mark.parametrize("installed, copy, usable, capability, state", [
    (True, None, True, "embedding", "installed"), (True, "x", False, "embedding", "damaged"),
    (False, "x", True, "embedding", "shared"), (False, "x", True, "vision", "shared"),
    (False, "x", True, "conversation", "found"), (False, None, True, "embedding", "missing")])
def test_a_models_state_says_whether_it_works_not_only_whether_syami_stored_it(installed, copy, usable, capability, state):
    info = _info("some-model", capability, installed, copy, usable)
    assert info.state == state and info.works == (state in ("installed", "shared"))


@pytest.mark.parametrize("weights, cpu, vulkan, state, runs_on", [
    (True, True, False, "installed", "processor"), (True, False, True, "installed", "graphics card and processor"),
    (True, True, True, "installed", "graphics card and processor"), (True, False, False, "incomplete", ""),
    (False, True, False, "incomplete", "processor"), (False, False, False, "missing", "")])
def test_the_language_model_is_one_thing_whichever_engine_runs_it(weights, cpu, vulkan, state, runs_on):
    from syami.application.models.installer import PACKS, components

    engine, model = PACKS["language"]
    if "llama" not in engine:
        engine, model = model, engine
    found = components([_info(model, "conversation", weights), _info(engine, "runtime", cpu),
                        _info(engine.replace("cpu", "vulkan"), "runtime", vulkan)])
    assert [(c.pack, c.state, c.runs_on) for c in found] == [("language", state, runs_on)]


def test_a_model_from_the_shared_cache_is_reported_as_working_and_setup_still_wants_its_own(syami_home, capsys):
    """The bug: setup took another program's copy for an installed model, `/models` called the working model not
    installed, and the window said both at once."""
    from syami.application.session.coordinator import ModelsOutcome
    from syami.infrastructure.embedding import __main__ as check
    from syami.interface.desktop.present import words

    manager = ModelManager()
    if known_local_copy(manager.entry("all-minilm-l6-v2")) is None:
        pytest.skip("the model is not in this computer's Hugging Face cache")
    assert next(i for i in manager.models() if i.entry.id == "all-minilm-l6-v2").state == "shared"
    assert "ready" in words(ModelsOutcome(tuple(manager.models()))).split("\n")[0]
    assert "in use" in words(ModelsOutcome(tuple(manager.models()), True))
    assert check.main(["--check"]) == 0 and check.main(["--check", "--own"]) == 2
    manager.run_import(manager.plan_import("all-minilm-l6-v2"))
    assert check.main(["--check", "--own"]) == 0
    assert next(i for i in manager.models() if i.entry.id == "all-minilm-l6-v2").state == "installed"
