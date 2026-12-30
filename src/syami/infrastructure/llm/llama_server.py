"""The `llama-server` adapter (D-072; ASSISTANT_TASKS_MODELS §13.3). Targets the pinned build b12774:
flags change between builds.

Lifecycle: start → health check → warm-up → requests → stop. Every failure is a typed `LLMError`:
- `StartFailed`: the server did not become ready (missing files, a crash at start, a timeout);
- `ServerCrashed`: the process ended while it was needed;
- `RequestFailed` / `RequestTimeout`: one request failed; the server may still be fine.

Isolation:
- the process starts suspended inside a kill-on-close Job Object (`process.start_in_job`);
- it listens on `127.0.0.1` only, on a free port, with a random API key per start. Picking a free port
  then starting is a race (M1: a taken port makes the server exit with code 1 at once), so a start
  that fails that way is retried on another port;
- requests bypass any HTTP proxy settings (they are loopback);
- the server's own output is kept in memory (the last lines, for a failure's diagnosis) and never
  written to Syami's log at INFO, since it can echo request text (D-023).

Memory settings for b12774 (M1): on the CPU, `--no-repack` (weights stay memory-mapped; saved 1.7 GB);
on a GPU, `--device <explicit> -ngl 99 --load-mode none` (host memory 2.9 → 0.9 GB after upload).
"""
from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
import json
import logging
from pathlib import Path
import secrets
import socket
import subprocess
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from syami.infrastructure.llm.devices import Device
from syami.infrastructure.llm.process import JobProcess, start_in_job

logger = logging.getLogger(__name__)

HOST = "127.0.0.1"
CONTEXT = 4096
PORT_ATTEMPTS = 5
START_TIMEOUT = 180.0
REQUEST_TIMEOUT = 120.0
WARM_UP_TIMEOUT = 300.0  # the first GPU request after a driver update compiles shaders (M1: 24 s)


