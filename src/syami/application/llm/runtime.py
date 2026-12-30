"""The LLM runtime in a session (D-072, D-074, D-084; ASSISTANT_TASKS_MODELS §13.3, §14).

- **On demand.** Nothing loads at start-up. The first request that needs the model starts
  `llama-server`, waits until it is healthy and warms it up. It stays warm while used and unloads after
  `idle_minutes` without a request (working default 10, until E22).
- **Policy before loading:**
  - off unless enabled; the default is off on machines with 8 GB of RAM or less (D-074), on otherwise;
  - on a low-memory machine it does not load while background indexing runs (D-084);
  - available memory is checked against the catalog's estimate; if short, it declines with the
    figures (labelled as estimates) instead of risking the system (§14).
- **Device:** an explicit choice by name and free memory (D-072); the Vulkan build is used only when
  it is installed and a suitable NVIDIA GPU has room, otherwise the CPU build.
- **Failures** are typed and reported as "unavailable" with a plain reason. Search and structured
  tasks never depend on this (§18). A crash during a request restarts the server once and retries.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import Enum
import json
import logging
from pathlib import Path
import threading
import time
from typing import Any

from syami.application.llm.settings import LLMSettings, LOW_MEMORY_BYTES, load_settings, save_settings
from syami.infrastructure.llm.devices import Device, choose_device, list_devices
from syami.infrastructure.llm.llama_server import ChatResult, LLMError, LlamaServer, ServerCrashed, ServerSpec
from syami.infrastructure.llm.system import Memory, memory_status

logger = logging.getLogger(__name__)

RETRY_AFTER_FAILURE = 300.0  # seconds before free-form turns try a failed start again (/llm test retries now)
GPU_HOST_MB = 1024  # host memory with the weights on the GPU and --load-mode none (M1: 0.9 GB)
VRAM_MARGIN_MB = 512


class LLMState(str, Enum):
    NOT_INSTALLED = "not_installed"
    OFF = "off"
    IDLE = "idle"  # installed and enabled, not loaded
    LOADING = "loading"
    READY = "ready"
    UNAVAILABLE = "unavailable"  # the last attempt failed; the reason says why


@dataclass(frozen=True)
class Installation:
    """What is installed and verified in Syami's store."""
    model: Path
    model_name: str
    memory_mb: int  # the catalog's estimates for the model
    vram_mb: int
    cpu_executable: tuple[str, ...] | None
    gpu_executable: tuple[str, ...] | None  # the Vulkan build


@dataclass(frozen=True)
class LLMStatus:
    state: LLMState
    model: str | None = None
    device: str | None = None  # "CPU" or the GPU's name, once chosen
    reason: str | None = None
    load_seconds: float | None = None
    idle_minutes: float = 10
    low_memory_machine: bool = False
    enabled: bool = False


@dataclass(frozen=True)
class SelfTest:
    device: str
    load_seconds: float
    request_seconds: float
    reply: str
    valid: bool


class LLMUnavailable(Exception):
    def __init__(self, state: LLMState, reason: str):
        super().__init__(reason)
        self.state = state
        self.reason = reason


SELF_TEST_SCHEMA = {"type": "object", "properties": {"kind": {"type": "string", "enum": ["search", "task", "chat"]}},
                    "required": ["kind"], "additionalProperties": False}


def store_installation(store: Any = None, catalog: Any = None) -> Installation | None:
    """The conversation model and runtime builds installed in Syami's store (sizes checked), or None."""
    from syami.application.models.catalog import load_catalog
    from syami.infrastructure.models.store import ModelStore

    store = store or ModelStore()
    catalog = catalog or load_catalog()
    model_entry = next((e for e in catalog.for_capability("conversation") if e.status == "default"), None)
    if model_entry is None or store.installed(model_entry) is None or not store.quick_check(model_entry):
        return None

    def executable(entry_id: str) -> tuple[str, ...] | None:
        entry = catalog.get(entry_id)
        if entry is None or store.installed(entry) is None or not store.quick_check(entry):
            return None
        return (str(store.model_dir(entry) / "llama-server.exe"),)

    cpu, gpu = executable("llama-cpp-b12774-cpu"), executable("llama-cpp-b12774-vulkan")
    if cpu is None and gpu is None:
        return None
    return Installation(store.model_dir(model_entry) / model_entry.files[0].path, model_entry.name,
                        int(model_entry.estimates.get("memory_mb", 3000)), int(model_entry.estimates.get("vram_mb", 0)),
                        cpu, gpu)


