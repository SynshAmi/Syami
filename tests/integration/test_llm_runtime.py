"""The LLM runtime (D-072, D-074, D-084): `llama-server` lifecycle through a stand-in server process
(tests/llm_fake_server.py, the same command line), the Job Object, loopback and key, port retry, crash
restart, idle unload, device choice, the memory and 8 GB policies, and the session's `/llm` commands.

The real server is tested only when SYAMI_LLM_LIVE=1 (it loads a 2.6 GB model): see the last test.
"""
import threading
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

from syami.application.llm.runtime import Installation, LLMRuntime, LLMState, LLMUnavailable, store_installation
from syami.application.llm.settings import LLMSettings, load_settings, save_settings
from syami.application.session.coordinator import (
    LLMEnablePreview,
    LLMOutcome,
    LLMTestOutcome,
    SessionCoordinator,
    StatusOutcome,
)
from syami.infrastructure.llm import llama_server
from syami.infrastructure.llm.devices import Device, choose_device, parse_devices
from syami.infrastructure.llm.llama_server import LlamaServer, ServerSpec, StartFailed
from syami.infrastructure.llm.process import start_in_job
from syami.infrastructure.llm.system import Memory

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows process isolation")
FAKE = (sys.executable, str(Path(__file__).parents[1] / "llm_fake_server.py"))
GB = 2**30


def alive(pid: int) -> bool:
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.CloseHandle(handle)
    return code.value == 259  # STILL_ACTIVE


