"""The GPU for the LLM, chosen explicitly (D-072): by name and free memory from `llama-server
--list-devices`, never by enumeration order (on the reference laptop Vulkan0 is the Intel iGPU and
Vulkan1 the RTX 4050). Automatic choice takes an NVIDIA GPU with enough free memory; otherwise the CPU.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import subprocess

from syami.infrastructure.llm.process import CREATE_NO_WINDOW

_LINE = re.compile(r"^\s*(?P<name>[A-Za-z]+\d+):\s*(?P<description>.+?)\s*\((?P<total>\d+) MiB, (?P<free>\d+) MiB free\)\s*$")
_NVIDIA = ("nvidia", "geforce", "rtx", "quadro")


@dataclass(frozen=True)
class Device:
    name: str  # what --device takes, e.g. "Vulkan1"
    description: str  # e.g. "NVIDIA GeForce RTX 4050 Laptop GPU"
    total_mib: int
    free_mib: int


def parse_devices(text: str) -> list[Device]:
    devices = []
    for line in text.splitlines():
        match = _LINE.match(line)
        if match:
            devices.append(Device(match["name"], match["description"], int(match["total"]), int(match["free"])))
    return devices


def list_devices(executable: str, timeout: float = 30.0) -> list[Device]:
    """The devices a llama-server build can use. Empty if none, or if the listing fails."""
    try:
        result = subprocess.run([executable, "--list-devices"], capture_output=True, text=True, timeout=timeout,
                                creationflags=CREATE_NO_WINDOW, encoding="utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_devices(result.stdout + "\n" + result.stderr)


def choose_device(devices: list[Device], need_mib: int, preference: str = "auto") -> Device | None:
    """The device to offload to, or None for the CPU.

    `preference`: "auto" (an NVIDIA GPU with enough free memory), "cpu", or part of a device's name or
    description (that device, if it has enough free memory)."""
    wanted = preference.strip().lower()
    if wanted == "cpu":
        return None
    if wanted and wanted != "auto":
        candidates = [d for d in devices if wanted in d.name.lower() or wanted in d.description.lower()]
    else:
        candidates = [d for d in devices if any(word in d.description.lower() for word in _NVIDIA)]
    fitting = [d for d in candidates if d.free_mib >= need_mib]
    return max(fitting, key=lambda d: d.free_mib) if fitting else None
