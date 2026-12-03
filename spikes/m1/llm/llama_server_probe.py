"""M1 round 2 (E17): llama-server (llama.cpp b12774, official Windows builds) as a session-scoped
child process. Not product code; standard library only.

Measures, on the same 20 indicative requests as ollama_probe.py (NOT the E17 dataset):
- schema-constrained output validity and intent/task accuracy (round-1 schema, and a stricter v2
  schema where `task` is only allowed for kind = task);
- process start -> /health ready (cold), first request, warm p50/p95, decode tokens/s;
- child process memory (peak working set, private bytes) and GPU memory in use;
- lifecycle: Job Object kill-on-close, port conflict, API key, loopback binding, crash during a
  request and restart, graceful stop.

Models are read in place from Ollama's store (GGUF blobs named by digest); nothing is copied.
Binaries: %LOCALAPPDATA%\\Syami-M1-spike\\llama.cpp\\b12774\\{cpu,vulkan} (SHA-256 verified).
Server logs go to %LOCALAPPDATA%\\Syami-M1-spike\\logs (they contain local paths).

    .venv\\Scripts\\python spikes\\m1\\llm\\llama_server_probe.py [perf|lifecycle|all]
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import secrets
import socket
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from spikes.m1.llm.ollama_probe import SCHEMA, SYSTEM  # noqa: E402

RESULTS = HERE.parent / "results" / "llama_server_probe.json"
SPIKE = Path(os.environ["LOCALAPPDATA"]) / "Syami-M1-spike"
BUILD = "b12774"
BIN = SPIKE / "llama.cpp" / BUILD
LOGS = SPIKE / "logs"
OLLAMA = Path.home() / ".ollama" / "models"
TASKS = ["create_folder", "copy", "move", "rename", "recycle", "gather", "sort", "find_duplicates", "cleanup"]
NON_TASK_KINDS = ["search", "refine_search", "reference_action", "undo", "command", "out_of_scope", "chat"]
_common = {"search_text": {"type": ["string", "null"]}, "destination": {"type": ["string", "null"]},
           "needs_clarification": {"type": "boolean"}}
SCHEMA_V2 = {"anyOf": [
    {"type": "object", "properties": {"kind": {"enum": NON_TASK_KINDS}, "task": {"type": "null"}, **_common},
     "required": ["kind", "task", "search_text", "destination", "needs_clarification"], "additionalProperties": False},
    {"type": "object", "properties": {"kind": {"const": "task"}, "task": {"enum": TASKS}, **_common},
     "required": ["kind", "task", "search_text", "destination", "needs_clarification"], "additionalProperties": False},
]}

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi")
kernel32.CreateJobObjectW.restype = wt.HANDLE


# --------------------------------------------------------------------------- process helpers
class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wt.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD),
                ("SchedulingClass", wt.DWORD)]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def kill_on_close_job() -> int:
    job = kernel32.CreateJobObjectW(None, None)
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel32.SetInformationJobObject(wt.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError(ctypes.get_last_error())
    return job


class PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD)] + [(n, ctypes.c_size_t) for n in (
        "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
        "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]


def proc_memory_mb(handle: int) -> dict:
    pmc = PMC()
    pmc.cb = ctypes.sizeof(pmc)
    psapi.GetProcessMemoryInfo(wt.HANDLE(handle), ctypes.byref(pmc), pmc.cb)
    mb = lambda v: round(v / 2**20)  # noqa: E731
    return {"working_set_mb": mb(pmc.WorkingSetSize), "peak_working_set_mb": mb(pmc.PeakWorkingSetSize),
            "private_mb": mb(pmc.PrivateUsage), "peak_private_mb": mb(pmc.PeakPagefileUsage)}


def gpu_used_mb() -> int | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        return int(out.splitlines()[0])
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def pid_alive(pid: int) -> bool:
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = wt.DWORD()
    kernel32.GetExitCodeProcess(h, ctypes.byref(code))
    kernel32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# Model-layer digests from the registry manifests (read 2026-12-03); used while a pull is still
# writing its other layers and the local manifest does not exist yet.
KNOWN_MODEL_DIGESTS = {
    "qwen3.5:4b": "sha256:a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50",
    "qwen3.5:0.8b": "sha256:889ea3b9143cdc32146c7d530ce5f3d452ec18069086f6f4167ce9ae72a9691f",
    "qwen3.5:2b": "sha256:e8bf47d40c5ba68baf8f3e503ee36710da6e8641cb0a670a508cff5b3f0cfbf7",
}


def model_path(tag: str) -> Path:
    name, ver = tag.split(":")
    manifest_path = OLLAMA / "manifests" / "registry.ollama.ai" / "library" / name / ver
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        digest = next(layer["digest"] for layer in manifest["layers"] if layer["mediaType"].endswith(".model"))
    else:
        digest = KNOWN_MODEL_DIGESTS[tag]
    path = OLLAMA / "blobs" / digest.replace(":", "-")
    if not path.exists():
        raise FileNotFoundError(path)
    return path


# --------------------------------------------------------------------------- server
class Server:
    def __init__(self, build: str, model: str, gpu: bool, port: int | None = None, extra: list[str] | None = None, job: bool = True):
        self.port = port or free_port()
        self.key = secrets.token_urlsafe(24)
        exe = BIN / build / "llama-server.exe"
        args = [str(exe), "-m", str(model_path(model)), "--host", "127.0.0.1", "--port", str(self.port), "--api-key", self.key,
                "-c", "4096", "-np", "1", "--no-webui", "--reasoning", "off", "--offline"]
        if gpu:
            args += ["--device", "Vulkan1", "-ngl", "99"]  # the NVIDIA GPU; Vulkan0 is the Intel iGPU here
        args += extra or []
        LOGS.mkdir(parents=True, exist_ok=True)
        self.log = open(LOGS / f"server_{build}_{model.replace(':', '_')}_{int(time.time())}.log", "wb")
        self.t0 = time.perf_counter()
        self.proc = subprocess.Popen(args, stdout=self.log, stderr=subprocess.STDOUT, creationflags=0x08000000)  # CREATE_NO_WINDOW
        self.job = None
        if job:
            self.job = kill_on_close_job()
            kernel32.AssignProcessToJobObject(wt.HANDLE(self.job), wt.HANDLE(int(self.proc._handle)))  # type: ignore[attr-defined]

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def wait_ready(self, timeout: float = 300) -> float | None:
        while time.perf_counter() - self.t0 < timeout:
            if self.proc.poll() is not None:
                return None
            try:
                with urllib.request.urlopen(self.url("/health"), timeout=2) as r:
                    if r.status == 200:
                        return time.perf_counter() - self.t0
            except (urllib.error.URLError, ConnectionError, TimeoutError):
                pass
            time.sleep(0.1)
        return None

    def chat(self, text: str, schema: dict, key: str | None = None, timeout: float = 300) -> tuple[dict, float]:
        body = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}],
                "temperature": 0, "seed": 7, "max_tokens": 256,
                "response_format": {"type": "json_schema", "json_schema": {"name": "request", "schema": schema}}}
        req = urllib.request.Request(self.url("/v1/chat/completions"), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key or self.key}"})
        t = time.perf_counter()
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read()), time.perf_counter() - t

    def memory(self) -> dict:
        return proc_memory_mb(int(self.proc._handle))  # type: ignore[attr-defined]

    def stop(self) -> float:
        t = time.perf_counter()
        self.proc.terminate()
        self.proc.wait(30)
        took = time.perf_counter() - t
        self.log.close()
        if self.job:
            kernel32.CloseHandle(wt.HANDLE(self.job))
        return took


# --------------------------------------------------------------------------- performance
def valid(out: Any, schema_name: str) -> bool:
    if not isinstance(out, dict) or not set(SCHEMA["required"]) <= set(out):
        return False
    if out["kind"] not in SCHEMA["properties"]["kind"]["enum"]:
        return False
    if schema_name == "v2" and ((out["kind"] == "task") != (out["task"] is not None)):
        return False
    return True


def perf(build: str, model: str, gpu: bool, extra: list[str] | None = None) -> dict:
    cases = [json.loads(line) for line in (HERE / "intent_probe.jsonl").read_text(encoding="utf-8").splitlines()]
    gpu_idle = gpu_used_mb()
    starts = []
    for attempt in range(2):  # 2nd start: model file in the OS cache
        s = Server(build, model, gpu, extra=extra)
        ready = s.wait_ready()
        if ready is None:
            s.stop()
            return {"build": build, "model": model, "gpu": gpu, "error": "server did not become ready", "log": s.log.name}
        starts.append(round(ready, 2))
        if attempt == 0:
            s.stop()
    loaded_mem, gpu_loaded = s.memory(), gpu_used_mb()
    out: dict[str, Any] = {"build": build, "model": model, "gpu": gpu, "flags": extra or [], "ready_s_first_start": starts[0], "ready_s_second_start": starts[1],
                           "memory_after_load": loaded_mem, "gpu_used_mb_idle": gpu_idle, "gpu_used_mb_loaded": gpu_loaded}
    for schema_name, schema in (("v1", SCHEMA), ("v2", SCHEMA_V2)):
        rows: list[dict[str, Any]] = []
        for case in cases:
            try:
                resp, took = s.chat(case["text"], schema)
                content = resp["choices"][0]["message"]["content"]
                try:
                    parsed = json.loads(content)
                except json.JSONDecodeError:
                    parsed = None
                timings = resp.get("timings", {})
                rows.append({"id": case["id"], "seconds": round(took, 3), "valid": valid(parsed, schema_name),
                             "kind_ok": isinstance(parsed, dict) and parsed.get("kind") == case["kind"],
                             "task_ok": isinstance(parsed, dict) and parsed.get("task") == case["task"],
                             "tok_s": timings.get("predicted_per_second"), "output": parsed})
            except (urllib.error.URLError, KeyError, TimeoutError) as exc:
                rows.append({"id": case["id"], "error": f"{type(exc).__name__}: {exc}", "valid": False, "kind_ok": False, "task_ok": False, "seconds": None})
        lat = [r["seconds"] for r in rows if r.get("seconds") is not None]
        warm = lat[1:] if schema_name == "v1" else lat
        tps = [r["tok_s"] for r in rows if r.get("tok_s")]
        out[schema_name] = {"n": len(rows), "schema_valid": sum(r["valid"] for r in rows), "kind_correct": sum(r["kind_ok"] for r in rows),
                            "task_correct": sum(r["task_ok"] for r in rows),
                            "first_request_s": lat[0] if schema_name == "v1" and lat else None,
                            "warm_p50_s": round(statistics.median(warm), 2) if warm else None,
                            "warm_p95_s": round(sorted(warm)[int(0.95 * (len(warm) - 1))], 2) if warm else None,
                            "decode_tok_s_median": round(statistics.median(tps), 1) if tps else None, "rows": rows}
    out["memory_after_requests"] = s.memory()
    out["gpu_used_mb_after_requests"] = gpu_used_mb()
    out["stop_s"] = round(s.stop(), 2)
    out["gpu_used_mb_after_stop"] = gpu_used_mb()
    return out


# --------------------------------------------------------------------------- lifecycle
PARENT = """
import sys, time
sys.path.insert(0, sys.argv[1])
from spikes.m1.llm import llama_server_probe as p
s = p.Server("cpu", sys.argv[2], False, extra=["--no-repack"])
print(s.proc.pid, flush=True)
s.wait_ready()
print("ready", flush=True)
time.sleep(600)
"""


def lifecycle(model: str) -> dict:
    out: dict[str, Any] = {}
    # L1: the parent dies abruptly -> the Job Object kills the server
    parent = subprocess.Popen([sys.executable, "-c", PARENT, str(HERE.parents[2]), model], stdout=subprocess.PIPE, text=True)
    assert parent.stdout is not None
    server_pid = int(parent.stdout.readline())
    parent.stdout.readline()
    alive_before = pid_alive(server_pid)
    parent.kill()  # TerminateProcess: no cleanup code runs in the parent
    parent.wait()
    t = time.perf_counter()
    while pid_alive(server_pid) and time.perf_counter() - t < 10:
        time.sleep(0.05)
    out["L1_parent_killed_server_terminated_by_job"] = {"alive_before": alive_before, "alive_after": pid_alive(server_pid),
                                                        "seconds": round(time.perf_counter() - t, 2)}
    # L2: port already in use
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen()
    s = Server("cpu", model, False, port=blocker.getsockname()[1])
    t = time.perf_counter()
    code = s.proc.wait(60)
    out["L2_port_in_use"] = {"exit_code": code, "seconds_to_exit": round(time.perf_counter() - t + 0, 2)}
    s.log.close()
    blocker.close()
    # L3-L6 on one server
    s = Server("cpu", model, False)
    s.wait_ready()
    statuses = {}
    for label, key in (("no_key", ""), ("wrong_key", "wrong")):
        try:
            req = urllib.request.Request(s.url("/v1/models"), headers={"Authorization": f"Bearer {key}"} if key else {})
            statuses[label] = urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as e:
            statuses[label] = e.code
    try:
        statuses["health_without_key"] = urllib.request.urlopen(s.url("/health"), timeout=10).status
    except urllib.error.HTTPError as e:
        statuses["health_without_key"] = e.code
    out["L3_api_key"] = statuses
    net = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    listens = [line.split()[1] for line in net.splitlines() if "LISTENING" in line and line.split()[-1] == str(s.proc.pid)]
    out["L4_listening_addresses"] = listens
    errors: list[str] = []

    def long_request() -> None:
        try:
            s.chat("Find my tax documents from 2023 and sort them into a folder called Taxes by month " * 20, SCHEMA, timeout=120)
            errors.append("completed")
        except Exception as exc:  # noqa: BLE001
            errors.append(type(exc).__name__)
    th = threading.Thread(target=long_request)
    th.start()
    time.sleep(0.5)
    s.proc.kill()  # simulate a native crash during a request
    th.join(60)
    s.log.close()
    out["L5_crash_during_request"] = {"client_saw": errors, "server_exit_code": s.proc.wait(10)}
    s2 = Server("cpu", model, False)
    ready = s2.wait_ready()
    resp, took = s2.chat("find my notes about transformers", SCHEMA)
    out["L5_restart"] = {"ready_s": round(ready or -1, 2), "first_request_ok": bool(resp["choices"][0]["message"]["content"]),
                         "seconds": round(took, 2)}
    out["L6_graceful_stop_s"] = round(s2.stop(), 2)
    return out


def main() -> None:
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    version = subprocess.run([str(BIN / "cpu" / "llama-server.exe"), "--version"], capture_output=True, text=True)
    result: dict[str, Any] = json.loads(RESULTS.read_text(encoding="utf-8")) if RESULTS.exists() else {}
    result["llama_server_version"] = (version.stdout + version.stderr).strip().splitlines()[0]
    for m in ("qwen3.5:4b", "qwen3.5:0.8b", "qwen3.5:2b"):
        try:
            result.setdefault("models", {})[m] = {"gguf_bytes": model_path(m).stat().st_size}
        except OSError:
            pass  # not installed (yet)
    if which in ("perf", "all"):
        # optional: perf <model> <build> runs one configuration and merges it into the results
        # perf <model> <build> [extra server flags...] runs one configuration and merges it in
        flags = sys.argv[4:]
        configs = [(sys.argv[2], sys.argv[3])] if len(sys.argv) > 3 else [
            (m, b) for m in ("qwen3.5:0.8b", "qwen3.5:4b") for b in ("vulkan", "cpu")]
        runs = [r for r in result.get("perf", []) if (r["model"], r["build"], r.get("flags", [])) not in [(m, b, flags) for m, b in configs]]
        for model, build in configs:
            r = perf(build, model, build == "vulkan", extra=flags)
            r["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
            runs.append(r)
            print(json.dumps({k: v for k, v in r.items() if k not in ("v1", "v2")}))
            for sn in ("v1", "v2"):
                if sn in r:
                    print("  ", sn, {k: v for k, v in r[sn].items() if k != "rows"})
        result["perf"] = runs
    if which in ("lifecycle", "all"):
        model = sys.argv[2] if len(sys.argv) > 2 else "qwen3.5:4b"
        by_model = result.setdefault("lifecycle_by_model", {})
        if "lifecycle" in result:  # round-2 result (4b) stored before results were kept per model
            by_model.setdefault("qwen3.5:4b", result.pop("lifecycle"))
        by_model[model] = lifecycle(model)
        print(json.dumps(by_model[model], indent=1))
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("report:", RESULTS)


if __name__ == "__main__":
    main()