class LLMError(Exception):
    """The LLM runtime could not do what was asked. `reason` is plain, for the user."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class StartFailed(LLMError):
    pass


class ServerCrashed(LLMError):
    pass


class RequestFailed(LLMError):
    pass


class RequestTimeout(RequestFailed):
    pass


@dataclass(frozen=True)
class ServerSpec:
    executable: tuple[str, ...]  # llama-server.exe (tests prefix an interpreter and a stand-in script)
    model: Path
    device: Device | None = None  # None: the CPU
    context: int = CONTEXT
    extra: tuple[str, ...] = ()


@dataclass(frozen=True)
class ChatResult:
    content: str
    seconds: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


@dataclass
class _Running:
    process: JobProcess
    port: int
    key: str
    output: deque = field(default_factory=lambda: deque(maxlen=60))


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((HOST, 0))
        return probe.getsockname()[1]


def server_args(spec: ServerSpec, port: int, key: str) -> list[str]:
    args = [*spec.executable, "-m", str(spec.model), "--host", HOST, "--port", str(port), "--api-key", key,
            "-c", str(spec.context), "-np", "1", "--no-webui", "--reasoning", "off", "--offline"]
    if spec.device is None:
        args += ["--no-repack"]
    else:
        args += ["--device", spec.device.name, "-ngl", "99", "--load-mode", "none"]
    return args + list(spec.extra)


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # loopback: never through a proxy


class LlamaServer:
    """One `llama-server` process. Thread-safe for one request at a time (`-np 1`)."""

    def __init__(self, spec: ServerSpec, *, start_timeout: float = START_TIMEOUT,
                 request_timeout: float = REQUEST_TIMEOUT, port_attempts: int = PORT_ATTEMPTS):
        self.spec = spec
        self._start_timeout = start_timeout
        self._request_timeout = request_timeout
        self._port_attempts = port_attempts
        self._running: _Running | None = None
        self._launched: JobProcess | None = None  # also while it still starts
        self._ended = False
        self._lock = threading.RLock()

    # --- lifecycle -----------------------------------------------------------------------------

    @property
    def alive(self) -> bool:
        with self._lock:
            return self._running is not None and self._running.process.poll() is None

    @property
    def port(self) -> int | None:
        return self._running.port if self._running else None

    def start(self) -> float:
        """Start and wait until ready. Returns the seconds it took. Raises StartFailed."""
        with self._lock:
            if self.alive:
                return 0.0
            self.stop()
            if not Path(self.spec.model).is_file():
                raise StartFailed("the model file is missing")
            began = time.monotonic()
            last = "it did not start"
            for _ in range(self._port_attempts):
                running = self._launch()
                outcome = self._wait_ready(running, began)
                if outcome == "ready":
                    self._running = running
                    logger.info("LLM server ready in %.1f s (%s).", time.monotonic() - began,
                                self.spec.device.description if self.spec.device else "CPU")
                    return time.monotonic() - began
                running.process.stop()
                logger.debug("llama-server output: %s", " | ".join(list(running.output)[-8:]))
                if outcome == "port":
                    last = "its port was taken"
                    continue  # another program took the port between choosing and binding it
                raise StartFailed(outcome)
            raise StartFailed(f"{last} {self._port_attempts} times")

    def _launch(self) -> _Running:
        # Hex: a key starting with "-" would be read as an option on the command line (seen in testing).
        port, key = free_port(), secrets.token_hex(32)
        try:
            process = start_in_job(server_args(self.spec, port, key), stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT)
        except OSError as error:
            raise StartFailed(f"the server could not be started ({type(error).__name__})") from error
        self._launched = process
        if self._ended:
            process.process.kill()
        running = _Running(process, port, key)
        threading.Thread(target=self._drain, args=(running,), name="SyamiLLMOutput", daemon=True).start()
        return running

    @staticmethod
    def _drain(running: _Running) -> None:
        stream = running.process.process.stdout
        if stream is None:
            return
        for raw in iter(stream.readline, b""):
            running.output.append(raw.decode("utf-8", errors="replace").rstrip())

    def _wait_ready(self, running: _Running, began: float) -> str:
        """"ready", "port" (exited at once: the port was taken), or a failure reason."""
        launched = time.monotonic()
        while time.monotonic() - began < self._start_timeout:
            code = running.process.poll()
            if code is not None:
                time.sleep(0.2)  # let the output reader take the last lines
                text = " ".join(running.output).lower()
                if time.monotonic() - launched < 10 and ("bind" in text or "address already in use" in text):
                    return "port"
                return f"it stopped while starting (exit code {code})"
            try:
                status, _ = self._call(running, "GET", "/health", None, timeout=2.0, authorised=False)
                if status == 200:
                    return "ready"
            except (OSError, urllib.error.URLError):
                pass
            time.sleep(0.1)
        return f"it was not ready after {int(self._start_timeout)} s"

    def stop(self) -> None:
        with self._lock:
            running, self._running = self._running, None
        if running is not None:
            running.process.stop()
            logger.info("LLM server stopped.")

    def end_now(self) -> None:
        """End the process without waiting for a start or a request that is running (they hold the lock, up to a minute
        on a CPU); those fail. `stop` afterwards tidies up. It can't be started again."""
        self._ended = True
        if (launched := self._launched) is not None and launched.poll() is None:
            launched.process.kill()

    # --- requests --------------------------------------------------------------------------------

    def warm_up(self) -> float:
        """A tiny request, so the first real one is not the slow one (GPU shader compilation)."""
        result = self.chat([{"role": "user", "content": "Reply with: ok"}], max_tokens=4, timeout=WARM_UP_TIMEOUT)
        return result.seconds

    def chat(self, messages: Sequence[dict[str, str]], *, schema: dict[str, Any] | None = None,
             max_tokens: int = 256, temperature: float = 0.0, seed: int = 7,
             timeout: float | None = None) -> ChatResult:
        """One chat completion. With `schema`, the reply is constrained to that JSON schema."""
        body: dict[str, Any] = {"messages": list(messages), "max_tokens": max_tokens, "temperature": temperature,
                                "seed": seed, "stream": False}
        if schema is not None:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": schema,
                                                                              "strict": True}}
        with self._lock:
            running = self._running
            if running is None or running.process.poll() is not None:
                raise ServerCrashed("the language model's server is not running")
            began = time.monotonic()
            try:
                status, data = self._call(running, "POST", "/v1/chat/completions", body,
                                          timeout=timeout or self._request_timeout)
            except TimeoutError as error:
                raise RequestTimeout("the language model took too long to answer") from error
            except (OSError, urllib.error.URLError) as error:
                try:  # a crash resets the connection a moment before the process is reported gone
                    running.process.process.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    pass
                if running.process.poll() is not None:
                    self._running = None
                    running.process.close_job()
                    raise ServerCrashed("the language model's server stopped unexpectedly") from error
                if isinstance(getattr(error, "reason", None), TimeoutError) or "timed out" in str(error):
                    raise RequestTimeout("the language model took too long to answer") from error
                raise RequestFailed(f"the request failed ({type(error).__name__})") from error
        if status != 200 or not isinstance(data, dict):
            raise RequestFailed(f"the server answered {status}")
        try:
            content = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as error:
            raise RequestFailed("the server's answer was not in the expected form") from error
        usage = data.get("usage") or {}
        return ChatResult(content, time.monotonic() - began, usage.get("prompt_tokens"), usage.get("completion_tokens"))

    @staticmethod
    def _call(running: _Running, method: str, path: str, body: dict | None, *, timeout: float,
              authorised: bool = True) -> tuple[int, Any]:
        request = urllib.request.Request(f"http://{HOST}:{running.port}{path}", method=method,
                                         data=json.dumps(body).encode("utf-8") if body is not None else None)
        request.add_header("Content-Type", "application/json")
        if authorised:
            request.add_header("Authorization", f"Bearer {running.key}")
        try:
            with _OPENER.open(request, timeout=timeout) as response:
                raw = response.read()
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            return error.code, None