def wait_for(condition, timeout=10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def model(tmp_path):
    path = tmp_path / "model.gguf"
    path.write_bytes(b"GGUF stand-in")
    return path


class FakeEnv:
    """Environment for the stand-in server, and the arguments it was started with."""

    def __init__(self, monkeypatch, args_file: Path):
        self._monkeypatch, self._args_file = monkeypatch, args_file
        self(FAKE_LLM_ARGS=args_file)

    def __call__(self, **values):
        for key, value in values.items():
            self._monkeypatch.setenv(key, str(value))

    def args(self) -> list[str]:
        return json.loads(self._args_file.read_text(encoding="utf-8"))


@pytest.fixture
def env(tmp_path, monkeypatch):
    return FakeEnv(monkeypatch, tmp_path / "args.json")


def server_pid(server: LlamaServer) -> int:
    running = server._running
    assert running is not None
    return running.process.pid


def device_name(device: Device | None) -> str | None:
    return device.name if device is not None else None


# --- the server adapter ------------------------------------------------------------------------------

def test_start_chat_and_stop_on_loopback_with_a_session_key(model, env):
    server = LlamaServer(ServerSpec(FAKE, model))
    server.start()
    try:
        args = env.args()
        assert args[args.index("--host") + 1] == "127.0.0.1"
        assert len(args[args.index("--api-key") + 1]) >= 32
        for flag in ("--no-repack", "--offline", "--no-webui"):
            assert flag in args  # CPU memory setting (M1), no network, no web UI
        assert args[args.index("--reasoning") + 1] == "off" and args[args.index("-np") + 1] == "1"
        assert server.chat([{"role": "user", "content": "hi"}]).content == "ok"
        reply = server.chat([{"role": "user", "content": "find"}], schema={"type": "object"})
        assert json.loads(reply.content) == {"kind": "search"}
        unauthorised = urllib.request.Request(f"http://127.0.0.1:{server.port}/v1/chat/completions",
                                              data=b'{"messages": []}', method="POST")
        with pytest.raises(urllib.error.HTTPError) as error:
            llama_server._OPENER.open(unauthorised, timeout=5)
        assert error.value.code == 401  # no key, no answer
        pid = server_pid(server)
    finally:
        server.stop()
    assert not server.alive and wait_for(lambda: not alive(pid))


def test_a_gpu_start_names_the_device_and_frees_host_memory(model, env):
    gpu = Device("Vulkan1", "NVIDIA GeForce RTX 4050 Laptop GPU", 5921, 5153)
    server = LlamaServer(ServerSpec(FAKE, model, gpu))
    server.start()
    server.stop()
    args = env.args()
    assert args[args.index("--device") + 1] == "Vulkan1" and args[args.index("-ngl") + 1] == "99"
    assert args[args.index("--load-mode") + 1] == "none" and "--no-repack" not in args


def test_a_taken_port_is_retried_on_another(model, env, tmp_path):
    env(FAKE_LLM_PORT_TAKEN_ONCE=tmp_path / "taken")
    server = LlamaServer(ServerSpec(FAKE, model))
    server.start()
    try:
        assert (tmp_path / "taken").exists() and server.chat([{"role": "user", "content": "x"}]).content == "ok"
    finally:
        server.stop()


def test_start_failures_are_typed(model, env, tmp_path):
    with pytest.raises(StartFailed, match="model file is missing"):
        LlamaServer(ServerSpec(FAKE, tmp_path / "absent.gguf")).start()
    broken = (sys.executable, "-c", "import sys; sys.exit(5)")
    with pytest.raises(StartFailed, match="exit code 5"):
        LlamaServer(ServerSpec(broken, model)).start()
    env(FAKE_LLM_STARTUP=60)
    with pytest.raises(StartFailed, match="not ready"):
        LlamaServer(ServerSpec(FAKE, model), start_timeout=1.5).start()


def test_the_child_dies_with_its_job(tmp_path):
    process = start_in_job([sys.executable, "-c", "import time; time.sleep(60)"])
    assert alive(process.pid)
    process.close_job()  # what Windows does when Syami exits, however it exits
    assert wait_for(lambda: not alive(process.pid), 5)


def test_the_child_dies_when_syami_is_killed(tmp_path):
    pid_file = tmp_path / "child.pid"
    parent = subprocess.Popen([sys.executable, "-c", (
        "import sys, time; sys.path.insert(0, sys.argv[1]);"
        "from syami.infrastructure.llm.process import start_in_job;"
        "p = start_in_job([sys.executable, '-c', 'import time; time.sleep(60)']);"
        "open(sys.argv[2], 'w').write(str(p.pid)); time.sleep(60)"),
        str(Path(__file__).parents[2] / "src"), str(pid_file)])
    try:
        assert wait_for(pid_file.exists, 20)
        child = int(pid_file.read_text())
        assert alive(child)
        parent.kill()  # TerminateProcess: no clean-up code runs
        assert wait_for(lambda: not alive(child), 5)
    finally:
        parent.kill()


# --- devices -----------------------------------------------------------------------------------------

LISTING = """Available devices:
  Vulkan0: Intel(R) RaptorLake-S Mobile Graphics Controller (12141 MiB, 11373 MiB free)
  Vulkan1: NVIDIA GeForce RTX 4050 Laptop GPU (5921 MiB, 5153 MiB free)
"""


def test_the_gpu_is_chosen_by_name_and_memory_never_by_order():
    devices = parse_devices(LISTING)
    assert [d.name for d in devices] == ["Vulkan0", "Vulkan1"]
    assert device_name(choose_device(devices, 3312)) == "Vulkan1"  # the NVIDIA GPU, though it is listed second
    assert choose_device(devices, 6000) is None  # not enough free memory: the CPU
    assert choose_device(devices, 3312, "cpu") is None
    assert choose_device(devices[:1], 3312) is None  # an integrated GPU is never chosen automatically
    assert device_name(choose_device(devices, 3312, "intel")) == "Vulkan0"  # unless asked for by name


# --- the runtime: policy, restart, idle unload --------------------------------------------------------

def make_runtime(model, tmp_path, *, total=16, available=12, indexing=False, gpu=False, devices=(), idle=10,
                 enabled=None, installed=True, poll=0.05):
    settings_file = tmp_path / "settings.json"
    save_settings(LLMSettings(enabled=enabled, idle_minutes=idle), settings_file)
    installation = Installation(model, "Qwen3.5 4B", 3000, 2800, FAKE, FAKE if gpu else None)
    return LLMRuntime(resolve=lambda: installation if installed else None, settings_file=settings_file,
                      memory=lambda: Memory(total * GB, available * GB), indexing=lambda: indexing,
                      devices=lambda exe: list(devices), idle_poll_seconds=poll)


def test_nothing_loads_until_needed_then_it_stays_warm(model, env, tmp_path):
    runtime = make_runtime(model, tmp_path)
    assert runtime.status().state is LLMState.IDLE  # installed, enabled, not loaded
    first = runtime.ensure_ready()
    assert runtime.status().state is LLMState.READY and runtime.status().device == "CPU"
    assert runtime.status().model == "Qwen3.5 4B"  # named while loaded too
    assert runtime.ensure_ready() is first  # warm: the same server
    runtime.shutdown()
    assert runtime.status().state is LLMState.IDLE


def test_the_state_can_be_asked_while_the_model_is_loading(model, env, tmp_path):
    """It waited for the whole load: about a minute with nothing on the desktop's settings page."""
    runtime = make_runtime(model, tmp_path)
    loading, go_on = threading.Event(), threading.Event()
    runtime._warm_interpreter_prefix = lambda server: (loading.set(), go_on.wait(30))
    load = threading.Thread(target=runtime.ensure_ready)
    load.start()
    try:
        assert loading.wait(20)
        began = time.monotonic()
        assert runtime.status().state is LLMState.LOADING
        assert time.monotonic() - began < 5
        go_on.set()
        load.join(20)
        assert runtime.status().state is LLMState.READY
    finally:
        go_on.set()
        load.join(20)
        runtime.unload()


def test_off_by_default_on_8_gb_machines_and_on_otherwise(model, env, tmp_path):
    small = make_runtime(model, tmp_path, total=8)
    assert small.low_memory_machine() and not small.enabled()
    with pytest.raises(LLMUnavailable) as off:
        small.ensure_ready()
    assert off.value.state is LLMState.OFF
    assert make_runtime(model, tmp_path, total=16).enabled()
    small.set_enabled(True)  # the owner's choice is kept
    assert load_settings(tmp_path / "settings.json").enabled is True and small.enabled()


def test_a_low_memory_machine_waits_for_indexing_and_short_memory_declines(model, env, tmp_path):
    busy = make_runtime(model, tmp_path, total=8, enabled=True, indexing=True)
    with pytest.raises(LLMUnavailable, match="indexing"):
        busy.ensure_ready()
    short = make_runtime(model, tmp_path, available=1)
    with pytest.raises(LLMUnavailable, match="enough free memory.*an estimate"):
        short.ensure_ready()
    assert make_runtime(model, tmp_path, installed=False).status().state is LLMState.NOT_INSTALLED


def test_the_gpu_build_is_used_only_with_a_suitable_gpu(model, env, tmp_path):
    devices = parse_devices(LISTING)
    runtime = make_runtime(model, tmp_path, gpu=True, devices=devices)
    runtime.ensure_ready()
    assert runtime.status().device == "NVIDIA GeForce RTX 4050 Laptop GPU"
    runtime.shutdown()
    cpu_only = make_runtime(model, tmp_path, gpu=True, devices=devices[:1])  # only the iGPU
    cpu_only.ensure_ready()
    assert cpu_only.status().device == "CPU" and "--no-repack" in env.args()
    cpu_only.shutdown()


def test_a_crash_during_a_request_restarts_the_server_once(model, env, tmp_path):
    env(FAKE_LLM_CRASH_ONCE=tmp_path / "crashed")
    runtime = make_runtime(model, tmp_path)
    try:
        before = server_pid(runtime.ensure_ready())
        assert runtime.chat([{"role": "user", "content": "crash"}]).content == "ok"  # answered after a restart
        after = server_pid(runtime.ensure_ready())
        assert before != after and not alive(before)
    finally:
        runtime.shutdown()


def test_it_unloads_after_the_idle_time(model, env, tmp_path):
    runtime = make_runtime(model, tmp_path, idle=0.01)  # 0.6 s
    pid = server_pid(runtime.ensure_ready())
    assert wait_for(lambda: runtime.status().state is LLMState.IDLE, 10)
    assert wait_for(lambda: not alive(pid), 5)


def test_the_self_test_makes_a_real_structured_request(model, env, tmp_path):
    runtime = make_runtime(model, tmp_path)
    try:
        result = runtime.self_test()
    finally:
        runtime.shutdown()
    assert result.valid and json.loads(result.reply) == {"kind": "search"} and result.device == "CPU"


# --- installed copies in Syami's store -----------------------------------------------------------------

def test_store_installation_finds_verified_copies(tmp_path):
    import hashlib

    from syami.domain.model_catalog import parse_catalog
    from syami.infrastructure.models.store import ModelStore

    source = tmp_path / "source"
    (source / "engine").mkdir(parents=True)
    (source / "model.gguf").write_bytes(b"weights")
    (source / "engine" / "llama-server.exe").write_bytes(b"engine")

    def pinned(path, name):
        data = path.read_bytes()
        return {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}

    def entry(entry_id, capability, files):
        return {"id": entry_id, "capability": capability, "name": entry_id, "model_id": entry_id, "revision": "r1",
                "licence": "MIT", "status": "default", "runtime": "llama-server", "source": {},
                "estimates": {"memory_mb": 3000, "vram_mb": 2800}, "files": files}

    catalog = parse_catalog({"schema": 1, "models": [
        entry("qwen", "conversation", [pinned(source / "model.gguf", "model.gguf")]),
        entry("llama-cpp-b12774-cpu", "runtime", [pinned(source / "engine" / "llama-server.exe", "llama-server.exe")])]})
    store = ModelStore(tmp_path / "store")
    qwen, engine = catalog.get("qwen"), catalog.get("llama-cpp-b12774-cpu")
    assert qwen is not None and engine is not None
    assert store_installation(store, catalog) is None
    store.import_model(qwen, source / "model.gguf")
    assert store_installation(store, catalog) is None  # no engine yet
    store.import_model(engine, source / "engine")
    found = store_installation(store, catalog)
    assert found is not None and found.model.read_bytes() == b"weights" and found.gpu_executable is None
    assert found.cpu_executable is not None and Path(found.cpu_executable[0]).name == "llama-server.exe"


# --- the session ---------------------------------------------------------------------------------------

def session_with(runtime, tmp_path):
    session = SessionCoordinator(tmp_path / "syami_home" / "syami.db", background=False, store=None,
                                 embedder=object(), llm=runtime)
    session.start()
    return session


def turn(session, text):
    return session.handle(session.route(text))


def test_llm_commands_and_status_in_the_session(model, env, tmp_path):
    runtime = make_runtime(model, tmp_path)
    session = session_with(runtime, tmp_path)
    status = turn(session, "/status")
    assert isinstance(status, StatusOutcome) and status.llm.state is LLMState.IDLE
    test = turn(session, "/llm test")
    assert isinstance(test, LLMTestOutcome) and test.result.valid
    assert turn(session, "/llm").status.state is LLMState.READY
    off = turn(session, "/llm off")
    assert isinstance(off, LLMOutcome) and off.status.state is LLMState.OFF and not runtime.status().state is LLMState.READY
    assert turn(session, "/llm test").reason.startswith("the language model is off")
    assert turn(session, "/llm on").changed == "on"
    turn(session, "/llm test")
    session.shutdown()
    assert runtime.status().state is LLMState.IDLE  # the server is stopped with the session


def test_turning_it_on_at_8_gb_shows_the_warning_and_asks(model, env, tmp_path):
    runtime = make_runtime(model, tmp_path, total=8)
    session = session_with(runtime, tmp_path)
    preview = turn(session, "/llm on")
    assert isinstance(preview, LLMEnablePreview) and round(preview.total_gb) == 8
    assert not runtime.enabled()
    assert turn(session, "yes").changed == "on" and runtime.enabled()


@pytest.mark.parametrize("busy", ["FAKE_LLM_STARTUP", "FAKE_LLM_SLOW"])
def test_closing_never_waits_for_the_model(busy, env, model, tmp_path):
    """It waited for a load or an answer, up to a minute: an update said that Syami was still open."""
    env(**{busy: 40})
    runtime = make_runtime(model, tmp_path)
    failed = []

    def ask():
        try:
            runtime.chat([{"role": "user", "content": "hi"}])
        except LLMUnavailable as error:
            failed.append(error)

    asking = threading.Thread(target=ask)
    asking.start()
    assert wait_for(lambda: runtime._newest is not None and runtime._newest._launched is not None)
    launched = runtime._newest._launched
    time.sleep(2)  # well into the load or the first request
    began = time.monotonic()
    runtime.shutdown()
    asking.join(10)
    assert time.monotonic() - began < 5 and not asking.is_alive() and failed
    assert wait_for(lambda: not alive(launched.pid))
    with pytest.raises(LLMUnavailable):
        runtime.ensure_ready()  # nothing starts it again


# --- the real server (opt-in) ----------------------------------------------------------------------------

LIVE = os.environ.get("SYAMI_LLM_LIVE") == "1"
# Read at import: the autouse fixture points LOCALAPPDATA at a test folder while a test runs.
REAL_LOCAL_APP_DATA = Path(os.environ.get("LOCALAPPDATA", ""))


@pytest.mark.skipif(not LIVE, reason="set SYAMI_LLM_LIVE=1 to load the real model (2.6 GB)")
def test_the_real_server_answers_a_structured_request():
    binary = REAL_LOCAL_APP_DATA / "Syami" / "models" / "llama-cpp-b12774-cpu" / "b12774" / "llama-server.exe"
    blob = Path.home() / ".ollama" / "models" / "blobs" / (
        "sha256-a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50")
    server = LlamaServer(ServerSpec((str(binary),), blob))
    try:
        server.start()
        server.warm_up()
        reply = server.chat([{"role": "user", "content": "find my resume"}],
                            schema={"type": "object", "properties": {"kind": {"type": "string", "enum": ["search", "chat"]}},
                                    "required": ["kind"], "additionalProperties": False}, max_tokens=30)
        assert json.loads(reply.content)["kind"] in ("search", "chat")
    finally:
        server.stop()