def missing_pieces(store: Any = None, catalog: Any = None) -> tuple[str, ...]:
    """The names of the pieces still missing or damaged when only part of the language model is installed; () when
    all or none of it is."""
    from syami.application.models.installer import PACKS
    from syami.application.models.catalog import load_catalog
    from syami.infrastructure.models.store import ModelStore

    store, catalog = store or ModelStore(), catalog or load_catalog()
    entries = [entry for entry in map(catalog.get, PACKS["language"]) if entry is not None]
    missing = tuple(entry.name for entry in entries if not store.quick_check(entry))
    started = any(store.installed(entry) is not None for entry in entries)
    return missing if started else ()


class LLMRuntime:
    def __init__(self, *, resolve: Callable[[], Installation | None] = store_installation,
                 settings_file: Path | None = None, memory: Callable[[], Memory | None] = memory_status,
                 indexing: Callable[[], bool] = lambda: False,
                 server_factory: Callable[[ServerSpec], LlamaServer] = LlamaServer,
                 devices: Callable[[str], list[Device]] = list_devices,
                 clock: Callable[[], float] = time.monotonic, idle_poll_seconds: float = 5.0):
        self._resolve = resolve
        self._settings_file = settings_file
        self._memory = memory
        self._indexing = indexing
        self._factory = server_factory
        self._devices = devices
        self._clock = clock
        self._poll = idle_poll_seconds
        self._lock = threading.RLock()
        self._usage: dict[str, tuple[int, float]] = {}
        self._server: LlamaServer | None = None
        self._newest: LlamaServer | None = None  # the one that starts or runs
        self._state = LLMState.IDLE
        self._reason: str | None = None
        self._device: str | None = None
        self._model_name: str | None = None
        self._load_seconds: float | None = None
        self._last_used = 0.0
        self._failed_at: float | None = None  # the last failed start: retried only after RETRY_AFTER_FAILURE
        self._stop = threading.Event()
        self._watcher: threading.Thread | None = None

    # --- settings ----------------------------------------------------------------------------

    def settings(self) -> LLMSettings:
        return load_settings(self._settings_file)

    def machine_memory(self) -> Memory | None:
        return self._memory()

    def low_memory_machine(self) -> bool:
        memory = self._memory()
        return memory is not None and memory.total_bytes <= LOW_MEMORY_BYTES

    def enabled(self, settings: LLMSettings | None = None) -> bool:
        settings = settings or self.settings()
        return settings.enabled if settings.enabled is not None else not self.low_memory_machine()

    def set_enabled(self, enabled: bool) -> bool:
        """Turn the assistant's model on or off (persisted). Off also unloads it now."""
        ok = save_settings(replace(self.settings(), enabled=enabled), self._settings_file)
        if not enabled:
            self.unload()
            with self._lock:
                self._state, self._reason = LLMState.IDLE, None
        return ok

    # --- status ------------------------------------------------------------------------------

    def status(self) -> LLMStatus:
        """The current state, without loading anything and without waiting for a load that is running (up to a minute
        on a CPU, with the lock held)."""
        settings = self.settings()
        low = self.low_memory_machine()
        enabled = self.enabled(settings)
        free = self._lock.acquire(timeout=0.2)
        try:
            loaded = self._server is not None and self._server.alive
            state, reason = self._state, self._reason
            if loaded:
                state, reason = LLMState.READY, None
            elif state is LLMState.READY or (state is LLMState.LOADING and free):
                state = LLMState.IDLE
        finally:
            if free:
                self._lock.release()
        installation = self._resolve() if not loaded else None
        if not loaded and installation is None:
            missing = missing_pieces() if self._resolve is store_installation else ()
            state, reason = LLMState.NOT_INSTALLED, " and ".join(missing) or None
        elif not enabled and not loaded:
            state, reason = LLMState.OFF, None
        name = installation.model_name if installation else (self._model_name if loaded else None)
        return LLMStatus(state, name, self._device if loaded else None, reason, self._load_seconds,
                         settings.idle_minutes, low, enabled)

    # --- loading -----------------------------------------------------------------------------

    def ensure_ready(self) -> LlamaServer:
        """The running server, starting it if needed. Raises LLMUnavailable with a plain reason."""
        with self._lock:
            if self._stop.is_set():
                raise LLMUnavailable(LLMState.UNAVAILABLE, "Syami is closing")
            if self._server is not None and self._server.alive:
                self._last_used = self._clock()
                return self._server
            settings = self.settings()
            if not self.enabled(settings):
                raise LLMUnavailable(LLMState.OFF, "the language model is off (/llm on turns it on)")
            installation = self._resolve()
            if installation is None:
                raise LLMUnavailable(LLMState.NOT_INSTALLED, "the language model isn't installed")
            low = self.low_memory_machine()
            if low and self._indexing():
                raise LLMUnavailable(LLMState.UNAVAILABLE, "on this machine's memory it waits until background "
                                                           "indexing has finished")
            spec = self._spec(installation, settings)
            self._check_memory(installation, spec.device)
            self._state, self._reason = LLMState.LOADING, None
            server = self._newest = self._factory(spec)
            if self._stop.is_set():  # it was set while this one was made, so `shutdown` may have missed it
                raise LLMUnavailable(LLMState.UNAVAILABLE, "Syami is closing")
            try:
                began = self._clock()
                server.start()
                server.warm_up()
                self._warm_interpreter_prefix(server)
                self._load_seconds = self._clock() - began
            except LLMError as error:
                server.stop()
                self._failed_at = self._clock()
                self._state, self._reason = LLMState.UNAVAILABLE, error.reason
                if not self._stop.is_set():
                    logger.warning("The language model could not start (%s).", type(error).__name__)
                raise LLMUnavailable(LLMState.UNAVAILABLE, error.reason) from error
            self._server, self._state = server, LLMState.READY
            self._device = spec.device.description if spec.device else "CPU"
            self._model_name = installation.model_name
            self._last_used = self._clock()
            self._start_watcher()
            return server

    def _spec(self, installation: Installation, settings: LLMSettings) -> ServerSpec:
        device = None
        if installation.gpu_executable is not None and settings.device.strip().lower() != "cpu":
            found = self._devices(installation.gpu_executable[-1])
            device = choose_device(found, installation.vram_mb + VRAM_MARGIN_MB, settings.device)
        if device is not None and installation.gpu_executable is not None:
            return ServerSpec(installation.gpu_executable, installation.model, device)
        if installation.cpu_executable is None:
            raise LLMUnavailable(LLMState.UNAVAILABLE, "no suitable GPU was found and the CPU runtime isn't "
                                                       "installed (/models import llama-cpp-b12774-cpu <folder>)")
        return ServerSpec(installation.cpu_executable, installation.model, None)

    def room(self) -> tuple[float, float] | None:
        """(gigabytes it needs, gigabytes free) to load on the processor, or None when that isn't known or a graphics card
        may take it. Loads nothing."""
        installation, memory = self._resolve(), self._memory()
        if installation is None or memory is None or installation.gpu_executable is not None:
            return None
        return installation.memory_mb / 1024, memory.available_bytes / 2**30

    def _check_memory(self, installation: Installation, device: Device | None) -> None:
        memory = self._memory()
        if memory is None:
            return
        need_mb = GPU_HOST_MB if device is not None else installation.memory_mb
        free_mb = memory.available_bytes // 2**20
        if free_mb < need_mb:
            raise LLMUnavailable(LLMState.UNAVAILABLE,
                                 f"there isn't enough free memory to load it (it needs about {need_mb / 1024:.1f} GB, "
                                 f"an estimate; {free_mb / 1024:.1f} GB is free). Close some programs and try again")

    def warm_up_background(self) -> bool:
        """Start and pre-warm the server + interpreter prompt/schema when enabled and not on a low-memory machine."""
        try:
            if not self.enabled() or self.low_memory_machine():
                return False
            for _ in range(20):
                if not self._indexing():
                    break
                time.sleep(0.25)
            if self._indexing():
                return False
            self.ensure_ready()
            return True
        except Exception:
            return False

    @staticmethod
    def _warm_interpreter_prefix(server: Any) -> None:
        """Prefill the interpreter system prompt and compile its JSON schema grammar so the first real turn is fast."""
        try:
            from syami.application.interpreter.interpreter import SessionContext, build_messages, load_prompt

            _, schema, _ = load_prompt()
            server.chat(build_messages("status", SessionContext()), schema=schema, max_tokens=1, temperature=0.0)
        except Exception:
            pass

    def usable(self) -> bool:
        """Worth trying for a free-form turn: installed, on, and not freshly failed. Loads nothing."""
        state = self.status().state
        if state in (LLMState.IDLE, LLMState.READY):
            return True
        with self._lock:
            failed_at = self._failed_at
        return state is LLMState.UNAVAILABLE and (failed_at is None or self._clock() - failed_at >= RETRY_AFTER_FAILURE)

    # --- requests -----------------------------------------------------------------------------

    def usage(self) -> dict[str, tuple[int, float]]:
        """Model requests made by this process so far (D-131): purpose -> (requests, seconds, loading included)."""
        with self._lock:
            return dict(self._usage)

    def chat(self, messages: Sequence[dict[str, str]], **options: Any) -> ChatResult:
        """One request. A crash restarts the server once and retries; other failures are reported. Every request is
        counted by purpose ("interpret", "answer", "personality", "self_test"; D-131) and logged with its time."""
        purpose = str(options.pop("purpose", "other"))
        began = self._clock()
        try:
            return self._chat(messages, **options)
        finally:
            seconds = self._clock() - began
            with self._lock:
                calls, total = self._usage.get(purpose, (0, 0.0))
                self._usage[purpose] = (calls + 1, total + seconds)
            logger.info("Language model request (%s): %.2f s.", purpose, seconds)

    def _chat(self, messages: Sequence[dict[str, str]], **options: Any) -> ChatResult:
        for attempt in (1, 2):
            server = self.ensure_ready()
            try:
                result = server.chat(messages, **options)
                with self._lock:
                    self._last_used = self._clock()
                return result
            except ServerCrashed as error:
                if not self._stop.is_set():
                    logger.warning("The language model's server stopped during a request; restarting it.")
                with self._lock:
                    self._server = None
                if attempt == 2:
                    raise LLMUnavailable(LLMState.UNAVAILABLE, error.reason) from error
            except LLMError as error:
                raise LLMUnavailable(LLMState.UNAVAILABLE, error.reason) from error
        raise AssertionError("unreachable")

    def self_test(self) -> SelfTest:
        """A real request through the whole path (§13.3: `--version` proves nothing)."""
        began = self._clock()
        self.ensure_ready()
        loaded = self._clock() - began
        result = self.chat([{"role": "system", "content": "Classify the user's request for a file assistant."},
                            {"role": "user", "content": "find my resume from last year"}],
                           schema=SELF_TEST_SCHEMA, max_tokens=40, purpose="self_test")
        try:
            valid = json.loads(result.content).get("kind") in ("search", "task", "chat")
        except (ValueError, AttributeError):
            valid = False
        return SelfTest(self._device or "CPU", loaded, result.seconds, result.content.strip(), valid)

    # --- unloading ----------------------------------------------------------------------------

    def unload(self) -> bool:
        with self._lock:
            server, self._server = self._server, None
            if server is None:
                return False
            self._state = LLMState.IDLE
        server.stop()
        return True

    def shutdown(self) -> None:
        """Syami closes: at once, also while the model loads or answers. Waiting for that kept Syami alive, unseen, for up
        to a minute, and an update or uninstall then said it was still open."""
        self._stop.set()
        if (newest := self._newest) is not None:
            newest.end_now()
        self.unload()

    def _start_watcher(self) -> None:
        if self._watcher is not None and self._watcher.is_alive():
            return
        self._watcher = threading.Thread(target=self._watch_idle, name="SyamiLLMIdle", daemon=True)
        self._watcher.start()

    def _watch_idle(self) -> None:
        while not self._stop.wait(self._poll):
            idle_seconds = self.settings().idle_minutes * 60
            with self._lock:
                server = self._server
                idle = self._clock() - self._last_used
            if server is None:
                return
            if idle >= idle_seconds:
                logger.info("Language model unloaded after %.0f minutes unused.", idle / 60)
                self.unload()
                return
